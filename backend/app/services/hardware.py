"""Hardware detection and live resource monitoring (CPU, RAM, GPU, Disk)."""

from __future__ import annotations

import asyncio
import platform
import shutil
import subprocess
import time
from typing import Any

import psutil

from app.core.paths import get_project_root

_GPU_CACHE: dict[str, Any] = {"timestamp": 0.0, "data": None}


def _detect_gpu_sync() -> dict[str, Any]:
    """Detect GPU name and VRAM with short caching so status polling stays fast."""
    now = time.monotonic()
    cached = _GPU_CACHE.get("data")
    if cached is not None:
        ttl = 5.0 if cached.get("vendor") == "NVIDIA" else 120.0
        if now - float(_GPU_CACHE.get("timestamp", 0.0)) < ttl:
            return cached

    result = _detect_gpu_uncached()
    _GPU_CACHE["data"] = result
    _GPU_CACHE["timestamp"] = now
    return result


def _detect_gpu_uncached() -> dict[str, Any]:
    """Uncached GPU detection helper."""
    # Try nvidia-smi first for accurate dedicated VRAM & utilization
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.check_output(
                [
                    "nvidia-smi",
                    "--query-gpu=name,memory.total,memory.used,utilization.gpu",
                    "--format=csv,noheader,nounits",
                ],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=3,
            ).strip()
            if out:
                first_line = out.splitlines()[0]
                parts = [p.strip() for p in first_line.split(",")]
                if len(parts) >= 4:
                    return {
                        "available": True,
                        "vendor": "NVIDIA",
                        "name": parts[0],
                        "vram_total_mb": int(float(parts[1])),
                        "vram_used_mb": int(float(parts[2])),
                        "usage_percent": float(parts[3]),
                    }
        except Exception:
            pass

    # Fallback on Windows via PowerShell CIM (non-NVIDIA or integrated GPU)
    if platform.system() == "Windows":
        try:
            out = subprocess.check_output(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance Win32_VideoController | Select-Object -First 1 Name,AdapterRAM | ConvertTo-Json -Compress",
                ],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=4,
            ).strip()
            if out:
                import json

                data = json.loads(out)
                if isinstance(data, list):
                    data = data[0]
                name = data.get("Name", "Integrated GPU")
                adapter_ram = int(data.get("AdapterRAM") or 0)
                vram_mb = round(adapter_ram / (1024 * 1024)) if adapter_ram > 0 else 0
                return {
                    "available": True,
                    "vendor": "Integrated/Other",
                    "name": name,
                    "vram_total_mb": vram_mb,
                    "vram_used_mb": None,
                    "usage_percent": None,
                }
        except Exception:
            pass

    return {
        "available": False,
        "vendor": "None",
        "name": "No GPU detected",
        "vram_total_mb": 0,
        "vram_used_mb": None,
        "usage_percent": None,
    }


def get_system_metrics_sync(include_gpu_details: bool = True) -> dict[str, Any]:
    """Collect current CPU, RAM, disk, and GPU hardware metrics."""
    vm = psutil.virtual_memory()
    cpu_percent = psutil.cpu_percent(interval=0.1)
    root = get_project_root()
    disk = psutil.disk_usage(str(root.anchor or root))
    gpu = _detect_gpu_sync() if include_gpu_details else {"available": False, "name": "Not queried", "vram_total_mb": 0}

    return {
        "os": platform.system(),
        "os_release": platform.release(),
        "architecture": platform.machine(),
        "cpu_name": platform.processor() or "CPU",
        "cpu_cores_physical": psutil.cpu_count(logical=False) or 1,
        "cpu_cores_logical": psutil.cpu_count(logical=True) or 1,
        "cpu_percent": round(cpu_percent, 1),
        "ram_total_gb": round(vm.total / (1024 ** 3), 2),
        "ram_used_gb": round(vm.used / (1024 ** 3), 2),
        "ram_available_gb": round(vm.available / (1024 ** 3), 2),
        "ram_percent": round(vm.percent, 1),
        "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        "disk_free_gb": round(disk.free / (1024 ** 3), 2),
        "disk_percent": round(disk.percent, 1),
        "gpu": gpu,
    }


async def get_system_metrics(include_gpu_details: bool = True) -> dict[str, Any]:
    """Async wrapper for system hardware metrics."""
    return await asyncio.to_thread(get_system_metrics_sync, include_gpu_details)
