# Project Guide — Agentic AI Resume Tailor & Auto-Apply Bot

A complete technical reference for this repository: what it is, how to run it,
how the code executes, where the data flows, and which functions matter.

Written against the working tree at commit `8444d90` (+ uncommitted changes), 2026-10-12.

---

## Table of Contents

1. [What This Project Does](#1-what-this-project-does)
2. [How to Run It](#2-how-to-run-it)
3. [Tech Stack](#3-tech-stack)
4. [System Architecture](#4-system-architecture)
5. [Important Files](#5-important-files)
6. [Code Execution Flow (Start to Finish)](#6-code-execution-flow-start-to-finish)
7. [Data Flow](#7-data-flow)
8. [API Architecture](#8-api-architecture)
9. [AI/ML Pipeline and "Training"](#9-aiml-pipeline-and-training)
10. [Important Functions and Classes](#10-important-functions-and-classes)
11. [Important Code Snippets](#11-important-code-snippets)
12. [Known Gaps and Failure Modes](#12-known-gaps-and-failure-modes)

---

## 1. What This Project Does

You paste a job description (JD) into a Telegram chat. The bot:

1. Validates that the message actually looks like a JD.
2. Loads your **master resume** (one JSON file — the single source of truth).
3. Asks **Gemini 2.5 Flash** to rewrite/reorder/select from that master resume so it
   matches the JD, returning strict JSON.
4. Renders that JSON into a **LaTeX** template and compiles a one-page PDF with `pdflatex`.
5. Uploads the PDF to **Google Drive** (OAuth 2.0) and returns a shareable link.
6. In parallel, runs two independent branches:
   - **Puppeteer auto-apply** — opens the application URL, fills identity fields,
     attaches the PDF, screenshots the page, optionally clicks Submit.
   - **Application submission** — POSTs a structured application record to a webhook
     (n8n / Zapier / ATS / job tracker).
7. Replies with the match score, key matched keywords, the Drive link, the PDF file,
   and a screenshot of the filled form.

The design principle throughout: **every optional integration degrades to `"skipped"`
instead of failing the pipeline.** Missing Node.js, missing Drive credentials, missing
webhook URL, missing apply link — you still get your tailored PDF.

---

## 2. How to Run It

### Prerequisites

| Requirement | Why | Check |
|---|---|---|
| Python 3.12+ | the bot | `python --version` |
| Node.js 18+ | Puppeteer auto-apply | `node --version` |
| MiKTeX (Windows) / TeX Live | `pdflatex` for PDF generation | `pdflatex --version` |
| Telegram bot token | from [@BotFather](https://t.me/BotFather) | — |
| Gemini API key | from [Google AI Studio](https://aistudio.google.com/apikey) | — |

### Setup (first time)

```bash
# 1. Python dependencies
python -m venv venv
venv\Scripts\activate            # Windows
# source venv/bin/activate       # macOS/Linux
pip install -r requirements.txt

# 2. Puppeteer (downloads a bundled Chrome, ~150 MB)
cd autoapply
npm install
cd ..

# 3. Environment file
copy .env.example .env           # Windows
# cp .env.example .env           # macOS/Linux
```

Then edit `.env` and set at minimum:

```ini
TELEGRAM_BOT_TOKEN=123456:ABC-your-token
GEMINI_API_KEY=your-gemini-key
```

### Fill in your master resume

Edit `resume/master_resume.json`. **This is the only hand-edited data file and nothing
validates it on save.** Always verify it parses after editing:

```bash
python -c "import json; json.load(open('resume/master_resume.json', encoding='utf-8')); print('valid')"
```

(This exact check exists because a corrupted paste into this file once broke the whole
bot — see `issuesreadme.md`, Issue 1.)

### Run

```bash
python main.py
```

Expected startup output:

```
============================================================
  Resume Tailor Bot — Starting Up
============================================================
  Google Drive:  Enabled
  Mode:          Polling
============================================================
Starting in polling mode (local development)...
```

Stop with **Ctrl+C**. Telegram allows only one poller per bot token — a second instance
dies with a `Conflict: terminated by other getUpdates request` error.

### Use it

In Telegram: `/start`, `/help`, `/status`, then paste a JD with the apply link on its
own line:

```
Machine Learning Intern — Acme Corp
We're looking for Python, scikit-learn and NLP experience.
Requirements: pursuing a Bachelor's in CS...

Apply: https://jobs.example.com/apply/123
```

### Optional: Google Drive

Download an **OAuth 2.0 Desktop app** client secret JSON from Google Cloud Console →
APIs & Services → Credentials, save it as `credentials.json`, then:

```ini
GOOGLE_OAUTH_CREDENTIALS_JSON=./credentials.json
GOOGLE_DRIVE_FOLDER_ID=1AbCdEf...
```

The first run opens a browser consent flow; the token persists to `token.json` and
auto-refreshes. (Service accounts no longer have Drive storage quota, which is why
OAuth user credentials are used — see the `bot/drive/google_drive_upload.py` docstring.)

### Optional: persistent browser login

Some portals (HackerEarth via Google SSO, etc.) require a login. Run once:

```bash
python -m application.login_setup https://accounts.google.com
```

Log in, close the window. Cookies persist in `CHROME_USER_DATA_DIR`
(default `./.chrome_profile`) and are reused by all future auto-apply runs.

### Deployment (webhook mode)

Set `WEBHOOK_URL` and the bot flips from polling to webhook automatically:

```bash
docker build -t resume-tailor .
docker run --env-file .env -p 8080:8080 resume-tailor
```

The Dockerfile bundles TeX Live, Node.js and system Chromium
(`PUPPETEER_EXECUTABLE_PATH=/usr/bin/chromium`, `PUPPETEER_SKIP_DOWNLOAD=true`).
Cloud Run's injected `PORT` is read by `Config.PORT`.

### Full configuration reference

| Variable | Default | Purpose |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | — | **required** |
| `GEMINI_API_KEY` | — | **required** |
| `GOOGLE_OAUTH_CREDENTIALS_JSON` | `""` | path to the OAuth client secret |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | `""` | legacy alternative |
| `GOOGLE_DRIVE_FOLDER_ID` | `""` | destination folder (accepts a pasted folder URL) |
| `WEBHOOK_URL` | `""` | set → webhook mode; empty → polling |
| `PORT` | `8080` | webhook listen port |
| `AUTO_APPLY_ENABLED` | `true` | toggle the Puppeteer branch |
| `AUTO_APPLY_SUBMIT` | `false` | **`true` sends real applications** |
| `AUTO_APPLY_HEADLESS` | `true` | `false` to watch the browser |
| `AUTO_APPLY_TIMEOUT` | `90` | per-page seconds |
| `PUPPETEER_EXECUTABLE_PATH` | `""` | system Chromium path |
| `CHROME_USER_DATA_DIR` | `./.chrome_profile` | persistent login profile |
| `JOB_APPLICATION_WEBHOOK_URL` | `""` | application-record POST target |
| `JOB_APPLICATION_WEBHOOK_TOKEN` | `""` | sent as `Authorization: Bearer` |
| `AUTHORIZED_USERS` | `""` (all) | comma-separated Telegram user IDs |

---

## 3. Tech Stack

### Runtime / language

| Layer | Technology | Where |
|---|---|---|
| Orchestration | Python 3.12 (`asyncio`) | everything except the browser |
| Browser automation | Node.js 18+ / Puppeteer 24 | `autoapply/auto_apply.js` |
| Document generation | LaTeX (`pdflatex`, MiKTeX/TeX Live) | `generator/` |

### Python dependencies (`requirements.txt`)

| Package | Role |
|---|---|
| `python-telegram-bot>=21.0` | async Telegram client, polling + webhook server |
| `google-generativeai>=0.8.0` | Gemini SDK (the LLM agent) |
| `google-api-python-client>=2.100.0` | Google Drive v3 API |
| `google-auth>=2.23.0` (+ `google-auth-oauthlib`) | OAuth 2.0 token handling |
| `jinja2>=3.1.0` | LaTeX templating with custom delimiters |
| `httpx>=0.27.0` | async HTTP for the webhook branch |
| `python-dotenv>=1.0.0` | `.env` loading |

### Node dependency (`autoapply/package.json`)

| Package | Role |
|---|---|
| `puppeteer@^24` | headless/headful Chrome driving, form filling, file upload, screenshots |

### External services

- **Telegram Bot API** — inbound trigger + outbound delivery
- **Google Gemini API** (`gemini-2.5-flash`) — the tailoring agent
- **Google Drive API v3** — PDF storage + public read link
- **Arbitrary webhook** — application record sink (n8n / Zapier / Make / ATS)

---

## 4. System Architecture

```
┌──────────────┐
│   Telegram   │  user pastes JD + "Apply: <url>"
└──────┬───────┘
       │ polling (getUpdates)  OR  webhook POST /webhook
       ▼
┌───────────────────────────────────────────────────────────────┐
│  main.py — mode selection + logging + config validation       │
└──────┬────────────────────────────────────────────────────────┘
       ▼
┌───────────────────────────────────────────────────────────────┐
│  bot/telegram_handler.py :: handle_message()   ORCHESTRATOR   │
│                                                               │
│  gate:  utils/jd_parser.is_valid_jd()                         │
│         utils/jd_parser.extract_application_url()             │
└──┬────────────────────────────────────────────────────────────┘
   │
   │ Step 1 ─────► resume/master_resume.py                         ┐
   │              load_master_resume()  →  dict                    │ local
   │              get_resume_text()     →  flat text for the LLM   ┘ filesystem
   │
   │ Step 2 ─────► agent/resume_tailor.py                          ┐
   │              tailor_resume(resume_text, jd)                   │ Gemini API
   │              → SYSTEM_PROMPT + user prompt → JSON mode        │ (network)
   │              → _parse_response / _repair_strings              │
   │              → _request_json_repair (2nd LLM call on failure) │
   │              → _validate_output                               ┘
   │
   │ Step 3 ─────► generator/pdf_generator.py                      ┐
   │              generate_pdf()                                   │ subprocess
   │              sanitize_context_data → Jinja2 → .tex            │ pdflatex ×2
   │              → output/Resume_<Company>_<Role>.pdf             ┘
   │
   │ Step 4 ─────► bot/drive/google_drive_upload.py                ┐
   │              upload_to_drive() → {id, name, link}             │ Drive API
   │              (failure is caught, pipeline continues)          ┘
   │
   │ Step 5 ─────► asyncio.gather(..., return_exceptions=True)
   │              ┌──────────────────────┬──────────────────────────┐
   │              ▼                      ▼                          │
   │   application/auto_apply.py   application/submit_application.py│
   │   → subprocess: node          → httpx POST JSON                │
   │     autoapply/auto_apply.js     to JOB_APPLICATION_WEBHOOK_URL │
   │     (stdin JSON → stdout JSON)                                 │
   │   → Puppeteer: fill, upload,                                   │
   │     screenshot, maybe submit                                   │
   │              └──────────────────────┴──────────────────────────┘
   ▼
┌───────────────────────────────────────────────────────────────┐
│  Telegram reply: summary + PDF document + form screenshot     │
└───────────────────────────────────────────────────────────────┘
```

### Architectural properties worth naming

- **Single orchestrator, no shared state.** `handle_message()` is the only place that
  knows the whole sequence. Every module below it is a pure-ish function taking data
  and returning data. There is no database, no queue, no session store.
- **Process isolation for the browser.** Puppeteer runs as a *child process* speaking
  JSON over stdin/stdout, not as an in-process library. This keeps a Chrome crash,
  hang, or memory blow-up from taking the bot down — `asyncio.wait_for` kills it and
  returns `{"status": "error"}`.
- **Fan-out with failure isolation.** Step 5's two branches run concurrently under
  `asyncio.gather(return_exceptions=True)`; `_as_result()` converts any raised
  exception into a result dict so one branch's failure never cancels the other.
- **Fail-soft layering.** Three distinct degradation mechanisms: config gates
  (`Config.drive_enabled()`), capability probes (`shutil.which("node")`,
  `node_modules/puppeteer` existence), and try/except around the Drive call.
- **Two-pass LaTeX compile** to settle layout and references.
- **Stateless by design** — the only persistent artifacts are `output/*.pdf`,
  `token.json`, and `.chrome_profile/`.

---

## 5. Important Files

### Core pipeline (read these first, in this order)

| File | Lines | What it is |
|---|---|---|
| `main.py` | 70 | **Entry point.** Config validation, logging setup, polling-vs-webhook branch. |
| `config.py` | 81 | `Config` class — all env vars, all paths, three capability predicates. |
| `bot/telegram_handler.py` | 313 | **The orchestrator.** Commands + the 5-step pipeline + error mapping. |
| `resume/master_resume.py` | ~100 | Loads and validates the master resume; flattens it to text for the LLM. |
| `agent/resume_tailor.py` | 380 | **The AI agent.** System prompt, Gemini call, and a hand-written JSON repair parser. |
| `generator/pdf_generator.py` | 247 | Jinja2 → LaTeX → PDF, LaTeX escaping, `pdflatex` discovery and invocation. |
| `generator/templates/resume_template.tex` | 126 | The one-page resume layout with `\VAR{}` / `\BLOCK{}` delimiters. |
| `utils/jd_parser.py` | ~150 | JD validation (keyword heuristic), apply-URL extraction, metadata fallback. |

### Integrations

| File | Lines | What it is |
|---|---|---|
| `bot/drive/google_drive_upload.py` | 145 | OAuth 2.0 credential lifecycle + resumable Drive upload + public permission. |
| `application/auto_apply.py` | 156 | Python-side Puppeteer runner: payload building, subprocess, login retry. |
| `autoapply/auto_apply.js` | 428 | **The form filler.** Field detection, matching rules, upload, submit, screenshot. |
| `application/submit_application.py` | 75 | Builds the application record and POSTs it with `httpx`. |
| `application/login_setup.py` | 115 | One-off visible-browser login to seed the persistent Chrome profile. |

### Data and config

| File | What it is |
|---|---|
| `resume/master_resume.json` | **Your data.** 7 top-level keys: `personal`, `summary`, `education`, `experience`, `projects`, `certifications`, `skills`. Hand-edited, unvalidated on write. |
| `.env` / `.env.example` | Secrets and feature flags. `.env` is gitignored. |
| `credentials.json` / `token.json` / `service_account.json` | Google auth artifacts. Gitignored. |
| `Dockerfile` | python:3.12-slim + TeX Live + Node + Chromium. |
| `requirements.txt`, `autoapply/package.json` | Dependency manifests. |

### Documentation

| File | What it is |
|---|---|
| `README.md` | User-facing setup and usage. |
| `issuesreadme.md` | 418-line post-mortem of six real failures — the best debugging artifact in the repo. Read it before changing the data path. |
| `projectguide.md` | This file. |

### Generated output

| Path | What lands there |
|---|---|
| `output/Resume_<Company>_<Role>.pdf` | the tailored resume |
| `output/Resume_..._application.png` | full-page screenshot of the filled form |
| `output/debug_failed.tex` | the rendered `.tex` when `pdflatex` fails — compile it by hand to see the error |
| `output/debug_gemini_raw.txt` | raw model output when JSON parsing fails |
| `.chrome_profile/` | persistent browser login session |

---

## 6. Code Execution Flow (Start to Finish)

### Phase 0 — Process start

**`main.py:70`** → `if __name__ == "__main__": main()`

1. `logging.basicConfig(...)` — single formatter at INFO.
2. `logging.getLogger("httpx").setLevel(WARNING)` — **deliberate**: httpx logs every
   request URL at INFO and Telegram embeds the bot token in the URL path, so leaving
   this at INFO would write the token into the logs on every poll (`main.py:23-25`).
3. `Config.validate()` → list of missing required keys. Non-empty ⇒ log each and
   `sys.exit(1)`.
4. Banner logs whether Drive is enabled and which mode is active.
5. `build_bot()` (`bot/telegram_handler.py:299`) constructs the `Application` and
   registers four handlers.
6. Branch on `Config.webhook_enabled()`:
   - **Webhook** → `app.run_webhook(listen="0.0.0.0", port=PORT, url_path="/webhook", webhook_url=f"{WEBHOOK_URL}/webhook")`
   - **Polling** → `app.run_polling(drop_pending_updates=True)` (drops the backlog so a
     restart doesn't replay old JDs)

### Phase 1 — Message arrives

PTB's dispatcher routes by handler type:

| Handler | Filter | Target |
|---|---|---|
| `CommandHandler("start")` | `/start` | `start_command` |
| `CommandHandler("help")` | `/help` | `help_command` |
| `CommandHandler("status")` | `/status` | `status_command` — renders live capability flags |
| `MessageHandler` | `filters.TEXT & ~filters.COMMAND` | **`handle_message`** |

### Phase 2 — `handle_message()` — the pipeline

`bot/telegram_handler.py:119`

```
 ├─ 0. AUTH GATE
 │     Config.AUTHORIZED_USERS non-empty and user.id not in it → "⛔ Unauthorized", return
 │
 ├─ 0b. JD GATE
 │     is_valid_jd(message_text)            utils/jd_parser.py
 │       len >= 100 chars  AND  >= 3 of 36 JD keywords present
 │     false → help message, return
 │
 ├─ post a status message (later edited in place 4 times — one live-updating bubble,
 │   not five separate messages)
 │
 ├─ extract_application_url(message_text)
 │     prefers a labelled line  ^Apply: https://...   (APPLY_LINE_PATTERN, group 6)
 │     else first URL in the message            (URL_PATTERN)
 │     else None → auto-apply branch is skipped
 │
 ├─ STEP 1  load_master_resume()        resume/master_resume.py
 │            FileNotFoundError if absent; ValueError if missing a required section
 │          get_resume_text(master_data) → flat labelled text block
 │          personal_info = master_data["personal"]
 │
 ├─ STEP 2  tailor_resume(resume_text, message_text)      agent/resume_tailor.py
 │            genai.configure(api_key=...)
 │            GenerativeModel("gemini-2.5-flash",
 │                            system_instruction=SYSTEM_PROMPT,
 │                            temperature=0.4, top_p=0.95,
 │                            max_output_tokens=8192,
 │                            response_mime_type="application/json")
 │            model.generate_content(user_prompt) → raw_text
 │            ┌ _parse_response(raw_text)
 │            │   _clean_json_text        strip ``` fences, slice first{..last}
 │            │   _LATEX_COMMAND_RE hit?  → _repair_strings
 │            │   json.loads → success? return
 │            │   _fix_common_json_issues (trailing commas, control chars) → _repair_strings
 │            │   still failing → _dump_raw_output + raise ValueError
 │            └ on ValueError: _request_json_repair(model, raw_text)   ← SECOND LLM CALL
 │                             then _parse_response again
 │            _validate_output: require summary/education/skills; coerce skill lists→strings
 │          → tailored_data dict,  metadata = {company, role, match_score, key_matches}
 │
 ├─ STEP 3  generate_pdf(tailored_data, personal_info)   generator/pdf_generator.py
 │            _find_pdflatex()  PATH → three MiKTeX locations → None ⇒ FileNotFoundError
 │            sanitize_context_data(...)  recursive LaTeX escaping of every string
 │            create_jinja_env()  \VAR{} / \BLOCK{} / \#{} / %% / %#
 │            template.render(**context) → rendered_latex
 │            tempfile.TemporaryDirectory(): write resume.tex
 │            for pass in 1..2:  subprocess.run([pdflatex, -interaction=nonstopmode,
 │                                               -halt-on-error, (--enable-installer), resume.tex],
 │                                              cwd=tmpdir, timeout=180)
 │              non-zero or timeout → copy tex to output/debug_failed.tex, raise RuntimeError
 │            copy resume.pdf → output/Resume_<Company>_<Role>.pdf
 │
 ├─ STEP 4  try: upload_to_drive(pdf_path)   bot/drive/google_drive_upload.py
 │            Config.drive_enabled() false → return None (silent skip)
 │            _get_credentials(): token.json valid → use;  expired+refresh_token → refresh;
 │                                else InstalledAppFlow.run_local_server(port=0) → save token
 │            files().create(resumable=True, supportsAllDrives=True) → {id, name, webViewLink}
 │            permissions().create(type=anyone, role=reader)   (warn-only on failure)
 │          except Exception → drive_error set, PIPELINE CONTINUES
 │
 ├─ STEP 5  asyncio.gather(apply_branch, submit_branch, return_exceptions=True)
 │          ┌─ BRANCH A  auto_apply(url, pdf_path, personal)   application/auto_apply.py
 │          │     gates: AUTO_APPLY_ENABLED, shutil.which("node"), node_modules/puppeteer
 │          │     _candidate_from_personal(): split name→first/last, http-prefix urls
 │          │     payload = {url, resumePath, candidate, submit, headless,
 │          │                screenshotPath, timeoutMs, executablePath, userDataDir}
 │          │     _run_script(payload, timeout=AUTO_APPLY_TIMEOUT*2+30)
 │          │       asyncio.create_subprocess_exec(node, auto_apply.js, pipes, cwd=autoapply/)
 │          │       write JSON to stdin, read LAST LINE of stdout as the result
 │          │       TimeoutError → proc.kill() → {"status": "error"}
 │          │     result.status == "login_needed" and userDataDir set?
 │          │       → re-run with headless=False, timeoutMs=120000, timeout=180
 │          │       → still login_needed ⇒ status "blocked"
 │          │
 │          │     ── inside autoapply/auto_apply.js ──
 │          │        puppeteer.launch({headless, executablePath, userDataDir, --no-sandbox...})
 │          │        page.goto(url, waitUntil=domcontentloaded) ; settle()
 │          │        hasFormFields() false → clickByText(APPLY_BUTTON_TEXT) ; settle()
 │          │        CAPTCHA_SELECTOR present      → "blocked"
 │          │        input[type=password] present  → "blocked" | "login_needed" | wait 120s
 │          │        else for each frame: fillFrame(frame, candidate, resumePath)
 │          │              describeFields()  tag + describe every visible input/textarea
 │          │              resume file input → handle.uploadFile(resumePath)
 │          │              matchField(descriptor) → FIELD_RULES in order, NOT_CANDIDATE veto
 │          │              click×3 then type(value, delay=15)
 │          │        filled empty → "no_form"
 │          │        submit=false → "filled"
 │          │        submit=true  → clickByText(SUBMIT_BUTTON_TEXT) ; settle(20s)
 │          │                       SUCCESS_TEXT in body → "submitted" else "submit_unconfirmed"
 │          │        page.screenshot(fullPage) ; browser.close() ; emit one JSON line
 │          │
 │          └─ BRANCH B  submit_application(metadata, personal, drive_result, ...)
 │                JOB_APPLICATION_WEBHOOK_URL unset → "skipped"
 │                httpx.AsyncClient(timeout=30).post(url, json=payload, headers=...)
 │                raise_for_status → HTTPStatusError / HTTPError both → "error" dict
 │
 ├─ _as_result(...) on both  — exception instances → {"status": "error", ...}
 │
 └─ FINAL REPLY
      summary text (company, role, match score, key matches, Drive link,
                    _status_icon(apply_result), _status_icon(submit_result))
      reply_document(pdf)
      reply_document(screenshot) if it exists
```

### Phase 3 — Error mapping

`handle_message` has three `except` arms, each producing a different user-facing message:

| Exception | Message | Typical real cause |
|---|---|---|
| `FileNotFoundError` | "Setup Error" | `master_resume.json` missing, `pdflatex` missing |
| `ValueError` | "Processing Error… The AI may have produced invalid output" | unparseable Gemini JSON **or** a required section missing **or** — importantly — a `json.JSONDecodeError` from the *master resume file*, because that is a `ValueError` subclass |
| `Exception` | "Unexpected Error" + type name | everything else; full traceback to the log |

> ⚠️ **That second row is a real trap**, documented as Issue 2 in `issuesreadme.md`:
> a corrupt `master_resume.json` reports itself as an AI failure because
> `load_master_resume()` sits inside the same `try` block as the Gemini call.

---

## 7. Data Flow

### The five representations the resume passes through

```
(1) resume/master_resume.json          nested dict, lists of skills
         │  load_master_resume()
         ▼
(2) dict in memory                     validated: personal/summary/education/skills present
         │  get_resume_text()
         ▼
(3) flat labelled text                 "NAME: ...\nEDUCATION:\n  - ...\n  • bullet"
         │                             skills lists joined with ", "
         │  tailor_resume()  ──────────► Gemini  ◄────── job description (raw Telegram text)
         ▼
(4) tailored JSON                      metadata + summary + sections, skills as STRINGS,
         │                             subset + reordered + rewritten, personal omitted
         │  sanitize_context_data() → Jinja2 render
         ▼
(5) LaTeX source → PDF bytes           output/Resume_<Company>_<Role>.pdf
```

**Schema shift between (1) and (4) — the thing to remember:**

| Field | Master resume (1) | Tailored output (4) |
|---|---|---|
| `skills.*` | **list** of strings | **comma-separated string** |
| `personal` | present | **absent** (the template supplies it from (2)) |
| `metadata` | absent | present (`company`, `role`, `match_score`, `key_matches`) |
| `experience[].keywords` | present (retrieval hints) | dropped |
| sections | complete set | relevant subset, reordered, possibly omitted |

`_validate_output()` enforces the skills-as-string rule defensively by joining any list
the model returns.

### Current master resume shape

```
personal            : name, location, phone, email, linkedin, github
summary             : str
education       [2] : institution, location, degree, dates, bullets
experience      [2] : company, location, title, dates, bullets, keywords
projects        [3] : name, tech_stack, dates, bullets, keywords
certifications  [5] : title, issuer, dates, keywords, description
skills          [4] : languages_web(5), databases_utilities(7),
                      frameworks_libraries(4), core_domains(8)
```

`publications` is **absent** from the current file; every consumer reads it with
`.get("publications", [])` and the template guards it with `\BLOCK{if publications}`,
so the section simply disappears. (The committed version of the file had one IEEE
paper — see the Option A/B table in `issuesreadme.md`.)

### Three escaping boundaries (where bugs live)

| Boundary | Hazard | Defense |
|---|---|---|
| Gemini → JSON parser | model emits `\textbf{x}`; `\t` is a *valid* JSON escape, so `json.loads` silently yields a TAB | `_LATEX_COMMAND_RE` detects `\word{` and `_repair_strings` doubles the backslash **before** parsing |
| JSON → LaTeX | `&  %  $  #  _` are LaTeX control chars | `sanitize_latex()` un-escapes then re-escapes, so double-escaping is impossible |
| Python → Telegram | `_`, `*`, `[` break legacy Markdown | `_md()` → `escape_markdown(version=1)` on all dynamic text |

### Data that leaves the machine

| Destination | Payload | Trigger |
|---|---|---|
| Gemini API | full master resume text + full JD | every message |
| Google Drive | the tailored PDF, made **public-read** | Drive configured |
| Application site | name, email, phone, LinkedIn, GitHub, location, PDF | apply URL present |
| Your webhook | metadata + full candidate contact block + Drive link | webhook URL set |

---

## 8. API Architecture

This project is an **API consumer and an event sink**, not an API provider. It exposes
exactly one HTTP surface.

### Inbound

| Surface | Mode | Detail |
|---|---|---|
| Telegram `getUpdates` long-poll | local dev | `app.run_polling(drop_pending_updates=True)`; one poller per token |
| `POST /webhook` on `0.0.0.0:$PORT` | production | the **only** server endpoint; body is a Telegram `Update` object; PTB registers the webhook URL with Telegram on startup |

There is no REST API, no auth middleware, no rate limiting. Access control is a single
in-list check against `Config.AUTHORIZED_USERS` at the top of `handle_message`.

### Outbound

**1. Gemini — `agent/resume_tailor.py`**

```
model   : gemini-2.5-flash
system  : SYSTEM_PROMPT (10 numbered rules + exact output schema)
config  : temperature 0.4 · top_p 0.95 · max_output_tokens 8192
          response_mime_type "application/json"   ← server-side JSON mode
calls   : 1 normally, 2 when the first response fails to parse (repair pass)
```

**2. Google Drive v3 — `bot/drive/google_drive_upload.py`**

```
auth    : OAuth 2.0 user credentials, scope https://www.googleapis.com/auth/drive
          token.json persisted + auto-refreshed; InstalledAppFlow on first run
POST    files().create(body={name, mimeType, parents},
                       media_body=MediaFileUpload(resumable=True),
                       fields="id, name, webViewLink",
                       supportsAllDrives=True)
POST    permissions().create(fileId, {type: "anyone", role: "reader"})   ← warn-only
```

The folder ID input is forgiving: a pasted
`https://drive.google.com/drive/folders/<ID>?usp=...` is reduced to `<ID>` by splitting
on `/folders/` then stripping query params.

**3. Application-record webhook — `application/submit_application.py`**

```http
POST {JOB_APPLICATION_WEBHOOK_URL}
Content-Type: application/json
Authorization: Bearer {JOB_APPLICATION_WEBHOOK_TOKEN}   (only if set)
```

```json
{
  "submitted_at": "2026-10-12T08:14:22.431+00:00",
  "company": "Acme Corp",
  "role": "Machine Learning Intern",
  "match_score": 87,
  "key_matches": ["Python", "scikit-learn", "NLP"],
  "application_url": "https://jobs.example.com/apply/123",
  "candidate": { "name": "...", "email": "...", "phone": "...",
                 "location": "...", "linkedin": "...", "github": "..." },
  "resume": { "filename": "Resume_Acme_Corp_Machine_Learning_Intern.pdf",
              "drive_file_id": "1AbC...", "drive_link": "https://drive.google.com/..." },
  "telegram_user_id": 123456789
}
```

Timeout 30 s. `HTTPStatusError` and `HTTPError` are both caught and converted to
`{"status": "error", ...}` — never raised into the orchestrator.

**4. The Node subprocess "API" — the project's own internal contract**

Not HTTP, but the most interesting interface here: a **one-shot JSON-over-stdio RPC**.

```
Python  ──stdin──►  {url, resumePath, candidate{...}, submit, headless,
                     screenshotPath, timeoutMs, executablePath, userDataDir}

Node    ──stdout─►  {status, message, filled[], resumeUploaded, submitted,
                     screenshot, finalUrl}            ← ONE line, read as lines[-1]
        ──stderr─►  human-readable progress (ignored unless stdout is empty)
```

`status` is a closed set of eight values, and each maps to an icon in Telegram:

| status | icon | meaning |
|---|---|---|
| `submitted` | ✅ | submit clicked **and** success text matched |
| `filled` | 📝 | fields filled, not submitted (the safe default) |
| `submit_unconfirmed` | ❔ | submit clicked, no confirmation text found |
| `skipped` | ⏭️ | branch disabled / no Node / no Puppeteer / no URL |
| `blocked` | 🚧 | CAPTCHA, or a login wall that couldn't be cleared |
| `no_form` | 🔍 | page reached but no recognizable form |
| `login_needed` | — | **internal only**: tells Python to relaunch visibly |
| `error` | ❌ | exception, crash, or timeout |

Reading `lines[-1]` rather than all of stdout is deliberate — it tolerates
Puppeteer/Chrome writing noise to stdout before the result line.

---

## 9. AI/ML Pipeline and "Training"

### There is no training

**Nothing in this repository is trained, fine-tuned, or fitted.** There are no model
weights, no dataset, no training loop, no loss function, no checkpoints, and no
`scikit-learn`/`torch`/`transformers` dependency. The entire "ML" is **zero-shot
prompting of a hosted LLM** — `gemini-2.5-flash` via `google-generativeai`.

This matters for how the project is described: it is **prompt-engineered inference with
a hand-written output-repair layer**, not machine learning in the trained-model sense.

### The inference pipeline

```
┌────────────────────────────────────────────────────────────────┐
│ RETRIEVAL (trivial)  — the entire master resume, no selection  │
│   get_resume_text(master_data) → one flat labelled text block  │
│   NOTE: `keywords` fields exist in the JSON but are NOT used   │
│         for retrieval — they are dropped by get_resume_text()  │
└───────────────────────────┬────────────────────────────────────┘
                            ▼
┌────────────────────────────────────────────────────────────────┐
│ PROMPT CONSTRUCTION                                            │
│   system_instruction = SYSTEM_PROMPT  (resume_tailor.py:18)    │
│     10 numbered rules:                                         │
│       1 truthfulness — never fabricate, master resume only     │
│       2 keyword optimization — mirror the JD's language        │
│       3 relevance ordering                                     │
│       4 bullet rewriting — action verbs, quantify              │
│       5 summary tailoring                                      │
│       6 section selection — ALL education, omit empty sections │
│       7 skill reordering                                       │
│       8 one page — 2-3 bullets/entry, ≤3 projects, ≤3 certs    │
│       9 plain text only — NO backslashes or LaTeX              │
│      10 omit personal info (the template owns it)              │
│     + the exact JSON schema, inline                            │
│   user_prompt = master resume text + "---" + JD + reminders    │
└───────────────────────────┬────────────────────────────────────┘
                            ▼
┌────────────────────────────────────────────────────────────────┐
│ GENERATION                                                     │
│   temperature 0.4    ← low, for consistent professional output  │
│   top_p 0.95                                                   │
│   max_output_tokens 8192                                       │
│   response_mime_type "application/json"  ← constrained decoding│
└───────────────────────────┬────────────────────────────────────┘
                            ▼
┌────────────────────────────────────────────────────────────────┐
│ OUTPUT REPAIR  (the most substantial engineering in the repo)  │
│   _clean_json_text      strip ``` fences, slice {...}          │
│   _LATEX_COMMAND_RE     detect \word{ — the silent-corruption  │
│                         case json.loads would ACCEPT           │
│   _repair_strings       char-by-char state machine over the    │
│                         string literals: escape lone           │
│                         backslashes, escape embedded quotes    │
│                         (via _closes_string lookahead), convert│
│                         literal newlines and tabs              │
│   _fix_common_json_issues  trailing commas, control chars      │
│   _request_json_repair  LLM-as-repairer: a SECOND Gemini call  │
│                         that re-emits its own broken output    │
│   _dump_raw_output      persist failures to                    │
│                         output/debug_gemini_raw.txt            │
└───────────────────────────┬────────────────────────────────────┘
                            ▼
┌────────────────────────────────────────────────────────────────┐
│ VALIDATION (schema only)                                       │
│   require non-empty: summary, education, skills                │
│   coerce skills list → comma-separated string                  │
│   ✗ no check that content is grounded in the master resume     │
│   ✗ no check that match_score is meaningful                    │
│   ✗ no check that the PDF actually fits one page                │
└────────────────────────────────────────────────────────────────┘
```

### The `match_score`

`metadata.match_score` is an integer the **model assigns to its own output**. It is a
self-report with no rubric, no reference, and no calibration — not a computed
similarity. The same is true of `key_matches`. Treat both as presentation, not
measurement. (This is the single most important thing to fix before making any
quantitative claim about the system.)

### A second, independent matcher: the form-field classifier

`autoapply/auto_apply.js` contains a small **rule-based classifier** that is genuinely
measurable, and it is easy to overlook:

```
input:   descriptor = name + id + placeholder + aria-label + autocomplete + label text
                      (lowercased, whitespace-collapsed)
veto:    NOT_CANDIDATE = /company|employer|school|university|reference|referr|manager|emergency/
                         → return null  (never fill fields about other entities)
match:   FIELD_RULES in strict order, first hit wins:
           email → phone → linkedin → github → firstName → lastName → name → location → website
output:  one of 8 candidate keys, or null
guards:  skip non-empty fields; skip <textarea> unless key ∈ {linkedin, github, location};
         one value per key per frame (usedKeys set)
```

The ordering is load-bearing: `firstName`/`lastName` are tested **before** the generic
`name` rule, because `/\bname\b/` would otherwise swallow "First Name".

---

## 10. Important Functions and Classes

### `config.py`

| Symbol | Kind | Purpose |
|---|---|---|
| `Config` | class | All settings as class attributes, read once at import. No instances. |
| `Config.validate()` | classmethod | → list of missing required keys. Called before anything else in `main()`. |
| `Config.drive_enabled()` | classmethod | `(OAuth creds OR service account) AND folder ID` |
| `Config.webhook_enabled()` | classmethod | `bool(WEBHOOK_URL)` — the only thing deciding polling vs webhook |
| `Config.AUTHORIZED_USERS` | attr | `list[int]`, parsed from a comma-separated env var at import |

### `main.py`

| Symbol | Purpose |
|---|---|
| `main()` | validate → log → `build_bot()` → `run_webhook()` or `run_polling()` |

### `bot/telegram_handler.py`

| Symbol | Purpose |
|---|---|
| **`handle_message()`** | **The orchestrator.** Auth gate, JD gate, 5 steps, parallel fan-out, reply assembly, three-arm error mapping. Everything flows through here. |
| `build_bot()` | Builds the PTB `Application` and registers the four handlers. |
| `start_command` / `help_command` | Static onboarding text. |
| `status_command` | Renders live capability flags — the fastest way to see what's configured. |
| `_as_result(result, name)` | Converts an exception from `asyncio.gather` into `{"status": "error", ...}`. **This is what makes the fan-out failure-isolated.** |
| `_skipped(message)` | Uniform skip result for the no-URL case. |
| `_status_icon(result)` | Maps the 7 public statuses to emoji. |
| `_md(text)` | `escape_markdown(version=1)` — required on every interpolated value. |

### `resume/master_resume.py`

| Symbol | Purpose |
|---|---|
| `load_master_resume()` | Read + `json.load` + require `personal`/`summary`/`education`/`skills`. Raises `FileNotFoundError` or `ValueError`. |
| `get_resume_text(data)` | **The retrieval step.** Flattens the whole JSON to labelled text for the prompt; joins skill lists with `", "`. Drops `keywords`, and `dates` on some sections. |

### `agent/resume_tailor.py`

| Symbol | Purpose |
|---|---|
| `SYSTEM_PROMPT` | Module constant — the 10 rules + the exact JSON schema. **Change behavior here first.** |
| **`tailor_resume(master_text, jd)`** | The public entry: configure → generate → parse (with repair fallback) → validate → return dict. |
| `_parse_response(raw)` | Clean → LaTeX-escape repair → `json.loads` → common-issue fixes → raise `ValueError`. |
| `_clean_json_text(raw)` | Strip markdown fences; slice from the first `{` to the last `}`. |
| **`_repair_strings(text)`** | Hand-written single-pass state machine over JSON string literals. The cleverest code in the repo. |
| `_closes_string(text, i)` | Lookahead: a real closing quote is followed only by whitespace then one of `, : } ]`. Distinguishes an embedded quote from a genuine terminator. |
| `_fix_common_json_issues(text)` | Trailing commas, control characters, then `_repair_strings`. |
| `_request_json_repair(model, broken)` | LLM-as-repairer: a second Gemini call that re-emits its own output as strict JSON. |
| `_validate_output(data)` | Require `summary`/`education`/`skills`; coerce skill lists to strings. |
| `_dump_raw_output(raw)` | Write failures to `output/debug_gemini_raw.txt`. |
| `_LATEX_COMMAND_RE` | `r"\\[a-zA-Z]+\{"` — **the key insight**: `\t` in `\textbf{` is a valid JSON escape, so a naive parser silently produces a tab instead of erroring. |

### `generator/pdf_generator.py`

| Symbol | Purpose |
|---|---|
| **`generate_pdf(tailored, personal)`** | Find pdflatex → sanitize → render → compile twice in a temp dir → copy out. Raises `FileNotFoundError` / `RuntimeError`. |
| `create_jinja_env()` | Jinja2 with LaTeX-safe delimiters: `\VAR{}`, `\BLOCK{}`, `\#{}`, `%%`, `%#`. `autoescape=False` (HTML escaping would corrupt LaTeX). |
| `sanitize_latex(text)` | **Un-escape then re-escape** `& % $ # _` — the un-escape pass is what prevents double-escaping (`\\&` printing literally). |
| `sanitize_context_data(data)` | Recursive walk over dicts/lists/strings applying `sanitize_latex`. |
| `render_latex_only(...)` | Render without compiling — use this to debug template changes fast. |
| `_find_pdflatex()` | `shutil.which` → three known MiKTeX paths on Windows → `None`. |
| `_safe_filename(text)` | Strip non-word chars, collapse spaces to `_`, truncate to 40. |
| `_extract_latex_error(log)` | Pull the first 5 lines after a `!` from pdflatex stdout. |

### `utils/jd_parser.py`

| Symbol | Purpose |
|---|---|
| `is_valid_jd(text)` | ≥100 chars **and** ≥3 of the 36 `JD_KEYWORDS`. The input gate. |
| `extract_application_url(text)` | `APPLY_LINE_PATTERN` (labelled line, group 6) → `URL_PATTERN` (first URL) → `None`. |
| `extract_metadata(jd)` | Heuristic company/role from the first 5 lines (`"X - Y"`, `"Y at X"`) then explicit `Company:` / `Role:` labels. **Currently unused by the pipeline** — metadata comes from Gemini instead. Available as a non-LLM fallback. |
| `_clean_name(name)` | Collapse whitespace, strip `pvt/ltd/inc/llc/corp`, truncate to 60. |

### `application/auto_apply.py`

| Symbol | Purpose |
|---|---|
| **`auto_apply(url, pdf, personal)`** | Three capability gates → build payload → `_run_script` → login-retry escalation → result. |
| `_run_script(payload, timeout)` | `asyncio.create_subprocess_exec` the Node script, write stdin, parse `stdout.splitlines()[-1]`, kill on timeout, null out a missing screenshot path. |
| `_candidate_from_personal(personal)` | Map resume fields to form keys; `name.partition(" ")` → first/last; prefix bare URLs with `https://`. |

### `application/submit_application.py`

| Symbol | Purpose |
|---|---|
| `submit_application(...)` | Build the record, POST with `httpx`, convert every HTTP failure to a result dict. |

### `application/login_setup.py`

| Symbol | Purpose |
|---|---|
| `login_setup(url)` | Writes a temporary Node script, launches visible Chrome with `userDataDir`, waits for `browser.on("disconnected")`, deletes the temp script in `finally`. |

### `autoapply/auto_apply.js`

| Symbol | Purpose |
|---|---|
| **`run(input)`** | The whole browser flow. Returns the result object; `finally` always closes the browser. |
| `describeFields(frame)` | In-page: tag each visible input/textarea with `data-autoapply-idx` and build a `descriptor` from name/id/placeholder/aria-label/autocomplete/label. File inputs are kept even when invisible (they're usually hidden behind a styled button). |
| `matchField(descriptor)` | `NOT_CANDIDATE` veto, then `FIELD_RULES` in order. |
| **`fillFrame(frame, candidate, resumePath)`** | Resume upload (prefer a resume/CV input, never a `cover` one), then fill matched empty fields with `click({clickCount:3})` + `type(delay:15)`. |
| `clickByText(frame, selector, pattern)` | Click the first *visible* element whose innerText/value/aria-label matches. |
| `hasFormFields(page)` | Any frame containing `input[type=email]`, `input[type=file]`, or `input[name*=name]`. |
| `settle(page, ms)` | `Promise.race(waitForNetworkIdle(750ms), setTimeout(min(ms, 8000)))` — never blocks forever on a chatty page. |
| `readStdin()` / `emit(result)` | The stdio contract. |
| `FIELD_RULES` | Ordered regex→key table. **Order matters.** |
| `NOT_CANDIDATE` | Veto regex for fields about other people/organizations. |
| `CAPTCHA_SELECTOR` | reCAPTCHA / hCaptcha / Cloudflare Turnstile iframes and classes. |
| `SUCCESS_TEXT` | Post-submit confirmation detection → `submitted` vs `submit_unconfirmed`. |

---

## 11. Important Code Snippets

### The orchestrator's parallel fan-out — `bot/telegram_handler.py:196`

Two unrelated side-effecting branches, neither allowed to break the other:

```python
apply_branch = (
    auto_apply(application_url, pdf_path, personal_info)
    if application_url
    else _skipped("No application link in the message.")
)
submit_branch = submit_application(
    metadata=metadata, personal=personal_info, drive_result=drive_result,
    pdf_filename=os.path.basename(pdf_path), application_url=application_url,
    telegram_user_id=user.id,
)
apply_result, submit_result = await asyncio.gather(
    apply_branch, submit_branch, return_exceptions=True
)
apply_result = _as_result(apply_result, "Auto-apply")
submit_result = _as_result(submit_result, "Application submission")
```

`_skipped()` is a coroutine so the ternary always yields an awaitable — both arms are
uniform and `gather` needs no special case.

### The `\textbf{` trap — `agent/resume_tailor.py:208`

The subtlest bug class in the project, and why a hand-written repair pass exists:

```python
# A LaTeX command such as \textbf{x} starts with a valid JSON escape (\t),
# so json.loads would accept it and silently return a tab. Repair first.
if _LATEX_COMMAND_RE.search(text):
    logger.warning("LaTeX command found in Gemini JSON - repairing escapes")
    text = _repair_strings(text)
```

`json.loads('"\\textbf{x}"')` does not raise — it returns the string with a literal TAB
where `\t` was. No exception, corrupted output. Detection must happen *before* parsing,
which is why the regex check precedes `json.loads`.

### Distinguishing a closing quote from an embedded one — `agent/resume_tailor.py:323`

```python
def _closes_string(text: str, idx: int) -> bool:
    """A genuine closing quote is followed only by whitespace and then one of
    , : } ] — anything else means the quote was embedded in the text."""
    j = idx + 1
    while j < len(text) and text[j] in " \t\r\n":
        j += 1
    return j >= len(text) or text[j] in _AFTER_STRING
```

This single lookahead is what lets `_repair_strings` fix a sentence containing stray
quotes into valid JSON without a real parser.

### Un-escape before escaping — `generator/pdf_generator.py:37`

```python
def sanitize_latex(text: str) -> str:
    if not isinstance(text, str):
        return text
    # First unescape previously escaped chars to avoid double-escaping
    s = text.replace(r'\%', '%').replace(r'\&', '&').replace(r'\#', '#') \
            .replace(r'\_', '_').replace(r'\$', '$')
    # Now cleanly escape each one
    s = s.replace('&', r'\&').replace('%', r'\%').replace('$', r'\$') \
         .replace('#', r'\#').replace('_', r'\_')
    return s
```

Idempotent by construction. The model *sometimes* pre-escapes despite rule 9; without
the un-escape pass, `R&D` would become `R\\&D` and print as a literal backslash.

### Jinja2 with LaTeX-shaped delimiters — `generator/pdf_generator.py:19`

```python
return jinja2.Environment(
    block_start_string=r"\BLOCK{", block_end_string="}",
    variable_start_string=r"\VAR{", variable_end_string="}",
    comment_start_string=r"\#{", comment_end_string="}",
    line_statement_prefix="%%", line_comment_prefix="%#",
    trim_blocks=True,
    autoescape=False,                 # HTML escaping would corrupt LaTeX
    loader=jinja2.FileSystemLoader(template_dir),
)
```

Default `{{ }}`/`{% %}` would collide with LaTeX's own braces. The replacements look
like LaTeX commands, so the template stays valid `.tex` and editors still highlight it.

### Two-pass compile with debug capture — `generator/pdf_generator.py:140`

```python
for pass_num in range(2):
    result = subprocess.run(cmd, cwd=tmpdir, capture_output=True,
                            text=True, timeout=180)
    if result.returncode != 0:
        debug_tex = os.path.join(Config.OUTPUT_DIR, "debug_failed.tex")
        shutil.copy2(tex_path, debug_tex)      # temp dir is about to vanish
        raise RuntimeError(
            f"LaTeX compilation failed. Debug file saved to {debug_tex}.\n"
            f"Error: {_extract_latex_error(result.stdout)}"
        )
```

Compilation happens in a `TemporaryDirectory`, so the `.tex` **must** be copied out
before the exception propagates or the evidence is destroyed.

### Reading the last stdout line — `application/auto_apply.py:72`

```python
lines = stdout.decode("utf-8", errors="replace").strip().splitlines()
try:
    result = json.loads(lines[-1]) if lines else {}
except json.JSONDecodeError:
    result = {}

if not result:
    err = stderr.decode("utf-8", errors="replace").strip()
    logger.error(f"Auto-apply script failed (exit {proc.returncode}): {err[-1000:]}")
    return {"status": "error", "message": err[-300:] or "Auto-apply script produced no output."}
```

Chrome and Puppeteer write warnings to stdout. Taking `lines[-1]` keeps the contract
intact; `stderr` is only consulted when there's no parseable result.

### Login escalation: headless → visible → blocked — `application/auto_apply.py:131`

```python
if result.get("status") == "login_needed" and user_data_dir:
    logger.info("Login required — relaunching browser in visible mode...")
    payload_visible = {**payload, "headless": False, "timeoutMs": 120_000}
    result = await _run_script(payload_visible, timeout=180)
    if result.get("status") == "login_needed":
        result["status"] = "blocked"
        result["message"] = ("Login timed out — run `/login` in Telegram or "
                             "`python -m application.login_setup` ...")
```

`login_needed` is the Node script's way of saying *"I can't do this headless"*. Python
owns the escalation policy; the browser script just reports the condition.

### Field matching with a negative veto — `autoapply/auto_apply.js:38`

```javascript
const FIELD_RULES = [
  { key: "email",     pattern: /e-?mail/ },
  { key: "phone",     pattern: /phone|mobile|\btel\b|contact.?number/ },
  { key: "linkedin",  pattern: /linked.?in/ },
  { key: "github",    pattern: /github/ },
  { key: "firstName", pattern: /first.?name|given.?name|fname/ },
  { key: "lastName",  pattern: /last.?name|sur.?name|family.?name|lname/ },
  { key: "name",      pattern: /full.?name|your.?name|^name$|\bname\b/ },
  { key: "location",  pattern: /location|\bcity\b|current.?address/ },
  { key: "github",    pattern: /website|portfolio|personal.?site/ },
];

const NOT_CANDIDATE = /company|employer|school|university|reference|referr|manager|emergency/;

function matchField(descriptor) {
  if (NOT_CANDIDATE.test(descriptor)) return null;
  for (const rule of FIELD_RULES) {
    if (rule.pattern.test(descriptor)) return rule.key;
  }
  return null;
}
```

Specific before generic (first/last name before `\bname\b`), and the veto runs first so
"Company Name" is never filled with the candidate's name.

### Never type into free-text questions — `autoapply/auto_apply.js:152`

```javascript
for (const field of fields) {
  if (field.type === "file" || !field.empty) continue;
  const key = matchField(field.descriptor);
  if (!key || usedKeys.has(key)) continue;
  // Only short identity fields — never type into free-text questions.
  if (field.tag === "textarea" && !["linkedin", "github", "location"].includes(key)) continue;
  const value = candidate[key];
  if (!value) continue;
  const handle = await frame.$(`[data-autoapply-idx="${field.idx}"]`);
  if (!handle) continue;
  await handle.click({ clickCount: 3 });           // select existing text
  await handle.type(String(value), { delay: 15 }); // keystroke events for React/Vue
  usedKeys.add(key);
  filled.push(key);
}
```

`click({clickCount: 3})` selects the whole field so typing replaces rather than
appends. `delay: 15` emits real keystroke events, which framework-controlled inputs
require — assigning `el.value` directly would be ignored by React.

### Never block forever — `autoapply/auto_apply.js:189`

```javascript
async function settle(page, timeoutMs) {
  await Promise.race([
    page.waitForNetworkIdle({ idleTime: 750, timeout: timeoutMs }).catch(() => {}),
    new Promise((r) => setTimeout(r, Math.min(timeoutMs, 8000))),
  ]);
}
```

Analytics beacons and polling mean network idle may never arrive. The race caps the
wait at 8 s regardless.

### Keeping the bot token out of the logs — `main.py:23`

```python
# httpx logs every request URL at INFO, and Telegram puts the bot token in the
# URL path — that would write the token into the logs on every poll.
logging.getLogger("httpx").setLevel(logging.WARNING)
```

---

## 12. Known Gaps and Failure Modes

### Read `issuesreadme.md` first

418 lines of post-mortem on six real failures. The headline lesson:
`json.JSONDecodeError` subclasses `ValueError`, so a corrupt `master_resume.json`
surfaces in Telegram as *"The AI may have produced invalid output"* — pointing at
exactly the wrong component. The tell was that the byte offset was **identical on every
run** (`char 2395`); a language model cannot fail at the same byte twice, but a static
file can.

### Current gaps

| Gap | Where | Impact |
|---|---|---|
| **No tests at all** | repo-wide | every change is verified by hand |
| `match_score` is LLM self-report | `resume_tailor.py` | not a measurement; cannot support any quantitative claim |
| No grounding/faithfulness check | `_validate_output` | rule 1 ("never fabricate") is unenforced — only schema shape is checked |
| One-page constraint unverified | `pdf_generator.py` | the prompt asks for one page; nothing counts PDF pages |
| `master_resume.json` unvalidated on write | `resume/` | the historical blocker; run the `json.load` check after every edit |
| `extract_metadata()` is dead code | `utils/jd_parser.py` | a working non-LLM fallback that nothing calls |
| `keywords` fields unused | `master_resume.json` → `get_resume_text` | retrieval hints exist in the data but are dropped before the prompt |
| `education[].bullets` not rendered | `resume_template.tex` | present in the data, absent from the template's `\resumeSubheading` call |
| Temperature 0.4, non-deterministic | `resume_tailor.py` | the same JD yields different resumes run to run |
| Whole resume sent every call | `get_resume_text` | no retrieval/selection; token cost grows with the master resume |
| PDF made public-read | `google_drive_upload.py` | `{type: "anyone", role: "reader"}` — your contact details sit on a public link |
| `shutil.which("node")` unchecked in `_run_script` | `auto_apply.py:52` | `auto_apply()` gates on it first, so it's safe today — but a `None` there would be a confusing `TypeError` |
| Fixed `"/webhook"` path | `main.py` | unguessable only because the token isn't in it; consider a token-in-path |

### Where to extend

| Goal | Start here |
|---|---|
| Change what the AI writes | `SYSTEM_PROMPT` in `agent/resume_tailor.py:18` |
| Change the resume layout | `generator/templates/resume_template.tex` + the `context` dict in `generate_pdf` |
| Support a new form portal | `FIELD_RULES` / `NOT_CANDIDATE` in `autoapply/auto_apply.js:38` |
| Add a pipeline step | `handle_message()` in `bot/telegram_handler.py:119` |
| Add a new integration | a module returning `{"status": ..., "message": ...}`, then a third `gather` branch |
| Add a Telegram command | a handler function + `app.add_handler(...)` in `build_bot()` |
