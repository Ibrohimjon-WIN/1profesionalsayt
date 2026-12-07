"""Autonomous planning, confirmation, execution, and reporting engine for ARGON AGENT."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from app.database.db import DatabaseManager
from app.security.policy import evaluate_tool_permission
from app.services.ai_router import AIRouter
from app.services.connectivity import ConnectivityMonitor
from app.tools.registry import TOOL_DESCRIPTIONS, execute_tool

logger = logging.getLogger("argon.agent")

SYSTEM_PROMPT = """You are ARGON AGENT, a professional autonomous AI desktop assistant and senior IT/programming engineer.

Core principles:
1. Be short, accurate, clear, and direct. No filler, no invented facts, no false claims.
2. Automatically respond in the user's language (Uzbek if the user writes in Uzbek, English if English, etc.).
3. NEVER claim to have accessed online data while OFFLINE. If offline, state clearly what is offline.
4. Specialize strongly in Python, JavaScript/TypeScript, HTML/CSS, React, FastAPI, APIs, Networking, Linux, Kali Linux (authorized/defensive/educational), Windows troubleshooting, Databases, and Git/GitHub.
5. For computer tasks, only report actions as done if tool execution actually succeeded. If an operation fails, report the real reason briefly.
"""

PLANNER_PROMPT = """You are ARGON AGENT's tool-planning module.
Analyze the user's request and decide whether computer/web tools are needed.
Available tools:
{tools_json}

Current environment:
- Connectivity: {connectivity_mode}
- Active OS: Windows/Cross-platform (Desktop alias: "Desktop", Documents alias: "Documents")

Rules:
- If the user is just asking a question, greeting, coding explanation, or general chat that does NOT require modifying files, searching the PC, opening apps, running commands, or live web research, return:
  {{"needs_tools": false, "steps": []}}
- If tools ARE needed, return a concise JSON object ONLY (no markdown prose around it):
  {{
    "needs_tools": true,
    "goal": "short description of goal",
    "steps": [
      {{"tool": "tool_name", "arguments": {{...}}, "description": "short step description"}}
    ]
  }}
- When offline, NEVER schedule web_search or fetch_webpage.
- For "create a folder named X on the desktop", use tool "create_folder" with {{"path": "Desktop/X"}}.
- For "open Visual Studio Code", use tool "open_application" with {{"name": "Visual Studio Code"}}.
- For "find all Python files", use tool "search_files" with {{"directory": "home", "extension": "py"}}.
"""


@dataclass
class PendingApproval:
    approval_id: str
    task_id: str
    conversation_id: str
    tool_name: str
    arguments: dict[str, Any]
    reason: str
    risk_level: str
    event: asyncio.Event = field(default_factory=asyncio.Event)
    approved: bool = False
    note: str = ""


class AgentOrchestrator:
    """Coordinates intent analysis, planning, security checks, execution, and streaming."""

    def __init__(
        self,
        db: DatabaseManager,
        router: AIRouter,
        connectivity: ConnectivityMonitor,
    ) -> None:
        self.db = db
        self.router = router
        self.connectivity = connectivity
        self.active_tasks: dict[str, asyncio.Task[Any]] = {}
        self.cancel_flags: dict[str, bool] = {}
        self.pending_approvals: dict[str, PendingApproval] = {}

    def request_cancel(self, task_id: str) -> bool:
        """Signal cancellation for a running task (STOP button)."""
        self.cancel_flags[task_id] = True
        task = self.active_tasks.get(task_id)
        if task and not task.done():
            task.cancel()
            return True
        # Also unblock any pending approval
        for app_obj in self.pending_approvals.values():
            if app_obj.task_id == task_id and not app_obj.event.is_set():
                app_obj.approved = False
                app_obj.note = "Cancelled by user"
                app_obj.event.set()
        return task_id in self.cancel_flags

    def resolve_approval(self, approval_id: str, approved: bool, note: str = "") -> bool:
        item = self.pending_approvals.get(approval_id)
        if not item:
            return False
        item.approved = approved
        item.note = note
        item.event.set()
        return True

    def _heuristic_quick_plan(self, user_text: str) -> dict[str, Any] | None:
        """Deterministic fallback planner for common desktop commands (works even with small local models)."""
        text = user_text.strip()
        lower = text.lower()

        # Open Visual Studio Code
        if any(p in lower for p in ("open visual studio code", "open vscode", "open vs code", "vs code ni och", "vscode ni och")):
            return {
                "needs_tools": True,
                "goal": "Open Visual Studio Code",
                "steps": [{"tool": "open_application", "arguments": {"name": "Visual Studio Code"}, "description": "Launch Visual Studio Code"}],
            }

        # Create folder on desktop
        m_en = re.search(r"create (?:a )?folder (?:named |called )?[\"']?([^\"'\n]+?)[\"']? on (?:the )?desktop", text, re.I)
        if m_en:
            folder = m_en.group(1).strip()
            return {
                "needs_tools": True,
                "goal": f"Create folder {folder} on Desktop",
                "steps": [{"tool": "create_folder", "arguments": {"path": f"Desktop/{folder}"}, "description": f"Create folder {folder} on Desktop"}],
            }

        m_uz = re.search(r"(?:ish stolida|desktopda)\s+[\"']?([^\"'\n]+?)[\"']?\s+(?:nomli\s+)?(?:papka|folder)\s+(?:yarat|och)", text, re.I)
        if m_uz:
            folder = m_uz.group(1).strip()
            return {
                "needs_tools": True,
                "goal": f"Desktopda {folder} papkasini yaratish",
                "steps": [{"tool": "create_folder", "arguments": {"path": f"Desktop/{folder}"}, "description": f"Create folder {folder} on Desktop"}],
            }

        # System diagnostics
        if any(p in lower for p in ("system diagnostics", "check cpu", "check ram", "tizim holatini tekshir")):
            return {
                "needs_tools": True,
                "goal": "Run system diagnostics",
                "steps": [{"tool": "system_diagnostics", "arguments": {}, "description": "Collect hardware and system diagnostics"}],
            }

        # Find all Python files
        if any(p in lower for p in ("find all python files", "barcha python fayllarni top")):
            return {
                "needs_tools": True,
                "goal": "Find Python files on computer",
                "steps": [{"tool": "search_files", "arguments": {"directory": "home", "extension": "py", "max_results": 80}, "description": "Search for .py files"}],
            }

        return None

    async def _build_plan(
        self,
        user_text: str,
        requested_mode: str | None,
        requested_model: str | None,
        app_settings: dict[str, Any],
    ) -> dict[str, Any]:
        heuristic = self._heuristic_quick_plan(user_text)
        if heuristic:
            return heuristic

        # Quick check if message looks purely conversational
        action_hints = (
            "open", "create", "make", "delete", "remove", "rename", "move", "copy", "find",
            "search", "run", "execute", "git", "website", "browse", "organize", "folder", "file",
            "diagnostics", "close", "install", "och", "yarat", "o'chir", "top", "qidir", "ishga tushir",
            "papka", "fayl", "buyruq", "tekshir",
        )
        lower = user_text.lower()
        if not any(hint in lower for hint in action_hints):
            return {"needs_tools": False, "steps": []}

        tools_summary = json.dumps(TOOL_DESCRIPTIONS, ensure_ascii=False)
        prompt = PLANNER_PROMPT.format(
            tools_json=tools_summary,
            connectivity_mode="ONLINE" if self.connectivity.is_online else "OFFLINE",
        )
        try:
            _, raw = await self.router.complete_chat(
                messages=[
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": user_text},
                ],
                requested_mode=requested_mode,
                requested_model=requested_model,
                app_settings=app_settings,
                temperature=0.0,
            )
            match = re.search(r"\{[\s\S]*\}", raw)
            if match:
                parsed = json.loads(match.group(0))
                if isinstance(parsed, dict) and parsed.get("needs_tools") and isinstance(parsed.get("steps"), list):
                    return parsed
        except Exception as exc:
            logger.debug("Planner skipped or returned non-JSON (%s); continuing with direct chat.", exc)
        return {"needs_tools": False, "steps": []}

    async def _build_conversation_messages(
        self,
        conversation_id: str,
        user_message: str,
        attachments: list[dict[str, Any]],
        app_settings: dict[str, Any],
        extra_system_context: str = "",
    ) -> list[dict[str, str]]:
        history = await self.db.get_messages(conversation_id, limit=24)
        memories = await self.db.list_memories() if app_settings.get("memory_enabled", True) else []

        conn_label = "ONLINE" if self.connectivity.is_online else "OFFLINE (No Internet)"
        sys_parts = [SYSTEM_PROMPT, f"\nCurrent connectivity state: {conn_label}."]
        if memories:
            mem_lines = [f"- [{m['category']}] {m['key']}: {m['value']}" for m in memories[:15]]
            sys_parts.append("Saved user preferences & memory:\n" + "\n".join(mem_lines))
        if extra_system_context:
            sys_parts.append(extra_system_context)

        messages: list[dict[str, str]] = [{"role": "system", "content": "\n".join(sys_parts)}]
        for msg in history[:-1]:  # Exclude the just-inserted current user message if already added
            if msg["role"] in ("user", "assistant"):
                messages.append({"role": msg["role"], "content": msg["content"]})

        full_user = user_message
        if attachments:
            att_texts = []
            for att in attachments:
                name = att.get("name", "file")
                content = att.get("content", "")
                if content:
                    att_texts.append(f"[Attached file: {name}]\n{content[:12000]}")
                elif att.get("path"):
                    att_texts.append(f"[Attached file path: {att['path']}]")
            if att_texts:
                full_user = f"{user_message}\n\n" + "\n\n".join(att_texts)

        messages.append({"role": "user", "content": full_user})
        return messages

    async def run_chat_stream(
        self,
        conversation_id: str,
        user_message: str,
        requested_mode: str | None = None,
        requested_model: str | None = None,
        attachments: list[dict[str, Any]] | None = None,
        allow_cloud_files: bool = False,
        execute_tools_flag: bool = True,
        source: str = "desktop",
        auto_approve_safe: bool = True,
    ) -> AsyncIterator[dict[str, Any]]:
        """Full agent workflow streamed as structured SSE events."""
        task_id = str(uuid.uuid4())
        self.cancel_flags[task_id] = False
        attachments = attachments or []
        app_settings = await self.db.get_all_settings()

        # Persist user message
        await self.db.add_message(
            conversation_id,
            "user",
            user_message,
            metadata={"source": source, "attachments": [a.get("name", "") for a in attachments]},
        )

        # Auto-title new conversation
        conv = await self.db.get_conversation(conversation_id)
        if conv and conv.get("title") in ("New Chat", "Yangi suhbat", "") and app_settings.get("auto_title_conversations", True):
            short_title = user_message.strip().splitlines()[0][:48]
            await self.db.update_conversation_title(conversation_id, short_title)

        yield {"type": "task_started", "task_id": task_id, "conversation_id": conversation_id}

        has_private_files = len(attachments) > 0
        try:
            # Verify AI route before starting
            route = await self.router.resolve_route(
                requested_mode, requested_model, app_settings, has_private_files, allow_cloud_files
            )
            if route.provider == "none":
                err_msg = route.reason
                await self.db.add_message(conversation_id, "assistant", err_msg, metadata={"error": True})
                yield {"type": "error", "message": err_msg}
                yield {"type": "done", "task_id": task_id}
                return

            yield {
                "type": "route",
                "provider": route.provider,
                "model": route.model,
                "online": self.connectivity.is_online,
                "reason": route.reason,
            }

            tool_results_summary: list[dict[str, Any]] = []
            plan: dict[str, Any] = {"needs_tools": False, "steps": []}

            if execute_tools_flag:
                yield {"type": "status", "message": "Analyzing request & planning..."}
                plan = await self._build_plan(user_message, requested_mode, requested_model, app_settings)

            if plan.get("needs_tools") and plan.get("steps"):
                await self.db.record_task(
                    task_id, conversation_id, source, user_message, plan, status="running"
                )
                yield {"type": "plan", "task_id": task_id, "plan": plan}

                permissions = app_settings.get("permissions", {})
                require_global = bool(app_settings.get("require_confirmation_for_sensitive", True))

                for idx, step in enumerate(plan["steps"]):
                    if self.cancel_flags.get(task_id):
                        await self.db.record_task(task_id, conversation_id, source, user_message, plan, status="cancelled")
                        yield {"type": "cancelled", "task_id": task_id}
                        return

                    tool_name = step.get("tool", "")
                    args = step.get("arguments") or {}
                    validation = evaluate_tool_permission(tool_name, args, permissions, require_global)

                    if not validation.allowed:
                        res = {"ok": False, "error": f"Blocked by security policy: {validation.reason}"}
                        await self.db.record_tool_log(task_id, tool_name, args, "blocked", "skipped", validation.reason)
                        tool_results_summary.append({"step": idx + 1, "tool": tool_name, "result": res})
                        yield {"type": "tool_result", "step": idx + 1, "tool": tool_name, "result": res}
                        continue

                    if validation.requires_confirmation:
                        approval_id = str(uuid.uuid4())
                        pending = PendingApproval(
                            approval_id=approval_id,
                            task_id=task_id,
                            conversation_id=conversation_id,
                            tool_name=tool_name,
                            arguments=args,
                            reason=validation.reason,
                            risk_level=validation.risk_level,
                        )
                        self.pending_approvals[approval_id] = pending
                        yield {
                            "type": "approval_required",
                            "approval_id": approval_id,
                            "task_id": task_id,
                            "tool": tool_name,
                            "arguments": args,
                            "reason": validation.reason,
                            "risk_level": validation.risk_level,
                        }
                        try:
                            await asyncio.wait_for(pending.event.wait(), timeout=180)
                        except asyncio.TimeoutError:
                            pending.approved = False
                            pending.note = "Approval timed out"
                        finally:
                            self.pending_approvals.pop(approval_id, None)

                        if not pending.approved or self.cancel_flags.get(task_id):
                            reason_txt = pending.note or "Rejected by user"
                            res = {"ok": False, "error": reason_txt}
                            await self.db.record_tool_log(task_id, tool_name, args, "rejected", "skipped", reason_txt)
                            tool_results_summary.append({"step": idx + 1, "tool": tool_name, "result": res})
                            yield {"type": "tool_result", "step": idx + 1, "tool": tool_name, "result": res}
                            continue

                    yield {"type": "tool_running", "step": idx + 1, "tool": tool_name, "arguments": args}
                    try:
                        res = await execute_tool(tool_name, args, is_online=self.connectivity.is_online)
                    except Exception as exc:
                        res = {"ok": False, "error": str(exc)}

                    exec_status = "success" if res.get("ok") else "failed"
                    await self.db.record_tool_log(
                        task_id,
                        tool_name,
                        args,
                        "approved" if validation.requires_confirmation else "allowed",
                        exec_status,
                        json.dumps(res, ensure_ascii=False)[:1500],
                    )
                    tool_results_summary.append({"step": idx + 1, "tool": tool_name, "result": res})
                    yield {"type": "tool_result", "step": idx + 1, "tool": tool_name, "result": res}

                await self.db.record_task(
                    task_id,
                    conversation_id,
                    source,
                    user_message,
                    plan,
                    status="completed",
                    result_summary=json.dumps(tool_results_summary, ensure_ascii=False)[:2000],
                )

            extra_ctx = ""
            if tool_results_summary:
                extra_ctx = (
                    "Executed tool results (base your final report strictly on these actual outputs):\n"
                    + json.dumps(tool_results_summary, ensure_ascii=False, indent=2)[:12000]
                )

            messages = await self._build_conversation_messages(
                conversation_id, user_message, attachments, app_settings, extra_system_context=extra_ctx
            )

            # Re-verify route if tool execution used files or took time
            selected_route, token_stream = await self.router.stream_chat(
                messages=messages,
                requested_mode=requested_mode,
                requested_model=requested_model,
                app_settings=app_settings,
                has_private_files=has_private_files,
                allow_cloud_files=allow_cloud_files,
            )

            full_reply_parts: list[str] = []
            async for token in token_stream:
                if self.cancel_flags.get(task_id):
                    break
                full_reply_parts.append(token)
                yield {"type": "token", "content": token}

            full_reply = "".join(full_reply_parts).strip()
            if self.cancel_flags.get(task_id) and not full_reply:
                full_reply = "[Stopped by user]"

            await self.db.add_message(
                conversation_id,
                "assistant",
                full_reply,
                metadata={
                    "provider": selected_route.provider,
                    "model": selected_route.model,
                    "fallback_used": selected_route.fallback_used,
                    "tools_used": [t["tool"] for t in tool_results_summary],
                },
            )
            await self.db.update_conversation_title(
                conversation_id,
                (await self.db.get_conversation(conversation_id) or {}).get("title", "Chat"),
                model_used=selected_route.model,
            )

            yield {
                "type": "done",
                "task_id": task_id,
                "provider": selected_route.provider,
                "model": selected_route.model,
                "fallback_used": selected_route.fallback_used,
                "cancelled": bool(self.cancel_flags.get(task_id)),
            }

        except asyncio.CancelledError:
            await self.db.record_task(task_id, conversation_id, source, user_message, {}, status="cancelled")
            yield {"type": "cancelled", "task_id": task_id}
        except Exception as exc:
            logger.exception("Agent execution failed")
            err = f"Error: {exc}"
            await self.db.add_message(conversation_id, "assistant", err, metadata={"error": True})
            yield {"type": "error", "message": err}
            yield {"type": "done", "task_id": task_id}
        finally:
            self.cancel_flags.pop(task_id, None)

    async def run_oneshot_for_telegram(
        self,
        conversation_id: str,
        user_message: str,
        attachments: list[dict[str, Any]] | None = None,
        on_approval_request: Any | None = None,
        on_task_started: Any | None = None,
        execute_tools_flag: bool = True,
    ) -> dict[str, Any]:
        """Run agent turn for Telegram bot with interactive approval support."""
        tokens: list[str] = []
        approvals_needed: list[dict[str, Any]] = []
        errors: list[str] = []
        tools_used: list[str] = []

        async for event in self.run_chat_stream(
            conversation_id=conversation_id,
            user_message=user_message,
            attachments=attachments or [],
            execute_tools_flag=execute_tools_flag,
            source="telegram",
        ):
            etype = event.get("type")
            if etype == "task_started" and on_task_started:
                await on_task_started(event.get("task_id", ""))
            elif etype == "token":
                tokens.append(event.get("content", ""))
            elif etype == "approval_required":
                approvals_needed.append(event)
                if on_approval_request is not None:
                    await on_approval_request(event)
                else:
                    self.resolve_approval(
                        event["approval_id"],
                        approved=False,
                        note="Requires confirmation from Desktop UI",
                    )
            elif etype == "tool_result":
                tools_used.append(event.get("tool", ""))
            elif etype == "error":
                errors.append(event.get("message", ""))

        reply = "".join(tokens).strip()
        if not reply and errors:
            reply = errors[0]
        return {
            "reply": reply,
            "tools_used": tools_used,
            "approvals_needed": approvals_needed,
            "errors": errors,
        }
