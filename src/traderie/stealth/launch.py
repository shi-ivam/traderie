"""Stealth browser launch (the whole Traderie stealth technique).

Imported from the sibling project's browser layer — code only, no session
data was copied. Traderie always runs on its own persistent profile under
``data/browser/`` (fresh by default; opt-in seeding merges daily-browser
cookies into the Traderie copy).

The technique:

* Real Google Chrome via ``channel="chrome"`` (or plain Chromium) +
  ``launch_persistent_context`` — a real, persistent user-data dir, so
  cookies/logins/site-trust accumulate and the browser looks like a daily
  browser instead of an ephemeral automation context.
* Chromium stealth args: ``--disable-blink-features=AutomationControlled``
  plus removing Playwright's ``--enable-automation`` default (headed) via
  ``ignore_default_args``; for real Chrome also drop the
  ``--password-store=basic`` / ``--disable-extensions`` defaults so the OS
  keyring (v11 cookies) and installed extensions behave normally.
* Headed = real window size (``no_viewport``); headless = 1280x720 viewport.
* Firefox (legacy): ``dom.webdriver.enabled=False`` +
  ``useAutomationExtension=False``, a ``navigator.webdriver == False`` init
  script, and a UA matched to the system Firefox major version.
* Resilience: stale ``Singleton*`` lock cleanup + launch retry, and a
  ``SharedBrowserPool`` (one persistent context, isolated tabs per lease).
"""

from __future__ import annotations

import asyncio
import logging
import re
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from playwright.async_api import BrowserContext, Page, Playwright, async_playwright

from traderie.config import Settings
from traderie.stealth.chrome_profile import prepare_chrome_runtime_profile
from traderie.stealth.firefox_profile import prepare_firefox_runtime_profile

logger = logging.getLogger(__name__)

#: Chromium flags that hide automation signals / survive concurrent headed use.
CHROMIUM_STEALTH_ARGS: tuple[str, ...] = (
    "--disable-blink-features=AutomationControlled",
    "--no-default-browser-check",
    # Headed Chrome on Wayland allocates icon/window buffers in /dev/shm;
    # under concurrency that filled tmpfs and crashed launches. Keep buffers
    # on disk instead.
    "--disable-dev-shm-usage",
    "--disable-gpu-shader-disk-cache",
    # GPU/renderer process otherwise dies under concurrent headed automation;
    # force software GL (SwiftShader) so it does not depend on the GPU stack.
    "--disable-gpu",
)

#: Hide ``navigator.webdriver`` on Firefox (Playwright exposes it as true).
FIREFOX_WEBDRIVER_INIT_SCRIPT = """
(() => {
  try {
    const desc = Object.getOwnPropertyDescriptor(Navigator.prototype, 'webdriver');
    if (!desc || desc.configurable) {
      Object.defineProperty(Navigator.prototype, 'webdriver', {
        get: function webdriver() { return false; },
        enumerable: true,
        configurable: true,
      });
    }
  } catch (_) {}
})();
"""

_RETRY_DELAYS_S = (0.5, 1.5)


def firefox_profile_user_agent(source_profile: Path | None) -> str | None:
    """Match the system/source Firefox major-version UA when available (Linux)."""
    if not sys.platform.startswith("linux") or source_profile is None:
        return None
    prefs_file = source_profile / "prefs.js"
    if not prefs_file.is_file():
        return None
    try:
        text = prefs_file.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    match = re.search(
        r"""user_pref\(\s*["']extensions\.lastAppVersion["'],\s*["'](\d+)\.[^"']*["']\s*\)""",
        text,
    )
    if not match:
        return None
    major = int(match.group(1))
    if major < 120:
        return None
    return f"Mozilla/5.0 (X11; Linux x86_64; rv:{major}.0) Gecko/20100101 Firefox/{major}.0"


def normalize_browser_name(settings: Settings) -> tuple[str, bool]:
    """Return ``(launcher_name, use_chrome_channel)`` for the settings browser."""
    name = (settings.playwright_browser or "chrome").lower()
    if name == "chrome":
        return "chromium", True
    return name, False


def build_launch_kwargs(
    settings: Settings,
    user_data_dir: Path,
    *,
    firefox_source_profile: Path | None = None,
) -> dict[str, Any]:
    """``launch_persistent_context`` kwargs carrying the stealth technique."""
    headless = bool(settings.playwright_headless)
    browser_name, use_chrome_channel = normalize_browser_name(settings)

    kwargs: dict[str, Any] = {
        "user_data_dir": str(user_data_dir),
        "headless": headless,
        "accept_downloads": True,
    }
    # Headed: real window size (no fixed viewport fingerprint).
    # Headless: a normal desktop viewport.
    if headless:
        kwargs["viewport"] = {"width": 1280, "height": 720}
    else:
        kwargs["no_viewport"] = True

    if browser_name == "chromium":
        args = list(CHROMIUM_STEALTH_ARGS)
        if getattr(settings, "browser_start_minimized", False) and not headless:
            args.append("--start-minimized")
        kwargs["args"] = args
        ignore_args: list[str] = []
        if not headless:
            # Removing --enable-automation drops the "chrome-devtools" /
            # automation infobar signals of a Playwright-headed browser.
            ignore_args.append("--enable-automation")
        if use_chrome_channel:
            # Let real Chrome use the OS keyring (v11 cookies) + extensions.
            ignore_args.extend(["--password-store=basic", "--disable-extensions"])
            kwargs["channel"] = "chrome"
        if ignore_args:
            kwargs["ignore_default_args"] = ignore_args
    elif browser_name == "firefox":
        kwargs["args"] = ["--allow-downgrade"]
        if getattr(settings, "browser_start_minimized", False) and not headless:
            kwargs["args"].append("--start-minimized")
        kwargs["firefox_user_prefs"] = {
            "dom.webdriver.enabled": False,
            "useAutomationExtension": False,
        }
        profile_ua = firefox_profile_user_agent(firefox_source_profile)
        if profile_ua:
            kwargs["user_agent"] = profile_ua
    return kwargs


def prepare_profile_dir(settings: Settings) -> tuple[Path, Path | None]:
    """Resolve Traderie's runtime profile dir, seeding only if opted in.

    Returns ``(user_data_dir, firefox_source_profile)``. With seeding off
    (default) the Traderie profile is simply created fresh — nothing is read
    from any other browser or project.
    """
    settings.ensure_dirs()
    browser_name, _ = normalize_browser_name(settings)
    seed_from_daily = bool(settings.browser_seed_from_daily_profile)

    if browser_name == "firefox" and seed_from_daily:
        result = prepare_firefox_runtime_profile(
            source=settings.playwright_user_data_dir,
            runtime_dir=settings.firefox_runtime_profile_dir,
            include_cache=bool(settings.playwright_copy_cache),
        )
        logger.info(
            "Firefox profile seeded: source=%s runtime=%s files=%s locked_source=%s",
            result.source, result.dest, result.files_copied, result.source_locked,
        )
        return result.dest, result.source

    if browser_name == "chromium" and seed_from_daily:
        user_data = settings.resolve_browser_user_data_dir()
        try:
            result = prepare_chrome_runtime_profile(
                source=settings.playwright_user_data_dir,
                runtime_dir=user_data,
                include_cache=bool(settings.playwright_copy_cache),
            )
            logger.info(
                "Chrome profile seeded: source=%s runtime=%s files=%s locked_source=%s",
                result.source, result.dest, result.files_copied, result.source_locked,
            )
        except FileNotFoundError as exc:
            if settings.playwright_user_data_dir is not None:
                raise
            logger.info("No system Chrome profile found (%s); using fresh %s", exc, user_data)
            user_data.mkdir(parents=True, exist_ok=True)
        return user_data, None

    user_data = settings.resolve_browser_user_data_dir()
    user_data.mkdir(parents=True, exist_ok=True)
    logger.info(
        "Using persistent Traderie browser profile (seed_from_daily=%s): %s",
        seed_from_daily, user_data,
    )
    return user_data, None


def clean_runtime_chrome_locks(settings: Settings) -> None:
    """Remove stale singleton locks left by a crashed/killed Chrome."""
    try:
        runtime = settings.resolve_browser_user_data_dir()
    except Exception:
        return
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        try:
            (runtime / name).unlink(missing_ok=True)
        except OSError:
            pass


async def goto_retry(page: Page, url: str, attempts: int = 3) -> None:
    """page.goto with retries for transient navigation aborts (ERR_ABORTED etc.)."""
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            await page.goto(url, wait_until="domcontentloaded", timeout=60_000)
            return
        except Exception as exc:  # noqa: BLE001 - re-raised after retries
            last = exc
            if attempt + 1 >= attempts:
                raise
            logger.warning("goto attempt %s failed (%s); retrying %s", attempt + 1, exc, url)
            await asyncio.sleep(2.0)
    assert last is not None
    raise last


async def start_persistent_browser(settings: Settings) -> tuple[Playwright, BrowserContext]:
    """Launch one persistent stealth context per ``settings``."""
    user_data, firefox_source = prepare_profile_dir(settings)
    browser_name, _ = normalize_browser_name(settings)
    headless = bool(settings.playwright_headless)
    logger.info(
        "Starting stealth browser: browser=%s headless=%s user_data=%s",
        browser_name, headless, user_data,
    )
    pw = await async_playwright().start()
    try:
        launcher = {
            "chromium": pw.chromium,
            "firefox": pw.firefox,
            "webkit": pw.webkit,
        }.get(browser_name, pw.chromium)
        context = await launcher.launch_persistent_context(
            **build_launch_kwargs(settings, user_data, firefox_source_profile=firefox_source)
        )
        if browser_name == "firefox":
            await context.add_init_script(FIREFOX_WEBDRIVER_INIT_SCRIPT)
            for page in context.pages:
                try:
                    await page.evaluate(FIREFOX_WEBDRIVER_INIT_SCRIPT)
                except Exception:
                    pass
        return pw, context
    except Exception:
        try:
            await pw.stop()
        except Exception:
            pass
        raise


async def start_persistent_browser_with_retry(
    settings: Settings,
) -> tuple[Playwright, BrowserContext]:
    """Launch, tolerating transient Chrome startup crashes (lock cleanup + retry)."""
    last_exc: Exception | None = None
    for attempt in range(len(_RETRY_DELAYS_S) + 1):
        try:
            return await start_persistent_browser(settings)
        except Exception as exc:
            last_exc = exc
            if attempt >= len(_RETRY_DELAYS_S):
                break
            logger.warning(
                "Browser launch attempt %s failed (%s); retrying in %.1fs",
                attempt + 1, exc, _RETRY_DELAYS_S[attempt],
            )
            clean_runtime_chrome_locks(settings)
            await asyncio.sleep(_RETRY_DELAYS_S[attempt])
    assert last_exc is not None
    raise last_exc


@asynccontextmanager
async def stealth_context(settings: Settings) -> AsyncIterator[BrowserContext]:
    """Yield a stealth persistent ``BrowserContext``; closes it on exit."""
    pw, context = await start_persistent_browser_with_retry(settings)
    try:
        yield context
    finally:
        try:
            await context.close()
        except Exception:
            logger.debug("stealth context close failed", exc_info=True)
        try:
            await pw.stop()
        except Exception:
            logger.debug("playwright stop failed", exc_info=True)


class SharedBrowserPool:
    """One persistent stealth context, isolated tabs per lease.

    Concurrent callers share cookies/extensions/trust from the single
    Traderie profile while each lease gets its own ``Page`` — no
    SingletonLock collisions or cross-tab interference.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = asyncio.Lock()
        self._pw: Playwright | None = None
        self._context: BrowserContext | None = None
        self._anchor_page: Page | None = None
        self._active_leases = 0

    def _on_context_closed(self, *_args: Any) -> None:
        self._context = None
        self._anchor_page = None

    async def _teardown_locked(self) -> None:
        ctx, pw = self._context, self._pw
        self._context = self._anchor_page = self._pw = None
        if ctx is not None:
            try:
                await ctx.close()
            except Exception:
                logger.debug("SharedBrowserPool context close failed", exc_info=True)
        if pw is not None:
            try:
                await pw.stop()
            except Exception:
                logger.debug("SharedBrowserPool playwright stop failed", exc_info=True)

    async def _ensure_context_locked(self) -> tuple[Playwright, BrowserContext]:
        """Caller must hold ``self._lock`` (it is not reentrant)."""
        if self._context is not None and self._pw is not None:
            try:
                if self._anchor_page is None or self._anchor_page.is_closed():
                    self._anchor_page = await self._context.new_page()
                return self._pw, self._context
            except Exception:
                logger.warning("SharedBrowserPool detected closed context; relaunching", exc_info=True)
        await self._teardown_locked()
        clean_runtime_chrome_locks(self.settings)
        pw, context = await start_persistent_browser_with_retry(self.settings)
        self._pw, self._context = pw, context
        if hasattr(context, "on"):
            try:
                context.on("close", self._on_context_closed)
            except Exception:
                pass
        pages = context.pages
        self._anchor_page = pages[0] if pages else await context.new_page()
        return pw, context

    async def _ensure_context(self) -> tuple[Playwright, BrowserContext]:
        async with self._lock:
            return await self._ensure_context_locked()

    @asynccontextmanager
    async def acquire(self) -> AsyncIterator[Page]:
        """Yield an isolated tab in the shared stealth context."""
        _, context = await self._ensure_context()
        async with self._lock:
            try:
                page = await context.new_page()
            except Exception:
                await self._teardown_locked()
                _, context = await self._ensure_context_locked()
                page = await context.new_page()
            self._active_leases += 1
        try:
            yield page
        finally:
            try:
                if not page.is_closed():
                    await page.close()
            except Exception:
                logger.debug("pooled page close failed", exc_info=True)
            async with self._lock:
                self._active_leases = max(0, self._active_leases - 1)

    async def aclose(self) -> None:
        async with self._lock:
            await self._teardown_locked()
