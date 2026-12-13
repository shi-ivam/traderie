"""Launch Traderie (royalhigh) headed on Traderie's persistent profile.

Log in in the browser window; auth (cookies / local storage) persists in
data/browser/chromium-profile. Stays open until SIGTERM/SIGINT (or the
window is closed), then closes the context gracefully so the session is
flushed to disk.

Stop with:  kill -TERM <pid>   (see data/login-royalhigh.pid)
"""

from __future__ import annotations

import asyncio
import json
import signal
from datetime import datetime, timezone
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from traderie.config import Settings
from traderie.stealth import goto_retry, stealth_context

URL = "https://traderie.com/royalhigh"


async def main() -> None:
    settings = Settings(playwright_headless=False, browser_start_minimized=False)  # login always opens a visible window
    print(f"profile={settings.chromium_profile_dir}", flush=True)
    print(f"url={URL}", flush=True)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass
    async with stealth_context(settings) as context:
        page = await context.new_page()
        await goto_retry(page, URL)
        try:
            await page.bring_to_front()
        except Exception:
            pass
        print(f"title={await page.title()} url={page.url}", flush=True)
        print("LOGIN_READY: log in in the browser window; tell the agent when done.", flush=True)
        # Stay alive until told to stop (or user closes the last page).
        while not stop.is_set():
            if page.is_closed():
                break
            try:
                await asyncio.wait_for(stop.wait(), timeout=2.0)
            except TimeoutError:
                continue
        status = {"checked_at": datetime.now(timezone.utc).isoformat(), "jwt_present": False,
                  "username": None, "state": "unknown"}
        try:
            info = await page.evaluate(
                """() => {
                  let username = null;
                  try { username = (JSON.parse(localStorage.getItem('user') || '{}')).username || null; } catch (e) {}
                  return {jwt_present: !!localStorage.getItem('jwt'), username};
                }"""
            )
            status.update(info)
            status["state"] = "logged_in" if info.get("jwt_present") else "logged_out"
            status["final_url"] = page.url
            print(f"final_url={page.url} title={await page.title()}", flush=True)
        except Exception:
            print("final_url=<page closed>", flush=True)
        try:
            status_path = Path(__file__).resolve().parents[1] / "data" / "login_status.json"
            status_path.parent.mkdir(parents=True, exist_ok=True)
            status_path.write_text(json.dumps(status, indent=2), encoding="utf-8")
            print(f"LOGIN_STATUS_WRITTEN state={status['state']} username={status.get('username')}", flush=True)
        except Exception:
            print("LOGIN_STATUS_WRITE_FAILED", flush=True)
    print("LOGIN_SESSION_CLOSED (profile persisted)", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
