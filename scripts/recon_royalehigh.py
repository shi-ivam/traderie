"""Recon https://traderie.com/royalehigh (light): title, DOM links, API resources."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from traderie.config import Settings
from traderie.stealth import stealth_context

URL = "https://traderie.com/royalehigh"


async def main() -> None:
    settings = Settings()
    async with stealth_context(settings) as context:
        page = await context.new_page()
        await page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
        await page.wait_for_timeout(6000)
        for _ in range(3):
            await page.mouse.wheel(0, 3000)
            await page.wait_for_timeout(1200)
        print(f"title={await page.title()}")
        print(f"url={page.url}")
        info = await page.evaluate(
            """() => {
              const links = Array.from(document.querySelectorAll('a[href]'))
                .map(a => a.getAttribute('href'))
                .filter(h => h && /item|trade|listing|post|\\/ad\\//i.test(h));
              return {
                has_jwt: !!localStorage.getItem('jwt'),
                text_len: (document.body?.innerText || '').length,
                text_head: (document.body?.innerText || '').slice(0, 900),
                sample_links: [...new Set(links)].slice(0, 25),
                link_count: links.length,
              };
            }"""
        )
        print(f"has_jwt={info['has_jwt']} text_len={info['text_len']} links={info['link_count']}")
        print(f"text_head={info['text_head']!r}")
        for u in info["sample_links"]:
            print(f"  link: {u}")
        entries = await page.evaluate(
            """() => performance.getEntriesByType('resource')
              .map(e => e.name).filter(u => u.includes('traderie.com/api'))"""
        )
        print("--- api resources ---")
        for u in dict.fromkeys(entries):
            print(u)


if __name__ == "__main__":
    asyncio.run(main())
