from enum import Enum
from datetime import datetime
from typing import Optional, Any
from uuid import uuid4
from pydantic import BaseModel, Field, ConfigDict, field_validator

# ─────────────────────────────────────────────────────────────────────────────
# Enums
# ─────────────────────────────────────────────────────────────────────────────

class ColumnType(str, Enum):
    STRING = "STRING"
    NUMBER = "NUMBER"
    DATE = "DATE"
    BOOLEAN = "BOOLEAN"
    UNKNOWN = "UNKNOWN"

class QueryIntent(str, Enum):
    QUERY = "query"
    CLARIFY = "clarify"
    NAVIGATE = "navigate"
    EXPORT = "export"
    CHART = "chart"
    GREETING = "greeting"
    DESCRIBE = "describe"   # Questions about the report's schema/columns/purpose
    UNKNOWN = "unknown"

class QueryOperation(str, Enum):
    COUNT = "count"
    SUM = "sum"
    AVG = "avg"
    MIN = "min"
    MAX = "max"
    TOP_N = "top_n"
    DISTRIBUTION = "distribution"
    TREND = "trend"
    MISSING_VALUES = "missing_values"
    LIST = "list"

class FilterOperator(str, Enum):
    EQUAL_TO = "EqualTo"
    NOT_EQUAL_TO = "NotEqualTo"
    GREATER_THAN = "GreaterThan"
    LESS_THAN = "LessThan"
    GREATER_OR_EQUAL = "GreaterOrEqual"
    LESS_OR_EQUAL = "LessOrEqual"
    CONTAINS = "Contains"
    STARTS_WITH = "StartsWith"
    IN = "In"
    IS_NULL = "IsNull"
    IS_NOT_NULL = "IsNotNull"

class SortDirection(str, Enum):
    ASC = "asc"
    DESC = "desc"

class ChartType(str, Enum):
    BAR = "bar"
    PIE = "pie"
    LINE = "line"
    HISTOGRAM = "histogram"
    AREA = "area"
    DOUGHNUT = "doughnut"
    SCATTER = "scatter"
    RADAR = "radar"

class ExportFormat(str, Enum):
    PDF = "pdf"
    DOCX = "docx"
    XLSX = "xlsx"

# ─────────────────────────────────────────────────────────────────────────────
# Models
# ─────────────────────────────────────────────────────────────────────────────

class ColumnSchema(BaseModel):
    name: str
    type: ColumnType
    description: Optional[str] = None
    sample_values: list[Any] = Field(default_factory=list)

class ReportSchema(BaseModel):
    report_id: str
    report_name: str
    description: Optional[str] = None
    columns: list[ColumnSchema] = Field(default_factory=list)

    def column_names(self) -> list[str]:
        return [c.name for c in self.columns]

    def numeric_columns(self) -> list[str]:
        return [c.name for c in self.columns if c.type == ColumnType.NUMBER]

    def get_column(self, name: str) -> Optional[ColumnSchema]:
        for c in self.columns:
            if c.name == name:
                return c
        return None

class QueryFilter(BaseModel):
    column: str
    operator: FilterOperator
    value: Any = None

class QueryPlan(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    intent: QueryIntent
    report: Optional[str] = None
    operation: Optional[QueryOperation] = None
    columns: list[str] = Field(default_factory=list)
    group_by: Optional[str] = Field(None, alias="groupBy")
    group_by_expr: Optional[str] = Field(None, alias="groupByExpr")
    filters: list[QueryFilter] = Field(default_factory=list)
    sort: Optional[SortDirection] = None
    limit: Optional[int] = None
    chart_type: Optional[ChartType] = Field(None, alias="chartType")
    clarify_question: Optional[str] = Field(None, alias="clarifyQuestion")

class ChartDataPoint(BaseModel):
    name: str
    value: float

class ChartData(BaseModel):
    type: str
    labelKey: str
    valueKey: str
    data: list[ChartDataPoint] = Field(default_factory=list)

class AnalyticsResult(BaseModel):
    rows: list[dict[str, Any]]
    columns: list[str]
    total_rows: int
    query_plan: Optional[QueryPlan] = None
    duckdb_sql: Optional[str] = None
    chart_type: Optional[ChartType] = None
    chart_data: Optional[dict[str, Any]] = None
    natural_language_summary: Optional[str] = None
    execution_time_ms: Optional[float] = None

class ValidationResult(BaseModel):
    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    sanitized_plan: Optional[QueryPlan] = None
    suggested_columns: Optional[list[str]] = None

class NavigationNode(BaseModel):
    id: str
    name: str
    type: Optional[str] = None
    children: list['NavigationNode'] = Field(default_factory=list)

    def is_leaf(self) -> bool:
        return self.type == "REPORT" or not self.children

class NavigationTree(BaseModel):
    domains: list[NavigationNode] = Field(default_factory=list)

class UserPermissions(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    user_id: str = Field(..., alias="userId")
    role: str
    allowed_reports: list[str] = Field(..., alias="allowedReports")

class GlossaryTerm(BaseModel):
    term: str
    meaning: str

class Message(BaseModel):
    id: Optional[int] = None
    session_id: str
    role: str
    content: str
    metadata: Optional[dict[str, Any]] = None
    created_at: Optional[datetime] = None

class ConversationContext(BaseModel):
    current_report_id: Optional[str] = None
    current_report_name: Optional[str] = None
    current_domain: Optional[str] = None
    current_subdomain: Optional[str] = None
    active_filters: list[QueryFilter] = Field(default_factory=list)
    last_query_plan: Optional[QueryPlan] = None
    last_result_summary: Optional[str] = None
    last_result_shape: Optional[dict[str, Any]] = None

class Session(BaseModel):
    session_id: str
    user_id: str
    context: ConversationContext = Field(default_factory=ConversationContext)
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

class ChatRequest(BaseModel):
    session_id: str = Field(default_factory=lambda: str(uuid4()))
    user_id: str
    message: str

    @field_validator("session_id", mode="before")
    @classmethod
    def _coerce_session_id(cls, v: Any) -> str:
        if v is None or v == "":
            return str(uuid4())
        return str(v)

class ReportCatalogEntry(BaseModel):
    id: str
    name: str

class ChatResponse(BaseModel):
    session_id: str
    message: str
    result: Optional[AnalyticsResult] = None
    intent: Optional[QueryIntent] = None
    suggestions: list[str] = Field(default_factory=list)
    export_available: bool = False
    selected_report_id: Optional[str] = None
    selected_report_name: Optional[str] = None
    report_catalog: Optional[list[ReportCatalogEntry]] = None

class ExportItem(BaseModel):
    query: str
    result: AnalyticsResult

class ExportRequest(BaseModel):
    session_id: str
    format: ExportFormat
    items: Optional[list[ExportItem]] = None

class ExportResponse(BaseModel):
    file_url: str
    format: str
    generated_at: datetime
