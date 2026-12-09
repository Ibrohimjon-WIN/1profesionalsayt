"""Pydantic schemas for ARGON AGENT API."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class ChatAttachment(BaseModel):
    name: str
    path: str = ""
    mime_type: str = "text/plain"
    content: str = ""
    size_bytes: int = 0


class ChatRequest(BaseModel):
    conversation_id: str | None = None
    message: str = Field(..., min_length=1)
    mode: Literal["auto", "local", "cloud"] | None = None
    model: str | None = None
    attachments: list[ChatAttachment] = Field(default_factory=list)
    allow_cloud_files: bool = False
    execute_tools: bool = True
    language: str = "auto"


class ApprovalDecisionRequest(BaseModel):
    approved: bool
    note: str = ""


class ConversationCreateRequest(BaseModel):
    title: str = "New Chat"


class ConversationRenameRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class SettingsUpdateRequest(BaseModel):
    settings: dict[str, Any] = Field(default_factory=dict)
    env_updates: dict[str, str] = Field(default_factory=dict)


class MemoryUpsertRequest(BaseModel):
    category: str = "preference"
    key: str = Field(..., min_length=1)
    value: str = Field(..., min_length=1)


class OllamaPullRequest(BaseModel):
    model: str = Field(..., min_length=1)


class OllamaModelActionRequest(BaseModel):
    model: str = Field(..., min_length=1)


class ToolExecuteRequest(BaseModel):
    tool_name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    approved: bool = False


class TelegramTestRequest(BaseModel):
    message: str = "ARGON AGENT: Connection test successful."


class AdminLoginRequest(BaseModel):
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class AdminTelegramUserActionRequest(BaseModel):
    action: Literal["approve", "reject", "block"]


class AdminBroadcastRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=3500)
