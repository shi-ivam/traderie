"""Traderie stealth-browser settings (browser launch only).

Isolation contract, enforced here:

* ``data_dir`` resolves inside this project by default. A relative
  ``DATA_DIR`` is anchored to the Traderie project root, never to the
  caller's cwd and never to a sibling project.
* Runtime profiles live at ``<data_dir>/browser/...`` and are created fresh
  in Traderie. Any resolved path containing the sibling project name
  ``i_was_jobless`` is rejected, so no session file is ever read from or
  written to that project.
* Seeding from the user's *daily* Chrome/Firefox profile is opt-in
  (``BROWSER_SEED_FROM_DAILY_PROFILE=true``, default off). When enabled,
  cookies are merged/copied *into* the Traderie copy; the daily browser
  itself is never opened or locked.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# src/traderie/config/settings.py -> parents[3] is the project root
# (config -> traderie -> src -> Traderie/).
PROJECT_ROOT = Path(__file__).resolve().parents[3]

_FORBIDDEN_PATH_PART = "i_was_jobless"


def _assert_isolated(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    if _FORBIDDEN_PATH_PART in resolved.parts:
        raise ValueError(
            f"Refusing to use a path inside the sibling project ({_FORBIDDEN_PATH_PART}): "
            f"{resolved}. Traderie session data must stay in Traderie."
        )
    return resolved


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Traderie-local storage. Relative values anchor to PROJECT_ROOT.
    data_dir: Path = Field(default_factory=lambda: PROJECT_ROOT / "data")

    # chrome (real Google Chrome, channel="chrome") | chromium | firefox | webkit
    playwright_browser: str = "chrome"
    # Headless by default for data fetches. The login window always opens
    # headed (scripts/login_royalhigh.py overrides this). If the site's
    # bot-check blocks headless API calls, refresh retries headed-minimized.
    playwright_headless: bool = True
    browser_start_minimized: bool = False
    # Daily-profile SOURCE dir (seed only; never opened directly).
    # Chrome: user-data root (~/.config/google-chrome). Firefox: profile dir.
    # Empty = auto-detect; only consulted when seeding is enabled.
    playwright_user_data_dir: Optional[Path] = None
    playwright_copy_cache: bool = False
    # Opt-in cookie seeding from the daily browser into Traderie's copy.
    browser_seed_from_daily_profile: bool = False

    @field_validator("data_dir", mode="before")
    @classmethod
    def _anchor_data_dir(cls, v: object) -> object:
        if v is None or (isinstance(v, str) and not v.strip()):
            return PROJECT_ROOT / "data"
        path = Path(str(v)).expanduser()
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return _assert_isolated(path)

    @field_validator("playwright_user_data_dir", mode="before")
    @classmethod
    def _empty_user_data_dir(cls, v: object) -> object:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return v

    @model_validator(mode="after")
    def _check_isolation(self) -> "Settings":
        _assert_isolated(self.data_dir)
        return self

    @property
    def browser_dir(self) -> Path:
        return _assert_isolated(self.data_dir / "browser")

    @property
    def chromium_profile_dir(self) -> Path:
        """Traderie's own persistent Chrome/Chromium profile."""
        return (self.browser_dir / "chromium-profile").resolve()

    @property
    def firefox_runtime_profile_dir(self) -> Path:
        """Traderie's own persistent Firefox profile copy."""
        return (self.browser_dir / "firefox-runtime-profile").resolve()

    def resolve_browser_user_data_dir(self) -> Path:
        """Traderie-owned profile Playwright opens (always Traderie-local)."""
        browser = (self.playwright_browser or "chrome").lower()
        if browser == "firefox":
            return self.firefox_runtime_profile_dir
        if browser in {"chromium", "chrome"}:
            return self.chromium_profile_dir
        return (self.browser_dir / "playwright-profile").resolve()

    def ensure_dirs(self) -> None:
        _assert_isolated(self.data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.browser_dir.mkdir(parents=True, exist_ok=True)
        self.resolve_browser_user_data_dir().mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()


def browser_mode_kwargs() -> dict:
    """Settings overrides from TRADERIE_BROWSER_MODE (headless|minimized|headed)."""
    mode = (os.environ.get("TRADERIE_BROWSER_MODE") or "headless").strip().lower()
    if mode == "headed":
        return {"playwright_headless": False, "browser_start_minimized": False}
    if mode == "minimized":
        return {"playwright_headless": False, "browser_start_minimized": True}
    return {"playwright_headless": True, "browser_start_minimized": False}
