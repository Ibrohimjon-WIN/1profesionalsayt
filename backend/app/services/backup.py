"""Portable backup and restore service for ARGON AGENT user data."""

from __future__ import annotations

import json
import shutil
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.paths import ensure_runtime_directories
from app.database.db import get_db_path


def create_backup_archive() -> dict[str, Any]:
    """Create a portable zip archive containing SQLite DB and metadata (no secrets)."""
    dirs = ensure_runtime_directories()
    db_path = get_db_path()
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    archive_path = dirs["backups"] / f"argon_backup_{ts}.zip"

    manifest = {
        "app": "ARGON AGENT",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "includes": ["argon_agent.db"],
    }

    with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if db_path.exists():
            zf.write(db_path, arcname="argon_agent.db")
        zf.writestr("manifest.json", json.dumps(manifest, indent=2))

    return {
        "filename": archive_path.name,
        "path": str(archive_path),
        "size_bytes": archive_path.stat().st_size,
        "created_at": manifest["created_at"],
    }


def list_backups() -> list[dict[str, Any]]:
    """List available backup zip files."""
    dirs = ensure_runtime_directories()
    backups = []
    for p in sorted(dirs["backups"].glob("argon_backup_*.zip"), reverse=True):
        backups.append(
            {
                "filename": p.name,
                "path": str(p),
                "size_bytes": p.stat().st_size,
                "modified_at": datetime.fromtimestamp(p.stat().st_mtime, tz=timezone.utc).isoformat(),
            }
        )
    return backups


def restore_backup_archive(archive_bytes: bytes) -> dict[str, Any]:
    """Restore SQLite database from an uploaded backup archive."""
    dirs = ensure_runtime_directories()
    temp_zip = dirs["backups"] / "_restore_temp.zip"
    temp_zip.write_bytes(archive_bytes)
    db_path = get_db_path()

    try:
        with zipfile.ZipFile(temp_zip, "r") as zf:
            names = zf.namelist()
            if "argon_agent.db" not in names:
                raise ValueError("Invalid backup archive: missing argon_agent.db")
            if db_path.exists():
                shutil.copy2(db_path, dirs["backups"] / "pre_restore_argon_agent.db")
            with zf.open("argon_agent.db") as src, open(db_path, "wb") as dst:
                shutil.copyfileobj(src, dst)
    finally:
        if temp_zip.exists():
            temp_zip.unlink()

    return {"restored": True, "db_path": str(db_path)}
