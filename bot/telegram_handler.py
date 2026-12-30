"""
Telegram bot handler — receives JDs, orchestrates the workflow, sends results.
"""

import asyncio
import json
import logging
import os
import traceback

from telegram import Update
from telegram.helpers import escape_markdown
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from agent.resume_tailor import tailor_resume
from application.auto_apply import auto_apply
from application.submit_application import submit_application
from config import Config
from bot.drive.google_drive_upload import upload_to_drive
from generator.pdf_generator import generate_pdf
from resume.master_resume import get_resume_text, load_master_resume
from utils.jd_parser import extract_application_url, is_valid_jd

logger = logging.getLogger(__name__)


# ── Application branch helpers ────────────────────────────────────────────

async def _skipped(message: str) -> dict:
    return {"status": "skipped", "message": message}


def _as_result(result, branch_name: str) -> dict:
    """Turn an exception from asyncio.gather into an error result dict."""
    if isinstance(result, Exception):
        logger.error(f"{branch_name} failed: {result!r}")
        return {"status": "error", "message": f"{type(result).__name__}: {str(result)[:200]}"}
    return result


def _status_icon(result: dict) -> str:
    return {
        "submitted": "✅",
        "filled": "📝",
        "submit_unconfirmed": "❔",
        "skipped": "⏭️",
        "blocked": "🚧",
        "no_form": "🔍",
    }.get(result.get("status"), "❌")


def _md(text: str) -> str:
    """Escape dynamic text for Telegram legacy Markdown."""
    return escape_markdown(str(text or ""), version=1)


# ── Command handlers ──────────────────────────────────────────────────────

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /start command."""
    await update.message.reply_text(
        "👋 *Hey! I'm your Resume Tailor Bot.*\n\n"
        "Send me a *Job Description* and I'll:\n"
        "1️⃣ Tailor your resume to match the JD\n"
        "2️⃣ Generate a professional PDF\n"
        "3️⃣ Upload it to Google Drive\n"
        "4️⃣ Auto-fill the application form (Puppeteer)\n"
        "5️⃣ Submit the application record\n\n"
        "Paste the full JD text — add a line like `Apply: https://...` "
        "with the application link to enable auto-apply! 🚀",
        parse_mode="Markdown",
    )


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /help command."""
    await update.message.reply_text(
        "📖 *How to use:*\n\n"
        "1. Copy a job description from any job posting\n"
        "2. Paste it here, plus a line `Apply: <application link>`\n"
        "3. Wait ~30 seconds for the magic ✨\n"
        "4. Get your tailored resume PDF!\n\n"
        "*Commands:*\n"
        "/start — Welcome message\n"
        "/help — This help text\n"
        "/status — Check bot status\n\n"
        "💡 *Tip:* Include the full JD with requirements, "
        "responsibilities, and qualifications for the best results.",
        parse_mode="Markdown",
    )


async def status_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /status command."""
    drive_status = "✅ Connected" if Config.drive_enabled() else "❌ Not configured"
    if not Config.AUTO_APPLY_ENABLED:
        auto_apply_status = "❌ Disabled"
    else:
        auto_apply_status = "✅ Fill + submit" if Config.AUTO_APPLY_SUBMIT else "✅ Fill only (review mode)"
    submit_status = "✅ Webhook set" if Config.JOB_APPLICATION_WEBHOOK_URL else "❌ Not configured"
    gemini_status = "✅ Key set" if Config.GEMINI_API_KEY else "❌ GEMINI_API_KEY missing"
    try:
        load_master_resume()
        resume_status = "✅ Valid"
    except Exception as e:
        resume_status = f"❌ {type(e).__name__}"
        logger.warning(f"/status: master resume does not load: {e}")

    await update.message.reply_text(
        f"🤖 *Bot Status:*\n\n"
        f"• Gemini API: {gemini_status}\n"
        f"• Google Drive: {drive_status}\n"
        f"• Resume loaded: {resume_status}\n"
        f"• Auto-apply: {auto_apply_status}\n"
        f"• Application submission: {submit_status}\n"
        f"• Mode: {'Webhook' if Config.webhook_enabled() else 'Polling'}",
        parse_mode="Markdown",
    )


# ── Main message handler (JD processing) ─────────────────────────────────

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle incoming text messages — the core workflow."""
    user = update.effective_user
    message_text = update.message.text

    # Authorization check
    if Config.AUTHORIZED_USERS and user.id not in Config.AUTHORIZED_USERS:
        await update.message.reply_text("⛔ Unauthorized. Contact the bot owner.")
        return

    # Validate JD
    if not is_valid_jd(message_text):
        await update.message.reply_text(
            "🤔 That doesn't look like a job description.\n\n"
            "Please paste a *full JD* with requirements, responsibilities, "
            "and qualifications (at least 100 characters).\n\n"
            "Type /help for usage instructions.",
            parse_mode="Markdown",
        )
        return

    # Start processing
    status_msg = await update.message.reply_text(
        "⏳ *Processing your JD...*\n\n"
        "Step 1/5: Analyzing job description...",
        parse_mode="Markdown",
    )

    application_url = extract_application_url(message_text)

    # ── Step 1: Load master resume ──
    # Deliberately loaded *outside* the main try block. json.JSONDecodeError
    # subclasses ValueError, so a corrupt master_resume.json used to be caught
    # by the handler that reports Gemini failures and announced "The AI may
    # have produced invalid output" — a data error wearing an AI error's
    # clothes (Issue 2). Retrying can never fix it, so it gets its own message.
    try:
        master_data = load_master_resume()
        resume_text = get_resume_text(master_data)
        personal_info = master_data["personal"]
    except FileNotFoundError as e:
        logger.error(f"Master resume missing: {e}")
        await status_msg.edit_text(
            f"❌ *Setup Error:*\n\n`{e}`",
            parse_mode="Markdown",
        )
        return
    except json.JSONDecodeError as e:
        logger.error(f"master_resume.json is not valid JSON: {e}")
        await status_msg.edit_text(
            "❌ *Data Error:*\n\n"
            f"`resume/master_resume.json` is not valid JSON:\n`{e}`\n\n"
            "Fix the file — retrying will not help.",
            parse_mode="Markdown",
        )
        return
    except (ValueError, KeyError) as e:
        logger.error(f"master_resume.json is incomplete: {type(e).__name__}: {e}")
        await status_msg.edit_text(
            "❌ *Data Error:*\n\n"
            "`resume/master_resume.json` is incomplete:\n"
            f"`{type(e).__name__}: {e}`\n\n"
            "Fix the file — retrying will not help.",
            parse_mode="Markdown",
        )
        return

    try:
        await status_msg.edit_text(
            "⏳ *Processing your JD...*\n\n"
            "Step 1/5: ✅ Resume loaded\n"
            "Step 2/5: 🤖 AI is tailoring your resume...",
            parse_mode="Markdown",
        )

        # ── Step 2: Tailor with Gemini ──
        tailored_data = tailor_resume(resume_text, message_text, master_data)
        metadata = tailored_data.get("metadata", {})
        match_score = metadata.get("match_score", "N/A")

        await status_msg.edit_text(
            "⏳ *Processing your JD...*\n\n"
            "Step 1/5: ✅ Resume loaded\n"
            f"Step 2/5: ✅ Tailored (Match: {match_score}%)\n"
            "Step 3/5: 📄 Generating PDF...",
            parse_mode="Markdown",
        )

        # ── Step 3: Generate PDF ──
        pdf_path = generate_pdf(tailored_data, personal_info)

        await status_msg.edit_text(
            "⏳ *Processing your JD...*\n\n"
            "Step 1/5: ✅ Resume loaded\n"
            f"Step 2/5: ✅ Tailored (Match: {match_score}%)\n"
            "Step 3/5: ✅ PDF generated\n"
            "Step 4/5: ☁️ Uploading to Google Drive...",
            parse_mode="Markdown",
        )

        # ── Step 4: Upload to Google Drive ──
        drive_result = None
        drive_error = None
        try:
            drive_result = upload_to_drive(pdf_path)
        except Exception as e:
            logger.warning(f"Google Drive upload failed: {e}")
            drive_error = str(e)

        await status_msg.edit_text(
            "⏳ *Processing your JD...*\n\n"
            "Step 1/5: ✅ Resume loaded\n"
            f"Step 2/5: ✅ Tailored (Match: {match_score}%)\n"
            "Step 3/5: ✅ PDF generated\n"
            f"Step 4/5: {'✅ Uploaded to Drive' if drive_result else '⚠️ Drive skipped'}\n"
            "Step 5/5: 🚀 Applying (auto-apply + submission)...",
            parse_mode="Markdown",
        )

        # ── Step 5: Two parallel branches — Puppeteer auto-apply + job application submission ──
        apply_branch = (
            auto_apply(application_url, pdf_path, personal_info)
            if application_url
            else _skipped("No application link in the message.")
        )
        submit_branch = submit_application(
            metadata=metadata,
            personal=personal_info,
            drive_result=drive_result,
            pdf_filename=os.path.basename(pdf_path),
            application_url=application_url,
            telegram_user_id=user.id,
        )
        apply_result, submit_result = await asyncio.gather(
            apply_branch, submit_branch, return_exceptions=True
        )
        apply_result = _as_result(apply_result, "Auto-apply")
        submit_result = _as_result(submit_result, "Application submission")

        # ── Build final response ──
        company = metadata.get("company", "Unknown")
        role = metadata.get("role", "Unknown")
        key_matches = metadata.get("key_matches", [])
        matches_str = ", ".join(key_matches[:5]) if key_matches else "N/A"

        response = (
            f"✅ *Resume tailored successfully!*\n\n"
            f"🏢 *Company:* {company}\n"
            f"💼 *Role:* {role}\n"
            f"📊 *Match Score:* {match_score}%\n"
            f"🔑 *Key Matches:* {matches_str}\n"
        )

        if drive_result:
            response += f"\n📁 *Google Drive:* [Open Resume]({drive_result['link']})\n"
        elif drive_error:
            response += f"\n⚠️ *Drive Upload Notice:* Check folder permissions.\n"

        response += (
            f"\n🤖 *Auto-Apply:* {_status_icon(apply_result)} "
            f"{_md(apply_result.get('message', 'No detail.'))}\n"
            f"📨 *Application Submission:* {_status_icon(submit_result)} "
            f"{_md(submit_result.get('message', 'No detail.'))}\n"
        )

        response += "\n📎 PDF attached below ⬇️"

        await status_msg.edit_text(response, parse_mode="Markdown", disable_web_page_preview=True)

        # Send the PDF file
        with open(pdf_path, "rb") as pdf_file:
            await update.message.reply_document(
                document=pdf_file,
                filename=os.path.basename(pdf_path),
                caption=f"📄 Tailored resume for {role} at {company}",
            )

        # Send the auto-apply screenshot so the filled form can be reviewed
        screenshot = apply_result.get("screenshot")
        if screenshot and os.path.exists(screenshot):
            filled = ", ".join(apply_result.get("filled", [])) or "nothing"
            with open(screenshot, "rb") as img:
                await update.message.reply_document(
                    document=img,
                    filename=os.path.basename(screenshot),
                    caption=f"🖥️ Application page ({apply_result.get('status')}) — filled: {filled}"[:1024],
                )

        logger.info(f"Successfully processed JD for {role} at {company} (user: {user.id})")

    except FileNotFoundError as e:
        await status_msg.edit_text(
            f"❌ *Setup Error:*\n\n`{e}`\n\nPlease check the bot configuration.",
            parse_mode="Markdown",
        )
        logger.error(f"FileNotFoundError: {e}")

    except RuntimeError as e:
        # Raised by generate_pdf when pdflatex fails or times out.
        await status_msg.edit_text(
            f"❌ *PDF Error:*\n\n`{str(e)[:300]}`\n\n"
            "The resume could not be rendered. See `output/debug_failed.tex`.",
            parse_mode="Markdown",
        )
        logger.error(f"LaTeX failure: {e}")

    except ValueError as e:
        # By this point the data file has already loaded cleanly, so a
        # ValueError really does come from the model or its validation.
        await status_msg.edit_text(
            f"❌ *AI Output Error:*\n\n`{str(e)[:300]}`\n\n"
            "Gemini returned something unusable. Please try again.",
            parse_mode="Markdown",
        )
        logger.error(f"ValueError from the tailoring step: {e}")

    except Exception as e:
        await status_msg.edit_text(
            "❌ *Unexpected Error:*\n\n"
            f"`{type(e).__name__}: {str(e)[:200]}`\n\n"
            "Please try again or contact the bot owner.",
            parse_mode="Markdown",
        )
        logger.error(f"Unhandled error: {traceback.format_exc()}")


# ── Bot builder ───────────────────────────────────────────────────────────

def build_bot() -> Application:
    """Build and configure the Telegram bot application."""
    builder = Application.builder().token(Config.TELEGRAM_BOT_TOKEN)

    # Issue 9: api.telegram.org is blocked by a number of ISPs (notably in
    # India), which surfaces as telegram.error.TimedOut during bootstrap
    # rather than as anything resembling a network error. Route through a
    # proxy when one is configured.
    if Config.TELEGRAM_PROXY:
        logger.info(f"Routing Telegram traffic through proxy: {Config.TELEGRAM_PROXY}")
        builder = builder.proxy(Config.TELEGRAM_PROXY).get_updates_proxy(
            Config.TELEGRAM_PROXY
        )

    # The defaults (5s) are tight for a slow or proxied link, and a timeout
    # during bootstrap aborts startup outright.
    builder = (
        builder.connect_timeout(Config.TELEGRAM_CONNECT_TIMEOUT)
        .read_timeout(Config.TELEGRAM_READ_TIMEOUT)
        .write_timeout(Config.TELEGRAM_READ_TIMEOUT)
        .get_updates_connect_timeout(Config.TELEGRAM_CONNECT_TIMEOUT)
        .get_updates_read_timeout(Config.TELEGRAM_READ_TIMEOUT)
    )

    app = builder.build()

    # Register handlers
    app.add_handler(CommandHandler("start", start_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("status", status_command))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    return app
