"""Recon: find the per-item recent-trades API on Traderie Royale High."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from traderie.config import Settings
from traderie.stealth import stealth_context

ITEM_ID = "875238830"
ITEM_SLUG = "14-karat-gold-infinity-chain"


async def main() -> None:
    async with stealth_context(Settings()) as context:
        page = await context.new_page()
        await page.goto("https://traderie.com/royalehigh/products?orderBy=posted-desc",
                        wait_until="domcontentloaded", timeout=60_000)
        await page.wait_for_timeout(6000)
        hrefs = await page.evaluate(
            """() => Array.from(document.querySelectorAll('a[href]'))
              .map(a => a.getAttribute('href'))
              .filter(h => h && /item|product/i.test(h))"""
        )
        print("item-ish hrefs on products page:")
        for h in dict.fromkeys(hrefs):
            print(f"  {h}")
        print(f"products_title={await page.title()} url={page.url}")

        # click first plausible item link
        clicked = await page.evaluate(
            """() => {
              const a = Array.from(document.querySelectorAll('a[href]'))
                .find(a => /\\/(item|product)s?\\//i.test(a.getAttribute('href') || ''));
              if (a) { a.click(); return a.getAttribute('href'); }
              return null;
            }"""
        )
        print(f"clicked={clicked}")
        if clicked:
            await page.wait_for_timeout(6000)
            print(f"after_click title={await page.title()} url={page.url}")
            res = await page.evaluate(
                """() => performance.getEntriesByType('resource').map(e=>e.name)
                  .filter(u=>u.includes('traderie.com/api'))"""
            )
            print("api after click:")
            for u in dict.fromkeys(res):
                print(f"  {u}")
            txt = await page.evaluate("() => (document.body?.innerText||'').slice(0, 700)")
            print(f"text_head={txt!r}")

        probe = await page.evaluate(
            """async ([iid, slug]) => {
              const H = {Authorization: 'Bearer ' + (localStorage.getItem('jwt') || '')};
              const cands = [
                `/api/royalehigh/items/${iid}/trades`,
                `/api/royalehigh/items/${slug}/trades`,
                `/api/royalehigh/trades?item=${iid}`,
                `/api/royalehigh/trades?item_id=${iid}`,
                `/api/royalehigh/items/trades?item_id=${iid}`,
                `/api/royalehigh/items/${iid}/history`,
                `/api/royalehigh/items/${iid}/recent-trades`,
                `/api/royalehigh/item/${iid}`,
                `/api/royalehigh/item/${slug}`,
                `/api/royalehigh/products/${slug}`,
                `/api/royalehigh/items?slug=${slug}`,
              ];
              const out = [];
              for (const u of cands) {
                try {
                  const r = await fetch(u, {credentials: 'include', headers: H});
                  const j = await r.json().catch(() => ({}));
                  const arr = Array.isArray(j) ? j : (j.trades || j.items || j.listings || j.data || null);
                  out.push(`${r.status} ${u} :: ${Array.isArray(arr) ? `array[${arr.length}] ${JSON.stringify(arr[0]||{}).slice(0,300)}` : `keys=${Object.keys(j).slice(0,10).join(',')} ${JSON.stringify(j).slice(0,300)}`}`);
                } catch (e) { out.push(`ERR ${u} ${e}`); }
              }
              return out;
            }""",
            [ITEM_ID, ITEM_SLUG],
        )
        print("--- endpoint probes ---")
        for line in probe:
            print(line)


if __name__ == "__main__":
    asyncio.run(main())
