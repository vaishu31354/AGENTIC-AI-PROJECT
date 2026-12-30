"""
Puppeteer auto-apply runner — invokes autoapply/auto_apply.js as a subprocess.

Supports a persistent Chrome profile directory (CHROME_USER_DATA_DIR) so that
login sessions (e.g. Google SSO on HackerEarth) survive across runs.  When a
login page is detected and a profile directory is configured, the browser is
relaunched in visible mode so the user can sign in interactively; the session
is saved automatically for all future runs.
"""

import asyncio
import json
import logging
import os
import shutil

from config import Config

logger = logging.getLogger(__name__)


def _candidate_from_personal(personal: dict) -> dict:
    """Map master resume personal info to the fields the form filler uses."""
    name = personal.get("name", "").strip()
    first, _, last = name.partition(" ")

    def as_url(value: str) -> str:
        value = (value or "").strip()
        if value and not value.startswith("http"):
            return f"https://{value}"
        return value

    return {
        "name": name,
        "firstName": first,
        "lastName": last,
        "email": personal.get("email", ""),
        "phone": personal.get("phone", ""),
        "linkedin": as_url(personal.get("linkedin", "")),
        "github": as_url(personal.get("github", "")),
        "location": personal.get("location", ""),
    }


async def _run_script(payload: dict, timeout: int) -> dict:
    """Run the Puppeteer auto-apply script with the given payload.

    Returns the parsed JSON result dict, or a dict with status/message on error.
    """
    node = shutil.which("node")
    script_dir = os.path.dirname(Config.AUTO_APPLY_SCRIPT_PATH)

    proc = await asyncio.create_subprocess_exec(
        node,
        Config.AUTO_APPLY_SCRIPT_PATH,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=script_dir,
    )
    try:
        stdout, stderr = await asyncio.wait_for(
            proc.communicate(json.dumps(payload).encode("utf-8")),
            timeout=timeout,
        )
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        return {"status": "error", "message": "Auto-apply script timed out."}

    lines = stdout.decode("utf-8", errors="replace").strip().splitlines()
    try:
        result = json.loads(lines[-1]) if lines else {}
    except json.JSONDecodeError:
        result = {}

    if not result:
        err = stderr.decode("utf-8", errors="replace").strip()
        logger.error(f"Auto-apply script failed (exit {proc.returncode}): {err[-1000:]}")
        return {"status": "error", "message": err[-300:] or "Auto-apply script produced no output."}

    if result.get("screenshot") and not os.path.exists(result["screenshot"]):
        result["screenshot"] = None

    return result


async def auto_apply(application_url: str, pdf_path: str, personal: dict) -> dict:
    """Run the Puppeteer auto-apply script against an application page.

    Args:
        application_url: The job application page URL.
        pdf_path: Absolute path to the tailored resume PDF to attach.
        personal: Personal info from the master resume.

    Returns:
        dict with 'status', 'message', 'filled', 'submitted' and 'screenshot' keys.
        status is 'skipped' when auto-apply is disabled or not installed.
    """
    if not Config.AUTO_APPLY_ENABLED:
        return {"status": "skipped", "message": "Auto-apply is disabled (AUTO_APPLY_ENABLED=false)."}

    node = shutil.which("node")
    if not node:
        return {"status": "skipped", "message": "Node.js is not installed — cannot run Puppeteer."}

    script_dir = os.path.dirname(Config.AUTO_APPLY_SCRIPT_PATH)
    if not os.path.isdir(os.path.join(script_dir, "node_modules", "puppeteer")):
        return {
            "status": "skipped",
            "message": "Puppeteer is not installed — run `npm install` in the autoapply/ folder.",
        }

    screenshot_path = os.path.splitext(pdf_path)[0] + "_application.png"
    user_data_dir = Config.CHROME_USER_DATA_DIR

    payload = {
        "url": application_url,
        "resumePath": os.path.abspath(pdf_path),
        "candidate": _candidate_from_personal(personal),
        "submit": Config.AUTO_APPLY_SUBMIT,
        "headless": Config.AUTO_APPLY_HEADLESS,
        "screenshotPath": screenshot_path,
        "timeoutMs": Config.AUTO_APPLY_TIMEOUT * 1000,
        "executablePath": Config.PUPPETEER_EXECUTABLE_PATH,
        "userDataDir": user_data_dir,
    }

    logger.info(f"Running Puppeteer auto-apply for {application_url} (submit={Config.AUTO_APPLY_SUBMIT})")

    base_timeout = Config.AUTO_APPLY_TIMEOUT * 2 + 30
    result = await _run_script(payload, timeout=base_timeout)

    # If login is required and we have a persistent profile, relaunch visibly
    # so the user can log in.  The session cookies will be saved to userDataDir.
    if result.get("status") == "login_needed" and user_data_dir:
        logger.info("Login required — relaunching browser in visible mode for manual login...")
        payload_visible = {
            **payload,
            "headless": False,                   # Show the browser window
            "timeoutMs": 120_000,                # Give 2 minutes to log in
        }
        # Give generous time: 120s for login + normal page timeout + overhead
        result = await _run_script(payload_visible, timeout=180)

        if result.get("status") == "login_needed":
            # Still on a login page — user didn't complete login in time
            result["status"] = "blocked"
            result["message"] = (
                "Login timed out — run `/login` in Telegram or "
                "`python -m application.login_setup` to log in manually, "
                "then try again."
            )

    logger.info(f"Auto-apply finished: {result.get('status')} — {result.get('message')}")
    return result
