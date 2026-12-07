"""OpenAI-compatible Cloud AI provider client."""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

import httpx

from app.core.config import get_settings


class CloudAIClient:
    """Client for OpenAI-compatible chat completion APIs."""

    def is_configured(self, settings_override: dict[str, Any] | None = None) -> bool:
        s = get_settings()
        enabled = (
            settings_override.get("cloud_ai_enabled", s.cloud_ai_enabled)
            if settings_override
            else s.cloud_ai_enabled
        )
        key = s.cloud_api_key.strip()
        return bool(enabled and key and not key.startswith("YOUR_"))

    def _get_endpoint_and_headers(
        self, settings_override: dict[str, Any] | None = None
    ) -> tuple[str, dict[str, str]]:
        s = get_settings()
        base_url = (
            settings_override.get("cloud_api_base_url", s.cloud_api_base_url)
            if settings_override
            else s.cloud_api_base_url
        ).rstrip("/")
        key = s.cloud_api_key.strip()
        if not key or key.startswith("YOUR_"):
            raise RuntimeError("Cloud AI API key is not configured.")
        headers = {
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://argon-agent.local",
            "X-Title": "ARGON AGENT",
        }
        return f"{base_url}/chat/completions", headers

    async def test_connection(self, settings_override: dict[str, Any] | None = None) -> dict[str, Any]:
        """Verify cloud endpoint & API key with a minimal request or models query."""
        s = get_settings()
        base_url = (
            settings_override.get("cloud_api_base_url", s.cloud_api_base_url)
            if settings_override
            else s.cloud_api_base_url
        ).rstrip("/")
        key = s.cloud_api_key.strip()
        if not key or key.startswith("YOUR_"):
            return {"ok": False, "reason": "API key not configured."}
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    f"{base_url}/models",
                    headers={"Authorization": f"Bearer {key}"},
                )
            if resp.status_code < 400:
                return {"ok": True, "status_code": resp.status_code}
            return {"ok": False, "status_code": resp.status_code, "reason": resp.text[:250]}
        except Exception as exc:
            return {"ok": False, "reason": str(exc)}

    async def chat_stream(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
        settings_override: dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        """Stream SSE chunks from an OpenAI-compatible provider."""
        url, headers = self._get_endpoint_and_headers(settings_override)
        payload = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "stream": True,
        }
        async with httpx.AsyncClient(timeout=60.0) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                if resp.status_code >= 400:
                    body = await resp.aread()
                    raise RuntimeError(
                        f"Cloud AI HTTP {resp.status_code}: {body.decode('utf-8', errors='ignore')[:300]}"
                    )
                async for line in resp.aiter_lines():
                    line = line.strip()
                    if not line or not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    choices = chunk.get("choices") or []
                    if choices:
                        delta = choices[0].get("delta") or {}
                        content = delta.get("content") or ""
                        if content:
                            yield content

    async def chat_complete(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        settings_override: dict[str, Any] | None = None,
    ) -> str:
        """Non-streaming completion helper."""
        parts: list[str] = []
        async for token in self.chat_stream(
            model, messages, temperature=temperature, settings_override=settings_override
        ):
            parts.append(token)
        return "".join(parts)
