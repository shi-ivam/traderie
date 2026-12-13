"""Headless stealth-launch smoke test.

Launches a **fresh** Traderie-local profile (seeding off), visits a local
data page, and prints where the profile was created. Run from the project
root:  .venv/bin/python scripts/smoke_stealth.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from traderie.config import Settings
from traderie.stealth import stealth_context


async def main() -> None:
    settings = Settings(
        playwright_browser="chromium",
        playwright_headless=True,
        browser_seed_from_daily_profile=False,
    )
    print(f"profile_dir={settings.resolve_browser_user_data_dir()}")
    print(f"inside_traderie_data={settings.chromium_profile_dir.is_relative_to(settings.data_dir)}")
    async with stealth_context(settings) as context:
        page = await context.new_page()
        await page.goto("data:text/html,<title>stealth-ok</title><h1>ok</h1>")
        print(f"title={await page.title()}")
        print(f"webdriver={await page.evaluate('navigator.webdriver')}")
    print(f"profile_created={(settings.chromium_profile_dir / 'Default').is_dir()}")


if __name__ == "__main__":
    asyncio.run(main())
