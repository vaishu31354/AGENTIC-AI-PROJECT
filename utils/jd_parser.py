"""
Validates and parses job descriptions from Telegram messages.
"""

import re


# Minimum character length to consider a message as a potential JD
MIN_JD_LENGTH = 100

# Keywords that commonly appear in job descriptions
JD_KEYWORDS = [
    "experience", "responsibilities", "requirements", "qualifications",
    "skills", "role", "position", "salary", "location", "team",
    "about us", "about the role", "job description", "what you'll do",
    "what we're looking for", "must have", "nice to have", "preferred",
    "required", "years", "degree", "bachelor", "master", "engineer",
    "developer", "analyst", "intern", "full-time", "part-time",
    "remote", "hybrid", "onsite", "apply", "benefits", "company",
    "we are looking", "join our", "opportunity", "candidate",
]


def is_valid_jd(text: str) -> bool:
    """Check if the given text looks like a job description.

    Args:
        text: The raw message text from Telegram.

    Returns:
        True if the text appears to be a job description.
    """
    if not text or len(text.strip()) < MIN_JD_LENGTH:
        return False

    text_lower = text.lower()

    # Count how many JD keywords appear
    keyword_hits = sum(1 for kw in JD_KEYWORDS if kw in text_lower)

    # At least 3 JD keywords should be present
    return keyword_hits >= 3


URL_PATTERN = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_APPLY_LABEL = r"(?:apply(?:\s+(?:here|at|now|online|link|url))?|application\s*(?:link|url)|link|url)"

# "Apply: https://..." — label and URL on one line.
APPLY_LINE_PATTERN = re.compile(
    rf"^\s*{_APPLY_LABEL}\s*[:\-]\s*(https?://\S+)",
    re.IGNORECASE | re.MULTILINE,
)

# A bare label on its own line with the URL on a following line:
#     apply link
#     https://forms.gle/...
APPLY_BLOCK_PATTERN = re.compile(
    rf"^\s*{_APPLY_LABEL}\s*[:\-]?\s*$\s*(https?://\S+)",
    re.IGNORECASE | re.MULTILINE,
)


def extract_application_url(text: str) -> str | None:
    """Find the job application URL in a Telegram message.

    Prefers an explicitly labelled line (e.g. "Apply: https://..."), otherwise
    falls back to the first URL in the message.

    Returns:
        The URL, or None if the message contains no link.
    """
    if not text:
        return None

    for pattern in (APPLY_LINE_PATTERN, APPLY_BLOCK_PATTERN):
        labelled = pattern.search(text)
        if labelled:
            return labelled.group(1).rstrip(".,;")

    match = URL_PATTERN.search(text)
    return match.group(0).rstrip(".,;") if match else None


def extract_metadata(jd_text: str) -> dict:
    """Extract basic metadata from a job description.

    Attempts to identify the company name and role from the JD text.
    These are best-effort extractions used for file naming.

    Args:
        jd_text: The raw job description text.

    Returns:
        dict with 'company' and 'role' keys (may be 'Unknown').
    """
    company = "Unknown"
    role = "Unknown"

    lines = jd_text.strip().split("\n")

    # Heuristic: first non-empty line often contains the role or company
    for line in lines[:5]:
        line = line.strip()
        if not line:
            continue

        # Look for patterns like "Company Name - Role" or "Role at Company"
        if " - " in line:
            parts = line.split(" - ", 1)
            company = _clean_name(parts[0])
            role = _clean_name(parts[1])
            break
        elif " at " in line.lower():
            match = re.search(r"(.+?)\s+at\s+(.+)", line, re.IGNORECASE)
            if match:
                role = _clean_name(match.group(1))
                company = _clean_name(match.group(2))
                break

    # Fallback: look for explicit labels
    if company == "Unknown":
        for line in lines:
            lower = line.lower().strip()
            if lower.startswith("company:") or lower.startswith("company name:"):
                company = _clean_name(line.split(":", 1)[1])
                break

    if role == "Unknown":
        for line in lines:
            lower = line.lower().strip()
            if any(lower.startswith(p) for p in ["role:", "position:", "title:", "job title:"]):
                role = _clean_name(line.split(":", 1)[1])
                break

    return {"company": company, "role": role}


def _clean_name(name: str) -> str:
    """Clean up extracted name — remove extra whitespace and limit length."""
    name = name.strip()
    name = re.sub(r"\s+", " ", name)
    # Remove common suffixes/noise
    for noise in ["pvt", "ltd", "inc", "llc", "corp", ".", ","]:
        name = re.sub(rf"\s*{re.escape(noise)}\s*$", "", name, flags=re.IGNORECASE)
    return name[:60] if name else "Unknown"
