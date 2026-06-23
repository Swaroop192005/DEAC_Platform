"""
DEAC Platform — Metadata Discovery Layer
Dynamically discovers report schemas and navigation tree.
Priority: Metadata API → Payload inference → SQLite cache.
No report IDs, column names, or schemas are hardcoded.
"""

import asyncio
import logging
from typing import Optional

from backend.core.api_connector import DashboardAPIConnector
from backend.db.sqlite_store import SQLiteStore
from backend.models import ReportSchema, NavigationTree, ColumnType

logger = logging.getLogger(__name__)


class _ServerError(Exception):
    """Raised when the upstream API returns an HTTP error — signals that retrying the same endpoint is pointless."""


class MetadataDiscovery:
    """
    Discovers and caches report schemas and navigation trees dynamically.
    All discovery is driven by runtime API calls — nothing is hardcoded.
    """

    def __init__(self, connector: DashboardAPIConnector, store: SQLiteStore, vector_store=None):
        self.connector = connector
        self.store = store
        self._vector_store = vector_store

    # ─────────────────────────────────────────────────────────────────────────
    # Schema Discovery
    # ─────────────────────────────────────────────────────────────────────────

    async def get_schema(
        self, report_id: str, force_refresh: bool = False
    ) -> Optional[ReportSchema]:
        """
        Get report schema using the following priority chain:
        1. SQLite cache (if not stale and not poisoned)
        2. Metadata API
        3. Payload inference from data API
        Returns None if schema cannot be determined.
        """
        # Ensure menu details are loaded first so we resolve correct report names
        if not self.connector._use_mock and self.connector._raw_menu_cache is None:
            try:
                await self.connector._fetch_menu_raw()
            except Exception as e:
                logger.warning(f"[{report_id}] Pre-fetching menu for name resolution failed: {e}")

        token = (getattr(self.connector, '_auth_token', '') or '').strip()
        if not force_refresh and token:
            cached = self.store.get_cached_schema(report_id)
            if cached:
                if self._is_poisoned_schema(cached):
                    logger.warning(f"[{report_id}] Stale poisoned schema found in cache, evicting...")
                    self.store.delete_cached_schema(report_id)
                else:
                    logger.debug(f"[{report_id}] Schema served from cache")
                    return cached

        # Priority 1: Metadata API
        try:
            schema = await self._fetch_from_metadata_api(report_id)
        except _ServerError:
            logger.warning(f"[{report_id}] Skipping payload inference — server error means same endpoint would fail again")
            return None

        # Priority 2: Payload inference (infer from first rows of data)
        if schema is None:
            logger.info(f"[{report_id}] Metadata API unavailable, inferring from payload")
            try:
                schema = await self.connector.get_report_metadata(report_id)
            except Exception as e:
                logger.warning(f"[{report_id}] Payload inference also failed: {e}")
                schema = None

        if schema and not self._is_poisoned_schema(schema):
            self.store.cache_report_schema(schema)
            logger.info(f"[{report_id}] Schema cached with {len(schema.columns)} columns")
            # Index column names into Qdrant for fuzzy resolution (fire-and-forget)
            if self._vector_store and self._vector_store.is_available():
                asyncio.create_task(
                    self._vector_store.index_report_columns(report_id, schema.columns)
                )
        elif schema and self._is_poisoned_schema(schema):
            logger.error(f"[{report_id}] Refusing to cache poisoned schema (columns: {[c.name for c in schema.columns]})")
            schema = None  # treat as failed

        return schema

    @staticmethod
    def _is_poisoned_schema(schema) -> bool:
        """Return True if schema has no columns or only ERROR-sentinel columns."""
        if not schema.columns:
            return False  # empty is OK — report may genuinely have no data yet
        col_names = [c.name.strip("'") for c in schema.columns]
        return col_names == ["ERROR"] or all("ERROR" in n for n in col_names)

    async def _fetch_from_metadata_api(self, report_id: str) -> Optional[ReportSchema]:
        try:
            schema = await self.connector.get_report_metadata(report_id)
            return schema
        except ValueError as e:
            # ValueError means the Oracle DB explicitly returned an error row.
            # Do NOT fall through to payload inference — it will hit the same error.
            logger.warning(f"[{report_id}] Metadata API returned Oracle error: {e}")
            raise  # propagate to caller so it surfaces to the router
        except Exception as e:
            if hasattr(e, 'response'):
                # HTTP error from the server — payload inference hits the same endpoint, skip it.
                logger.warning(f"[{report_id}] Metadata API server error (skipping inference): {e}")
                raise _ServerError(str(e)) from e
            logger.warning(f"[{report_id}] Metadata API unavailable: {e}")
            return None

    async def ensure_schema_loaded(self, report_id: str) -> ReportSchema:
        """Like get_schema but raises if schema cannot be discovered."""
        schema = await self.get_schema(report_id)
        if schema is None:
            raise RuntimeError(
                f"Cannot determine schema for report '{report_id}'. "
                "Metadata API unavailable and payload inference failed."
            )
        return schema

    def get_column_names(self, report_id: str) -> list[str]:
        """Return column names from cache (sync, for validator use)."""
        schema = self.store.get_cached_schema(report_id)
        if schema:
            return schema.column_names()
        return []

    def get_numeric_columns(self, report_id: str) -> list[str]:
        """Return numeric column names from cache (sync, for validator use)."""
        schema = self.store.get_cached_schema(report_id)
        if schema:
            return schema.numeric_columns()
        return []

    def column_type(self, report_id: str, column_name: str) -> Optional[ColumnType]:
        """Return the type of a specific column from cache."""
        schema = self.store.get_cached_schema(report_id)
        if not schema:
            return None
        col = schema.get_column(column_name)
        return col.type if col else None

    # ─────────────────────────────────────────────────────────────────────────
    # Navigation Discovery
    # ─────────────────────────────────────────────────────────────────────────

    async def get_navigation(self, force_refresh: bool = False) -> NavigationTree:
        """
        Get the full navigation tree.
        Returns cached tree if available, otherwise fetches from API.
        Cache is bypassed when no bearer token is present — an empty token
        must hit the API so the user receives a clear auth error rather than
        silently seeing stale report names.
        """
        token = (getattr(self.connector, '_auth_token', '') or '').strip()
        if not force_refresh and token:
            cached = self.store.get_cached_navigation()
            if cached:
                logger.debug("Navigation tree served from cache")
                return cached

        tree = await self.connector.get_navigation()
        self.store.cache_navigation(tree)
        logger.info(
            f"Navigation tree cached with {len(tree.domains)} top-level domains"
        )
        return tree

    def find_report_in_tree(
        self, tree: NavigationTree, report_id: str
    ) -> Optional[dict]:
        """Find a report node by ID in the navigation tree. Returns breadcrumb path."""
        for domain in tree.domains:
            result = self._search_node(domain, report_id, [])
            if result:
                return result
        return None

    def _search_node(self, node, target_id: str, path: list) -> Optional[dict]:
        current_path = path + [{"id": node.id, "name": node.name}]
        if node.id == target_id:
            return {"node": node, "path": current_path}
        for child in node.children:
            result = self._search_node(child, target_id, current_path)
            if result:
                return result
        return None

    def list_all_report_ids(self, tree: NavigationTree) -> list[str]:
        """Collect all leaf report IDs from navigation tree."""
        ids: list[str] = []
        for domain in tree.domains:
            self._collect_leaf_ids(domain, ids)
        return ids

    def _collect_leaf_ids(self, node, ids: list):
        if node.is_leaf():
            ids.append(node.id)
        for child in node.children:
            self._collect_leaf_ids(child, ids)

    # ─────────────────────────────────────────────────────────────────────────
    # Bulk Schema Warm-up
    # ─────────────────────────────────────────────────────────────────────────

    async def warm_up_cache(self, report_ids: list[str]):
        """
        Pre-fetch schemas for a list of report IDs.
        Useful at startup to populate cache in the background.
        """
        for report_id in report_ids:
            try:
                await self.get_schema(report_id)
            except Exception as e:
                logger.warning(f"[{report_id}] Cache warm-up failed: {e}")
