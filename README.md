# Traderie — Royale High Marketplace (local dashboard)

A personal, local-only copy of the Traderie **Royale High** marketplace:
listings, community values and recent trades in a small database, with a
dashboard to browse and analyse them. Everything runs on your own laptop;
nothing is uploaded anywhere.

## Quick start (no tech knowledge needed)

1. **Install Python 3.12+** from <https://www.python.org/downloads/>
   (Windows: tick **“Add python.exe to PATH”** during installation.)
2. **Start the app**
   - Windows: double-click **`start.bat`**
   - macOS/Linux: in a terminal in this folder run **`./start.sh`**
   First run installs everything automatically (a few minutes); after that
   it just opens.
3. The dashboard opens at **http://127.0.0.1:8795/**. Keep the terminal /
   black window it launched from **open** while using it; close it to stop.
4. Click **🔑 Login to Traderie** (top bar). A browser window opens — log in
   there, then click **Close login browser**. The status pill turns green
   (“Logged in as …”) and your login is remembered on this laptop only.
5. Click **⟳ Refresh data**. First time takes ~15 minutes (it downloads
   listings, community values and recent trades). Watch progress in the
   **Activity log** at the top of the page. After that, refreshes are faster.
6. Browse / search / analyse: **Overview**, **Listings** (advanced filters),
   **Analytics**, **Item catalog**. Click any item for its price stats and
   recent trades.

The status bar at the top always shows: login state, data freshness, and
refresh progress.

### Notes for humans

- **Browser windows:** data refreshes run **headless** (invisible). The
  **login window is the only one that opens normally**. If Traderie's
  bot-check blocks a headless refresh, Traderie automatically retries with
  the window **minimized**, then visible — you don't need to do anything.
- **Keep the start window open** while using the dashboard.
- **Sharing this project:** send the folder *without* the `data/` and
  `.venv/` folders (delete them from your copy first). `data/` contains
  *your* Traderie login and downloaded data — your friend logs in with
  their own account and downloads their own copy. Never share `.env` if
  you put secrets in it (the defaults contain none).

## What you get

| Data | Source on traderie.com | Records (first snapshot) |
|---|---|---|
| Marketplace listings (selling + buying) | `/api/royalehigh/listings` | 3,067 |
| Item catalog with values embedded | `/api/royalehigh/items` | 1,681 |
| Community values list | `/api/royalehigh/items/values` | 1,518 |
| Recent completed trades per item | `/api/royalehigh/offers?completed=true&item=…` | 56,535 |

Dashboard analytics include: price percentiles, best deals vs item median
and vs community value, most-wanted items, seller review buckets
(0–49 / 50–99 / 100–199 / 200+), and a heuristic flag for bot-like sellers
(many popular/high-value listings priced far below community value).

## For the tech-curious

```bash
uv sync --all-extras                       # or: python3 -m venv .venv && pip install -e .
.venv/bin/python scripts/dashboard.py --port 8795

.venv/bin/python scripts/login_royalhigh.py      # headed login window (persists auth)
.venv/bin/python scripts/check_login.py          # headless: who is logged in?
.venv/bin/python scripts/refresh_all.py          # listings → values → trades (headless, auto-fallback)
.venv/bin/python scripts/build_royalehigh_db.py  # stage 1 only
.venv/bin/python scripts/fetch_community_values.py
.venv/bin/python scripts/fetch_recent_trades.py  # resumable
.venv/bin/pytest -q
```

Browser behaviour (`TRADERIE_BROWSER_MODE`): `headless` (default for data
flows) → `minimized` (headed, window minimized) → `headed`. The login
script always uses a normal headed window. The stealth launch itself
(real Chrome/Chromium persistent profile, automation signals removed,
shared tab pool with isolated pages) lives in `src/traderie/stealth/`.

Session isolation: the browser profile lives in `data/browser/` inside
this project and is created fresh — logins/cookies are never read from or
written to other projects or browsers (daily-browser seeding is opt-in,
see `.env.example`).

## Layout

```
start.bat / start.sh     one-click launcher
scripts/dashboard.py     local dashboard (127.0.0.1:8795) + Login/Refresh flows
scripts/login_royalhigh.py / check_login.py / refresh_all.py
scripts/build_royalehigh_db.py / fetch_community_values.py / fetch_recent_trades.py
src/traderie/stealth/    stealth browser launch + profile sync (imported technique)
src/traderie/config/     settings (Traderie-local data dir, enforced)
data/royalehigh.db       your local copy (created by Refresh data; gitignored)
```
