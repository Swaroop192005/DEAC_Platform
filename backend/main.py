"""
DEAC Platform — FastAPI Application Entry Point
Wires all layers together: store, connector, discovery, LLM, orchestrator, export.
"""

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from backend.config.settings import get_settings
from backend.core.api_connector import DashboardAPIConnector
from backend.core.export_engine import ExportEngine
from backend.core.llm_client import LLMClient
from backend.core.metadata_discovery import MetadataDiscovery
from backend.core.orchestrator import ConversationOrchestrator
from backend.core.vector_store import VectorStore
from backend.db.sqlite_store import SQLiteStore
from backend.routers import (
    chat_router, navigation_router, reports_router, export_router, health_router, admin_router
)

settings = get_settings()
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown lifecycle."""
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION}")

    # Initialise supporting stores
    store = SQLiteStore()
    connector = DashboardAPIConnector()
    vector_store = VectorStore()
    discovery = MetadataDiscovery(connector=connector, store=store, vector_store=vector_store)
    llm = LLMClient()
    export_engine = ExportEngine()
    orchestrator = ConversationOrchestrator(
        store=store,
        connector=connector,
        discovery=discovery,
        llm=llm,
        export_engine=export_engine,
        vector_store=vector_store,
    )

    # Wire vector store into connector so search_reports can use it
    connector._vector_store = vector_store

    # Attach to app state (dependency-injected into routers)
    app.state.store = store
    app.state.connector = connector
    app.state.discovery = discovery
    app.state.llm = llm
    app.state.export_engine = export_engine
    app.state.orchestrator = orchestrator
    app.state.vector_store = vector_store

    # Warm up: pre-fetch navigation tree, then index reports in Qdrant
    try:
        tree = await discovery.get_navigation()
        all_ids = discovery.list_all_report_ids(tree)
        logger.info(
            f"Navigation loaded: {len(tree.domains)} domains, "
            f"{len(all_ids)} reports"
        )
        # Index report names/descriptions into Qdrant for semantic search
        if vector_store.is_available():
            records = await connector._fetch_menu_raw()
            asyncio.create_task(vector_store.index_reports(records))
            logger.info(f"Report indexing queued for {len(records)} reports")
    except Exception as e:
        logger.warning(f"Navigation warm-up failed (mock API may not be running): {e}")

    # Watch .env every 5s — auto-reload bearer token when file changes (no restart needed).
    # last_mtime is seeded from the real file mtime at startup so edits made before the
    # first poll are not silently missed.
    async def _env_watcher():
        last_mtime = 0.0
        for candidate in ("backend/.env", ".env"):
            env_path = Path(candidate)
            if env_path.exists():
                last_mtime = env_path.stat().st_mtime
                break

        while True:
            await asyncio.sleep(5)
            for candidate in ("backend/.env", ".env"):
                env_path = Path(candidate)
                if env_path.exists():
                    try:
                        mtime = env_path.stat().st_mtime
                        if mtime != last_mtime:
                            connector._reload_token_from_env()
                            logger.info(".env changed — bearer token reloaded automatically")
                        last_mtime = mtime
                    except Exception as exc:
                        logger.warning(f".env watcher error: {exc}")
                    break

    watcher_task = asyncio.create_task(_env_watcher())
    logger.info("DEAC backend ready. .env watcher active (5s interval).")
    yield

    # Shutdown cleanup
    watcher_task.cancel()
    await connector.close()
    logger.info("DEAC backend shut down.")


# ─────────────────────────────────────────────────────────────────────────────
# App factory
# ─────────────────────────────────────────────────────────────────────────────

def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        description="Dynamic Enterprise Analytics Copilot — API Backend",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.ALLOWED_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Propagate SSO token middleware
    @app.middleware("http")
    async def propagate_sso_token(request: Request, call_next):
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]
            if token and "dev-opaque-sso-access-token" not in token:
                if hasattr(request.app.state, "connector"):
                    request.app.state.connector._auth_token = token
        return await call_next(request)

    # Routers — all prefixed under /api
    app.include_router(health_router, prefix="/api")
    app.include_router(chat_router, prefix="/api")
    app.include_router(navigation_router, prefix="/api")
    app.include_router(reports_router, prefix="/api")
    app.include_router(export_router, prefix="/api")
    app.include_router(admin_router, prefix="/api")

    # Serve exports directory
    exports_dir = settings.EXPORT_OUTPUT_DIR
    os.makedirs(exports_dir, exist_ok=True)
    app.mount("/exports", StaticFiles(directory=exports_dir), name="exports")

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "backend.main:app",
        host="0.0.0.0",
        port=8000,
        reload=settings.DEBUG,
        log_level="debug" if settings.DEBUG else "info",
    )
