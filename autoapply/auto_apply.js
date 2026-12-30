/**
 * Puppeteer Auto-Apply Script.
 *
 * Opens a job application page, fills the candidate's details, attaches the
 * tailored resume PDF and (only when `submit` is true) submits the form.
 *
 * Supports a persistent browser profile (userDataDir) so that login sessions
 * (e.g. Google SSO) are preserved across runs.  On first encounter of a login
 * page, the browser opens visibly so the user can sign in; the session is then
 * saved for future headless runs.
 *
 * Input:  a JSON payload on stdin
 *   {
 *     "url": "https://jobs.example.com/apply/123",
 *     "resumePath": "/abs/path/Resume.pdf",
 *     "candidate": { "name", "firstName", "lastName", "email", "phone",
 *                    "linkedin", "github", "location" },
 *     "submit": false,
 *     "headless": true,
 *     "screenshotPath": "/abs/path/screenshot.png",
 *     "timeoutMs": 90000,
 *     "executablePath": "",       // optional system Chromium
 *     "userDataDir": ""           // persistent Chrome profile directory
 *   }
 *
 * Output: a single JSON line on stdout
 *   { "status", "message", "filled", "resumeUploaded", "submitted",
 *     "screenshot", "finalUrl" }
 *
 * status is one of: filled | submitted | submit_unconfirmed | blocked |
 *                   no_form | error
 */

const puppeteer = require("puppeteer");

// ── Field matching rules (order matters: first/last name before full name) ──
const FIELD_RULES = [
  { key: "email", pattern: /e-?mail/ },
  { key: "phone", pattern: /phone|mobile|\btel\b|contact.?number/ },
  { key: "linkedin", pattern: /linked.?in/ },
  { key: "github", pattern: /github/ },
  { key: "firstName", pattern: /first.?name|given.?name|fname/ },
  { key: "lastName", pattern: /last.?name|sur.?name|family.?name|lname/ },
  { key: "name", pattern: /full.?name|your.?name|^name$|\bname\b/ },
  { key: "location", pattern: /location|\bcity\b|current.?address/ },
  { key: "github", pattern: /website|portfolio|personal.?site/ },
];

const APPLY_BUTTON_TEXT = /^\s*(easy\s+)?apply(\s+now|\s+for\s+this\s+(job|position|role))?\s*$/i;
const SUBMIT_BUTTON_TEXT = /submit(\s+application)?|send\s+application|^\s*apply\s*$/i;
const SUCCESS_TEXT = /thank you|application (has been )?(received|submitted)|successfully (applied|submitted)/i;
const CAPTCHA_SELECTOR =
  'iframe[src*="recaptcha"], iframe[src*="hcaptcha"], iframe[src*="challenges.cloudflare.com"], .g-recaptcha, .h-captcha';

function readStdin() {
  return new Promise((resolve, reject) => {
    let data = "";
    process.stdin.setEncoding("utf8");
    process.stdin.on("data", (chunk) => (data += chunk));
    process.stdin.on("end", () => resolve(data));
    process.stdin.on("error", reject);
  });
}

function emit(result) {
  process.stdout.write(JSON.stringify(result) + "\n");
}

/** Tag every visible form control in a frame and describe it. */
async function describeFields(frame) {
  return frame.evaluate(() => {
    const isVisible = (el) => {
      const style = window.getComputedStyle(el);
      return style.visibility !== "hidden" && style.display !== "none" && el.getClientRects().length > 0;
    };
    const labelFor = (el) => {
      const parts = [];
      if (el.id) {
        const label = document.querySelector(`label[for="${CSS.escape(el.id)}"]`);
        if (label) parts.push(label.innerText);
      }
      const wrapping = el.closest("label");
      if (wrapping) parts.push(wrapping.innerText);
      const labelledBy = el.getAttribute("aria-labelledby");
      if (labelledBy) {
        labelledBy.split(/\s+/).forEach((id) => {
          const node = document.getElementById(id);
          if (node) parts.push(node.innerText);
        });
      }
      return parts.join(" ");
    };

    const fields = [];
    document.querySelectorAll("input, textarea").forEach((el, idx) => {
      const type = (el.getAttribute("type") || "text").toLowerCase();
      if (["hidden", "submit", "button", "checkbox", "radio", "password", "image", "reset"].includes(type)) return;
      // File inputs are frequently visually hidden behind a styled button.
      if (type !== "file" && !isVisible(el)) return;
      if (el.disabled || el.readOnly) return;

      el.setAttribute("data-autoapply-idx", String(idx));
      fields.push({
        idx,
        type,
        tag: el.tagName.toLowerCase(),
        empty: !el.value,
        descriptor: [
          el.name,
          el.id,
          el.placeholder,
          el.getAttribute("aria-label"),
          el.getAttribute("autocomplete"),
          labelFor(el),
        ]
          .filter(Boolean)
          .join(" ")
          .toLowerCase()
          .replace(/\s+/g, " ")
          .trim(),
      });
    });
    return fields;
  });
}

// Fields about someone/something other than the candidate (e.g. "Company name").
const NOT_CANDIDATE = /company|employer|school|university|reference|referr|manager|emergency/;

function matchField(descriptor) {
  if (NOT_CANDIDATE.test(descriptor)) return null;
  for (const rule of FIELD_RULES) {
    if (rule.pattern.test(descriptor)) return rule.key;
  }
  return null;
}

/** Fill one frame's fields; returns { filled: [...], resumeUploaded }. */
async function fillFrame(frame, candidate, resumePath) {
  const fields = await describeFields(frame);
  const filled = [];
  const usedKeys = new Set();
  let resumeUploaded = false;

  // Resume upload — prefer an input that mentions resume/CV, else the first file input.
  const fileInputs = fields.filter((f) => f.type === "file");
  const resumeInput =
    fileInputs.find((f) => /resume|cv|curriculum/.test(f.descriptor) && !/cover/.test(f.descriptor)) ||
    fileInputs.find((f) => !/cover/.test(f.descriptor));
  if (resumeInput) {
    const handle = await frame.$(`[data-autoapply-idx="${resumeInput.idx}"]`);
    if (handle) {
      await handle.uploadFile(resumePath);
      resumeUploaded = true;
      filled.push("resume");
    }
  }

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
    await handle.click({ clickCount: 3 });
    await handle.type(String(value), { delay: 15 });
    usedKeys.add(key);
    filled.push(key);
  }

  return { filled, resumeUploaded };
}

/** Click the first visible button/link whose text matches `pattern`. */
async function clickByText(frame, selector, pattern) {
  const handles = await frame.$$(selector);
  for (const handle of handles) {
    const info = await handle.evaluate((el) => ({
      text: (el.innerText || el.value || el.getAttribute("aria-label") || "").trim(),
      visible: el.getClientRects().length > 0,
    }));
    if (info.visible && pattern.test(info.text)) {
      await handle.click();
      return true;
    }
  }
  return false;
}

async function hasFormFields(page) {
  for (const frame of page.frames()) {
    const count = await frame
      .$$eval('input[type="email"], input[type="file"], input[name*="name" i]', (els) => els.length)
      .catch(() => 0);
    if (count > 0) return true;
  }
  return false;
}

async function settle(page, timeoutMs) {
  await Promise.race([
    page.waitForNetworkIdle({ idleTime: 750, timeout: timeoutMs }).catch(() => {}),
    new Promise((r) => setTimeout(r, Math.min(timeoutMs, 8000))),
  ]);
}

async function run(input) {
  const {
    url,
    resumePath,
    candidate = {},
    submit = false,
    headless = true,
    screenshotPath,
    timeoutMs = 90000,
    executablePath,
    userDataDir,
  } = input;

  if (!url) return { status: "error", message: "No application URL provided." };
  if (!resumePath) return { status: "error", message: "No resume path provided." };

  const launchOptions = {
    headless,
    executablePath: executablePath || undefined,
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--disable-dev-shm-usage"],
  };
  if (userDataDir) {
    launchOptions.userDataDir = userDataDir;
  }

  const browser = await puppeteer.launch(launchOptions);

  const result = {
    status: "error",
    message: "",
    filled: [],
    resumeUploaded: false,
    submitted: false,
    screenshot: null,
    finalUrl: url,
  };

  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(timeoutMs);
    await page.setViewport({ width: 1280, height: 900 });
    await page.goto(url, { waitUntil: "domcontentloaded", timeout: timeoutMs });
    await settle(page, 15000);

    // Many job pages show the description first and an "Apply" button to reach the form.
    if (!(await hasFormFields(page))) {
      const clicked = await clickByText(page.mainFrame(), "a, button", APPLY_BUTTON_TEXT);
      if (clicked) {
        await settle(page, 15000);
      }
    }

    if (await page.$(CAPTCHA_SELECTOR)) {
      result.status = "blocked";
      result.message = "CAPTCHA detected — finish this application manually.";
    } else if (await page.$('input[type="password"]')) {
      if (!userDataDir) {
        // No persistent profile — can't handle login
        result.status = "blocked";
        result.message = "Login required — sign in and apply manually, or set CHROME_USER_DATA_DIR for persistent login.";
      } else if (headless) {
        // Headless mode can't accept interactive login — tell Python to relaunch visibly
        result.status = "login_needed";
        result.message = "Login required — will relaunch browser in visible mode for manual login.";
      } else {
        // Visible mode with persistent profile — wait for the user to log in
        process.stderr.write("⏳ Waiting for you to log in (up to 120s)...\n");

        // Wait for the password field to disappear (= login completed)
        try {
          await page.waitForFunction(
            () => !document.querySelector('input[type="password"]'),
            { timeout: 120000, polling: 2000 }
          );
          // Login succeeded — wait for the page to settle after redirect
          await settle(page, 15000);

          // The page may have redirected back to the job page or to a dashboard.
          // Navigate back to the application URL if needed.
          if (!page.url().includes(new URL(url).hostname)) {
            await page.goto(url, { waitUntil: "domcontentloaded", timeout: timeoutMs });
            await settle(page, 15000);
          }

          // Click "Apply" if needed
          if (!(await hasFormFields(page))) {
            const clicked = await clickByText(page.mainFrame(), "a, button", APPLY_BUTTON_TEXT);
            if (clicked) {
              await settle(page, 15000);
            }
          }

          process.stderr.write("✅ Login successful! Filling the form...\n");

          // Now fill the form (same logic as the normal path below)
          for (const frame of page.frames()) {
            try {
              const { filled, resumeUploaded } = await fillFrame(frame, candidate, resumePath);
              result.filled.push(...filled);
              result.resumeUploaded = result.resumeUploaded || resumeUploaded;
            } catch (err) {
              // Cross-origin or detached frames — skip them.
            }
          }

          if (result.filled.length === 0) {
            result.status = "no_form";
            result.message = "Logged in, but could not find an application form on this page.";
          } else if (!submit) {
            result.status = "filled";
            result.message = "Logged in and form filled — review the screenshot and submit manually (AUTO_APPLY_SUBMIT is off).";
          } else {
            let clicked = false;
            for (const frame of page.frames()) {
              clicked = await clickByText(
                frame,
                'button[type="submit"], input[type="submit"], button',
                SUBMIT_BUTTON_TEXT
              ).catch(() => false);
              if (clicked) break;
            }
            if (!clicked) {
              result.status = "filled";
              result.message = "Logged in and form filled but no submit button was found.";
            } else {
              await settle(page, 20000);
              const bodyText = await page.evaluate(() => document.body.innerText).catch(() => "");
              result.submitted = true;
              if (SUCCESS_TEXT.test(bodyText)) {
                result.status = "submitted";
                result.message = "Application submitted successfully after login.";
              } else {
                result.status = "submit_unconfirmed";
                result.message = "Submit clicked after login, but no confirmation detected — check the screenshot.";
              }
            }
          }
        } catch (loginErr) {
          result.status = "blocked";
          result.message = "Login timed out — please run the login setup and try again.";
        }
      }
    } else {
      for (const frame of page.frames()) {
        try {
          const { filled, resumeUploaded } = await fillFrame(frame, candidate, resumePath);
          result.filled.push(...filled);
          result.resumeUploaded = result.resumeUploaded || resumeUploaded;
        } catch (err) {
          // Cross-origin or detached frames — skip them.
        }
      }

      if (result.filled.length === 0) {
        result.status = "no_form";
        result.message = "Could not find an application form on this page.";
      } else if (!submit) {
        result.status = "filled";
        result.message = "Form filled — review the screenshot and submit manually (AUTO_APPLY_SUBMIT is off).";
      } else {
        let clicked = false;
        for (const frame of page.frames()) {
          clicked = await clickByText(
            frame,
            'button[type="submit"], input[type="submit"], button',
            SUBMIT_BUTTON_TEXT
          ).catch(() => false);
          if (clicked) break;
        }
        if (!clicked) {
          result.status = "filled";
          result.message = "Form filled but no submit button was found.";
        } else {
          await settle(page, 20000);
          const bodyText = await page.evaluate(() => document.body.innerText).catch(() => "");
          result.submitted = true;
          if (SUCCESS_TEXT.test(bodyText)) {
            result.status = "submitted";
            result.message = "Application submitted.";
          } else {
            result.status = "submit_unconfirmed";
            result.message = "Submit clicked, but no confirmation was detected — check the screenshot.";
          }
        }
      }
    }

    result.finalUrl = page.url();
    if (screenshotPath) {
      await page.screenshot({ path: screenshotPath, fullPage: true });
      result.screenshot = screenshotPath;
    }
  } catch (err) {
    result.status = "error";
    result.message = String(err && err.message ? err.message : err).slice(0, 500);
  } finally {
    await browser.close();
  }

  return result;
}

(async () => {
  let input;
  try {
    input = JSON.parse(await readStdin());
  } catch (err) {
    emit({ status: "error", message: `Invalid JSON input: ${err.message}` });
    process.exit(1);
  }
  try {
    emit(await run(input));
  } catch (err) {
    emit({ status: "error", message: String(err && err.message ? err.message : err).slice(0, 500) });
    process.exit(1);
  }
})();
