"""
DEAC Platform — Query Validator
Validates structured query plans against report metadata and user permissions.
Returns detailed, actionable errors — never fails silently.
"""

import logging
from typing import Optional

from backend.models import (
    QueryPlan, ValidationResult, QueryOperation, ColumnType,
    FilterOperator, UserPermissions, ReportSchema,
)
from backend.core.metadata_discovery import MetadataDiscovery

logger = logging.getLogger(__name__)

# Operations that require numeric columns
NUMERIC_OPERATIONS = {
    QueryOperation.SUM,
    QueryOperation.AVG,
    QueryOperation.MIN,
    QueryOperation.MAX,
}

# Operators that do NOT require a value
VALUE_LESS_OPERATORS = {
    FilterOperator.IS_NULL,
    FilterOperator.IS_NOT_NULL,
}

MAX_ALLOWED_LIMIT = 1_000_000


class QueryValidator:
    """
    Validates a QueryPlan against:
    - Report metadata (existence, columns, types)
    - User permissions (RBAC)
    - Operation logic (type compatibility)
    - Business rules (limit caps, supported operations)
    """

    def __init__(self, discovery: MetadataDiscovery):
        self.discovery = discovery

    def validate(
        self,
        plan: QueryPlan,
        permissions: Optional[UserPermissions] = None,
    ) -> ValidationResult:
        errors: list[str] = []
        warnings: list[str] = []

        # ── 1. Report existence ──────────────────────────────────────────────
        if not plan.report:
            errors.append(
                "No report selected. Please select a report from the navigation tree first."
            )
            return ValidationResult(valid=False, errors=errors)

        schema = self.discovery.store.get_cached_schema(plan.report)
        if not schema:
            cached_ids = self.discovery.store.get_all_cached_report_ids()
            hint = (
                f" Known reports: {', '.join(cached_ids[:10])}" if cached_ids else ""
            )
            errors.append(f"Report '{plan.report}' not found.{hint}")
            return ValidationResult(valid=False, errors=errors)

        available_columns = schema.column_names()
        available_columns_lower = {c.lower(): c for c in available_columns}

        # ── 2. Permission check ──────────────────────────────────────────────
        if permissions and "*" not in permissions.allowed_reports and plan.report not in permissions.allowed_reports:
            errors.append(
                f"You don't have permission to access report '{plan.report}'. "
                f"Your role is '{permissions.role}'."
            )

        # ── 3. Operation validation ──────────────────────────────────────────
        if plan.operation:
            # Numeric operations need a numeric column
            if plan.operation in NUMERIC_OPERATIONS:
                target_cols = plan.columns or ([plan.group_by] if plan.group_by else [])
                for col in target_cols:
                    col_type = self.discovery.column_type(plan.report, col)
                    if col_type and col_type != ColumnType.NUMBER:
                        numeric_cols = self.discovery.get_numeric_columns(plan.report)
                        errors.append(
                            f"Operation '{plan.operation}' requires a numeric column, "
                            f"but '{col}' is {col_type.value}. "
                            f"Numeric columns available: {', '.join(numeric_cols) or 'none'}."
                        )

        # ── 4. Column existence ──────────────────────────────────────────────
        # The LLM sometimes puts SQL aggregate keywords in columns[] (e.g. "COUNT",
        # "SUM"). Strip these silently before validation — they are not real columns.
        SQL_AGGREGATE_KEYWORDS = {
            "count", "sum", "avg", "average", "min", "max", "distinct",
            "count(*)", "cnt", "total", "count_star",
        }
        plan.columns = [
            c for c in plan.columns
            if c.lower() not in SQL_AGGREGATE_KEYWORDS
        ]

        requested_cols = set(plan.columns)
        if plan.group_by:
            requested_cols.add(plan.group_by)
        for f in plan.filters:
            requested_cols.add(f.column)

        invalid_cols = []
        corrected_cols = {}
        for col in requested_cols:
            if col not in available_columns:
                # Case-insensitive match attempt
                match = available_columns_lower.get(col.lower())
                if match:
                    corrected_cols[col] = match
                    warnings.append(
                        f"Column '{col}' matched to '{match}' (case corrected)."
                    )
                else:
                    invalid_cols.append(col)

        if invalid_cols:
            errors.append(
                f"Column(s) not found: {', '.join(invalid_cols)}. "
                f"Available columns: {', '.join(available_columns)}."
            )

        # ── 5. Filter validation ─────────────────────────────────────────────
        for f in plan.filters:
            if f.operator not in VALUE_LESS_OPERATORS and f.value is None:
                errors.append(
                    f"Filter on '{f.column}' with operator '{f.operator}' requires a value."
                )

        # ── 6. Limit cap ─────────────────────────────────────────────────────
        sanitized_plan = plan.model_copy(deep=True)
        if plan.limit and plan.limit > MAX_ALLOWED_LIMIT:
            warnings.append(
                f"Limit {plan.limit} exceeds maximum {MAX_ALLOWED_LIMIT}. Capped automatically."
            )
            sanitized_plan.limit = MAX_ALLOWED_LIMIT

        # ── Apply case corrections ────────────────────────────────────────────
        if corrected_cols:
            new_columns = [corrected_cols.get(c, c) for c in sanitized_plan.columns]
            sanitized_plan.columns = new_columns
            if sanitized_plan.group_by:
                sanitized_plan.group_by = corrected_cols.get(
                    sanitized_plan.group_by, sanitized_plan.group_by
                )
            for f in sanitized_plan.filters:
                f.column = corrected_cols.get(f.column, f.column)

        # ── Final result ──────────────────────────────────────────────────────
        if errors:
            return ValidationResult(
                valid=False,
                errors=errors,
                warnings=warnings,
                suggested_columns=available_columns,
            )

        return ValidationResult(
            valid=True,
            errors=[],
            warnings=warnings,
            sanitized_plan=sanitized_plan,
            suggested_columns=available_columns,
        )
