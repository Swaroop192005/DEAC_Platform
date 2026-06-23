"""
DEAC Platform — Vector Store
Qdrant-backed semantic search for two use cases:
  1. Report search   — embed report names/descriptions from live API, search by query
  2. Column fuzzy resolution — embed column names per report, resolve LLM typos/synonyms

Both are fully dynamic (zero hardcoded domain knowledge).
Gracefully degrades to no-op if Qdrant or Ollama embeddings are unavailable.
"""

import asyncio
import hashlib
import logging
import os
from typing import Optional

import httpx
from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchValue,
    PointStruct,
    VectorParams,
)

from backend.config.settings import get_settings
from backend.models import ColumnSchema

logger = logging.getLogger(__name__)
settings = get_settings()

COLLECTION_REPORTS = settings.QDRANT_COLLECTION_REPORTS   # "report_descriptions"
COLLECTION_COLUMNS = "report_columns"


def _stable_id(text: str) -> int:
    """Convert an arbitrary string to a stable unsigned 63-bit integer for Qdrant point IDs."""
    return int(hashlib.md5(text.encode()).hexdigest(), 16) % (2 ** 63)


class VectorStore:
    """
    Thin wrapper around Qdrant + Ollama embeddings.
    All public methods are safe to call even when Qdrant / Ollama is down —
    they return empty results instead of raising.
    """

    def __init__(self):
        self._available = False
        self._mode = "none"

        # ── Try remote Qdrant server first ────────────────────────────────────
        try:
            client = QdrantClient(
                host=settings.QDRANT_HOST,
                port=settings.QDRANT_PORT,
                api_key=settings.QDRANT_API_KEY or None,
                timeout=3,
            )
            client.get_collections()   # connectivity probe
            self._client = client
            self._mode = "server"
            logger.info(
                f"VectorStore connected to Qdrant server "
                f"at {settings.QDRANT_HOST}:{settings.QDRANT_PORT}"
            )
        except Exception:
            # ── Fall back to embedded local storage ───────────────────────────
            try:
                storage_path = settings.QDRANT_STORAGE_PATH
                os.makedirs(storage_path, exist_ok=True)
                self._client = QdrantClient(path=storage_path)
                self._mode = "embedded"
                logger.info(
                    f"VectorStore using embedded local storage at '{storage_path}'"
                )
            except Exception as exc:
                logger.warning(
                    f"VectorStore unavailable (both server and embedded failed): {exc}"
                )
                return

        try:
            self._ensure_collections()
            self._available = True
        except Exception as exc:
            logger.warning(f"VectorStore collection setup failed: {exc}")

    # ─────────────────────────────────────────────────────────────────────────
    # Internals
    # ─────────────────────────────────────────────────────────────────────────

    def _ensure_collections(self):
        existing = {c.name for c in self._client.get_collections().collections}
        for name in (COLLECTION_REPORTS, COLLECTION_COLUMNS):
            if name not in existing:
                self._client.create_collection(
                    collection_name=name,
                    vectors_config=VectorParams(
                        size=settings.QDRANT_VECTOR_SIZE,
                        distance=Distance.COSINE,
                    ),
                )
                logger.info(f"Created Qdrant collection: {name}")

    async def _embed(self, text: str) -> Optional[list[float]]:
        """Call Ollama /api/embeddings to get a vector for `text`."""
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{settings.OLLAMA_BASE_URL}/api/embeddings",
                    json={"model": settings.EMBEDDING_MODEL, "prompt": text},
                )
                resp.raise_for_status()
                return resp.json().get("embedding")
        except Exception as exc:
            logger.debug(f"Embedding failed for '{text[:60]}': {exc}")
            return None

    # ─────────────────────────────────────────────────────────────────────────
    # Report Search
    # ─────────────────────────────────────────────────────────────────────────

    async def index_reports(self, records: list[dict]):
        """
        Embed every active report's name + tab + sub-tab from GetMenuDetails records
        and upsert into the report_descriptions collection.
        Called at startup (after navigation tree is loaded) and on nav refresh.
        """
        if not self._available:
            return

        points: list[PointStruct] = []
        for r in records:
            try:
                rid = str(int(float(str(r.get("REPORT_ID", 0)).strip())))
            except (ValueError, TypeError):
                continue

            name = (r.get("REP_DESC") or "").strip()
            long = (r.get("REP_LONG_DESC") or "").strip()
            tab  = (r.get("TAB_NAME") or "").strip()
            sub  = (r.get("SUB_TAB_NAME") or "").strip()

            # Embed a rich text combining all searchable fields
            text = " ".join(filter(None, [name, long, tab, sub]))
            if not text:
                continue

            vec = await self._embed(text)
            if vec is None:
                continue

            points.append(PointStruct(
                id=_stable_id(f"report:{rid}"),
                vector=vec,
                payload={
                    "report_id":   rid,
                    "name":        name,
                    "tab_name":    tab,
                    "sub_tab_name": sub,
                },
            ))

        if points:
            self._client.upsert(collection_name=COLLECTION_REPORTS, points=points)
            logger.info(f"[VectorStore] Indexed {len(points)} reports")

    async def search_reports(self, query: str, top_k: int = 6) -> list[dict]:
        """
        Semantic search over indexed reports.
        Returns list of {reportId, name, tab_name, sub_tab_name, score}.
        Returns [] if Qdrant/embedding unavailable.
        """
        if not self._available:
            return []

        vec = await self._embed(query)
        if vec is None:
            return []

        try:
            response = self._client.query_points(
                collection_name=COLLECTION_REPORTS,
                query=vec,
                limit=top_k,
                score_threshold=0.35,
            )
            hits = response.points
            return [
                {
                    "reportId":     (h.payload or {})["report_id"],
                    "name":         (h.payload or {})["name"],
                    "tab_name":     (h.payload or {}).get("tab_name", ""),
                    "sub_tab_name": (h.payload or {}).get("sub_tab_name", ""),
                    "score":        round(h.score, 3),
                }
                for h in hits
                if h.payload
            ]
        except Exception as exc:
            logger.warning(f"[VectorStore] search_reports failed: {exc}")
            return []

    # ─────────────────────────────────────────────────────────────────────────
    # Column Fuzzy Resolution
    # ─────────────────────────────────────────────────────────────────────────

    async def index_report_columns(self, report_id: str, columns: list[ColumnSchema]):
        """
        Embed each column name for `report_id` and upsert into report_columns.
        Called whenever a report schema is first discovered/cached.
        """
        if not self._available:
            return

        points: list[PointStruct] = []
        for col in columns:
            vec = await self._embed(col.name)
            if vec is None:
                continue
            points.append(PointStruct(
                id=_stable_id(f"col:{report_id}:{col.name}"),
                vector=vec,
                payload={
                    "report_id":   report_id,
                    "column_name": col.name,
                    "column_type": col.type.value,
                },
            ))

        if points:
            self._client.upsert(collection_name=COLLECTION_COLUMNS, points=points)
            logger.debug(f"[VectorStore] [{report_id}] Indexed {len(points)} columns")

    async def find_closest_column(
        self,
        report_id: str,
        column_name: str,
        threshold: float = 0.72,
    ) -> Optional[str]:
        """
        Given a column name the LLM produced that is NOT in the schema,
        return the closest real column name for `report_id` (if similarity ≥ threshold).
        Returns None if no good match or Qdrant unavailable.
        """
        if not self._available:
            return None

        vec = await self._embed(column_name)
        if vec is None:
            return None

        try:
            response = self._client.query_points(
                collection_name=COLLECTION_COLUMNS,
                query=vec,
                query_filter=Filter(
                    must=[
                        FieldCondition(
                            key="report_id",
                            match=MatchValue(value=report_id),
                        )
                    ]
                ),
                limit=1,
                score_threshold=threshold,
            )
            hits = response.points
            if hits and hits[0].payload:
                resolved = hits[0].payload["column_name"]
                logger.info(
                    f"[VectorStore] Fuzzy resolved column "
                    f"'{column_name}' → '{resolved}' "
                    f"(score={hits[0].score:.3f})"
                )
                return resolved
        except Exception as exc:
            logger.warning(f"[VectorStore] find_closest_column failed: {exc}")

        return None

    # ─────────────────────────────────────────────────────────────────────────
    # Health
    # ─────────────────────────────────────────────────────────────────────────

    def is_available(self) -> bool:
        return self._available

    async def health_check(self) -> dict:
        if not self._available:
            return {"qdrant": "unavailable", "embedding_model": "unchecked"}
        try:
            col_names = [c.name for c in self._client.get_collections().collections]
            embed_ok = await self._embed("ping") is not None
            return {
                "qdrant": "ok",
                "mode": self._mode,
                "collections": col_names,
                "embedding_model": settings.EMBEDDING_MODEL,
                "embedding_ok": embed_ok,
            }
        except Exception as exc:
            return {"qdrant": f"error: {exc}"}
