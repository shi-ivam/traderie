"""Local dashboard for the Royale High marketplace copy (stdlib only).

Serves 127.0.0.1:<port> (default 8791) reading data/royalehigh.db read-only.

  .venv/bin/python scripts/dashboard.py [--port 8791]

Pages: / overview · /listings (search/filter/paginate) · /items (catalog)
Refresh data: .venv/bin/python scripts/build_royalehigh_db.py
"""

from __future__ import annotations

import argparse
import html
import json
import os
import signal
import subprocess
import sys
from datetime import datetime, timezone
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "royalehigh.db"
PAGE_SIZE = 25

CSS = """
:root{--bg:#0d1117;--card:#161b22;--card2:#1b2230;--line:#263041;--txt:#e6edf3;
--mut:#8b98a9;--dia:#5eead4;--sell:#34d399;--buy:#fbbf24;--acc:#38bdf8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);
font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
a{color:var(--acc);text-decoration:none}a:hover{text-decoration:underline}
header{border-bottom:1px solid var(--line);background:#10151d}
.wrap{max-width:1180px;margin:0 auto;padding:0 20px}
.hrow{display:flex;align-items:center;gap:18px;padding:16px 0;flex-wrap:wrap}
h1{font-size:21px;margin:0;font-weight:650}.sub{color:var(--mut);font-size:13px}
nav a{color:var(--mut);margin-right:16px;font-weight:600}nav a.on{color:var(--txt)}
main{padding:22px 0 60px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(132px,1fr));gap:12px;margin-bottom:18px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.kpi .v{font-size:clamp(17px,1.9vw,25px);font-weight:700;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
.kpi .l{color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.06em}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-bottom:14px}
@media(max-width:900px){.grid2{grid-template-columns:1fr}}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px 18px;margin-bottom:14px}
.card h2{font-size:15px;margin:0 0 12px}.card h2 span{color:var(--mut);font-weight:400;font-size:12px}
table{width:100%;border-collapse:collapse;font-size:14px}
th{text-align:left;color:var(--mut);font-size:12px;text-transform:uppercase;letter-spacing:.05em;
padding:7px 8px;border-bottom:1px solid var(--line)}
td{padding:8px;border-bottom:1px solid #1e2735;vertical-align:top}
tr:hover td{background:#131a24}
.num{text-align:right;font-variant-numeric:tabular-nums}
.badge{display:inline-block;padding:1px 8px;border-radius:99px;font-size:11px;font-weight:700}
.b-sell{background:#064e3b;color:var(--sell)}.b-buy{background:#451a03;color:var(--buy)}
.b-dia{background:#042f2e;color:var(--dia)}
.bar-row{display:grid;grid-template-columns:170px 1fr 64px;gap:10px;align-items:center;margin:6px 0;font-size:13px}
.bar-track{background:#0d1420;border-radius:6px;height:14px;overflow:hidden}
.bar{height:100%;background:var(--acc);border-radius:6px}
.bar.sell{background:var(--sell)}.bar.buy{background:var(--buy)}.bar.dia{background:var(--dia)}
.bar-row .n{text-align:right;font-variant-numeric:tabular-nums;color:var(--mut)}
form.filters{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:14px}
input,select{background:var(--card2);border:1px solid var(--line);color:var(--txt);
border-radius:8px;padding:8px 10px;font-size:14px}
button{background:var(--acc);color:#082f49;border:0;border-radius:8px;padding:8px 14px;font-weight:700;cursor:pointer}
.pager{display:flex;gap:12px;align-items:center;margin-top:14px;color:var(--mut)}
.mut{color:var(--mut);font-size:13px}.price{font-variant-numeric:tabular-nums;font-weight:650}
img.thumb{width:34px;height:34px;object-fit:contain;vertical-align:middle;margin-right:8px}
footer{color:var(--mut);font-size:12px;border-top:1px solid var(--line);padding:16px 0 30px}
.statusbar{background:#0a0e13;border-bottom:1px solid var(--line);padding:10px 0 2px}
.pill{display:inline-block;background:var(--card2);border:1px solid var(--line);border-radius:99px;
padding:4px 12px;margin:0 8px 8px 0;font-size:13px}
.pill.ok{border-color:#065f46;color:var(--sell)}.pill.warn{border-color:#92400e;color:var(--buy)}
.pill.bad{border-color:#7f1d1d;color:#fca5a5}
.statusbar button{margin:0 8px 8px 0;background:var(--card2);color:var(--txt);border:1px solid var(--line)}
.statusbar button:disabled{opacity:.35;cursor:default}
.statusbar details{margin-bottom:10px}.statusbar summary{cursor:pointer;color:var(--mut);font-size:13px}
#joblog{background:#0d1420;border:1px solid var(--line);border-radius:8px;max-height:260px;overflow:auto;
font-size:12px;padding:10px;white-space:pre-wrap}
code{background:#0d1420;padding:1px 6px;border-radius:5px}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 12px}
.chip{background:var(--card2);border:1px solid var(--line);border-radius:99px;padding:3px 10px;font-size:12px;color:var(--txt)}
.chip a{color:var(--mut);margin-left:6px}
label.fld{display:flex;flex-direction:column;gap:4px;font-size:12px;color:var(--mut)}
.chk{display:flex;gap:6px;align-items:center;align-self:flex-end;padding-bottom:9px;color:var(--txt);font-size:13px}
.kpis.small .v{font-size:20px}
.deal-good{color:var(--sell);font-weight:700}.deal-bad{color:#f87171;font-weight:700}
.b-bot{background:#7f1d1d;color:#fca5a5}.b-rev{background:#1e3a5f;color:#93c5fd}
"""


def esc(v: object) -> str:
    return html.escape("" if v is None else str(v), quote=True)


def fmt_num(v: object) -> str:
    if v is None:
        return "—"
    try:
        f = float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return esc(v)
    if f == int(f) and abs(f) < 1_000_000_000:
        return f"{int(f):,}"
    return f"{f:,.0f}"


def db() -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def meta(con: sqlite3.Connection) -> dict[str, str]:
    return {r["key"]: r["value"] for r in con.execute("SELECT key,value FROM meta")}


def scalar(con: sqlite3.Connection, sql: str, args: tuple = ()):
    row = con.execute(sql, args).fetchone()
    return row[0] if row else None


def bars(rows: list[tuple], cls: str = "") -> str:
    if not rows:
        return '<p class="mut">No data.</p>'
    mx = max(float(r[1] or 0) for r in rows) or 1
    out = []
    for label, val in rows:
        pct = max(1.5, float(val or 0) / mx * 100)
        out.append(
            f'<div class="bar-row"><div>{esc(label)}</div>'
            f'<div class="bar-track"><div class="bar {cls}" style="width:{pct:.1f}%"></div></div>'
            f'<div class="n">{fmt_num(val)}</div></div>'
        )
    return "".join(out)


STATUS_JS = r"""async function pollStatus(){
  try{
    const r = await fetch('/api/status'); const s = await r.json();
    const L = s.login || {}, D = s.data || {}, R = s.refresh || {};
    const el = id => document.getElementById(id);
    const lp = el('st-login');
    if (L.state === 'browser_open') { lp.textContent = '🟡 Login browser open — log in there, then click “Close login browser”'; lp.className = 'pill warn'; }
    else if (L.state === 'logged_in') { lp.textContent = '🟢 Logged in as ' + (L.username || 'Traderie user'); lp.className = 'pill ok'; }
    else if (L.state === 'logged_out') { lp.textContent = '🔴 Not logged in — click “Login to Traderie”'; lp.className = 'pill bad'; }
    else { lp.textContent = '⚪ Login unknown — click “Check login”'; lp.className = 'pill'; }
    const dp = el('st-data');
    if (D.exists) { dp.textContent = '💾 Data: ' + D.listings + ' listings · ' + D.items + ' items · ' + D.trades + ' trades' + (D.fetched_at ? ' · updated ' + String(D.fetched_at).slice(0,16).replace('T',' ') : ''); dp.className = 'pill ok'; }
    else { dp.textContent = '💾 No data yet — Login, then Refresh data'; dp.className = 'pill warn'; }
    const rp = el('st-refresh');
    if (R.state === 'running') { rp.textContent = '⟳ Refresh running… (browser may appear minimized)'; rp.className = 'pill warn'; }
    else if (R.state === 'done') { rp.textContent = '✅ Refresh complete'; rp.className = 'pill ok'; }
    else if (R.state === 'failed') { rp.textContent = '❌ Refresh failed/stopped — see Activity log'; rp.className = 'pill bad'; }
    else { rp.textContent = 'Refresh: idle'; rp.className = 'pill'; }
    const loginRunning = L.state === 'browser_open';
    el('btn-login').disabled = loginRunning;
    el('btn-login-stop').disabled = !loginRunning;
    el('btn-check').disabled = loginRunning || (s.jobs && s.jobs.check && s.jobs.check.running);
    el('btn-refresh').disabled = R.state === 'running';
    el('btn-refresh-stop').disabled = R.state !== 'running';
    const tails = [];
    for (const [name, job] of Object.entries(s.jobs || {})) {
      if (job.log_tail && job.log_tail.length) tails.push('— ' + name + ' —\n' + job.log_tail.join('\n'));
    }
    el('joblog').textContent = tails.length ? tails.join('\n\n') : 'No activity yet.';
  } catch(e) { /* server busy starting a job; next poll fixes it */ }
}
async function jobAction(u){ try { await fetch(u, {method: 'POST'}); } catch(e) {} pollStatus(); }
pollStatus(); setInterval(pollStatus, 3000);
"""


def layout(title: str, body: str, m: dict[str, str], active: str) -> str:
    fetched = esc(m.get("fetched_at", "—").replace("T", " ")[:19] + " UTC")
    nav = "".join(
        f'<a href="{href}" class="{"on" if key == active else ""}">{label}</a>'
        for key, href, label in [("home", "/", "Overview"), ("listings", "/listings", "Listings"), ("analytics", "/analytics", "Analytics"), ("items", "/items", "Item catalog")]
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)} · Traderie Royale High (local)</title><style>{CSS}</style></head>
<body><header><div class="wrap"><div class="hrow">
<h1>💎 Traderie — Royale High Marketplace</h1><nav>{nav}</nav>
<span class="sub">local snapshot · fetched {fetched} · <a href="https://traderie.com/royalehigh" target="_blank" rel="noopener">traderie.com/royalehigh ↗</a></span>
</div></div></header>
<div class="statusbar"><div class="wrap">
<span id="st-login" class="pill">Login: checking…</span>
<span id="st-data" class="pill">Data: checking…</span>
<span id="st-refresh" class="pill">Refresh: idle</span>
<div>
<button id="btn-login" onclick="jobAction('/api/login/start')">🔑 Login to Traderie</button>
<button id="btn-login-stop" onclick="jobAction('/api/login/stop')">Close login browser</button>
<button id="btn-check" onclick="jobAction('/api/login/check')">Check login</button>
<button id="btn-refresh" onclick="jobAction('/api/refresh/start')">⟳ Refresh data</button>
<button id="btn-refresh-stop" onclick="jobAction('/api/refresh/stop')">Stop refresh</button>
</div>
<details><summary>Activity log</summary><pre id="joblog">No activity yet.</pre></details>
</div></div>
<main><div class="wrap">{body}</div></main>
<script>{STATUS_JS}</script>
<footer><div class="wrap">Source DB <code>data/royalehigh.db</code> · refresh with
<code>.venv/bin/python scripts/build_royalehigh_db.py</code> + <code>.venv/bin/python scripts/fetch_community_values.py</code> (values) · bound to 127.0.0.1 only.</div></footer>
</body></html>"""


def overview(con: sqlite3.Connection, m: dict[str, str]) -> str:
    n_items = scalar(con, "SELECT COUNT(*) FROM items")
    n_list = scalar(con, "SELECT COUNT(*) FROM listings")
    n_sell = scalar(con, "SELECT COUNT(*) FROM listings WHERE side='selling'")
    n_buy = scalar(con, "SELECT COUNT(*) FROM listings WHERE side='buying'")
    n_sellers = scalar(con, "SELECT COUNT(DISTINCT seller_id) FROM listings")
    n_listed_items = scalar(con, "SELECT COUNT(DISTINCT item_id) FROM listings")
    dia = con.execute(
        "SELECT COUNT(*), SUM(currency_quantity) FROM listings WHERE currency_name='Diamonds'"
    ).fetchone()
    dia_n, dia_sum = dia[0], dia[1]
    median = scalar(
        con,
        "SELECT currency_quantity FROM listings WHERE currency_name='Diamonds' "
        "ORDER BY currency_quantity LIMIT 1 OFFSET ?",
        ((dia_n - 1) // 2,),
    ) if dia_n else None
    priced = scalar(con, "SELECT COUNT(*) FROM listings WHERE currency_quantity IS NOT NULL")
    offer = scalar(con, "SELECT COUNT(*) FROM listings WHERE make_offer=1")

    kpis = "".join(
        f'<div class="kpi"><div class="v">{fmt_num(v)}</div><div class="l">{esc(l)}</div></div>'
        for v, l in [
            (n_list, "active listings"),
            (n_sell, "selling"),
            (n_buy, "buying"),
            (n_sellers, "sellers"),
            (n_listed_items, "items listed"),
            (n_items, "catalog items"),
            (median, "median asking ◆"),
            (dia_sum, "total asking ◆"),
        ]
    )
    types = con.execute(
        "SELECT i.type, COUNT(*) c FROM listings l JOIN items i ON i.id=l.item_id "
        "GROUP BY i.type ORDER BY c DESC LIMIT 10"
    ).fetchall()
    hist_buckets = [("<1k", 0, 1000), ("1–10k", 1000, 10000), ("10–50k", 10000, 50000),
                    ("50–100k", 50000, 100000), ("100–500k", 100000, 500000),
                    ("500k–1M", 500000, 1000000), (">1M", 1000000, None)]
    hist = []
    for label, lo, hi in hist_buckets:
        sql = ("SELECT COUNT(*) FROM listings WHERE currency_name='Diamonds' AND currency_quantity>=?"
               + (" AND currency_quantity<?" if hi else ""))
        args = (lo, hi) if hi else (lo,)
        hist.append((label, scalar(con, sql, args)))
    top_items = con.execute(
        """SELECT l.item_name, i.type, COUNT(*) c,
             MIN(CASE WHEN l.currency_name='Diamonds' THEN l.currency_quantity END) lo,
             COUNT(CASE WHEN l.currency_name='Diamonds' THEN 1 END) priced
           FROM listings l JOIN items i ON i.id=l.item_id
           GROUP BY l.item_id ORDER BY c DESC LIMIT 12"""
    ).fetchall()
    top_sellers = con.execute(
        "SELECT seller_username, COUNT(*) c FROM listings GROUP BY seller_id ORDER BY c DESC LIMIT 10"
    ).fetchall()
    recent = con.execute(
        """SELECT l.*, i.type AS itype, i.img AS img, cv.value_amount AS comm_value
           FROM listings l JOIN items i ON i.id=l.item_id
           LEFT JOIN community_values cv ON cv.scope='all' AND cv.item_id=l.item_id AND cv.variant_id_text=''
           ORDER BY l.updated_at DESC LIMIT 10"""
    ).fetchall()

    def price_cell(r) -> str:
        if r["currency_name"] == "Diamonds" and r["currency_quantity"] is not None:
            out = f'<span class="price">{fmt_num(r["currency_quantity"])} ◆</span>'
            if "comm_value" in r.keys() and r["comm_value"]:
                pct = float(r["currency_quantity"]) / float(r["comm_value"]) * 100
                out += f'<br><span class="mut">{"Deal · " if pct <= 60 else ""}{pct:.0f}% of comm. value</span>'
            return out
        if r["currency_name"]:
            return esc(r["currency_name"])
        return '<span class="badge b-dia">Make offer</span>' if r["make_offer"] else "—"

    top_rows = "".join(
        f'<tr><td><a href="/listings?q={esc(r["item_name"])}">{esc(r["item_name"])}</a> '
        f'<span class="mut">{esc(r["type"])}</span></td>'
        f'<td class="num">{fmt_num(r["c"])}</td><td class="num">{fmt_num(r["lo"]) + " ◆" if r["lo"] is not None else "—"}</td>'
        f'<td class="num">{fmt_num(r["priced"])}</td></tr>'
        for r in top_items
    )
    recent_rows = "".join(
        f'<tr><td><img class="thumb" src="{esc(r["img"])}" alt="" loading="lazy"></td>'
        f'<td><a href="https://traderie.com/royalehigh/listing/{esc(r["id"])}" target="_blank" rel="noopener">{esc(r["item_name"])}</a> '
        f'<span class="mut">×{esc(r["amount"])}</span></td>'
        f'<td>{esc(r["seller_username"])}</td>'
        f'<td><span class="badge {"b-sell" if r["side"] == "selling" else "b-buy"}">{esc(r["side"])}</span></td>'
        f'<td>{price_cell(r)}</td><td class="mut">{esc((r["updated_at"] or "")[:16].replace("T", " "))}</td></tr>'
        for r in recent
    )
    flagged_ov = flagged_sellers(con)
    buckets_ov = bucket_stats(con, flagged_ov)
    bucket_rows_ov = bars([(b["label"] + " reviews · " + str(b["sellers"]) + " sellers", b["sell"]) for b in buckets_ov], "sell")
    cv_top_ov = con.execute(
        "SELECT item_id, name, type, value_amount, demand FROM community_values "
        "WHERE scope='all' ORDER BY value_amount DESC LIMIT 8").fetchall()
    cv_rows_ov = "".join(
        f'<tr><td><a href="/item/{esc(r["item_id"])}">{esc(r["name"])}</a> <span class="mut">{esc(r["type"])}</span></td>'
        f'<td class="num"><span class="price">{fmt_num(r["value_amount"])} ◆</span></td>'
        f'<td class="num">{fmt_num(r["demand"])}</td></tr>'
        for r in cv_top_ov)
    deals = fetch_deals(con, max_ratio=0.6, limit=8)
    deals_rows = "".join(
        f'<tr><td><a href="https://traderie.com/royalehigh/listing/{esc(d["id"])}" target="_blank" rel="noopener">{esc(d["item_name"])}</a></td>'
        f'<td>{esc(d["seller_username"])}</td>'
        f'<td class="num"><span class="price">{fmt_num(d["currency_quantity"])} ◆</span></td>'
        f'<td class="num">{fmt_num(d["median"])} ◆</td>'
        f'<td class="num deal-good">{d["ratio"] * 100:.0f}%</td></tr>'
        for d in deals
    ) or '<tr><td colspan="5" class="mut">None at ≤60% of item median.</td></tr>'
    body = f"""
<h1 style="font-size:17px;margin:0 0 14px">Marketplace snapshot</h1>
<div class="kpis">{kpis}</div>
<div class="grid2">
 <div class="card"><h2>Listings by item type</h2>{bars([(r["type"], r["c"]) for r in types])}</div>
 <div class="card"><h2>Diamonds asking prices <span>priced listings only · median {fmt_num(median)} ◆</span></h2>{bars(hist, "dia")}</div>
</div>
<div class="grid2">
 <div class="card"><h2>Most-listed items</h2>
  <table><tr><th>Item</th><th class="num">Listings</th><th class="num">Lowest ◆</th><th class="num">Priced</th></tr>{top_rows}</table></div>
 <div class="card"><h2>Top sellers <span>by active listings · {fmt_num(n_sellers)} total</span></h2>
  {bars([(r["seller_username"], r["c"]) for r in top_sellers], "sell")}
  <p class="mut" style="margin-top:10px">{fmt_num(priced)} priced · {fmt_num(offer)} accept offers ·
  {fmt_num(dia_n)} Diamonds-priced · {fmt_num((n_list or 0) - dia_n)} item-trades / offers</p></div>
</div>
<div class="grid2">
 <div class="card"><h2>Highest community values <span><a href="/analytics">analytics →</a></span></h2>
  <table><tr><th>Item</th><th class="num">Community ◆</th><th class="num">Demand</th></tr>{cv_rows_ov}</table></div>
 <div class="card"><h2>Sellers by review count <span>selling listings · ⚠ {len(flagged_ov)} bot-like flagged</span></h2>{bucket_rows_ov}</div>
</div>
<div class="card"><h2>Best deals now <span>selling ◆ at ≤60% of item median · <a href="/analytics">full analytics →</a></span></h2>
 <table><tr><th>Listing</th><th>Seller</th><th class="num">Asking</th><th class="num">Item median</th><th class="num">% of median</th></tr>{deals_rows}</table></div>
<div class="card"><h2>Latest listings <span><a href="/listings">browse all →</a></span></h2>
 <table><tr><th></th><th>Item</th><th>Seller</th><th>Side</th><th>Asking</th><th>Updated (UTC)</th></tr>{recent_rows}</table></div>
"""
    return layout("Overview", body, m, "home")



def _qfloat(q: dict, key: str):
    raw = (q.get(key) or [""])[0].strip()
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


def _pct(sorted_vals: list[float], pct: float) -> float | None:
    if not sorted_vals:
        return None
    idx = min(len(sorted_vals) - 1, max(0, int(round(pct / 100 * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


def _median(vals: list[float]) -> float | None:
    return _pct(sorted(vals), 50)


def dia_price_cell(r) -> str:
    if r["currency_name"] == "Diamonds" and r["currency_quantity"] is not None:
        out = f'<span class="price">{fmt_num(r["currency_quantity"])} ◆</span>'
        if "comm_value" in r.keys() and r["comm_value"]:
            pct = float(r["currency_quantity"]) / float(r["comm_value"]) * 100
            cls = "deal-good" if pct <= 60 else ""
            out += f'<br><span class="mut {cls}">{pct:.0f}% of comm. value</span>'
        return out
    if r["currency_name"]:
        return esc(r["currency_name"])
    return '<span class="badge b-dia">Make offer</span>' if r["make_offer"] else "—"


def listing_row_html(r, flagged=None) -> str:
    keys = r.keys()
    img = r["iimg"] if "iimg" in keys else r["img"]
    rating = r["seller_rating"]
    rating_txt = "" if rating is None else format(float(rating), ".2f")
    reviews = r["seller_reviews"] if "seller_reviews" in keys else None
    rev_badge = f' <span class="badge b-rev" title="review count bucket">{fmt_num(reviews)} rev</span>' if reviews is not None else ""
    bot_badge = ""
    if flagged and r["seller_id"] in flagged:
        f_ = flagged[r["seller_id"]]
        bot_badge = (f' <span class="badge b-bot" title="bot-like: {f_["n"]} priced listings, '
                     f'{f_["popular_share"] * 100:.0f}% popular/high-value, {f_["under_share"] * 100:.0f}% ≤60% of community value">⚠ bot-like</span>')
    return (
        f'<tr><td><img class="thumb" src="{esc(img)}" alt="" loading="lazy"></td>'
        f'<td><a href="https://traderie.com/royalehigh/listing/{esc(r["id"])}" target="_blank" rel="noopener">{esc(r["item_name"])}</a> '
        f'<span class="mut">×{esc(r["amount"])}</span></td>'
        f'<td><a href="/item/{esc(r["item_id"])}">{esc(r["itype"])}</a></td>'
        f'<td><a href="/listings?q={esc(r["seller_username"])}">{esc(r["seller_username"])}</a> '
        f'<span class="mut">★{rating_txt}</span>{rev_badge}{bot_badge}</td>'
        f'<td><span class="badge {"b-sell" if r["side"] == "selling" else "b-buy"}">{esc(r["side"])}</span></td>'
        f'<td>{dia_price_cell(r)}</td>'
        f'<td class="mut">{esc((r["updated_at"] or "")[:16].replace("T", " "))}</td></tr>'
    )


def fetch_deals(con: sqlite3.Connection, max_ratio: float = 0.6, limit: int = 15,
                min_ratio: float | None = None) -> list[dict]:
    """Selling Diamonds listings far from their item's median selling price."""
    rows = con.execute(
        """SELECT l.id, l.item_id, l.item_name, l.seller_username, l.currency_quantity,
                  l.updated_at, i.type AS itype
           FROM listings l JOIN items i ON i.id = l.item_id
           WHERE l.side='selling' AND l.currency_name='Diamonds' AND l.currency_quantity IS NOT NULL"""
    ).fetchall()
    by_item: dict[str, list[float]] = {}
    for r in rows:
        by_item.setdefault(r["item_id"], []).append(float(r["currency_quantity"]))
    medians = {iid: _median(v) for iid, v in by_item.items() if len(v) >= 3}
    out = []
    for r in rows:
        med = medians.get(r["item_id"])
        if not med:
            continue
        ratio = float(r["currency_quantity"]) / med
        keep = ratio <= max_ratio if min_ratio is None else ratio >= min_ratio
        if keep:
            out.append({**dict(r), "median": med, "ratio": ratio, "n_priced": len(by_item[r["item_id"]])})
    out.sort(key=lambda d: d["ratio"] if min_ratio is None else -d["ratio"])
    return out[:limit]



REVIEW_BUCKETS = [("0-50", "0–49"), ("50-100", "50–99"), ("100-200", "100–199"), ("200plus", "200+")]
REVIEWS_EXPR = "COALESCE(CAST(json_extract(l.seller_json, '$.reviews') AS INTEGER), 0)"


def review_bucket(n) -> str:
    try:
        n = int(n or 0)
    except (TypeError, ValueError):
        n = 0
    if n >= 200:
        return "200plus"
    if n >= 100:
        return "100-200"
    if n >= 50:
        return "50-100"
    return "0-50"


def _popular_item_ids(con: sqlite3.Connection) -> set[str]:
    vals = sorted(float(r[0]) for r in con.execute(
        "SELECT value_amount FROM community_values WHERE scope='all' AND value_amount IS NOT NULL"))
    thr = _pct(vals, 75) or 0
    popular = {r[0] for r in con.execute(
        "SELECT item_id FROM community_values WHERE scope='all' AND value_amount >= ?", (thr,))}
    popular.update(r[0] for r in con.execute(
        "SELECT item_id FROM listings GROUP BY item_id ORDER BY COUNT(*) DESC LIMIT 100"))
    return popular


def flagged_sellers(con: sqlite3.Connection) -> dict[str, dict]:
    """Bot-like selling pattern: >=3 ◆-priced listings, >=3 distinct items,
    >=80% in popular/high-value items, >=60% asking <=60% of community value."""
    popular = _popular_item_ids(con)
    per: dict[str, dict] = {}
    for r in con.execute(
        f"""SELECT l.seller_id, l.seller_username, l.item_id, l.currency_quantity,
                   cv.value_amount AS comm, {REVIEWS_EXPR} AS reviews
            FROM listings l
            JOIN community_values cv ON cv.scope='all' AND cv.item_id=l.item_id AND cv.variant_id_text=''
            WHERE l.side='selling' AND l.currency_name='Diamonds'
              AND l.currency_quantity IS NOT NULL AND cv.value_amount > 0"""
    ).fetchall():
        e = per.setdefault(r["seller_id"], {"username": r["seller_username"], "reviews": r["reviews"] or 0,
                                            "n": 0, "items": set(), "popular": 0, "under": 0})
        e["n"] += 1
        e["items"].add(r["item_id"])
        if r["item_id"] in popular:
            e["popular"] += 1
        if float(r["currency_quantity"]) <= 0.6 * float(r["comm"]):
            e["under"] += 1
    out = {}
    for sid, e in per.items():
        if e["n"] >= 3 and len(e["items"]) >= 3 and e["popular"] / e["n"] >= 0.8 and e["under"] / e["n"] >= 0.6:
            out[sid] = {**e, "distinct": len(e["items"]),
                        "popular_share": e["popular"] / e["n"], "under_share": e["under"] / e["n"]}
    return out


def bucket_stats(con: sqlite3.Connection, flagged: dict[str, dict]) -> list[dict]:
    """Selling-seller aggregates per review bucket (0–49/50–99/100–199/200+)."""
    per: dict[str, dict] = {}
    for r in con.execute(
        f"""SELECT l.seller_id, l.seller_username, l.side, l.currency_name, l.currency_quantity,
                   cv.value_amount AS comm, {REVIEWS_EXPR} AS reviews
            FROM listings l
            LEFT JOIN community_values cv ON cv.scope='all' AND cv.item_id=l.item_id AND cv.variant_id_text=''"""
    ).fetchall():
        e = per.setdefault(r["seller_id"], {"username": r["seller_username"], "reviews": r["reviews"] or 0,
                                            "sell": 0, "buy": 0, "prices": [], "under": 0, "priced": 0})
        if r["side"] == "selling":
            e["sell"] += 1
        else:
            e["buy"] += 1
        if r["currency_name"] == "Diamonds" and r["currency_quantity"] is not None:
            e["prices"].append(float(r["currency_quantity"]))
            e["priced"] += 1
            if r["comm"] and float(r["currency_quantity"]) <= 0.6 * float(r["comm"]):
                e["under"] += 1
    buckets = []
    for key, label in REVIEW_BUCKETS:
        members = [e for e in per.values() if review_bucket(e["reviews"]) == key]
        sellers = [sid for sid, e in per.items() if review_bucket(e["reviews"]) == key]
        all_prices = [p for e in members for p in e["prices"]]
        priced_n = sum(e["priced"] for e in members)
        under_n = sum(e["under"] for e in members)
        buckets.append({
            "key": key, "label": label, "sellers": len(members),
            "sell": sum(e["sell"] for e in members), "buy": sum(e["buy"] for e in members),
            "median": _median(all_prices),
            "under_share": (under_n / priced_n) if priced_n else 0.0,
            "flagged": sum(1 for sid in sellers if sid in flagged),
        })
    return buckets


def listings_page(con: sqlite3.Connection, m: dict[str, str], q: dict) -> str:
    def one(key: str) -> str:
        return (q.get(key) or [""])[0].strip()

    search, side, type_f, item_id = one("q"), one("side"), one("type"), one("item_id")
    currency = one("currency")
    status = one("status")
    sort = one("sort") or "updated_desc"
    priced_only = one("priced_only") in ("1", "on", "true")
    offers_only = one("offers_only") in ("1", "on", "true")
    bucket = one("bucket")
    deals_only = one("deals_only") in ("1", "on", "true")
    bot_only = one("bot_only") in ("1", "on", "true")
    flagged = flagged_sellers(con)
    min_price, max_price = _qfloat(q, "min_price"), _qfloat(q, "max_price")
    min_rating = _qfloat(q, "min_rating")
    try:
        updated_hours = int(one("updated_hours") or 0)
    except ValueError:
        updated_hours = 0
    if updated_hours not in (1, 6, 12, 24, 48, 168):
        updated_hours = 0
    try:
        per_page = int(one("per_page") or PAGE_SIZE)
    except ValueError:
        per_page = PAGE_SIZE
    if per_page not in (10, 25, 50, 100):
        per_page = PAGE_SIZE
    try:
        page = max(1, int(one("page") or "1"))
    except ValueError:
        page = 1

    where, args = [], []
    if search:
        where.append("(l.item_name LIKE ? OR l.seller_username LIKE ?)")
        args += [f"%{search}%", f"%{search}%"]
    if side in ("selling", "buying"):
        where.append("l.side=?"); args.append(side)
    if item_id:
        where.append("l.item_id=?"); args.append(item_id)
    if type_f:
        where.append("i.type=?"); args.append(type_f)
    if currency == "diamonds":
        where.append("l.currency_name='Diamonds'")
    elif currency == "item":
        where.append("l.currency_name IS NOT NULL AND l.currency_name != 'Diamonds'")
    elif currency == "offers":
        where.append("l.currency_name IS NULL")
    if priced_only:
        where.append("l.currency_quantity IS NOT NULL")
    if offers_only:
        where.append("l.make_offer=1")
    if bucket:
        ranges = {"0-50": f"{REVIEWS_EXPR} < 50", "50-100": f"{REVIEWS_EXPR} BETWEEN 50 AND 99",
                  "100-200": f"{REVIEWS_EXPR} BETWEEN 100 AND 199", "200plus": f"{REVIEWS_EXPR} >= 200"}
        if bucket in ranges:
            where.append(ranges[bucket])
    if deals_only:
        where.append("l.currency_name='Diamonds' AND l.currency_quantity <= 0.6 * cv.value_amount")
    if bot_only:
        if flagged:
            where.append(f"l.seller_id IN ({','.join('?' * len(flagged))})")
            args.extend(flagged.keys())
        else:
            where.append("1=0")
    if min_price is not None:
        where.append("l.currency_quantity >= ?"); args.append(min_price)
    if max_price is not None:
        where.append("l.currency_quantity <= ?"); args.append(max_price)
    if min_rating is not None:
        where.append("l.seller_rating >= ?"); args.append(min_rating)
    if status in ("online", "busy"):
        where.append("l.seller_status=?"); args.append(status)
    if updated_hours:
        where.append("l.updated_at >= datetime((SELECT MAX(updated_at) FROM listings), '-' || ? || ' hours')")
        args.append(str(updated_hours))

    wsql = (" WHERE " + " AND ".join(where)) if where else ""
    join = ("FROM listings l JOIN items i ON i.id=l.item_id "
            "LEFT JOIN community_values cv ON cv.scope='all' AND cv.item_id=l.item_id AND cv.variant_id_text=''")
    total = scalar(con, f"SELECT COUNT(*) {join}{wsql}", tuple(args)) or 0
    pages = max(1, -(-total // per_page))
    page = min(page, pages)

    sort_sql = {
        "updated_desc": "l.updated_at DESC",
        "updated_asc": "l.updated_at ASC",
        "price_asc": "(l.currency_quantity IS NULL), l.currency_quantity ASC, l.updated_at DESC",
        "price_desc": "(l.currency_quantity IS NULL), l.currency_quantity DESC, l.updated_at DESC",
        "rating_desc": "l.seller_rating DESC NULLS LAST, l.updated_at DESC",
        "amount_desc": "l.amount DESC, l.updated_at DESC",
        "type_asc": "i.type ASC, l.updated_at DESC",
    }.get(sort, "l.updated_at DESC")

    rows = con.execute(
        f"SELECT l.*, i.type AS itype, i.img AS iimg, cv.value_amount AS comm_value, {REVIEWS_EXPR} AS seller_reviews {join}{wsql} ORDER BY {sort_sql} LIMIT ? OFFSET ?",
        (*args, per_page, (page - 1) * per_page),
    ).fetchall()

    # Summary stats over the whole filtered set.
    srow = con.execute(
        f"SELECT COUNT(DISTINCT l.seller_id) sellers, COUNT(DISTINCT l.item_id) items,"
        f" SUM(CASE WHEN l.currency_name='Diamonds' THEN 1 ELSE 0 END) priced,"
        f" SUM(CASE WHEN l.side='selling' THEN 1 ELSE 0 END) selling,"
        f" SUM(CASE WHEN l.side='buying' THEN 1 ELSE 0 END) buying {join}{wsql}",
        tuple(args),
    ).fetchone()
    prices = [float(r[0]) for r in con.execute(
        f"SELECT l.currency_quantity {join}{wsql} AND l.currency_name='Diamonds' AND l.currency_quantity IS NOT NULL"
        if where else
        f"SELECT l.currency_quantity {join} WHERE l.currency_name='Diamonds' AND l.currency_quantity IS NOT NULL",
        tuple(args) if where else (),
    ).fetchall()] if True else []
    med = _median(prices)
    flagged_n = 0
    if flagged:
        ph = ",".join("?" * len(flagged))
        cond = (" AND " if where else " WHERE ") + f"l.seller_id IN ({ph})"
        flagged_n = scalar(con, f"SELECT COUNT(DISTINCT l.seller_id) {join}{wsql}{cond}", (*args, *flagged.keys())) or 0

    types = [r[0] for r in con.execute("SELECT DISTINCT type FROM items ORDER BY type")]

    def opt(val, cur, label):
        return f'<option value="{esc(val)}"{" selected" if val == cur else ""}>{esc(label)}</option>'

    active = [("q", search, f"search: {search}"), ("side", side, side), ("type", type_f, type_f),
              ("currency", currency, {"diamonds": "◆ Diamonds", "item": "item-trade", "offers": "offers only"}.get(currency, currency)),
              ("status", status, f"seller {status}"),
              ("min_price", "" if min_price is None else str(min_price), f"≥ {fmt_num(min_price)} ◆"),
              ("max_price", "" if max_price is None else str(max_price), f"≤ {fmt_num(max_price)} ◆"),
              ("min_rating", "" if min_rating is None else str(min_rating), f"★ ≥ {min_rating}"),
              ("updated_hours", str(updated_hours) if updated_hours else "", f"last {updated_hours}h" if updated_hours else ""),
              ("priced_only", "1" if priced_only else "", "priced only"),
              ("offers_only", "1" if offers_only else "", "accepts offers"),
              ("bucket", bucket, "reviews " + dict(REVIEW_BUCKETS).get(bucket, bucket)),
              ("deals_only", "1" if deals_only else "", "≤60% of comm. value"),
              ("bot_only", "1" if bot_only else "", "⚠ bot-like only")]
    all_params = {k: v for k, v, _ in active if v}
    if item_id:
        all_params["item_id"] = item_id
        active.append(("item_id", item_id, f"item {item_id}"))
    if sort != "updated_desc":
        all_params["sort"] = sort
    if per_page != PAGE_SIZE:
        all_params["per_page"] = str(per_page)

    def qs_with(drop: str = "", **over) -> str:
        d = {k: v for k, v in all_params.items() if k != drop}
        d.update({k: v for k, v in over.items() if v != ""})
        return "&".join(f"{k}={esc(v)}" for k, v in d.items())

    chips = "".join(
        f'<span class="chip">{esc(label)}<a href="/listings?{qs_with(drop=key, page="1")}">✕</a></span>'
        for key, val, label in active if val
    )
    rows_html = "".join(listing_row_html(r, flagged) for r in rows) or '<tr><td colspan="7" class="mut">No listings match.</td></tr>'
    summary = (
        f'<div class="kpis small" style="margin-bottom:12px">'
        f'<div class="kpi"><div class="v">{fmt_num(total)}</div><div class="l">matching</div></div>'
        f'<div class="kpi"><div class="v">{fmt_num(srow["sellers"])}</div><div class="l">sellers</div></div>'
        f'<div class="kpi"><div class="v">{fmt_num(srow["items"])}</div><div class="l">items</div></div>'
        f'<div class="kpi"><div class="v">{fmt_num(srow["selling"])}/{fmt_num(srow["buying"])}</div><div class="l">sell / buy</div></div>'
        f'<div class="kpi"><div class="v">{fmt_num(med) + " ◆" if med is not None else "—"}</div><div class="l">median ◆ asking</div></div>'
        f'<div class="kpi"><div class="v">{fmt_num(srow["priced"])}</div><div class="l">◆-priced</div></div><div class="kpi"><div class="v">{fmt_num(flagged_n)}</div><div class="l">⚠ bot-like sellers</div></div></div>'
    )
    body = f"""
<h1 style="font-size:17px;margin:0 0 14px">Listings <span class="mut">advanced filters · {fmt_num(total)} matching</span></h1>
{summary}
{('<div class="chips">' + chips + '</div>') if chips else ''}
<form class="filters" method="get" action="/listings">
 <label class="fld">Search<input name="q" value="{esc(search)}" placeholder="Item or seller…" size="24"></label>
 <label class="fld">Side<select name="side">{opt("", side, "All sides")}{opt("selling", side, "Selling")}{opt("buying", side, "Buying")}</select></label>
 <label class="fld">Type<select name="type">{opt("", type_f, "All types")}{"".join(opt(t, type_f, t) for t in types)}</select></label>
 <label class="fld">Asking<select name="currency">{opt("", currency, "Any asking")}{opt("diamonds", currency, "◆ Diamonds")}{opt("item", currency, "Item-trade")}{opt("offers", currency, "No price / offers")}</select></label>
 <label class="fld">Min ◆<input type="number" name="min_price" value="{esc("" if min_price is None else ("%g" % min_price))}" min="0" step="any"></label>
 <label class="fld">Max ◆<input type="number" name="max_price" value="{esc("" if max_price is None else ("%g" % max_price))}" min="0" step="any"></label>
 <label class="fld">Min ★<input type="number" name="min_rating" value="{esc("" if min_rating is None else min_rating)}" min="0" max="5" step="0.1"></label>
 <label class="fld">Seller<select name="status">{opt("", status, "Any")}{opt("online", status, "Online")}{opt("busy", status, "Busy")}</select></label>
 <label class="fld">Updated within<select name="updated_hours">{opt("0", str(updated_hours), "Any time")}{opt("1", str(updated_hours), "Last 1h")}{opt("6", str(updated_hours), "Last 6h")}{opt("12", str(updated_hours), "Last 12h")}{opt("24", str(updated_hours), "Last 24h")}</select></label>
 <label class="fld">Sort<select name="sort">
   {opt("updated_desc", sort, "Newest first")}{opt("updated_asc", sort, "Oldest first")}
   {opt("price_asc", sort, "Price ◆ low → high")}{opt("price_desc", sort, "Price ◆ high → low")}
   {opt("rating_desc", sort, "Seller rating")}{opt("amount_desc", sort, "Amount")}{opt("type_asc", sort, "Type A–Z")}</select></label>
 <label class="fld">Per page<select name="per_page">{opt("25", str(per_page), "25")}{opt("50", str(per_page), "50")}{opt("100", str(per_page), "100")}</select></label>
 <label class="chk"><input type="checkbox" name="priced_only" value="1"{" checked" if priced_only else ""}> priced only</label>
 <label class="chk"><input type="checkbox" name="offers_only" value="1"{" checked" if offers_only else ""}> accepts offers</label>
 <label class="fld">Review count<select name="bucket">{opt("", bucket, "Any")}{opt("0-50", bucket, "0–49")}{opt("50-100", bucket, "50–99")}{opt("100-200", bucket, "100–199")}{opt("200plus", bucket, "200+")}</select></label>
 <label class="chk"><input type="checkbox" name="deals_only" value="1"{" checked" if deals_only else ""}> ≤60% of community value</label>
 <label class="chk"><input type="checkbox" name="bot_only" value="1"{" checked" if bot_only else ""}> ⚠ bot-like only</label>
 <input type="hidden" name="item_id" value="{esc(item_id)}">
 <button type="submit">Apply filters</button> <a href="/listings" style="align-self:flex-end;padding-bottom:9px">Clear all</a>
</form>
<div class="card"><table><tr><th></th><th>Item</th><th>Type</th><th>Seller</th><th>Side</th><th>Asking</th><th>Updated (UTC)</th></tr>
{rows_html}</table>
<div class="pager">{(f'<a href="/listings?{qs_with(page=str(page - 1))}">← Prev</a>') if page > 1 else "<span>← Prev</span>"}
<span>Page {fmt_num(page)} / {fmt_num(pages)}</span>
{(f'<a href="/listings?{qs_with(page=str(page + 1))}">Next →</a>') if page < pages else "<span>Next →</span>"}</div></div>
"""
    return layout("Listings", body, m, "listings")


def items_page(con: sqlite3.Connection, m: dict[str, str], q: dict) -> str:
    def one(key: str) -> str:
        return (q.get(key) or [""])[0].strip()

    search, type_f = one("q"), one("type")
    sort = one("sort") or "listings_desc"
    try:
        page = max(1, int(one("page") or "1"))
    except ValueError:
        page = 1
    where, args = [], []
    if search:
        where.append("i.name LIKE ?"); args.append(f"%{search}%")
    if type_f:
        where.append("i.type=?"); args.append(type_f)
    wsql = (" WHERE " + " AND ".join(where)) if where else ""
    stats_sql = (
        "(SELECT COUNT(*) FROM listings l WHERE l.item_id=i.id) AS n_list, "
        "(SELECT COUNT(*) FROM listings l WHERE l.item_id=i.id AND l.currency_name='Diamonds') AS n_priced, "
        "(SELECT MIN(l.currency_quantity) FROM listings l WHERE l.item_id=i.id AND l.currency_name='Diamonds') AS lo, "
        "(SELECT COUNT(*) FROM listings l WHERE l.item_id=i.id AND l.make_offer=1) AS n_offers, "
        "(SELECT value_amount FROM community_values WHERE scope='all' AND item_id=i.id AND variant_id_text='' LIMIT 1) AS comm_value, "
        "(SELECT demand FROM community_values WHERE scope='all' AND item_id=i.id AND variant_id_text='' LIMIT 1) AS comm_demand"
    )
    total = scalar(con, f"SELECT COUNT(*) FROM items i{wsql}", tuple(args)) or 0
    pages = max(1, -(-total // PAGE_SIZE))
    page = min(page, pages)
    sort_sql = {
        "listings_desc": "n_list DESC, i.name",
        "listings_asc": "n_list ASC, i.name",
        "name_asc": "i.name ASC",
        "lowest_asc": "(lo IS NULL), lo ASC, n_list DESC",
        "priced_desc": "n_priced DESC, n_list DESC",
        "value_desc": "(comm_value IS NULL), comm_value DESC, n_list DESC",
    }.get(sort, "n_list DESC, i.name")
    rows = con.execute(
        f"SELECT i.*, {stats_sql} FROM items i{wsql} ORDER BY {sort_sql} LIMIT ? OFFSET ?",
        (*args, PAGE_SIZE, (page - 1) * PAGE_SIZE),
    ).fetchall()
    medians: dict[str, float] = {}
    if rows:
        ids = ",".join("?" * len(rows))
        for r in con.execute(
            f"SELECT item_id, currency_quantity FROM listings WHERE item_id IN ({ids}) "
            "AND currency_name='Diamonds' AND currency_quantity IS NOT NULL",
            tuple(r["id"] for r in rows),
        ).fetchall():
            medians.setdefault(r["item_id"], []).append(float(r["currency_quantity"]))
        medians = {k: _median(v) for k, v in medians.items()}
    types = [r[0] for r in con.execute("SELECT DISTINCT type FROM items ORDER BY type")]

    def opt(val, cur, label):
        return f'<option value="{esc(val)}"{" selected" if val == cur else ""}>{esc(label)}</option>'

    rows_html = "".join(
        f'<tr><td><img class="thumb" src="{esc(r["img"])}" alt="" loading="lazy"></td>'
        f'<td><a href="/item/{esc(r["id"])}">{esc(r["name"])}</a> <span class="mut">· {esc(r["slug"])}</span></td>'
        f'<td>{esc(r["type"])}</td>'
        f'<td class="num"><a href="/listings?item_id={esc(r["id"])}">{fmt_num(r["n_list"])}</a></td>'
        f'<td class="num">{fmt_num(r["lo"]) + " ◆" if r["lo"] is not None else "—"}</td>'
        f'<td class="num">{fmt_num(medians.get(r["id"])) + " ◆" if medians.get(r["id"]) is not None else "—"}</td>'
        f'<td class="num">{"—" if r["comm_value"] is None else "<b>" + fmt_num(r["comm_value"]) + " ◆</b>"}</td>'
        f'<td class="num">{fmt_num(r["n_offers"])}</td>'
        f'<td class="num">{fmt_num(r["buy_price"]) if r["buy_price"] else "—"}</td></tr>'
        for r in rows
    ) or '<tr><td colspan="8" class="mut">No items match.</td></tr>'

    def pager_link(p: int, label: str) -> str:
        keep = [("q", search), ("type", type_f), ("sort", sort), ("page", str(p))]
        qs = "&".join(f"{k}={esc(v)}" for k, v in keep if v)
        return f'<a href="/items?{qs}">{label}</a>'

    body = f"""
<h1 style="font-size:17px;margin:0 0 14px">Item catalog <span class="mut">({fmt_num(total)} matching)</span></h1>
<form class="filters" method="get" action="/items">
 <label class="fld">Search<input name="q" value="{esc(search)}" placeholder="Item name…" size="24"></label>
 <label class="fld">Type<select name="type">{opt("", type_f, "All types")}{"".join(opt(t, type_f, t) for t in types)}</select></label>
 <label class="fld">Sort<select name="sort">
   {opt("listings_desc", sort, "Most listings")}{opt("listings_asc", sort, "Fewest listings")}
   {opt("lowest_asc", sort, "Lowest ◆ asking")}{opt("priced_desc", sort, "Most ◆-priced")}{opt("value_desc", sort, "Highest community value")}
   {opt("name_asc", sort, "Name A–Z")}</select></label>
 <button type="submit" style="align-self:flex-end">Search</button>
</form>
<div class="card"><table><tr><th></th><th>Item</th><th>Type</th><th class="num">Listings</th><th class="num">Lowest ◆</th><th class="num">Median ◆</th><th class="num">Community ◆</th><th class="num">Offers</th><th class="num">Buy price</th></tr>
{rows_html}</table>
<div class="pager">{pager_link(page - 1, "← Prev") if page > 1 else "<span>← Prev</span>"}
<span>Page {fmt_num(page)} / {fmt_num(pages)}</span>
{pager_link(page + 1, "Next →") if page < pages else "<span>Next →</span>"}</div></div>
"""
    return layout("Item catalog", body, m, "items")


def analytics_page(con: sqlite3.Connection, m: dict[str, str]) -> str:
    prices = sorted(float(r[0]) for r in con.execute(
        "SELECT currency_quantity FROM listings WHERE currency_name='Diamonds' AND currency_quantity IS NOT NULL"))
    pcts = {p: _pct(prices, p) for p in (10, 25, 50, 75, 90, 99)}
    mean = sum(prices) / len(prices) if prices else None
    mix = {
        "diamonds": scalar(con, "SELECT COUNT(*) FROM listings WHERE currency_name='Diamonds'"),
        "item_trade": scalar(con, "SELECT COUNT(*) FROM listings WHERE currency_name IS NOT NULL AND currency_name != 'Diamonds'"),
        "offers": scalar(con, "SELECT COUNT(*) FROM listings WHERE currency_name IS NULL"),
    }
    kpis = "".join(
        f'<div class="kpi"><div class="v">{fmt_num(v)}</div><div class="l">{esc(l)}</div></div>'
        for v, l in [(pcts[10], "p10 ◆"), (pcts[25], "p25 ◆"), (pcts[50], "median ◆"),
                     (pcts[75], "p75 ◆"), (pcts[90], "p90 ◆"), (pcts[99], "p99 ◆"), (mean, "mean ◆")]
    )
    deals = fetch_deals(con, max_ratio=0.6, limit=15)
    over = fetch_deals(con, min_ratio=2.0, limit=10)

    def deal_rows(ds, good: bool) -> str:
        out = []
        for d in ds:
            cls = "deal-good" if good else "deal-bad"
            out.append(
                f'<tr><td><a href="https://traderie.com/royalehigh/listing/{esc(d["id"])}" target="_blank" rel="noopener">{esc(d["item_name"])}</a> '
                f'<span class="mut">{esc(d["itype"])}</span></td>'
                f'<td>{esc(d["seller_username"])}</td>'
                f'<td class="num"><span class="price">{fmt_num(d["currency_quantity"])} ◆</span></td>'
                f'<td class="num">{fmt_num(d["median"])} ◆ <span class="mut">(n={fmt_num(d["n_priced"])})</span></td>'
                f'<td class="num {cls}">{d["ratio"] * 100:.0f}%</td>'
                f'<td><a href="/item/{esc(d["item_id"])}">item →</a></td></tr>'
            )
        return "".join(out) or '<tr><td colspan="6" class="mut">None found.</td></tr>'

    wanted = con.execute(
        "SELECT currency_name, COUNT(*) c FROM listings WHERE currency_name IS NOT NULL "
        "AND currency_name != 'Diamonds' GROUP BY currency_name ORDER BY c DESC LIMIT 15"
    ).fetchall()
    type_side = con.execute(
        """SELECT i.type,
             SUM(CASE WHEN l.side='selling' THEN 1 ELSE 0 END) sell,
             SUM(CASE WHEN l.side='buying' THEN 1 ELSE 0 END) buy,
             COUNT(*) total
           FROM listings l JOIN items i ON i.id=l.item_id GROUP BY i.type ORDER BY total DESC"""
    ).fetchall()
    mx_type = max((r["total"] for r in type_side), default=1)
    type_rows = "".join(
        f'<tr><td>{esc(r["type"])}</td><td class="num">{fmt_num(r["sell"])}</td>'
        f'<td class="num">{fmt_num(r["buy"])}</td><td class="num">{fmt_num(r["total"])}</td>'
        f'<td><div class="bar-track"><div class="bar sell" style="width:{r["sell"] / mx_type * 100:.1f}%"></div></div></td></tr>'
        for r in type_side
    )
    hours = con.execute(
        "SELECT substr(updated_at, 1, 13) hr, COUNT(*) c FROM listings GROUP BY hr ORDER BY hr"
    ).fetchall()
    sellers = con.execute(
        """SELECT seller_username,
             COUNT(*) total,
             SUM(CASE WHEN side='selling' THEN 1 ELSE 0 END) sell,
             SUM(CASE WHEN side='buying' THEN 1 ELSE 0 END) buy,
             SUM(CASE WHEN currency_name='Diamonds' THEN 1 ELSE 0 END) priced,
             AVG(CASE WHEN currency_name='Diamonds' THEN currency_quantity END) avg_price,
             MIN(CASE WHEN currency_name='Diamonds' THEN currency_quantity END) lo,
             MAX(seller_rating) rating
           FROM listings GROUP BY seller_id ORDER BY total DESC LIMIT 15"""
    ).fetchall()
    seller_rows = "".join(
        f'<tr><td><a href="/listings?q={esc(r["seller_username"])}">{esc(r["seller_username"])}</a></td>'
        f'<td class="num">{fmt_num(r["total"])}</td><td class="num">{fmt_num(r["sell"])}/{fmt_num(r["buy"])}</td>'
        f'<td class="num">{fmt_num(r["priced"])}</td>'
        f'<td class="num">{fmt_num(r["avg_price"]) + " ◆" if r["avg_price"] is not None else "—"}</td>'
        f'<td class="num">{fmt_num(r["lo"]) + " ◆" if r["lo"] is not None else "—"}</td>'
        f'<td class="num">{"—" if r["rating"] is None else format(float(r["rating"]), ".2f")}</td></tr>'
        for r in sellers
    )
    # Per-item price spread (selling, Diamonds-priced, n>=5)
    by_item: dict[str, dict] = {}
    for r in con.execute(
        """SELECT l.item_id, l.item_name, i.type, l.currency_quantity
           FROM listings l JOIN items i ON i.id=l.item_id
           WHERE l.side='selling' AND l.currency_name='Diamonds' AND l.currency_quantity IS NOT NULL"""
    ).fetchall():
        e = by_item.setdefault(r["item_id"], {"name": r["item_name"], "type": r["type"], "vals": []})
        e["vals"].append(float(r["currency_quantity"]))
    spreads = []
    for iid, e in by_item.items():
        if len(e["vals"]) < 5:
            continue
        v = sorted(e["vals"])
        spreads.append({"id": iid, "name": e["name"], "type": e["type"], "n": len(v),
                        "lo": v[0], "p25": _pct(v, 25), "med": _pct(v, 50), "p75": _pct(v, 75), "hi": v[-1]})
    spreads.sort(key=lambda d: -d["n"])
    spread_rows = "".join(
        f'<tr><td><a href="/item/{esc(d["id"])}">{esc(d["name"])}</a> <span class="mut">{esc(d["type"])}</span></td>'
        f'<td class="num">{fmt_num(d["n"])}</td><td class="num">{fmt_num(d["lo"])} ◆</td>'
        f'<td class="num">{fmt_num(d["p25"])} ◆</td><td class="num">{fmt_num(d["med"])} ◆</td>'
        f'<td class="num">{fmt_num(d["p75"])} ◆</td><td class="num">{fmt_num(d["hi"])} ◆</td>'
        f'<td class="num">{fmt_num(d["p75"] - d["p25"])} ◆</td></tr>'
        for d in spreads[:15]
    ) or '<tr><td colspan="8" class="mut">No item has ≥5 ◆-priced selling listings.</td></tr>'

    flagged = flagged_sellers(con)
    buckets = bucket_stats(con, flagged)
    bucket_rows = "".join(
        f'<tr><td><a href="/listings?bucket={esc(b["key"])}">{esc(b["label"])} reviews</a></td>'
        f'<td class="num">{fmt_num(b["sellers"])}</td>'
        f'<td class="num">{fmt_num(b["sell"])}</td><td class="num">{fmt_num(b["buy"])}</td>'
        f'<td class="num">{fmt_num(b["median"]) + " ◆" if b["median"] is not None else "—"}</td>'
        f'<td class="num">{b["under_share"] * 100:.0f}%</td>'
        f'<td class="num">{"⚠ " + fmt_num(b["flagged"]) if b["flagged"] else "—"}</td></tr>'
        for b in buckets)
    bot_rows = "".join(
        f'<tr><td><a href="/listings?q={esc(e["username"])}&bot_only=1">{esc(e["username"])}</a></td>'
        f'<td class="num">{fmt_num(e["reviews"])}</td>'
        f'<td><span class="badge b-rev">{esc(dict(REVIEW_BUCKETS).get(review_bucket(e["reviews"]), ""))} reviews</span></td>'
        f'<td class="num">{fmt_num(e["n"])}</td><td class="num">{fmt_num(e["distinct"])}</td>'
        f'<td class="num">{e["popular_share"] * 100:.0f}%</td>'
        f'<td class="num deal-bad">{e["under_share"] * 100:.0f}%</td></tr>'
        for _, e in sorted(flagged.items(), key=lambda kv: -kv[1]["n"])
    ) or '<tr><td colspan="7" class="mut">No sellers match the bot-like pattern in this snapshot.</td></tr>'
    cv_top = con.execute(
        "SELECT item_id, name, type, value_amount, demand FROM community_values "
        "WHERE scope='all' ORDER BY value_amount DESC LIMIT 12").fetchall()
    cv_top_rows = "".join(
        f'<tr><td><a href="/item/{esc(r["item_id"])}">{esc(r["name"])}</a> <span class="mut">{esc(r["type"])}</span></td>'
        f'<td class="num"><span class="price">{fmt_num(r["value_amount"])} ◆</span></td>'
        f'<td class="num">{fmt_num(r["demand"])}</td></tr>'
        for r in cv_top)
    cv_deals = con.execute(
        """SELECT l.id, l.item_id, l.item_name, l.seller_username, l.currency_quantity,
                  i.type AS itype, cv.value_amount AS comm
           FROM listings l JOIN items i ON i.id=l.item_id
           JOIN community_values cv ON cv.scope='all' AND cv.item_id=l.item_id AND cv.variant_id_text=''
           WHERE l.side='selling' AND l.currency_name='Diamonds' AND cv.value_amount > 0
             AND l.currency_quantity <= 0.6 * cv.value_amount
           ORDER BY l.currency_quantity * 1.0 / cv.value_amount ASC LIMIT 12""").fetchall()
    cv_deal_rows = "".join(
        f'<tr><td><a href="https://traderie.com/royalehigh/listing/{esc(r["id"])}" target="_blank" rel="noopener">{esc(r["item_name"])}</a> <span class="mut">{esc(r["itype"])}</span></td>'
        f'<td>{esc(r["seller_username"])}</td>'
        f'<td class="num"><span class="price">{fmt_num(r["currency_quantity"])} ◆</span></td>'
        f'<td class="num">{fmt_num(r["comm"])} ◆</td>'
        f'<td class="num deal-good">{r["currency_quantity"] / r["comm"] * 100:.0f}%</td></tr>'
        for r in cv_deals) or '<tr><td colspan="5" class="mut">None at ≤60% of community value.</td></tr>'
    body = f"""
<h1 style="font-size:17px;margin:0 0 14px">Analytics <span class="mut">priced market = {fmt_num(len(prices))} Diamonds listings · snapshot only (no history)</span></h1>
<div class="kpis small">{kpis}</div>
<div class="grid2">
 <div class="card"><h2>Best deals <span>selling ◆ at ≤60% of item median (n≥3 priced)</span></h2>
  <table><tr><th>Listing</th><th>Seller</th><th class="num">Asking</th><th class="num">Item median</th><th class="num">% of median</th><th></th></tr>{deal_rows(deals, True)}</table></div>
 <div class="card"><h2>Most overpriced <span>selling ◆ at ≥200% of item median</span></h2>
  <table><tr><th>Listing</th><th>Seller</th><th class="num">Asking</th><th class="num">Item median</th><th class="num">% of median</th><th></th></tr>{deal_rows(over, False)}</table></div>
</div>
<div class="grid2">
 <div class="card"><h2>Most wanted items <span>named as currency in item-trades</span></h2>{bars([(r["currency_name"], r["c"]) for r in wanted])}
  <p class="mut" style="margin-top:8px">Asking mix: {fmt_num(mix["diamonds"])} ◆-priced · {fmt_num(mix["item_trade"])} item-trades · {fmt_num(mix["offers"])} no-price/offers</p></div>
 <div class="card"><h2>Listing activity by hour <span>updated_at, UTC · snapshot window</span></h2>
  {bars([(r["hr"].replace("T", " ") + ":00", r["c"]) for r in hours], "sell")}</div>
</div>
<div class="card"><h2>By item type <span>selling vs buying</span></h2>
 <table><tr><th>Type</th><th class="num">Selling</th><th class="num">Buying</th><th class="num">Total</th><th style="width:38%">Share bar (selling)</th></tr>{type_rows}</table></div>
<div class="card"><h2>Item price spread <span>selling ◆-priced, n≥5 per item · IQR = p75−p25</span></h2>
 <table><tr><th>Item</th><th class="num">n</th><th class="num">Min</th><th class="num">p25</th><th class="num">Median</th><th class="num">p75</th><th class="num">Max</th><th class="num">IQR ◆</th></tr>{spread_rows}</table></div>
<div class="grid2">
 <div class="card"><h2>Highest community values <span>Traderie value list, all types</span></h2>
  <table><tr><th>Item</th><th class="num">Community ◆</th><th class="num">Demand</th></tr>{cv_top_rows}</table></div>
 <div class="card"><h2>Asking ≪ community value <span>selling ◆ at ≤60% of community value</span></h2>
  <table><tr><th>Listing</th><th>Seller</th><th class="num">Asking</th><th class="num">Community ◆</th><th class="num">% of value</th></tr>{cv_deal_rows}</table></div>
</div>
<div class="card"><h2>Sellers by review count <span>all listings · click a bucket to filter listings</span></h2>
 <table><tr><th>Reviews</th><th class="num">Sellers</th><th class="num">Selling</th><th class="num">Buying</th><th class="num">Median ◆ asking</th><th class="num">≤60% of comm. value</th><th class="num">⚠ bot-like</th></tr>{bucket_rows}</table></div>
<div class="card"><h2>⚠ Bot-like sellers <span>heuristic, not proof: ≥3 ◆-priced selling listings across ≥3 items, ≥80% in popular/high-value items (top-quartile community value or top-100 most-listed), ≥60% asking ≤60% of community value</span></h2>
 <table><tr><th>Seller</th><th class="num">Reviews</th><th>Bucket</th><th class="num">◆ listings</th><th class="num">Distinct items</th><th class="num">Popular/high-value</th><th class="num">≤60% of comm. value</th></tr>{bot_rows}</table></div>
<div class="card"><h2>Top sellers <span>by active listings</span></h2>
 <table><tr><th>Seller</th><th class="num">Listings</th><th class="num">Sell/buy</th><th class="num">◆-priced</th><th class="num">Avg ◆</th><th class="num">Lowest ◆</th><th class="num">★</th></tr>{seller_rows}</table></div>
"""
    return layout("Analytics", body, m, "analytics")


def item_detail_page(con: sqlite3.Connection, m: dict[str, str], item_id: str) -> str:
    item = con.execute("SELECT * FROM items WHERE id=?", (item_id,)).fetchone()
    if item is None:
        body = f'<div class="card"><h1 style="font-size:17px;margin-top:0">Item not found</h1><p class="mut">No catalog item with id {esc(item_id)}.</p><p><a href="/items">← Item catalog</a></p></div>'
        return layout("Item not found", body, m, "items")
    stats = con.execute(
        """SELECT COUNT(*) total,
             SUM(CASE WHEN side='selling' THEN 1 ELSE 0 END) sell,
             SUM(CASE WHEN side='buying' THEN 1 ELSE 0 END) buy,
             SUM(CASE WHEN currency_name='Diamonds' THEN 1 ELSE 0 END) priced,
             SUM(CASE WHEN make_offer=1 THEN 1 ELSE 0 END) offers,
             COUNT(DISTINCT seller_id) sellers
           FROM listings WHERE item_id=?""",
        (item_id,),
    ).fetchone()
    flagged = flagged_sellers(con)
    try:
        trades = con.execute(
            "SELECT * FROM item_trades WHERE item_id=? ORDER BY updated_at DESC LIMIT 20", (item_id,)
        ).fetchall()
        n_trades_total = scalar(con, "SELECT COUNT(*) FROM item_trades WHERE item_id=?", (item_id,)) or 0
    except sqlite3.Error:
        trades, n_trades_total = [], 0

    def _consideration(r) -> str:
        for col in ("consideration_json", "listing_prices_json"):
            try:
                entries = json.loads(r[col]) if r[col] else []
            except Exception:
                entries = []
            parts = []
            for e in entries or []:
                if not isinstance(e, dict):
                    continue
                if e.get("name") == "Diamonds":
                    parts.append(f'{fmt_num(e.get("quantity"))} ◆')
                elif e.get("name"):
                    parts.append(f'{fmt_num(e.get("quantity") or 1)}× {e["name"]}')
            if parts:
                return " + ".join(parts)
        return "—"

    _import_json_names = None
    trades_rows = "".join(
        f'<tr><td class="mut">{esc((r["updated_at"] or r["created_at"] or "")[:10])}</td>'
        f'<td><a href="/listings?q={esc(r["seller_username"])}">{esc(r["seller_username"])}</a></td>'
        f'<td class="mut">buyer #{esc(str(r["buyer_id"])[-6:] if r["buyer_id"] else "—")}</td>'
        f'<td>{esc(_consideration(r))}</td></tr>'
        for r in trades
    )
    trades_card = (
        '<div class="card"><h2>Recent trades <span>completed · latest '
        + fmt_num(len(trades)) + ' of ' + fmt_num(n_trades_total) + ' fetched</span></h2>'
        + ('<table><tr><th>Date (UTC)</th><th>Seller (gave item)</th><th>Buyer</th><th>Consideration</th></tr>' + trades_rows + '</table>'
           if trades else '<p class="mut">No recent trades fetched for this item yet — run <code>scripts/fetch_recent_trades.py</code>.</p>')
        + '</div>'
    )
    vals = sorted(float(r[0]) for r in con.execute(
        "SELECT currency_quantity FROM listings WHERE item_id=? AND currency_name='Diamonds' AND currency_quantity IS NOT NULL",
        (item_id,)))
    sell_vals = sorted(float(r[0]) for r in con.execute(
        "SELECT currency_quantity FROM listings WHERE item_id=? AND side='selling' AND currency_name='Diamonds' AND currency_quantity IS NOT NULL",
        (item_id,)))
    rows = con.execute(
        f"""SELECT l.*, i.type AS itype, i.img AS iimg, cv.value_amount AS comm_value, {REVIEWS_EXPR} AS seller_reviews
            FROM listings l JOIN items i ON i.id=l.item_id
            LEFT JOIN community_values cv ON cv.scope='all' AND cv.item_id=l.item_id AND cv.variant_id_text=''
            WHERE l.item_id=? ORDER BY l.updated_at DESC LIMIT 50""",
        (item_id,),
    ).fetchall()
    similar = con.execute(
        """SELECT i.id, i.name, i.type, COUNT(l.id) n FROM items i LEFT JOIN listings l ON l.item_id=i.id
           WHERE i.type=? AND i.id != ? GROUP BY i.id ORDER BY n DESC LIMIT 5""",
        (item["type"], item_id),
    ).fetchall()
    cv = con.execute(
        "SELECT value_amount, demand, trades FROM community_values WHERE scope='all' AND item_id=? AND variant_id_text='' LIMIT 1",
        (item_id,),
    ).fetchone()
    med_sell = _pct(sell_vals, 50)
    cv_line = ""
    if cv is not None:
        ratio_txt = ""
        if med_sell and cv["value_amount"]:
            ratio_txt = f" · median selling asking {fmt_num(med_sell)} ◆ = {med_sell / float(cv['value_amount']) * 100:.0f}% of community value"
        cv_line = (f'<p class="mut" style="margin:8px 0 0">Community value: <b>{fmt_num(cv["value_amount"])} ◆</b> '
                   f'(demand {fmt_num(cv["demand"])}){esc(ratio_txt)}</p>')
    kpis = "".join(
        f'<div class="kpi"><div class="v">{fmt_num(v)}</div><div class="l">{esc(l)}</div></div>'
        for v, l in [
            ((cv["value_amount"] if cv else None), "community value ◆"),
            (stats["total"], "listings"), (f'{stats["sell"]}/{stats["buy"]}', "sell / buy"),
            (stats["priced"], "◆-priced"), (_pct(vals, 50), "median ◆ (all)"),
            (_pct(sell_vals, 50), "median ◆ (selling)"), (vals[0] if vals else None, "lowest ◆"),
            (vals[-1] if vals else None, "highest ◆"), (stats["sellers"], "sellers"),
            (stats["offers"], "accept offers"), (n_trades_total, "recent trades"),
        ]
    )
    rows_html = "".join(listing_row_html(r, flagged) for r in rows) or '<tr><td colspan="7" class="mut">No listings for this item in the snapshot.</td></tr>'
    similar_html = "".join(
        f'<div class="bar-row"><div><a href="/item/{esc(r["id"])}">{esc(r["name"])}</a></div><div></div><div class="n">{fmt_num(r["n"])}</div></div>'
        for r in similar
    )
    body = f"""
<p class="mut"><a href="/items">← Item catalog</a> · <a href="/listings?item_id={esc(item_id)}">all listings for this item →</a></p>
<div class="card"><h1 style="font-size:19px;margin:0 0 6px">
<img class="thumb" style="width:52px;height:52px" src="{esc(item["img"])}" alt="">
{esc(item["name"])} <span class="mut" style="font-size:13px">{esc(item["type"])} · {esc(item["slug"])}</span></h1>
<p class="mut" style="margin:4px 0 0">{esc((item["description"] or "")[:400])}</p>{cv_line}</div>
<div class="kpis small">{kpis}</div>
<div class="card"><h2>Listings for this item <span>latest 50 in snapshot</span></h2>
<table><tr><th></th><th>Item</th><th>Type</th><th>Seller</th><th>Side</th><th>Asking</th><th>Updated (UTC)</th></tr>{rows_html}</table></div>
{trades_card}
{"<div class='card'><h2>Similar items <span>same type, by listing count</span></h2>" + similar_html + "</div>" if similar else ""}
"""
    return layout(item["name"] or "Item", body, m, "items")



JOBS_DIR = ROOT / "data" / "jobs"
_PROCS: dict = {}  # name -> Popen (poll() reaps finished children)
LOGIN_STATUS_PATH = ROOT / "data" / "login_status.json"


def _pid_alive(pid) -> bool:
    if not pid:
        return False
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    try:
        if os.name == "nt":
            import ctypes
            handle = ctypes.windll.kernel32.OpenProcess(0x100000, False, pid)  # SYNCHRONIZE
            if handle:
                ctypes.windll.kernel32.CloseHandle(handle)
                return True
            return False
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _job_info(name: str) -> dict:
    info = {"name": name, "running": False, "pid": None, "started_at": None, "log_tail": []}
    meta_path = JOBS_DIR / f"{name}.json"
    log_path = JOBS_DIR / f"{name}.log"
    if meta_path.is_file():
        try:
            saved = json.loads(meta_path.read_text(encoding="utf-8"))
            info.update({k: saved.get(k) for k in ("pid", "started_at")})
        except Exception:
            pass
    proc = _PROCS.get(name)
    if proc is not None:
        rc = proc.poll()
        info["running"] = rc is None
        if rc is not None:
            _PROCS.pop(name, None)
    else:
        info["running"] = _pid_alive(info.get("pid"))
    if log_path.is_file():
        try:
            data = log_path.read_bytes()[-12000:].decode("utf-8", errors="replace")
            info["log_tail"] = data.splitlines()[-40:]
        except Exception:
            pass
    return info


def _spawn_job(name: str, argv: list[str]) -> tuple[dict, int]:
    info = _job_info(name)
    if info["running"]:
        return {"ok": False, "error": f"{name} already running", "job": info}, 409
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    log_path = JOBS_DIR / f"{name}.log"
    with open(log_path, "ab") as log:
        proc = subprocess.Popen(
            [sys.executable, *argv], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
            start_new_session=(os.name != "nt"), close_fds=True,
        )
    meta = {"pid": proc.pid, "started_at": datetime.now(timezone.utc).isoformat(), "argv": argv}
    _PROCS[name] = proc
    (JOBS_DIR / f"{name}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return {"ok": True, "job": _job_info(name)}, 200


def _stop_job(name: str) -> tuple[dict, int]:
    info = _job_info(name)
    if not info["running"]:
        return {"ok": False, "error": f"{name} not running", "job": info}, 409
    try:
        os.kill(int(info["pid"]), signal.SIGTERM)
    except Exception as exc:
        return {"ok": False, "error": str(exc), "job": info}, 500
    return {"ok": True, "job": info}, 200


def _count(con, sql: str) -> int:
    if con is None:
        return 0
    try:
        v = con.execute(sql).fetchone()
        return int(v[0]) if v and v[0] is not None else 0
    except Exception:
        return 0


def status_payload(con) -> dict:
    jobs = {name: _job_info(name) for name in ("login", "check", "refresh")}
    # login state
    login = {"state": "unknown", "username": None, "checked_at": None}
    if LOGIN_STATUS_PATH.is_file():
        try:
            saved = json.loads(LOGIN_STATUS_PATH.read_text(encoding="utf-8"))
            login.update({k: saved.get(k) for k in ("state", "username", "checked_at", "jwt_present")})
        except Exception:
            pass
    if jobs["login"]["running"]:
        login["state"] = "browser_open"
    # data state
    m = {}
    if con is not None:
        try:
            m = meta(con)
        except Exception:
            m = {}
    data = {
        "exists": DB_PATH.is_file(),
        "items": _count(con, "SELECT COUNT(*) FROM items"),
        "listings": _count(con, "SELECT COUNT(*) FROM listings"),
        "trades": _count(con, "SELECT COUNT(*) FROM item_trades"),
        "values": _count(con, "SELECT COUNT(*) FROM community_values WHERE scope='all'"),
        "fetched_at": m.get("fetched_at"),
        "trades_fetched_at": m.get("item_trades_fetched_at"),
        "values_fetched_at": m.get("community_values_fetched_at"),
    }
    # refresh state
    rj = jobs["refresh"]
    log_text = "\n".join(rj.get("log_tail") or [])
    if rj["running"]:
        refresh_state = "running"
    elif not rj.get("started_at"):
        refresh_state = "idle"
    elif "REFRESH_COMPLETE" in log_text:
        refresh_state = "done"
    else:
        refresh_state = "failed"
    return {"login": login, "data": data,
            "refresh": {"state": refresh_state, "started_at": rj.get("started_at"), "pid": rj.get("pid")},
            "jobs": jobs}


def setup_page(m: dict[str, str]) -> str:
    body = """
<div class="card"><h1 style="font-size:19px;margin-top:0">👋 Welcome — set up your Traderie data</h1>
<p>Three steps, all from the buttons at the top of this page:</p>
<ol>
<li><b>Login to Traderie</b> — a browser window opens. Log in there, then click
<b>Close login browser</b> above. (Your login is saved only on this laptop.)</li>
<li><b>Refresh data</b> — downloads the marketplace listings, community values and
recent trades into a local database. The first run takes ~15 minutes; the browser
stays headless/minimized unless the site forces a visible window.</li>
<li>Browse the <a href="/analytics">Analytics</a>, <a href="/listings">Listings</a> and
<a href="/items">Item catalog</a> pages. Re-run Refresh any time to update.</li>
</ol>
<p class="mut">Runs entirely on this laptop (127.0.0.1). Nothing is uploaded anywhere.</p>
<p class="mut">If a Refresh is running (see above), this page unlocks automatically when it finishes — just reload in a minute.</p></div>
"""
    return layout("Welcome", body, m, "home")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # quiet
        pass

    def _send(self, body: str, code: int = 200, ctype: str = "text/html; charset=utf-8") -> None:
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _json(self, payload: dict, code: int = 200) -> None:
        self._send(json.dumps(payload), code, "application/json")

    def do_POST(self) -> None:  # noqa: N802 (http.server API)
        path = urlparse(self.path).path
        routes = {
            "/api/login/start": lambda: _spawn_job("login", ["scripts/login_royalhigh.py"]),
            "/api/login/stop": lambda: _stop_job("login"),
            "/api/login/check": lambda: _spawn_job("check", ["scripts/check_login.py"]),
            "/api/refresh/start": lambda: _spawn_job("refresh", ["scripts/refresh_all.py"]),
            "/api/refresh/stop": lambda: _stop_job("refresh"),
        }
        action = routes.get(path)
        if action is None:
            self._json({"ok": False, "error": "not found"}, 404)
            return
        try:
            payload, code = action()
        except Exception as exc:
            payload, code = {"ok": False, "error": str(exc)}, 500
        self._json(payload, code)

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        parsed = urlparse(self.path)
        q = parse_qs(parsed.query)
        try:
            if parsed.path == "/api/status":
                con = None
                try:
                    if DB_PATH.is_file():
                        con = db()
                        payload = status_payload(con)
                    else:
                        payload = status_payload(None)
                finally:
                    if con is not None:
                        con.close()
                self._send(json.dumps(payload), 200, "application/json")
                return
            if not DB_PATH.is_file():
                self._send(setup_page({}))
                return
            with db() as con:
                tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not {"items", "listings", "community_values", "item_trades"}.issubset(tables):
                    self._send(setup_page(meta(con) if "meta" in tables else {}))
                    return
                m = meta(con)
                if parsed.path == "/api/health":
                    self._send('{"ok": true}', ctype="application/json")
                elif parsed.path == "/analytics":
                    self._send(analytics_page(con, m))
                elif parsed.path.startswith("/item/"):
                    self._send(item_detail_page(con, m, parsed.path.split("/")[2]))
                elif parsed.path == "/listings":
                    self._send(listings_page(con, m, q))
                elif parsed.path == "/items":
                    self._send(items_page(con, m, q))
                else:
                    self._send(overview(con, m))
        except FileNotFoundError:
            self._send("DB not found. Run scripts/build_royalehigh_db.py first.", 503)
        except Exception as exc:  # surface, don't hang
            self._send(f"error: {html.escape(str(exc))}", 500)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8791)
    args = ap.parse_args()
    if not DB_PATH.is_file():
        print(f"no data DB yet at {DB_PATH} — dashboard starts in setup mode (Login → Refresh data)", flush=True)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"dashboard: http://127.0.0.1:{args.port}/  db={DB_PATH}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped. See you next time!", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
