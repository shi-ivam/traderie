"""Locate the user's real Firefox profile and (opt-in) seed it into Traderie.

Traderie keeps its own persistent runtime copy under
``data/browser/firefox-runtime-profile``; seeding runs only when
``BROWSER_SEED_FROM_DAILY_PROFILE=true``.

Daily Firefox can stay open. The agent always runs against a fresh copy under
``data/browser/firefox-runtime-profile`` so the live profile is never locked.
"""

from __future__ import annotations

import configparser
import logging
import os
import shutil
import sqlite3
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

# Standard places Firefox stores profiles on Linux (native, snap, flatpak).
_PROFILE_ROOT_CANDIDATES = (
    Path.home() / ".mozilla" / "firefox",
    Path.home() / "snap" / "firefox" / "common" / ".mozilla" / "firefox",
    Path.home() / ".var" / "app" / "org.mozilla.firefox" / ".mozilla" / "firefox",
)

# Never copy lock files (and never open them). Source may be locked while
# the user keeps Firefox open — that is expected.
# Also skip compatibility.ini and storage.sqlite/serviceworker.txt: daily
# Firefox (e.g. snap 158.x) is newer than Playwright's bundled Firefox (151.x).
# Copying compatibility.ini triggers the "Create New Profile" popup, and copying
# QuotaManager/storage files from a newer Firefox version breaks IndexedDB/localStorage
# in Playwright's Firefox (e.g. Wellfound Next.js client exceptions).
_SKIP_NAMES = frozenset(
    {
        "lock",
        ".parentlock",
        "parent.lock",
        "compatibility.ini",
        "storage.sqlite",
        "storage.sqlite-wal",
        "storage.sqlite-shm",
        "serviceworker.txt",
    }
)

# Large / non-essential or version-coupled dirs. Playwright's Firefox maintains
# its own compatible storage/ dir persistently across runs so CAPTCHA trust and
# site state accumulate over time.
_SKIP_DIR_NAMES = frozenset(
    {
        "storage",
        "cache2",
        "startupCache",
        "thumbnails",
        "offlineCache",
        "shader-cache",
        "safebrowsing",
        "datareporting",
        "crashes",
        "minidumps",
        "jumpListCache",
        "session-store-backups",  # avoid restoring weird multi-window sessions
    }
)

_PERSISTENT_MARKER = ".traderie_persistent_v2"


def firefox_profile_roots() -> list[Path]:
    return [p for p in _PROFILE_ROOT_CANDIDATES if p.is_dir()]


def _parse_profiles_ini(ini_path: Path) -> list[dict[str, str]]:
    parser = configparser.ConfigParser()
    parser.read(ini_path)
    profiles: list[dict[str, str]] = []
    for section in parser.sections():
        if not section.lower().startswith("profile"):
            continue
        profiles.append({k: v for k, v in parser.items(section)})
    return profiles


def discover_firefox_profiles() -> list[Path]:
    """Return existing Firefox profile directories (default first when known)."""
    found: list[Path] = []
    defaults: list[Path] = []

    for root in firefox_profile_roots():
        ini = root / "profiles.ini"
        if not ini.is_file():
            for child in sorted(root.iterdir()):
                if child.is_dir() and (child / "prefs.js").is_file():
                    found.append(child)
            continue

        for prof in _parse_profiles_ini(ini):
            rel = prof.get("path") or prof.get("Path")
            if not rel:
                continue
            is_relative = (prof.get("isrelative") or prof.get("IsRelative") or "1") == "1"
            path = (root / rel) if is_relative else Path(rel)
            if not path.is_dir():
                continue
            is_default = (prof.get("default") or prof.get("Default") or "0") == "1"
            if is_default:
                defaults.append(path)
            else:
                found.append(path)

    ordered = defaults + found
    seen: set[Path] = set()
    unique: list[Path] = []
    for p in ordered:
        rp = p.resolve()
        if rp not in seen:
            seen.add(rp)
            unique.append(rp)
    return unique


def discover_default_firefox_profile() -> Path | None:
    profiles = discover_firefox_profiles()
    return profiles[0] if profiles else None


def profile_lock_reason(profile: Path) -> str | None:
    """If the live profile looks locked by running Firefox, return a note (not fatal)."""
    profile = profile.expanduser().resolve()
    lock = profile / "lock"
    parent = profile / ".parentlock"
    if lock.exists() or parent.exists():
        target = ""
        try:
            if lock.is_symlink():
                target = f" → {os.readlink(lock)}"
        except OSError:
            pass
        return f"source profile in use by Firefox (ok — we copy it){target}"
    return None


def resolve_firefox_source_profile(explicit: Path | str | None) -> Path:
    """Resolve the **source** Firefox profile (daily browsing profile)."""
    if explicit is not None and str(explicit).strip():
        path = Path(str(explicit)).expanduser().resolve()
        if not path.is_dir():
            raise FileNotFoundError(
                f"PLAYWRIGHT_USER_DATA_DIR is not a directory: {path}"
            )
        return path

    found = discover_default_firefox_profile()
    if found is None:
        roots = ", ".join(str(r) for r in _PROFILE_ROOT_CANDIDATES)
        raise FileNotFoundError(
            "No Firefox profile found. Install/use Firefox once, or set "
            f"PLAYWRIGHT_USER_DATA_DIR to your profile path. Searched: {roots}"
        )
    return found


# Back-compat alias
resolve_firefox_user_data_dir = resolve_firefox_source_profile


@dataclass
class ProfileCopyResult:
    source: Path
    dest: Path
    files_copied: int = 0
    files_skipped: int = 0
    errors: list[str] = field(default_factory=list)
    elapsed_s: float = 0.0
    source_locked: bool = False


def _checkpoint_sqlite(db_path: Path) -> None:
    if not db_path.is_file():
        return
    try:
        with sqlite3.connect(str(db_path), timeout=2.0) as conn:
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    except sqlite3.Error:
        pass


def _copy_sqlite_triplet(source_dir: Path, dest_dir: Path, db_name: str) -> bool:
    src_db = source_dir / db_name
    if not src_db.is_file():
        return False
    copied = False
    for suffix in ("", "-wal", "-shm"):
        s_part = source_dir / f"{db_name}{suffix}"
        d_part = dest_dir / f"{db_name}{suffix}"
        if s_part.is_file():
            try:
                shutil.copy2(s_part, d_part, follow_symlinks=False)
                copied = True
            except OSError:
                pass
    _checkpoint_sqlite(dest_dir / db_name)
    return copied


def merge_firefox_cookies_db(src_db: Path, dst_db: Path) -> int:
    """Upsert cookies from ``src_db`` into ``dst_db`` keeping newer ``lastAccessed``.

    Preserves CAPTCHA trust cookies and logins earned inside ``dst_db`` while
    importing newly added/updated cookies from ``src_db``.
    """
    if not src_db.is_file():
        return 0
    if not dst_db.is_file():
        shutil.copy2(src_db, dst_db)
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        snap_src = Path(tmp) / "src_cookies.sqlite"
        for suffix in ("", "-wal", "-shm"):
            p = src_db.parent / f"{src_db.name}{suffix}"
            if p.is_file():
                try:
                    shutil.copy2(p, Path(tmp) / f"src_cookies.sqlite{suffix}")
                except OSError:
                    pass
        _checkpoint_sqlite(snap_src)
        _checkpoint_sqlite(dst_db)

        try:
            sconn = sqlite3.connect(str(snap_src), timeout=2.0)
            dconn = sqlite3.connect(str(dst_db), timeout=2.0)
        except sqlite3.Error:
            return 0

        try:
            scols = [
                r[1]
                for r in sconn.execute("PRAGMA table_info(moz_cookies)").fetchall()
                if r[1] != "id"
            ]
            dcols = {
                r[1]
                for r in dconn.execute("PRAGMA table_info(moz_cookies)").fetchall()
                if r[1] != "id"
            }
            cols = [c for c in scols if c in dcols]
            if not cols or not {"name", "host", "path", "originAttributes"}.issubset(cols):
                return 0

            rows = sconn.execute(f"SELECT {', '.join(cols)} FROM moz_cookies").fetchall()
            if not rows:
                return 0

            col_list = ", ".join(cols)
            placeholders = ", ".join("?" for _ in cols)
            update_cols = [
                c for c in cols if c not in ("name", "host", "path", "originAttributes")
            ]
            set_clause = ", ".join(f"{c} = excluded.{c}" for c in update_cols)
            where_clause = (
                "COALESCE(excluded.lastAccessed, 0) > COALESCE(moz_cookies.lastAccessed, 0)"
                if "lastAccessed" in cols
                else "1=1"
            )
            sql = (
                f"INSERT INTO moz_cookies ({col_list}) VALUES ({placeholders}) "
                f"ON CONFLICT(name, host, path, originAttributes) DO UPDATE SET {set_clause} "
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
            logger.debug("merge_firefox_cookies_db skipped (%s)", exc)
            return 0
        finally:
            sconn.close()
            dconn.close()


def copy_firefox_profile(
    source: Path,
    dest: Path,
    *,
    include_cache: bool = False,
    force_reset: bool = False,
) -> ProfileCopyResult:
    """
    Sync a Firefox profile into a persistent runtime directory ``dest``.

    - First launch (or ``force_reset=True``): copies the base profile from
      ``source`` (skipping locks, ``compatibility.ini``, and version-coupled
      ``storage/``) and checkpoints ``cookies.sqlite`` WAL.
    - Subsequent launches: keeps ``dest`` persistent (so Playwright Firefox's
      ``storage/``, localStorage, IndexedDB, and CAPTCHA trust cookies such as
      ``cf_clearance`` / reCAPTCHA / hCaptcha accumulate over time) while
      merging newer cookies from ``source`` into ``dest/cookies.sqlite``.
    """
    source = source.expanduser().resolve()
    dest = dest.expanduser().resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"Firefox source profile not found: {source}")
    if source == dest:
        raise ValueError("source and dest profile paths must differ")

    skip_dirs = set(_SKIP_DIR_NAMES)
    if include_cache:
        skip_dirs -= {"cache2", "startupCache", "thumbnails", "offlineCache", "shader-cache"}

    t0 = time.perf_counter()
    result = ProfileCopyResult(
        source=source,
        dest=dest,
        source_locked=profile_lock_reason(source) is not None,
    )

    is_initialized = (
        not force_reset
        and (dest / _PERSISTENT_MARKER).is_file()
        and ((dest / "prefs.js").is_file() or (dest / "cookies.sqlite").is_file())
    )

    if is_initialized:
        # Clean stale lock files only; preserve dest storage & CAPTCHA trust.
        for lock_name in ("lock", ".parentlock", "parent.lock"):
            (dest / lock_name).unlink(missing_ok=True)
        merged = merge_firefox_cookies_db(
            source / "cookies.sqlite",
            dest / "cookies.sqlite",
        )
        if merged:
            result.files_copied += 1
        # Copy missing identity/cert/permission files without clobbering runtime state.
        for extra in ("cert9.db", "key4.db", "logins.json", "containers.json", "permissions.sqlite"):
            if (source / extra).is_file() and not (dest / extra).exists():
                if extra.endswith(".sqlite"):
                    if _copy_sqlite_triplet(source, dest, extra):
                        result.files_copied += 1
                else:
                    try:
                        shutil.copy2(source / extra, dest / extra)
                        result.files_copied += 1
                    except OSError as exc:
                        result.errors.append(f"{extra}: {exc}")
        result.elapsed_s = time.perf_counter() - t0
        logger.info(
            "Synced persistent Firefox profile %s → %s (merged_cookies=%s, %.2fs, source_locked=%s)",
            source,
            dest,
            merged,
            result.elapsed_s,
            result.source_locked,
        )
        return result

    # Preserve any newer runtime cookies when upgrading an existing non-marker profile.
    saved_cookies_dir: tempfile.TemporaryDirectory[str] | None = None
    saved_cookies_path: Path | None = None
    if (dest / "cookies.sqlite").is_file():
        saved_cookies_dir = tempfile.TemporaryDirectory()
        saved_cookies_path = Path(saved_cookies_dir.name) / "cookies.sqlite"
        _copy_sqlite_triplet(dest, Path(saved_cookies_dir.name), "cookies.sqlite")

    try:
        if dest.exists():
            shutil.rmtree(dest, ignore_errors=True)
        dest.mkdir(parents=True, exist_ok=True)

        for root, dirs, files in os.walk(source, followlinks=False):
            root_path = Path(root)
            rel = root_path.relative_to(source)

            # Prune skipped directories in-place
            dirs[:] = sorted(
                d
                for d in dirs
                if d not in _SKIP_NAMES and d not in skip_dirs and not d.startswith("Cache")
            )

            target_dir = dest / rel
            try:
                target_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                result.errors.append(f"mkdir {target_dir}: {exc}")
                dirs.clear()
                continue

            for name in files:
                if name in _SKIP_NAMES:
                    result.files_skipped += 1
                    continue
                src_file = root_path / name
                dst_file = target_dir / name
                try:
                    if src_file.is_symlink():
                        try:
                            shutil.copy2(src_file, dst_file, follow_symlinks=True)
                        except OSError:
                            link = os.readlink(src_file)
                            if dst_file.exists() or dst_file.is_symlink():
                                dst_file.unlink(missing_ok=True)
                            os.symlink(link, dst_file)
                    else:
                        shutil.copy2(src_file, dst_file, follow_symlinks=False)
                    result.files_copied += 1
                except OSError as exc:
                    result.files_skipped += 1
                    result.errors.append(f"{src_file.name}: {exc}")

        for db_name in ("cookies.sqlite", "webappsstore.sqlite", "permissions.sqlite"):
            _copy_sqlite_triplet(source, dest, db_name)

        if saved_cookies_path is not None and saved_cookies_path.is_file():
            merge_firefox_cookies_db(saved_cookies_path, dest / "cookies.sqlite")

        (dest / _PERSISTENT_MARKER).write_text("1\n", encoding="utf-8")
    finally:
        if saved_cookies_dir is not None:
            saved_cookies_dir.cleanup()

    result.elapsed_s = time.perf_counter() - t0
    logger.info(
        "Copied Firefox profile %s → %s (%s files, %s skipped, %.1fs, source_locked=%s, errors=%s)",
        source,
        dest,
        result.files_copied,
        result.files_skipped,
        result.elapsed_s,
        result.source_locked,
        len(result.errors),
    )
    if result.errors:
        for err in result.errors[:8]:
            logger.warning("profile copy issue: %s", err)
        if len(result.errors) > 8:
            logger.warning("profile copy: %s more issues…", len(result.errors) - 8)

    # Sanity: prefs or cookies should usually exist
    if not (dest / "prefs.js").exists() and not (dest / "cookies.sqlite").exists():
        raise RuntimeError(
            f"Firefox profile copy looks empty/unusable at {dest} "
            f"(copied={result.files_copied}, errors={len(result.errors)}). "
            f"Source: {source}"
        )
    return result


def prepare_firefox_runtime_profile(
    *,
    source: Path | str | None,
    runtime_dir: Path,
    include_cache: bool = False,
) -> ProfileCopyResult:
    """Resolve source profile and copy into runtime_dir for Playwright."""
    src = resolve_firefox_source_profile(source)
    return copy_firefox_profile(src, runtime_dir, include_cache=include_cache)
