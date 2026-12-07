"""Ollama local AI runtime management, hardware-aware recommendations, and inference."""

from __future__ import annotations

import asyncio
import json
import os
import platform
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, AsyncIterator

import httpx

from app.core.config import get_settings
from app.services.hardware import get_system_metrics

CURATED_LOCAL_MODELS: list[dict[str, Any]] = [
    {
        "name": "qwen2.5:1.5b",
        "family": "Qwen 2.5",
        "size_gb": 1.0,
        "min_ram_gb": 4.0,
        "min_vram_gb": 0.0,
        "recommended_for": "Fast offline assistant, low RAM laptops",
        "coding_strength": "good",
    },
    {
        "name": "qwen2.5-coder:1.5b",
        "family": "Qwen 2.5",
        "size_gb": 1.0,
        "min_ram_gb": 4.0,
        "min_vram_gb": 0.0,
        "recommended_for": "Lightweight coding & IT troubleshooting",
        "coding_strength": "very_good",
    },
    {
        "name": "qwen2.5:3b",
        "family": "Qwen 2.5",
        "size_gb": 1.9,
        "min_ram_gb": 6.0,
        "min_vram_gb": 0.0,
        "recommended_for": "Balanced general + IT assistant for 8GB RAM PCs",
        "coding_strength": "very_good",
    },
    {
        "name": "qwen3:1.7b",
        "family": "Qwen3",
        "size_gb": 1.4,
        "min_ram_gb": 4.5,
        "min_vram_gb": 0.0,
        "recommended_for": "Modern reasoning & fast response on 8GB RAM",
        "coding_strength": "very_good",
    },
    {
        "name": "qwen3:4b",
        "family": "Qwen3",
        "size_gb": 2.6,
        "min_ram_gb": 7.5,
        "min_vram_gb": 0.0,
        "recommended_for": "Stronger reasoning & programming on 8-16GB RAM",
        "coding_strength": "excellent",
    },
    {
        "name": "llama3.2:1b",
        "family": "Llama",
        "size_gb": 1.3,
        "min_ram_gb": 4.0,
        "min_vram_gb": 0.0,
        "recommended_for": "Ultra-fast lightweight English & general tasks",
        "coding_strength": "moderate",
    },
    {
        "name": "llama3.2:3b",
        "family": "Llama",
        "size_gb": 2.0,
        "min_ram_gb": 6.0,
        "min_vram_gb": 0.0,
        "recommended_for": "Balanced instruction following",
        "coding_strength": "good",
    },
    {
        "name": "gemma2:2b",
        "family": "Gemma",
        "size_gb": 1.6,
        "min_ram_gb": 5.0,
        "min_vram_gb": 0.0,
        "recommended_for": "Compact & efficient Google Gemma model",
        "coding_strength": "good",
    },
    {
        "name": "gemma3:4b",
        "family": "Gemma",
        "size_gb": 3.3,
        "min_ram_gb": 8.0,
        "min_vram_gb": 0.0,
        "recommended_for": "High quality multimodal-ready compact model",
        "coding_strength": "good",
    },
    {
        "name": "deepseek-r1:1.5b",
        "family": "DeepSeek Distilled",
        "size_gb": 1.1,
        "min_ram_gb": 4.0,
        "min_vram_gb": 0.0,
        "recommended_for": "Step-by-step logic & math on modest hardware",
        "coding_strength": "good",
    },
    {
        "name": "qwen2.5-coder:7b",
        "family": "Qwen 2.5",
        "size_gb": 4.7,
        "min_ram_gb": 12.0,
        "min_vram_gb": 6.0,
        "recommended_for": "Advanced software engineering (16GB+ RAM recommended)",
        "coding_strength": "excellent",
    },
    {
        "name": "qwen3:8b",
        "family": "Qwen3",
        "size_gb": 5.2,
        "min_ram_gb": 14.0,
        "min_vram_gb": 6.0,
        "recommended_for": "Deep reasoning & coding (16GB+ RAM / dedicated GPU)",
        "coding_strength": "excellent",
    },
    {
        "name": "deepseek-r1:7b",
        "family": "DeepSeek Distilled",
        "size_gb": 4.7,
        "min_ram_gb": 12.0,
        "min_vram_gb": 6.0,
        "recommended_for": "Deep reasoning (16GB+ RAM recommended)",
        "coding_strength": "excellent",
    },
]


def find_ollama_binary() -> str | None:
    """Locate Ollama executable across Windows/Linux/macOS."""
    in_path = shutil.which("ollama")
    if in_path:
        return in_path
    if platform.system() == "Windows":
        local_app = os.environ.get("LOCALAPPDATA", "")
        candidates = [
            Path(local_app) / "Programs" / "Ollama" / "ollama.exe",
            Path("C:/Program Files/Ollama/ollama.exe"),
        ]
        for candidate in candidates:
            if candidate.exists():
                return str(candidate)
    return None


class OllamaService:
    """Async client for Ollama local model management and chat streaming."""

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or get_settings().ollama_base_url).rstrip("/")
        self._status_cache: dict[str, Any] | None = None
        self._status_cache_ts: float = 0.0

    def refresh_url(self) -> None:
        new_url = get_settings().ollama_base_url.rstrip("/")
        if new_url != self.base_url:
            self.base_url = new_url
            self._status_cache = None

    async def get_status(self, force: bool = False) -> dict[str, Any]:
        """Check whether Ollama binary is installed and daemon is running."""
        self.refresh_url()
        now = time.monotonic()
        if not force and self._status_cache is not None and (now - self._status_cache_ts) < 3.0:
            return self._status_cache

        binary = find_ollama_binary()
        running = False
        version = ""
        error = ""

        async with httpx.AsyncClient(timeout=httpx.Timeout(connect=0.5, read=1.5, write=1.0, pool=1.0)) as client:
            try:
                resp = await client.get(f"{self.base_url}/api/version")
                if resp.status_code == 200:
                    running = True
                    version = resp.json().get("version", "")
            except Exception as exc:
                error = str(exc)

        result = {
            "installed": bool(binary) or running,
            "binary_path": binary or "",
            "running": running,
            "version": version,
            "base_url": self.base_url,
            "error": "" if running else error,
            "install_instructions": (
                "Install Ollama from https://ollama.com/download or run scripts/setup_ollama.bat"
                if not (binary or running)
                else ""
            ),
        }
        self._status_cache = result
        self._status_cache_ts = now
        return result

    async def start_daemon(self) -> dict[str, Any]:
        """Attempt to start `ollama serve` in the background if installed."""
        binary = find_ollama_binary()
        if not binary:
            return {"started": False, "reason": "Ollama executable not found on this system."}
        status = await self.get_status()
        if status["running"]:
            return {"started": True, "already_running": True}
        try:
            creation_flags = 0x00000008 | 0x00000200 if platform.system() == "Windows" else 0
            subprocess.Popen(
                [binary, "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
            )
            return {"started": True, "already_running": False}
        except Exception as exc:
            return {"started": False, "reason": str(exc)}

    async def list_installed_models(self) -> list[dict[str, Any]]:
        """List models currently installed in Ollama."""
        self.refresh_url()
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{self.base_url}/api/tags")
            resp.raise_for_status()
            data = resp.json()
        models = []
        for m in data.get("models", []):
            size_bytes = int(m.get("size", 0))
            models.append(
                {
                    "name": m.get("name", ""),
                    "size_bytes": size_bytes,
                    "size_gb": round(size_bytes / (1024 ** 3), 2),
                    "modified_at": m.get("modified_at", ""),
                    "details": m.get("details", {}),
                }
            )
        return models

    async def get_catalog_with_recommendations(self) -> dict[str, Any]:
        """Evaluate curated models against this PC's hardware and installed state."""
        metrics = await get_system_metrics(include_gpu_details=True)
        ram_total = float(metrics.get("ram_total_gb", 8.0))
        disk_free = float(metrics.get("disk_free_gb", 20.0))
        gpu = metrics.get("gpu", {})
        vram_gb = round(float(gpu.get("vram_total_mb") or 0) / 1024, 2)
        is_nvidia = gpu.get("vendor") == "NVIDIA"

        status = await self.get_status()
        installed: list[dict[str, Any]] = []
        if status["running"]:
            try:
                installed = await self.list_installed_models()
            except Exception:
                installed = []
        installed_names = {m["name"] for m in installed}

        catalog = []
        recommended_names = []
        for entry in CURATED_LOCAL_MODELS:
            fits_ram = ram_total >= entry["min_ram_gb"]
            fits_disk = disk_free >= (entry["size_gb"] + 2.0)
            fits_vram = True if entry["min_vram_gb"] == 0 else (is_nvidia and vram_gb >= entry["min_vram_gb"]) or ram_total >= (entry["min_ram_gb"] + 4.0)

            if fits_ram and fits_disk and fits_vram:
                # Prefer 1.5b-4b models on 8GB machines, larger on 16GB+
                if ram_total <= 9.0 and entry["size_gb"] <= 2.7:
                    compatibility = "recommended"
                    recommended_names.append(entry["name"])
                elif ram_total > 9.0 and entry["size_gb"] >= 2.0:
                    compatibility = "recommended"
                    recommended_names.append(entry["name"])
                else:
                    compatibility = "compatible"
            else:
                compatibility = "too_heavy"

            catalog.append(
                {
                    **entry,
                    "installed": entry["name"] in installed_names,
                    "compatibility": compatibility,
                    "fits_ram": fits_ram,
                    "fits_disk": fits_disk,
                }
            )

        return {
            "ollama": status,
            "hardware": metrics,
            "installed_models": installed,
            "catalog": catalog,
            "recommended_models": recommended_names,
            "needs_setup": len(installed) == 0,
        }

    async def pull_model_stream(self, model_name: str) -> AsyncIterator[dict[str, Any]]:
        """Download an Ollama model and yield progress updates."""
        self.refresh_url()
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/api/pull",
                json={"name": model_name, "stream": True},
            ) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        chunk = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    total = chunk.get("total") or 0
                    completed = chunk.get("completed") or 0
                    percent = round((completed / total) * 100, 1) if total > 0 else None
                    yield {
                        "status": chunk.get("status", "downloading"),
                        "completed": completed,
                        "total": total,
                        "percent": percent,
                        "error": chunk.get("error"),
                    }

    async def delete_model(self, model_name: str) -> bool:
        """Delete an installed Ollama model."""
        self.refresh_url()
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.request(
                "DELETE",
                f"{self.base_url}/api/delete",
                json={"name": model_name},
            )
            return resp.status_code == 200

    async def unload_model(self, model_name: str) -> bool:
        """Unload a model from RAM/VRAM immediately."""
        self.refresh_url()
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                f"{self.base_url}/api/generate",
                json={"model": model_name, "keep_alive": 0},
            )
            return resp.status_code == 200

    async def chat_stream(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.3,
    ) -> AsyncIterator[str]:
        """Stream chat completion tokens from Ollama."""
        self.refresh_url()
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "options": {"temperature": temperature},
        }
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream("POST", f"{self.base_url}/api/chat", json=payload) as resp:
                resp.raise_for_status()
                async for line in resp.aiter_lines():
                    if not line.strip():
                        continue
                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if "error" in data:
                        raise RuntimeError(data["error"])
                    msg = data.get("message") or {}
                    content = msg.get("content", "")
                    if content:
                        yield content
                    if data.get("done"):
                        break

    async def chat_complete(
        self,
        model: str,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
    ) -> str:
        """Non-streaming chat completion helper."""
        parts: list[str] = []
        async for token in self.chat_stream(model, messages, temperature=temperature):
            parts.append(token)
        return "".join(parts)
