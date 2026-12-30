"""
Loads and provides the master resume data from JSON.
"""

import json
import os
from config import Config


def load_master_resume() -> dict:
    """Load the master resume from the JSON file.

    Returns:
        dict: The full master resume data structure.

    Raises:
        FileNotFoundError: If the master resume file doesn't exist.
        json.JSONDecodeError: If the file contains invalid JSON.
    """
    path = Config.MASTER_RESUME_PATH
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"Master resume not found at {path}. "
            "Please create resume/master_resume.json with your data."
        )

    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    # Basic validation
    required_keys = ["personal", "summary", "education", "skills"]
    missing = [k for k in required_keys if k not in data]
    if missing:
        raise ValueError(
            f"Master resume is missing required sections: {', '.join(missing)}"
        )

    return data


def get_resume_text(data: dict) -> str:
    """Convert resume JSON to a readable text format for the AI agent.

    This gives Gemini a clean text representation to work with.
    """
    lines = []

    p = data["personal"]
    lines.append(f"NAME: {p['name']}")
    lines.append(f"LOCATION: {p['location']}")
    lines.append(f"EMAIL: {p['email']}")
    lines.append(f"PHONE: {p['phone']}")
    lines.append(f"LINKEDIN: {p.get('linkedin', 'N/A')}")
    lines.append(f"GITHUB: {p.get('github', 'N/A')}")
    lines.append("")

    lines.append(f"SUMMARY:\n{data['summary']}")
    lines.append("")

    lines.append("EDUCATION:")
    for edu in data.get("education", []):
        lines.append(f"  - {edu['institution']} ({edu['location']})")
        lines.append(f"    {edu['degree']} | {edu['dates']}")
    lines.append("")

    lines.append("PUBLICATIONS & RESEARCH:")
    for pub in data.get("publications", []):
        lines.append(f"  - {pub['venue']} ({pub['venue_type']})")
        lines.append(f"    {pub['title']} | {pub['dates']}")
        for b in pub.get("bullets", []):
            lines.append(f"      • {b}")
    lines.append("")

    lines.append("EXPERIENCE:")
    for exp in data.get("experience", []):
        lines.append(f"  - {exp['company']} ({exp['location']})")
        lines.append(f"    {exp['title']} | {exp['dates']}")
        for b in exp.get("bullets", []):
            lines.append(f"      • {b}")
    lines.append("")

    lines.append("PROJECTS:")
    for proj in data.get("projects", []):
        lines.append(f"  - {proj['name']}")
        lines.append(f"    {proj['tech_stack']}")
        for b in proj.get("bullets", []):
            lines.append(f"      • {b}")
    lines.append("")

    lines.append("CERTIFICATIONS:")
    for cert in data.get("certifications", []):
        lines.append(f"  - {cert['title']}: {cert['description']}")
    lines.append("")

    lines.append("TECHNICAL SKILLS:")
    skills = data.get("skills", {})
    lines.append(f"  Languages & Web: {_skill_list(skills, 'languages_web')}")
    lines.append(f"  Databases & Utils: {_skill_list(skills, 'databases_utilities')}")
    lines.append(f"  Frameworks: {_skill_list(skills, 'frameworks_libraries')}")
    lines.append(f"  Domains: {_skill_list(skills, 'core_domains')}")

    return "\n".join(lines)


def _skill_list(skills: dict, key: str) -> str:
    """Render one skill category as a comma-separated string.

    Accepts either a list or an already-joined string. ", ".join() on a plain
    string would quietly explode it into characters ("Python" -> "P, y, t..."),
    feeding Gemini nonsense instead of failing.
    """
    value = skills.get(key) or []
    if isinstance(value, str):
        return value
    return ", ".join(str(v) for v in value)
