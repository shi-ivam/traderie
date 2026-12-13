"""Fetch per-item recent completed trades + backfill seller review counts.

Trades endpoint (item page "Recent Trades" tab):
  GET /api/royalehigh/offers?accepted=true&currBuyer=<me>&properties=true
      &completed=true&item=<item_id>[&page=N]
  -> {offers: [...], nextPage, version}   (20/page)

Stored in `item_trades`. Resumable: items already present are skipped
unless --force. JWT used in-page only.

Also backfills listings.seller_reviews / seller_score from seller_json
(`reviews` = review count shown next to usernames on Traderie).
Refreshing listings with scripts/build_royalehigh_db.py resets those two
columns; the dashboard falls back to json_extract(seller_json) meanwhile,
and re-running this script backfills again.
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

SCHEMA = """
CREATE TABLE IF NOT EXISTS item_trades (
  item_id TEXT, trade_id TEXT,
  buyer_id TEXT, seller_id TEXT, seller_username TEXT,
  diamonds_paid REAL, consideration_json TEXT, listing_prices_json TEXT,
  created_at TEXT, updated_at TEXT, raw_json TEXT, fetched_at TEXT,
  PRIMARY KEY (item_id, trade_id)
);
CREATE INDEX IF NOT EXISTS idx_trades_item ON item_trades(item_id);
CREATE INDEX IF NOT EXISTS idx_trades_updated ON item_trades(updated_at DESC);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def backfill_seller_reviews(con: sqlite3.Connection) -> int:
    cols = [r[1] for r in con.execute("PRAGMA table_info(listings)")]
    if "seller_reviews" not in cols:
        con.execute("ALTER TABLE listings ADD COLUMN seller_reviews INTEGER")
    if "seller_score" not in cols:
        con.execute("ALTER TABLE listings ADD COLUMN seller_score REAL")
    n = 0
    for lid, sj in con.execute("SELECT id, seller_json FROM listings").fetchall():
        try:
            s = json.loads(sj) if sj else {}
        except Exception:
            s = {}
        if isinstance(s, dict) and (s.get("reviews") is not None or s.get("score") is not None):
            con.execute(
                "UPDATE listings SET seller_reviews=?, seller_score=? WHERE id=?",
                (s.get("reviews"), s.get("score"), lid),
            )
            n += 1
    con.commit()
    return n


def diamonds_in(prices: Any) -> float | None:
    if not isinstance(prices, list):
        return None
    total = 0.0
    found = False
    for p in prices:
        if isinstance(p, dict) and p.get("name") == "Diamonds" and p.get("quantity") is not None:
            total += float(p["quantity"])
            found = True
    return total if found else None


def trade_row(item_id: str, offer: dict[str, Any], fetched_at: str) -> tuple:
    listing = offer.get("listing") or {}
    seller = listing.get("seller") or {}
    dia = diamonds_in(offer.get("prices"))
    if dia is None:
        dia = diamonds_in(listing.get("prices"))
    return (
        item_id, str(offer.get("id")),
        str(offer.get("user_id")) if offer.get("user_id") is not None else None,
        str(seller.get("id")) if seller.get("id") is not None else None,
        seller.get("username"), dia,
        json.dumps(offer.get("prices"), ensure_ascii=False),
        json.dumps(listing.get("prices"), ensure_ascii=False),
        offer.get("created_at"), offer.get("updated_at"),
        json.dumps(offer, ensure_ascii=False), fetched_at,
    )


FETCH_JS = """async ([jobs]) => {
  const H = {Authorization: 'Bearer ' + (localStorage.getItem('jwt') || '')};
  const me = (JSON.parse(localStorage.getItem('user') || '{}')).id || '';
  async function fetchItem([itemId, maxPages]) {
    const pages = [];
    for (let p = 0; p < maxPages; p++) {
      const pageParam = p === 0 ? '' : `&page=${p}`;
      const u = `/api/royalehigh/offers?accepted=true&currBuyer=${me}&properties=true&completed=true&item=${itemId}${pageParam}`;
      let last = null;
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          const r = await fetch(u, {credentials: 'include', headers: H});
          if ((r.status === 429 || r.status === 503) && attempt === 0) {
            await new Promise(res => setTimeout(res, 900));
            continue;
          }
          last = r.status === 200 ? await r.json() : {__error_status: r.status};
          break;
        } catch (e) { last = {__error: String(e)}; }
      }
      pages.push(last || {__error: 'no-response'});
      await new Promise(res => setTimeout(res, 30));
      const arr = (last && last.offers) || [];
      if (!arr.length || last.nextPage === null || last.nextPage === -1) break;
    }
    return {item_id: itemId, pages};
  }
  const results = new Array(jobs.length);
  let next = 0;
  async function worker() {
    while (next < jobs.length) {
      const i = next++;
      results[i] = await fetchItem(jobs[i]);
    }
  }
  await Promise.all([worker(), worker(), worker(), worker(), worker()]);
  return results;
}"""


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-pages-per-item", type=int, default=2)
    ap.add_argument("--chunk-items", type=int, default=25)
    ap.add_argument("--force", action="store_true", help="refetch items already in item_trades")
    args = ap.parse_args()

    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    n_back = backfill_seller_reviews(con)
    print(f"seller_reviews backfilled rows={n_back}", flush=True)

    have = set() if args.force else {r[0] for r in con.execute("SELECT DISTINCT item_id FROM item_trades")}
    todo = [r[0] for r in con.execute(
        """SELECT i.id FROM items i
           LEFT JOIN community_values cv ON cv.scope='all' AND cv.item_id=i.id AND cv.variant_id_text=''
           ORDER BY (SELECT COUNT(*) FROM listings l WHERE l.item_id=i.id) DESC,
                    COALESCE(cv.value_amount, 0) DESC"""
    ) if r[0] not in have]
    print(f"items_total_todo={len(todo)} already_have={len(have)}", flush=True)

    fetched_at = now_iso()
    t0 = time.time()
    total_new = 0
    settings = Settings(**browser_mode_kwargs())
    async with stealth_context(settings) as context:
        page = await context.new_page()
        await goto_retry(page, PAGE_URL)
        await page.wait_for_timeout(3000)
        has_jwt = await page.evaluate("() => !!localStorage.getItem('jwt')")
        print(f"logged_in_jwt={has_jwt}", flush=True)
        if (await page.title()).strip().lower().startswith("just a moment"):
            print("CHALLENGE_BLOCKED: site bot-check stopped the headless browser", flush=True)
            raise SystemExit(3)

        if not has_jwt:
            raise SystemExit("no JWT — log in first (scripts/login_royalhigh.py)")
        for start in range(0, len(todo), args.chunk_items):
            chunk = todo[start:start + args.chunk_items]
            jobs = [[iid, args.max_pages_per_item] for iid in chunk]
            results = await page.evaluate(FETCH_JS, [jobs])
            for res in results:
                iid = res["item_id"]
                for j in res["pages"]:
                    offers = j.get("offers") or []
                    if j.get("__error_status") or j.get("__error"):
                        print(f"  item {iid}: error {j.get('__error_status') or j.get('__error')}", flush=True)
                        continue
                    rows = [trade_row(iid, o, fetched_at) for o in offers if isinstance(o, dict)]
                    con.executemany(
                        "INSERT OR REPLACE INTO item_trades VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                        rows,
                    )
                    total_new += len(rows)
            con.commit()
            print(f"progress {min(start + len(chunk), len(todo))}/{len(todo)} items "
                  f"new_trades~{total_new} elapsed={time.time()-t0:.0f}s", flush=True)

    covered = con.execute("SELECT COUNT(DISTINCT item_id) FROM item_trades").fetchone()[0]
    n_trades = con.execute("SELECT COUNT(*) FROM item_trades").fetchone()[0]
    con.executemany(
        "INSERT OR REPLACE INTO meta VALUES (?,?)",
        [("item_trades_fetched_at", fetched_at),
         ("item_trades_items_covered", str(covered)),
         ("item_trades_rows", str(n_trades)),
         ("item_trades_max_pages_per_item", str(args.max_pages_per_item))],
    )
    con.commit()
    print(f"DONE trades={n_trades} items_covered={covered} elapsed={time.time()-t0:.0f}s", flush=True)
    con.close()


if __name__ == "__main__":
    asyncio.run(main())
