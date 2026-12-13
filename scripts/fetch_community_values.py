"""Fetch Traderie Community Values into data/royalehigh.db.

Endpoint (from the /royalehigh/values page):
  GET /api/royalehigh/items/values[?type=<Type>]
  -> {prices: [{id, item_id, name, slug, type, img, active, mode,
                values: [{key, demand, trades, user_value,
                          value_change, demand_change, variant_id}]}],
      version}

Stored in table `community_values` (one row per item x variant entry),
for both the unfiltered call (scope='all') and each item type
(scope=<type>). JWT is used in-page only; never printed or stored.
Re-running refreshes rows for scopes fetched.
"""

from __future__ import annotations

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
PAGE_URL = "https://traderie.com/royalehigh/values"

SCHEMA = """
CREATE TABLE IF NOT EXISTS community_values (
  scope TEXT, item_id TEXT, variant_id_text TEXT,
  name TEXT, slug TEXT, type TEXT, img TEXT, active INTEGER, mode TEXT,
  rank_in_fetch INTEGER,
  value_amount REAL, demand REAL, trades REAL,
  value_change REAL, demand_change REAL, variant_id TEXT,
  values_json TEXT, raw_json TEXT, fetched_at TEXT,
  PRIMARY KEY (scope, item_id, variant_id_text)
);
CREATE INDEX IF NOT EXISTS idx_cv_value ON community_values(value_amount DESC);
CREATE INDEX IF NOT EXISTS idx_cv_type ON community_values(type);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def rows_for(prices: list[dict[str, Any]], scope: str, fetched_at: str) -> list[tuple]:
    out = []
    for rank, entry in enumerate(prices):
        item_id = str(entry.get("item_id") or entry.get("id") or "")
        if not item_id:
            continue
        values = entry.get("values") or []
        if not values:
            values = [{}]
        for v in values:
            if not isinstance(v, dict):
                continue
            variant_id = v.get("variant_id")
            out.append((
                scope, item_id, "" if variant_id is None else str(variant_id),
                entry.get("name"), entry.get("slug"), entry.get("type"), entry.get("img"),
                None if entry.get("active") is None else int(bool(entry.get("active"))),
                entry.get("mode"), rank,
                v.get("user_value"), v.get("demand"), v.get("trades"),
                v.get("value_change"), v.get("demand_change"),
                None if variant_id is None else str(variant_id),
                json.dumps(values, ensure_ascii=False),
                json.dumps(entry, ensure_ascii=False), fetched_at,
            ))
    return out


FETCH_JS = """async ([urls]) => {
  const H = {Authorization: 'Bearer ' + (localStorage.getItem('jwt') || '')};
  const out = [];
  for (const u of urls) {
    try {
      const r = await fetch(u, {credentials: 'include', headers: H});
      out.push(r.status === 200 ? await r.json() : {__error_status: r.status});
    } catch (e) { out.push({__error: String(e)}); }
    await new Promise(res => setTimeout(res, 150));
  }
  return out;
}"""


async def main() -> None:
    con = sqlite3.connect(DB_PATH)
    con.executescript(SCHEMA)
    types = [r[0] for r in con.execute("SELECT DISTINCT type FROM items WHERE type IS NOT NULL ORDER BY type")]
    scopes: list[tuple[str, str]] = [("all", "/api/royalehigh/items/values")] + [
        (t, f"/api/royalehigh/items/values?type={t}") for t in types
    ]
    fetched_at = now_iso()
    t0 = time.time()
    settings = Settings(**browser_mode_kwargs())
    counts: dict[str, int] = {}
    async with stealth_context(settings) as context:
        page = await context.new_page()
        await goto_retry(page, PAGE_URL)
        await page.wait_for_timeout(3000)
        has_jwt = await page.evaluate("() => !!localStorage.getItem('jwt')")
        print(f"logged_in_jwt={has_jwt}", flush=True)
        if (await page.title()).strip().lower().startswith("just a moment"):
            print("CHALLENGE_BLOCKED: site bot-check stopped the headless browser", flush=True)
            raise SystemExit(3)

        urls = [u for _, u in scopes]
        batch = await page.evaluate(FETCH_JS, [urls])
        for (scope, url), j in zip(scopes, batch):
            prices = j.get("prices") or []
            if j.get("__error_status") or j.get("__error") or not isinstance(prices, list):
                print(f"{scope}: ERROR status={j.get('__error_status')} err={j.get('__error')}", flush=True)
                counts[scope] = -1
                continue
            con.execute("DELETE FROM community_values WHERE scope=?", (scope,))
            rows = rows_for(prices, scope, fetched_at)
            con.executemany(
                "INSERT OR REPLACE INTO community_values VALUES (%s)" % ",".join("?" * 19),
                rows,
            )
            con.commit()
            counts[scope] = len(rows)
            sample_vals = (prices[0].get("values") or [{}])[0] if prices else {}
            print(f"{scope}: items={len(prices)} rows={len(rows)} "
                  f"top={prices[0].get('name') if prices else '-'} value_keys={sorted(sample_vals.keys()) if isinstance(sample_vals, dict) else sample_vals}",
                  flush=True)
    con.executemany(
        "INSERT OR REPLACE INTO meta VALUES (?,?)",
        [("community_values_fetched_at", fetched_at),
         ("community_values_endpoint", "/api/royalehigh/items/values"),
         ("community_values_all_rows", str(counts.get("all", 0))),
         ("community_values_scopes", json.dumps(counts, ensure_ascii=False))],
    )
    con.commit()
    total = con.execute("SELECT COUNT(*) FROM community_values").fetchone()[0]
    print(f"DONE db={DB_PATH} community_values_rows={total} scopes={counts} elapsed={time.time()-t0:.0f}s", flush=True)
    con.close()


if __name__ == "__main__":
    asyncio.run(main())
