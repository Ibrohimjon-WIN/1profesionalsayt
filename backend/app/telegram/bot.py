"""Secure Telegram Bot integration for ARGON AGENT."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import defaultdict, deque
from typing import Any

import httpx

from app.agents.executor import AgentOrchestrator
from app.core.config import get_settings, mask_secret
from app.core.paths import ensure_runtime_directories
from app.database.db import DatabaseManager
from app.services.hardware import get_system_metrics

logger = logging.getLogger("argon.telegram")


class TelegramBotService:
    """Async Telegram Bot long-polling client with strict authorization, inline approvals, and rate limiting."""

    def __init__(self, db: DatabaseManager, orchestrator: AgentOrchestrator) -> None:
        self.db = db
        self.orchestrator = orchestrator
        self._task: asyncio.Task[None] | None = None
        self._worker_tasks: set[asyncio.Task[Any]] = set()
        self._stop_event = asyncio.Event()
        self._offset: int = 0
        self._rate_buckets: dict[str, deque[float]] = defaultdict(deque)
        self.bot_username: str = ""
        self.last_error: str = ""
        self.running: bool = False
        self._telegram_conv_map: dict[str, str] = {}
        self._active_chat_tasks: dict[str, str] = {}

    def _is_token_configured(self) -> bool:
        token = get_settings().telegram_bot_token.strip()
        return bool(token and not token.startswith("YOUR_"))

    def _allowed_chat_ids(self) -> set[str]:
        raw = get_settings().telegram_chat_id.strip()
        return {item.strip() for item in raw.split(",") if item.strip()}

    def _allowed_user_ids(self) -> set[str]:
        raw = get_settings().telegram_allowed_user_ids.strip()
        return {item.strip() for item in raw.split(",") if item.strip()}

    def is_authorized(self, chat_id: str | int, user_id: str | int) -> bool:
        """Strictly authorize incoming Telegram messages against configured chat & user allowlists."""
        allowed_chats = self._allowed_chat_ids()
        allowed_users = self._allowed_user_ids()
        if not allowed_chats and not allowed_users:
            return False
        chat_ok = (str(chat_id) in allowed_chats) if allowed_chats else True
        user_ok = (str(user_id) in allowed_users) if allowed_users else True
        return chat_ok and user_ok

    def check_rate_limit(self, key: str) -> bool:
        limit = max(1, int(get_settings().telegram_rate_limit_per_min))
        now = time.monotonic()
        bucket = self._rate_buckets[key]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True

    def status(self) -> dict[str, Any]:
        s = get_settings()
        return {
            "enabled": s.telegram_enabled,
            "configured": self._is_token_configured(),
            "token_masked": mask_secret(s.telegram_bot_token),
            "allowed_chat_id": s.telegram_chat_id,
            "allowed_user_ids": s.telegram_allowed_user_ids,
            "running": self.running,
            "bot_username": self.bot_username,
            "last_error": self.last_error,
        }

    async def _api_call(
        self, method: str, payload: dict[str, Any] | None = None, timeout: float = 15.0
    ) -> dict[str, Any]:
        token = get_settings().telegram_bot_token.strip()
        if not token or token.startswith("YOUR_"):
            raise RuntimeError("Telegram bot token is not configured.")
        url = f"https://api.telegram.org/bot{token}/{method}"
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload or {})
            data = resp.json()
            if not data.get("ok"):
                raise RuntimeError(data.get("description", "Telegram API error"))
            return data

    async def send_message(
        self,
        chat_id: str | int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send message safely (splits long responses into <=3900 char chunks)."""
        chunks = [text[i : i + 3900] for i in range(0, len(text), 3900)] or ["(empty)"]
        last_res: dict[str, Any] = {}
        for idx, chunk in enumerate(chunks):
            payload: dict[str, Any] = {"chat_id": str(chat_id), "text": chunk}
            if reply_markup and idx == len(chunks) - 1:
                payload["reply_markup"] = reply_markup
            last_res = await self._api_call("sendMessage", payload)
        return last_res

    async def notify_default_chat(self, text: str) -> dict[str, Any]:
        chat_ids = list(self._allowed_chat_ids())
        if not chat_ids:
            return {"ok": False, "error": "TELEGRAM_CHAT_ID is not configured."}
        res = await self.send_message(chat_ids[0], text)
        return {"ok": True, "result": res.get("result", {})}

    async def _download_telegram_file(self, file_id: str, filename: str) -> dict[str, Any] | None:
        try:
            info = await self._api_call("getFile", {"file_id": file_id})
            file_path = info["result"]["file_path"]
            token = get_settings().telegram_bot_token.strip()
            file_url = f"https://api.telegram.org/file/bot{token}/{file_path}"
            dirs = ensure_runtime_directories()
            save_path = dirs["uploads"] / f"tg_{int(time.time())}_{filename}"
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.get(file_url)
                resp.raise_for_status()
                save_path.write_bytes(resp.content)
            content = ""
            if save_path.suffix.lower() in {
                ".txt", ".md", ".py", ".js", ".ts", ".json", ".log", ".csv", ".html", ".css", ".yml", ".yaml"
            }:
                content = save_path.read_text(encoding="utf-8", errors="replace")[:15000]
            return {
                "name": filename,
                "path": str(save_path),
                "content": content,
                "size_bytes": save_path.stat().st_size,
            }
        except Exception as exc:
            logger.warning("Failed to download Telegram file: %s", exc)
            return None

    async def _handle_callback_query(self, callback: dict[str, Any]) -> None:
        cb_id = callback.get("id", "")
        sender = callback.get("from") or {}
        message = callback.get("message") or {}
        chat_id = str((message.get("chat") or {}).get("id", ""))
        user_id = str(sender.get("id", ""))
        data = str(callback.get("data", ""))

        if not self.is_authorized(chat_id, user_id):
            await self._api_call("answerCallbackQuery", {"callback_query_id": cb_id, "text": "Unauthorized", "show_alert": True})
            return

        if data.startswith("approve:") or data.startswith("reject:"):
            action, approval_id = data.split(":", 1)
            approved = action == "approve"
            ok = self.orchestrator.resolve_approval(
                approval_id,
                approved=approved,
                note="Approved via Telegram" if approved else "Rejected via Telegram",
            )
            status_txt = "Tasdiqlandi" if approved else "Bekor qilindi"
            await self._api_call(
                "answerCallbackQuery",
                {"callback_query_id": cb_id, "text": status_txt if ok else "Muddati tugagan"},
            )
            try:
                await self.send_message(chat_id, f"Amal: {status_txt}.")
            except Exception:
                pass

    async def _handle_message(self, message: dict[str, Any]) -> None:
        chat = message.get("chat") or {}
        sender = message.get("from") or {}
        chat_id = str(chat.get("id", ""))
        user_id = str(sender.get("id", ""))
        username = sender.get("username") or sender.get("first_name") or "unknown"
        text = (message.get("text") or message.get("caption") or "").strip()

        if not self.is_authorized(chat_id, user_id):
            logger.warning("Rejected unauthorized Telegram access: chat=%s user=%s", chat_id, user_id)
            await self.db.record_telegram_log(
                chat_id, user_id, username, False, text or "[attachment]", "Unauthorized access rejected."
            )
            try:
                await self.send_message(
                    chat_id,
                    "Ruxsat yo'q. Ushbu Telegram chat/foydalanuvchi ARGON AGENT uchun avtorizatsiya qilinmagan.",
                )
            except Exception:
                pass
            return

        if not self.check_rate_limit(chat_id):
            await self.send_message(chat_id, "So'rovlar limiti oshib ketdi. Biroz kuting.")
            return

        attachments: list[dict[str, Any]] = []
        doc = message.get("document")
        if doc:
            fname = doc.get("file_name") or "document.bin"
            att = await self._download_telegram_file(doc["file_id"], fname)
            if att:
                attachments.append(att)
                if not text:
                    text = f"Yuklangan faylni tahlil qil: {fname}"

        if not text:
            return

        lower = text.lower()
        if lower in ("/start", "/help"):
            help_msg = (
                "ARGON AGENT Telegram boshqaruviga xush kelibsiz!\n\n"
                "Buyruqlar:\n"
                "/status — Internet va AI rejim holati\n"
                "/diag — Kompyuter (CPU, RAM, Disk, GPU) holati\n"
                "/models — Mavjud lokal va cloud modellar\n"
                "/mode <auto|local|cloud> — AI rejimini almashtirish\n"
                "/new — Yangi suhbat boshlash\n"
                "/stop — Faol vazifani to'xtatish\n\n"
                "Yoki oddiy tilda istalgan dasturlash savoli / kompyuter buyrug'ini yozing."
            )
            await self.send_message(chat_id, help_msg)
            await self.db.record_telegram_log(chat_id, user_id, username, True, text, help_msg)
            return

        if lower == "/status":
            app_settings = await self.db.get_all_settings()
            route = await self.orchestrator.router.resolve_route(None, None, app_settings)
            conn_str = "ONLINE" if self.orchestrator.connectivity.is_online else "OFFLINE"
            msg = (
                f"ARGON AGENT holati:\n"
                f"• Tarmoq: {conn_str}\n"
                f"• Rejim: {app_settings.get('ai_mode', 'auto')}\n"
                f"• Faol AI: {route.provider} ({route.model or 'sozlanmagan'})"
            )
            await self.send_message(chat_id, msg)
            await self.db.record_telegram_log(chat_id, user_id, username, True, text, msg)
            return

        if lower == "/diag":
            hw = await get_system_metrics(include_gpu_details=True)
            msg = (
                f"Kompyuter diagnostikasi:\n"
                f"• OS: {hw['os']} {hw['os_release']}\n"
                f"• CPU: {hw['cpu_percent']}% ({hw['cpu_cores_logical']} oqim)\n"
                f"• RAM: {hw['ram_used_gb']}/{hw['ram_total_gb']} GB ({hw['ram_percent']}%)\n"
                f"• Disk bo'sh: {hw['disk_free_gb']} / {hw['disk_total_gb']} GB\n"
                f"• GPU: {hw['gpu'].get('name', 'N/A')}"
            )
            await self.send_message(chat_id, msg)
            await self.db.record_telegram_log(chat_id, user_id, username, True, text, msg)
            return

        if lower == "/models":
            st = await self.orchestrator.router.ollama.get_status()
            installed = []
            if st["running"]:
                try:
                    installed = [m["name"] for m in await self.orchestrator.router.ollama.list_installed_models()]
                except Exception:
                    installed = []
            app_settings = await self.db.get_all_settings()
            msg = (
                f"Ollama: {'ishlayapti' if st['running'] else 'toxtatilgan'}\n"
                f"Lokal modellar: {', '.join(installed) if installed else 'yoq'}\n"
                f"Cloud AI: {'yoqilgan' if app_settings.get('cloud_ai_enabled') else 'ochirilgan'} ({app_settings.get('active_cloud_model')})"
            )
            await self.send_message(chat_id, msg)
            return

        if lower.startswith("/mode "):
            mode = lower.split(" ", 1)[1].strip()
            if mode in ("auto", "local", "cloud"):
                await self.db.update_settings({"ai_mode": mode})
                await self.send_message(chat_id, f"AI rejimi '{mode}' ga o'zgartirildi.")
            else:
                await self.send_message(chat_id, "Noto'g'ri rejim. Tanlang: auto, local yoki cloud.")
            return

        if lower == "/new":
            conv = await self.db.create_conversation(title=f"Telegram ({username})", source="telegram")
            self._telegram_conv_map[chat_id] = conv["id"]
            await self.send_message(chat_id, "Yangi suhbat boshlandi.")
            return

        if lower == "/stop":
            tid = self._active_chat_tasks.get(chat_id)
            if tid:
                self.orchestrator.request_cancel(tid)
                await self.send_message(chat_id, "Faol vazifa to'xtatildi.")
            else:
                await self.send_message(chat_id, "Hozirda bajarilayotgan vazifa yo'q.")
            return

        conv_id = self._telegram_conv_map.get(chat_id)
        if not conv_id:
            conv = await self.db.create_conversation(
                title=f"Telegram ({username})", source="telegram"
            )
            conv_id = conv["id"]
            self._telegram_conv_map[chat_id] = conv_id

        await self.send_message(chat_id, "ARGON AGENT: Bajarilmoqda...")

        async def _on_task_started(task_id: str) -> None:
            self._active_chat_tasks[chat_id] = task_id

        async def _on_approval_request(ev: dict[str, Any]) -> None:
            args_preview = json.dumps(ev.get("arguments", {}), ensure_ascii=False)[:400]
            prompt_text = (
                f"Tasdiqlash kerak ({str(ev.get('risk_level', 'medium')).upper()}):\n"
                f"Vosita: {ev.get('tool')}\n"
                f"Sabab: {ev.get('reason')}\n"
                f"Parametrlar: {args_preview}"
            )
            keyboard = {
                "inline_keyboard": [
                    [
                        {"text": "Tasdiqlash", "callback_data": f"approve:{ev['approval_id']}"},
                        {"text": "Rad etish", "callback_data": f"reject:{ev['approval_id']}"},
                    ]
                ]
            }
            await self.send_message(chat_id, prompt_text, reply_markup=keyboard)

        try:
            result = await self.orchestrator.run_oneshot_for_telegram(
                conv_id,
                text,
                attachments=attachments,
                on_approval_request=_on_approval_request,
                on_task_started=_on_task_started,
            )
            reply = result.get("reply") or "Vazifa bajarildi."
            await self.send_message(chat_id, reply)
            await self.db.record_telegram_log(chat_id, user_id, username, True, text, reply)
        except Exception as exc:
            err_text = f"Xatolik yuz berdi: {exc}"
            await self.send_message(chat_id, err_text)
            await self.db.record_telegram_log(chat_id, user_id, username, True, text, err_text)
        finally:
            self._active_chat_tasks.pop(chat_id, None)

    async def _handle_update(self, update: dict[str, Any]) -> None:
        if "callback_query" in update:
            await self._handle_callback_query(update["callback_query"])
            return
        message = update.get("message") or update.get("channel_post")
        if not message:
            return
        task = asyncio.create_task(self._handle_message(message))
        self._worker_tasks.add(task)
        task.add_done_callback(self._worker_tasks.discard)

    async def _poll_loop(self) -> None:
        self.running = True
        self.last_error = ""
        try:
            me = await self._api_call("getMe")
            self.bot_username = me.get("result", {}).get("username", "")
            logger.info("Telegram bot connected as @%s", self.bot_username)
        except Exception as exc:
            self.last_error = str(exc)
            self.running = False
            logger.warning("Telegram bot startup failed: %s", exc)
            return

        while not self._stop_event.is_set():
            try:
                data = await self._api_call(
                    "getUpdates",
                    {"offset": self._offset, "timeout": 20},
                    timeout=28.0,
                )
                for upd in data.get("result", []):
                    self._offset = max(self._offset, upd["update_id"] + 1)
                    await self._handle_update(upd)
                self.last_error = ""
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.last_error = str(exc)
                await asyncio.sleep(5)

        self.running = False

    def start(self) -> None:
        s = get_settings()
        if not s.telegram_enabled or not self._is_token_configured():
            return
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._poll_loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        for wt in list(self._worker_tasks):
            wt.cancel()
        self.running = False
