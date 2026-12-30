"""
Google Drive uploader — uploads generated PDFs via OAuth 2.0 user credentials.

Service accounts no longer have storage quota on Google Drive, so we use
OAuth 2.0 (Desktop app) credentials instead.  On the very first run the user
is prompted to authorise in the browser; the resulting token is persisted to
``token.json`` and automatically refreshed thereafter.
"""

import logging
import os

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

from config import Config

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/drive"]
TOKEN_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "token.json")


def _get_credentials():
    """Load or create OAuth 2.0 user credentials.

    1. If ``token.json`` exists and is still valid (or refreshable), use it.
    2. Otherwise, run the OAuth consent flow using the configured
       ``credentials.json`` (OAuth client-secret file).

    Returns:
        google.oauth2.credentials.Credentials
    """
    creds = None
    token_path = os.path.normpath(TOKEN_PATH)

    # Try to load existing token
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)

    # If no valid creds, either refresh or run the full flow
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            logger.info("Refreshing expired OAuth token...")
            try:
                creds.refresh(Request())
            except Exception as refresh_err:
                logger.warning(
                    f"Token refresh failed ({refresh_err}). "
                    "Deleting stale token and re-running consent flow..."
                )
                # Remove the stale token so the consent flow can start fresh
                if os.path.exists(token_path):
                    os.remove(token_path)
                creds = None  # fall through to the consent flow below

        if not creds or not creds.valid:
            # Need to run the consent flow
            from google_auth_oauthlib.flow import InstalledAppFlow

            oauth_creds_path = Config.GOOGLE_OAUTH_CREDENTIALS_JSON
            if not oauth_creds_path or not os.path.exists(oauth_creds_path):
                raise FileNotFoundError(
                    "OAuth credentials file not found. "
                    "Download it from Google Cloud Console → APIs & Services → Credentials → "
                    "OAuth 2.0 Client IDs → Download JSON, save it as 'credentials.json' in "
                    "the project root, and set GOOGLE_OAUTH_CREDENTIALS_JSON in .env."
                )

            logger.info("Starting OAuth consent flow — a browser window will open...")
            flow = InstalledAppFlow.from_client_secrets_file(oauth_creds_path, SCOPES)
            creds = flow.run_local_server(port=0)

        # Save the token for future runs
        with open(token_path, "w") as token_file:
            token_file.write(creds.to_json())
        logger.info(f"OAuth token saved to {token_path}")

    return creds


def upload_to_drive(pdf_path: str) -> dict | None:
    """Upload a PDF to Google Drive and return the file info.

    Args:
        pdf_path: Absolute path to the PDF file.

    Returns:
        dict with 'id', 'name', and 'link' keys, or None if Drive is not configured.

    Raises:
        Exception: If the upload fails.
    """
    if not Config.drive_enabled():
        logger.info("Google Drive not configured — skipping upload.")
        return None

    try:
        credentials = _get_credentials()
        service = build("drive", "v3", credentials=credentials)

        file_name = os.path.basename(pdf_path)
        file_metadata = {
            "name": file_name,
            "mimeType": "application/pdf",
        }

        # Upload to specific folder if configured
        folder_id = Config.GOOGLE_DRIVE_FOLDER_ID
        if folder_id:
            # Strip URLs and query parameters if pasted by mistake
            if "/folders/" in folder_id:
                folder_id = folder_id.split("/folders/")[1]
            folder_id = folder_id.split("?")[0].split("&")[0].strip("/")
            file_metadata["parents"] = [folder_id]
            logger.info(f"Target Drive folder ID: {folder_id}")

        media = MediaFileUpload(pdf_path, mimetype="application/pdf", resumable=True)

        logger.info(f"Uploading {file_name} to Google Drive...")

        file = (
            service.files()
            .create(
                body=file_metadata,
                media_body=media,
                fields="id, name, webViewLink",
                supportsAllDrives=True,
            )
            .execute()
        )

        # Make the file viewable by anyone with the link
        try:
            service.permissions().create(
                fileId=file["id"],
                body={"type": "anyone", "role": "reader"},
                supportsAllDrives=True,
            ).execute()
        except Exception as perm_err:
            logger.warning(f"Could not set public permission: {perm_err}")

        result = {
            "id": file["id"],
            "name": file["name"],
            "link": file.get("webViewLink", f"https://drive.google.com/file/d/{file['id']}/view"),
        }

        logger.info(f"Uploaded to Drive: {result['link']}")
        return result

    except Exception as e:
        logger.error(f"Google Drive upload failed: {e}")
        raise
