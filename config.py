"""
Configuration module — loads settings from environment variables.
"""

import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    """Central configuration loaded from .env file."""

    # --- Required ---
    TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "")
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")

    # --- Google Drive (optional) ---
    GOOGLE_SERVICE_ACCOUNT_JSON: str = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "")
    GOOGLE_OAUTH_CREDENTIALS_JSON: str = os.getenv("GOOGLE_OAUTH_CREDENTIALS_JSON", "")
    GOOGLE_DRIVE_FOLDER_ID: str = os.getenv("GOOGLE_DRIVE_FOLDER_ID", "")

    # --- Webhook (set for production, leave empty for polling) ---
    WEBHOOK_URL: str = os.getenv("WEBHOOK_URL", "")
    PORT: int = int(os.getenv("PORT", "8080"))

    # --- Telegram networking (Issue 9) ---
    # Several ISPs block api.telegram.org, which shows up as
    # telegram.error.TimedOut during bootstrap rather than as a network error.
    # TELEGRAM_PROXY wins; otherwise the standard proxy vars are honoured so an
    # already-configured system proxy just works.
    # e.g. socks5://127.0.0.1:1080 or http://user:pass@host:port
    TELEGRAM_PROXY: str = (
        os.getenv("TELEGRAM_PROXY")
        or os.getenv("HTTPS_PROXY")
        or os.getenv("https_proxy")
        or os.getenv("ALL_PROXY")
        or os.getenv("all_proxy")
        or ""
    )
    TELEGRAM_CONNECT_TIMEOUT: float = float(os.getenv("TELEGRAM_CONNECT_TIMEOUT", "30"))
    TELEGRAM_READ_TIMEOUT: float = float(os.getenv("TELEGRAM_READ_TIMEOUT", "30"))

    # --- Puppeteer auto-apply (branch 1 after Drive upload) ---
    AUTO_APPLY_ENABLED: bool = os.getenv("AUTO_APPLY_ENABLED", "true").lower() == "true"
    # Clicking "Submit" sends a real application — off by default (fill + screenshot only).
    AUTO_APPLY_SUBMIT: bool = os.getenv("AUTO_APPLY_SUBMIT", "false").lower() == "true"
    AUTO_APPLY_HEADLESS: bool = os.getenv("AUTO_APPLY_HEADLESS", "true").lower() == "true"
    AUTO_APPLY_TIMEOUT: int = int(os.getenv("AUTO_APPLY_TIMEOUT", "90"))
    # Optional system Chromium (used in Docker); empty = Puppeteer's bundled Chrome
    PUPPETEER_EXECUTABLE_PATH: str = os.getenv("PUPPETEER_EXECUTABLE_PATH", "")
    # Persistent Chrome profile directory for preserving login sessions (e.g. Google SSO)
    CHROME_USER_DATA_DIR: str = os.getenv(
        "CHROME_USER_DATA_DIR",
        os.path.join(os.path.dirname(os.path.abspath(__file__)), ".chrome_profile"),
    )

    # --- Job application submission (branch 2 after Drive upload) ---
    JOB_APPLICATION_WEBHOOK_URL: str = os.getenv("JOB_APPLICATION_WEBHOOK_URL", "")
    JOB_APPLICATION_WEBHOOK_TOKEN: str = os.getenv("JOB_APPLICATION_WEBHOOK_TOKEN", "")

    # --- Security ---
    # Comma-separated Telegram user IDs allowed to use the bot. Empty = allow all.
    AUTHORIZED_USERS: list[int] = [
        int(uid.strip())
        for uid in os.getenv("AUTHORIZED_USERS", "").split(",")
        if uid.strip()
    ]

    # --- Paths ---
    BASE_DIR: str = os.path.dirname(os.path.abspath(__file__))
    MASTER_RESUME_PATH: str = os.path.join(BASE_DIR, "resume", "master_resume.json")
    LATEX_TEMPLATE_PATH: str = os.path.join(
        BASE_DIR, "generator", "templates", "resume_template.tex"
    )
    OUTPUT_DIR: str = os.path.join(BASE_DIR, "output")
    AUTO_APPLY_SCRIPT_PATH: str = os.path.join(BASE_DIR, "autoapply", "auto_apply.js")

    @classmethod
    def validate(cls) -> list[str]:
        """Return a list of missing required config keys."""
        errors = []
        if not cls.TELEGRAM_BOT_TOKEN:
            errors.append("TELEGRAM_BOT_TOKEN is not set")
        if not cls.GEMINI_API_KEY:
            errors.append("GEMINI_API_KEY is not set")
        return errors

    @classmethod
    def warnings(cls) -> list[str]:
        """Return non-fatal configuration problems worth reporting at startup."""
        warn = []
        if cls.GOOGLE_SERVICE_ACCOUNT_JSON and not cls.GOOGLE_OAUTH_CREDENTIALS_JSON:
            warn.append(
                "GOOGLE_SERVICE_ACCOUNT_JSON is set but unused — Drive upload needs "
                "GOOGLE_OAUTH_CREDENTIALS_JSON (an OAuth client-secret file). "
                "Service accounts have no Drive storage quota, so Drive stays off."
            )
        if cls.GOOGLE_OAUTH_CREDENTIALS_JSON and not os.path.exists(
            cls.GOOGLE_OAUTH_CREDENTIALS_JSON
        ):
            warn.append(
                f"GOOGLE_OAUTH_CREDENTIALS_JSON points at "
                f"{cls.GOOGLE_OAUTH_CREDENTIALS_JSON!r}, which does not exist — "
                "Drive upload will fail."
            )
        if cls.GOOGLE_OAUTH_CREDENTIALS_JSON and not cls.GOOGLE_DRIVE_FOLDER_ID:
            warn.append("GOOGLE_DRIVE_FOLDER_ID is not set — Drive upload is disabled.")
        return warn

    @classmethod
    def drive_enabled(cls) -> bool:
        """Check if Google Drive integration is configured.

        Only OAuth client-secret credentials count. bot/drive/google_drive_upload.py
        uses InstalledAppFlow exclusively, because service accounts have no Drive
        storage quota of their own. Accepting GOOGLE_SERVICE_ACCOUNT_JSON here
        reported Drive as enabled and then raised FileNotFoundError mid-upload.
        """
        return bool(cls.GOOGLE_OAUTH_CREDENTIALS_JSON and cls.GOOGLE_DRIVE_FOLDER_ID)

    @classmethod
    def webhook_enabled(cls) -> bool:
        """Check if webhook mode is configured (production)."""
        return bool(cls.WEBHOOK_URL)
