"""
One-time login setup — opens a visible Chrome browser with a persistent profile
so you can log in to Google (or any other service used by job application sites).

Usage:
    python -m application.login_setup [url]

The browser opens to a URL of your choice (default: https://accounts.google.com).
Log in, then close the browser window — your session cookies will be saved in the
persistent Chrome profile directory and reused by auto-apply on future runs.
"""

import asyncio
import json
import os
import shutil
import subprocess
import sys

# Ensure the project root is on the path so we can import config
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config import Config


async def login_setup(url: str = "https://accounts.google.com") -> None:
    """Open a visible browser with a persistent profile for login."""
    node = shutil.which("node")
    if not node:
        print("❌ Node.js is not installed — cannot launch Puppeteer.")
        return

    script_dir = os.path.dirname(Config.AUTO_APPLY_SCRIPT_PATH)
    if not os.path.isdir(os.path.join(script_dir, "node_modules", "puppeteer")):
        print("❌ Puppeteer is not installed — run `npm install` in the autoapply/ folder.")
        return

    user_data_dir = Config.CHROME_USER_DATA_DIR
    os.makedirs(user_data_dir, exist_ok=True)

    # We'll use a small inline Node script for the login flow
    login_script = r"""
const puppeteer = require("puppeteer");

(async () => {
    const url = process.argv[2] || "https://accounts.google.com";
    const userDataDir = process.argv[3] || "";

    console.log(`\n🌐 Opening browser to: ${url}`);
    console.log(`📁 Profile saved in: ${userDataDir}`);
    console.log(`\n   Log in to your account, then close this browser window.\n`);

    const launchOptions = {
        headless: false,
        args: ["--no-sandbox", "--disable-setuid-sandbox", "--start-maximized"],
    };
    if (userDataDir) {
        launchOptions.userDataDir = userDataDir;
    }

    const browser = await puppeteer.launch(launchOptions);
    const page = await browser.newPage();
    await page.setViewport({ width: 1280, height: 900 });
    await page.goto(url, { waitUntil: "domcontentloaded", timeout: 60000 });

    // Wait for the user to close the browser
    await new Promise((resolve) => {
        browser.on("disconnected", resolve);
    });

    console.log("\n✅ Browser closed. Your login session has been saved!");
    console.log("   Future auto-apply runs will use this session.\n");
})();
"""

    # Write the temp script
    login_script_path = os.path.join(script_dir, "_login_setup.js")
    with open(login_script_path, "w") as f:
        f.write(login_script)

    try:
        print("\n" + "=" * 60)
        print("  🔑 Login Setup — Persistent Browser Profile")
        print("=" * 60)
        print(f"\n  Opening browser to: {url}")
        print(f"  Profile directory:  {user_data_dir}")
        print(f"\n  ➡️  Log in to your Google account in the browser window.")
        print(f"  ➡️  Once logged in, close the browser to save your session.")
        print("=" * 60 + "\n")

        # Run synchronously so we can see the output
        proc = subprocess.run(
            [node, login_script_path, url, user_data_dir],
            cwd=script_dir,
        )

        if proc.returncode == 0:
            print("✅ Login session saved successfully!")
            print("   Your auto-apply will now use this session for future runs.")
        else:
            print(f"❌ Browser exited with code {proc.returncode}")

    finally:
        # Clean up temp script
        if os.path.exists(login_script_path):
            os.remove(login_script_path)


def main():
    url = sys.argv[1] if len(sys.argv) > 1 else "https://accounts.google.com"
    asyncio.run(login_setup(url))


if __name__ == "__main__":
    main()
