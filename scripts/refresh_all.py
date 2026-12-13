"""Refresh all Traderie data in one go (used by the dashboard Refresh button).

Stages: marketplace listings/items -> community values -> recent trades.
Each stage first tries CHROMIUM HEADLESS; if the site's bot-check blocks it
(exit code 3 / CHALLENGE_BLOCKED), the stage retries with the browser
window minimized, then headed. Stop with Ctrl+C / SIGTERM (child stops too).

  .venv/bin/python scripts/refresh_all.py
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STAGES = [
    "scripts/build_royalehigh_db.py",
    "scripts/fetch_community_values.py",
    "scripts/fetch_recent_trades.py",
]
MODES = ["headless", "minimized", "headed"]

_current: subprocess.Popen | None = None
_stopped = False


def _handle_stop(signum, frame):  # noqa: ANN001
    global _stopped
    _stopped = True
    print("\nSTOPPING refresh (terminating current stage)...", flush=True)
    if _current is not None and _current.poll() is None:
        _current.terminate()


def main() -> int:
    global _current
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)
    py = sys.executable
    for stage in STAGES:
        done = False
        last_rc = 1
        for mode in MODES:
            # Two attempts per mode: transient failures (e.g. ERR_ABORTED on
            # navigation) retry in the same mode; exit 3 (bot-check) moves
            # straight to the next, more-visible mode.
            for attempt in range(2):
                if _stopped:
                    print("REFRESH_STOPPED", flush=True)
                    return 130
                env = {**os.environ, "TRADERIE_BROWSER_MODE": mode}
                print(f"STAGE {stage} browser={mode} attempt={attempt + 1}", flush=True)
                proc = subprocess.Popen([py, stage], cwd=ROOT, env=env)
                _current = proc
                rc = proc.wait()
                _current = None
                last_rc = rc
                if _stopped:
                    print("REFRESH_STOPPED", flush=True)
                    return 130
                if rc == 0:
                    done = True
                    break
                if rc == 3:
                    print(f"  bot-check blocked browser={mode}; trying next mode...", flush=True)
                    break
                print(f"  stage failed rc={rc} (browser={mode}, attempt {attempt + 1}); retrying...", flush=True)
            if done:
                break
        if not done:
            print(f"STAGE FAILED rc={last_rc}: {stage} (all browser modes/retries exhausted)", flush=True)
            return last_rc or 1
    print("REFRESH_COMPLETE", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
