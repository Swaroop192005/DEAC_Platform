"""
DEAC Platform — Query Translator
Converts validated JSON QueryPlan objects into executable DuckDB SQL.
This translator is GENERIC and METADATA-DRIVEN — not report-specific.
No hardcoded column names, table names, or report logic.
"""

import logging
from typing import Optional

from backend.models import (
    QueryPlan, QueryOperation, FilterOperator, SortDirection,
)

logger = logging.getLogger(__name__)

# The in-memory DuckDB table is always named 'dataset'
TABLE_NAME = "dataset"

# Map from FilterOperator to SQL operator string
OPERATOR_MAP = {
    FilterOperator.EQUAL_TO: "=",
    FilterOperator.NOT_EQUAL_TO: "!=",
    FilterOperator.GREATER_THAN: ">",
    FilterOperator.LESS_THAN: "<",
    FilterOperator.GREATER_OR_EQUAL: ">=",
    FilterOperator.LESS_OR_EQUAL: "<=",
    FilterOperator.CONTAINS: "LIKE",
    FilterOperator.STARTS_WITH: "LIKE",
    FilterOperator.IN: "IN",
    FilterOperator.IS_NULL: "IS NULL",
    FilterOperator.IS_NOT_NULL: "IS NOT NULL",
}


class QueryTranslator:
    """
    Translates a validated QueryPlan into a DuckDB SQL query string.
    All translation logic is metadata-driven using the plan's fields only.
    """

    def translate(self, plan: QueryPlan) -> str:
        """Entry point — dispatches to the correct translation method."""
        op = plan.operation

        if op == QueryOperation.MISSING_VALUES:
            return self._translate_missing_values(plan)

        if op in (QueryOperation.COUNT, QueryOperation.DISTRIBUTION):
            return self._translate_aggregate(plan, "COUNT(*)", "cnt")

        if op == QueryOperation.SUM:
            try:
                col = self._require_column(plan, prefer_non_group=True)
            except ValueError:
                # No numeric column — fall back to COUNT
                return self._translate_aggregate(plan, "COUNT(*)", "cnt")
            return self._translate_aggregate(plan, f"SUM(TRY_CAST({self._q(col)} AS DOUBLE))", "total")

        if op == QueryOperation.AVG:
            try:
                col = self._require_column(plan, prefer_non_group=True)
            except ValueError:
                return self._translate_aggregate(plan, "COUNT(*)", "cnt")
            return self._translate_aggregate(plan, f"AVG(TRY_CAST({self._q(col)} AS DOUBLE))", "average")

        if op == QueryOperation.MIN:
            try:
                col = self._require_column(plan, prefer_non_group=True)
            except ValueError:
                return self._translate_aggregate(plan, "COUNT(*)", "cnt")
            return self._translate_aggregate(plan, f"MIN(TRY_CAST({self._q(col)} AS DOUBLE))", "min_value")

        if op == QueryOperation.MAX:
            try:
                col = self._require_column(plan, prefer_non_group=True)
            except ValueError:
                return self._translate_aggregate(plan, "COUNT(*)", "cnt")
            return self._translate_aggregate(plan, f"MAX(TRY_CAST({self._q(col)} AS DOUBLE))", "max_value")

        if op == QueryOperation.TOP_N:
            return self._translate_top_n(plan)

        if op == QueryOperation.TREND:
            return self._translate_trend(plan)

        if op == QueryOperation.LIST:
            return self._translate_list(plan)

        # Default: full scan with filters
        return self._translate_list(plan)

    # ─────────────────────────────────────────────────────────────────────────
    # Translation Helpers
    # ─────────────────────────────────────────────────────────────────────────

    def _q(self, name: str) -> str:
        """Quote a column or identifier safely."""
        return f'"{name}"'

    def _require_column(self, plan: QueryPlan, prefer_non_group: bool = False) -> str:
        """
        Return the column to aggregate.
        If prefer_non_group is True (SUM/AVG/MIN/MAX with a group_by),
        prefer the first column that is NOT the group_by column.
        Falls back to the first column if no other is found.
        """
        if plan.columns:
            if prefer_non_group and plan.group_by:
                # Pick the first column that isn't the group_by column
                non_group = [c for c in plan.columns if c != plan.group_by]
                if non_group:
                    return non_group[0]
            return plan.columns[0]
        raise ValueError(
            f"Operation '{plan.operation}' requires at least one column to be specified."
        )

    def _literal(self, value) -> str:
        """Safely inline a value as a SQL literal."""
        if value is None:
            return "NULL"
        if isinstance(value, bool):
            return "TRUE" if value else "FALSE"
        if isinstance(value, (int, float)):
            return str(value)
        # Bug 4 fix: strip surrounding quotes the LLM may have added around string values
        # e.g. "'MTO Successfully Received'" → "MTO Successfully Received"
        s = str(value)
        if len(s) >= 2 and (
            (s.startswith("'") and s.endswith("'")) or
            (s.startswith('"') and s.endswith('"'))
        ):
            s = s[1:-1]
        escaped = s.replace("'", "''")
        return f"'{escaped}'"

    def _build_where_clause(self, plan: QueryPlan) -> tuple[str, list]:
        """Build an inline WHERE clause from plan filters.
        Values are inlined as literals (safe: plan comes from validated LLM output,
        never from raw user string concatenation).
        """
        if not plan.filters:
            return "", []

        clauses = []

        for f in plan.filters:
            col = self._q(f.column)

            if f.operator == FilterOperator.IS_NULL:
                clauses.append(f"{col} IS NULL")

            elif f.operator == FilterOperator.IS_NOT_NULL:
                clauses.append(f"{col} IS NOT NULL")

            elif f.operator == FilterOperator.CONTAINS:
                escaped = str(f.value).replace("'", "''")
                clauses.append(f"{col} ILIKE '%{escaped}%'")

            elif f.operator == FilterOperator.STARTS_WITH:
                escaped = str(f.value).replace("'", "''")
                clauses.append(f"{col} ILIKE '{escaped}%'")

            elif f.operator == FilterOperator.IN:
                values = f.value if isinstance(f.value, list) else [f.value]
                # Check if any values are strings. If so, perform case-insensitive match
                if any(isinstance(v, str) for v in values):
                    literals = ", ".join(self._literal(str(v).lower()) for v in values)
                    clauses.append(f"LOWER({col}) IN ({literals})")
                else:
                    literals = ", ".join(self._literal(v) for v in values)
                    clauses.append(f"{col} IN ({literals})")

            else:
                op = OPERATOR_MAP.get(f.operator, "=")
                if isinstance(f.value, str):
                    # For string comparisons, do case-insensitive match
                    if op == "=":
                        clauses.append(f"LOWER({col}) = LOWER({self._literal(f.value)})")
                    elif op == "!=":
                        clauses.append(f"LOWER({col}) != LOWER({self._literal(f.value)})")
                    else:
                        clauses.append(f"{col} {op} {self._literal(f.value)}")
                else:
                    clauses.append(f"{col} {op} {self._literal(f.value)}")

        where = "WHERE " + " AND ".join(clauses)
        return where, []  # params always empty — literals are inline

    def _build_order_clause(self, alias: str, plan: QueryPlan) -> str:
        direction = "DESC" if plan.sort == SortDirection.DESC else "ASC"
        return f"ORDER BY {alias} {direction}"

    def _build_limit_clause(self, plan: QueryPlan) -> str:
        if plan.limit:
            return f"LIMIT {int(plan.limit)}"
        return ""

    # ─────────────────────────────────────────────────────────────────────────
    # Concrete Translations
    # ─────────────────────────────────────────────────────────────────────────

    def _translate_aggregate(
        self, plan: QueryPlan, agg_expr: str, agg_alias: str
    ) -> str:
        where, _ = self._build_where_clause(plan)

        if plan.group_by_expr:
            # SQL expression grouping (e.g. SUBSTR("JOB_IDENTIFIER", 1, 3))
            # Reject anything with statement terminators or comment markers.
            raw_expr = plan.group_by_expr.strip()
            if ";" in raw_expr or "--" in raw_expr or "/*" in raw_expr:
                raise ValueError(
                    f"Unsafe characters in groupByExpr: {raw_expr!r}"
                )
            order = self._build_order_clause(agg_alias, plan)
            limit = self._build_limit_clause(plan)
            parts = [
                f"SELECT {raw_expr} AS group_label, {agg_expr} AS {agg_alias}",
                f"FROM {TABLE_NAME}",
            ]
            if where:
                parts.append(where)
            parts.append(f"GROUP BY {raw_expr}")
            parts.append(order)
            if limit:
                parts.append(limit)
        elif plan.group_by:
            group_col = self._q(plan.group_by)
            order = self._build_order_clause(agg_alias, plan)
            limit = self._build_limit_clause(plan)
            parts = [
                f"SELECT {group_col}, {agg_expr} AS {agg_alias}",
                f"FROM {TABLE_NAME}",
            ]
            if where:
                parts.append(where)
            parts.append(f"GROUP BY {group_col}")
            parts.append(order)
            if limit:
                parts.append(limit)
        else:
            parts = [
                f"SELECT {agg_expr} AS {agg_alias}",
                f"FROM {TABLE_NAME}",
            ]
            if where:
                parts.append(where)

        sql = "\n".join(parts) + ";"
        logger.debug(f"Translated SQL:\n{sql}")
        return sql

    def _translate_top_n(self, plan: QueryPlan) -> str:
        """Top-N by a column value."""
        where, _ = self._build_where_clause(plan)
        
        # If columns has only 1 item, it's likely the sorting/ordering column.
        # We select all columns (*) to show row context details instead of a single column of values.
        if plan.columns and len(plan.columns) == 1:
            cols = "*"
            order_col = plan.columns[0]
        else:
            cols = (
                ", ".join(self._q(c) for c in plan.columns)
                if plan.columns else "*"
            )
            order_col = plan.columns[0] if plan.columns else plan.group_by or "1"
            
        direction = "DESC" if plan.sort == SortDirection.DESC else "ASC"
        limit = self._build_limit_clause(plan)

        parts = [f"SELECT {cols}", f"FROM {TABLE_NAME}"]
        if where:
            parts.append(where)
        
        order_expr = "1" if order_col == "1" else self._q(order_col)
        parts.append(f"ORDER BY {order_expr} {direction}")
        if limit:
            parts.append(limit)

        sql = "\n".join(parts) + ";"
        return sql

    def _translate_trend(self, plan: QueryPlan) -> str:
        """Trend over a date/time column."""
        date_col = plan.group_by or (plan.columns[0] if plan.columns else None)
        if not date_col:
            raise ValueError("Trend analysis requires a date/time column specified in groupBy or columns.")

        value_col = next(
            (c for c in plan.columns if c != date_col), None
        )
        where, _ = self._build_where_clause(plan)
        agg = f"SUM({self._q(value_col)})" if value_col else "COUNT(*)"
        agg_alias = "metric"
        direction = "ASC"  # Trends always ascending by date

        parts = [
            f"SELECT {self._q(date_col)}, {agg} AS {agg_alias}",
            f"FROM {TABLE_NAME}",
        ]
        if where:
            parts.append(where)
        parts.append(f"GROUP BY {self._q(date_col)}")
        parts.append(f"ORDER BY {self._q(date_col)} {direction}")
        if plan.limit:
            parts.append(f"LIMIT {int(plan.limit)}")

        return "\n".join(parts) + ";"

    def _translate_list(self, plan: QueryPlan) -> str:
        """Simple SELECT with optional filters, ordering, and limit."""
        where, _ = self._build_where_clause(plan)
        cols = (
            ", ".join(self._q(c) for c in plan.columns)
            if plan.columns else "*"
        )
        order_col = plan.columns[0] if plan.columns else None
        direction = "DESC" if plan.sort == SortDirection.DESC else "ASC"

        parts = [f"SELECT {cols}", f"FROM {TABLE_NAME}"]
        if where:
            parts.append(where)
        if order_col:
            parts.append(f"ORDER BY {self._q(order_col)} {direction}")
        if plan.limit:
            parts.append(f"LIMIT {int(plan.limit)}")

        return "\n".join(parts) + ";"

    def _translate_missing_values(self, plan: QueryPlan) -> str:
        """
        Count NULL or empty values per column.
        Uses DuckDB's UNPIVOT-like approach via UNION ALL.
        """
        target_cols = plan.columns or []
        if not target_cols:
            raise ValueError(
                "missing_values operation requires at least one column specified."
            )

        union_parts = []
        for col in target_cols:
            union_parts.append(
                f"SELECT '{col}' AS column_name, "
                f"COUNT(*) FILTER (WHERE {self._q(col)} IS NULL OR CAST({self._q(col)} AS VARCHAR) = '') "
                f"AS missing_count, "
                f"COUNT(*) AS total_count "
                f"FROM {TABLE_NAME}"
            )

        sql = "\nUNION ALL\n".join(union_parts) + ";"
        return sql

    # ─────────────────────────────────────────────────────────────────────────
    # Explanation (for UI display)
    # ─────────────────────────────────────────────────────────────────────────

    def explain(self, plan: QueryPlan) -> str:
        """Return a human-readable explanation of what the query does."""
        parts = []
        if plan.operation:
            parts.append(f"Operation: {plan.operation.value}")
        if plan.group_by_expr:
            parts.append(f"Grouped by expression: {plan.group_by_expr}")
        elif plan.group_by:
            parts.append(f"Grouped by: {plan.group_by}")
        if plan.filters:
            filter_str = ", ".join(
                f"{f.column} {f.operator.value} {f.value}" for f in plan.filters
            )
            parts.append(f"Filters: {filter_str}")
        if plan.limit:
            parts.append(f"Showing top {plan.limit}")
        if plan.sort:
            parts.append(f"Sorted: {plan.sort.value}")
        return " | ".join(parts) if parts else "Full dataset scan"
