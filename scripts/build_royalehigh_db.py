"""Build a local SQLite copy of the Royale High marketplace via the API.

Data path (all inside the logged-in headed stealth browser; the JWT is read
and used in-page only, never printed or stored):

  items    GET /api/royalehigh/items?variants=true&size=100&page=N   (catalog)
  listings GET /api/royalehigh/listings?itemTags=true&selling=<side>
                 &auction=false&page=N&size=50                      (nextPage)

Output: data/royalehigh.db with normalized tables + full raw JSON per row.
Re-running refreshes rows (INSERT OR REPLACE) and stamps fetched_at.

Usage:
  .venv/bin/python scripts/build_royalehigh_db.py [--items-max-pages N]
      [--listings-max-pages N]   (0 = fetch until the API runs dry)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from traderie.config import Settings, browser_mode_kwargs
from traderie.stealth import goto_retry, stealth_context

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "royalehigh.db"
PAGE_URL = "https://traderie.com/royalehigh"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY, type TEXT, name TEXT, slug TEXT, img TEXT,
  buy_price REAL, active INTEGER, mode TEXT, created_at TEXT, unlocked_at TEXT,
  description TEXT, prices_json TEXT, variants_json TEXT, raw_json TEXT,
  fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS listings (
  id TEXT PRIMARY KEY, side TEXT, seller_id TEXT, seller_username TEXT,
  seller_rating INTEGER, seller_status TEXT,
  item_id TEXT, item_name TEXT, item_slug TEXT, item_type TEXT,
  variant_id TEXT, variant_name TEXT, amount INTEGER,
  selling INTEGER, make_offer INTEGER, free_flag INTEGER, active INTEGER,
  completed INTEGER, under_review INTEGER, total_offers TEXT, updated_at TEXT,
  currency_name TEXT, currency_quantity REAL,
  prices_json TEXT, item_json TEXT, seller_json TEXT, raw_json TEXT,
  fetched_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_listings_item ON listings(item_id);
CREATE INDEX IF NOT EXISTS idx_listings_seller ON listings(seller_id);
CREATE INDEX IF NOT EXISTS idx_listings_updated ON listings(updated_at);
CREATE INDEX IF NOT EXISTS idx_items_name ON items(name);
"""


def _item_row(it: dict[str, Any], fetched_at: str) -> tuple:
    return (
        str(it.get("id")), it.get("type"), it.get("name"), it.get("slug"),
        it.get("img"), it.get("buy_price"),
        None if it.get("active") is None else int(bool(it.get("active"))),
        it.get("mode"), it.get("created_at"), it.get("unlocked_at"),
        it.get("description"),
        json.dumps(it.get("prices"), ensure_ascii=False),
        json.dumps(it.get("variants"), ensure_ascii=False),
        json.dumps(it, ensure_ascii=False), fetched_at,
    )


def _listing_row(lst: dict[str, Any], side: str, fetched_at: str) -> tuple:
    item = lst.get("item") or {}
    seller = lst.get("seller") or {}
    prices = lst.get("prices") or []
    first_price = prices[0] if isinstance(prices, list) and prices else {}
    return (
        str(lst.get("id")), side,
        str(seller.get("id")) if seller.get("id") is not None else lst.get("seller_id"),
        seller.get("username") or seller.get("name"),
        seller.get("rating"), seller.get("status"),
        str(item.get("id")) if item.get("id") is not None else lst.get("item_id"),
        item.get("name"), item.get("slug"), item.get("type"),
        str(lst.get("variant_id")) if lst.get("variant_id") is not None else item.get("variant_name"),
        lst.get("variant_name") or item.get("variant_name"),
        lst.get("amount"),
        None if lst.get("selling") is None else int(bool(lst.get("selling"))),
        None if lst.get("make_offer") is None else int(bool(lst.get("make_offer"))),
        None if lst.get("free") is None else int(bool(lst.get("free"))),
        None if lst.get("active") is None else int(bool(lst.get("active"))),
        None if lst.get("completed") is None else int(bool(lst.get("completed"))),
        None if lst.get("under_review") is None else int(bool(lst.get("under_review"))),
        str(lst.get("total_offers")) if lst.get("total_offers") is not None else None,
        lst.get("updated_at"),
        first_price.get("name"), first_price.get("quantity"),
        json.dumps(lst.get("prices"), ensure_ascii=False),
        json.dumps(item, ensure_ascii=False),
        json.dumps(seller, ensure_ascii=False),
        json.dumps(lst, ensure_ascii=False), fetched_at,
    )


FETCH_JS = """async ([urls]) => {
  const H = {Authorization: 'Bearer ' + (localStorage.getItem('jwt') || '')};
  const out = [];
  for (const u of urls) {
    try {
      const r = await fetch(u, {credentials: 'include', headers: H});
      const j = r.status === 200 ? await r.json() : {__error_status: r.status};
      out.push(j);
    } catch (e) { out.push({__error: String(e)}); }
    await new Promise(res => setTimeout(res, 120));
  }
  return out;
}"""


async def fetch_pages(page: Any, urls: list[str]) -> list[dict[str, Any]]:
    return await page.evaluate(FETCH_JS, [urls])


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--items-max-pages", type=int, default=0, help="0 = until API dry")
    ap.add_argument("--listings-max-pages", type=int, default=300, help="per side; 0 = until dry")
    ap.add_argument("--chunk", type=int, default=10)
    args = ap.parse_args()

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    started = now_iso()
    t0 = time.time()

    settings = Settings(**browser_mode_kwargs())
    async with stealth_context(settings) as context:
        page = await context.new_page()
        await goto_retry(page, PAGE_URL)
        await page.wait_for_timeout(4000)
        has_jwt = await page.evaluate("() => !!localStorage.getItem('jwt')")
        print(f"logged_in_jwt={has_jwt}", flush=True)
        if (await page.title()).strip().lower().startswith("just a moment"):
            print("CHALLENGE_BLOCKED: site bot-check stopped the headless browser", flush=True)
            raise SystemExit(3)

        if not has_jwt:
            raise SystemExit("no JWT in profile — log in first (scripts/login_royalhigh.py)")

        # ---- items catalog (finite) ----
        total_items = 0
        page_no = 0
        seen_first: set[str] = set()
        while True:
            if args.items_max_pages and page_no >= args.items_max_pages:
                break
            urls = [f"/api/royalehigh/items?variants=true&size=100&page={page_no + i}"
                    for i in range(args.chunk)]
            batch = await fetch_pages(page, urls)
            dry = False
            for j in batch:
                items = j.get("items") or []
                if not items or j.get("__error_status") or j.get("__error"):
                    dry = True
                    break
                first_id = str(items[0].get("id"))
                if first_id in seen_first:
                    dry = True
                    break
                seen_first.add(first_id)
                con.executemany(
                    "INSERT OR REPLACE INTO items VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    [_item_row(it, started) for it in items],
                )
                total_items += len(items)
                page_no += 1
                if len(items) < 100:
                    dry = True
                    break
            con.commit()
            print(f"items: pages={page_no} rows~{total_items} elapsed={time.time()-t0:.0f}s", flush=True)
            if dry:
                break
        items_complete = page_no > 0
        items_pages_done = page_no

        # ---- listings, both sides ----
        totals: dict[str, int] = {}
        complete: dict[str, bool] = {}
        for side, selling in (("selling", "true"), ("buying", "false")):
            page_no = 0
            seen: set[str] = set()
            side_done = False
            while True:
                if args.listings_max_pages and page_no >= args.listings_max_pages:
                    break
                urls = [
                    f"/api/royalehigh/listings?itemTags=true&selling={selling}&auction=false&page={page_no + i}&size=50"
                    for i in range(args.chunk)
                ]
                batch = await fetch_pages(page, urls)
                stop = False
                for j in batch:
                    listings = j.get("listings") or []
                    if not listings or j.get("__error_status") or j.get("__error"):
                        stop = True
                        side_done = True
                        break
                    fresh = [x for x in listings if str(x.get("id")) not in seen]
                    seen.update(str(x.get("id")) for x in listings)
                    con.executemany(
                        "INSERT OR REPLACE INTO listings (id,side,seller_id,seller_username,seller_rating,seller_status,item_id,item_name,item_slug,item_type,variant_id,variant_name,amount,selling,make_offer,free_flag,active,completed,under_review,total_offers,updated_at,currency_name,currency_quantity,prices_json,item_json,seller_json,raw_json,fetched_at) VALUES (%s)" % ",".join("?" * 28),
                        [_listing_row(x, side, started) for x in listings],
                    )
                    page_no += 1
                    nxt = j.get("nextPage")
                    if nxt is None or nxt == -1 or nxt <= page_no - 1 and not fresh:
                        stop = True
                        side_done = True
                        break
                    if not fresh:
                        stop = True
                        side_done = True
                        break
                con.commit()
                print(f"listings[{side}]: pages={page_no} unique={len(seen)} elapsed={time.time()-t0:.0f}s", flush=True)
                if stop:
                    break
            totals[side] = len(seen)
            complete[side] = side_done

    con.executemany(
        "INSERT OR REPLACE INTO meta VALUES (?,?)",
        [
            ("source_url", PAGE_URL),
            ("api_base", "https://traderie.com/api/royalehigh"),
            ("fetched_at", started),
            ("items_pages", str(items_pages_done)),
            ("items_rows_total", str(con.execute("SELECT COUNT(*) FROM items").fetchone()[0])),
            ("items_complete", str(items_complete)),
            ("listings_selling_unique", str(totals.get("selling", 0))),
            ("listings_buying_unique", str(totals.get("buying", 0))),
            ("listings_selling_complete", str(complete.get("selling", False))),
            ("listings_buying_complete", str(complete.get("buying", False))),
            ("listings_max_pages_per_side", str(args.listings_max_pages)),
            ("finished_at", now_iso()),
        ],
    )
    con.commit()
    n_items = con.execute("SELECT COUNT(*) FROM items").fetchone()[0]
    n_list = con.execute("SELECT COUNT(*) FROM listings").fetchone()[0]
    print(f"DONE db={DB_PATH} items={n_items} listings={n_list} "
          f"selling_complete={complete.get('selling')} buying_complete={complete.get('buying')} "
          f"elapsed={time.time()-t0:.0f}s", flush=True)
    con.close()


if __name__ == "__main__":
    asyncio.run(main())
