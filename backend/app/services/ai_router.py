"""Unified AI Router supporting Offline (Ollama), Online (Cloud), and Automatic fallback."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, AsyncIterator

from app.core.config import get_settings
from app.services.cloud_ai import CloudAIClient
from app.services.connectivity import ConnectivityMonitor
from app.services.ollama_service import OllamaService

logger = logging.getLogger("argon.router")


@dataclass
class RouteSelection:
    provider: str  # "local" | "cloud" | "none"
    model: str
    fallback_used: bool = False
    reason: str = ""


class AIRouter:
    """Selects and executes AI inference across local Ollama and Cloud providers."""

    def __init__(
        self,
        ollama: OllamaService,
        cloud: CloudAIClient,
        connectivity: ConnectivityMonitor,
    ) -> None:
        self.ollama = ollama
        self.cloud = cloud
        self.connectivity = connectivity

    async def resolve_route(
        self,
        requested_mode: str | None,
        requested_model: str | None,
        app_settings: dict[str, Any],
        has_private_files: bool = False,
        allow_cloud_files: bool = False,
    ) -> RouteSelection:
        """Choose provider & model based on mode, connectivity, privacy, and availability."""
        s = get_settings()
        mode = requested_mode or app_settings.get("ai_mode") or s.ai_mode
        is_online = self.connectivity.is_online
        cloud_ready = self.cloud.is_configured(app_settings) and is_online

        # Privacy protection: do not send private local files to cloud unless authorized
        privacy_forces_local = (
            has_private_files
            and not allow_cloud_files
            and not bool(app_settings.get("allow_cloud_file_context", False))
        )

        local_default = app_settings.get("active_local_model") or s.default_local_model
        cloud_default = app_settings.get("active_cloud_model") or s.default_cloud_model

        ollama_status = await self.ollama.get_status()
        installed_models: list[str] = []
        if ollama_status["running"]:
            try:
                installed_models = [m["name"] for m in await self.ollama.list_installed_models()]
            except Exception:
                installed_models = []

        def pick_local_model() -> str:
            if requested_model and requested_model in installed_models:
                return requested_model
            if local_default in installed_models:
                return local_default
            return installed_models[0] if installed_models else local_default

        if mode == "cloud":
            if not is_online:
                return RouteSelection("none", "", reason="Cloud AI selected, but internet is offline.")
            if not self.cloud.is_configured(app_settings):
                return RouteSelection("none", "", reason="Cloud AI selected, but API key or endpoint is not enabled.")
            if privacy_forces_local:
                return RouteSelection(
                    "none",
                    "",
                    reason="Privacy guard: authorize cloud file sharing before sending local file data to Cloud AI.",
                )
            return RouteSelection("cloud", requested_model or cloud_default)

        if mode == "local":
            if not ollama_status["running"] or not installed_models:
                return RouteSelection(
                    "none",
                    "",
                    reason="Local AI selected, but Ollama is not running or has no installed models.",
                )
            return RouteSelection("local", pick_local_model())

        # Automatic mode
        if cloud_ready and not privacy_forces_local:
            # If user explicitly picked a local installed model, honor it
            if requested_model and requested_model in installed_models:
                return RouteSelection("local", requested_model)
            return RouteSelection("cloud", requested_model or cloud_default)

        if ollama_status["running"] and installed_models:
            reason = (
                "Switched to local AI to protect private file context."
                if privacy_forces_local and cloud_ready
                else ("Offline mode active — using local Ollama." if not is_online else "Using local Ollama.")
            )
            return RouteSelection("local", pick_local_model(), reason=reason)

        if not is_online:
            return RouteSelection(
                "none",
                "",
                reason="Offline and no local Ollama model is ready. Start Ollama and install a compact model (e.g. qwen2.5:3b).",
            )
        return RouteSelection(
            "none",
            "",
            reason="No AI provider is ready. Install a local Ollama model or configure Cloud AI in Settings.",
        )

    async def stream_chat(
        self,
        messages: list[dict[str, str]],
        requested_mode: str | None,
        requested_model: str | None,
        app_settings: dict[str, Any],
        has_private_files: bool = False,
        allow_cloud_files: bool = False,
        temperature: float = 0.3,
    ) -> tuple[RouteSelection, AsyncIterator[str]]:
        """Stream chat tokens with automatic fallback from Cloud to Local if cloud fails."""
        route = await self.resolve_route(
            requested_mode, requested_model, app_settings, has_private_files, allow_cloud_files
        )
        if route.provider == "none":
            raise RuntimeError(route.reason)

        async def _generator() -> AsyncIterator[str]:
            if route.provider == "cloud":
                try:
                    async for tok in self.cloud.chat_stream(
                        route.model, messages, temperature=temperature, settings_override=app_settings
                    ):
                        yield tok
                    return
                except Exception as exc:
                    logger.warning("Cloud provider failed (%s), checking local fallback.", exc)
                    if (requested_mode or app_settings.get("ai_mode", "auto")) == "auto":
                        ollama_status = await self.ollama.get_status()
                        if ollama_status["running"]:
                            installed = await self.ollama.list_installed_models()
                            if installed:
                                fallback_model = app_settings.get("active_local_model") or installed[0]["name"]
                                if fallback_model not in [m["name"] for m in installed]:
                                    fallback_model = installed[0]["name"]
                                route.provider = "local"
                                route.model = fallback_model
                                route.fallback_used = True
                                async for tok in self.ollama.chat_stream(
                                    fallback_model, messages, temperature=temperature
                                ):
                                    yield tok
                                return
                    raise
            else:
                async for tok in self.ollama.chat_stream(
                    route.model, messages, temperature=temperature
                ):
                    yield tok

        return route, _generator()

    async def complete_chat(
        self,
        messages: list[dict[str, str]],
        requested_mode: str | None,
        requested_model: str | None,
        app_settings: dict[str, Any],
        temperature: float = 0.2,
    ) -> tuple[RouteSelection, str]:
        route, stream = await self.stream_chat(
            messages,
            requested_mode=requested_mode,
            requested_model=requested_model,
            app_settings=app_settings,
            temperature=temperature,
        )
        chunks = [c async for c in stream]
        return route, "".join(chunks)
