"""SQLite async persistence layer for ARGON AGENT."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from app.core.paths import ensure_runtime_directories


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def get_db_path() -> Path:
    """Return path to the portable SQLite database file."""
    dirs = ensure_runtime_directories()
    return dirs["data"] / "argon_agent.db"


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    model_used TEXT DEFAULT '',
    mode TEXT DEFAULT 'auto',
    source TEXT DEFAULT 'desktop',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    metadata_json TEXT DEFAULT '{}',
    created_at TEXT NOT NULL,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_memory (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS task_executions (
    id TEXT PRIMARY KEY,
    conversation_id TEXT DEFAULT '',
    source TEXT DEFAULT 'desktop',
    user_instruction TEXT NOT NULL,
    plan_json TEXT DEFAULT '{}',
    status TEXT NOT NULL,
    result_summary TEXT DEFAULT '',
    error_message TEXT DEFAULT '',
    created_at TEXT NOT NULL,
    completed_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS tool_logs (
    id TEXT PRIMARY KEY,
    task_id TEXT DEFAULT '',
    tool_name TEXT NOT NULL,
    arguments_json TEXT DEFAULT '{}',
    permission_status TEXT NOT NULL,
    execution_status TEXT NOT NULL,
    output_summary TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS telegram_logs (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL,
    user_id TEXT DEFAULT '',
    username TEXT DEFAULT '',
    authorized INTEGER NOT NULL,
    message_text TEXT DEFAULT '',
    response_text TEXT DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS telegram_users (
    user_id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL,
    username TEXT DEFAULT '',
    full_name TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    purpose TEXT DEFAULT '',
    role TEXT NOT NULL DEFAULT 'user',
    status TEXT NOT NULL DEFAULT 'pending',
    reg_step TEXT NOT NULL DEFAULT 'none',
    message_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_tasks_created ON task_executions(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tool_logs_created ON tool_logs(created_at DESC);
"""

DEFAULT_APP_SETTINGS: dict[str, Any] = {
    "language": "auto",
    "theme": "dark-argon",
    "ai_mode": "auto",
    "active_local_model": "qwen2.5:3b",
    "active_cloud_model": "gpt-4o-mini",
    "cloud_provider_name": "OpenAI",
    "cloud_api_base_url": "https://api.openai.com/v1",
    "cloud_ai_enabled": False,
    "allow_cloud_file_context": False,
    "memory_enabled": True,
    "auto_title_conversations": True,
    "permissions": {
        "file_read": True,
        "file_write": True,
        "file_delete": "ask",
        "app_launch": True,
        "app_close": "ask",
        "terminal_execute": "ask",
        "python_execute": "ask",
        "web_access": True,
        "git_operations": True,
        "system_modify": "ask",
    },
}


class DatabaseManager:
    """Async SQLite repository for conversations, settings, memory, and audit logs."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or get_db_path()

    async def initialize(self) -> None:
        """Create tables and seed default application settings from .env + defaults."""
        from app.core.config import get_settings

        s = get_settings()
        seeded_defaults = {
            **DEFAULT_APP_SETTINGS,
            "ai_mode": s.ai_mode,
            "active_local_model": s.default_local_model,
            "active_cloud_model": s.default_cloud_model,
            "cloud_provider_name": s.cloud_provider_name,
            "cloud_api_base_url": s.cloud_api_base_url,
            "cloud_ai_enabled": s.cloud_ai_enabled,
            "allow_cloud_file_context": s.allow_cloud_file_context,
        }

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA foreign_keys = ON;")
            await db.executescript(SCHEMA_SQL)
            now = utc_now_iso()
            for key, val in seeded_defaults.items():
                await db.execute(
                    "INSERT OR IGNORE INTO settings (key, value_json, updated_at) VALUES (?, ?, ?)",
                    (key, json.dumps(val, ensure_ascii=False), now),
                )
            await db.commit()

    async def get_all_settings(self) -> dict[str, Any]:
        """Return merged settings from DB."""
        result = dict(DEFAULT_APP_SETTINGS)
        async with aiosqlite.connect(self.db_path) as db:
            async with db.execute("SELECT key, value_json FROM settings") as cursor:
                async for row in cursor:
                    try:
                        result[row[0]] = json.loads(row[1])
                    except json.JSONDecodeError:
                        result[row[0]] = row[1]
        return result

    async def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Persist settings updates into SQLite."""
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            for key, val in updates.items():
                await db.execute(
                    """
                    INSERT INTO settings (key, value_json, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = excluded.updated_at
                    """,
                    (key, json.dumps(val, ensure_ascii=False), now),
                )
            await db.commit()
        return await self.get_all_settings()

    async def _sync_conversation_snapshot(self, conversation_id: str) -> None:
        """Persist a portable server-side JSON snapshot under data/conversations/."""
        conv = await self.get_conversation(conversation_id)
        if not conv:
            return
        msgs = await self.get_messages(conversation_id, limit=500)
        conv_dir = self.db_path.parent / "conversations"
        conv_dir.mkdir(parents=True, exist_ok=True)
        snapshot_path = conv_dir / f"{conversation_id}.json"
        payload = {"conversation": conv, "messages": msgs}
        snapshot_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # Conversations
    async def create_conversation(
        self, title: str = "New Chat", model_used: str = "", mode: str = "auto", source: str = "desktop"
    ) -> dict[str, Any]:
        conv_id = str(uuid.uuid4())
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO conversations (id, title, model_used, mode, source, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (conv_id, title, model_used, mode, source, now, now),
            )
            await db.commit()
        conv = {
            "id": conv_id,
            "title": title,
            "model_used": model_used,
            "mode": mode,
            "source": source,
            "created_at": now,
            "updated_at": now,
        }
        await self._sync_conversation_snapshot(conv_id)
        return conv

    async def list_conversations(self, search: str = "", limit: int = 50) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if search.strip():
                pattern = f"%{search.strip()}%"
                query = """
                    SELECT DISTINCT c.*
                    FROM conversations c
                    LEFT JOIN messages m ON m.conversation_id = c.id
                    WHERE c.title LIKE ? OR m.content LIKE ?
                    ORDER BY c.updated_at DESC
                    LIMIT ?
                """
                params = (pattern, pattern, limit)
            else:
                query = "SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?"
                params = (limit,)
            async with db.execute(query, params) as cursor:
                rows = await cursor.fetchall()
                return [dict(row) for row in rows]

    async def get_conversation(self, conversation_id: str) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ) as cursor:
                row = await cursor.fetchone()
                return dict(row) if row else None

    async def update_conversation_title(
        self, conversation_id: str, title: str, model_used: str | None = None
    ) -> None:
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            if model_used is not None:
                await db.execute(
                    "UPDATE conversations SET title = ?, model_used = ?, updated_at = ? WHERE id = ?",
                    (title, model_used, now, conversation_id),
                )
            else:
                await db.execute(
                    "UPDATE conversations SET title = ?, updated_at = ? WHERE id = ?",
                    (title, now, conversation_id),
                )
            await db.commit()
        await self._sync_conversation_snapshot(conversation_id)

    async def delete_conversation(self, conversation_id: str) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA foreign_keys = ON;")
            cur = await db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
            await db.commit()
            snapshot = self.db_path.parent / "conversations" / f"{conversation_id}.json"
            if snapshot.exists():
                snapshot.unlink()
            return cur.rowcount > 0

    # Messages
    async def add_message(
        self,
        conversation_id: str,
        role: str,
        content: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        msg_id = str(uuid.uuid4())
        now = utc_now_iso()
        meta_json = json.dumps(metadata or {}, ensure_ascii=False)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO messages (id, conversation_id, role, content, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (msg_id, conversation_id, role, content, meta_json, now),
            )
            await db.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
            await db.commit()
        await self._sync_conversation_snapshot(conversation_id)
        return {
            "id": msg_id,
            "conversation_id": conversation_id,
            "role": role,
            "content": content,
            "metadata": metadata or {},
            "created_at": now,
        }

    async def get_messages(self, conversation_id: str, limit: int = 100) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                """
                SELECT * FROM messages
                WHERE conversation_id = ?
                ORDER BY created_at ASC
                LIMIT ?
                """,
                (conversation_id, limit),
            ) as cursor:
                rows = await cursor.fetchall()
                results = []
                for row in rows:
                    item = dict(row)
                    try:
                        item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
                    except json.JSONDecodeError:
                        item["metadata"] = {}
                    results.append(item)
                return results

    # User Memory
    async def list_memories(self) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM user_memory ORDER BY updated_at DESC"
            ) as cursor:
                return [dict(row) for row in await cursor.fetchall()]

    async def upsert_memory(self, category: str, key: str, value: str) -> dict[str, Any]:
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT id FROM user_memory WHERE category = ? AND key = ?", (category, key)
            ) as cur:
                existing = await cur.fetchone()
            if existing:
                mem_id = existing["id"]
                await db.execute(
                    "UPDATE user_memory SET value = ?, updated_at = ? WHERE id = ?",
                    (value, now, mem_id),
                )
            else:
                mem_id = str(uuid.uuid4())
                await db.execute(
                    """
                    INSERT INTO user_memory (id, category, key, value, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (mem_id, category, key, value, now, now),
                )
            await db.commit()
        return {"id": mem_id, "category": category, "key": key, "value": value, "updated_at": now}

    async def delete_memory(self, memory_id: str) -> bool:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute("DELETE FROM user_memory WHERE id = ?", (memory_id,))
            await db.commit()
            return cur.rowcount > 0

    # Task & Tool Audit History
    async def record_task(
        self,
        task_id: str,
        conversation_id: str,
        source: str,
        user_instruction: str,
        plan: dict[str, Any],
        status: str,
        result_summary: str = "",
        error_message: str = "",
    ) -> None:
        now = utc_now_iso()
        completed_at = now if status in ("completed", "failed", "cancelled", "rejected") else ""
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO task_executions (
                    id, conversation_id, source, user_instruction, plan_json,
                    status, result_summary, error_message, created_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    plan_json = excluded.plan_json,
                    status = excluded.status,
                    result_summary = excluded.result_summary,
                    error_message = excluded.error_message,
                    completed_at = excluded.completed_at
                """,
                (
                    task_id,
                    conversation_id,
                    source,
                    user_instruction,
                    json.dumps(plan, ensure_ascii=False),
                    status,
                    result_summary,
                    error_message,
                    now,
                    completed_at,
                ),
            )
            await db.commit()

    async def list_tasks(self, limit: int = 50) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM task_executions ORDER BY created_at DESC LIMIT ?", (limit,)
            ) as cur:
                items = []
                for row in await cur.fetchall():
                    d = dict(row)
                    try:
                        d["plan"] = json.loads(d.pop("plan_json") or "{}")
                    except json.JSONDecodeError:
                        d["plan"] = {}
                    items.append(d)
                return items

    async def record_tool_log(
        self,
        task_id: str,
        tool_name: str,
        arguments: dict[str, Any],
        permission_status: str,
        execution_status: str,
        output_summary: str = "",
    ) -> None:
        log_id = str(uuid.uuid4())
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO tool_logs (
                    id, task_id, tool_name, arguments_json,
                    permission_status, execution_status, output_summary, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    log_id,
                    task_id,
                    tool_name,
                    json.dumps(arguments, ensure_ascii=False),
                    permission_status,
                    execution_status,
                    output_summary[:2000],
                    now,
                ),
            )
            await db.commit()

    async def list_tool_logs(self, limit: int = 100) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM tool_logs ORDER BY created_at DESC LIMIT ?", (limit,)
            ) as cur:
                items = []
                for row in await cur.fetchall():
                    d = dict(row)
                    try:
                        d["arguments"] = json.loads(d.pop("arguments_json") or "{}")
                    except json.JSONDecodeError:
                        d["arguments"] = {}
                    items.append(d)
                return items

    async def record_telegram_log(
        self,
        chat_id: str,
        user_id: str,
        username: str,
        authorized: bool,
        message_text: str,
        response_text: str = "",
    ) -> None:
        log_id = str(uuid.uuid4())
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                INSERT INTO telegram_logs (
                    id, chat_id, user_id, username, authorized, message_text, response_text, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (log_id, str(chat_id), str(user_id), username, 1 if authorized else 0, message_text[:1000], response_text[:2000], now),
            )
            await db.commit()

    async def list_telegram_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM telegram_logs ORDER BY created_at DESC LIMIT ?", (limit,)
            ) as cur:
                return [dict(row) for row in await cur.fetchall()]

    # Telegram Users & Registration
    async def get_telegram_user(self, user_id: str | int) -> dict[str, Any] | None:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                "SELECT * FROM telegram_users WHERE user_id = ?", (str(user_id),)
            ) as cur:
                row = await cur.fetchone()
                return dict(row) if row else None

    async def upsert_telegram_user(
        self,
        user_id: str | int,
        chat_id: str | int,
        username: str = "",
        full_name: str = "",
        phone: str = "",
        purpose: str = "",
        role: str | None = None,
        status: str | None = None,
        reg_step: str | None = None,
    ) -> dict[str, Any]:
        uid = str(user_id)
        cid = str(chat_id)
        now = utc_now_iso()
        existing = await self.get_telegram_user(uid)
        if existing:
            new_username = username or existing["username"]
            new_full_name = full_name or existing["full_name"]
            new_phone = phone or existing["phone"]
            new_purpose = purpose or existing["purpose"]
            new_role = role or existing["role"]
            new_status = status or existing["status"]
            new_step = reg_step if reg_step is not None else existing["reg_step"]
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    UPDATE telegram_users
                    SET chat_id = ?, username = ?, full_name = ?, phone = ?,
                        purpose = ?, role = ?, status = ?, reg_step = ?, updated_at = ?
                    WHERE user_id = ?
                    """,
                    (cid, new_username, new_full_name, new_phone, new_purpose, new_role, new_status, new_step, now, uid),
                )
                await db.commit()
        else:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    """
                    INSERT INTO telegram_users (
                        user_id, chat_id, username, full_name, phone, purpose,
                        role, status, reg_step, message_count, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        uid,
                        cid,
                        username,
                        full_name,
                        phone,
                        purpose,
                        role or "user",
                        status or "pending",
                        reg_step or "none",
                        now,
                        now,
                    ),
                )
                await db.commit()
        return await self.get_telegram_user(uid) or {}

    async def increment_telegram_user_messages(self, user_id: str | int) -> None:
        now = utc_now_iso()
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                "UPDATE telegram_users SET message_count = message_count + 1, updated_at = ? WHERE user_id = ?",
                (now, str(user_id)),
            )
            await db.commit()

    async def list_telegram_users(self, status_filter: str | None = None) -> list[dict[str, Any]]:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            if status_filter:
                cur = await db.execute(
                    "SELECT * FROM telegram_users WHERE status = ? ORDER BY updated_at DESC",
                    (status_filter,),
                )
            else:
                cur = await db.execute("SELECT * FROM telegram_users ORDER BY updated_at DESC")
            rows = await cur.fetchall()
            return [dict(row) for row in rows]
