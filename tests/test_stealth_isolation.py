"""Isolation: Traderie sessions live in Traderie, fresh by default."""

from __future__ import annotations

from pathlib import Path

import pytest

from traderie.config import PROJECT_ROOT, Settings, browser_mode_kwargs
from traderie.stealth import build_launch_kwargs


def test_default_profile_is_traderie_local_and_fresh():
    s = Settings()
    assert s.browser_seed_from_daily_profile is False
    assert s.data_dir == PROJECT_ROOT / "data"
    assert s.chromium_profile_dir.is_relative_to(PROJECT_ROOT / "data" / "browser")
    assert s.firefox_runtime_profile_dir.is_relative_to(PROJECT_ROOT / "data" / "browser")
    assert "i_was_jobless" not in s.chromium_profile_dir.parts


def test_relative_data_dir_anchors_to_project_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = Settings(data_dir=Path("./data"))
    assert s.data_dir == PROJECT_ROOT / "data"


def test_sibling_project_path_rejected(tmp_path):
    evil = tmp_path / "i_was_jobless" / "data"
    with pytest.raises(Exception):
        Settings(data_dir=evil)


def test_chrome_headed_stealth_kwargs():
    s = Settings(playwright_browser="chrome", playwright_headless=False)
    kw = build_launch_kwargs(s, s.chromium_profile_dir)
    assert kw["channel"] == "chrome"
    assert kw["no_viewport"] is True
    assert "--disable-blink-features=AutomationControlled" in kw["args"]
    assert "--enable-automation" in kw["ignore_default_args"]
    assert "--password-store=basic" in kw["ignore_default_args"]
    assert "--disable-extensions" in kw["ignore_default_args"]


def test_chromium_headless_kwargs_have_no_chrome_channel():
    s = Settings(playwright_browser="chromium", playwright_headless=True)
    kw = build_launch_kwargs(s, s.chromium_profile_dir)
    assert "channel" not in kw
    assert kw["viewport"] == {"width": 1280, "height": 720}
    assert "--disable-blink-features=AutomationControlled" in kw["args"]


def test_headless_is_default_for_data_flows():
    assert Settings().playwright_headless is True


def test_browser_mode_env(monkeypatch):
    monkeypatch.setenv("TRADERIE_BROWSER_MODE", "minimized")
    assert browser_mode_kwargs() == {"playwright_headless": False, "browser_start_minimized": True}
    monkeypatch.setenv("TRADERIE_BROWSER_MODE", "headed")
    assert browser_mode_kwargs()["playwright_headless"] is False
    monkeypatch.setenv("TRADERIE_BROWSER_MODE", "headless")
    assert browser_mode_kwargs()["playwright_headless"] is True
    monkeypatch.delenv("TRADERIE_BROWSER_MODE", raising=False)
    assert browser_mode_kwargs()["playwright_headless"] is True


def test_minimized_headed_kwargs():
    s = Settings(playwright_headless=False, browser_start_minimized=True)
    kw = build_launch_kwargs(s, s.chromium_profile_dir)
    assert "--start-minimized" in kw["args"]
    s2 = Settings(playwright_headless=False, browser_start_minimized=False)
    assert "--start-minimized" not in build_launch_kwargs(s2, s2.chromium_profile_dir)["args"]


def test_firefox_stealth_prefs():
    s = Settings(playwright_browser="firefox", playwright_headless=True)
    kw = build_launch_kwargs(s, s.firefox_runtime_profile_dir)
    assert kw["firefox_user_prefs"]["dom.webdriver.enabled"] is False
    assert kw["firefox_user_prefs"]["useAutomationExtension"] is False
