"""
DEAC Platform — FastAPI Routers: Chat, Navigation, Reports, Export, Health
"""

import asyncio
import logging
import uuid
from datetime import datetime
from functools import partial
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

logger = logging.getLogger(__name__)

from backend.models import (
    ChatRequest, ChatResponse, ExportRequest, ExportResponse,
    NavigationTree,
)
from backend.config.settings import get_settings

settings = get_settings()

# ─────────────────────────────────────────────────────────────────────────────
# Dependency injection helpers
# ─────────────────────────────────────────────────────────────────────────────

def get_orchestrator(request: Request):
    return request.app.state.orchestrator

def get_connector(request: Request):
    return request.app.state.connector

def get_discovery(request: Request):
    return request.app.state.discovery

def get_export_engine(request: Request):
    return request.app.state.export_engine

def get_store(request: Request):
    return request.app.state.store


# ─────────────────────────────────────────────────────────────────────────────
# Chat Router
# ─────────────────────────────────────────────────────────────────────────────

chat_router = APIRouter(prefix="/chat", tags=["Chat"])


@chat_router.post("", response_model=ChatResponse)
async def chat(
    request_body: ChatRequest,
    orchestrator=Depends(get_orchestrator),
):
    if not request_body.session_id:
        request_body.session_id = str(uuid.uuid4())
    return await orchestrator.handle_message(request_body)


class ReportSelectRequest(BaseModel):
    session_id: str
    user_id: str
    report_id: str
    report_name: str
    domain: Optional[str] = None
    subdomain: Optional[str] = None


@chat_router.post("/select-report")
async def select_report(
    body: ReportSelectRequest,
    orchestrator=Depends(get_orchestrator),
    discovery=Depends(get_discovery),
):
    orchestrator.set_report_context(
        session_id=body.session_id,
        user_id=body.user_id,
        report_id=body.report_id,
        report_name=body.report_name,
        domain=body.domain,
        subdomain=body.subdomain,
    )
    try:
        schema = await discovery.get_schema(body.report_id)
    except Exception as e:
        logger.error(f"Failed to load schema for report {body.report_id}: {e}")
        raise HTTPException(
            status_code=502,
            detail=f"Database Error: {str(e)}"
        )
    try:
        suggestions = await orchestrator.get_dynamic_suggestions(body.report_id)
    except Exception as e:
        logger.warning(f"Failed to generate dynamic suggestions for {body.report_id}: {e}")
        suggestions = await orchestrator.connector.get_suggestions(body.report_id)
    return {
        "report_id": body.report_id,
        "report_name": body.report_name,
        "schema": schema.model_dump() if schema else None,
        "suggestions": suggestions,
        "message": f"✅ Report **{body.report_name}** selected. Ask me anything about it!",
    }


# ─────────────────────────────────────────────────────────────────────────────
# Navigation Router
# ─────────────────────────────────────────────────────────────────────────────

navigation_router = APIRouter(prefix="/navigation", tags=["Navigation"])


@navigation_router.get("", response_model=NavigationTree)
async def get_navigation(
    force_refresh: bool = False,
    discovery=Depends(get_discovery),
):
    return await discovery.get_navigation(force_refresh=force_refresh)


@navigation_router.get("/search")
async def search_reports(q: str, connector=Depends(get_connector)):
    results = await connector.search_reports(q)
    return {"reports": results}


# ─────────────────────────────────────────────────────────────────────────────
# Reports Router
# ─────────────────────────────────────────────────────────────────────────────

reports_router = APIRouter(prefix="/reports", tags=["Reports"])


@reports_router.get("/{report_id}/metadata")
async def get_report_metadata(
    report_id: str,
    force_refresh: bool = False,
    discovery=Depends(get_discovery),
):
    try:
        schema = await discovery.get_schema(report_id, force_refresh=force_refresh)
    except Exception as e:
        logger.error(f"Failed to load schema for report {report_id}: {e}")
        raise HTTPException(
            status_code=502,
            detail=f"Database Error: {str(e)}"
        )
    if not schema:
        raise HTTPException(status_code=404, detail=f"Report '{report_id}' not found.")
    return schema.model_dump()


@reports_router.get("/{report_id}/suggestions")
async def get_report_suggestions(
    report_id: str,
    connector=Depends(get_connector),
    orchestrator=Depends(get_orchestrator),
):
    try:
        questions = await orchestrator.get_dynamic_suggestions(report_id)
    except Exception as e:
        logger.warning(f"Failed to generate dynamic suggestions for {report_id}: {e}")
        questions = await connector.get_suggestions(report_id)
    return {"report_id": report_id, "questions": questions}


# ─────────────────────────────────────────────────────────────────────────────
# Export Router
# ─────────────────────────────────────────────────────────────────────────────

export_router = APIRouter(prefix="/export", tags=["Export"])


@export_router.post("", response_model=ExportResponse)
async def export_report(
    body: ExportRequest,
    store=Depends(get_store),
    export_engine=Depends(get_export_engine),
    orchestrator=Depends(get_orchestrator),
):
    session = store.get_session(body.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found.")

    print(f"[DEBUG EXPORT] Received ExportRequest: format={body.format}, session_id={body.session_id}, items_len={len(body.items) if body.items else 'None'}", flush=True)
    if body.items:
        for i, item in enumerate(body.items):
            print(f"  [DEBUG EXPORT] Item {i}: query={item.query}, result rows count={len(item.result.rows) if item.result and item.result.rows else 0}", flush=True)

    context = session.context
    
    if body.items:
        result = None
        items = body.items
    else:
        if not context.last_query_plan or not context.current_report_id:
            raise HTTPException(
                status_code=400,
                detail="No analytics result to export. Run a query first."
            )
        engine = orchestrator._get_engine(body.session_id)
        result = engine.execute_plan(context.last_query_plan)
        items = None

    report_name = "Analytics Copilot"
    if context.current_report_id:
        schema = store.get_cached_schema(context.current_report_id)
        report_name = schema.report_name if schema else context.current_report_id

    try:
        loop = asyncio.get_event_loop()
        file_path = await loop.run_in_executor(
            None,
            partial(
                export_engine.export,
                fmt=body.format,
                result=result,
                report_name=report_name,
                session_id=body.session_id,
                user_id=session.user_id,
                items=items,
            ),
        )
    except Exception as e:
        logger.exception(f"Export generation failed: {e}")
        raise HTTPException(status_code=500, detail=f"Export generation failed: {str(e)}")

    import os
    filename = os.path.basename(file_path)
    file_url = f"/api/export/download/{filename}"
    return ExportResponse(
        file_url=file_url,
        format=body.format,
        generated_at=datetime.utcnow(),
    )


@export_router.get("/download/{filename}")
async def download_export(filename: str):
    import os
    file_path = os.path.join(settings.EXPORT_OUTPUT_DIR, filename)
    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="Export file not found.")
    mime_map = {
        ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        ".pdf":  "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    }
    ext = os.path.splitext(filename)[1].lower()
    media_type = mime_map.get(ext, "application/octet-stream")
    return FileResponse(path=file_path, filename=filename, media_type=media_type)


# ─────────────────────────────────────────────────────────────────────────────
# Health Router
# ─────────────────────────────────────────────────────────────────────────────

health_router = APIRouter(prefix="/health", tags=["Health"])


@health_router.get("")
async def health_check(request: Request):
    orchestrator = request.app.state.orchestrator
    llm_ok = await orchestrator.llm.health_check()
    vector_store = getattr(request.app.state, "vector_store", None)
    vector_status = (await vector_store.health_check()) if vector_store else {"qdrant": "not initialised"}
    return {
        "status": "healthy" if llm_ok else "degraded",
        "timestamp": datetime.utcnow().isoformat(),
        "components": {
            "api": "ok",
            "llm": "ok" if llm_ok else "unavailable (Ollama not running)",
            "database": "ok",
            "vector_store": vector_status,
        },
        "version": settings.APP_VERSION,
    }


@health_router.post("/reload-token")
async def reload_token(connector=Depends(get_connector)):
    """Reload the RIL API bearer token from .env without restarting the server."""
    new_token = connector._reload_token_from_env()
    connector._raw_menu_cache = None
    connector._report_data_cache.clear()
    masked = (new_token[:8] + "…" + new_token[-4:]) if len(new_token) > 12 else "***"
    return {"status": "ok", "token": masked, "caches_cleared": True}


# ─────────────────────────────────────────────────────────────────────────────
# Admin Router — token push from browser bookmarklet
# ─────────────────────────────────────────────────────────────────────────────

admin_router = APIRouter(prefix="/admin", tags=["Admin"])


class TokenPushRequest(BaseModel):
    bearer_token: str
    refresh_token: Optional[str] = None


@admin_router.post("/token")
async def push_token(body: TokenPushRequest, connector=Depends(get_connector)):
    """
    Accept a fresh bearer token pushed from the browser bookmarklet.
    Updates the live connector immediately and persists to .env.
    """
    if not body.bearer_token:
        raise HTTPException(status_code=400, detail="bearer_token is required")
    connector._auth_token = body.bearer_token
    connector._raw_menu_cache = None
    connector._report_data_cache.clear()
    connector._write_token_to_env(body.bearer_token, body.refresh_token or "")
    masked = body.bearer_token[:8] + "…" + body.bearer_token[-4:]
    logger.info(f"Bearer token updated via bookmarklet: {masked}")
    return {"status": "ok", "token": masked, "caches_cleared": True}
