"""Probe royalehigh listings/items API shape + pagination (Bearer in-page)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from traderie.config import Settings
from traderie.stealth import stealth_context


async def main() -> None:
    settings = Settings()
    async with stealth_context(settings) as context:
        page = await context.new_page()
        await page.goto("https://traderie.com/royalehigh", wait_until="domcontentloaded", timeout=60_000)
        await page.wait_for_timeout(4000)
        out = await page.evaluate(
            """async () => {
              const H = {Authorization: 'Bearer ' + (localStorage.getItem('jwt') || '')};
              const urls = [
                '/api/royalehigh/listings?itemTags=true&selling=true&auction=false&page=0&size=8',
                '/api/royalehigh/listings?itemTags=true&selling=true&auction=false&page=1&size=8',
                '/api/royalehigh/listings?selling=true&auction=false&page=0&size=100',
                '/api/royalehigh/items?orderBy=posted-desc&variants=true&size=4',
                '/api/royalehigh/items?variants=true&size=100&page=0',
                '/api/royalehigh/items/hot?size=4',
              ];
              const res = [];
              for (const u of urls) {
                try {
                  const r = await fetch(u, {credentials: 'include', headers: H});
                  const j = await r.json();
                  const listField = ['listings','items','data','results','content'].find(k => Array.isArray(j[k]));
                  const first = listField ? j[listField][0] : null;
                  res.push({
                    url: u, status: r.status,
                    topKeys: Object.keys(j),
                    listField: listField || null,
                    listLen: listField ? j[listField].length : null,
                    meta: Object.fromEntries(Object.entries(j).filter(([k]) => !Array.isArray(j[k]))),
                    firstKeys: first ? Object.keys(first) : [],
                    firstSample: first ? JSON.stringify(first).slice(0, 900) : null,
                  });
                } catch (e) { res.push({url: u, error: String(e)}); }
              }
              return res;
            }"""
        )
        for r in out:
            print(f"== {r.get('status')} {r['url']}")
            if "error" in r:
                print(f"   ERR {r['error']}")
                continue
            print(f"   topKeys={r['topKeys']} listField={r['listField']} len={r['listLen']}")
            print(f"   meta={r['meta']}")
            print(f"   firstKeys={r['firstKeys']}")
            print(f"   firstSample={r['firstSample']}")


if __name__ == "__main__":
    asyncio.run(main())
