"""
main.py — Entry point for the Resume Tailor Telegram Bot.

Supports two modes:
  - Polling (local development): Set only TELEGRAM_BOT_TOKEN and GEMINI_API_KEY
  - Webhook (production / Cloud Run): Also set WEBHOOK_URL and PORT
"""

import logging
import sys

from config import Config
from bot.telegram_handler import build_bot

# ── Logging setup ─────────────────────────────────────────────────────────
logging.basicConfig(
    format="%(asctime)s | %(name)-25s | %(levelname)-7s | %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# httpx logs every request URL at INFO, and Telegram puts the bot token in the
# URL path — that would write the token into the logs on every poll.
logging.getLogger("httpx").setLevel(logging.WARNING)


def main() -> None:
    """Start the bot in the appropriate mode."""

    # Validate required config
    errors = Config.validate()
    if errors:
        for err in errors:
            logger.error(f"CONFIG ERROR: {err}")
        logger.error("Fix the above errors in your .env file and restart.")
        sys.exit(1)

    # Non-fatal problems: the bot still starts, but a feature is quietly off.
    for warn in Config.warnings():
        logger.warning(f"CONFIG: {warn}")

    logger.info("=" * 60)
    logger.info("  Resume Tailor Bot — Starting Up")
    logger.info("=" * 60)
    logger.info(f"  Google Drive:  {'Enabled' if Config.drive_enabled() else 'Disabled'}")
    logger.info(f"  Mode:          {'Webhook' if Config.webhook_enabled() else 'Polling'}")
    logger.info(f"  Telegram proxy: {Config.TELEGRAM_PROXY or 'None (direct)'}")
    logger.info("=" * 60)

    app = build_bot()

    if Config.webhook_enabled():
        # ── Webhook mode (production) ──
        webhook_url = Config.WEBHOOK_URL.rstrip("/")
        webhook_path = "/webhook"  # The path Telegram POSTs to
        full_webhook_url = f"{webhook_url}{webhook_path}"

        logger.info(f"Starting webhook on port {Config.PORT}")
        logger.info(f"Webhook URL: {full_webhook_url}")

        app.run_webhook(
            listen="0.0.0.0",
            port=Config.PORT,
            url_path=webhook_path,
            webhook_url=full_webhook_url,
        )
    else:
        # ── Polling mode (local development) ──
        logger.info("Starting in polling mode (local development)...")
        logger.info("Send a JD to your bot on Telegram to test!")
        app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
