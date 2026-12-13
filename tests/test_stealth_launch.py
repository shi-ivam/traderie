"""Runtime smoke: fresh Traderie profile is created by a stealth launch."""

from __future__ import annotations

from pathlib import Path

import pytest

from traderie.config import Settings
from traderie.stealth import SharedBrowserPool, stealth_context


@pytest.mark.asyncio
async def test_headless_launch_creates_traderie_profile(tmp_path: Path):
    s = Settings(
        data_dir=tmp_path / "data",
        playwright_browser="chromium",
        playwright_headless=True,
        browser_seed_from_daily_profile=False,
    )
    async with stealth_context(s) as context:
        page = await context.new_page()
        await page.goto("data:text/html,<title>ok</title><h1>hi</h1>")
        assert await page.title() == "ok"
    assert (tmp_path / "data" / "browser" / "chromium-profile" / "Default").is_dir()


@pytest.mark.asyncio
async def test_pool_gives_isolated_pages(tmp_path: Path):
    s = Settings(
        data_dir=tmp_path / "data",
        playwright_browser="chromium",
        playwright_headless=True,
        browser_seed_from_daily_profile=False,
    )
    pool = SharedBrowserPool(s)
    try:
        async with pool.acquire() as page:
            await page.goto("data:text/html,<title>one</title>")
            assert await page.title() == "one"
        async with pool.acquire() as page:
            await page.goto("data:text/html,<title>two</title>")
            assert await page.title() == "two"
    finally:
        await pool.aclose()
    assert (tmp_path / "data" / "browser" / "chromium-profile").is_dir()
