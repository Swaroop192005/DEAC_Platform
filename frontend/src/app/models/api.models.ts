export interface NavigationNode {
  id: string;
  name: string;
  type?: string;
  children?: NavigationNode[];
}

export interface NavigationTree {
  domains: NavigationNode[];
}

export interface ColumnSchema {
  name: string;
  type: string;
  description?: string;
}

export interface ReportSchema {
  report_id: string;
  report_name: string;
  description?: string;
  columns: ColumnSchema[];
}

export interface QueryFilter {
  column: string;
  operator: string;
  value: unknown;
}

export interface QueryPlan {
  intent: string;
  report?: string;
  operation?: string;
  columns?: string[];
  groupBy?: string;
  filters?: QueryFilter[];
  sort?: string;
  limit?: number;
  chartType?: string;
  clarifyQuestion?: string;
}

export interface ChartData {
  type: string;
  labelKey: string;
  valueKey: string;
  data: Array<{ name: string; value: number }>;
}

export interface AnalyticsResult {
  rows: Record<string, unknown>[];
  columns: string[];
  total_rows: number;
  query_plan?: QueryPlan;
  duckdb_sql?: string;
  chart_type?: string;
  chart_data?: ChartData;
  natural_language_summary?: string;
  execution_time_ms?: number;
}

export interface ReportCatalogEntry {
  id: string;
  name: string;
}

export interface ChatResponse {
  session_id: string;
  message: string;
  result?: AnalyticsResult;
  intent?: string;
  suggestions?: string[];
  export_available?: boolean;
  selected_report_id?: string;
  selected_report_name?: string;
  report_catalog?: ReportCatalogEntry[];
}

export interface SearchResult {
  reportId: string;
  name: string;
  path?: string;
}

export interface SelectReportResponse {
  report_id: string;
  report_name: string;
  schema?: ReportSchema;
  suggestions?: string[];
  message: string;
}

export interface ExportItem {
  query: string;
  result: AnalyticsResult;
}

export interface ExportResponse {
  file_url: string;
  format: string;
}

export interface HealthResponse {
  status: string;
  components: Record<string, string>;
}
