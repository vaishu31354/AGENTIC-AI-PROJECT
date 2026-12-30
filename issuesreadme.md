# Known Issues & Fixes

Why the bot wasn't working, what caused each failure, and how each one is fixed.
Written 2026-09-30 against commit `8444d90`. **Statuses updated 2026-11-02 (Session 3);
see `CHANGELOG.md` for what changed.**

**TL;DR** — the blocker was Issue 1: an AI chat reply had been pasted into
`resume/master_resume.json`, so the file no longer parsed. The bot never reached Gemini
at all. Issue 2 explains why the error message pointed at the wrong component, and why
the first investigation went after the wrong file.

Issues 1-4 and 6-9 are now fixed. **One thing still needs you: revoke the leaked bot
token (Issue 5)** — `getMe` confirms it is still the same bot, so it was never rotated.
Issue 4 resolved itself: your `.env` keys are back and both the Telegram and Gemini
credentials were verified working on 2026-11-02.

---

## Issue 1 — `master_resume.json` is corrupt (THE BLOCKER) 🔴

### Symptom

Every job description fails instantly with the same message:

```
bot.telegram_handler | ERROR | ValueError: Expecting ',' delimiter: line 52 column 46 (char 2395)
```

Shown in Telegram as:

> ❌ **Processing Error:** `Expecting ',' delimiter: line 52 column 46 (char 2395)`
> The AI may have produced invalid output. Please try again.

### Cause

An AI chat response was pasted **into the data file** instead of into the chat.
`resume/master_resume.json:52` reads:

```json
      "name": "X-Ray**Corrected sentence:** "Edit this JSON file according to my resume."
*Explanation:* "Code" typically refers to executable source code rather than structured data formats like JSON...

Here is the updated JSON aligned directly with the details, projects, tech stacks...

```json
{
  "personal": {
```

The project name `"X-Ray` was never closed. The unescaped `"` before `Edit` is
exactly byte 2395 — the parser reads `"X-Ray**Corrected sentence:** "` as a
complete string, then finds the word `Edit` where it expects a comma.

The file is now three things concatenated: the **original file's first 51 lines**,
a **chat reply**, and a **complete replacement resume** inside a ` ```json ` fence
starting at line 57. The root `}` is missing, and the closing fence is gone too.

### Why it looked like an AI problem

`json.JSONDecodeError` is a **subclass of `ValueError`**. `load_master_resume()`
(`resume/master_resume.py:28`) is called inside the same `try` as the Gemini call
(`bot/telegram_handler.py:152`), so the file's parse error is caught by the handler
that exists to report *model* failures (`bot/telegram_handler.py:283`) — and
announces "The AI may have produced invalid output."

The bot never reached Gemini. See Issue 2.

### The tell

The byte offset was **identical on every run** — `char 2395`, every time. A language
model produces different output on each call and cannot fail at the same byte twice.
A static file can. That one detail identifies the cause on its own.

### Fix — applied (Option B, the newer pasted resume)

The original resume was recoverable from git and the pasted replacement parsed cleanly
once separated, so both were on the table. **Option B was chosen** — the newer resume,
recovered by discarding lines 1-57 and keeping the fenced block.

Recovering the syntax was only a third of the job; the pasted content had three further
incompatibilities, all fixed at the same time (see Issue 3):

| Repair | What it fixed |
|---|---|
| Dropped lines 1-57 | The chat-reply preamble and unterminated `"X-Ray` string |
| Remapped 5 skill categories → 4 | Gemini was receiving an empty skills list |
| Built `description` from `issuer` + `dates` | `KeyError` on all 5 certifications |
| Stripped Markdown links | `[text](url)` printing literally in the PDF |

All 24 individual skills were preserved — the repair asserts on set equality before
writing, so nothing was silently dropped. The corrupt original is backed up outside the
repo. Verified: `load_master_resume()` and `get_resume_text()` both succeed, and the
LaTeX renders with correct escaping (`Java (Core \& OOP)`).

**If you'd rather have the committed resume instead**, it's still one command away:

```bash
git checkout HEAD -- resume/master_resume.json
```

How the two differ:

| | Committed (Option A) | Pasted block (Option B — **in use**) |
|---|---|---|
| Summary | "CS undergraduate, 6th Semester…" | "Associate Software Engineer / Data Analyst…" |
| Experience | IBM SkillsBuild, AI Club KGRCET | IEEE CCIC 2026, IBM SkillsBuild |
| Projects | 2 | 3 (adds Personality Assessment, X-Ray Enhancement) |
| Certifications | 3 | 5 |
| Publications | 1 (IEEE XGBoost paper) | **none** |
| Skill categories | matches the pipeline ✅ | remapped by the repair ✅ |
| Certifications | have `description` ✅ | synthesised by the repair ✅ |
| linkedin / github | plain text ✅ | stripped by the repair ✅ |

The three ❌ columns in the pasted block are what Issue 3 covers; all are now fixed.

### Prevention

`master_resume.json` is your only hand-edited data file and nothing validates it.
Check it after every edit:

```bash
python -c "import json; json.load(open('resume/master_resume.json', encoding='utf-8')); print('valid')"
```

---

## Issue 2 — a data error is reported as an AI error 🟠

### Symptom

A corrupt data file produced the message *"The AI may have produced invalid output.
Please try again."* — which is wrong, and retrying can never help.

### Cause

`bot/telegram_handler.py:283` catches `ValueError` to report Gemini failures. But
`ValueError` is also raised by:

- `json.JSONDecodeError` — a corrupt `master_resume.json` (Issue 1)
- `load_master_resume()`'s own missing-section check (`resume/master_resume.py:34`)
- `_validate_output()` in the tailoring agent

All four surface with the same misleading text. This cost real debugging time and
sent the first investigation to the wrong file entirely.

### Fix

Load and validate the master resume **before** the try block, or catch
`json.JSONDecodeError` separately and name the file in the message:

```python
except json.JSONDecodeError as e:
    await status_msg.edit_text(
        f"❌ *Data Error:*\n\n`resume/master_resume.json` is not valid JSON:\n`{e}`",
        parse_mode="Markdown",
    )
```

Distinct causes deserve distinct messages.

### Status: ✅ **applied 2026-11-02**

The resume load was moved *outside* the main `try` block entirely, which is the stronger
form of the fix — a data error can no longer reach the model's handler at all. Five
distinct messages now exist: Setup Error (file missing), Data Error (invalid JSON), Data
Error (missing section / `KeyError`), PDF Error (`pdflatex`), and AI Output Error. The
data messages end with "retrying will not help", because it won't.

Regression-tested against all four data-failure shapes, including the exact
pasted-chat-reply corruption from Issue 1 — none of them blames the AI.

---

## Issue 3 — the pasted resume is incompatible with the template 🟠

Only relevant if you choose **Option B** above. Fixing the JSON syntax is not enough;
the content itself does not match what the renderer expects.

### 3a. Skill categories don't match → Gemini receives no skills at all

`resume/master_resume.py:95-99` reads exactly four hardcoded skill keys when it
builds the prompt text:

```python
lines.append(f"  Languages & Web: {', '.join(skills.get('languages_web', []))}")
lines.append(f"  Databases & Utils: {', '.join(skills.get('databases_utilities', []))}")
lines.append(f"  Frameworks: {', '.join(skills.get('frameworks_libraries', []))}")
lines.append(f"  Domains: {', '.join(skills.get('core_domains', []))}")
```

The pasted block supplies five *different* keys — `programming_languages`,
`software_development_testing`, `data_science_aiml`, `databases`, `tools_frameworks`.
Every `.get()` falls through to its `[]` default, so the prompt would have read:

```
TECHNICAL SKILLS:
  Languages & Web:
  Databases & Utils:
  Frameworks:
  Domains:
```

Gemini would receive **no skills whatsoever**, and rule 1 of the system prompt forbids
inventing any ("NEVER fabricate… Only use information from the provided master resume").
The tailored resume comes back with an empty skills section — which then trips
`_validate_output()`, since `skills` is a required section. Silent data loss upstream,
confusing error downstream.

The same four names are also hardcoded in `generator/templates/resume_template.tex:120-123`,
but those render the *tailored* output from Gemini, not this file — the prompt text is
where the mismatch actually bites.

**Fix — applied:** the five categories were remapped onto the four the pipeline reads,
with all 24 individual skills preserved (the repair asserts on drift, so nothing was
silently dropped).

### 3b. Certifications are missing `description` → `KeyError`

`resume/master_resume.py:92` reads `cert['description']`, but the pasted block's five
certifications carry `issuer` and `dates` instead:

```json
{ "title": "Programming in Java (Elite, 75%)", "issuer": "NPTEL, IIT Kharagpur", "dates": "2025", ... }
```

This raises `KeyError: 'description'` — which is *not* a `ValueError`, so it escapes the
handler at `bot/telegram_handler.py:283` and lands in the generic `except Exception`
instead.

**Fix — applied:** `description` is now composed from `issuer` + `dates`, e.g.
`"NPTEL, IIT Kharagpur, 2025"`. No data invented, none lost.

### 3c. Markdown links render literally

```json
"linkedin": "[linkedin.com/in/rohithsing](https://linkedin.com/in/rohithsing)"
```

LaTeX has no idea what Markdown is. This prints the brackets and the full URL, and
`sanitize_latex()` escapes the `_` on top. `personal` is passed straight to the template
(`bot/telegram_handler.py:154` → `generate_pdf`), so this reaches the PDF unfiltered.

**Fix — applied:** stripped to plain text, `linkedin.com/in/rohithsing`.

### 3d. Publications are dropped

The committed resume lists your IEEE XGBoost paper. The pasted block has no
`publications` key, so the template's publications section disappears. The section
is already conditional, so nothing breaks — the entry is simply gone.

---

## Issue 4 — `cp .env.example .env` overwrote your real credentials 🔴

### Symptom

```
telegram.error.InvalidToken: The token `your-telegram-bot-token` was rejected by the server.
```

### Cause

`cp .env.example .env` was run twice, each time replacing your working `.env` with
the placeholder template. `.env` is gitignored, so there is no backup.

The same command also reset `GEMINI_API_KEY`, `GOOGLE_DRIVE_FOLDER_ID` and everything
else — those failures just hadn't been reached yet.

### Status: ✅ **resolved** — your keys are back

Verified 2026-11-02: `.env` holds a working `TELEGRAM_BOT_TOKEN` (`getMe` →
`@RohithCVbot`), a working `GEMINI_API_KEY` (46 models listed), `GOOGLE_DRIVE_FOLDER_ID`
and `GOOGLE_OAUTH_CREDENTIALS_JSON`. Nothing further needed.

### Prevention

Copy the example **only when there is no `.env`**:

```bash
[ -f .env ] || cp .env.example .env
```

PowerShell:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

---

## Issue 5 — the Telegram bot token is being written to the logs 🔴

### Symptom

Every poll, roughly six times a minute:

```
httpx | INFO | HTTP Request: POST https://api.telegram.org/bot8893474189:AAES...etfCU/getUpdates "HTTP/1.1 200 OK"
```

### Cause

Telegram puts the bot token in the **URL path**, and `httpx` logs full request URLs
at INFO. `main.py:16` sets the root logger to INFO, so the token lands in the console,
in any redirected log file, and in anything pasted for debugging.

**This token is compromised** — it appeared in a debugging session on 2026-09-30.
Anyone holding it controls the bot.

### Status: 🔴 **still open — the token has NOT been rotated**

Checked 2026-11-02: `getMe` returns bot `id 8893474189`, the same id as the token that
leaked on 2026-09-30. The logging fix stops *new* leaks; it cannot un-leak the old token.

### Fix

1. **Revoke it now** — @BotFather → `/revoke` → pick the bot → put the new token in `.env`.
2. Already applied in `main.py:20`:

```python
# httpx logs every request URL at INFO, and Telegram puts the bot token in the
# URL path — that would write the token into the logs on every poll.
logging.getLogger("httpx").setLevel(logging.WARNING)
```

---

## Issue 6 — the prompt asked for LaTeX escapes inside JSON 🟠

Latent, not the cause of Issue 1 — but it would have caused near-identical symptoms
once the data file was fixed.

### Cause

`agent/resume_tailor.py` rule 9 used to instruct:

> Escape these characters: `&` → `\&`, `%` → `\%`, `#` → `\#`, `$` → `\$`, `_` → `\_`.
> You MAY use `\textbf{}` for bold emphasis.

None of those are valid JSON escapes, so `json.loads()` rejects the response. It was
also **redundant** — `generator/pdf_generator.py:40-52` already escapes these at render
time, and un-escapes first to avoid doubling. The prompt asked the model for work the
pipeline undoes.

`\textbf{}` was the nastier half: `\t` **is** a valid JSON escape, so it parsed
"successfully" into a tab character and shipped `extbf{Python}` into the PDF with no
error at all.

### Fix — applied

- Rule 9 now requires plain unescaped text.
- `_repair_strings()` repairs stray backslashes, unescaped quotes and literal newlines/tabs.
- `_LATEX_COMMAND_RE` catches `\textbf{`-style commands *before* parsing, since they'd
  otherwise decode to tabs undetected.
- One repair retry — malformed output goes back to Gemini to be re-emitted as valid JSON.
- `_dump_raw_output()` writes bad responses to `output/debug_gemini_raw.txt`. Previously
  this was `logger.debug`, which was off, so failures left no evidence.

Covered by 11 regression cases including the `Led the "core" team` shape.

**Follow-up (2026-11-02):** rule 9 was fixed in Session 1, but the *user* prompt still
ended with "Escape special LaTeX characters in all text fields" — the very instruction
this issue is about, still being sent on every request. Now removed, so the two halves of
the prompt finally agree.

---

## Issue 7 — the virtualenv isn't being used 🟡

### Symptom

Every traceback points at global site-packages:

```
File "C:\Users\rohit\AppData\Local\Python\pythoncore-3.14-64\Lib\site-packages\telegram\_bot.py"
```

and `pip install -r requirements.txt` reports "Requirement already satisfied" from
that same global path.

### Cause

`venv/` exists but is never activated, so `python` and `pip` resolve to the system
interpreter. Harmless today — both environments have the same packages — but they
will drift, and the venv is what `requirements.txt` is pinned against.

### Fix

```powershell
.\venv\Scripts\Activate.ps1      # PowerShell
```
```bash
source venv/Scripts/activate     # Git Bash
```

Your prompt shows `(venv)` when it's active. Confirm with:

```bash
python -c "import sys; print(sys.prefix)"
```

### Status: 🟡 still open, but harmless today

Session 3 installed the updated `requirements.txt` into **both** the venv and the global
interpreter, so either one runs the bot correctly right now. Activate the venv anyway —
that is the environment the pins describe.

---

## Issue 8 — `google-generativeai` is end-of-life 🟡

### Symptom

On every start:

> All support for the `google.generativeai` package has ended. It will no longer be
> receiving updates or bug fixes. Please switch to the `google.genai` package.

### Cause

`requirements.txt` pins `google-generativeai>=0.8.0`. The package is retired and
receives no fixes, including security fixes.

### Fix

Migrate to `google-genai`. It touches `agent/resume_tailor.py` only — the client
construction and the `generate_content` call.

### Status: ✅ **applied 2026-11-02**

`genai.configure()` + `GenerativeModel` → `genai.Client()` +
`client.models.generate_content()`, with generation settings in
`types.GenerateContentConfig`. `requirements.txt` now pins `google-genai`; the startup
`FutureWarning` is gone and the full pipeline was re-verified on a real JD (match 90,
one-page PDF).

Two robustness gains came with it: the output budget was raised to 16384 tokens (flash
bills its internal reasoning against that budget, so a tight cap truncates JSON
mid-string and looks like a model fault), and truncated / safety-blocked / empty
responses are now reported distinctly instead of all surfacing as parse failures.

---

## Order to work through

| # | Issue | Severity | Status |
|---|---|---|---|
| 1 | `master_resume.json` corrupt | 🔴 blocker | ✅ fixed (Option B) |
| 3 | Pasted resume incompatibilities | 🟠 | ✅ fixed (all four) |
| 6 | LaTeX escapes in prompt | 🟠 | ✅ fixed (+ user-prompt leftover, Session 3) |
| 4 | `.env` overwritten by placeholders | 🔴 blocker | ✅ resolved — keys verified working |
| 2 | Data errors reported as AI errors | 🟠 | ✅ fixed (Session 3) |
| 8 | `google-generativeai` EOL | 🟡 | ✅ migrated (Session 3) |
| 9 | Telegram API unreachable | 🔴 | ✅ not reproducible; proxy support added |
| 5 | Bot token in logs | 🔴 security | logging ✅ fixed — **you must revoke the token** |
| 7 | venv not activated | 🟡 | ⬜ activate it |
| 10 | Puppeteer auto-apply untested | ⚠️ | ⬜ preflight green, live run not performed |

Session 3 also fixed four defects not listed above, found by actually running the
pipeline rather than reading it — see `CHANGELOG.md`:

- **Gemini fabricated a skill.** The Nexora JD asks for JavaScript and the model added
  `JavaScript` to the skills section, though it is nowhere in the master resume. Rule 1
  forbids this; a prompt rule is not enforcement. Unsupported skills are now stripped.
- **`google-auth-oauthlib` was missing from `requirements.txt`** although
  `google_drive_upload.py` imports `InstalledAppFlow` from it — a fresh install would
  crash on the first Drive upload. It was only present locally by accident.
- **No `.dockerignore`**, so `COPY . .` baked `.env`, `credentials.json` and the whole
  `.chrome_profile/` (live session cookies) into the image. `.gitignore` does not apply
  to Docker builds.
- **Drive config contradicted the code**: `.env.example` advertised
  `GOOGLE_SERVICE_ACCOUNT_JSON`, but the uploader reads only
  `GOOGLE_OAUTH_CREDENTIALS_JSON`, so a service-account setup reported Drive as enabled
  and then failed mid-upload.

### What's left for you

1. **Revoke the bot token** (@BotFather → `/revoke`) — it is still the leaked one.
2. **Activate the venv** — `.\venv\Scripts\Activate.ps1`.
3. **Authorize Google Drive once** — the next upload opens a browser consent window.
4. **Send a JD** to exercise the auto-apply leg, which is the only untested step.

The whole data path is now verified end to end against a real JD, including the live
Gemini call: match score 90, a valid one-page PDF, no stray LaTeX and no unsupported
skills. If a model call ever does fail, `output/debug_gemini_raw.txt` holds the exact
response.
