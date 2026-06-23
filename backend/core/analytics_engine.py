"""
DEAC Platform — Analytics Engine
DuckDB in-memory analytics with Polars pre-processing.
Data is fetched from APIs, loaded temporarily, executed, and discarded.
No report data is persisted to disk.
"""

import hashlib
import json
import logging
import time
from typing import Optional

import duckdb
import polars as pl

from backend.config.settings import get_settings
from backend.models import (
    AnalyticsResult, QueryPlan, ChartType, QueryOperation,
)
from backend.core.query_translator import QueryTranslator

logger = logging.getLogger(__name__)
settings = get_settings()

TABLE_NAME = "dataset"


class AnalyticsEngine:
    """
    Core analytics engine using DuckDB for in-memory SQL and Polars for pre-processing.
    One engine instance per analytics session — discarded after session ends.
    """

    def __init__(self):
        self.translator = QueryTranslator()
        self._conn: Optional[duckdb.DuckDBPyConnection] = None
        self._current_report_id: Optional[str] = None
        self._row_count: int = 0

    def _get_conn(self) -> duckdb.DuckDBPyConnection:
        if self._conn is None:
            self._conn = duckdb.connect(database=":memory:")
            self._conn.execute(
                f"SET threads TO {settings.DUCKDB_THREADS};"
            )
            self._conn.execute(
                f"SET memory_limit='{settings.DUCKDB_MEMORY_LIMIT}';"
            )
            logger.debug("DuckDB in-memory connection established")
        return self._conn

    def close(self):
        """Explicitly release DuckDB connection and all in-memory data."""
        if self._conn:
            self._conn.close()
            self._conn = None
            logger.debug("DuckDB connection closed and memory released")

    # ─────────────────────────────────────────────────────────────────────────
    # Data Loading
    # ─────────────────────────────────────────────────────────────────────────

    def load_data(self, rows: list[dict], report_id: str) -> int:
        """
        Load raw API rows into DuckDB via Polars DataFrame.
        Applies type coercion and null normalization.
        Returns the number of rows loaded.
        """
        if not rows:
            logger.warning(f"[{report_id}] No rows to load")
            return 0

        start = time.time()

        # Pre-normalise rows: coerce all values to Python primitives.
        # Oracle data often has mixed types in a single column (e.g. numbers in
        # most rows but a string note like '|RP2 Records...' in one row).
        # We let Polars treat everything as Utf8 first, then DuckDB does smart
        # CAST when we run SQL — this avoids schema-inference crashes.
        safe_rows = [self._safe_row(r) for r in rows]

        try:
            # Try full-schema inference (all rows) first — accurate but slower
            df = pl.DataFrame(safe_rows, infer_schema_length=len(safe_rows))
        except Exception as e:
            logger.warning(
                f"[{report_id}] Polars full-inference failed ({e}), "
                "falling back to all-string schema"
            )
            # Fallback: force every column to Utf8 so Polars never rejects a value
            string_rows = [{k: (str(v) if v is not None else None) for k, v in r.items()} for r in safe_rows]
            df = pl.DataFrame(string_rows, infer_schema_length=0)

        df = self._normalize_types(df)

        conn = self._get_conn()

        # Drop existing table if switching reports
        if self._current_report_id != report_id:
            conn.execute(f"DROP TABLE IF EXISTS {TABLE_NAME}")

        # Register Polars DataFrame as DuckDB table
        conn.register("_temp_df", df.to_arrow())
        conn.execute(f"CREATE OR REPLACE TABLE {TABLE_NAME} AS SELECT * FROM _temp_df")
        conn.unregister("_temp_df")

        self._current_report_id = report_id
        self._row_count = len(df)

        elapsed = (time.time() - start) * 1000
        logger.info(
            f"[{report_id}] Loaded {self._row_count} rows into DuckDB "
            f"in {elapsed:.1f}ms"
        )
        return self._row_count

    @staticmethod
    def _safe_row(row: dict) -> dict:
        """
        Normalise a single Oracle row so every value is a Python primitive
        that Polars can always accept (str | int | float | bool | None).
        """
        out = {}
        for k, v in row.items():
            if v is None:
                out[k] = None
            elif isinstance(v, bool):
                out[k] = v
            elif isinstance(v, int):
                out[k] = v
            elif isinstance(v, float):
                out[k] = v
            elif isinstance(v, str):
                out[k] = v if v.strip() != "" else None
            else:
                # datetime, Decimal, or any other Oracle type — coerce to str
                out[k] = str(v)
        return out

    def _normalize_types(self, df: pl.DataFrame) -> pl.DataFrame:
        """
        Coerce Polars column types:
        - Try to cast string columns that look numeric to Float64
        - Normalize empty strings to null
        """
        result_cols = {}
        for col_name in df.columns:
            col = df[col_name]

            # Normalize empty strings
            if col.dtype == pl.Utf8:
                col = col.map_elements(
                    lambda x: None if x == "" else x, return_dtype=pl.Utf8
                )

                # Try numeric coercion on a sample
                sample = col.drop_nulls().head(10).to_list()
                if sample and all(self._is_numeric_str(s) for s in sample):
                    try:
                        col = col.cast(pl.Float64, strict=False)
                    except Exception:
                        pass

            result_cols[col_name] = col

        return pl.DataFrame(result_cols)

    @staticmethod
    def _is_numeric_str(s: str) -> bool:
        try:
            float(s)
            return True
        except (ValueError, TypeError):
            return False

    # ─────────────────────────────────────────────────────────────────────────
    # Query Execution
    # ─────────────────────────────────────────────────────────────────────────

    def execute_plan(self, plan: QueryPlan) -> AnalyticsResult:
        """
        Translate and execute a QueryPlan against the loaded dataset.
        Returns a structured AnalyticsResult.
        """
        start = time.time()

        # Translate plan to SQL
        sql = self.translator.translate(plan)
        plan_hash = hashlib.md5(sql.encode()).hexdigest()
        logger.info(f"Executing DuckDB query:\n{sql}")

        conn = self._get_conn()
        result_rel = conn.execute(sql)
        rows_raw = result_rel.fetchall()
        col_names = [desc[0] for desc in result_rel.description]

        rows = [dict(zip(col_names, row)) for row in rows_raw]

        elapsed = (time.time() - start) * 1000
        logger.info(
            f"Query executed in {elapsed:.1f}ms, returned {len(rows)} rows"
        )

        chart_type = self._infer_chart_type(plan, rows, col_names)
        chart_data = self._build_chart_data(rows, col_names, chart_type) if chart_type else None

        return AnalyticsResult(
            rows=rows,
            columns=col_names,
            total_rows=len(rows),
            query_plan=plan,
            duckdb_sql=sql,
            chart_type=chart_type,
            chart_data=chart_data,
            execution_time_ms=elapsed,
        )

    def run_raw_sql(self, sql: str) -> list[dict]:
        """Execute raw DuckDB SQL (for internal use only, never from LLM)."""
        conn = self._get_conn()
        result = conn.execute(sql)
        cols = [d[0] for d in result.description]
        return [dict(zip(cols, row)) for row in result.fetchall()]

    def get_schema_from_loaded_data(self) -> list[dict]:
        """Return column names and types from the currently loaded DuckDB table."""
        conn = self._get_conn()
        try:
            result = conn.execute(f"DESCRIBE {TABLE_NAME}")
            return [
                {"column": row[0], "type": row[1]}
                for row in result.fetchall()
            ]
        except Exception:
            return []

    # ─────────────────────────────────────────────────────────────────────────
    # Statistical Utilities
    # ─────────────────────────────────────────────────────────────────────────

    def summary_stats(self, column: str) -> dict:
        """Return descriptive stats for a numeric column."""
        conn = self._get_conn()
        col = f'"{column}"'
        sql = (
            f"SELECT COUNT(*) as count, AVG({col}) as mean, "
            f"STDDEV({col}) as stddev, MIN({col}) as min, "
            f"MAX({col}) as max, "
            f"PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY {col}) as median "
            f"FROM {TABLE_NAME} WHERE {col} IS NOT NULL"
        )
        result = conn.execute(sql).fetchone()
        if result:
            cols = ["count", "mean", "stddev", "min", "max", "median"]
            return dict(zip(cols, result))
        return {}

    # ─────────────────────────────────────────────────────────────────────────
    # Chart Inference
    # ─────────────────────────────────────────────────────────────────────────

    def _infer_chart_type(
        self,
        plan: QueryPlan,
        rows: list[dict],
        col_names: list[str],
    ) -> Optional[ChartType]:
        """Auto-infer the best chart type if not specified in the plan."""
        if plan.chart_type:
            return plan.chart_type

        op = plan.operation
        if op in (QueryOperation.COUNT, QueryOperation.SUM, QueryOperation.AVG):
            if plan.group_by or plan.group_by_expr:
                return ChartType.BAR if len(rows) > 5 else ChartType.PIE
        if op == QueryOperation.TREND:
            return ChartType.LINE
        if op == QueryOperation.DISTRIBUTION:
            return ChartType.HISTOGRAM
        return None

    def _build_chart_data(
        self,
        rows: list[dict],
        col_names: list[str],
        chart_type: ChartType,
    ) -> Optional[dict]:
        """Build chart-ready data structure for frontend Recharts."""
        if not rows or not col_names:
            return None

        # For charts we need at least a label column and a value column.
        # col_names[0] is always the label (e.g. DISCIPLINE, group_by column).
        # col_names[1] is the aggregated value (e.g. cnt, total, average…).
        # If there's only one column (e.g. bare COUNT(*)), chart doesn't apply.
        if len(col_names) < 2:
            return None

        label_col = col_names[0]
        value_col = col_names[1]

        def _to_float(v) -> float:
            try:
                return float(v) if v is not None else 0.0
            except (TypeError, ValueError):
                return 0.0

        data_points = [
            {
                "name": str(row.get(label_col, "") or ""),
                "value": _to_float(row.get(value_col)),
            }
            for row in rows
            if row.get(label_col) is not None  # skip rows with no label
        ]

        if not data_points:
            return None

        return {
            "type": chart_type.value,
            "labelKey": "name",
            "valueKey": "value",
            "data": data_points,
        }

