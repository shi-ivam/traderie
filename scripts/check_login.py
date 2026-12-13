"""Headless login check: is the Traderie profile logged in, and as whom?

Writes data/login_status.json (the dashboard reads it). Prints no secrets.
Exit 0 either way (logged-out is a valid answer); 1 on browser errors.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from traderie.config import Settings
from traderie.stealth import goto_retry, stealth_context

ROOT = Path(__file__).resolve().parents[1]
URL = "https://traderie.com/royalehigh"


async def main() -> int:
    settings = Settings(playwright_headless=True, browser_start_minimized=False)
    print(f"checking login (headless) profile={settings.chromium_profile_dir}", flush=True)
    result: dict = {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "jwt_present": False,
        "username": None,
        "state": "logged_out",
    }
    async with stealth_context(settings) as context:
        page = await context.new_page()
        await goto_retry(page, URL)
        await page.wait_for_timeout(2500)
        try:
            info = await page.evaluate(
                """() => {
                  let username = null;
                  try { username = (JSON.parse(localStorage.getItem('user') || '{}')).username || null; } catch (e) {}
                  return {jwt_present: !!localStorage.getItem('jwt'), username};
                }"""
            )
            result.update(info)
            result["state"] = "logged_in" if info.get("jwt_present") else "logged_out"
            result["title"] = await page.title()
        except Exception as exc:
            result["error"] = f"{type(exc).__name__}: {exc}"
    status_path = ROOT / "data" / "login_status.json"
    status_path.parent.mkdir(parents=True, exist_ok=True)
    status_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"LOGIN_STATE={result['state']} username={result.get('username')} jwt_present={result.get('jwt_present')}", flush=True)
    if result.get("error"):
        print(f"error={result['error']}", flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
