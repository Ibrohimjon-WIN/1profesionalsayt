"""Portable path resolution for ARGON AGENT."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def get_project_root() -> Path:
    """Resolve the portable project root directory dynamically."""
    env_root = os.environ.get("ARGON_ROOT_DIR")
    if env_root:
        return Path(env_root).expanduser().resolve()

    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent

    # backend/app/core/paths.py -> parents[3] is project root
    return Path(__file__).resolve().parents[3]


def get_data_dir() -> Path:
    """Resolve the data directory (SQLite, logs, backups, conversations)."""
    root = get_project_root()
    env_data = os.environ.get("ARGON_DATA_DIR", "").strip()
    if env_data:
        p = Path(env_data).expanduser()
        if not p.is_absolute():
            p = (root / p).resolve()
        return p
    return (root / "data").resolve()


def get_env_file_path() -> Path:
    """Return the active .env path, preferring writable data dir when packaged, else root .env."""
    root = get_project_root()
    root_env = root / ".env"
    config_env = root / "config" / ".env"
    data_env = get_data_dir() / ".env"
    if os.environ.get("ARGON_DATA_DIR") and (data_env.exists() or not root_env.exists()):
        return data_env
    if root_env.exists():
        return root_env
    if config_env.exists():
        return config_env
    return data_env if os.environ.get("ARGON_DATA_DIR") else root_env


def ensure_runtime_directories() -> dict[str, Path]:
    """Ensure required data subdirectories exist and return their paths."""
    data_dir = get_data_dir()
    dirs = {
        "root": get_project_root(),
        "data": data_dir,
        "logs": data_dir / "logs",
        "conversations": data_dir / "conversations",
        "backups": data_dir / "backups",
        "uploads": data_dir / "uploads",
    }
    for path in dirs.values():
        path.mkdir(parents=True, exist_ok=True)
    return dirs
