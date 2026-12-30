# Resume Tailor Bot — Changelog & Project Status

Tracks every change made to the project, the current working state, and open issues.

---

## Current Stage: 🟢 Working end to end

| Component | Status | Notes |
|---|---|---|
| Master Resume (`master_resume.json`) | ✅ Working | Parses; all four skill categories populated |
| Gemini AI Tailoring | ✅ Working | Migrated to `google-genai`; match score 90 on the Nexora JD |
| PDF Generation (LaTeX) | ✅ Working | 1 page, clean escaping, verified via `pdftotext` |
| Telegram Bot (Polling) | ✅ Reachable | `getMe` returns `@RohithCVbot`; proxy support added for when it isn't |
| Google Drive Upload | 🟡 Needs re-auth | `token.json` absent — first run opens a browser to authorize |
| Puppeteer Auto-Apply | ⚠️ Untested | Preflight all green (node, puppeteer, script); live run not executed |
| Application Submission | ⏭️ Not configured | `JOB_APPLICATION_WEBHOOK_URL` is empty, so the branch skips |

### What's blocking right now

**Nothing in the code.** Steps 1–3 (load → tailor → render) were run against a real JD
and produced a valid one-page PDF. Two things still need you:

1. **Revoke the leaked bot token.** `getMe` confirms the bot is still `id 8893474189` —
   the same token that appeared in logs on 2026-09-30. It has **not** been rotated.
   @BotFather → `/revoke` → put the new token in `.env`.
2. **Authorize Google Drive once.** `token.json` was deleted, so the first upload opens
   a browser consent window. Everything after that is automatic.

---

## Change Log

### 2026-11-02 — Session 3

Verified first, then fixed. Both Telegram and Gemini turned out to be reachable, so
Issue 9 was transient; the real defects were elsewhere.

#### ✅ Issue 9 — Telegram `TimedOut`: not reproducible, but now survivable
**Files:** [`config.py`](config.py), [`bot/telegram_handler.py`](bot/telegram_handler.py), [`main.py`](main.py)

A direct `getMe` call succeeded (`@RohithCVbot`), so the network block had cleared —
this was never a code bug. What *was* a bug is that the code offered no way to work
around it, and the default 5-second timeouts made a slow link fatal at bootstrap.

- `Config.TELEGRAM_PROXY` — explicit, else `HTTPS_PROXY` / `ALL_PROXY` are honoured.
- Applied via `.proxy()` **and** `.get_updates_proxy()` (long-polling uses a separate
  client; setting only the first leaves polling going direct).
- Connect/read/write timeouts raised to 30s, configurable.
- `main.py` logs which proxy is in use at startup.
- `python-telegram-bot[socks]` so a `socks5://` URL actually works.

#### ✅ Issue 2 — data errors no longer impersonate AI errors
**File:** [`bot/telegram_handler.py`](bot/telegram_handler.py)

`json.JSONDecodeError` subclasses `ValueError`, so a corrupt data file was caught by the
handler that reports *model* failures and announced "The AI may have produced invalid
output. Please try again." — advice that can never work. The resume load now sits
**outside** the main `try`, with its own handlers:

| Failure | Message |
|---|---|
| File missing | ❌ Setup Error |
| Invalid JSON | ❌ Data Error — names the file and the parse position |
| Missing sections / `KeyError` | ❌ Data Error — names the missing key |
| `pdflatex` failure | ❌ PDF Error — points at `output/debug_failed.tex` |
| Genuine model fault | ❌ AI Output Error |

Each data message ends "retrying will not help", because it won't.
Regression-tested against all four shapes, including the original pasted-chat-reply
corruption from Issue 1.

#### ✅ Issue 8 — migrated off the end-of-life Gemini SDK
**Files:** [`agent/resume_tailor.py`](agent/resume_tailor.py), [`requirements.txt`](requirements.txt)

`google-generativeai` → `google-genai`. `genai.configure()` + `GenerativeModel` became
`genai.Client()` + `client.models.generate_content()`, with the generation settings moved
into `types.GenerateContentConfig`. The `FutureWarning` on every start is gone.

Two robustness gains while in there:
- `MAX_OUTPUT_TOKENS` raised 8192 → 16384. `gemini-2.5-flash` bills internal reasoning
  against the output budget, so a tight cap truncates JSON mid-string — which then looks
  like a model fault rather than a budget one.
- A new `_generate()` distinguishes *truncated*, *safety-blocked* and *empty* responses
  instead of letting them all surface as the same parse failure.

#### 🆕 Fabricated skills are stripped before they reach the PDF
**File:** [`agent/resume_tailor.py`](agent/resume_tailor.py)

Found by running the real pipeline: the Nexora JD asks for JavaScript, and Gemini
**reliably added `JavaScript` to the skills section**, despite rule 1 ("NEVER
fabricate"). It appears nowhere in the master resume. A prompt rule is not an
enforcement mechanism, so `_drop_fabricated_skills()` now enforces it.

Evidence is drawn from the **whole** master resume, not just its skills section — the
first version checked only `skills` and wrongly dropped `Flask` and `React`, which are
genuinely there in a project's tech stack. Matching is token-subset, which accepts
honest shortenings and rejects lookalikes:

| Tailored skill | Verdict | Why |
|---|---|---|
| `Java` | kept | subset of master's `Java (Core & OOP)` |
| `Agile` | kept | subset of `Agile Methodologies` |
| `Flask`, `React` | kept | in the Personality Assessment tech stack |
| `Docker` | kept | named in the master summary |
| `JavaScript` | **dropped** | not a subset of `{java, core, oop}` |
| `MongoDB`, `Kubernetes`, `Spring Boot` | **dropped** | absent entirely |

Every drop is logged. `metadata.key_matches` is deliberately **not** filtered — it is a
chat summary, not a claim on the resume, and the same filter would wrongly discard
defensible entries like "teamwork" and "web applications".

#### ✅ Issue 6 leftover — the prompt still contradicted itself
**File:** [`agent/resume_tailor.py`](agent/resume_tailor.py)

Session 1 rewrote system-prompt rule 9 to demand plain text, but the **user** prompt
still ended with "Escape special LaTeX characters in all text fields" — the exact
instruction that caused Issue 6. Removed.

#### 🔒 `.dockerignore` added — the image was baking in every secret
**File:** [`.dockerignore`](.dockerignore)

The Dockerfile ends with `COPY . .` and there was no `.dockerignore`, so `.env`,
`credentials.json`, `service_account.json` and the entire `.chrome_profile/` (live Google
session cookies) were copied into the image, readable by anyone who could pull it.
`.gitignore` does not apply to Docker builds. Also excludes `venv/`, `output/` and
`node_modules/`.

#### 🔧 Drive credentials: config no longer contradicts the code
**Files:** [`config.py`](config.py), [`.env.example`](.env.example)

`.env.example` advertised `GOOGLE_SERVICE_ACCOUNT_JSON` and never mentioned
`GOOGLE_OAUTH_CREDENTIALS_JSON` — but the uploader uses `InstalledAppFlow` and reads
*only* the latter. `drive_enabled()` accepted either, so a service-account-only setup
reported Drive as **enabled** and then raised `FileNotFoundError` mid-upload.

- `drive_enabled()` now requires the OAuth file that is actually used.
- New `Config.warnings()` reports the misconfiguration at startup — kept separate from
  `validate()`, which exits the process, because none of these are fatal.
- `.env.example` documents the right variable and says why a service account cannot
  substitute (no Drive storage quota).

#### 🔧 `requirements.txt` — a missing dependency and a missing extra
**File:** [`requirements.txt`](requirements.txt)

`google-auth-oauthlib` provides `InstalledAppFlow`, which `google_drive_upload.py`
imports, and it was **not listed** — a fresh `pip install -r requirements.txt` crashed on
the first Drive upload. It happened to be present locally, which is why this never
showed. Added, along with the `[socks]` extra for proxy support.

#### 🔧 Smaller fixes
**Files:** [`utils/jd_parser.py`](utils/jd_parser.py), [`resume/master_resume.py`](resume/master_resume.py), [`bot/telegram_handler.py`](bot/telegram_handler.py)

- **Apply-link detection** — `APPLY_LINE_PATTERN` needed a colon on the same line, so a
  message shaped like the real one received this session (`apply link`, then the URL on
  the next line) fell through to "first URL anywhere". With a decoy link earlier in the
  JD body that picks the wrong URL. `APPLY_BLOCK_PATTERN` handles the label-on-its-own-line
  form; verified the decoy case now resolves correctly.
- **`get_resume_text()` skills** — `", ".join()` on a string explodes it into characters
  (`"Python"` → `"P, y, t, h, o, n"`). `_skill_list()` accepts a list or a string.
- **`/status`** — reported "Gemini API: ✅ Ready" and "Resume loaded: ✅" as hardcoded
  text, true or not. Both are now checked.
- Dropped the unused `extract_metadata` import; branch results read via
  `.get("message")` so a malformed subprocess payload can't raise `KeyError`.

#### ✅ Verification performed

| Check | Result |
|---|---|
| `getMe` against Telegram | ✅ `@RohithCVbot` |
| Gemini key / model listing | ✅ 46 models, `gemini-2.5-flash` available |
| Full pipeline on the Nexora JD | ✅ Match 90, one-page PDF, 124 KB |
| Rendered PDF text | ✅ No LaTeX artefacts, no `JavaScript` |
| Issue 2 — all four failure shapes | ✅ None blames the AI |
| Fabrication guard | ✅ Keeps Java/Agile/Flask/React/Docker, drops JavaScript/MongoDB/Kubernetes |
| Apply-URL extraction, incl. decoy | ✅ 6/6 cases |
| Proxy build path | ✅ Builds and logs with `socks5://` set |
| `compileall` + import sweep | ✅ Clean, no `FutureWarning` |
| `node --check auto_apply.js` | ✅ Valid |
| Auto-apply live run | ⚠️ **Not run** — blocked as a real-world form interaction |

---

### 2026-11-01 — Session 2

#### 🔧 Fix: Google Drive OAuth token refresh crash
**File:** [`bot/drive/google_drive_upload.py`](bot/drive/google_drive_upload.py)

**Problem:** The OAuth refresh token in `token.json` was expired (Oct 12) **and revoked**
by Google. `creds.refresh()` threw `invalid_grant` uncaught, crashing the upload step and
cascading into a Telegram timeout.

**Root Cause:** No error handling around `creds.refresh(Request())`. The code assumed
refresh would always succeed.

**Change:** Wrapped `creds.refresh()` in try/except. On failure it logs, deletes the stale
`token.json`, sets `creds = None`, and falls through to the consent flow.

```diff
     if creds and creds.expired and creds.refresh_token:
         logger.info("Refreshing expired OAuth token...")
-        creds.refresh(Request())
-    else:
+        try:
+            creds.refresh(Request())
+        except Exception as refresh_err:
+            logger.warning(
+                f"Token refresh failed ({refresh_err}). "
+                "Deleting stale token and re-running consent flow..."
+            )
+            if os.path.exists(token_path):
+                os.remove(token_path)
+            creds = None
+
+    if not creds or not creds.valid:
```

#### 🗑️ Cleanup: Deleted stale `token.json`
Deleted so the next run triggers a fresh OAuth consent flow.

---

### 2026-09-30 — Session 1 (Initial Debug — documented in `issuesreadme.md`)

| Change | File(s) | Issue |
|---|---|---|
| Fixed corrupt `master_resume.json` | `resume/master_resume.json` | #1 |
| Remapped 5 skill categories → 4 | `resume/master_resume.json` | #3a |
| Synthesised `description` for certs | `resume/master_resume.json` | #3b |
| Stripped Markdown links from personal info | `resume/master_resume.json` | #3c |
| Removed LaTeX-in-JSON prompt rule | `agent/resume_tailor.py` | #6 |
| Added `_repair_strings()` JSON fixer | `agent/resume_tailor.py` | #6 |
| Suppressed httpx token logging | `main.py` | #5 |

---

## Open Issues

### Issue 5 — Bot token is still live and still compromised 🔴 **YOUR ACTION**

`getMe` confirms the bot is `id 8893474189` — the token exposed in the 2026-09-30 debug
session has **not** been rotated. Logging was fixed in Session 1, but that only stops
*new* leaks. Anyone holding the old token controls the bot.

**Revoke it:** @BotFather → `/revoke` → select the bot → put the new token in `.env`.

### Issue 10 — Puppeteer auto-apply is still untested ⚠️

Every precondition checks out — Node v22.20.0, Puppeteer installed, script syntax valid,
candidate payload correct, and `AUTO_APPLY_SUBMIT=false` so it fills and screenshots
without submitting. The live run was not performed this session: driving a real
application form is a real-world action and was declined by the sandbox.

To test it yourself, send the JD to the bot, or:

```powershell
.\venv\Scripts\Activate.ps1
python -m application.login_setup   # if the form needs a Google login
```

### Issue 11 — Google Drive needs one browser authorization 🟡

`token.json` was deleted in Session 2, so the next upload opens a consent window.
`credentials.json` and `GOOGLE_DRIVE_FOLDER_ID` are both in place, and the folder ID is
given as a full URL, which the uploader strips correctly.

### Issue 7 — the virtualenv still isn't activated 🟡

`requirements.txt` is pinned against `venv/`, but tracebacks resolve to global
site-packages. Session 3 installed the updated dependencies into **both** environments so
either works today, but they will drift.

```powershell
.\venv\Scripts\Activate.ps1
```

### Issue 12 — `metadata.key_matches` may name skills you don't have 🟢 by design

The skills section of the PDF is filtered; `key_matches` is not. It is the "🔑 Key
Matches" line in the Telegram reply, not a claim on the resume, and filtering it the same
way would discard defensible entries ("teamwork", "web applications"). It still echoes
the JD, so `JavaScript` can appear there. Harmless as long as you don't read it as a
statement of fact about your resume.

---

## Project Architecture (Quick Reference)

```
main.py                          → Entry point (polling or webhook)
├── bot/telegram_handler.py      → Telegram command & message handlers
│   ├── agent/resume_tailor.py   → Gemini AI tailoring (google-genai)
│   ├── generator/pdf_generator.py → LaTeX → PDF
│   ├── bot/drive/google_drive_upload.py → Google Drive OAuth upload
│   ├── application/auto_apply.py → Puppeteer auto-apply wrapper
│   │   └── autoapply/auto_apply.js → Puppeteer form filler
│   └── application/submit_application.py → Webhook submission
├── resume/master_resume.json    → Source resume data
├── resume/master_resume.py      → Resume loader & text builder
├── config.py                    → .env config loader
└── utils/jd_parser.py           → JD validation & URL extraction
```
