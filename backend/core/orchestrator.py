"""
DEAC Platform — Conversation Orchestrator
Central state machine for multi-turn conversations.
Manages session context, intent routing, follow-up resolution, and response assembly.
"""

import asyncio
import hashlib
import json
import logging
from functools import partial
from typing import Optional

from backend.config.settings import get_settings
from backend.core.analytics_engine import AnalyticsEngine
from backend.core.api_connector import DashboardAPIConnector
from backend.core.llm_client import LLMClient
from backend.core.metadata_discovery import MetadataDiscovery
from backend.core.query_translator import QueryTranslator
from backend.core.query_validator import QueryValidator
from backend.core.vector_store import VectorStore
from backend.db.sqlite_store import SQLiteStore
from backend.models import (
    AnalyticsResult, ChatRequest, ChatResponse, ConversationContext,
    Message, QueryIntent, QueryOperation, QueryPlan, ReportCatalogEntry,
    Session, UserPermissions,
)

logger = logging.getLogger(__name__)
settings = get_settings()

GREETING_RESPONSE = (
    "👋 Hello! I'm **DEAC** — your Dynamic Enterprise Analytics Copilot.\n\n"
    "I can help you explore and analyze enterprise report data using natural language.\n\n"
    "To get started, please select a **domain** from the navigation panel on the left, "
    "or type the name of the report you'd like to explore."
)


class ConversationOrchestrator:
    """
    Orchestrates the full conversation lifecycle:
    1. Session management
    2. Intent detection (via LLM)
    3. Routing to correct sub-system
    4. Context tracking across follow-up questions
    5. Response assembly
    """

    def __init__(
        self,
        store: SQLiteStore,
        connector: DashboardAPIConnector,
        discovery: MetadataDiscovery,
        llm: LLMClient,
        export_engine=None,
        vector_store=None,
    ):
        self.store = store
        self.connector = connector
        self.discovery = discovery
        self.llm = llm
        self.export_engine = export_engine
        self._vector_store: Optional[VectorStore] = vector_store
        self.validator = QueryValidator(discovery)
        self.translator = QueryTranslator()
        # Per-session analytics engines (in-memory, not persisted)
        self._engines: dict[str, AnalyticsEngine] = {}

    # ─────────────────────────────────────────────────────────────────────────
    # Session Management
    # ─────────────────────────────────────────────────────────────────────────

    def get_or_create_session(self, session_id: str, user_id: str) -> Session:
        session = self.store.get_session(session_id)
        if not session:
            session = Session(
                session_id=session_id,
                user_id=user_id,
                context=ConversationContext(),
            )
            self.store.create_session(session)
            logger.info(f"New session created: {session_id} for user {user_id}")
        return session

    def _get_engine(self, session_id: str) -> AnalyticsEngine:
        if session_id not in self._engines:
            self._engines[session_id] = AnalyticsEngine()
        return self._engines[session_id]

    def close_session(self, session_id: str):
        engine = self._engines.pop(session_id, None)
        if engine:
            engine.close()

    # ─────────────────────────────────────────────────────────────────────────
    # Main Chat Handler
    # ─────────────────────────────────────────────────────────────────────────

    async def handle_message(self, request: ChatRequest) -> ChatResponse:
        """
        Main entry point. Routes the user message through the full pipeline.
        """
        session = self.get_or_create_session(request.session_id, request.user_id)
        context = session.context

        # Persist user message
        user_msg = Message(
            session_id=request.session_id,
            role="user",
            content=request.message,
        )
        self.store.add_message(user_msg)

        # ── Conversational Report Search & Selection Interception ─────────────
        import re
        message_clean = request.message.strip().lower()

        # Greeting Intent Detection
        greeting_patterns = [
            r"^(?:hi|hii|hello|hey|yo|greetings|good\s+morning|good\s+afternoon|good\s+evening)\b",
            r"^hi+$"
        ]
        if any(re.search(pat, message_clean) for pat in greeting_patterns):
            msg_text = (
                "👋 Hello! I'm **DEAC** — your Dynamic Enterprise Analytics Copilot.\n\n"
                "I can help you explore and analyze enterprise report data using natural language.\n\n"
                "To get started, search for a report by typing its name or keyword (e.g. `Seat Ring` or `MTO`), "
                "or type **List reports** to see the available options!"
            )
            assistant_msg = Message(
                session_id=request.session_id,
                role="assistant",
                content=msg_text,
                metadata={}
            )
            self.store.add_message(assistant_msg)
            return ChatResponse(
                session_id=request.session_id,
                message=msg_text,
                result=None,
                intent=QueryIntent.NAVIGATE,
                suggestions=["List reports", "Seat Ring"],
                export_available=False
            )
        
        def _report_id_to_int_str(rid_str: str) -> str:
            try:
                return str(int(float(rid_str)))
            except:
                return rid_str
            
        report_id_to_select = None

        # 1. Match "select/load/open/fetch report <id>" — "report" keyword is required
        #    to prevent "show 5 records where..." being misread as "select report 5".
        select_cmd_match = re.search(r"\b(?:select|load|open|show|fetch)\s+report\s+([a-zA-Z0-9_-]+)\b", message_clean)
        if select_cmd_match:
            report_id_to_select = select_cmd_match.group(1)
        # 2. Match the suggestion format "Select Report <id> - <name>" (alphanumeric supported)
        elif message_clean.startswith("select report "):
            suggest_match = re.search(r"^select report\s+([a-zA-Z0-9_-]+)(?:\s+-|\b)", message_clean)
            if suggest_match:
                report_id_to_select = suggest_match.group(1)
        # 3. Check if the message is exactly a number (only when no report is active)
        elif message_clean.isdigit() and not context.current_report_id:
            report_id_to_select = message_clean
        # 4. Check if it contains "(ID: <id>)" (alphanumeric supported)
        elif "(id: " in message_clean:
            id_match = re.search(r"\(id:\s*([a-zA-Z0-9_-]+)\)", message_clean)
            if id_match:
                report_id_to_select = id_match.group(1)

        # 5. Check if the message is exactly a known report ID directly
        if not report_id_to_select:
            try:
                tree = await self.discovery.get_navigation()
                all_ids = self.discovery.list_all_report_ids(tree)
                for rid in all_ids:
                    if rid.lower() == message_clean:
                        report_id_to_select = rid
                        break
            except:
                pass

        # Handle Report Selection
        if report_id_to_select:
            report_id_to_select = _report_id_to_int_str(report_id_to_select)
            try:
                tree = await self.discovery.get_navigation()
                all_ids = self.discovery.list_all_report_ids(tree)
                if report_id_to_select in all_ids:
                    schema = await self.discovery.get_schema(report_id_to_select)
                    report_name = schema.report_name if schema else f"Report {report_id_to_select}"

                    # Resolve a better name from the navigation tree if schema fetch failed
                    if not schema:
                        nav_node = self.discovery.find_report_in_tree(tree, report_id_to_select)
                        if nav_node:
                            report_name = nav_node["node"].name

                    self.set_report_context(
                        session_id=request.session_id,
                        user_id=request.user_id,
                        report_id=report_id_to_select,
                        report_name=report_name
                    )

                    suggestions = await self.get_dynamic_suggestions(report_id_to_select)
                    if schema:
                        msg_text = f"✅ Report **{report_name}** selected. Ask me anything about it!"
                    else:
                        msg_text = (
                            f"✅ Report **{report_name}** selected, but its schema could not be loaded right now "
                            f"(the Oracle API returned an error). You can still try querying — it will fetch data on demand."
                        )
                    
                    assistant_msg = Message(
                        session_id=request.session_id,
                        role="assistant",
                        content=msg_text,
                        metadata={"report": report_id_to_select}
                    )
                    self.store.add_message(assistant_msg)
                    
                    return ChatResponse(
                        session_id=request.session_id,
                        message=msg_text,
                        result=None,
                        intent=QueryIntent.NAVIGATE,
                        suggestions=suggestions,
                        export_available=False,
                        selected_report_id=report_id_to_select,
                        selected_report_name=report_name
                    )
            except Exception as e:
                logger.error(f"Error selecting report {report_id_to_select}: {e}", exc_info=True)
                is_auth_error = "401" in str(e) or "403" in str(e)
                if is_auth_error:
                    msg_text = (
                        f"⚠️ **Could not load report (ID: {report_id_to_select}).**\n\n"
                        f"The RIL API rejected the request — your **bearer token has likely expired**.\n\n"
                        f"**Fix:** Paste a fresh token into `backend/.env` → `RIL_API_BEARER_TOKEN=<token>` "
                        f"and save. It reloads automatically within 5 seconds."
                    )
                else:
                    msg_text = (
                        f"⚠️ **Could not load report (ID: {report_id_to_select}).**\n\n"
                        f"The RIL Oracle API returned an error: {str(e)[:200]}"
                    )
                assistant_msg = Message(
                    session_id=request.session_id,
                    role="assistant",
                    content=msg_text,
                    metadata={}
                )
                self.store.add_message(assistant_msg)
                return ChatResponse(
                    session_id=request.session_id,
                    message=msg_text,
                    result=None,
                    intent=QueryIntent.NAVIGATE,
                    suggestions=["List reports"],
                    export_available=False,
                )

        # Handle List Reports Request
        message_clean_stripped = re.sub(r"[.?!,\s]+$", "", message_clean).strip()
        message_clean_stripped = re.sub(r"\bplease\b", "", message_clean_stripped).strip()
        
        list_patterns = [
            r"\b(?:list|show|view|get|display|what|which|available)\s+(?:all\s+)?(?:active\s+)?(?:the\s+)?reports?$",
            r"\ball\s+reports?$",
            r"\bwhat\s+reports\b",
            r"\bwhich\s+reports\b",
            r"^reports?$",
            r"^list$",
            r"^help$"
        ]
        
        is_list_request = any(re.search(pat, message_clean_stripped) for pat in list_patterns)

        if is_list_request:
            try:
                records = await self.connector._fetch_menu_raw()
                if records:
                    sorted_records = sorted(
                        records,
                        key=lambda r: (r.get("REP_DESC") or "").strip().upper()
                    )
                    catalog = [
                        ReportCatalogEntry(
                            id=_report_id_to_int_str(r["REPORT_ID"]),
                            name=r.get("REP_DESC", f"Report {_report_id_to_int_str(r['REPORT_ID'])}")
                        )
                        for r in sorted_records
                    ]
                    msg_text = f"📋 **{len(catalog)} active reports available.** Browse below and click to select one."
                else:
                    catalog = []
                    msg_text = "⚠️ No active reports were found in the system. The report catalog may be empty or temporarily unavailable."

                assistant_msg = Message(
                    session_id=request.session_id,
                    role="assistant",
                    content=msg_text,
                    metadata={}
                )
                self.store.add_message(assistant_msg)

                return ChatResponse(
                    session_id=request.session_id,
                    message=msg_text,
                    result=None,
                    intent=QueryIntent.NAVIGATE,
                    suggestions=[],
                    export_available=False,
                    report_catalog=catalog if catalog else None,
                )
            except Exception as e:
                logger.error(f"Error listing reports: {e}", exc_info=True)
                msg_text = "⚠️ I couldn't load the report list right now — the catalog service may be temporarily unavailable. Please try again shortly."
                assistant_msg = Message(
                    session_id=request.session_id,
                    role="assistant",
                    content=msg_text,
                    metadata={}
                )
                self.store.add_message(assistant_msg)
                return ChatResponse(
                    session_id=request.session_id,
                    message=msg_text,
                    result=None,
                    intent=QueryIntent.NAVIGATE,
                    suggestions=["Help"],
                    export_available=False
                )

        # ── Fast Describe Intercept (skip LLM for common schema questions) ────
        describe_patterns = [
            r"\b(?:what|tell|describe|explain|show|list)\b.{0,20}\b(?:column|field|structure|schema|about|contain|available)\b",
            r"\bwhat\s+(?:is|are)\s+(?:this\s+)?report\b",
            r"\b(?:describe|explain)\s+(?:this\s+)?report\b",
            r"\bwhat\s+can\s+i\s+ask\b",
            r"\bwhat\s+(?:data|information)\s+(?:is|does)\b",
        ]
        if context.current_report_id and any(re.search(pat, message_clean) for pat in describe_patterns):
            response_text, result, suggestions = await self._handle_describe(context)
            assistant_msg = Message(
                session_id=request.session_id,
                role="assistant",
                content=response_text,
                metadata={"intent": QueryIntent.DESCRIBE.value},
            )
            self.store.add_message(assistant_msg)
            return ChatResponse(
                session_id=request.session_id,
                message=response_text,
                result=None,
                intent=QueryIntent.DESCRIBE,
                suggestions=suggestions,
                export_available=False,
            )

        # ── Fast Missing-Values Intercept (LLM misclassifies "find missing values") ──
        missing_value_patterns = [
            r"\b(?:find|show|get|check|list|count|any|are\s+there)\b.{0,25}\b(?:missing|null|empty|blank)\b",
            r"\b(?:missing|null|empty|blank)\s+(?:value|data|field|record|cell)s?\b",
            r"\bmissing\s+values?\b",
            r"\bnull\s+values?\b",
            r"\bhow\s+many\s+(?:null|missing|empty|blank)\b",
        ]
        if context.current_report_id and any(re.search(pat, message_clean) for pat in missing_value_patterns):
            mv_plan = QueryPlan(
                intent=QueryIntent.QUERY,
                operation=QueryOperation.MISSING_VALUES,
                columns=[],
                report=context.current_report_id,
            )
            response_text, result, suggestions = await self._handle_query(mv_plan, context, request)
            assistant_msg = Message(
                session_id=request.session_id,
                role="assistant",
                content=response_text,
                metadata={"intent": QueryIntent.QUERY.value, "operation": QueryOperation.MISSING_VALUES.value},
            )
            self.store.add_message(assistant_msg)
            self._update_context(context, mv_plan, result)
            self.store.update_session_context(request.session_id, context)
            return ChatResponse(
                session_id=request.session_id,
                message=response_text,
                result=result,
                intent=QueryIntent.QUERY,
                suggestions=suggestions,
                export_available=result is not None,
            )

        # Check for search intents even if report is selected
        is_explicit_search = False
        search_query = request.message
        if message_clean.startswith("search "):
            is_explicit_search = True
            search_query = request.message[7:].strip()
        elif message_clean.startswith("search for "):
            is_explicit_search = True
            search_query = request.message[11:].strip()
        elif "change report" in message_clean or "switch report" in message_clean:
            is_explicit_search = True
            search_query = message_clean.replace("change report to", "").replace("switch report to", "").replace("change report", "").replace("switch report", "").strip()

        # Handle Search Flow
        if not context.current_report_id or is_explicit_search:
            try:
                search_results = await self.connector.search_reports(search_query)
                if search_results:
                    results_to_show = search_results[:6]
                    msg_text = "🔍 **I found the following reports matching your search:**\n\n"
                    suggestions = []
                    for r in results_to_show:
                        msg_text += f"- **{r['name']}** (ID: {r['reportId']})\n"
                        suggestions.append(f"Select Report {r['reportId']} - {r['name']}")
                    msg_text += "\n*Click one of the options below or type the report name/ID to select it.*"
                    
                    assistant_msg = Message(
                        session_id=request.session_id,
                        role="assistant",
                        content=msg_text,
                        metadata={}
                    )
                    self.store.add_message(assistant_msg)
                    
                    return ChatResponse(
                        session_id=request.session_id,
                        message=msg_text,
                        result=None,
                        intent=QueryIntent.NAVIGATE,
                        suggestions=suggestions,
                        export_available=False
                    )
                else:
                    if not context.current_report_id:
                        # No results and no active report — never call the LLM; it always
                        # returns UNKNOWN for bare keywords with no schema context.
                        msg_text = (
                            f"🔍 **No reports found matching \"{request.message.strip()}\".**\n\n"
                            "Try a different keyword (e.g. a report name, domain, or ID), "
                            "or type **List reports** to browse all available reports."
                        )
                        assistant_msg = Message(
                            session_id=request.session_id,
                            role="assistant",
                            content=msg_text,
                            metadata={}
                        )
                        self.store.add_message(assistant_msg)
                        return ChatResponse(
                            session_id=request.session_id,
                            message=msg_text,
                            result=None,
                            intent=QueryIntent.NAVIGATE,
                            suggestions=["List reports"],
                            export_available=False
                        )
                    else:
                        # Report is active but explicit search found nothing — clear the
                        # search flag so the message falls through to the LLM analytics path.
                        is_explicit_search = False
            except Exception as e:
                logger.error(f"Error searching reports: {e}", exc_info=True)

        # Get recent history for LLM context
        history = self.store.get_messages(
            request.session_id, limit=settings.LLM_CONTEXT_MESSAGES
        )

        # Build context summary for LLM
        context_summary = self._build_context_summary(context)

        # Get schema for current report (if any)
        schema = None
        if context.current_report_id:
            schema = self.store.get_cached_schema(context.current_report_id)

        # ── LLM: Generate query plan ─────────────────────────────────────────
        plan = await self.llm.generate_query_plan(
            user_message=request.message,
            schema=schema,
            context_summary=context_summary,
            message_history=history[:-1],  # Exclude the just-added message
        )

        # Normalize plan.report immediately to a valid report ID
        if plan.report:
            plan.report = await self._resolve_report_id(plan.report, context)

        # ── Route by intent ──────────────────────────────────────────────────
        response_text, result, suggestions = await self._route_intent(
            plan, context, session, request
        )

        # Persist assistant response
        assistant_msg = Message(
            session_id=request.session_id,
            role="assistant",
            content=response_text,
            metadata={
                "intent": plan.intent.value if plan.intent else None,
                "operation": plan.operation.value if plan.operation else None,
                "report": plan.report,
            },
        )
        self.store.add_message(assistant_msg)

        # Update session context
        self._update_context(context, plan, result)
        self.store.update_session_context(request.session_id, context)

        return ChatResponse(
            session_id=request.session_id,
            message=response_text,
            result=result,
            intent=plan.intent,
            suggestions=suggestions,
            export_available=result is not None,
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Intent Router
    # ─────────────────────────────────────────────────────────────────────────

    async def _route_intent(
        self,
        plan: QueryPlan,
        context: ConversationContext,
        session: Session,
        request: ChatRequest,
    ) -> tuple[str, Optional[AnalyticsResult], list[str]]:
        intent = plan.intent
        if intent == QueryIntent.UNKNOWN:
            return "⚠️ I am sorry, but I am not allowed to answer questions outside the domain of enterprise reports and data analytics.", None, []

        if intent == QueryIntent.GREETING:
            return GREETING_RESPONSE, None, []

        if intent == QueryIntent.CLARIFY:
            msg = plan.clarify_question or "Could you please clarify your question?"
            return msg, None, []

        if intent == QueryIntent.NAVIGATE:
            return await self._handle_navigate()

        if intent == QueryIntent.DESCRIBE:
            return await self._handle_describe(context)

        if intent == QueryIntent.EXPORT:
            return await self._handle_export(context, session, request.session_id)

        if intent in (QueryIntent.QUERY, QueryIntent.CHART):
            return await self._handle_query(plan, context, request)

        return "I didn't quite understand that. Could you rephrase?", None, []

    # ─────────────────────────────────────────────────────────────────────────
    # Query Handler (main analytics path)
    # ─────────────────────────────────────────────────────────────────────────

    async def _handle_query(
        self,
        plan: QueryPlan,
        context: ConversationContext,
        request: ChatRequest,
    ) -> tuple[str, Optional[AnalyticsResult], list[str]]:

        # Inherit report from context if not in plan
        if not plan.report and context.current_report_id:
            plan.report = context.current_report_id

        # Merge context filters only for list/detail operations.
        # Aggregate operations (count, sum, avg, distribution, chart, etc.) represent
        # new analytical questions — applying old filters from previous queries would
        # silently restrict scope (e.g. a J21P19 filter bleeding into a "distribution
        # of ALL job identifiers" request).
        _AGGREGATE_OPS = {
            QueryOperation.COUNT, QueryOperation.SUM, QueryOperation.AVG,
            QueryOperation.MIN, QueryOperation.MAX, QueryOperation.DISTRIBUTION,
            QueryOperation.TREND, QueryOperation.TOP_N,
        }
        is_aggregate = plan.operation in _AGGREGATE_OPS or plan.chart_type is not None

        if not is_aggregate and context.active_filters:
            if not plan.filters:
                plan.filters = context.active_filters.copy()
            else:
                # Merge: plan filters take priority; add non-conflicting context filters
                existing_cols = {f.column for f in plan.filters}
                for cf in context.active_filters:
                    # Never add a context filter for the group_by column — that would
                    # restrict the breakdown to a single value the user no longer wants
                    if cf.column not in existing_cols and cf.column != plan.group_by:
                        plan.filters.append(cf)

        # Ensure report schema is loaded
        if plan.report:
            await self.discovery.get_schema(plan.report)

        # Get user permissions
        permissions = await self._get_permissions(request.user_id)

        # Fuzzy-resolve any column names the LLM got slightly wrong
        clean_plan = await self._fuzzy_resolve_plan_columns(plan)

        # Validate
        validation = self.validator.validate(clean_plan, permissions)
        if not validation.valid:
            error_msg = "⚠️ **Query issue:**\n" + "\n".join(
                f"- {e}" for e in validation.errors
            )
            if validation.suggested_columns:
                error_msg += (
                    f"\n\n**Available columns:** "
                    + ", ".join(f"`{c}`" for c in validation.suggested_columns)
                )
            return error_msg, None, []

        clean_plan = validation.sanitized_plan
        if clean_plan is None:
            return "⚠️ Query validation failed unexpectedly.", None, []
        if not clean_plan.report:
            return "⚠️ No report is currently selected. Please select a report first.", None, []
        report_id: str = clean_plan.report

        if validation.warnings:
            logger.info(f"Validation warnings: {validation.warnings}")

        # Bug 3 fix: missing_values with no columns → use all schema columns
        if clean_plan.operation == QueryOperation.MISSING_VALUES and not clean_plan.columns:
            mv_schema = self.store.get_cached_schema(report_id)
            if mv_schema:
                clean_plan.columns = mv_schema.column_names()

        # Fetch all data from API (skip if same report already loaded in engine)
        engine = self._get_engine(request.session_id)
        if engine._current_report_id != report_id:
            logger.info(f"Fetching data for report {report_id}...")
            rows = await self.connector.collect_all_data(report_id)
            if not rows:
                return (
                    f"No data found for report **{report_id}**. "
                    "The report may be empty or your filters returned no results.",
                    None, []
                )
            engine.load_data(rows, report_id)
        else:
            logger.info(f"Reusing cached data for report {report_id} ({engine._row_count} rows)")

        # Execute query plan
        try:
            result = engine.execute_plan(clean_plan)
        except ValueError as exc:
            return f"⚠️ **Could not run that query:** {exc}", None, []

        # Generate natural language summary
        schema = self.store.get_cached_schema(report_id)
        report_name = schema.report_name if schema else report_id
        summary = await self.llm.summarize_result(clean_plan, result.rows, report_name, request.message)
        result.natural_language_summary = summary

        # Audit log
        plan_hash = hashlib.md5(
            json.dumps(clean_plan.model_dump(), default=str).encode()
        ).hexdigest()[:8]
        self.store.log_query_execution(
            session_id=request.session_id,
            user_id=request.user_id,
            report_id=report_id,
            plan_hash=plan_hash,
            duckdb_sql=result.duckdb_sql,
            row_count=result.total_rows,
            duration_ms=result.execution_time_ms,
        )

        # Build suggestions for follow-up
        suggestions = self._build_followup_suggestions(clean_plan, result)

        response = (
            f"**{report_name}**\n\n"
            f"{summary}\n\n"
            f"*{result.total_rows} result(s) returned*"
        )
        if validation.warnings:
            response += "\n\n⚠️ " + " | ".join(validation.warnings)

        return response, result, suggestions

    # ─────────────────────────────────────────────────────────────────────────
    # Describe Handler — answers questions about the report's schema/purpose
    # ─────────────────────────────────────────────────────────────────────────

    async def _handle_describe(
        self, context: ConversationContext
    ) -> tuple[str, None, list[str]]:
        """Answer questions about the selected report's structure and purpose."""
        if not context.current_report_id:
            return (
                "\U0001f4cb No report is currently selected. Please select a report from the navigation panel first, "
                "then I can describe its columns and structure for you!",
                None,
                ["List reports", "Help"],
            )

        schema = self.store.get_cached_schema(context.current_report_id)
        if not schema:
            # Try to fetch schema on demand
            try:
                schema = await self.discovery.get_schema(context.current_report_id)
            except Exception:
                pass

        if not schema:
            return (
                f"\u26a0\ufe0f I couldn't retrieve schema information for **{context.current_report_name or context.current_report_id}**. "
                "This may be a temporary API issue. Please try again shortly.",
                None,
                [],
            )

        report_name = schema.report_name
        col_count = len(schema.columns)
        description = schema.description or f"Enterprise report from the RWORKS system"

        # Build column listing grouped by type
        num_cols = [c for c in schema.columns if c.type.value == "NUMBER"]
        str_cols = [c for c in schema.columns if c.type.value == "STRING"]
        date_cols = [c for c in schema.columns if c.type.value == "DATE"]
        other_cols = [c for c in schema.columns if c.type.value not in ("NUMBER", "STRING", "DATE")]

        lines = [
            f"\U0001f4ca **{report_name}** (ID: `{schema.report_id}`)",
            f"",
            f"**Description:** {description}",
            f"",
            f"**This report has {col_count} column(s):**",
        ]

        if str_cols:
            lines.append(f"")  
            lines.append(f"\U0001f4dd *Text columns ({len(str_cols)}):* " + ", ".join(f"`{c.name}`" for c in str_cols))
        if num_cols:
            lines.append(f"")
            lines.append(f"\U0001f522 *Numeric columns ({len(num_cols)}):* " + ", ".join(f"`{c.name}`" for c in num_cols))
        if date_cols:
            lines.append(f"")
            lines.append(f"\U0001f4c5 *Date columns ({len(date_cols)}):* " + ", ".join(f"`{c.name}`" for c in date_cols))
        if other_cols:
            lines.append(f"")
            lines.append(f"\u2699\ufe0f *Other columns ({len(other_cols)}):* " + ", ".join(f"`{c.name}`" for c in other_cols))

        # Add sample values for a few key columns
        if schema.columns:
            sample_previews = []
            for col in schema.columns[:4]:
                if col.sample_values:
                    short = ", ".join(str(v) for v in col.sample_values[:3])
                    sample_previews.append(f"`{col.name}` → {short}")
            if sample_previews:
                lines.append(f"")
                lines.append(f"**Sample values:**")
                lines.extend(sample_previews)

        lines.append(f"")
        lines.append(f"*Ask me anything about this report — counts, totals, breakdowns, charts, or specific filters!*")

        msg = "\n".join(lines)

        suggestions = [
            "How many records are in this report?",
            "Show me the top 10 entries",
            f"Show a chart by {num_cols[0].name if num_cols else (str_cols[0].name if str_cols else 'column')}",
            "Find missing values",
        ]

        return msg, None, suggestions

    # ─────────────────────────────────────────────────────────────────────────
    # Navigation Handler
    # ─────────────────────────────────────────────────────────────────────────

    async def _handle_navigate(self) -> tuple[str, None, list[str]]:
        tree = await self.discovery.get_navigation()
        report_ids = self.discovery.list_all_report_ids(tree)
        return (
            f"I found **{len(report_ids)} reports** in the navigation tree. "
            "Please select one from the navigation panel, or tell me the name of the report.",
            None,
            [],
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Export Handler
    # ─────────────────────────────────────────────────────────────────────────

    async def _handle_export(
        self, context: ConversationContext, session: Session, session_id: str
    ) -> tuple[str, None, list[str]]:
        if not context.last_result_summary or not context.last_query_plan:
            return (
                "There's no result to export yet. Please run a query first, "
                "then ask me to export it.",
                None, []
            )

        if self.export_engine:
            try:
                import os
                engine = self._get_engine(session_id)
                result = engine.execute_plan(context.last_query_plan)
                schema = self.store.get_cached_schema(context.current_report_id or "")
                report_name = schema.report_name if schema else (context.current_report_name or context.current_report_id or "Report")

                loop = asyncio.get_event_loop()
                pdf_path, docx_path = await asyncio.gather(
                    loop.run_in_executor(None, partial(self.export_engine.export_pdf, result, report_name, session_id, session.user_id)),
                    loop.run_in_executor(None, partial(self.export_engine.export_docx, result, report_name, session_id, session.user_id)),
                )

                pdf_filename = os.path.basename(pdf_path)
                docx_filename = os.path.basename(docx_path)

                pdf_url = f"/exports/{pdf_filename}"
                docx_url = f"/exports/{docx_filename}"

                msg = (
                    "📄 **Your export files have been successfully generated!**\n\n"
                    "You can download them directly from the links below:\n"
                    f"- 📥 [**Download PDF Report**]({pdf_url})\n"
                    f"- 📥 [**Download DOCX Report**]({docx_url})\n\n"
                    "*(Note: You can also use the **Export** button in the top header or in the results card.)*"
                )
                return msg, None, []
            except Exception as e:
                logger.error(f"Error during auto-export in orchestrator: {e}", exc_info=True)

        return (
            "📄 Your export is being prepared. Use the **Export** button in the panel "
            "to download the PDF or DOCX file.",
            None, []
        )

    # ─────────────────────────────────────────────────────────────────────────
    # Context Management
    # ─────────────────────────────────────────────────────────────────────────

    def _build_context_summary(self, context: ConversationContext) -> Optional[str]:
        if not any([
            context.current_report_id,
            context.active_filters,
            context.last_result_summary,
            context.last_query_plan,
        ]):
            return None

        lines = []
        if context.current_report_id:
            lines.append(
                f"Selected report: {context.current_report_name} "
                f"(ID: {context.current_report_id})"
            )
        if context.current_domain:
            lines.append(f"Domain: {context.current_domain}")
        if context.active_filters:
            filters_str = ", ".join(
                f"{f.column} {f.operator.value} {f.value}"
                for f in context.active_filters
            )
            lines.append(f"Active filters: {filters_str}")
        if context.last_result_summary:
            lines.append(f"Last result: {context.last_result_summary}")
        if context.last_query_plan:
            plan = context.last_query_plan
            plan_details = []
            if plan.operation:
                plan_details.append(f"operation={plan.operation.value}")
            if plan.columns:
                plan_details.append(f"columns={plan.columns}")
            if plan.limit:
                plan_details.append(f"limit={plan.limit}")
            if plan.sort:
                plan_details.append(f"sort={plan.sort.value}")
            if plan.group_by_expr:
                plan_details.append(f"groupByExpr={plan.group_by_expr}")
            elif plan.group_by:
                plan_details.append(f"groupBy={plan.group_by}")
            if plan_details:
                lines.append(f"Last query plan: {', '.join(plan_details)}")

        return "\n".join(lines)

    def _update_context(
        self,
        context: ConversationContext,
        plan: QueryPlan,
        result: Optional[AnalyticsResult],
    ):
        if plan.report:
            context.current_report_id = plan.report
        if plan.filters:
            context.active_filters = plan.filters
        if plan.group_by:
            pass  # Could track last group_by
        if result:
            context.last_query_plan = plan
            context.last_result_summary = result.natural_language_summary
            context.last_result_shape = {
                "rows": result.total_rows,
                "columns": result.columns,
                "chart_type": result.chart_type.value if result.chart_type else None,
            }

    def set_report_context(
        self,
        session_id: str,
        user_id: str,
        report_id: str,
        report_name: str,
        domain: Optional[str] = None,
        subdomain: Optional[str] = None,
    ):
        """Called when user selects a report from the navigation tree."""
        session = self.get_or_create_session(session_id, user_id)
        session.context.current_report_id = report_id
        session.context.current_report_name = report_name
        session.context.current_domain = domain
        session.context.current_subdomain = subdomain
        session.context.active_filters = []  # Reset filters on report change
        self.store.update_session_context(session_id, session.context)

    # ─────────────────────────────────────────────────────────────────────────
    # Helpers
    # ─────────────────────────────────────────────────────────────────────────

    async def _get_permissions(self, user_id: str) -> Optional[UserPermissions]:
        try:
            return await self.connector.get_user_permissions(user_id)
        except Exception as e:
            logger.warning(f"Could not fetch permissions for {user_id}: {e}")
            return None

    def _build_followup_suggestions(
        self, plan: QueryPlan, result: AnalyticsResult
    ) -> list[str]:
        suggestions = []
        if result.chart_type:
            suggestions.append("Export this as PDF")
            suggestions.append("Export this as DOCX")
        if plan.group_by:
            suggestions.append(f"Show breakdown by another column")
        if plan.limit and result.total_rows >= (plan.limit or 0):
            suggestions.append("Show more results")
        suggestions.append("Find missing values")
        return suggestions[:4]

    async def _fuzzy_resolve_plan_columns(self, plan: QueryPlan) -> QueryPlan:
        """
        Before validation, try to fix column names the LLM got slightly wrong
        (synonyms, abbreviations, casing variants) using vector similarity.
        Only runs when a report is active and vector store is available.
        Returns the original plan unchanged if vector store is unavailable.
        """
        vs = self._vector_store
        if not vs or not vs.is_available():
            return plan

        report_id = plan.report
        if not report_id:
            return plan

        schema = self.store.get_cached_schema(report_id)
        if not schema:
            return plan

        available = set(schema.column_names())
        available_lower = {c.lower(): c for c in available}

        async def resolve(col: str) -> str:
            # Skip if already valid (exact or case-insensitive)
            if col in available or col.lower() in available_lower:
                return col
            resolved = await vs.find_closest_column(report_id, col)
            return resolved if resolved else col

        plan = plan.model_copy(deep=True)
        plan.columns  = [await resolve(c) for c in plan.columns]
        if plan.group_by:
            plan.group_by = await resolve(plan.group_by)
        # group_by_expr is a raw SQL expression — do NOT attempt column resolution on it
        for f in plan.filters:
            f.column = await resolve(f.column)

        return plan

    async def _resolve_report_id(self, report_ref: str, context: ConversationContext) -> str:
        """Resolve a report reference (name or ID) to a valid numeric or string report ID."""
        if not report_ref:
            return report_ref

        ref = str(report_ref).strip()

        # 1. Check if it's already a clean integer
        try:
            int_id = int(float(ref))
            return str(int_id)
        except (ValueError, TypeError):
            pass

        # 2. Get navigation tree and search for matching leaf report ID or name
        try:
            tree = await self.discovery.get_navigation()
            all_ids = self.discovery.list_all_report_ids(tree)
            ref_lower = ref.lower()

            # Direct match in tree IDs
            for rid in all_ids:
                if rid.lower() == ref_lower:
                    return rid

            # Match by report name/desc substring
            matches = []
            def search_leaves(node):
                if node.is_leaf():
                    # Check if reference is part of report name, or vice versa
                    if ref_lower in node.name.lower() or node.name.lower() in ref_lower:
                        matches.append(node)
                for child in node.children:
                    search_leaves(child)

            for domain in tree.domains:
                search_leaves(domain)

            if matches:
                # Prioritise exact match, then shortest name match
                matches.sort(key=lambda n: len(n.name))
                logger.info(f"Resolved report reference '{report_ref}' to ID '{matches[0].id}' ({matches[0].name})")
                return matches[0].id

        except Exception as e:
            logger.warning(f"Error resolving report ID from navigation: {e}")

        # 3. Fallback to current report ID in context if available
        if context.current_report_id:
            logger.info(f"Could not resolve report reference '{report_ref}', falling back to active report: {context.current_report_id}")
            return context.current_report_id

        return report_ref

    async def get_dynamic_suggestions(self, report_id: str) -> list[str]:
        """
        Fetch cached schema for report_id and dynamically generate suggestions using LLM,
        falling back to default suggestions on error.
        """
        try:
            schema = self.store.get_cached_schema(report_id)
            if not schema:
                schema = await self.discovery.get_schema(report_id)
            
            if schema:
                suggestions = await self.llm.generate_suggestions(schema)
                if suggestions:
                    return suggestions
        except Exception as e:
            logger.warning(f"Error generating dynamic suggestions for report {report_id}: {e}")
            
        return await self.connector.get_suggestions(report_id)
