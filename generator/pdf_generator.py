"""
PDF Generator — fills the LaTeX Jinja2 template and compiles to PDF.
"""

import logging
import os
import shutil
import subprocess
import tempfile

import jinja2

from config import Config

logger = logging.getLogger(__name__)


def create_jinja_env() -> jinja2.Environment:
    """Create a Jinja2 environment with LaTeX-safe custom delimiters.

    Uses \\VAR{} for variables and \\BLOCK{} for block statements,
    which look like LaTeX commands and avoid delimiter conflicts.
    """
    template_dir = os.path.dirname(Config.LATEX_TEMPLATE_PATH)
    return jinja2.Environment(
        block_start_string=r"\BLOCK{",
        block_end_string="}",
        variable_start_string=r"\VAR{",
        variable_end_string="}",
        comment_start_string=r"\#{",
        comment_end_string="}",
        line_statement_prefix="%%",
        line_comment_prefix="%#",
        trim_blocks=True,
        autoescape=False,
        loader=jinja2.FileSystemLoader(template_dir),
    )


def sanitize_latex(text: str) -> str:
    """Safely escape special LaTeX characters in text."""
    if not isinstance(text, str):
        return text
    # First unescape previously escaped chars to avoid double-escaping
    s = text.replace(r'\%', '%').replace(r'\&', '&').replace(r'\#', '#').replace(r'\_', '_').replace(r'\$', '$')
    # Now cleanly escape each one
    s = s.replace('&', r'\&')
    s = s.replace('%', r'\%')
    s = s.replace('$', r'\$')
    s = s.replace('#', r'\#')
    s = s.replace('_', r'\_')
    return s


def sanitize_context_data(data):
    """Recursively sanitize all strings in a nested dictionary/list for LaTeX."""
    if isinstance(data, str):
        return sanitize_latex(data)
    elif isinstance(data, list):
        return [sanitize_context_data(item) for item in data]
    elif isinstance(data, dict):
        return {k: sanitize_context_data(v) for k, v in data.items()}
    return data


def generate_pdf(tailored_data: dict, personal_info: dict) -> str:
    """Generate a PDF from tailored resume data.

    Args:
        tailored_data: The tailored resume JSON from the Gemini agent.
        personal_info: Personal contact info from the master resume.

    Returns:
        str: Absolute path to the generated PDF file.

    Raises:
        RuntimeError: If LaTeX compilation fails.
        FileNotFoundError: If pdflatex is not installed.
    """
    # Find pdflatex executable
    pdflatex_cmd = _find_pdflatex()
    if not pdflatex_cmd:
        raise FileNotFoundError(
            "pdflatex not found. Install TeX Live:\n"
            "  Ubuntu/Debian: sudo apt-get install texlive-latex-base texlive-latex-extra texlive-fonts-recommended\n"
            "  macOS: brew install --cask mactex-no-gui\n"
            "  Windows: Install MiKTeX from https://miktex.org/download"
        )

    # Build template context with sanitized data
    context = {
        "personal": sanitize_context_data(personal_info),
        "summary": sanitize_context_data(tailored_data.get("summary", "")),
        "education": sanitize_context_data(tailored_data.get("education", [])),
        "publications": sanitize_context_data(tailored_data.get("publications", [])),
        "experience": sanitize_context_data(tailored_data.get("experience", [])),
        "projects": sanitize_context_data(tailored_data.get("projects", [])),
        "certifications": sanitize_context_data(tailored_data.get("certifications", [])),
        "skills": sanitize_context_data(tailored_data.get("skills", {})),
    }

    # Render the LaTeX template
    env = create_jinja_env()
    template = env.get_template("resume_template.tex")
    rendered_latex = template.render(**context)

    # Generate filename from metadata
    metadata = tailored_data.get("metadata", {})
    company = _safe_filename(metadata.get("company", "Unknown"))
    role = _safe_filename(metadata.get("role", "Resume"))

    # Create output directory
    os.makedirs(Config.OUTPUT_DIR, exist_ok=True)

    # Compile in a temporary directory to avoid cluttering the project
    with tempfile.TemporaryDirectory() as tmpdir:
        tex_path = os.path.join(tmpdir, "resume.tex")

        # Write rendered LaTeX
        with open(tex_path, "w", encoding="utf-8") as f:
            f.write(rendered_latex)

        # Build pdflatex command arguments
        cmd = [pdflatex_cmd, "-interaction=nonstopmode", "-halt-on-error"]
        if "miktex" in pdflatex_cmd.lower():
            cmd.append("--enable-installer")
        cmd.append("resume.tex")

        # Run pdflatex twice (for references/layout to settle)
        for pass_num in range(2):
            logger.info(f"pdflatex pass {pass_num + 1}/2...")
            try:
                result = subprocess.run(
                    cmd,
                    cwd=tmpdir,
                    capture_output=True,
                    text=True,
                    timeout=180,
                )
            except subprocess.TimeoutExpired:
                debug_tex = os.path.join(Config.OUTPUT_DIR, "debug_failed.tex")
                shutil.copy2(tex_path, debug_tex)
                logger.error(f"pdflatex timed out after 180 seconds on pass {pass_num + 1}")
                raise RuntimeError(
                    f"LaTeX compilation timed out after 180s. Debug file saved to {debug_tex}."
                )

            if result.returncode != 0:
                # Save the .tex file for debugging
                debug_tex = os.path.join(Config.OUTPUT_DIR, "debug_failed.tex")
                shutil.copy2(tex_path, debug_tex)

                logger.error(f"pdflatex failed (pass {pass_num + 1}):")
                logger.error(result.stdout[-2000:] if result.stdout else "No stdout")
                logger.error(result.stderr[-1000:] if result.stderr else "No stderr")

                raise RuntimeError(
                    f"LaTeX compilation failed. Debug file saved to {debug_tex}.\n"
                    f"Error: {_extract_latex_error(result.stdout)}"
                )

        # Copy the PDF to the output directory
        pdf_src = os.path.join(tmpdir, "resume.pdf")
        pdf_dest = os.path.join(Config.OUTPUT_DIR, f"Resume_{company}_{role}.pdf")

        if not os.path.exists(pdf_src):
            raise RuntimeError("pdflatex ran but no PDF was produced.")

        shutil.copy2(pdf_src, pdf_dest)
        logger.info(f"PDF generated: {pdf_dest}")

    return pdf_dest


def render_latex_only(tailored_data: dict, personal_info: dict) -> str:
    """Render the LaTeX source without compiling (useful for debugging).

    Returns:
        str: The rendered LaTeX source code.
    """
    context = {
        "personal": personal_info,
        "summary": tailored_data.get("summary", ""),
        "education": tailored_data.get("education", []),
        "publications": tailored_data.get("publications", []),
        "experience": tailored_data.get("experience", []),
        "projects": tailored_data.get("projects", []),
        "certifications": tailored_data.get("certifications", []),
        "skills": tailored_data.get("skills", {}),
    }

    env = create_jinja_env()
    template = env.get_template("resume_template.tex")
    return template.render(**context)

def _find_pdflatex() -> str | None:
    """Find the pdflatex executable.

    Checks PATH first, then falls back to known install locations on Windows.
    """
    # Check PATH first
    path = shutil.which("pdflatex")
    if path:
        return path

    # Check known MiKTeX install locations on Windows
    import sys
    if sys.platform == "win32":
        home = os.path.expanduser("~")
        candidates = [
            os.path.join(home, "AppData", "Local", "Programs", "MiKTeX", "miktex", "bin", "x64", "pdflatex.exe"),
            os.path.join("C:\\", "Program Files", "MiKTeX", "miktex", "bin", "x64", "pdflatex.exe"),
            os.path.join("C:\\", "Program Files (x86)", "MiKTeX", "miktex", "bin", "x64", "pdflatex.exe"),
        ]
        for candidate in candidates:
            if os.path.isfile(candidate):
                logger.info(f"Found pdflatex at: {candidate}")
                return candidate

    return None


def _safe_filename(text: str) -> str:
    """Convert text to a safe filename component."""
    import re
    safe = re.sub(r"[^\w\s-]", "", text)
    safe = re.sub(r"[\s]+", "_", safe)
    return safe[:40].strip("_") or "Unknown"


def _extract_latex_error(log_output: str) -> str:
    """Extract the meaningful error message from pdflatex output."""
    if not log_output:
        return "Unknown LaTeX error (no output)"

    lines = log_output.split("\n")
    error_lines = []
    capture = False
    for line in lines:
        if line.startswith("!"):
            capture = True
        if capture:
            error_lines.append(line)
            if len(error_lines) >= 5:
                break

    return "\n".join(error_lines) if error_lines else "Check debug_failed.tex for details"
