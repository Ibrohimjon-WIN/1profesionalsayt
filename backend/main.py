"""FastAPI application entrypoint for ARGON AGENT."""

from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

# Ensure `app` package and bundled site-packages resolve regardless of cwd
BACKEND_DIR = Path(__file__).resolve().parent
SITE_PACKAGES_DIR = BACKEND_DIR / "site-packages"
if SITE_PACKAGES_DIR.exists() and str(SITE_PACKAGES_DIR) not in sys.path:
    sys.path.insert(0, str(SITE_PACKAGES_DIR))
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from app.agents.executor import AgentOrchestrator
from app.api.routes import router as api_router
from app.core.config import get_settings
from app.core.logging_config import setup_logging
from app.core.paths import ensure_runtime_directories, get_project_root
from app.database.db import DatabaseManager
from app.services.ai_router import AIRouter
from app.services.cloud_ai import CloudAIClient
from app.services.connectivity import ConnectivityMonitor
from app.services.hardware import get_system_metrics
from app.services.ollama_service import OllamaService
from app.telegram.bot import TelegramBotService

setup_logging()
logger = logging.getLogger("argon.main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    ensure_runtime_directories()
    db = DatabaseManager()
    await db.initialize()

    connectivity = ConnectivityMonitor()
    await connectivity.check_now()
    connectivity.start(interval_seconds=15)

    ollama = OllamaService()
    ollama_status = await ollama.get_status(force=True)
    if ollama_status.get("installed") and not ollama_status.get("running"):
        await ollama.start_daemon()
        await asyncio.sleep(1.5)
        await ollama.get_status(force=True)

    cloud = CloudAIClient()
    ai_router = AIRouter(ollama=ollama, cloud=cloud, connectivity=connectivity)
    orchestrator = AgentOrchestrator(db=db, router=ai_router, connectivity=connectivity)
    telegram = TelegramBotService(db=db, orchestrator=orchestrator)
    telegram.start()

    app.state.db = db
    app.state.connectivity = connectivity
    app.state.ollama = ollama
    app.state.cloud = cloud
    app.state.ai_router = ai_router
    app.state.orchestrator = orchestrator
    app.state.telegram = telegram

    # Warm GPU hardware cache asynchronously so /api/status stays fast
    asyncio.create_task(get_system_metrics(include_gpu_details=True))

    logger.info("ARGON AGENT backend started (online=%s)", connectivity.is_online)
    try:
        yield
    finally:
        await telegram.stop()
        await connectivity.stop()
        logger.info("ARGON AGENT backend stopped.")


def create_app() -> FastAPI:
    app = FastAPI(title="ARGON AGENT", version="1.0.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router)

    # Serve built React frontend in production / portable mode if present
    frontend_dist = get_project_root() / "frontend" / "dist"
    if frontend_dist.exists() and (frontend_dist / "index.html").exists():
        assets_dir = frontend_dist / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str):
            candidate = frontend_dist / full_path
            if full_path and candidate.exists() and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(frontend_dist / "index.html")

    return app


app = create_app()


if __name__ == "__main__":
    import os

    settings = get_settings()
    cloud_port = os.environ.get("PORT", "").strip()
    host = "0.0.0.0" if cloud_port else settings.argon_host
    port = int(cloud_port) if cloud_port else settings.argon_port
    uvicorn.run(
        app,
        host=host,
        port=port,
        log_level="info",
    )
