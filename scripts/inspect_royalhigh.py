"""Recon royalhigh marketplace API from inside the logged-in browser.

Prints (never secret values): page title/url, whether a JWT/user exists in
localStorage, user-object keys/username, __NEXT_DATA__ presence, and every
XHR/fetch URL+status the page made. No token/cookie values are printed.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from traderie.config import Settings
from traderie.stealth import stealth_context

URL = "https://traderie.com/royalhigh"


async def main() -> None:
    settings = Settings()  # headed real Chrome, Traderie persistent profile
    seen: list[str] = []

    async with stealth_context(settings) as context:
        page = await context.new_page()

        def on_response(resp) -> None:
            try:
                if resp.request.resource_type in {"xhr", "fetch"}:
                    seen.append(f"{resp.status} {resp.request.method} {resp.url}")
            except Exception:
                pass

        page.on("response", on_response)
        await page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
        await page.wait_for_timeout(8000)
        print(f"title={await page.title()}")
        print(f"url={page.url}")
        info = await page.evaluate(
            """() => {
              const out = {has_jwt: !!localStorage.getItem('jwt'),
                           jwt_len: (localStorage.getItem('jwt') || '').length};
              try {
                const u = JSON.parse(localStorage.getItem('user') || 'null');
                out.user_keys = u ? Object.keys(u).slice(0, 30) : null;
                out.username = u && (u.username || u.name || null);
                out.user_id = u && (u.id || u._id || u.userId || null);
              } catch (e) { out.user_parse_error = String(e); }
              const nd = document.getElementById('__NEXT_DATA__');
              out.has_next_data = !!nd;
              out.next_data_len = nd ? nd.textContent.length : 0;
              out.body_text_head = (document.body?.innerText || '').slice(0, 600);
              return out;
            }"""
        )
        for k, v in info.items():
            print(f"{k}={v!r}")
        print("--- xhr/fetch responses ---")
        for line in seen:
            print(line)
        # keep a screenshot for eyeballing challenge vs app
        shot = Path("data/royalhigh-recon.png")
        await page.screenshot(path=str(shot))
        print(f"screenshot={shot}")


if __name__ == "__main__":
    asyncio.run(main())
