import { z } from "zod";

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ||
  (typeof window !== "undefined" &&
  window.location.hostname !== "localhost" &&
  window.location.hostname !== "127.0.0.1"
    ? "/api/v1"
    : "http://localhost:8055/api/v1");

export const ChartRecommendationSchema = z.object({
  chart_type: z.enum(["line", "bar", "grouped_bar", "donut", "scatter", "table"]),
  available_chart_types: z.array(z.string()).default(["bar", "table"]),
  suitable_for_chart: z.boolean(),
  title: z.string(),
  subtitle: z.string().optional().default(""),
  x_key: z.string().nullable().optional(),
  y_keys: z.array(z.string()).default([]),
  x_label: z.string().optional().default(""),
  y_label: z.string().optional().default(""),
  unit: z.enum(["USD", "percentage", "number", "ratio"]).default("number"),
  reason: z.string().optional().default(""),
});

export type ChartRecommendationType = z.infer<typeof ChartRecommendationSchema>;

export interface AnalystResponse {
  request_id: string;
  session_id: string;
  user_role: string;
  status: "completed" | "awaiting_approval" | "clarification_needed" | "blocked" | "error";
  question: string;
  direct_answer: string;
  key_findings: string[];
  metric_definitions_used: Array<{
    id: string;
    name: string;
    formula: string;
    business_description: string;
    required_filters: string[];
    units: string;
    known_limitations: string;
  }>;
  filters_applied: string[];
  date_range_label: string;
  start_date?: string | null;
  end_date?: string | null;
  generated_sql?: string | null;
  parameterized_sql?: string | null;
  sql_params?: Record<string, any>;
  sql_validation?: {
    is_valid: boolean;
    statement_type: string;
    tables_accessed: string[];
    cte_names: string[];
    join_count: number;
    applied_limit?: number | null;
    violations: string[];
    security_checks_passed: string[];
  };
  explain_cost?: {
    estimated_total_cost?: number;
    estimated_startup_cost?: number;
    estimated_rows?: number;
    within_cost_limit?: boolean;
    max_allowed_cost?: number;
    plan_node_type?: string;
  };
  data_profile?: {
    valid: boolean;
    row_count: number;
    column_count: number;
    null_cells_total: number;
    anomalies_detected: string[];
    numeric_profiles: Array<{
      column: string;
      min_val: number;
      max_val: number;
      mean_val: number;
      median_val: number;
      sum_val: number;
      top1_share_pct?: number | null;
      top3_share_pct?: number | null;
      outlier_count: number;
    }>;
    statistical_highlights: string[];
  } | null;
  database_sources: string[];
  executed_at: string;
  execution_time_ms: number;
  row_count: number;
  columns: string[];
  rows: Record<string, any>[];
  chart_recommendation?: ChartRecommendationType | null;
  citations: Array<{
    type: string;
    source: string;
    detail: string;
  }>;
  caveats: string[];
  clarification_question?: string | null;
  clarification_options: string[];
  workflow_steps: Array<{
    node: string;
    status: string;
    detail: string;
    timestamp: string;
  }>;
  mcp_tool_calls: Array<{
    tool_name: string;
    arguments: Record<string, any>;
    transport?: string;
    status: string;
    duration_ms: number;
    summary: string;
  }>;
  provider_info?: {
    provider_id: string;
    provider_label: string;
    is_live_llm: boolean;
    demo_mode: boolean;
    dataset_label: string;
  };
}

async function requestJson<T>(path: string, options?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(options?.headers || {}),
    },
    ...options,
  });
  if (!res.ok) {
    let errText = `HTTP ${res.status}`;
    try {
      const errJson = await res.json();
      errText = errJson.detail || JSON.stringify(errJson);
    } catch {
      errText = await res.text();
    }
    throw new Error(errText);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getExecutiveDashboard: (period = "full") =>
    requestJson<any>(`/dashboard/executive?period=${encodeURIComponent(period)}`),

  askAnalyst: (payload: {
    question: string;
    user_role: string;
    session_id: string;
    conversation_history: any[];
    preview_only?: boolean;
    approved_sql?: string | null;
  }) =>
    requestJson<AnalystResponse>("/analyst/ask", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  previewAnalystSql: (payload: {
    question: string;
    user_role: string;
    session_id: string;
    conversation_history: any[];
  }) =>
    requestJson<AnalystResponse>("/analyst/preview", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  approveAndExecuteSql: (payload: {
    question: string;
    user_role: string;
    session_id: string;
    conversation_history: any[];
    approved_sql: string;
  }) =>
    requestJson<AnalystResponse>("/analyst/approve-execute", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  validateSql: (payload: { sql: string; user_role: string }) =>
    requestJson<any>("/analyst/validate-sql", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  executeSql: (payload: {
    sql: string;
    user_role: string;
    question_title?: string;
    params?: Record<string, any>;
  }) =>
    requestJson<any>("/analyst/execute-sql", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getExplorerCatalog: (userRole = "executive") =>
    requestJson<any>(`/explorer/catalog?user_role=${encodeURIComponent(userRole)}`),

  getTableSample: (tableName: string, userRole = "executive") =>
    requestJson<any>(
      `/explorer/table/${encodeURIComponent(tableName)}/sample?user_role=${encodeURIComponent(userRole)}`
    ),

  getMcpTools: () => requestJson<any>("/mcp/tools"),

  invokeMcpTool: (toolName: string, args: Record<string, any>) =>
    requestJson<any>("/mcp/invoke", {
      method: "POST",
      body: JSON.stringify({ tool_name: toolName, arguments: args }),
    }),

  getQueryHistory: (params?: { status?: string; user_role?: string; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.status && params.status !== "all") qs.set("status", params.status);
    if (params?.user_role && params.user_role !== "all") qs.set("user_role", params.user_role);
    if (params?.search) qs.set("search", params.search);
    const queryStr = qs.toString() ? `?${qs.toString()}` : "";
    return requestJson<any>(`/history${queryStr}`);
  },

  getReports: () => requestJson<any>("/reports"),

  createReport: (payload: any) =>
    requestJson<any>("/reports", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  deleteReport: (id: number) =>
    requestJson<any>(`/reports/${id}`, {
      method: "DELETE",
    }),

  getAdminOverview: () => requestJson<any>("/admin/overview"),

  updateRolePermissions: (roleName: string, payload: any) =>
    requestJson<any>(`/admin/roles/${encodeURIComponent(roleName)}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  updateDatasource: (
    datasourceId: number,
    payload: { statement_timeout_ms: number; max_rows: number; is_active: boolean }
  ) =>
    requestJson<any>(`/admin/datasource/${datasourceId}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  testSecurityGuard: (payload: { sql: string; user_role: string }) =>
    requestJson<any>("/admin/test-security", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getEvaluationQuestions: () => requestJson<any>("/evaluation/questions"),

  runEvaluationSuite: (limit?: number) =>
    requestJson<any>(`/evaluation/run${limit ? `?limit=${limit}` : ""}`, {
      method: "POST",
    }),
};

export function formatMetricValue(
  value: any,
  unit?: "USD" | "percentage" | "number" | "ratio" | string,
  colName?: string
): string {
  if (value === null || value === undefined) return "—";
  if (typeof value !== "number") return String(value);

  const cl = (colName || "").toLowerCase();
  if (unit === "ratio" || cl.includes("roas")) {
    return `${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}x`;
  }
  if (
    unit === "percentage" ||
    cl.includes("pct") ||
    cl.includes("rate") ||
    cl.includes("growth") ||
    cl.includes("availability") ||
    cl.includes("margin")
  ) {
    return `${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`;
  }
  if (
    unit === "USD" ||
    cl.includes("revenue") ||
    cl.includes("spend") ||
    cl.includes("value") ||
    cl.includes("amount") ||
    cl.includes("gmv") ||
    cl.includes("cost") ||
    cl.includes("price") ||
    cl.includes("usd") ||
    cl.includes("aov") ||
    cl.includes("profit")
  ) {
    return `$${value.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
  }
  if (Number.isInteger(value)) {
    return value.toLocaleString("en-US");
  }
  return value.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

export function exportRowsToCsv(filename: string, rows: Record<string, any>[]) {
  if (!rows || rows.length === 0) return;
  const cols = Object.keys(rows[0]);
  const lines = [
    cols.join(","),
    ...rows.map((r) =>
      cols
        .map((c) => {
          const val = r[c] === null || r[c] === undefined ? "" : String(r[c]);
          return `"${val.replace(/"/g, '""')}"`;
        })
        .join(",")
    ),
  ];
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
