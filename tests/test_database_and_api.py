"""Database persistence, backup, and FastAPI endpoint integration tests."""

import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))


@pytest.fixture()
def isolated_client(tmp_path, monkeypatch):
    monkeypatch.setenv("ARGON_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("TELEGRAM_ENABLED", "false")
    monkeypatch.setenv("CLOUD_AI_ENABLED", "false")
    monkeypatch.setenv("ADMIN_PASSWORD", "")

    from app.core.config import reload_settings
    reload_settings()

    import main
    app = main.create_app()
    with TestClient(app) as client:
        yield client


def test_admin_auth_and_secret_protection(tmp_path, monkeypatch):
    monkeypatch.setenv("ARGON_DATA_DIR", str(tmp_path / "sec_data"))
    monkeypatch.setenv("TELEGRAM_ENABLED", "false")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "99999:SECRET_TOKEN_XYZ")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "7367263671")
    monkeypatch.setenv("ADMIN_USERNAME", "ibrohim_admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "SuperSecret#2026")
    monkeypatch.setenv("ADMIN_SESSION_SECRET", "session-secret-xyz")

    from app.core.config import reload_settings
    reload_settings()

    import main
    app = main.create_app()
    with TestClient(app) as client:
        # Public status must NOT leak tokens or chat IDs
        st = client.get("/api/status").json()
        assert st["admin_auth_required"] is True
        assert st["is_admin"] is False
        assert "token_masked" not in st["telegram"]
        assert "allowed_chat_id" not in st["telegram"]

        # Protected endpoints reject unauthenticated callers
        assert client.get("/api/settings").status_code == 401
        assert client.get("/api/telegram").status_code == 401
        assert client.get("/api/admin/overview").status_code == 401
        assert client.get("/api/tools").status_code == 401
        assert client.get("/api/backups").status_code == 401

        # Wrong password rejected
        bad = client.post("/api/admin/login", json={"username": "ibrohim_admin", "password": "wrong"})
        assert bad.status_code == 401

        # Valid login returns Bearer token
        good = client.post("/api/admin/login", json={"username": "ibrohim_admin", "password": "SuperSecret#2026"})
        assert good.status_code == 200
        tok = good.json()["token"]
        ov = client.get("/api/admin/overview", headers={"Authorization": f"Bearer {tok}"})
        assert ov.status_code == 200
        assert "telegram_users" in ov.json()


def test_health_and_status(isolated_client):
    r = isolated_client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    s = isolated_client.get("/api/status")
    assert s.status_code == 200
    body = s.json()
    assert "connectivity" in body
    assert "hardware" in body
    assert body["hardware"]["ram_total_gb"] > 0


def test_conversation_crud_and_search(isolated_client):
    c = isolated_client.post("/api/conversations", json={"title": "Python FastAPI Debug"})
    assert c.status_code == 200
    conv_id = c.json()["conversation"]["id"]

    lst = isolated_client.get("/api/conversations?search=FastAPI")
    assert lst.status_code == 200
    assert any(item["id"] == conv_id for item in lst.json()["conversations"])

    ren = isolated_client.patch(f"/api/conversations/{conv_id}", json={"title": "Renamed Session"})
    assert ren.status_code == 200

    msgs = isolated_client.get(f"/api/conversations/{conv_id}/messages")
    assert msgs.status_code == 200
    assert msgs.json()["conversation"]["title"] == "Renamed Session"

    dele = isolated_client.delete(f"/api/conversations/{conv_id}")
    assert dele.status_code == 200


def test_settings_memory_and_backup(isolated_client):
    upd = isolated_client.put(
        "/api/settings",
        json={"settings": {"language": "uz", "ai_mode": "local"}},
    )
    assert upd.status_code == 200
    assert upd.json()["settings"]["language"] == "uz"

    mem = isolated_client.post(
        "/api/memory",
        json={"category": "preference", "key": "editor", "value": "VS Code"},
    )
    assert mem.status_code == 200
    mem_id = mem.json()["memory"]["id"]

    mem_list = isolated_client.get("/api/memory").json()["memories"]
    assert any(m["id"] == mem_id and m["value"] == "VS Code" for m in mem_list)

    bkp = isolated_client.post("/api/backups/create")
    assert bkp.status_code == 200
    assert bkp.json()["backup"]["filename"].endswith(".zip")
