"""Interactive, role-based Telegram Bot (Webhook + Polling hybrid) for ARGON AGENT."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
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

CLOUD_MODEL_PRESETS = [
    ("GPT-4o Mini", "openai/gpt-4o-mini"),
    ("DeepSeek Chat", "deepseek/deepseek-chat"),
    ("Qwen 2.5 72B", "qwen/qwen-2.5-72b-instruct"),
    ("Gemini 2.0 Flash", "google/gemini-2.0-flash-001"),
]


class TelegramBotService:
    """Interactive Telegram bot with registration, admin panel, inline/reply keyboards, and webhook support."""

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
        self.mode: str = "stopped"  # "webhook" | "polling" | "stopped"
        self.webhook_url: str = ""
        self._telegram_conv_map: dict[str, str] = {}
        self._active_chat_tasks: dict[str, str] = {}
        self._admin_awaiting_broadcast: set[str] = set()

    def _is_token_configured(self) -> bool:
        token = get_settings().telegram_bot_token.strip()
        return bool(token and not token.startswith("YOUR_"))

    def _allowed_chat_ids(self) -> set[str]:
        raw = get_settings().telegram_chat_id.strip()
        return {item.strip() for item in raw.split(",") if item.strip()}

    def _allowed_user_ids(self) -> set[str]:
        raw = get_settings().telegram_allowed_user_ids.strip()
        return {item.strip() for item in raw.split(",") if item.strip()}

    def admin_user_ids(self) -> set[str]:
        """IDs that have full Admin privileges (PC/server tools + user approval)."""
        admins = set(self._allowed_user_ids())
        for cid in self._allowed_chat_ids():
            if not cid.startswith("-"):
                admins.add(cid)
        return admins

    def is_admin(self, user_id: str | int) -> bool:
        return str(user_id) in self.admin_user_ids()

    def is_authorized(self, chat_id: str | int, user_id: str | int) -> bool:
        """Static allowlist authorization check (used for env-configured admin/chat)."""
        allowed_chats = self._allowed_chat_ids()
        allowed_users = self._allowed_user_ids()
        if not allowed_chats and not allowed_users:
            return False
        chat_ok = (str(chat_id) in allowed_chats) if allowed_chats else True
        user_ok = (str(user_id) in allowed_users) if allowed_users else True
        return chat_ok and user_ok

    def webhook_secret(self) -> str:
        token = get_settings().telegram_bot_token.strip()
        return hashlib.sha256(f"argon-tg-webhook:{token}".encode()).hexdigest()[:32]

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
        is_prod = s.argon_env.lower() == "production"
        return {
            "enabled": s.telegram_enabled,
            "configured": self._is_token_configured(),
            "token_masked": mask_secret(s.telegram_bot_token),
            "allowed_chat_id": mask_secret(s.telegram_chat_id) if is_prod else s.telegram_chat_id,
            "allowed_user_ids": mask_secret(s.telegram_allowed_user_ids) if is_prod else s.telegram_allowed_user_ids,
            "admin_ids": [] if is_prod else sorted(self.admin_user_ids()),
            "running": self.running,
            "mode": self.mode,
            "webhook_url": self.webhook_url,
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
        parse_mode: str | None = None,
    ) -> dict[str, Any]:
        """Send message safely (splits long responses into <=3900 char chunks)."""
        chunks = [text[i : i + 3900] for i in range(0, len(text), 3900)] or ["(empty)"]
        last_res: dict[str, Any] = {}
        for idx, chunk in enumerate(chunks):
            payload: dict[str, Any] = {"chat_id": str(chat_id), "text": chunk}
            if parse_mode:
                payload["parse_mode"] = parse_mode
            if reply_markup and idx == len(chunks) - 1:
                payload["reply_markup"] = reply_markup
            try:
                last_res = await self._api_call("sendMessage", payload)
            except Exception:
                # Retry without parse_mode if Markdown/HTML formatting failed
                if "parse_mode" in payload:
                    payload.pop("parse_mode", None)
                    last_res = await self._api_call("sendMessage", payload)
                else:
                    raise
        return last_res

    async def edit_message_text(
        self,
        chat_id: str | int,
        message_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
    ) -> None:
        payload: dict[str, Any] = {
            "chat_id": str(chat_id),
            "message_id": message_id,
            "text": text[:3900],
        }
        if reply_markup:
            payload["reply_markup"] = reply_markup
        try:
            await self._api_call("editMessageText", payload)
        except Exception:
            await self.send_message(chat_id, text, reply_markup=reply_markup)

    async def notify_default_chat(self, text: str) -> dict[str, Any]:
        targets = list(self.admin_user_ids()) or list(self._allowed_chat_ids())
        if not targets:
            return {"ok": False, "error": "TELEGRAM_CHAT_ID is not configured."}
        res = await self.send_message(targets[0], text)
        return {"ok": True, "result": res.get("result", {})}

    # --- Keyboards ---
    def _reply_keyboard(self, is_admin: bool) -> dict[str, Any]:
        rows = [
            [{"text": "🏠 Asosiy menyu"}, {"text": "🆕 Yangi suhbat"}],
            [{"text": "📊 Holat"}, {"text": "👤 Profilim"}],
        ]
        if is_admin:
            rows.append([{"text": "🤖 Rejim / Model"}, {"text": "👑 Admin Panel"}])
        else:
            rows.append([{"text": "ℹ️ Yordam"}])
        return {"keyboard": rows, "resize_keyboard": True, "is_persistent": True}

    def _main_menu_inline(self, is_admin: bool) -> dict[str, Any]:
        rows = [
            [
                {"text": "💬 AI Suhbat", "callback_data": "menu:chat"},
                {"text": "🆕 Yangi suhbat", "callback_data": "menu:new"},
            ],
            [
                {"text": "📊 Tizim Holati", "callback_data": "menu:status"},
                {"text": "👤 Profilim", "callback_data": "menu:profile"},
            ],
        ]
        if is_admin:
            rows.append(
                [
                    {"text": "🤖 Rejim & Model", "callback_data": "menu:models"},
                    {"text": "🖥 Diagnostika", "callback_data": "menu:diag"},
                ]
            )
            rows.append(
                [
                    {"text": "👑 Admin Panel", "callback_data": "admin:home"},
                    {"text": "ℹ️ Yordam", "callback_data": "menu:help"},
                ]
            )
        else:
            rows.append([{"text": "ℹ️ Yordam", "callback_data": "menu:help"}])
        return {"inline_keyboard": rows}

    def _admin_panel_inline(self, pending_count: int) -> dict[str, Any]:
        pending_label = f"⏳ Arizalar ({pending_count})" if pending_count else "⏳ Kutilayotgan arizalar"
        return {
            "inline_keyboard": [
                [
                    {"text": pending_label, "callback_data": "admin:pending"},
                    {"text": "👥 Foydalanuvchilar", "callback_data": "admin:users"},
                ],
                [
                    {"text": "📈 Statistika", "callback_data": "admin:stats"},
                    {"text": "📢 Barchaga xabar", "callback_data": "admin:broadcast"},
                ],
                [
                    {"text": "📋 So'nggi loglar", "callback_data": "admin:logs"},
                    {"text": "🤖 Rejim & Model", "callback_data": "menu:models"},
                ],
                [{"text": "⬅️ Asosiy menyu", "callback_data": "menu:home"}],
            ]
        }

    async def _send_main_menu(self, chat_id: str, user: dict[str, Any], edit_msg_id: int | None = None) -> None:
        is_adm = user.get("role") == "admin"
        role_badge = "👑 Admin" if is_adm else "✅ Foydalanuvchi"
        name = user.get("full_name") or user.get("username") or "Foydalanuvchi"
        text = (
            f"⚡ ARGON AGENT — Interaktiv Boshqaruv\n\n"
            f"Salom, {name}! ({role_badge})\n"
            f"Quyidagi tugmalardan birini tanlang yoki to'g'ridan-to'g'ri savol / topshiriq yozing:"
        )
        markup = self._main_menu_inline(is_adm)
        if edit_msg_id:
            await self.edit_message_text(chat_id, edit_msg_id, text, reply_markup=markup)
        else:
            await self.send_message(chat_id, text, reply_markup=markup)

    async def _build_status_text(self) -> str:
        app_settings = await self.db.get_all_settings()
        route = await self.orchestrator.router.resolve_route(None, None, app_settings)
        conn_str = "🟢 ONLINE" if self.orchestrator.connectivity.is_online else "🟡 OFFLINE"
        return (
            f"📊 ARGON AGENT Holati:\n"
            f"• Tarmoq: {conn_str}\n"
            f"• AI Rejim: {app_settings.get('ai_mode', 'auto').upper()}\n"
            f"• Faol Provayder: {route.provider.upper()} ({route.model or 'sozlanmagan'})\n"
            f"• Telegram rejim: {self.mode.upper()}"
        )

    async def _send_models_menu(self, chat_id: str, edit_msg_id: int | None = None) -> None:
        app_settings = await self.db.get_all_settings()
        cur_mode = app_settings.get("ai_mode", "auto")
        cur_model = app_settings.get("active_cloud_model", "openai/gpt-4o-mini")
        text = (
            f"🤖 AI Rejim va Model Boshqaruvi\n\n"
            f"• Joriy rejim: {cur_mode.upper()}\n"
            f"• Joriy Cloud model: {cur_model}\n"
            f"• Lokal model (Ollama): {app_settings.get('active_local_model', 'qwen2.5:3b')}\n\n"
            f"Tanlang:"
        )
        rows = [
            [
                {"text": f"{'✅ ' if cur_mode == 'auto' else ''}⚡ Auto", "callback_data": "setmode:auto"},
                {"text": f"{'✅ ' if cur_mode == 'cloud' else ''}☁️ Cloud", "callback_data": "setmode:cloud"},
                {"text": f"{'✅ ' if cur_mode == 'local' else ''}💻 Local", "callback_data": "setmode:local"},
            ]
        ]
        for label, mid in CLOUD_MODEL_PRESETS:
            mark = "✅ " if cur_model == mid else ""
            rows.append([{"text": f"{mark}Model: {label}", "callback_data": f"setmodel:{mid}"}])
        rows.append([{"text": "⬅️ Asosiy menyu", "callback_data": "menu:home"}])
        markup = {"inline_keyboard": rows}
        if edit_msg_id:
            await self.edit_message_text(chat_id, edit_msg_id, text, reply_markup=markup)
        else:
            await self.send_message(chat_id, text, reply_markup=markup)

    async def _send_admin_panel(self, chat_id: str, edit_msg_id: int | None = None) -> None:
        pending = await self.db.list_telegram_users("pending")
        all_users = await self.db.list_telegram_users()
        text = (
            f"👑 ADMIN PANEL — ARGON AGENT\n\n"
            f"• Jami foydalanuvchilar: {len(all_users)}\n"
            f"• Kutilayotgan arizalar: {len(pending)}\n"
            f"• Bot rejimi: {self.mode.upper()}"
        )
        markup = self._admin_panel_inline(len(pending))
        if edit_msg_id:
            await self.edit_message_text(chat_id, edit_msg_id, text, reply_markup=markup)
        else:
            await self.send_message(chat_id, text, reply_markup=markup)

    async def _notify_admins_new_registration(self, user: dict[str, Any]) -> None:
        text = (
            f"🆕 Yangi ro'yxatdan o'tish arizasi!\n\n"
            f"• Ism: {user.get('full_name') or '-'}\n"
            f"• Username: @{user.get('username') or '-'}\n"
            f"• User ID: {user.get('user_id')}\n"
            f"• Telefon: {user.get('phone') or 'kiritilmadi'}\n"
            f"• Maqsad: {user.get('purpose') or '-'}"
        )
        markup = {
            "inline_keyboard": [
                [
                    {"text": "✅ Tasdiqlash", "callback_data": f"admin_act:approve:{user['user_id']}"},
                    {"text": "❌ Rad etish", "callback_data": f"admin_act:reject:{user['user_id']}"},
                ],
                [{"text": "🚫 Bloklash", "callback_data": f"admin_act:block:{user['user_id']}"}],
            ]
        }
        for admin_id in self.admin_user_ids():
            try:
                await self.send_message(admin_id, text, reply_markup=markup)
            except Exception as exc:
                logger.warning("Failed to notify admin %s: %s", admin_id, exc)

    # --- Registration Flow ---
    async def _handle_registration_step(
        self, user: dict[str, Any], chat_id: str, text: str, contact: dict[str, Any] | None
    ) -> bool:
        step = user.get("reg_step", "none")
        uid = user["user_id"]

        if step == "awaiting_name":
            if not text or text.startswith("/"):
                await self.send_message(chat_id, "✍️ Iltimos, to'liq ism va familiyangizni yozing:")
                return True
            await self.db.upsert_telegram_user(uid, chat_id, full_name=text[:80], reg_step="awaiting_phone")
            kb = {
                "keyboard": [
                    [{"text": "📱 Telefon raqamni ulashish", "request_contact": True}],
                    [{"text": "⏭ O'tkazib yuborish"}],
                ],
                "resize_keyboard": True,
                "one_time_keyboard": True,
            }
            await self.send_message(
                chat_id,
                f"Rahmat, {text[:80]}!\n\n2-qadam: Telefon raqamingizni yuboring yoki '⏭ O'tkazib yuborish' tugmasini bosing:",
                reply_markup=kb,
            )
            return True

        if step == "awaiting_phone":
            phone = ""
            if contact and contact.get("phone_number"):
                phone = str(contact["phone_number"])
            elif text == "⏭ O'tkazib yuborish":
                phone = "kiritilmadi"
            elif text:
                phone = text[:30]
            else:
                await self.send_message(chat_id, "📱 Telefon raqamni yuboring yoki '⏭ O'tkazib yuborish' ni bosing:")
                return True

            await self.db.upsert_telegram_user(uid, chat_id, phone=phone, reg_step="awaiting_purpose")
            purpose_kb = {
                "inline_keyboard": [
                    [{"text": "💻 Dasturlash va IT yordam", "callback_data": "reg_purpose:IT va Dasturlash"}],
                    [{"text": "🤖 AI Suhbat va Tadqiqot", "callback_data": "reg_purpose:AI Suhbat"}],
                    [{"text": "📚 O'qish va Ish", "callback_data": "reg_purpose:O'qish va Ish"}],
                ]
            }
            await self.send_message(
                chat_id,
                "3-qadam: Botdan qaysi maqsadda foydalanmoqchisiz? Tugmani tanlang yoki yozib yuboring:",
                reply_markup={"remove_keyboard": True},
            )
            await self.send_message(chat_id, "Yo'nalishni tanlang:", reply_markup=purpose_kb)
            return True

        if step == "awaiting_purpose":
            purpose = text[:160] if text else "Umumiy"
            updated = await self.db.upsert_telegram_user(
                uid, chat_id, purpose=purpose, status="pending", reg_step="none"
            )
            await self.send_message(
                chat_id,
                "✅ Arizangiz muvaffaqiyatli yuborildi!\n\n"
                "Admin arizangizni tasdiqlashi bilan sizga xabar beriladi.",
                reply_markup={
                    "inline_keyboard": [[{"text": "🔄 Holatni tekshirish", "callback_data": "reg:check"}]]
                },
            )
            await self._notify_admins_new_registration(updated)
            return True

        return False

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

    async def _ensure_user_record(self, chat_id: str, user_id: str, username: str, first_name: str) -> dict[str, Any]:
        existing = await self.db.get_telegram_user(user_id)
        if self.is_admin(user_id):
            if not existing or existing.get("role") != "admin" or existing.get("status") != "approved":
                return await self.db.upsert_telegram_user(
                    user_id,
                    chat_id,
                    username=username,
                    full_name=first_name or (existing or {}).get("full_name", "Admin"),
                    role="admin",
                    status="approved",
                    reg_step="none",
                )
            return existing

        if existing:
            return existing
        return await self.db.upsert_telegram_user(
            user_id,
            chat_id,
            username=username,
            full_name=first_name,
            role="user",
            status="unregistered",
            reg_step="none",
        )

    # --- Callback Query Handler ---
    async def _handle_callback_query(self, callback: dict[str, Any]) -> None:
        cb_id = callback.get("id", "")
        sender = callback.get("from") or {}
        message = callback.get("message") or {}
        chat_id = str((message.get("chat") or {}).get("id", ""))
        msg_id = message.get("message_id")
        user_id = str(sender.get("id", ""))
        username = sender.get("username") or ""
        first_name = sender.get("first_name") or ""
        data = str(callback.get("data", ""))

        user = await self._ensure_user_record(chat_id, user_id, username, first_name)
        is_adm = user.get("role") == "admin"

        async def ack(txt: str = "", alert: bool = False) -> None:
            try:
                await self._api_call(
                    "answerCallbackQuery",
                    {"callback_query_id": cb_id, "text": txt, "show_alert": alert},
                )
            except Exception:
                pass

        # Registration callbacks (available to unregistered/pending users)
        if data == "reg:start":
            if user.get("status") == "approved":
                await ack("Siz allaqachon ro'yxatdan o'tgansiz!")
                await self._send_main_menu(chat_id, user, edit_msg_id=msg_id)
                return
            if user.get("status") == "blocked":
                await ack("Siz bloklangansiz.", alert=True)
                return
            await self.db.upsert_telegram_user(user_id, chat_id, username=username, reg_step="awaiting_name")
            await ack("Ro'yxatdan o'tish boshlandi")
            await self.send_message(chat_id, "📝 Ro'yxatdan o'tish (1/3)\n\n✍️ Ism va familiyangizni yozing:")
            return

        if data.startswith("reg_purpose:"):
            purpose = data.split(":", 1)[1]
            updated = await self.db.upsert_telegram_user(
                user_id, chat_id, purpose=purpose, status="pending", reg_step="none"
            )
            await ack("Ariza yuborildi!")
            await self.edit_message_text(
                chat_id,
                msg_id,
                f"✅ Arizangiz adminga yuborildi!\nMaqsad: {purpose}\n\nAdmin tasdiqlashini kuting.",
                reply_markup={"inline_keyboard": [[{"text": "🔄 Holatni tekshirish", "callback_data": "reg:check"}]]},
            )
            await self._notify_admins_new_registration(updated)
            return

        if data == "reg:check":
            st = user.get("status")
            if st == "approved":
                await ack("Tasdiqlandi!")
                await self.send_message(
                    chat_id,
                    "🎉 Tabriklaymiz! Arizangiz tasdiqlandi.",
                    reply_markup=self._reply_keyboard(is_adm),
                )
                await self._send_main_menu(chat_id, user)
            elif st == "pending":
                await ack("Hali ko'rib chiqilmoqda...", alert=True)
            else:
                await ack(f"Holat: {st}", alert=True)
            return

        if data == "menu:about":
            await ack()
            await self.send_message(
                chat_id,
                "⚡ ARGON AGENT — Shaxsiy avtonom AI yordamchi.\n"
                "Dasturlash, IT muammolar, server diagnostikasi va AI suhbatlar uchun mo'ljallangan.\n"
                "Foydalanish uchun ro'yxatdan o'ting.",
            )
            return

        # Tool approval callbacks (Admin only)
        if data.startswith("approve:") or data.startswith("reject:"):
            if not is_adm:
                await ack("Faqat Admin tasdiqlay oladi!", alert=True)
                return
            action, approval_id = data.split(":", 1)
            approved = action == "approve"
            ok = self.orchestrator.resolve_approval(
                approval_id,
                approved=approved,
                note="Approved via Telegram" if approved else "Rejected via Telegram",
            )
            status_txt = "✅ Tasdiqlandi" if approved else "❌ Rad etildi"
            await ack(status_txt if ok else "Muddati tugagan")
            await self.send_message(chat_id, f"Amal holati: {status_txt}.")
            return

        # Require approved status for all remaining callbacks
        if user.get("status") != "approved":
            await ack("Avval ro'yxatdan o'ting va tasdiqni kuting.", alert=True)
            return

        # Main menu callbacks
        if data == "menu:home":
            await ack()
            await self._send_main_menu(chat_id, user, edit_msg_id=msg_id)
            return

        if data == "menu:chat":
            await ack("Savolingizni yozing!")
            await self.send_message(chat_id, "💬 Istalgan savolingiz yoki kodingizni yozib yuboring (men eslab qolaman):")
            return

        if data == "menu:new":
            conv = await self.db.create_conversation(title=f"Telegram ({user.get('full_name') or username})", source="telegram")
            self._telegram_conv_map[chat_id] = conv["id"]
            await ack("Yangi suhbat ochildi")
            await self.send_message(chat_id, "🆕 Yangi suhbat boshlandi. Endi savolingizni yozing:")
            return

        if data == "menu:status":
            await ack()
            await self.edit_message_text(
                chat_id,
                msg_id,
                await self._build_status_text(),
                reply_markup={"inline_keyboard": [[{"text": "⬅️ Orqaga", "callback_data": "menu:home"}]]},
            )
            return

        if data == "menu:profile":
            await ack()
            profile_txt = (
                f"👤 Sizning Profilingiz\n\n"
                f"• Ism: {user.get('full_name') or '-'}\n"
                f"• Username: @{user.get('username') or '-'}\n"
                f"• ID: {user.get('user_id')}\n"
                f"• Rol: {'👑 Admin' if is_adm else '👤 Foydalanuvchi'}\n"
                f"• Holat: {user.get('status')}\n"
                f"• Yuborilgan xabarlar: {user.get('message_count', 0)}"
            )
            await self.edit_message_text(
                chat_id,
                msg_id,
                profile_txt,
                reply_markup={"inline_keyboard": [[{"text": "⬅️ Orqaga", "callback_data": "menu:home"}]]},
            )
            return

        if data == "menu:help":
            await ack()
            help_txt = (
                "ℹ️ Yordam va Buyruqlar:\n\n"
                "/start — Asosiy menyu\n"
                "/new — Yangi suhbat boshlash\n"
                "/status — Server va AI holati\n"
                "/profile — Mening profilim\n"
                "/stop — Faol vazifani to'xtatish\n"
            )
            if is_adm:
                help_txt += "/diag — Server/PC diagnostikasi\n/admin — Admin panel\n"
            await self.edit_message_text(
                chat_id,
                msg_id,
                help_txt,
                reply_markup={"inline_keyboard": [[{"text": "⬅️ Orqaga", "callback_data": "menu:home"}]]},
            )
            return

        # Admin-only callbacks
        if not is_adm:
            await ack("Bu bo'lim faqat Admin uchun.", alert=True)
            return

        if data == "menu:models":
            await ack()
            await self._send_models_menu(chat_id, edit_msg_id=msg_id)
            return

        if data.startswith("setmode:"):
            mode = data.split(":", 1)[1]
            if mode in ("auto", "cloud", "local"):
                await self.db.update_settings({"ai_mode": mode})
                await ack(f"Rejim: {mode.upper()}")
                await self._send_models_menu(chat_id, edit_msg_id=msg_id)
            return

        if data.startswith("setmodel:"):
            model_id = data.split(":", 1)[1]
            await self.db.update_settings({"active_cloud_model": model_id})
            await ack(f"Model: {model_id}")
            await self._send_models_menu(chat_id, edit_msg_id=msg_id)
            return

        if data == "menu:diag":
            await ack("Diagnostika olinmoqda...")
            hw = await get_system_metrics(include_gpu_details=True)
            diag_txt = (
                f"🖥 Tizim Diagnostikasi:\n\n"
                f"• OS: {hw['os']} {hw['os_release']}\n"
                f"• CPU: {hw['cpu_percent']}% ({hw['cpu_cores_logical']} oqim)\n"
                f"• RAM: {hw['ram_used_gb']}/{hw['ram_total_gb']} GB ({hw['ram_percent']}%)\n"
                f"• Disk bo'sh: {hw['disk_free_gb']} / {hw['disk_total_gb']} GB\n"
                f"• GPU: {hw['gpu'].get('name', 'N/A')}"
            )
            await self.edit_message_text(
                chat_id,
                msg_id,
                diag_txt,
                reply_markup={"inline_keyboard": [[{"text": "⬅️ Orqaga", "callback_data": "menu:home"}]]},
            )
            return

        if data == "admin:home":
            await ack()
            await self._send_admin_panel(chat_id, edit_msg_id=msg_id)
            return

        if data == "admin:pending":
            await ack()
            pending = await self.db.list_telegram_users("pending")
            if not pending:
                await self.edit_message_text(
                    chat_id,
                    msg_id,
                    "⏳ Hozircha kutilayotgan arizalar yo'q.",
                    reply_markup={"inline_keyboard": [[{"text": "⬅️ Admin Panel", "callback_data": "admin:home"}]]},
                )
                return
            rows = []
            lines = ["⏳ Kutilayotgan arizalar:\n"]
            for u in pending[:10]:
                lines.append(f"• {u.get('full_name') or '-'} (@{u.get('username') or '-'}) — ID: {u['user_id']} | {u.get('purpose') or '-'}")
                rows.append(
                    [
                        {"text": f"✅ {u.get('full_name') or u['user_id']}", "callback_data": f"admin_act:approve:{u['user_id']}"},
                        {"text": "❌ Rad", "callback_data": f"admin_act:reject:{u['user_id']}"},
                        {"text": "🚫 Blok", "callback_data": f"admin_act:block:{u['user_id']}"},
                    ]
                )
            rows.append([{"text": "⬅️ Admin Panel", "callback_data": "admin:home"}])
            await self.edit_message_text(chat_id, msg_id, "\n".join(lines), reply_markup={"inline_keyboard": rows})
            return

        if data == "admin:users":
            await ack()
            users = await self.db.list_telegram_users()
            lines = [f"👥 Ro'yxatdan o'tgan foydalanuvchilar ({len(users)}):\n"]
            rows = []
            for u in users[:12]:
                st_icon = "👑" if u["role"] == "admin" else ("✅" if u["status"] == "approved" else ("⏳" if u["status"] == "pending" else "🚫"))
                lines.append(f"{st_icon} {u.get('full_name') or '-'} (@{u.get('username') or '-'}) | ID: {u['user_id']} | {u['status']} | xabar: {u.get('message_count', 0)}")
                if u["role"] != "admin":
                    if u["status"] == "approved":
                        rows.append([{"text": f"🚫 Bloklash: {u.get('full_name') or u['user_id']}", "callback_data": f"admin_act:block:{u['user_id']}"}])
                    else:
                        rows.append([{"text": f"✅ Ruxsat berish: {u.get('full_name') or u['user_id']}", "callback_data": f"admin_act:approve:{u['user_id']}"}])
            rows.append([{"text": "⬅️ Admin Panel", "callback_data": "admin:home"}])
            await self.edit_message_text(chat_id, msg_id, "\n".join(lines), reply_markup={"inline_keyboard": rows})
            return

        if data.startswith("admin_act:"):
            _, action, target_uid = data.split(":", 2)
            target_user = await self.db.get_telegram_user(target_uid)
            if not target_user:
                await ack("Foydalanuvchi topilmadi", alert=True)
                return
            if action == "approve":
                await self.db.upsert_telegram_user(target_uid, target_user["chat_id"], status="approved", reg_step="none")
                await ack("Tasdiqlandi!")
                try:
                    await self.send_message(
                        target_user["chat_id"],
                        "🎉 Tabriklaymiz! Admin arizangizni tasdiqladi. Endi botdan foydalanishingiz mumkin!",
                        reply_markup=self._reply_keyboard(False),
                    )
                    await self._send_main_menu(target_user["chat_id"], {**target_user, "status": "approved"})
                except Exception:
                    pass
            elif action == "reject":
                await self.db.upsert_telegram_user(target_uid, target_user["chat_id"], status="rejected", reg_step="none")
                await ack("Rad etildi")
                try:
                    await self.send_message(target_user["chat_id"], "❌ Kechirasiz, arizangiz admin tomonidan rad etildi.")
                except Exception:
                    pass
            elif action == "block":
                await self.db.upsert_telegram_user(target_uid, target_user["chat_id"], status="blocked", reg_step="none")
                await ack("Bloklandi")
                try:
                    await self.send_message(target_user["chat_id"], "🚫 Sizning botga kirishingiz admin tomonidan cheklandi.")
                except Exception:
                    pass
            await self._send_admin_panel(chat_id, edit_msg_id=msg_id)
            return

        if data == "admin:stats":
            await ack()
            users = await self.db.list_telegram_users()
            approved = sum(1 for u in users if u["status"] == "approved")
            pending = sum(1 for u in users if u["status"] == "pending")
            blocked = sum(1 for u in users if u["status"] == "blocked")
            total_msgs = sum(int(u.get("message_count", 0)) for u in users)
            stats_txt = (
                f"📈 Bot Statistikasi:\n\n"
                f"• Jami foydalanuvchilar: {len(users)}\n"
                f"• Tasdiqlangan: {approved}\n"
                f"• Kutilayotgan: {pending}\n"
                f"• Bloklangan: {blocked}\n"
                f"• Jami qayta ishlangan xabarlar: {total_msgs}\n\n"
                + await self._build_status_text()
            )
            await self.edit_message_text(
                chat_id,
                msg_id,
                stats_txt,
                reply_markup={"inline_keyboard": [[{"text": "⬅️ Admin Panel", "callback_data": "admin:home"}]]},
            )
            return

        if data == "admin:broadcast":
            self._admin_awaiting_broadcast.add(user_id)
            await ack()
            await self.send_message(
                chat_id,
                "📢 Barcha tasdiqlangan foydalanuvchilarga yuboriladigan xabarni yozing\n(bekor qilish uchun /cancel yozing):",
            )
            return

        if data == "admin:logs":
            await ack()
            logs = await self.db.list_telegram_logs(10)
            lines = ["📋 So'nggi 10 ta Telegram logi:\n"]
            for lg in logs:
                ok_str = "✅" if lg["authorized"] else "⛔"
                lines.append(f"{ok_str} @{lg['username'] or lg['user_id']}: {lg['message_text'][:50]}")
            await self.edit_message_text(
                chat_id,
                msg_id,
                "\n".join(lines) if len(lines) > 1 else "Loglar bo'sh.",
                reply_markup={"inline_keyboard": [[{"text": "⬅️ Admin Panel", "callback_data": "admin:home"}]]},
            )
            return

    # --- Message Handler ---
    async def _handle_message(self, message: dict[str, Any]) -> None:
        chat = message.get("chat") or {}
        sender = message.get("from") or {}
        chat_id = str(chat.get("id", ""))
        user_id = str(sender.get("id", ""))
        username = sender.get("username") or ""
        first_name = sender.get("first_name") or "User"
        text = (message.get("text") or message.get("caption") or "").strip()
        contact = message.get("contact")

        if not chat_id or not user_id:
            return

        user = await self._ensure_user_record(chat_id, user_id, username, first_name)
        is_adm = user.get("role") == "admin"

        # Handle active Admin broadcast input
        if is_adm and user_id in self._admin_awaiting_broadcast:
            self._admin_awaiting_broadcast.discard(user_id)
            if text.lower() in ("/cancel", "bekor"):
                await self.send_message(chat_id, "Broadcast bekor qilindi.")
                return
            users = await self.db.list_telegram_users("approved")
            sent = 0
            for u in users:
                if u["chat_id"] == chat_id:
                    continue
                try:
                    await self.send_message(u["chat_id"], f"📢 Admin xabari:\n\n{text}")
                    sent += 1
                except Exception:
                    pass
            await self.send_message(chat_id, f"✅ Xabar {sent} ta foydalanuvchiga yuborildi.")
            return

        # Handle ongoing registration steps
        if user.get("reg_step", "none") != "none":
            handled = await self._handle_registration_step(user, chat_id, text, contact)
            if handled:
                return

        # Check access status
        status = user.get("status", "unregistered")
        if status == "blocked":
            await self.db.record_telegram_log(chat_id, user_id, username or first_name, False, text, "Blocked user")
            await self.send_message(chat_id, "🚫 Kechirasiz, sizning hisobingiz admin tomonidan bloklangan.")
            return

        if status in ("unregistered", "rejected"):
            await self.db.record_telegram_log(chat_id, user_id, username or first_name, False, text or "[start]", "Registration offered")
            welcome_kb = {
                "inline_keyboard": [
                    [{"text": "📝 Ro'yxatdan o'tish", "callback_data": "reg:start"}],
                    [{"text": "ℹ️ Bot haqida", "callback_data": "menu:about"}],
                ]
            }
            await self.send_message(
                chat_id,
                f"👋 Assalomu alaykum, {first_name}!\n\n"
                "Bu **ARGON AGENT** shaxsiy AI yordamchisi.\n"
                "Botdan foydalanish uchun qisqa ro'yxatdan o'ting va admin tasdiqlashini kuting:",
                reply_markup=welcome_kb,
            )
            return

        if status == "pending":
            await self.send_message(
                chat_id,
                "⏳ Sizning ro'yxatdan o'tish arizangiz admin tomonidan ko'rib chiqilmoqda.",
                reply_markup={"inline_keyboard": [[{"text": "🔄 Holatni tekshirish", "callback_data": "reg:check"}]]},
            )
            return

        # Approved user or Admin
        if not self.check_rate_limit(chat_id):
            await self.send_message(chat_id, "⚠️ So'rovlar limiti oshib ketdi. Biroz kuting.")
            return

        await self.db.increment_telegram_user_messages(user_id)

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

        # Shortcut buttons from Reply Keyboard & Slash commands
        if lower in ("/start", "/menu", "🏠 asosiy menyu"):
            await self.send_message(
                chat_id,
                "⚡ ARGON AGENT menyusi tayyor.",
                reply_markup=self._reply_keyboard(is_adm),
            )
            await self._send_main_menu(chat_id, user)
            await self.db.record_telegram_log(chat_id, user_id, username or first_name, True, text, "Main menu shown")
            return

        if lower in ("/help", "ℹ️ yordam"):
            help_msg = (
                "ℹ️ ARGON AGENT Buyruqlari:\n\n"
                "/start — Asosiy menyu\n"
                "/status — Internet va AI rejim holati\n"
                "/new — Yangi suhbat boshlash\n"
                "/profile — Shaxsiy profil\n"
                "/stop — Faol vazifani to'xtatish\n"
            )
            if is_adm:
                help_msg += "/diag — Kompyuter/Server diagnostikasi\n/models — Modellar va rejimlar\n/admin — Admin Panel\n"
            await self.send_message(chat_id, help_msg, reply_markup=self._reply_keyboard(is_adm))
            return

        if lower in ("/status", "📊 holat"):
            msg = await self._build_status_text()
            await self.send_message(chat_id, msg)
            await self.db.record_telegram_log(chat_id, user_id, username or first_name, True, text, msg)
            return

        if lower in ("/profile", "👤 profilim"):
            profile_txt = (
                f"👤 Sizning Profilingiz\n"
                f"• Ism: {user.get('full_name') or first_name}\n"
                f"• Rol: {'👑 Admin' if is_adm else '👤 Foydalanuvchi'}\n"
                f"• Xabarlar soni: {int(user.get('message_count', 0)) + 1}"
            )
            await self.send_message(chat_id, profile_txt)
            return

        if lower in ("/new", "🆕 yangi suhbat"):
            conv = await self.db.create_conversation(title=f"Telegram ({first_name})", source="telegram")
            self._telegram_conv_map[chat_id] = conv["id"]
            await self.send_message(chat_id, "🆕 Yangi suhbat boshlandi. Savolingizni yozing!")
            return

        if lower == "/stop":
            tid = self._active_chat_tasks.get(chat_id)
            if tid:
                self.orchestrator.request_cancel(tid)
                await self.send_message(chat_id, "⏹ Faol vazifa to'xtatildi.")
            else:
                await self.send_message(chat_id, "Hozirda bajarilayotgan vazifa yo'q.")
            return

        # Admin-only shortcuts
        if lower in ("/admin", "👑 admin panel"):
            if not is_adm:
                await self.send_message(chat_id, "⛔ Bu bo'lim faqat Admin uchun.")
                return
            await self._send_admin_panel(chat_id)
            return

        if lower in ("/models", "🤖 rejim / model"):
            if not is_adm:
                await self.send_message(chat_id, "⛔ Rejimni faqat Admin o'zgartira oladi.")
                return
            await self._send_models_menu(chat_id)
            return

        if lower == "/diag":
            if not is_adm:
                await self.send_message(chat_id, "⛔ Tizim diagnostikasi faqat Admin uchun.")
                return
            hw = await get_system_metrics(include_gpu_details=True)
            msg = (
                f"🖥 Tizim diagnostikasi:\n"
                f"• OS: {hw['os']} {hw['os_release']}\n"
                f"• CPU: {hw['cpu_percent']}% ({hw['cpu_cores_logical']} oqim)\n"
                f"• RAM: {hw['ram_used_gb']}/{hw['ram_total_gb']} GB ({hw['ram_percent']}%)\n"
                f"• Disk bo'sh: {hw['disk_free_gb']} / {hw['disk_total_gb']} GB\n"
                f"• GPU: {hw['gpu'].get('name', 'N/A')}"
            )
            await self.send_message(chat_id, msg)
            return

        if lower.startswith("/mode "):
            if not is_adm:
                await self.send_message(chat_id, "⛔ AI rejimini faqat Admin o'zgartira oladi.")
                return
            mode = lower.split(" ", 1)[1].strip()
            if mode in ("auto", "local", "cloud"):
                await self.db.update_settings({"ai_mode": mode})
                await self.send_message(chat_id, f"✅ AI rejimi '{mode}' ga o'zgartirildi.")
            else:
                await self.send_message(chat_id, "Noto'g'ri rejim. Tanlang: auto, local yoki cloud.")
            return

        # AI Chat / Agent execution
        conv_id = self._telegram_conv_map.get(chat_id)
        if not conv_id:
            conv = await self.db.create_conversation(
                title=f"Telegram ({user.get('full_name') or username or first_name})", source="telegram"
            )
            conv_id = conv["id"]
            self._telegram_conv_map[chat_id] = conv_id

        try:
            await self._api_call("sendChatAction", {"chat_id": chat_id, "action": "typing"})
        except Exception:
            pass

        async def _on_task_started(task_id: str) -> None:
            self._active_chat_tasks[chat_id] = task_id

        async def _on_approval_request(ev: dict[str, Any]) -> None:
            args_preview = json.dumps(ev.get("arguments", {}), ensure_ascii=False)[:400]
            prompt_text = (
                f"⚠️ Tasdiqlash kerak ({str(ev.get('risk_level', 'medium')).upper()}):\n"
                f"• Vosita: {ev.get('tool')}\n"
                f"• Sabab: {ev.get('reason')}\n"
                f"• Parametrlar: {args_preview}"
            )
            keyboard = {
                "inline_keyboard": [
                    [
                        {"text": "✅ Tasdiqlash", "callback_data": f"approve:{ev['approval_id']}"},
                        {"text": "❌ Rad etish", "callback_data": f"reject:{ev['approval_id']}"},
                    ]
                ]
            }
            await self.send_message(chat_id, prompt_text, reply_markup=keyboard)

        try:
            result = await self.orchestrator.run_oneshot_for_telegram(
                conv_id,
                text,
                attachments=attachments,
                on_approval_request=_on_approval_request if is_adm else None,
                on_task_started=_on_task_started,
                execute_tools_flag=is_adm,
            )
            reply = result.get("reply") or "Vazifa bajarildi."
            await self.send_message(chat_id, reply)
            await self.db.record_telegram_log(chat_id, user_id, username or first_name, True, text, reply)
        except Exception as exc:
            err_text = f"Xatolik yuz berdi: {exc}"
            await self.send_message(chat_id, err_text)
            await self.db.record_telegram_log(chat_id, user_id, username or first_name, True, text, err_text)
        finally:
            self._active_chat_tasks.pop(chat_id, None)

    async def handle_update(self, update: dict[str, Any]) -> None:
        if "callback_query" in update:
            await self._handle_callback_query(update["callback_query"])
            return
        message = update.get("message") or update.get("channel_post")
        if not message:
            return
        task = asyncio.create_task(self._handle_message(message))
        self._worker_tasks.add(task)
        task.add_done_callback(self._worker_tasks.discard)

    async def process_webhook_update(self, update: dict[str, Any], secret_header: str = "") -> bool:
        """Validate webhook secret and dispatch incoming Telegram update."""
        if secret_header != self.webhook_secret():
            return False
        await self.handle_update(update)
        return True

    async def _seed_admins(self) -> None:
        for admin_id in self.admin_user_ids():
            existing = await self.db.get_telegram_user(admin_id)
            if not existing:
                await self.db.upsert_telegram_user(
                    admin_id, admin_id, full_name="Admin", role="admin", status="approved", reg_step="none"
                )

    async def _setup_webhook_mode(self, external_url: str) -> None:
        try:
            await self._seed_admins()
            me = await self._api_call("getMe")
            self.bot_username = me.get("result", {}).get("username", "")
            hook_url = f"{external_url.rstrip('/')}/api/telegram/webhook"
            await self._api_call(
                "setWebhook",
                {
                    "url": hook_url,
                    "secret_token": self.webhook_secret(),
                    "allowed_updates": ["message", "callback_query"],
                },
            )
            self.webhook_url = hook_url
            self.mode = "webhook"
            self.running = True
            self.last_error = ""
            logger.info("Telegram bot webhook active: %s (@%s)", hook_url, self.bot_username)
        except Exception as exc:
            self.last_error = str(exc)
            self.running = False
            self.mode = "stopped"
            logger.warning("Telegram webhook setup failed: %s", exc)

    async def _poll_loop(self) -> None:
        self.running = True
        self.mode = "polling"
        self.last_error = ""
        try:
            await self._seed_admins()
            await self._api_call("deleteWebhook", {"drop_pending_updates": False})
            me = await self._api_call("getMe")
            self.bot_username = me.get("result", {}).get("username", "")
            logger.info("Telegram bot polling connected as @%s", self.bot_username)
        except Exception as exc:
            self.last_error = str(exc)
            self.running = False
            self.mode = "stopped"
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
                    await self.handle_update(upd)
                self.last_error = ""
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.last_error = str(exc)
                await asyncio.sleep(5)

        self.running = False
        self.mode = "stopped"

    def start(self) -> None:
        s = get_settings()
        if not s.telegram_enabled or not self._is_token_configured():
            return
        external_url = os.environ.get("RENDER_EXTERNAL_URL", "").strip()
        if external_url:
            if self._task is None or self._task.done():
                self._task = asyncio.create_task(self._setup_webhook_mode(external_url))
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
        self.mode = "stopped"
