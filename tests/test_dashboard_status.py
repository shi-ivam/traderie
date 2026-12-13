"""Dashboard job/status helpers (login + refresh flows)."""

from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("dashboard", ROOT / "scripts" / "dashboard.py")
dash = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dash)


def test_pid_alive_garbage():
    assert dash._pid_alive(None) is False
    assert dash._pid_alive("not-a-pid") is False
    assert dash._pid_alive(999999999) is False


def test_status_payload_fresh_install(tmp_path, monkeypatch):
    monkeypatch.setattr(dash, "JOBS_DIR", tmp_path / "jobs")
    monkeypatch.setattr(dash, "LOGIN_STATUS_PATH", tmp_path / "login_status.json")
    monkeypatch.setattr(dash, "DB_PATH", tmp_path / "missing.db")
    payload = dash.status_payload(None)
    assert payload["data"]["exists"] is False
    assert payload["login"]["state"] == "unknown"
    assert payload["refresh"]["state"] == "idle"


def test_spawn_job_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(dash, "JOBS_DIR", tmp_path / "jobs")
    payload, code = dash._spawn_job("t", ["-c", "print('hello-job')"])
    assert code == 200 and payload["ok"] is True
    # second spawn refused while running (may race exit; retry loop handles it)
    deadline = time.time() + 10
    while time.time() < deadline:
        info = dash._job_info("t")
        if not info["running"]:
            break
        time.sleep(0.2)
    info = dash._job_info("t")
    assert info["running"] is False
    assert any("hello-job" in line for line in info["log_tail"])
    saved = json.loads((tmp_path / "jobs" / "t.json").read_text(encoding="utf-8"))
    assert saved["pid"] == info["pid"]
