"""Internet connectivity detection and online/offline state tracking."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

import httpx

logger = logging.getLogger("argon.connectivity")

PROBE_URLS = [
    "https://1.1.1.1",
    "https://www.google.com/generate_204",
    "https://api.github.com",
]


class ConnectivityMonitor:
    """Monitors internet connectivity reliably without false positives."""

    def __init__(self) -> None:
        self.is_online: bool = False
        self.last_checked: str = ""
        self.last_transition: str = ""
        self.latency_ms: float | None = None
        self._task: asyncio.Task[None] | None = None
        self._stop_event = asyncio.Event()

    async def check_now(self) -> dict[str, Any]:
        """Probe multiple endpoints over HTTPS with short timeout."""
        previous = self.is_online
        online = False
        latency_ms: float | None = None

        async with httpx.AsyncClient(timeout=3.0, follow_redirects=False) as client:
            for url in PROBE_URLS:
                try:
                    start = asyncio.get_running_loop().time()
                    resp = await client.head(url)
                    elapsed = (asyncio.get_running_loop().time() - start) * 1000
                    if resp.status_code < 500:
                        online = True
                        latency_ms = round(elapsed, 1)
                        break
                except Exception:
                    continue

        now = datetime.now(timezone.utc).isoformat()
        self.is_online = online
        self.latency_ms = latency_ms
        self.last_checked = now
        if online != previous:
            self.last_transition = now
            logger.info("Connectivity state changed -> %s", "ONLINE" if online else "OFFLINE")

        return self.status()

    def status(self) -> dict[str, Any]:
        return {
            "online": self.is_online,
            "mode": "online" if self.is_online else "offline",
            "latency_ms": self.latency_ms,
            "last_checked": self.last_checked,
            "last_transition": self.last_transition,
        }

    async def _loop(self, interval_seconds: int = 15) -> None:
        while not self._stop_event.is_set():
            await self.check_now()
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval_seconds)
            except asyncio.TimeoutError:
                continue

    def start(self, interval_seconds: int = 15) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._loop(interval_seconds))

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
