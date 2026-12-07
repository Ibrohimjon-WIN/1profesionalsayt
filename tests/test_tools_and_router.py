"""Tests for tools execution, AI routing (offline/online/privacy), and Telegram auth."""

import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.agents.executor import AgentOrchestrator
from app.database.db import DatabaseManager
from app.services.ai_router import AIRouter
from app.services.cloud_ai import CloudAIClient
from app.services.connectivity import ConnectivityMonitor
from app.services.ollama_service import OllamaService
from app.telegram.bot import TelegramBotService
from app.tools.registry import execute_tool


@pytest.mark.asyncio
async def test_file_tools_and_offline_web_guard(tmp_path):
    folder = tmp_path / "proj"
    res = await execute_tool("create_folder", {"path": str(folder)})
    assert res["ok"] and folder.exists()

    fpath = folder / "hello.py"
    res2 = await execute_tool("create_file", {"path": str(fpath), "content": "print('argon')"})
    assert res2["ok"]

    res3 = await execute_tool("read_file", {"path": str(fpath)})
    assert res3["ok"] and "print('argon')" in res3["content"]

    res4 = await execute_tool("rename_file", {"path": str(fpath), "new_name": "main.py"})
    assert res4["ok"] and (folder / "main.py").exists()

    res5 = await execute_tool("organize_folder", {"directory": str(folder)})
    assert res5["ok"] and (folder / "Code" / "main.py").exists()

    # Offline web search must refuse cleanly and never invent results
    web_res = await execute_tool("web_search", {"query": "python docs"}, is_online=False)
    assert not web_res["ok"]
    assert "Offline" in web_res["error"]


@pytest.mark.asyncio
async def test_ai_router_privacy_and_fallback(monkeypatch):
    ollama = OllamaService()
    cloud = CloudAIClient()
    conn = ConnectivityMonitor()
    conn.is_online = True

    monkeypatch.setattr(ollama, "get_status", AsyncMock(return_value={"running": True, "installed": True}))
    monkeypatch.setattr(ollama, "list_installed_models", AsyncMock(return_value=[{"name": "qwen2.5:3b"}]))
    monkeypatch.setattr(cloud, "is_configured", lambda _cfg=None: True)

    router = AIRouter(ollama, cloud, conn)
    app_settings = {"ai_mode": "auto", "allow_cloud_file_context": False, "active_local_model": "qwen2.5:3b", "active_cloud_model": "gpt-4o-mini"}

    # With private file attached & no cloud authorization -> must route locally
    route_private = await router.resolve_route(None, None, app_settings, has_private_files=True, allow_cloud_files=False)
    assert route_private.provider == "local"

    # Without private files when online & cloud configured -> routes to cloud
    route_cloud = await router.resolve_route(None, None, app_settings, has_private_files=False)
    assert route_cloud.provider == "cloud"

    # When offline -> routes to local
    conn.is_online = False
    route_offline = await router.resolve_route(None, None, app_settings, has_private_files=False)
    assert route_offline.provider == "local"


@pytest.mark.asyncio
async def test_telegram_authorization_and_rate_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-1004398922536")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "555111")
    monkeypatch.setenv("TELEGRAM_RATE_LIMIT_PER_MIN", "2")
    from app.core.config import reload_settings
    reload_settings()

    db = DatabaseManager(tmp_path / "tg.db")
    await db.initialize()
    conn = ConnectivityMonitor()
    router = AIRouter(OllamaService(), CloudAIClient(), conn)
    orch = AgentOrchestrator(db, router, conn)
    tg = TelegramBotService(db, orch)

    assert tg.is_authorized("-1004398922536", "555111") is True
    assert tg.is_authorized("-1009999999999", "555111") is False
    assert tg.is_authorized("-1004398922536", "999999") is False

    assert tg.check_rate_limit("-1004398922536") is True
    assert tg.check_rate_limit("-1004398922536") is True
    assert tg.check_rate_limit("-1004398922536") is False


@pytest.mark.asyncio
async def test_telegram_admin_registration_and_webhook_secret(tmp_path, monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "12345:TEST_TOKEN_SECRET")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "7367263671")
    monkeypatch.setenv("TELEGRAM_ALLOWED_USER_IDS", "7367263671")
    from app.core.config import reload_settings
    reload_settings()

    db = DatabaseManager(tmp_path / "tg_users.db")
    await db.initialize()
    conn = ConnectivityMonitor()
    router = AIRouter(OllamaService(), CloudAIClient(), conn)
    orch = AgentOrchestrator(db, router, conn)
    tg = TelegramBotService(db, orch)

    assert tg.is_admin("7367263671") is True
    assert tg.is_admin("999999999") is False

    # User registration upsert & approval
    u = await db.upsert_telegram_user("999999999", "999999999", username="ali", full_name="Ali", status="pending")
    assert u["status"] == "pending" and u["role"] == "user"
    u2 = await db.upsert_telegram_user("999999999", "999999999", status="approved")
    assert u2["status"] == "approved"

    # Webhook secret validation
    assert await tg.process_webhook_update({}, secret_header="wrong-secret") is False
    assert await tg.process_webhook_update({}, secret_header=tg.webhook_secret()) is True
