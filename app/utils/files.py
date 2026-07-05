from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from app.config import settings

log = logging.getLogger(__name__)


def unique_export_path(prefix: str, ext: str, subdir: str | None = None) -> Path:
    """Return a collision-safe path inside EXPORT_DIR.

    File names include microseconds and a short uuid, so two users generating
    feeds/backups in the same second cannot overwrite each other.
    """
    ext = ext if ext.startswith(".") else f".{ext}"
    base = settings.export_dir / subdir if subdir else settings.export_dir
    base.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    return base / f"{prefix}_{stamp}_{uuid4().hex[:8]}{ext}"


async def safe_unlink(path: str | Path | None) -> None:
    if not path:
        return
    try:
        Path(path).unlink(missing_ok=True)
    except Exception:
        pass


async def cleanup_exports_once(max_age_days: int | None = None) -> int:
    """Delete old generated files from EXPORT_DIR.

    We do not remove the SQLite database. Generated documents are safe to clean;
    Telegram already stores sent files on its side.
    """
    days = int(max_age_days if max_age_days is not None else settings.export_cleanup_days)
    if days <= 0:
        return 0
    root = settings.export_dir
    if not root.exists():
        return 0
    cutoff = datetime.now() - timedelta(days=days)
    deleted = 0
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if p.name == settings.db_path.name or p.suffix.lower() in {".db", ".sqlite", ".sqlite3"}:
            continue
        try:
            mtime = datetime.fromtimestamp(p.stat().st_mtime)
            if mtime < cutoff:
                p.unlink(missing_ok=True)
                deleted += 1
        except Exception as e:
            log.debug("Failed to cleanup %s: %s", p, e)
    return deleted


async def exports_cleanup_loop() -> None:
    while True:
        try:
            await cleanup_exports_once()
        except Exception as e:
            log.warning("exports cleanup failed: %s", e)
        await asyncio.sleep(3600)


def public_export_filename(kind: str, ext: str | None = None) -> str:
    """Human-friendly file name for Telegram users.

    Generated files keep UUIDs on disk to avoid collisions, but users should see
    clean names like kaspi_feed_2026-06-04.xml.
    """
    from datetime import date

    name_map = {
        "kaspi": "kaspi_feed",
        "yandex": "yandex_feed",
        "universal": "universal_feed",
        "google": "google_merchant",
        "meta": "meta_catalog",
        "csv": "products",
        "excel": "products",
        "validation": "catalog_check",
        "backup": "backup",
        "db": "database_backup",
        "zip": "full_backup",
    }
    base = name_map.get(str(kind or "").lower(), str(kind or "feed").lower())
    ext = ext or ".xml"
    ext = ext if str(ext).startswith(".") else f".{ext}"
    return f"{base}_{date.today().isoformat()}{ext}"
