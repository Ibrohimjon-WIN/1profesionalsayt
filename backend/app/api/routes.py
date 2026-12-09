"""FastAPI routes for ARGON AGENT."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse

from app.core.config import get_settings, mask_secret, update_env_values
from app.core.paths import ensure_runtime_directories
from app.models.schemas import (
    AdminBroadcastRequest,
    AdminLoginRequest,
    AdminTelegramUserActionRequest,
    ApprovalDecisionRequest,
    ChatRequest,
    ConversationCreateRequest,
    ConversationRenameRequest,
    MemoryUpsertRequest,
    OllamaModelActionRequest,
    OllamaPullRequest,
    SettingsUpdateRequest,
    TelegramTestRequest,
    ToolExecuteRequest,
)
from app.security.admin_auth import (
    check_login_rate_limit,
    create_admin_token,
    is_admin_configured,
    verify_admin_credentials,
    verify_admin_token,
)
from app.security.policy import evaluate_tool_permission
from app.services.backup import create_backup_archive, list_backups, restore_backup_archive
from app.services.hardware import get_system_metrics
from app.tools.registry import TOOL_DESCRIPTIONS, _read_document_sync, execute_tool

router = APIRouter(prefix="/api")


def _state(request: Request):
    return request.app.state


@router.get("/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "app": "ARGON AGENT"}


@router.get("/status")
async def system_status(request: Request) -> dict[str, Any]:
    st = _state(request)
    app_settings = await st.db.get_all_settings()
    metrics = await get_system_metrics(include_gpu_details=True)
    conn = st.connectivity.status()
    route = await st.ai_router.resolve_route(
        requested_mode=None,
        requested_model=None,
        app_settings=app_settings,
    )
    ollama = await st.ollama.get_status()
    return {
        "connectivity": conn,
        "hardware": metrics,
        "active_route": {
            "provider": route.provider,
            "model": route.model,
            "reason": route.reason,
        },
        "ai_mode": app_settings.get("ai_mode", "auto"),
        "ollama": ollama,
        "telegram": st.telegram.status(),
    }


# Conversations
@router.get("/conversations")
async def list_conversations(request: Request, search: str = "") -> dict[str, Any]:
    items = await _state(request).db.list_conversations(search=search)
    return {"conversations": items}


@router.post("/conversations")
async def create_conversation(request: Request, body: ConversationCreateRequest) -> dict[str, Any]:
    conv = await _state(request).db.create_conversation(title=body.title)
    return {"conversation": conv}


@router.patch("/conversations/{conversation_id}")
async def rename_conversation(
    request: Request, conversation_id: str, body: ConversationRenameRequest
) -> dict[str, Any]:
    await _state(request).db.update_conversation_title(conversation_id, body.title)
    return {"ok": True}


@router.delete("/conversations/{conversation_id}")
async def delete_conversation(request: Request, conversation_id: str) -> dict[str, Any]:
    deleted = await _state(request).db.delete_conversation(conversation_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"ok": True}


@router.get("/conversations/{conversation_id}/messages")
async def get_conversation_messages(request: Request, conversation_id: str) -> dict[str, Any]:
    db = _state(request).db
    conv = await db.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    msgs = await db.get_messages(conversation_id)
    return {"conversation": conv, "messages": msgs}


# Chat & Autonomous Execution
@router.post("/chat/stream")
async def chat_stream(request: Request, body: ChatRequest):
    st = _state(request)
    conv_id = body.conversation_id
    if not conv_id:
        conv = await st.db.create_conversation(title="New Chat")
        conv_id = conv["id"]

    async def event_generator():
        attachments = [a.model_dump() for a in body.attachments]
        async for event in st.orchestrator.run_chat_stream(
            conversation_id=conv_id,
            user_message=body.message,
            requested_mode=body.mode,
            requested_model=body.model,
            attachments=attachments,
            allow_cloud_files=body.allow_cloud_files,
            execute_tools_flag=body.execute_tools,
        ):
            if await request.is_disconnected():
                if event.get("task_id"):
                    st.orchestrator.request_cancel(event["task_id"])
                break
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@router.post("/tasks/{task_id}/stop")
async def stop_task(request: Request, task_id: str) -> dict[str, Any]:
    stopped = _state(request).orchestrator.request_cancel(task_id)
    return {"ok": True, "signalled": stopped}


@router.post("/approvals/{approval_id}")
async def resolve_approval(
    request: Request, approval_id: str, body: ApprovalDecisionRequest
) -> dict[str, Any]:
    ok = _state(request).orchestrator.resolve_approval(approval_id, body.approved, body.note)
    if not ok:
        raise HTTPException(status_code=404, detail="Approval request not found or already resolved")
    return {"ok": True, "approved": body.approved}


@router.get("/tasks")
async def list_tasks(request: Request) -> dict[str, Any]:
    db = _state(request).db
    return {
        "tasks": await db.list_tasks(50),
        "tool_logs": await db.list_tool_logs(100),
    }


@router.post("/upload")
async def upload_attachment(file: UploadFile = File(...)) -> dict[str, Any]:
    dirs = ensure_runtime_directories()
    safe_name = Path(file.filename or "attachment.txt").name
    dest = dirs["uploads"] / f"{int(time.time())}_{safe_name}"
    raw = await file.read()
    dest.write_bytes(raw)
    content = ""
    try:
        content = _read_document_sync(dest, 20000)
    except Exception:
        content = ""
    return {
        "name": safe_name,
        "path": str(dest),
        "mime_type": file.content_type or "application/octet-stream",
        "size_bytes": len(raw),
        "content": content,
    }


# Tools
@router.get("/tools")
async def get_tools(request: Request) -> dict[str, Any]:
    db = _state(request).db
    settings = await db.get_all_settings()
    return {
        "tools": TOOL_DESCRIPTIONS,
        "permissions": settings.get("permissions", {}),
        "logs": await db.list_tool_logs(50),
    }


def _require_admin_in_prod(request: Request) -> None:
    """Protect sensitive mutations when exposed on a public web server (ARGON_ENV=production)."""
    if get_settings().argon_env.lower() == "production":
        _require_admin(request)


@router.post("/tools/execute")
async def direct_execute_tool(request: Request, body: ToolExecuteRequest) -> dict[str, Any]:
    _require_admin_in_prod(request)
    st = _state(request)
    settings = await st.db.get_all_settings()
    validation = evaluate_tool_permission(
        body.tool_name,
        body.arguments,
        settings.get("permissions", {}),
        bool(settings.get("require_confirmation_for_sensitive", True)),
    )
    if not validation.allowed:
        await st.db.record_tool_log("", body.tool_name, body.arguments, "blocked", "skipped", validation.reason)
        raise HTTPException(status_code=403, detail=validation.reason)

    if validation.requires_confirmation and not body.approved:
        return {
            "ok": False,
            "requires_confirmation": True,
            "reason": validation.reason,
            "risk_level": validation.risk_level,
        }

    res = await execute_tool(body.tool_name, body.arguments, is_online=st.connectivity.is_online)
    await st.db.record_tool_log(
        "",
        body.tool_name,
        body.arguments,
        "approved" if body.approved else "allowed",
        "success" if res.get("ok") else "failed",
        json.dumps(res, ensure_ascii=False)[:1500],
    )
    return res


# Models (Ollama + Cloud)
@router.get("/models")
async def get_models(request: Request) -> dict[str, Any]:
    st = _state(request)
    app_settings = await st.db.get_all_settings()
    ollama_info = await st.ollama.get_catalog_with_recommendations()
    s = get_settings()
    return {
        **ollama_info,
        "cloud": {
            "enabled": bool(app_settings.get("cloud_ai_enabled", s.cloud_ai_enabled)),
            "provider_name": app_settings.get("cloud_provider_name", s.cloud_provider_name),
            "base_url": app_settings.get("cloud_api_base_url", s.cloud_api_base_url),
            "active_model": app_settings.get("active_cloud_model", s.default_cloud_model),
            "api_key_configured": bool(s.cloud_api_key and not s.cloud_api_key.startswith("YOUR_")),
            "api_key_masked": mask_secret(s.cloud_api_key),
        },
        "active_local_model": app_settings.get("active_local_model", s.default_local_model),
        "ai_mode": app_settings.get("ai_mode", s.ai_mode),
    }


@router.post("/models/ollama/start")
async def start_ollama_daemon(request: Request) -> dict[str, Any]:
    return await _state(request).ollama.start_daemon()


@router.post("/models/ollama/pull")
async def pull_ollama_model(request: Request, body: OllamaPullRequest):
    ollama = _state(request).ollama

    async def gen():
        try:
            async for item in ollama.pull_model_stream(body.model):
                yield f"data: {json.dumps(item)}\n\n"
            yield f"data: {json.dumps({'status': 'completed', 'percent': 100})}\n\n"
        except Exception as exc:
            yield f"data: {json.dumps({'status': 'error', 'error': str(exc)})}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream")


@router.post("/models/ollama/unload")
async def unload_ollama_model(request: Request, body: OllamaModelActionRequest) -> dict[str, Any]:
    ok = await _state(request).ollama.unload_model(body.model)
    return {"ok": ok}


@router.delete("/models/ollama/{model_name:path}")
async def delete_ollama_model(request: Request, model_name: str) -> dict[str, Any]:
    ok = await _state(request).ollama.delete_model(model_name)
    if not ok:
        raise HTTPException(status_code=400, detail=f"Failed to delete model {model_name}")
    return {"ok": True, "deleted": model_name}


@router.post("/models/cloud/test")
async def test_cloud_connection(request: Request) -> dict[str, Any]:
    st = _state(request)
    app_settings = await st.db.get_all_settings()
    return await st.cloud.test_connection(app_settings)


# Settings & Memory
@router.get("/settings")
async def get_all_settings_endpoint(request: Request) -> dict[str, Any]:
    st = _state(request)
    app_settings = await st.db.get_all_settings()
    s = get_settings()
    is_prod = s.argon_env.lower() == "production"
    return {
        "settings": app_settings,
        "secrets_status": {
            "cloud_api_key_configured": bool(s.cloud_api_key and not s.cloud_api_key.startswith("YOUR_")),
            "cloud_api_key_masked": mask_secret(s.cloud_api_key),
            "telegram_bot_token_configured": bool(
                s.telegram_bot_token and not s.telegram_bot_token.startswith("YOUR_")
            ),
            "telegram_bot_token_masked": mask_secret(s.telegram_bot_token),
            "telegram_chat_id": mask_secret(s.telegram_chat_id) if is_prod else s.telegram_chat_id,
            "telegram_allowed_user_ids": mask_secret(s.telegram_allowed_user_ids) if is_prod else s.telegram_allowed_user_ids,
            "telegram_enabled": s.telegram_enabled,
            "ollama_base_url": s.ollama_base_url,
        },
    }


@router.put("/settings")
async def update_settings_endpoint(request: Request, body: SettingsUpdateRequest) -> dict[str, Any]:
    _require_admin_in_prod(request)
    st = _state(request)
    updated_settings = await st.db.get_all_settings()
    if body.settings:
        updated_settings = await st.db.update_settings(body.settings)

    allowed_env_keys = {
        "OLLAMA_BASE_URL",
        "DEFAULT_LOCAL_MODEL",
        "CLOUD_AI_ENABLED",
        "CLOUD_API_BASE_URL",
        "CLOUD_API_KEY",
        "DEFAULT_CLOUD_MODEL",
        "CLOUD_PROVIDER_NAME",
        "AI_MODE",
        "ALLOW_CLOUD_FILE_CONTEXT",
        "TELEGRAM_ENABLED",
        "TELEGRAM_BOT_TOKEN",
        "TELEGRAM_CHAT_ID",
        "TELEGRAM_ALLOWED_USER_IDS",
        "TELEGRAM_RATE_LIMIT_PER_MIN",
    }
    safe_env_updates = {
        k: str(v) for k, v in body.env_updates.items() if k in allowed_env_keys and v is not None
    }
    if safe_env_updates:
        update_env_values(safe_env_updates)
        # Restart Telegram bot if Telegram config changed
        if any(k.startswith("TELEGRAM_") for k in safe_env_updates):
            await st.telegram.stop()
            st.telegram.start()

    return {"ok": True, "settings": updated_settings}


@router.get("/memory")
async def list_memory(request: Request) -> dict[str, Any]:
    return {"memories": await _state(request).db.list_memories()}


@router.post("/memory")
async def upsert_memory(request: Request, body: MemoryUpsertRequest) -> dict[str, Any]:
    item = await _state(request).db.upsert_memory(body.category, body.key, body.value)
    return {"memory": item}


@router.delete("/memory/{memory_id}")
async def delete_memory(request: Request, memory_id: str) -> dict[str, Any]:
    ok = await _state(request).db.delete_memory(memory_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Memory item not found")
    return {"ok": True}


# Telegram Integration
@router.get("/telegram")
async def telegram_overview(request: Request) -> dict[str, Any]:
    st = _state(request)
    is_prod = get_settings().argon_env.lower() == "production"
    return {
        "status": st.telegram.status(),
        "logs": [] if is_prod else await st.db.list_telegram_logs(20),
    }


@router.post("/telegram/webhook")
async def telegram_webhook(request: Request) -> dict[str, Any]:
    secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
    payload = await request.json()
    ok = await _state(request).telegram.process_webhook_update(payload, secret_header=secret)
    if not ok:
        raise HTTPException(status_code=403, detail="Invalid webhook secret")
    return {"ok": True}


@router.post("/telegram/start")
async def telegram_start(request: Request) -> dict[str, Any]:
    _require_admin_in_prod(request)
    st = _state(request)
    update_env_values({"TELEGRAM_ENABLED": "true"})
    st.telegram.start()
    return {"ok": True, "status": st.telegram.status()}


@router.post("/telegram/stop")
async def telegram_stop(request: Request) -> dict[str, Any]:
    _require_admin_in_prod(request)
    st = _state(request)
    update_env_values({"TELEGRAM_ENABLED": "false"})
    await st.telegram.stop()
    return {"ok": True, "status": st.telegram.status()}


@router.post("/telegram/test")
async def telegram_test(request: Request, body: TelegramTestRequest) -> dict[str, Any]:
    _require_admin_in_prod(request)
    return await _state(request).telegram.notify_default_chat(body.message)


# Connectivity explicit check
@router.post("/connectivity/check")
async def check_connectivity(request: Request) -> dict[str, Any]:
    return await _state(request).connectivity.check_now()


# Portable Backup & Restore
@router.get("/backups")
async def get_backups() -> dict[str, Any]:
    return {"backups": list_backups()}


@router.post("/backups/create")
async def create_backup() -> dict[str, Any]:
    return {"backup": create_backup_archive()}


@router.get("/backups/download/{filename}")
async def download_backup(filename: str):
    dirs = ensure_runtime_directories()
    safe_name = Path(filename).name
    target = dirs["backups"] / safe_name
    if not target.exists():
        raise HTTPException(status_code=404, detail="Backup file not found")
    return FileResponse(target, filename=safe_name, media_type="application/zip")


@router.post("/backups/restore")
async def restore_backup(file: UploadFile = File(...)) -> dict[str, Any]:
    content = await file.read()
    try:
        return restore_backup_archive(content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# Hidden Admin Panel API (Authenticated)
def _require_admin(request: Request) -> dict[str, Any]:
    auth = request.headers.get("Authorization", "")
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    payload = verify_admin_token(token)
    if not payload:
        raise HTTPException(status_code=401, detail="Admin authentication required")
    return payload


@router.post("/admin/login")
async def admin_login(request: Request, body: AdminLoginRequest) -> dict[str, Any]:
    client_ip = request.client.host if request.client else "local"
    if not check_login_rate_limit(client_ip):
        raise HTTPException(status_code=429, detail="Too many login attempts. Wait 1 minute.")
    if not is_admin_configured():
        raise HTTPException(status_code=503, detail="Admin password is not configured in environment.")
    if not verify_admin_credentials(body.username, body.password):
        raise HTTPException(status_code=401, detail="Invalid admin username or password.")
    token = create_admin_token(body.username)
    return {"ok": True, "token": token, "username": body.username, "expires_in": 8 * 3600}


@router.get("/admin/overview")
async def admin_overview(request: Request) -> dict[str, Any]:
    admin = _require_admin(request)
    st = _state(request)
    s = get_settings()
    metrics = await get_system_metrics(include_gpu_details=True)
    users = await st.db.list_telegram_users()
    return {
        "admin": admin.get("sub"),
        "hardware": metrics,
        "connectivity": st.connectivity.status(),
        "telegram_status": st.telegram.status(),
        "telegram_users": users,
        "telegram_logs": await st.db.list_telegram_logs(30),
        "tool_logs": await st.db.list_tool_logs(30),
        "secrets_masked": {
            "cloud_api_key": mask_secret(s.cloud_api_key),
            "telegram_bot_token": mask_secret(s.telegram_bot_token),
            "admin_username": s.admin_username,
        },
    }


@router.post("/admin/telegram/users/{user_id}/action")
async def admin_telegram_user_action(
    request: Request, user_id: str, body: AdminTelegramUserActionRequest
) -> dict[str, Any]:
    _require_admin(request)
    st = _state(request)
    target = await st.db.get_telegram_user(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="Telegram user not found")

    status_map = {"approve": "approved", "reject": "rejected", "block": "blocked"}
    new_status = status_map[body.action]
    updated = await st.db.upsert_telegram_user(
        user_id, target["chat_id"], status=new_status, reg_step="none"
    )
    msg_map = {
        "approve": "Tabriklaymiz! Admin sizning arizangizni tasdiqladi. /start bosing.",
        "reject": "Kechirasiz, arizangiz admin tomonidan rad etildi.",
        "block": "Kirish admin tomonidan cheklandi.",
    }
    try:
        await st.telegram.send_message(target["chat_id"], msg_map[body.action])
    except Exception:
        pass
    return {"ok": True, "user": updated}


@router.post("/admin/telegram/broadcast")
async def admin_telegram_broadcast(request: Request, body: AdminBroadcastRequest) -> dict[str, Any]:
    _require_admin(request)
    st = _state(request)
    users = await st.db.list_telegram_users("approved")
    sent = 0
    for u in users:
        try:
            await st.telegram.send_message(u["chat_id"], f"Admin xabari:\n\n{body.message}")
            sent += 1
        except Exception:
            pass
    return {"ok": True, "sent_count": sent}
