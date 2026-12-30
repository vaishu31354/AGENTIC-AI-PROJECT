"""
Job application submitter — POSTs the application record to a configured endpoint
(e.g. an ATS integration, a job tracker, or an n8n/Zapier/Make webhook).
"""

import logging
from datetime import datetime, timezone

import httpx

from config import Config

logger = logging.getLogger(__name__)


async def submit_application(
    metadata: dict,
    personal: dict,
    drive_result: dict | None,
    pdf_filename: str,
    application_url: str | None,
    telegram_user_id: int,
) -> dict:
    """Send the job application to the configured submission endpoint.

    Returns:
        dict with 'status' ('submitted' | 'skipped' | 'error') and 'message' keys.
    """
    if not Config.JOB_APPLICATION_WEBHOOK_URL:
        return {"status": "skipped", "message": "JOB_APPLICATION_WEBHOOK_URL is not set."}

    payload = {
        "submitted_at": datetime.now(timezone.utc).isoformat(),
        "company": metadata.get("company", "Unknown"),
        "role": metadata.get("role", "Unknown"),
        "match_score": metadata.get("match_score"),
        "key_matches": metadata.get("key_matches", []),
        "application_url": application_url,
        "candidate": {
            "name": personal.get("name"),
            "email": personal.get("email"),
            "phone": personal.get("phone"),
            "location": personal.get("location"),
            "linkedin": personal.get("linkedin"),
            "github": personal.get("github"),
        },
        "resume": {
            "filename": pdf_filename,
            "drive_file_id": drive_result["id"] if drive_result else None,
            "drive_link": drive_result["link"] if drive_result else None,
        },
        "telegram_user_id": telegram_user_id,
    }

    headers = {"Content-Type": "application/json"}
    if Config.JOB_APPLICATION_WEBHOOK_TOKEN:
        headers["Authorization"] = f"Bearer {Config.JOB_APPLICATION_WEBHOOK_TOKEN}"

    logger.info(f"Submitting job application for {payload['role']} at {payload['company']}...")

    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                Config.JOB_APPLICATION_WEBHOOK_URL, json=payload, headers=headers
            )
            response.raise_for_status()
    except httpx.HTTPStatusError as e:
        logger.error(f"Application submission rejected: {e.response.status_code} {e.response.text[:300]}")
        return {"status": "error", "message": f"Endpoint returned HTTP {e.response.status_code}."}
    except httpx.HTTPError as e:
        logger.error(f"Application submission failed: {e}")
        return {"status": "error", "message": f"{type(e).__name__}: {str(e)[:200]}"}

    logger.info(f"Application submitted (HTTP {response.status_code})")
    return {"status": "submitted", "message": f"Accepted (HTTP {response.status_code})."}
