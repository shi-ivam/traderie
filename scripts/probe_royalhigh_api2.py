"""Probe2: DOM listing links, JS-bundle /api strings, Bearer-authenticated fetches.

Token never leaves the page (read + used in-page, only lengths printed).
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
    settings = Settings()
    async with stealth_context(settings) as context:
        page = await context.new_page()
        await page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
        await page.wait_for_timeout(6000)
        for _ in range(4):
            await page.mouse.wheel(0, 3000)
            await page.wait_for_timeout(1200)

        dom = await page.evaluate(
            """() => {
              const links = Array.from(document.querySelectorAll('a[href]'))
                .map(a => a.getAttribute('href'))
                .filter(h => h && /item|trade|listing|post|ad\\//i.test(h));
              return {
                text_len: (document.body?.innerText || '').length,
                sample_links: [...new Set(links)].slice(0, 25),
                link_count: links.length,
              };
            }"""
        )
        print(f"DOM text_len={dom['text_len']} listing_links={dom['link_count']}")
        for u in dom["sample_links"]:
            print(f"  link: {u}")

        bundles = await page.evaluate(
            """async () => {
              const urls = performance.getEntriesByType('resource')
                .map(e => e.name).filter(u => u.includes('.js') && u.includes('traderie.com'));
              const found = new Set();
              for (const u of urls.slice(0, 40)) {
                try {
                  const t = await (await fetch(u)).text();
                  for (const m of t.matchAll(/\\/api\\/[a-zA-Z0-9_\\-\\/]+/g)) found.add(m[0]);
                } catch (e) {}
              }
              return [...found].sort();
            }"""
        )
        print("--- /api strings in JS bundles ---")
        for u in bundles:
            print(u)

        probe = await page.evaluate(
            """async () => {
              const jwt = localStorage.getItem('jwt') || '';
              const H = {Authorization: 'Bearer ' + jwt};
              const cands = [
                '/api/public/items?game=royalhigh',
                '/api/items?game=royalhigh&page=1&limit=5',
                '/api/listings?game=royalhigh&page=1&limit=5',
                '/api/posts?game=royalhigh&page=1&limit=5',
                '/api/trades?game=royalhigh&page=1&limit=5',
                '/api/marketplace?game=royalhigh&page=1&limit=5',
                '/api/public/listings?game=royalhigh&page=1&limit=5',
                '/api/public/posts?game=royalhigh&page=1&limit=5',
                '/api/public/trades?game=royalhigh&page=1&limit=5',
              ];
              const out = [];
              for (const u of cands) {
                try {
                  const r = await fetch(u, {credentials: 'include', headers: H});
                  const ct = r.headers.get('content-type') || '';
                  let shape = '';
                  if (ct.includes('json')) {
                    const j = await r.json();
                    const bag = Array.isArray(j) ? j : (j.items || j.listings || j.posts || j.trades || j.data || j.results || null);
                    if (Array.isArray(bag)) shape = `arrayField[${bag.length}] itemKeys=${bag[0] ? Object.keys(bag[0]).slice(0,18).join(',') : ''} sample=${JSON.stringify(bag[0] || {}).slice(0, 400)}`;
                    else shape = `obj keys=${Object.keys(j).slice(0,15).join(',')} sample=${JSON.stringify(j).slice(0, 300)}`;
                  } else shape = 'non-json';
                  out.push(`${r.status} ${u} :: ${shape}`);
                } catch (e) { out.push(`ERR ${u} :: ${e}`); }
              }
              return out;
            }"""
        )
        print("--- Bearer-authenticated probes ---")
        for line in probe:
            print(line)


if __name__ == "__main__":
    asyncio.run(main())
