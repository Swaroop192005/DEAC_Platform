"""
DEAC Platform — Dashboard API Connector
Supports two modes:
  - USE_MOCK_API=true  → calls local mock-api (localhost:8001) for development
  - USE_MOCK_API=false → calls real RIL Oracle APIs (GetMenuDetails + GetReportDetails)

No hardcoded report IDs or column names anywhere.
"""

import asyncio
import logging
import re
import time
from pathlib import Path
from typing import Any, Optional

import httpx
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
)

from backend.config.settings import get_settings
from backend.core.vector_store import VectorStore
from backend.models import (
    NavigationTree, NavigationNode,
    ReportSchema, ColumnSchema, ColumnType,
    UserPermissions, GlossaryTerm,
)

logger = logging.getLogger(__name__)
settings = get_settings()


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _infer_column_type(value) -> ColumnType:
    """Infer column type from a sample value."""
    if value is None:
        return ColumnType.UNKNOWN
    if isinstance(value, bool):
        return ColumnType.BOOLEAN
    if isinstance(value, (int, float)):
        return ColumnType.NUMBER
    if isinstance(value, str):
        if re.match(r"\d{4}-\d{2}-\d{2}", value):
            return ColumnType.DATE
        # Try numeric string
        try:
            float(value)
            return ColumnType.NUMBER
        except (ValueError, TypeError):
            pass
        return ColumnType.STRING
    return ColumnType.UNKNOWN


def _report_id_to_int(report_id: str) -> int:
    """Convert report_id (may be '78' or '78.0') to integer."""
    try:
        return int(float(str(report_id).strip()))
    except (ValueError, TypeError):
        # Fallback: extract the first contiguous sequence of digits, or default to 0
        digits = re.findall(r"\d+", str(report_id))
        if digits:
            try:
                return int(digits[0])
            except:
                pass
        return 0


def _normalise_row(row: dict) -> dict:
    """Strip whitespace from string values."""
    return {
        k: (v.strip() if isinstance(v, str) else v)
        for k, v in row.items()
    }


# ─────────────────────────────────────────────────────────────────────────────
# Connector
# ─────────────────────────────────────────────────────────────────────────────

class DashboardAPIConnector:
    """
    Unified async connector for RIL dashboard APIs.

    MODE A (USE_MOCK_API=true — local dev):
        Navigation : GET  http://localhost:8001/api/navigation
        Report data: GET  http://localhost:8001/api/reports/{id}/data?page=N

    MODE B (USE_MOCK_API=false — production):
        Navigation : GET  RIL_MENU_API_URL   (GetMenuDetails)
        Report data: POST RIL_REPORT_API_URL (GetReportDetails, body={"reportId": N})
    """

    def __init__(self, auth_token: Optional[str] = None):
        self._auth_token = auth_token or settings.RIL_API_BEARER_TOKEN
        self._use_mock = settings.USE_MOCK_API
        self._token_expires_at: float = 0.0  # epoch seconds; 0 = unknown

        # ── Mode-specific URLs ────────────────────────────────────────────────
        self._mock_base   = settings.DASHBOARD_API_BASE_URL.rstrip("/")
        self._menu_url    = settings.RIL_MENU_API_URL
        self._report_url  = settings.RIL_REPORT_API_URL

        # ── In-process caches ─────────────────────────────────────────────────
        self._raw_menu_cache: Optional[list[dict]] = None   # raw GetMenuDetails rows
        self._report_data_cache: dict[str, list[dict]] = {} # report_id → rows

        # ── Optional vector store (set by main.py after startup) ─────────────
        self._vector_store: Optional[VectorStore] = None

        logger.info(
            f"DashboardAPIConnector ready. "
            f"Mode: {'MOCK' if self._use_mock else 'PRODUCTION (RIL Oracle)'}"
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Internal HTTP helpers
    # ─────────────────────────────────────────────────────────────────────────

    def _reload_token_from_env(self) -> str:
        """Re-read RIL_API_BEARER_TOKEN from .env so a restart isn't needed after token rotation."""
        import os
        from pathlib import Path
        for candidate in ("backend/.env", ".env"):
            path = Path(candidate)
            if not path.exists():
                continue
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line.startswith("RIL_API_BEARER_TOKEN="):
                    token = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if token:
                        self._auth_token = token
                        os.environ["RIL_API_BEARER_TOKEN"] = token
                        logger.info("Bearer token reloaded from .env (no restart needed)")
                        return token
        logger.warning("Could not find RIL_API_BEARER_TOKEN in any .env file")
        return self._auth_token

    def _ril_headers(self) -> dict:
        import os
        token = self._auth_token or os.environ.get("RIL_API_BEARER_TOKEN", "")
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    async def _auto_refresh_token(self) -> bool:
        """Call ssodev.ril.com/gentoken/fetchToken with the MYSSO cookie to get a fresh bearer token."""
        if not settings.RIL_SSO_MYSSO_COOKIE:
            logger.debug("RIL_SSO_MYSSO_COOKIE not configured — skipping auto-refresh")
            return False
        try:
            cookie_parts = [f"MYSSO={settings.RIL_SSO_MYSSO_COOKIE}"]
            if settings.RIL_SSO_SID_COOKIE:
                cookie_parts.insert(0, f"CU_NJ_Mysso_DEV.sid={settings.RIL_SSO_SID_COOKIE}")
            async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
                resp = await client.get(
                    settings.RIL_SSO_FETCH_TOKEN_URL,
                    headers={
                        "applicationcode": settings.RIL_SSO_APPLICATION_CODE,
                        "cookie": "; ".join(cookie_parts),
                        "origin": "https://rpmg1dev.ril.com",
                        "referer": "https://rpmg1dev.ril.com/",
                        "accept": "application/json, text/plain, */*",
                    },
                )
                resp.raise_for_status()
                data: dict = resp.json()
                new_token: str = data.get("access_token", "")
                refresh_token: str = data.get("refresh_token", "")
                expires_in: int = int(data.get("expires_in_sec", 3600))
                if not new_token:
                    logger.warning(f"fetchToken returned no access_token: {data}")
                    return False
                self._auth_token = new_token
                self._token_expires_at = time.time() + expires_in - 60
                self._write_token_to_env(new_token, refresh_token)
                logger.info(f"Bearer token auto-refreshed (expires in {expires_in}s)")
                return True
        except Exception as exc:
            logger.warning(f"Auto token refresh failed: {exc}")
            return False

    def _write_token_to_env(self, token: str, refresh_token: str = "") -> None:
        """Persist updated tokens to .env so they survive a server restart."""
        for candidate in ("backend/.env", ".env"):
            env_path = Path(candidate)
            if not env_path.exists():
                continue
            try:
                content = env_path.read_text(encoding="utf-8")
                content = re.sub(
                    r"^RIL_API_BEARER_TOKEN=.*$",
                    f"RIL_API_BEARER_TOKEN={token}",
                    content,
                    flags=re.MULTILINE,
                )
                if refresh_token:
                    if re.search(r"^RIL_REFRESH_TOKEN=", content, re.MULTILINE):
                        content = re.sub(
                            r"^RIL_REFRESH_TOKEN=.*$",
                            f"RIL_REFRESH_TOKEN={refresh_token}",
                            content,
                            flags=re.MULTILINE,
                        )
                    else:
                        content = content.rstrip("\n") + f"\nRIL_REFRESH_TOKEN={refresh_token}\n"
                env_path.write_text(content, encoding="utf-8")
                logger.debug(f"Tokens persisted to {env_path}")
            except Exception as exc:
                logger.warning(f"Could not write token to {env_path}: {exc}")
            return

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type(httpx.TransportError),
        reraise=True,
    )
    async def _get_json(self, url: str, params: Optional[dict] = None) -> Any:
        async with httpx.AsyncClient(timeout=settings.DASHBOARD_API_TIMEOUT, follow_redirects=True) as client:
            resp = await client.get(url, params=params, headers=self._ril_headers())
            if resp.status_code in (401, 403):
                self._reload_token_from_env()
                resp = await client.get(url, params=params, headers=self._ril_headers())
            resp.raise_for_status()
            return resp.json()

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10),
        retry=retry_if_exception_type(httpx.TransportError),
        reraise=True,
    )
    async def _post_json(self, url: str, payload: dict) -> Any:
        async with httpx.AsyncClient(timeout=settings.DASHBOARD_API_TIMEOUT, follow_redirects=True) as client:
            resp = await client.post(url, json=payload, headers=self._ril_headers())
            if resp.status_code in (401, 403):
                self._reload_token_from_env()
                resp = await client.post(url, json=payload, headers=self._ril_headers())
            resp.raise_for_status()
            return resp.json()

    # ─────────────────────────────────────────────────────────────────────────
    # Navigation — builds tree from GetMenuDetails
    # ─────────────────────────────────────────────────────────────────────────

    async def _fetch_menu_raw(self) -> list[dict]:
        """
        Fetch raw list from GetMenuDetails (cached in-process).
        Each item has: REPORT_ID, TAB_NAME, SUB_TAB_NAME, REP_DESC, ISACTIVE …
        """
        if self._raw_menu_cache is not None:
            return self._raw_menu_cache

        if self._use_mock:
            data = await self._get_json(f"{self._mock_base}/api/navigation/raw")
            records = data if isinstance(data, list) else []
        else:
            data = await self._get_json(self._menu_url)
            records = data if isinstance(data, list) else data.get("data", [])

        # Only active reports
        records = [
            r for r in records
            if r.get("ISACTIVE", "Y") == "Y" and r.get("ISACTIVE_APP", "Y") == "Y"
        ]
        self._raw_menu_cache = records
        logger.info(f"Menu fetched: {len(records)} active reports")
        return records

    async def get_navigation(self) -> NavigationTree:
        """
        Build NavigationTree from GetMenuDetails response.
        Groups: TAB_NAME (domain) → SUB_TAB_NAME (subdomain) → reports (leaves).
        """
        if self._use_mock:
            return await self._get_mock_navigation()

        records = await self._fetch_menu_raw()

        # Build nested structure
        domains: dict[str, dict[str, list[NavigationNode]]] = {}
        for r in records:
            tab     = (r.get("TAB_NAME")     or "OTHER").strip()
            sub_tab = (r.get("SUB_TAB_NAME") or tab).strip()
            rid     = str(_report_id_to_int(r["REPORT_ID"]))
            name    = (r.get("REP_DESC") or r.get("REP_LONG_DESC") or rid).strip()

            if tab not in domains:
                domains[tab] = {}
            if sub_tab not in domains[tab]:
                domains[tab][sub_tab] = []
            domains[tab][sub_tab].append(
                NavigationNode(id=rid, name=name, type="REPORT")
            )

        # Build NavigationTree
        domain_nodes: list[NavigationNode] = []
        for tab_name, subdomains in sorted(domains.items()):
            sub_nodes: list[NavigationNode] = []
            for sub_name, report_nodes in sorted(subdomains.items()):
                sub_id = f"{tab_name}_{sub_name}".replace(" ", "_").upper()
                sub_nodes.append(
                    NavigationNode(id=sub_id, name=sub_name, children=sorted(report_nodes, key=lambda n: n.name))
                )
            tab_id = tab_name.replace(" ", "_").upper()
            domain_nodes.append(NavigationNode(id=tab_id, name=tab_name, children=sub_nodes))

        return NavigationTree(domains=domain_nodes)

    async def _get_mock_navigation(self) -> NavigationTree:
        """Fetch navigation from local mock API."""
        data = await self._get_json(f"{self._mock_base}/api/navigation")
        domains = [self._parse_mock_node(d) for d in data.get("domains", [])]
        return NavigationTree(domains=domains)

    def _parse_mock_node(self, raw: dict) -> NavigationNode:
        children = [self._parse_mock_node(c) for c in raw.get("children", [])]
        return NavigationNode(
            id=raw["id"], name=raw["name"],
            type=raw.get("type"), children=children,
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Report Data — GetReportDetails
    # ─────────────────────────────────────────────────────────────────────────

    async def _fetch_report_rows(self, report_id: str) -> list[dict]:
        """
        Fetch all rows for a report. Checks in-process cache first.
        Production: POST GetReportDetails {"reportId": N}
        Mock:       GET  /api/reports/{id}/data  (paginated)
        """
        if report_id in self._report_data_cache:
            logger.info(f"[{report_id}] Using in-process data cache ({len(self._report_data_cache[report_id])} rows)")
            return self._report_data_cache[report_id]

        if self._use_mock:
            rows = await self._fetch_mock_paginated(report_id)
        else:
            rows = await self._fetch_ril_report(report_id)

        self._report_data_cache[report_id] = rows
        return rows

    async def _fetch_ril_report(self, report_id: str) -> list[dict]:
        """
        POST GetReportDetails with {"REPORT_ID": N}.
        Handles both: plain list response or {"data": [...]} wrapped response.
        """
        payload = {"REPORT_ID": _report_id_to_int(report_id)}
        logger.info(f"[{report_id}] Fetching from RIL GetReportDetails...")
        data = await self._post_json(self._report_url, payload)

        # Normalise response shape
        if isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            rows = (
                data.get("data")
                or data.get("rows")
                or data.get("result")
                or data.get("Data")
                or []
            )
        else:
            rows = []

        rows = [_normalise_row(r) for r in rows]
        logger.debug(f"[{report_id}] Raw Oracle response (first 3 rows): {rows[:3]}")
        
        # Check for RIL generic Oracle database errors
        if rows and len(rows) == 1:
            first_row = rows[0]
            if "'ERROR'" in first_row or "ERROR" in first_row:
                error_msg = first_row.get("'ERROR'") or first_row.get("ERROR")
                logger.error(f"[{report_id}] RIL Oracle DB returned error row: {first_row}")
                raise ValueError(
                    f"RIL Oracle database returned error: {error_msg}. "
                    "This usually indicates a database connection or permission issue in the DEV gateway."
                )

        logger.info(f"[{report_id}] Fetched {len(rows)} rows from RIL API")
        return rows

    async def _fetch_mock_paginated(self, report_id: str) -> list[dict]:
        """Paginate through mock API to collect all rows."""
        all_rows: list[dict] = []
        page = 1
        page_size = settings.DEFAULT_PAGE_SIZE

        while True:
            url = f"{self._mock_base}/api/reports/{report_id}/data"
            data = await self._get_json(url, params={"page": page, "pageSize": page_size})
            rows = data.get("data", data.get("rows", []))
            if not rows:
                break
            all_rows.extend(rows)

            total = data.get("total", data.get("totalRows", 0))
            if total and len(all_rows) >= total:
                break

            page += 1

        logger.info(f"[{report_id}] Fetched {len(all_rows)} rows from mock API")
        return all_rows

    # ─────────────────────────────────────────────────────────────────────────
    # Public: collect data (used by analytics engine)
    # ─────────────────────────────────────────────────────────────────────────

    async def collect_all_data(
        self,
        report_id: str,
        filters: Optional[list] = None,
    ) -> list[dict]:
        """
        Main method called by the orchestrator to get all rows for a report.
        Returns a list of row dicts ready to load into DuckDB.
        """
        return await self._fetch_report_rows(report_id)

    # ─────────────────────────────────────────────────────────────────────────
    # Report Metadata — inferred from data rows
    # ─────────────────────────────────────────────────────────────────────────

    async def get_report_metadata(self, report_id: str) -> ReportSchema:
        """
        Infer report schema from the first few rows of data.
        Also enriches with menu metadata (report name, description).
        """
        rows = await self._fetch_report_rows(report_id)

        # Get report name/description from menu
        report_name = report_id
        description = None
        if not self._use_mock and self._raw_menu_cache:
            for r in self._raw_menu_cache:
                if str(_report_id_to_int(r["REPORT_ID"])) == str(_report_id_to_int(report_id)):
                    report_name = r.get("REP_DESC") or report_id
                    description = r.get("REP_LONG_DESC") or r.get("REP_DESC")
                    break

        if not rows:
            return ReportSchema(
                report_id=report_id,
                report_name=report_name,
                description=description,
                columns=[],
            )

        # Infer schema from first row
        sample = rows[0]
        columns = []
        for col_name, sample_val in sample.items():
            col_type = _infer_column_type(sample_val)
            # Collect up to 5 unique non-null samples
            samples = []
            for row in rows[:50]:
                v = row.get(col_name)
                if v is not None and v not in samples:
                    samples.append(v)
                if len(samples) >= 5:
                    break
            columns.append(ColumnSchema(
                name=col_name,
                type=col_type,
                sample_values=samples,
            ))

        return ReportSchema(
            report_id=report_id,
            report_name=report_name,
            description=description,
            columns=columns,
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Search — filter navigation by keyword
    # ─────────────────────────────────────────────────────────────────────────

    async def search_reports(self, query: str) -> list[dict]:
        """
        Search reports by query.
        Priority:
          1. Semantic vector search (Qdrant) — handles synonyms and natural phrasing
          2. Keyword fallback — exact substring match on name/tab/sub/id
        Mock mode still uses the mock API endpoint first.
        """
        q = query.strip().lower()
        if not q:
            return []

        if self._use_mock:
            try:
                data = await self._get_json(
                    f"{self._mock_base}/api/reports/search",
                    params={"q": query}
                )
                return data.get("reports", data if isinstance(data, list) else [])
            except Exception as e:
                logger.warning(f"Mock search failed, falling back to nav search: {e}")

        # ── 1. Semantic search via Qdrant ─────────────────────────────────────
        if self._vector_store and self._vector_store.is_available():
            try:
                vector_results = await self._vector_store.search_reports(query)
                if vector_results:
                    # Enrich with path from menu cache
                    return [
                        {
                            "reportId":    r["reportId"],
                            "name":        r["name"],
                            "path":        f"{r.get('tab_name', '')} › {r.get('sub_tab_name', '')}",
                            "description": r["name"],
                        }
                        for r in vector_results
                    ]
            except Exception as e:
                logger.warning(f"Vector search failed, falling back to keyword: {e}")

        # ── 2. Keyword fallback ───────────────────────────────────────────────
        records = await self._fetch_menu_raw()
        results = []
        for r in records:
            rid  = str(_report_id_to_int(r["REPORT_ID"]))
            name = (r.get("REP_DESC") or "").strip()
            long = (r.get("REP_LONG_DESC") or "").strip()
            tab  = (r.get("TAB_NAME") or "").strip()
            sub  = (r.get("SUB_TAB_NAME") or "").strip()

            if q in name.lower() or q in long.lower() or q in tab.lower() or q in sub.lower() or q in rid:
                results.append({
                    "reportId": rid,
                    "name": name,
                    "path": f"{tab} › {sub}",
                    "description": long or name,
                })

        return results

    # ─────────────────────────────────────────────────────────────────────────
    # Suggestions — quick-fire questions for a report
    # ─────────────────────────────────────────────────────────────────────────

    async def get_suggestions(self, report_id: str) -> list[str]:
        """Return canned suggestion questions for a report."""
        if self._use_mock:
            try:
                data = await self._get_json(
                    f"{self._mock_base}/api/reports/{report_id}/suggestions"
                )
                return data.get("questions") or data.get("suggestions") or []
            except Exception:
                pass
        # Generic fallback suggestions for any report
        return [
            "How many records are in this report?",
            "Show me the top 10 entries",
            "What are the unique values in the first column?",
            "Summarise this report",
        ]

    # ─────────────────────────────────────────────────────────────────────────
    # Permissions (stub — extend with real auth later)
    # ─────────────────────────────────────────────────────────────────────────

    async def get_user_permissions(self, user_id: str) -> UserPermissions:
        """Return user permissions. Currently grants full access."""
        if self._use_mock:
            try:
                data = await self._get_json(
                    f"{self._mock_base}/api/users/{user_id}/permissions"
                )
                return UserPermissions(**data)
            except Exception:
                pass
        # Default: full access
        return UserPermissions(
            userId=user_id,
            role="admin",
            allowedReports=["*"],
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Cache control
    # ─────────────────────────────────────────────────────────────────────────

    def clear_cache(self, report_id: Optional[str] = None):
        """Clear cached data. Pass report_id to clear a single report."""
        if report_id:
            self._report_data_cache.pop(report_id, None)
            logger.info(f"Cleared data cache for report {report_id}")
        else:
            self._raw_menu_cache = None
            self._report_data_cache.clear()
            logger.info("Cleared all connector caches")

    async def close(self):
        """No-op — httpx clients are created per-request."""
        pass

    # ─────────────────────────────────────────────────────────────────────────
    # Health check
    # ─────────────────────────────────────────────────────────────────────────

    async def health_check(self) -> dict:
        """Verify connectivity to the upstream API."""
        try:
            if self._use_mock:
                await self._get_json(f"{self._mock_base}/api/navigation")
                return {"status": "ok", "mode": "mock"}
            else:
                await self._get_json(self._menu_url)
                return {"status": "ok", "mode": "production"}
        except Exception as e:
            return {"status": "error", "error": str(e)}
