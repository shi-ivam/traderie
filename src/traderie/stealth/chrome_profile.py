"""Locate the user's Chrome/Chromium profile and sync it to a persistent runtime dir.

Daily Google Chrome can stay open without lock conflicts. The agent launches
against ``data/browser/chromium-profile``, preserving runtime state/trust while
incrementally merging newer cookies from the daily Chrome profile.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

from traderie.stealth.firefox_profile import ProfileCopyResult, _checkpoint_sqlite

logger = logging.getLogger(__name__)

# Standard Chrome / Chromium user-data-dir roots.
_CHROME_ROOT_CANDIDATES = (
    Path.home() / ".config" / "google-chrome",
    Path.home() / ".config" / "chromium",
    Path.home() / "snap" / "chromium" / "common" / "chromium",
    Path.home() / ".var" / "app" / "com.google.Chrome" / "config" / "google-chrome",
    Path.home() / "Library" / "Application Support" / "Google" / "Chrome",
    Path.home() / "Library" / "Application Support" / "Chromium",
)

# Never copy process singleton locks or live Chrome tab session restore files.
_SKIP_FILE_NAMES = frozenset(
    {
        "SingletonLock",
        "SingletonCookie",
        "SingletonSocket",
        "RunningChromeVersion",
        "LOCK",
        "Current Tabs",
        "Current Session",
        "Last Tabs",
        "Last Session",
    }
)

_SKIP_DIR_NAMES = frozenset(
    {
        "Cache",
        "Code Cache",
        "GPUCache",
        "DawnGraphiteCache",
        "DawnWebGPUCache",
        "GrShaderCache",
        "ShaderCache",
        "CacheStorage",
        "ScriptCache",
        "Service Worker",
        "Sessions",
        "Crash Reports",
        "Safe Browsing",
        "WasmTtsEngine",
        "WidevineCdm",
        "extensions_crx_cache",
        "component_crx_cache",
        "BrowserMetrics",
        "OptimizationGuidePredictionModels",
    }
)

_PERSISTENT_MARKER = ".traderie_chrome_persistent_v1"
_DEFAULT_CONFLICT_COLS = (
    "host_key",
    "top_frame_site_key",
    "has_cross_site_ancestor",
    "name",
    "path",
    "source_scheme",
    "source_port",
)


def _has_chrome_profile_data(candidate: Path) -> bool:
    return (
        candidate.is_dir()
        and (
            (candidate / "Default" / "Cookies").is_file()
            or (candidate / "Local State").is_file()
            or (candidate / "Cookies").is_file()
        )
    )


def discover_chrome_user_data_dirs() -> list[Path]:
    """Return existing Chrome/Chromium user-data directories on this machine."""
    found: list[Path] = []
    seen: set[Path] = set()
    for root in _CHROME_ROOT_CANDIDATES:
        if not _has_chrome_profile_data(root):
            continue
        rp = root.resolve()
        if rp not in seen:
            seen.add(rp)
            found.append(rp)
    return found


def discover_default_chrome_user_data_dir() -> Path | None:
    """Return the preferred default Chrome/Chromium user-data dir, if found."""
    dirs = discover_chrome_user_data_dirs()
    return dirs[0] if dirs else None


def chrome_lock_reason(user_data_dir: Path) -> str | None:
    """If the source Chrome profile looks locked by running Chrome, describe why."""
    root = user_data_dir.expanduser().resolve()
    lock = root / "SingletonLock"
    if lock.exists() or lock.is_symlink():
        target = ""
        try:
            if lock.is_symlink():
                target = f" → {os.readlink(lock)}"
        except OSError:
            pass
        return f"source profile in use by Chrome (ok — we copy/merge cookies){target}"
    return None


def resolve_chrome_source_dir(explicit: Path | str | None) -> tuple[Path, str]:
    """Resolve ``(user_data_dir, profile_subdir)`` for the daily Chrome source."""
    if explicit is not None and str(explicit).strip():
        path = Path(str(explicit)).expanduser().resolve()
        if not path.is_dir():
            raise FileNotFoundError(
                f"PLAYWRIGHT_USER_DATA_DIR is not a directory: {path}"
            )
        # Allow passing ~/.config/google-chrome/Default directly as well as root.
        if (
            not (path / "Default").is_dir()
            and ((path / "Cookies").is_file() or (path / "Preferences").is_file())
            and (path.parent / "Local State").is_file()
        ):
            return path.parent, path.name
        return path, "Default"

    found = discover_default_chrome_user_data_dir()
    if found is None:
        roots = ", ".join(str(r) for r in _CHROME_ROOT_CANDIDATES)
        raise FileNotFoundError(
            "No Chrome profile found. Open Google Chrome once, or set "
            f"PLAYWRIGHT_USER_DATA_DIR to your Chrome user-data path. Searched: {roots}"
        )
    return found, "Default"


def _copy_chrome_sqlite(src_db: Path, dst_db: Path) -> bool:
    if not src_db.is_file():
        return False
    dst_db.parent.mkdir(parents=True, exist_ok=True)
    copied = False
    for suffix in ("", "-wal", "-shm", "-journal"):
        s_part = Path(f"{src_db}{suffix}")
        d_part = Path(f"{dst_db}{suffix}")
        if s_part.is_file():
            try:
                shutil.copy2(s_part, d_part, follow_symlinks=False)
                copied = True
            except OSError:
                pass
    _checkpoint_sqlite(dst_db)
    return copied


def _sync_local_state_crypt(src_root: Path, dst_root: Path) -> None:
    """Ensure ``dst_root/Local State`` keeps ``os_crypt`` metadata from source Chrome."""
    src_ls = src_root / "Local State"
    dst_ls = dst_root / "Local State"
    if not src_ls.is_file():
        return
    if not dst_ls.is_file():
        try:
            shutil.copy2(src_ls, dst_ls)
        except OSError:
            pass
        return
    try:
        sdata = json.loads(src_ls.read_text(encoding="utf-8"))
        ddata = json.loads(dst_ls.read_text(encoding="utf-8"))
        if sdata.get("os_crypt") and not ddata.get("os_crypt"):
            ddata["os_crypt"] = sdata["os_crypt"]
            dst_ls.write_text(json.dumps(ddata), encoding="utf-8")
    except (OSError, ValueError):
        pass


def _cookies_conflict_columns(conn: sqlite3.Connection, cols: list[str]) -> list[str]:
    try:
        indexes = conn.execute("PRAGMA index_list(cookies)").fetchall()
        for idx in indexes:
            # Row layout: (seq, name, unique, origin, partial)
            if len(idx) >= 3 and idx[2]:
                idx_name = str(idx[1])
                info = conn.execute(f'PRAGMA index_info("{idx_name}")').fetchall()
                idx_cols = [str(r[2]) for r in info if len(r) >= 3 and r[2] is not None]
                if idx_cols and set(idx_cols).issubset(cols):
                    return idx_cols
    except sqlite3.Error:
        pass
    return [c for c in _DEFAULT_CONFLICT_COLS if c in cols]


def merge_chrome_cookies_db(src_db: Path, dst_db: Path) -> int:
    """Upsert Chrome cookies from ``src_db`` into ``dst_db`` keeping newer entries."""
    if not src_db.is_file():
        return 0
    if not dst_db.is_file():
        return 1 if _copy_chrome_sqlite(src_db, dst_db) else 0

    with tempfile.TemporaryDirectory() as tmp:
        snap_src = Path(tmp) / "Cookies"
        _copy_chrome_sqlite(src_db, snap_src)
        _checkpoint_sqlite(dst_db)

        try:
            sconn = sqlite3.connect(str(snap_src), timeout=2.0)
            dconn = sqlite3.connect(str(dst_db), timeout=2.0)
        except sqlite3.Error:
            return 0

        try:
            scols = [r[1] for r in sconn.execute("PRAGMA table_info(cookies)").fetchall()]
            dcols = {r[1] for r in dconn.execute("PRAGMA table_info(cookies)").fetchall()}
            cols = [c for c in scols if c in dcols]
            conflict_cols = _cookies_conflict_columns(dconn, cols)
            if not cols or not conflict_cols:
                return 0

            rows = sconn.execute(f"SELECT {', '.join(cols)} FROM cookies").fetchall()
            if not rows:
                return 0

            col_list = ", ".join(cols)
            placeholders = ", ".join("?" for _ in cols)
            conflict_list = ", ".join(conflict_cols)
            update_cols = [c for c in cols if c not in conflict_cols]
            set_clause = ", ".join(f"{c} = excluded.{c}" for c in update_cols)

            if "last_update_utc" in cols and "last_access_utc" in cols:
                where_clause = (
                    "COALESCE(excluded.last_update_utc, excluded.last_access_utc, 0) "
                    "> COALESCE(cookies.last_update_utc, cookies.last_access_utc, 0)"
                )
            elif "last_access_utc" in cols:
                where_clause = (
                    "COALESCE(excluded.last_access_utc, 0) > COALESCE(cookies.last_access_utc, 0)"
                )
            else:
                where_clause = "1=1"

            sql = (
                f"INSERT INTO cookies ({col_list}) VALUES ({placeholders}) "
                f"ON CONFLICT({conflict_list}) DO UPDATE SET {set_clause} "
                f"WHERE {where_clause}"
            )
            with dconn:
                dconn.executemany(sql, rows)
            try:
                dconn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
            return len(rows)
        except sqlite3.Error as exc:
            logger.debug("merge_chrome_cookies_db skipped (%s)", exc)
            return 0
        finally:
            sconn.close()
            dconn.close()


def _clean_chrome_locks(dest: Path) -> None:
    for lock_name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        (dest / lock_name).unlink(missing_ok=True)
    for sub in (dest, dest / "Default"):
        (sub / "LOCK").unlink(missing_ok=True)


def copy_chrome_profile(
    source: Path,
    dest: Path,
    *,
    profile_name: str = "Default",
    include_cache: bool = False,
    force_reset: bool = False,
) -> ProfileCopyResult:
    """Sync a Chrome profile into persistent runtime dir ``dest``.

    - First launch / upgrade: copies essential Chrome profile state from
      ``source`` (``Local State``, cookies, storage, preferences — skipping locks,
      ``Sessions``, and caches) while preserving any newer runtime cookies already
      in ``dest``.
    - Subsequent launches: keeps ``dest`` persistent and merges newer cookies
      from ``source/<profile_name>/Cookies`` into ``dest/Default/Cookies``.
    """
    source = source.expanduser().resolve()
    dest = dest.expanduser().resolve()
    src_prof = source / profile_name
    dst_prof = dest / "Default"
    if not src_prof.is_dir():
        raise FileNotFoundError(f"Chrome source profile not found: {src_prof}")
    if source == dest:
        raise ValueError("source and dest profile paths must differ")

    skip_dirs = set(_SKIP_DIR_NAMES)
    if include_cache:
        skip_dirs -= {"Cache", "Code Cache", "GPUCache"}

    t0 = time.perf_counter()
    result = ProfileCopyResult(
        source=source,
        dest=dest,
        source_locked=chrome_lock_reason(source) is not None,
    )

    is_initialized = (
        not force_reset
        and (dest / _PERSISTENT_MARKER).is_file()
        and (dst_prof / "Cookies").is_file()
    )
    if is_initialized:
        _clean_chrome_locks(dest)
        _sync_local_state_crypt(source, dest)
        merged = merge_chrome_cookies_db(src_prof / "Cookies", dst_prof / "Cookies")
        if merged:
            result.files_copied += 1
        result.elapsed_s = time.perf_counter() - t0
        logger.info(
            "Synced persistent Chrome profile %s → %s (merged_cookies=%s, %.2fs, source_locked=%s)",
            source,
            dest,
            merged,
            result.elapsed_s,
            result.source_locked,
        )
        return result

    # Preserve existing runtime cookies (e.g. sessions created in runtime dir) on upgrade.
    saved_cookies_dir: tempfile.TemporaryDirectory[str] | None = None
    saved_cookies_path: Path | None = None
    if (dst_prof / "Cookies").is_file():
        saved_cookies_dir = tempfile.TemporaryDirectory()
        saved_cookies_path = Path(saved_cookies_dir.name) / "Cookies"
        _copy_chrome_sqlite(dst_prof / "Cookies", saved_cookies_path)

    try:
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True, exist_ok=True)
        _clean_chrome_locks(dest)

        for root_file in ("Local State", "First Run", "Last Version", "Variations"):
            s_root_file = source / root_file
            if s_root_file.is_file():
                try:
                    shutil.copy2(s_root_file, dest / root_file)
                    result.files_copied += 1
                except OSError as exc:
                    result.errors.append(f"{root_file}: {exc}")

        dst_prof.mkdir(parents=True, exist_ok=True)
        for root, dirs, files in os.walk(src_prof, followlinks=False):
            root_path = Path(root)
            rel = root_path.relative_to(src_prof)
            dirs[:] = sorted(
                d
                for d in dirs
                if d not in _SKIP_FILE_NAMES and d not in skip_dirs and "Cache" not in d
            )
            target_dir = dst_prof / rel
            try:
                target_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                result.errors.append(f"mkdir {target_dir}: {exc}")
                dirs.clear()
                continue

            for name in files:
                if name in _SKIP_FILE_NAMES or name.endswith(".tmp"):
                    result.files_skipped += 1
                    continue
                src_file = root_path / name
                dst_file = target_dir / name
                try:
                    shutil.copy2(src_file, dst_file, follow_symlinks=True)
                    result.files_copied += 1
                except OSError as exc:
                    result.files_skipped += 1
                    result.errors.append(f"{src_file.name}: {exc}")

        _copy_chrome_sqlite(src_prof / "Cookies", dst_prof / "Cookies")
        if saved_cookies_path is not None and saved_cookies_path.is_file():
            merge_chrome_cookies_db(saved_cookies_path, dst_prof / "Cookies")

        (dest / _PERSISTENT_MARKER).write_text("1\n", encoding="utf-8")
    finally:
        if saved_cookies_dir is not None:
            saved_cookies_dir.cleanup()

    result.elapsed_s = time.perf_counter() - t0
    logger.info(
        "Copied Chrome profile %s → %s (%s files, %s skipped, %.1fs, source_locked=%s, errors=%s)",
        source,
        dest,
        result.files_copied,
        result.files_skipped,
        result.elapsed_s,
        result.source_locked,
        len(result.errors),
    )
    return result


def prepare_chrome_runtime_profile(
    *,
    source: Path | str | None,
    runtime_dir: Path,
    include_cache: bool = False,
) -> ProfileCopyResult:
    """Resolve daily Chrome source profile and sync into ``runtime_dir``."""
    src_root, profile_name = resolve_chrome_source_dir(source)
    return copy_chrome_profile(
        src_root,
        runtime_dir,
        profile_name=profile_name,
        include_cache=include_cache,
    )
