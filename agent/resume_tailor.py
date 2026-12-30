"""
Gemini-powered resume tailoring agent.

Takes a master resume + job description and produces a tailored resume
optimized for ATS and the specific role.
"""

import json
import logging
import re

from google import genai
from google.genai import types

from config import Config

logger = logging.getLogger(__name__)

# gemini-2.5-flash counts internal reasoning tokens against the output budget,
# so a tight cap can truncate the JSON mid-string and look like a model fault.
MAX_OUTPUT_TOKENS = 16384

GEMINI_MODEL = "gemini-2.5-flash"

# ── System prompt for the resume tailoring agent ──────────────────────────
SYSTEM_PROMPT = """\
You are an expert professional resume writer and ATS (Applicant Tracking System) \
optimization specialist. Your task is to tailor a candidate's master resume to \
perfectly match a specific job description.

## YOUR RULES — FOLLOW STRICTLY

1. **Truthfulness**: NEVER fabricate experience, skills, projects, or credentials. \
   Only use information from the provided master resume.
2. **Keyword Optimization**: Naturally incorporate keywords from the job description \
   into the summary, bullet points, and skills. Mirror the JD's language.
3. **Relevance Ordering**: Reorder experiences, projects, and skills so the most \
   relevant items appear first.
4. **Bullet Rewriting**: Rewrite bullet points to emphasize aspects that match the \
   JD. Use strong action verbs. Quantify achievements where possible.
5. **Summary Tailoring**: Rewrite the professional summary to directly address \
   the target role and company needs.
6. **Section Selection**: Include ALL education entries. For other sections, \
   include only the most relevant items. Omit a section entirely if nothing \
   is relevant (e.g., omit Publications if the role is purely frontend).
7. **Skill Reordering**: Put the most JD-relevant skills first in each category.
8. **Single Page**: The resume MUST fit on one page. Limit bullet points to \
   2-3 per entry. Include at most 2-3 projects and 2-3 certifications.
9. **Plain Text Only**: Write every text value as plain, unescaped prose. Do \
   NOT emit backslashes, LaTeX commands, or escape sequences of any kind — \
   write “R&D”, “20% growth” and “core_domains” literally. The pipeline \
   escapes them for LaTeX afterwards. Use single quotes, never double \
   quotes, inside text.
10. **Do NOT include the personal info section** — it's handled by the template.

## OUTPUT FORMAT — RETURN ONLY VALID JSON, NO MARKDOWN FENCES

Return a single JSON object with exactly this structure:

{
  "metadata": {
    "company": "Company Name",
    "role": "Job Title",
    "match_score": 85,
    "key_matches": ["skill1", "skill2", "skill3"]
  },
  "summary": "Tailored professional summary (2-3 sentences)...",
  "education": [
    {
      "institution": "...",
      "location": "...",
      "degree": "...",
      "dates": "..."
    }
  ],
  "publications": [
    {
      "venue": "...",
      "venue_type": "...",
      "title": "...",
      "dates": "...",
      "bullets": ["...", "..."]
    }
  ],
  "experience": [
    {
      "company": "...",
      "location": "...",
      "title": "...",
      "dates": "...",
      "bullets": ["...", "..."]
    }
  ],
  "projects": [
    {
      "name": "...",
      "tech_stack": "Tech Stack: ...",
      "bullets": ["...", "..."]
    }
  ],
  "certifications": [
    {
      "title": "...",
      "description": "..."
    }
  ],
  "skills": {
    "languages_web": "Python, JavaScript, ReactJS, ...",
    "databases_utilities": "SQL Server, Git, ...",
    "frameworks_libraries": "NumPy, Pandas, ...",
    "core_domains": "Machine Learning, NLP, ..."
  }
}

IMPORTANT: The "skills" values must be STRINGS (comma-separated), not arrays.
IMPORTANT: Return ONLY the JSON object. No explanation, no markdown, no code fences.
IMPORTANT: The output must parse with a strict JSON parser. Any double quote
or backslash inside a text value must be escaped (\\" and \\\\).
"""


def tailor_resume(
    master_resume_text: str,
    job_description: str,
    master_data: dict | None = None,
) -> dict:
    """Use Gemini to tailor the master resume for a specific job description.

    Args:
        master_resume_text: Plain text representation of the master resume.
        job_description: The raw job description text.
        master_data: The parsed master resume. When supplied, any skill the
            model invented is dropped from the output -- see
            ``_drop_fabricated_skills``.

    Returns:
        dict: Tailored resume data matching the output schema.

    Raises:
        ValueError: If Gemini returns invalid or unparseable output.
        Exception: If the API call fails.
    """
    client = genai.Client(api_key=Config.GEMINI_API_KEY)

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_PROMPT,
        temperature=0.4,  # Low temp for consistent, professional output
        top_p=0.95,
        max_output_tokens=MAX_OUTPUT_TOKENS,
        response_mime_type="application/json",
    )

    user_prompt = f"""## MASTER RESUME (all candidate data — select from this):

{master_resume_text}

---

## JOB DESCRIPTION (tailor the resume for this):

{job_description}

---

Now produce the tailored resume JSON. Remember:
- Only use information from the master resume above
- Optimize for ATS keyword matching with this JD
- Keep it to one page (2-3 bullets per entry, 2-3 projects max)
- Write plain, unescaped text; the pipeline handles LaTeX escaping
"""

    logger.info("Sending resume tailoring request to Gemini...")

    raw_text = _generate(client, user_prompt, config)

    # Parse the JSON response, asking Gemini to repair it if it came back broken
    try:
        tailored = _parse_response(raw_text)
    except ValueError:
        logger.warning("Gemini returned unparseable JSON - requesting a repair pass...")
        tailored = _parse_response(_request_json_repair(client, raw_text))

    # Validate required sections exist
    _validate_output(tailored)

    # Enforce prompt rule 1 (never fabricate) where it is machine-checkable
    if master_data:
        _drop_fabricated_skills(tailored, master_data)

    logger.info(
        "Resume tailored successfully. Match score: %s, Company: %s, Role: %s",
        tailored.get("metadata", {}).get("match_score", "N/A"),
        tailored.get("metadata", {}).get("company", "N/A"),
        tailored.get("metadata", {}).get("role", "N/A"),
    )

    return tailored


def _generate(client, prompt: str, config) -> str:
    """Call Gemini and return the response text.

    Raises:
        ValueError: If the model returns nothing usable -- an empty body, a
            safety block, or output truncated by the token limit. These are
            reported distinctly because retrying helps only in the last case.
    """
    try:
        response = client.models.generate_content(
            model=GEMINI_MODEL, contents=prompt, config=config
        )
    except Exception as e:
        logger.error(f"Gemini API call failed: {e}")
        raise

    candidates = response.candidates or []
    finish_reason = getattr(candidates[0], "finish_reason", None) if candidates else None

    if finish_reason is not None and str(finish_reason).endswith("MAX_TOKENS"):
        raise ValueError(
            f"Gemini output was truncated at the {MAX_OUTPUT_TOKENS}-token limit. "
            "Shorten the master resume or raise MAX_OUTPUT_TOKENS."
        )

    text = (response.text or "").strip()
    if not text:
        blocked = getattr(getattr(response, "prompt_feedback", None), "block_reason", None)
        if blocked:
            raise ValueError(f"Gemini blocked the request (reason: {blocked}).")
        raise ValueError(
            f"Gemini returned an empty response (finish_reason: {finish_reason})."
        )

    return text


def _parse_response(raw_text: str) -> dict:
    """Parse the Gemini response text into a dict.

    Handles cases where the model wraps output in markdown code fences,
    trailing commas, and other common JSON issues from LLM output.
    """
    text = _clean_json_text(raw_text)

    # A LaTeX command such as \textbf{x} starts with a valid JSON escape (\t),
    # so json.loads would accept it and silently return a tab. Repair first.
    if _LATEX_COMMAND_RE.search(text):
        logger.warning("LaTeX command found in Gemini JSON - repairing escapes")
        text = _repair_strings(text)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try fixing common issues: trailing commas, control characters
    fixed = _fix_common_json_issues(text)
    try:
        return json.loads(fixed)
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse Gemini output as JSON: {e}")
        _dump_raw_output(raw_text)
        raise ValueError(
            f"Gemini returned invalid JSON. Parse error: {e}"
        ) from e


def _clean_json_text(raw_text: str) -> str:
    """Strip markdown fences and extra whitespace from LLM JSON output."""
    text = raw_text.strip()

    # Remove markdown code fences (```json ... ``` or ``` ... ```)
    if text.startswith("```"):
        lines = text.split("\n")
        # Remove first line and last line if it's just ```
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines)

    # Drop any prose before the first brace or after the last one
    start = text.find("{")
    end = text.rfind("}")
    if start > 0 or (end != -1 and end < len(text) - 1):
        if start != -1 and end > start:
            text = text[start:end + 1]

    return text.strip()


# A backslash-letter-word followed by "{" is a LaTeX command, never a JSON
# escape -- \textbf{x}, \frac{a}{b}, \begin{itemize}.
_LATEX_COMMAND_RE = re.compile(r"\\[a-zA-Z]+\{")

# Characters that may legally follow a backslash inside a JSON string.
_VALID_ESCAPES = set('"\\/bfnrtu')

# Characters that may legally follow a string's closing quote.
_AFTER_STRING = set(",:}]")


def _fix_common_json_issues(text: str) -> str:
    """Attempt to fix common JSON issues produced by LLMs."""
    # Remove trailing commas before } or ]
    text = re.sub(r",\s*([}\]])", r"\1", text)

    # Remove control characters (except newlines and tabs)
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)

    return _repair_strings(text)


def _repair_strings(text: str) -> str:
    """Repair the string literals inside an otherwise well-formed JSON blob.

    Fixes the three things Gemini gets wrong most often, all of which only
    occur *inside* a string value:

    * stray backslashes from LaTeX fragments (``\\&``, ``\\textbf{}``), which
      are not valid JSON escapes;
    * unescaped double quotes, e.g. ``"built the "fast path" service"``;
    * literal newlines and tabs, which JSON requires as ``\\n`` / ``\\t``.
    """
    out = []
    in_string = False
    i = 0
    n = len(text)

    while i < n:
        char = text[i]

        if not in_string:
            out.append(char)
            if char == '"':
                in_string = True
            i += 1
            continue

        if char == "\\":
            nxt = text[i + 1] if i + 1 < n else ""
            if nxt in _VALID_ESCAPES and not _LATEX_COMMAND_RE.match(text, i):
                out.append(char)
                out.append(nxt)
                i += 2
            else:
                # Lone backslash (LaTeX leftovers) -> escape it
                out.append("\\\\")
                i += 1
            continue

        if char == '"':
            if _closes_string(text, i):
                in_string = False
                out.append(char)
            else:
                out.append('\\"')
            i += 1
            continue

        if char == "\n":
            out.append("\\n")
        elif char == "\t":
            out.append("\\t")
        else:
            out.append(char)
        i += 1

    return "".join(out)


def _closes_string(text: str, idx: int) -> bool:
    """True if the quote at ``idx`` really ends the string it sits in.

    A genuine closing quote is followed only by whitespace and then one of
    ``, : } ]``; anything else means the quote was embedded in the text.
    """
    j = idx + 1
    while j < len(text) and text[j] in " \t\r\n":
        j += 1
    return j >= len(text) or text[j] in _AFTER_STRING


def _request_json_repair(client, broken_text: str) -> str:
    """Ask Gemini to re-emit its own malformed output as strict JSON."""
    prompt = (
        "The text below was meant to be a single JSON object but does not "
        "parse. Return the SAME content as one strictly valid JSON object: "
        "escape any double quote or backslash inside a text value, remove "
        "trailing commas, and change nothing else. Return only the JSON.\n\n"
        f"{broken_text}"
    )
    # No system instruction here: this call repairs text, it does not tailor.
    repair_config = types.GenerateContentConfig(
        temperature=0.0,
        max_output_tokens=MAX_OUTPUT_TOKENS,
        response_mime_type="application/json",
    )
    try:
        return _generate(client, prompt, repair_config)
    except ValueError:
        raise
    except Exception as e:
        logger.error(f"JSON repair request failed: {e}")
        raise ValueError(
            f"Gemini returned invalid JSON and the repair attempt failed: {e}"
        ) from e


def _dump_raw_output(raw_text: str) -> None:
    """Save unparseable model output so the failure can be inspected."""
    import os

    try:
        os.makedirs(Config.OUTPUT_DIR, exist_ok=True)
        path = os.path.join(Config.OUTPUT_DIR, "debug_gemini_raw.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(raw_text)
        logger.error(f"Raw Gemini output saved to {path}")
    except OSError as e:
        logger.error(f"Could not save raw Gemini output: {e}")


def _validate_output(data: dict) -> None:
    """Validate that the tailored resume has the required sections."""
    required = ["summary", "education", "skills"]
    missing = [k for k in required if k not in data or not data[k]]
    if missing:
        raise ValueError(
            f"Tailored resume is missing required sections: {', '.join(missing)}"
        )

    # Ensure skills are strings, not lists
    skills = data.get("skills", {})
    for key, value in skills.items():
        if isinstance(value, list):
            data["skills"][key] = ", ".join(value)


def _drop_fabricated_skills(data: dict, master_data: dict) -> None:
    """Remove skills from the tailored output that the master resume lacks.

    Rule 1 of the system prompt forbids fabrication, but the model still
    echoes skills straight out of the job description -- a JD asking for
    JavaScript reliably produced a 'JavaScript' entry that appears nowhere in
    the master resume. That is a false claim on a real resume, so it is
    stripped here rather than trusted to the prompt.

    Evidence is taken from the whole master resume, not just its skills
    section: a technology named only in a project's tech stack or an
    experience bullet is still genuinely the candidate's.
    """
    evidence = _evidence_sets(master_data)
    if not evidence:
        return

    for category, value in list((data.get("skills") or {}).items()):
        items = value.split(",") if isinstance(value, str) else (value or [])
        kept, dropped = [], []
        for item in items:
            item = " ".join(str(item).split())
            if not item:
                continue
            (kept if _is_backed(item, evidence) else dropped).append(item)
        if dropped:
            logger.warning(
                "Dropped unsupported skill(s) from %s: %s", category, ", ".join(dropped)
            )
        data["skills"][category] = ", ".join(kept)


def _evidence_sets(master_data: dict) -> list[set[str]]:
    """Token sets for every claim the master resume actually makes.

    Each string in the resume contributes its own token set, and a
    comma-separated string contributes one per item as well, so that
    'Tech Stack: Python, XGBoost, Flask, React' backs a bare 'Flask'.
    The personal section is skipped -- a name or email is not evidence.
    """
    strings: list[str] = []

    def walk(node):
        if isinstance(node, str):
            strings.append(node)
        elif isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            for key, item in node.items():
                if key != "personal":
                    walk(item)

    walk({k: v for k, v in master_data.items() if k != "personal"})

    sets = []
    for text in strings:
        tokens = _tokens(text)
        if tokens:
            sets.append(tokens)
        if "," in text:
            for part in text.split(","):
                part_tokens = _tokens(part)
                if part_tokens:
                    sets.append(part_tokens)
    return sets


def _is_backed(skill: str, evidence: list[set[str]]) -> bool:
    """True if some single master-resume claim accounts for ``skill``.

    A skill counts as backed when all of its words appear together in one
    claim. That accepts the shortenings the model makes legitimately ('Java'
    from 'Java (Core & OOP)', 'Agile' from 'Agile Methodologies') and
    technologies evidenced only in a project, while still rejecting a
    different technology that merely shares a prefix -- 'JavaScript' is not a
    subset of {java, core, oop}.
    """
    tokens = _tokens(skill)
    return bool(tokens) and any(tokens <= claim for claim in evidence)


def _tokens(text: str) -> set[str]:
    """Lowercased word set, punctuation discarded. 'C++'/'C#' survive."""
    return {w for w in re.split(r"[^a-z0-9+#]+", str(text).lower()) if w}
