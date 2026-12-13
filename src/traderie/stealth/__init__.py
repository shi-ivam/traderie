"""Traderie stealth browser technique (launch + profile + pool only)."""

from traderie.stealth.launch import (
    CHROMIUM_STEALTH_ARGS,
    FIREFOX_WEBDRIVER_INIT_SCRIPT,
    SharedBrowserPool,
    build_launch_kwargs,
    clean_runtime_chrome_locks,
    firefox_profile_user_agent,
    goto_retry,
    normalize_browser_name,
    prepare_profile_dir,
    start_persistent_browser,
    start_persistent_browser_with_retry,
    stealth_context,
)

__all__ = [
    "CHROMIUM_STEALTH_ARGS",
    "FIREFOX_WEBDRIVER_INIT_SCRIPT",
    "SharedBrowserPool",
    "build_launch_kwargs",
    "clean_runtime_chrome_locks",
    "firefox_profile_user_agent",
    "goto_retry",
    "normalize_browser_name",
    "prepare_profile_dir",
    "start_persistent_browser",
    "start_persistent_browser_with_retry",
    "stealth_context",
]
