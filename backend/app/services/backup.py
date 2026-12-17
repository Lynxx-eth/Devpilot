"""SQLite backups, kept beside the database so they live on the same persistent disk."""
import sqlite3
from datetime import datetime
from pathlib import Path

from ..config import BACKEND_DIR, get_settings
from ..models import now

KEEP_AUTOMATIC = 14


class BackupUnsupported(Exception):
    pass


def backup_dir() -> Path:
    url = get_settings().database_url
    if url.startswith("sqlite:///"):
        return Path(url.removeprefix("sqlite:///")).parent / "backups"
    return BACKEND_DIR / "data" / "backups"


def make_backup(prefix: str = "devpilot") -> dict:
    from ..db import engine

    if not get_settings().database_url.startswith("sqlite:///"):
        raise BackupUnsupported("Backups from the app work for SQLite. Use your database host's backups (pg_dump) "
                                "for PostgreSQL")
    folder = backup_dir()
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{prefix}-{now().strftime('%Y%m%d-%H%M%S')}.db"
    raw = engine.raw_connection()
    try:
        dest = sqlite3.connect(target)
        raw.driver_connection.backup(dest)
        dest.close()
    finally:
        raw.close()
    return {"file": target.name, "kb": round(target.stat().st_size / 1024)}


def prune_automatic() -> None:
    files = sorted(backup_dir().glob("auto-*.db"), reverse=True)
    for f in files[KEEP_AUTOMATIC:]:
        f.unlink(missing_ok=True)


def list_backups() -> list[dict]:
    folder = backup_dir()
    if not folder.exists():
        return []
    files = sorted(folder.glob("*.db"), key=lambda f: f.stat().st_mtime, reverse=True)[:30]
    return [{"file": f.name, "kb": round(f.stat().st_size / 1024),
             "created": datetime.fromtimestamp(f.stat().st_mtime).isoformat()} for f in files]
