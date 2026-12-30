# Resume Tailor Bot

An AI-powered job application assistant driven from Telegram. Send it a job
description and it tailors your resume to that specific role, compiles a
one-page PDF, stores it on Google Drive, fills in the application form, and
records the application.

## Workflow

```
Telegram message (JD + apply link)
            ↓
    Request check (is this a JD?)
            ↓
    Fetch master resume
            ↓
    AI Agent + Gemini  →  tailor resume for this job
            ↓
    Generate PDF (LaTeX)
            ↓
    Upload to Google Drive
            ↓
    ┌───────────────────┬────────────────────┐
    ↓                                        ↓
Puppeteer Auto-Apply              Submit Job Application
(fills the form,                  (POSTs the application
 screenshots it)                   record to a webhook)
```

The two final steps run **in parallel** as independent branches — neither can
block the other, and a failure in either one still returns your resume.

## What each step does

1. **Telegram trigger** — you paste a job description into the chat.
2. **Request check** — rejects anything that isn't a JD (needs 100+ characters
   and at least 3 job-related keywords).
3. **Fetch master resume** — loads `resume/master_resume.json`, the single
   source of your complete skills, projects, education and experience.
4. **AI Agent + Gemini** — rewrites the summary and bullets, reorders sections
   by relevance, and mirrors the JD's keywords for ATS matching. It selects
   only from the master resume and never fabricates anything.
5. **Generate PDF** — renders a LaTeX template and compiles it with `pdflatex`.
6. **Upload to Google Drive** — stores the tailored resume and returns a
   shareable link.
7. **Puppeteer auto-apply** — opens the application page, fills your contact
   details, attaches the PDF, and sends you a screenshot to review.
8. **Submit job application** — POSTs the application record as JSON to a
   configured endpoint (an ATS integration, job tracker, or n8n/Zapier webhook).

## Prerequisites

| Requirement | Purpose |
|---|---|
| Python 3.12+ | the bot itself |
| Node.js 18+ | Puppeteer auto-apply |
| MiKTeX or TeX Live (`pdflatex`) | PDF generation |
| Telegram bot token | from [@BotFather](https://t.me/BotFather) |
| Gemini API key | from [Google AI Studio](https://aistudio.google.com/apikey) |

Installing LaTeX:

- **Windows** — [MiKTeX](https://miktex.org/download)
- **macOS** — `brew install --cask mactex-no-gui`
- **Ubuntu/Debian** — `sudo apt-get install texlive-latex-base texlive-latex-extra texlive-fonts-recommended`

## Setup

**1. Install Python dependencies**

```bash
pip install -r requirements.txt
```

**2. Install the Puppeteer dependency**

```bash
cd autoapply && npm install && cd ..
```

**3. Create your `.env`**

```bash
cp .env.example .env
```

Fill in `TELEGRAM_BOT_TOKEN` and `GEMINI_API_KEY` at minimum. Every other
setting is optional — leave it blank and that feature reports as "skipped"
rather than failing.

> `.env` and `service_account.json` hold live credentials and are listed in
> `.gitignore`. Keep them out of version control.

**4. Fill in your master resume**

Put your details in `resume/master_resume.json` — personal info, education,
experience, projects, certifications and skills. The AI selects from this file
and nothing else, so anything missing here can never appear on a tailored
resume.

**5. (Optional) Connect Google Drive**

Create a service account in Google Cloud, download its JSON key to
`service_account.json`, set `GOOGLE_DRIVE_FOLDER_ID` in `.env`, and share that
Drive folder with the service account's email address.

## Running

```bash
python main.py
```

```
  Resume Tailor Bot — Starting Up
  Google Drive:  Enabled
  Mode:          Polling
Starting in polling mode (local development)...
```

Stop with **Ctrl+C**. Telegram permits only one poller per bot token, so a
second instance will fail with a "Conflict" error — stop the first one.

## Using it

Open your bot in Telegram and send:

| Command | Effect |
|---|---|
| `/start` | welcome message |
| `/help` | usage instructions |
| `/status` | shows which integrations are configured |

Then paste a job description, with the application link on its own line:

```
Machine Learning Intern — Acme Corp
We're looking for someone with Python, scikit-learn and NLP experience.
Requirements: currently pursuing a Bachelor's in CS...

Apply: https://jobs.example.com/apply/123
```

The bot reports progress through five steps and returns the tailored PDF plus
a screenshot of the filled application form.

If no link is present, the first URL in the message is used; with no URL at
all, auto-apply is skipped and the rest of the pipeline still runs.

## Configuration

All settings live in `.env`.

### Required

| Variable | Description |
|---|---|
| `TELEGRAM_BOT_TOKEN` | your bot token from @BotFather |
| `GEMINI_API_KEY` | your Google AI Studio API key |

### Google Drive (optional)

| Variable | Description |
|---|---|
| `GOOGLE_SERVICE_ACCOUNT_JSON` | path to the service account key |
| `GOOGLE_DRIVE_FOLDER_ID` | destination folder ID |

### Puppeteer auto-apply

| Variable | Default | Description |
|---|---|---|
| `AUTO_APPLY_ENABLED` | `true` | turn the branch on or off |
| `AUTO_APPLY_SUBMIT` | `false` | `false` fills and screenshots; `true` also clicks Submit |
| `AUTO_APPLY_HEADLESS` | `true` | set `false` to watch the browser work |
| `AUTO_APPLY_TIMEOUT` | `90` | per-page timeout in seconds |
| `PUPPETEER_EXECUTABLE_PATH` | *(unset)* | use a system Chromium instead of the bundled one |

**`AUTO_APPLY_SUBMIT=false` is the safe default.** The bot fills the form and
sends you a screenshot so you can submit yourself. Setting it to `true` sends
real applications, so enable it only once you trust the behavior on a given
site.

Auto-apply stops on its own and tells you when it hits a CAPTCHA, a login wall,
or a page with no recognizable form. It fills only your own identity fields and
skips free-text questions and fields about other people or companies.

### Submit job application (optional)

| Variable | Description |
|---|---|
| `JOB_APPLICATION_WEBHOOK_URL` | endpoint that receives the application JSON |
| `JOB_APPLICATION_WEBHOOK_TOKEN` | sent as `Authorization: Bearer <token>` |

The payload contains the company, role, match score, your contact details, the
Drive link and the application URL. Leave the URL blank to skip this branch.

### Other

| Variable | Description |
|---|---|
| `WEBHOOK_URL` | set for production; switches polling → webhook mode |
| `PORT` | webhook listen port (default `8080`) |
| `AUTHORIZED_USERS` | comma-separated Telegram user IDs; empty allows everyone |

## Project structure

```
main.py                              entry point — polling or webhook mode
config.py                            environment configuration
bot/
  telegram_handler.py                commands and pipeline orchestration
  drive/google_drive_upload.py       Google Drive upload
agent/
  resume_tailor.py                   Gemini tailoring agent and prompt
generator/
  pdf_generator.py                   Jinja2 → LaTeX → PDF
  templates/resume_template.tex      the resume layout
application/
  auto_apply.py                      runs the Puppeteer script
  submit_application.py              POSTs the application record
autoapply/
  auto_apply.js                      Puppeteer form filler
resume/
  master_resume.json                 your complete resume data
  master_resume.py                   loading and text conversion
utils/
  jd_parser.py                       JD validation and URL extraction
output/                              generated PDFs and screenshots
```

## Docker

The image bundles LaTeX, Node.js and Chromium:

```bash
docker build -t resume-tailor .
docker run --env-file .env resume-tailor
```

## Deploying

Set `WEBHOOK_URL` to your public HTTPS URL and the bot switches from polling to
webhook mode automatically, listening on `PORT`. This is the Cloud Run setup —
the container already reads Cloud Run's `PORT` variable.

## Troubleshooting

**"pdflatex not found"** — install LaTeX (see Prerequisites). On Windows the
bot also checks the standard MiKTeX install locations, not just `PATH`.

**"Conflict: terminated by other getUpdates request"** — another instance of
the bot is already polling. Stop it first.

**LaTeX compilation failed** — the rendered `.tex` is saved to
`output/debug_failed.tex` so you can compile it by hand and see the error.

**Drive upload fails** — confirm the target folder is shared with the service
account's email address, which is listed in `service_account.json`.

**Auto-apply reports "no form found"** — the site's form wasn't recognizable.
Application portals vary enormously; apply manually for that one.

**"Puppeteer is not installed"** — run `npm install` inside `autoapply/`.
