"""Probe royalhigh marketplace API: scroll-triggered XHRs + candidate routes.

In-page fetch only; prints status/top-level keys/item keys, never tokens.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from traderie.config import Settings
from traderie.stealth import stealth_context

URL = "https://traderie.com/royalhigh"


async def main() -> None:
    settings = Settings()
    async with stealth_context(settings) as context:
        page = await context.new_page()
        await page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
        await page.wait_for_timeout(5000)
        # scroll to trigger lazy marketplace loads
        for _ in range(8):
            await page.mouse.wheel(0, 3000)
            await page.wait_for_timeout(1500)
        entries = await page.evaluate(
            """() => performance.getEntriesByType('resource')
              .map(e => e.name)
              .filter(u => u.includes('traderie.com/api'))"""
        )
        print("--- traderie api resources after scroll ---")
        for u in dict.fromkeys(entries):
            print(u)
        print(f"title={await page.title()} url={page.url}")

        probe = await page.evaluate(
            """async () => {
              const cands = [
                '/api/games?game=royalhigh',
                '/api/items?game=royalhigh&page=1&limit=5',
                '/api/listings?game=royalhigh&page=1&limit=5',
                '/api/marketplace?game=royalhigh&page=1&limit=5',
                '/api/trades?game=royalhigh&page=1&limit=5',
                '/api/search?game=royalhigh&page=1&limit=5',
                '/api/public/items?game=royalhigh',
                '/api/inventory?game=royalhigh',
                '/api/items?game=royalhigh',
                '/api/listings?gameSlug=royalhigh&page=1',
              ];
              const out = [];
              for (const u of cands) {
                try {
                  const r = await fetch(u, {credentials: 'include'});
                  const ct = r.headers.get('content-type') || '';
                  let shape = '';
                  if (ct.includes('json')) {
                    const j = await r.json();
                    if (Array.isArray(j)) shape = `array[${j.length}] keys=${j[0] ? Object.keys(j[0]).slice(0,15).join(',') : ''}`;
                    else shape = `obj keys=${Object.keys(j).slice(0,15).join(',')}`;
                  } else {
                    shape = 'non-json len=' + (await r.text()).length;
                  }
                  out.push(`${r.status} ${u} :: ${shape}`);
                } catch (e) { out.push(`ERR ${u} :: ${e}`); }
              }
              return out;
            }"""
        )
        print("--- candidate probes ---")
        for line in probe:
            print(line)


if __name__ == "__main__":
    asyncio.run(main())
