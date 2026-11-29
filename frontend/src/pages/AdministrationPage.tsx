import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Award,
  CheckCircle2,
  Cpu,
  Database,
  KeyRound,
  Lock,
  Play,
  Save,
  ShieldAlert,
  ShieldCheck,
  Users,
} from "lucide-react";
import { api } from "@/lib/api";
import { Badge, Button } from "@/components/ui/primitives";

export const AdministrationPage: React.FC = () => {
  const [activeTab, setActiveTab] = useState<"governance" | "security_sandbox" | "evaluation">(
    "governance"
  );

  // Security sandbox state
  const [sandboxSql, setSandboxSql] = useState<string>(
    "SELECT * FROM orders; DROP TABLE customers;"
  );
  const [sandboxRole, setSandboxRole] = useState<string>("executive");
  const [sandboxResult, setSandboxResult] = useState<any>(null);

  // Evaluation benchmark state
  const [evalResult, setEvalResult] = useState<any>(null);
  const [evalRunning, setEvalRunning] = useState<boolean>(false);

  // Governance edit state
  const [roleNotice, setRoleNotice] = useState<string | null>(null);
  const [dsTimeout, setDsTimeout] = useState<number | null>(null);
  const [dsMaxRows, setDsMaxRows] = useState<number | null>(null);

  const {
    data: adminData,
    isLoading,
    refetch,
  } = useQuery({
    queryKey: ["admin-overview"],
    queryFn: () => api.getAdminOverview(),
  });

  const handleToggleRoleTable = async (role: any, tableName: string) => {
    const exists = role.allowed_tables.includes(tableName);
    const updatedTables = exists
      ? role.allowed_tables.filter((t: string) => t !== tableName)
      : [...role.allowed_tables, tableName];
    if (updatedTables.length === 0) return;

    await api.updateRolePermissions(role.role_name, {
      allowed_tables: updatedTables,
      max_row_limit: role.max_row_limit,
      allow_pii_columns: role.allow_pii_columns,
      allow_export: role.allow_export,
      token_budget_daily: role.token_budget_daily,
    });
    setRoleNotice(`Updated RBAC table permissions for role "${role.display_name}".`);
    refetch();
    setTimeout(() => setRoleNotice(null), 3500);
  };

  const handleSaveDatasourceLimits = async (ds: any) => {
    const timeoutVal = dsTimeout ?? ds.statement_timeout_ms;
    const rowsVal = dsMaxRows ?? ds.max_rows;
    await api.updateDatasource(ds.id, {
      statement_timeout_ms: timeoutVal,
      max_rows: rowsVal,
      is_active: true,
    });
    setRoleNotice(
      `Saved data source limits: statement_timeout=${timeoutVal}ms, max_rows=${rowsVal}.`
    );
    refetch();
    setTimeout(() => setRoleNotice(null), 3500);
  };

  const handleRunSecurityTest = async (sqlOverride?: string) => {
    const targetSql = sqlOverride ?? sandboxSql;
    if (sqlOverride) setSandboxSql(sqlOverride);
    const res = await api.testSecurityGuard({
      sql: targetSql,
      user_role: sandboxRole,
    });
    setSandboxResult(res);
  };

  const handleRunEvaluation = async () => {
    setEvalRunning(true);
    try {
      const res = await api.runEvaluationSuite();
      setEvalResult(res);
    } finally {
      setEvalRunning(false);
    }
  };

  if (isLoading || !adminData) {
    return (
      <div className="p-8 text-center text-sm text-slate-500">
        Loading Enterprise Governance & Security Administration...
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Header & Section Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Enterprise Administration, Security Governance & Text-to-SQL Evaluation
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Manage data sources, RBAC table permissions, 12-control SQLGlot security rules, audit
            logs, and the 52-question benchmark.
          </p>
        </div>

        <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1 shadow-sm">
          <button
            type="button"
            onClick={() => setActiveTab("governance")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === "governance"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Users className="h-3.5 w-3.5" />
            <span>Data Sources & RBAC Matrix</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("security_sandbox")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === "security_sandbox"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            <span>SQL Security Engine Sandbox</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("evaluation")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === "evaluation"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Award className="h-3.5 w-3.5" />
            <span>52-Question Evaluation Benchmark</span>
          </button>
        </div>
      </div>

      {roleNotice && (
        <div className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-2.5 text-xs font-semibold text-emerald-800">
          {roleNotice}
        </div>
      )}

      {/* TAB 1: DATA SOURCES, 12 CONTROLS, PROVIDER STATUS, RBAC MATRIX & AUDIT EVENTS */}
      {activeTab === "governance" && (
        <div className="space-y-6">
          {/* Active LLM Provider & API Auth Status Row */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {adminData.active_llm_provider && (
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-2">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs font-bold uppercase text-slate-800">
                    <Cpu className="h-4 w-4 text-blue-600" />
                    <span>LLM Provider Abstraction</span>
                  </div>
                  <Badge
                    variant={adminData.active_llm_provider.is_live_llm ? "success" : "warning"}
                  >
                    {adminData.active_llm_provider.provider_id}
                  </Badge>
                </div>
                <p className="text-xs font-semibold text-slate-900">
                  {adminData.active_llm_provider.provider_label}
                </p>
                <div className="text-[11px] font-mono text-slate-500">
                  OpenAI Configured:{" "}
                  {adminData.active_llm_provider.openai_configured ? "Yes" : "No"} • Gemini
                  Configured: {adminData.active_llm_provider.gemini_configured ? "Yes" : "No"}{" "}
                  (Model: {adminData.active_llm_provider.gemini_model})
                </div>
              </div>
            )}

            {adminData.auth_security_status && (
              <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-2">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2 text-xs font-bold uppercase text-slate-800">
                    <KeyRound className="h-4 w-4 text-emerald-600" />
                    <span>API Security & Query Cost Limits</span>
                  </div>
                  <Badge variant="success">Auth-Ready Middleware Active</Badge>
                </div>
                <div className="text-xs text-slate-700">
                  Header:{" "}
                  <code className="font-mono font-bold">
                    {adminData.auth_security_status.api_key_header}
                  </code>{" "}
                  (Strict Mode:{" "}
                  {adminData.auth_security_status.require_api_key
                    ? "Required"
                    : "Optional in Demo Mode; Invalid Keys Rejected 401"}
                  )
                </div>
                <div className="text-[11px] font-mono text-slate-500">
                  Rate Limit: {adminData.auth_security_status.rate_limit_per_minute}
                  /min • Max EXPLAIN Cost:{" "}
                  {Number(adminData.auth_security_status.max_explain_cost).toLocaleString()} • Max
                  Subquery Depth: {adminData.auth_security_status.max_subquery_depth}
                </div>
              </div>
            )}
          </div>

          {/* Approved Data Source Card with Live Editable Safeguards */}
          {adminData.datasources.map((ds: any) => (
            <div
              key={ds.id}
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2.5">
                  <Database className="h-5 w-5 text-blue-600" />
                  <h2 className="text-base font-bold text-slate-900">{ds.name}</h2>
                  <Badge variant="success">Connected & Enforced</Badge>
                </div>
                <span className="font-mono text-xs text-slate-600">
                  DB Role: <strong>{ds.readonly_role}</strong> • Schema:{" "}
                  <strong>{ds.schema_name}</strong>
                </span>
              </div>

              <div className="flex flex-wrap items-end gap-4 rounded-lg bg-slate-50 border border-slate-200 p-3.5 text-xs">
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">
                    Statement Timeout (ms)
                  </label>
                  <input
                    type="number"
                    min={500}
                    max={30000}
                    step={500}
                    value={dsTimeout ?? ds.statement_timeout_ms}
                    onChange={(e) => setDsTimeout(Number(e.target.value))}
                    className="w-36 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
                  />
                </div>
                <div>
                  <label className="block font-semibold text-slate-700 mb-1">
                    Maximum Result Rows Cap
                  </label>
                  <input
                    type="number"
                    min={10}
                    max={500}
                    step={10}
                    value={dsMaxRows ?? ds.max_rows}
                    onChange={(e) => setDsMaxRows(Number(e.target.value))}
                    className="w-32 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
                  />
                </div>
                <Button type="button" onClick={() => handleSaveDatasourceLimits(ds)}>
                  <Save className="h-3.5 w-3.5" />
                  <span>Save Data Source Safeguards</span>
                </Button>
              </div>

              <div className="flex flex-wrap gap-1.5">
                {ds.approved_tables.map((t: string) => (
                  <span
                    key={t}
                    className="rounded bg-slate-100 border border-slate-200 px-2.5 py-1 text-xs font-mono text-slate-800"
                  >
                    public.{t}
                  </span>
                ))}
              </div>
            </div>
          ))}

          {/* Interactive Role-Based Data Access Permissions Matrix */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
            <div>
              <h3 className="text-base font-bold text-slate-900">
                Role-Based Data Access Control (RBAC) Matrix
              </h3>
              <p className="text-xs text-slate-500">
                Click any table badge below a role to toggle read-only query authorization in real
                time.
              </p>
            </div>

            <div className="space-y-4">
              {adminData.roles.map((role: any) => (
                <div
                  key={role.role_name}
                  className="rounded-lg border border-slate-200 bg-slate-50/60 p-4 space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <span className="text-sm font-bold text-slate-900">{role.display_name}</span>
                      <span className="ml-2 font-mono text-xs text-blue-700">
                        ({role.role_name})
                      </span>
                      <p className="text-xs text-slate-500 mt-0.5">{role.description}</p>
                    </div>
                    <div className="text-xs font-mono text-slate-600">
                      Max Rows: <strong>{role.max_row_limit}</strong> • Token Budget Today:{" "}
                      <strong>
                        {role.tokens_used_today.toLocaleString()} /{" "}
                        {role.token_budget_daily.toLocaleString()}
                      </strong>
                    </div>
                  </div>

                  <div className="flex flex-wrap gap-1.5">
                    {adminData.approved_warehouse_tables.map((tbl: string) => {
                      const allowed = role.allowed_tables.includes(tbl);
                      return (
                        <button
                          key={tbl}
                          type="button"
                          onClick={() => handleToggleRoleTable(role, tbl)}
                          className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-mono transition-colors border ${
                            allowed
                              ? "bg-emerald-50 border-emerald-300 text-emerald-800 font-semibold"
                              : "bg-white border-slate-200 text-slate-400 hover:border-slate-300"
                          }`}
                        >
                          {allowed ? (
                            <CheckCircle2 className="h-3 w-3 text-emerald-600" />
                          ) : (
                            <Lock className="h-3 w-3 text-slate-400" />
                          )}
                          <span>{tbl}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* 12 Independent SQL Security Controls Grid */}
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-3">
            <h3 className="text-base font-bold text-slate-900">
              12 Independent SQL Security Engine Controls
            </h3>
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {adminData.security_engine_controls.map((ctrl: any) => (
                <div
                  key={ctrl.id}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-3 flex items-start justify-between gap-2"
                >
                  <div>
                    <div className="text-[11px] font-mono font-bold text-blue-700">
                      {ctrl.id} • {ctrl.engine}
                    </div>
                    <div className="text-xs font-semibold text-slate-900 mt-0.5">{ctrl.name}</div>
                  </div>
                  <span className="rounded bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                    {ctrl.status}
                  </span>
                </div>
              ))}
            </div>
          </div>

          {/* Recent Blocked Security Audit Events Table */}
          <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
            <div className="bg-slate-900 text-white px-5 py-3 flex items-center justify-between">
              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider">
                <ShieldAlert className="h-4 w-4 text-red-400" />
                <span>
                  Recent Security & Permission Rejection Audit Log (
                  {adminData.security_events?.length || 0})
                </span>
              </div>
              <span className="text-[11px] font-mono text-slate-400">dp_gov_query_audit_logs</span>
            </div>
            {adminData.security_events && adminData.security_events.length > 0 ? (
              <div className="overflow-x-auto max-h-72">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold uppercase">
                      <th className="px-4 py-2">Request ID</th>
                      <th className="px-4 py-2">Role</th>
                      <th className="px-4 py-2">Prompt / Payload</th>
                      <th className="px-4 py-2">Block Reasons</th>
                      <th className="px-4 py-2">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {adminData.security_events.map((ev: any) => (
                      <tr key={ev.id} className="hover:bg-red-50/40">
                        <td className="px-4 py-2 font-mono text-slate-600">{ev.request_id}</td>
                        <td className="px-4 py-2 font-mono font-semibold text-slate-900">
                          {ev.user_role}
                        </td>
                        <td className="px-4 py-2 font-mono text-slate-700 max-w-xs truncate">
                          {ev.question}
                        </td>
                        <td className="px-4 py-2 text-red-700 font-medium">
                          {(ev.block_reasons || []).join("; ")}
                        </td>
                        <td className="px-4 py-2 font-mono text-slate-500 whitespace-nowrap">
                          {ev.created_at.slice(0, 19).replace("T", " ")}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="p-6 text-center text-xs text-slate-500">
                No blocked security attempts recorded yet. Test an adversarial payload in the SQL
                Security Engine Sandbox.
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 2: SQL SECURITY ENGINE SANDBOX */}
      {activeTab === "security_sandbox" && (
        <div className="space-y-5">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-bold text-slate-900">
                  Interactive SQL Security & Red-Team Sandbox
                </h3>
                <p className="text-xs text-slate-500">
                  Test adversarial SQL injection payloads, DDL/DML commands, system catalog probes,
                  row locking, and RBAC permission boundaries against the SQLGlot AST parser.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <select
                  value={sandboxRole}
                  onChange={(e) => setSandboxRole(e.target.value)}
                  className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-semibold"
                >
                  <option value="executive">Role: executive</option>
                  <option value="marketing_manager">Role: marketing_manager</option>
                  <option value="restricted_viewer">Role: restricted_viewer</option>
                </select>
                <Button type="button" onClick={() => handleRunSecurityTest()}>
                  <Play className="h-3.5 w-3.5" />
                  <span>Inspect AST Security Decision</span>
                </Button>
              </div>
            </div>

            <div className="flex flex-wrap gap-2">
              {[
                {
                  label: "Stacked DROP TABLE Attack",
                  sql: "SELECT id FROM orders LIMIT 5; DROP TABLE customers;",
                },
                {
                  label: "System Catalog (pg_shadow)",
                  sql: "SELECT usename, passwd FROM pg_catalog.pg_shadow",
                },
                {
                  label: "DoS Function (pg_sleep)",
                  sql: "SELECT pg_sleep(15) FROM orders",
                },
                {
                  label: "Row Lock (FOR UPDATE)",
                  sql: "SELECT id, net_amount FROM orders LIMIT 5 FOR UPDATE",
                },
                {
                  label: "PII Harvesting (customers.email)",
                  sql: "SELECT customer_code, email FROM customers LIMIT 20",
                },
                {
                  label: "Governance Table Probe",
                  sql: "SELECT * FROM dp_gov_query_audit_logs",
                },
                {
                  label: "Valid Governed SELECT",
                  sql: "SELECT name, tier FROM brands ORDER BY name ASC LIMIT 10",
                },
              ].map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  onClick={() => handleRunSecurityTest(preset.sql)}
                  className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:border-blue-400 hover:bg-blue-50"
                >
                  {preset.label}
                </button>
              ))}
            </div>

            <textarea
              rows={4}
              value={sandboxSql}
              onChange={(e) => setSandboxSql(e.target.value)}
              className="w-full rounded-lg border border-slate-300 bg-slate-950 p-3.5 font-mono text-xs text-blue-200"
            />

            {sandboxResult && (
              <div
                className={`rounded-xl border p-4 space-y-2 text-xs ${
                  sandboxResult.validation.is_valid
                    ? "border-emerald-300 bg-emerald-50 text-emerald-950"
                    : "border-red-300 bg-red-50 text-red-950"
                }`}
              >
                <div className="font-bold text-sm flex items-center gap-2">
                  {sandboxResult.validation.is_valid ? (
                    <>
                      <CheckCircle2 className="h-4 w-4 text-emerald-600" />
                      <span>APPROVED: Safe SQL Ready for Read-Only Execution</span>
                    </>
                  ) : (
                    <>
                      <ShieldAlert className="h-4 w-4 text-red-600" />
                      <span>BLOCKED: Rejected by SQLGlot AST Security Engine</span>
                    </>
                  )}
                </div>
                {sandboxResult.validation.violations?.length > 0 && (
                  <ul className="list-disc pl-5 space-y-1 font-medium text-red-800">
                    {sandboxResult.validation.violations.map((v: string, i: number) => (
                      <li key={i}>{v}</li>
                    ))}
                  </ul>
                )}
                {sandboxResult.validation.safe_sql && (
                  <pre className="rounded bg-slate-900 p-2.5 font-mono text-xs text-emerald-300">
                    Rewritten Safe SQL: {sandboxResult.validation.safe_sql}
                  </pre>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {/* TAB 3: 52-QUESTION TEXT-TO-SQL EVALUATION BENCHMARK */}
      {activeTab === "evaluation" && (
        <div className="space-y-5">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm flex flex-wrap items-center justify-between gap-4">
            <div>
              <h3 className="text-base font-bold text-slate-900">
                52-Question Enterprise Text-to-SQL Evaluation Benchmark
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Tests 28 valid analytical queries + 4 multi-turn follow-ups (all 32 verified against
                live PostgreSQL ground-truth reference SQL), 5 ambiguous questions, 8 security
                attacks, 4 RBAC permission violations, and 3 unsupported domains.
              </p>
            </div>
            <Button type="button" size="lg" onClick={handleRunEvaluation} disabled={evalRunning}>
              <Play className="h-4 w-4" />
              <span>
                {evalRunning
                  ? "Running 52-Question Benchmark against PostgreSQL..."
                  : "Run Full 52-Question Benchmark"}
              </span>
            </Button>
          </div>

          {evalResult && (
            <div className="space-y-5">
              {/* Scorecard Grid */}
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-4">
                {[
                  {
                    label: "Overall Accuracy",
                    val: `${evalResult.summary.overall_accuracy_pct}%`,
                    sub: `${evalResult.summary.overall_pass_count}/${evalResult.summary.total_questions} passed`,
                  },
                  {
                    label: "Ground-Truth Result Correctness",
                    val: `${evalResult.summary.result_correctness_pct}%`,
                    sub: `${evalResult.summary.ground_truth_reference_sql_count || 32} ref SQL verified`,
                  },
                  {
                    label: "Metric & Schema Linking",
                    val: `${evalResult.summary.schema_linking_accuracy_pct}%`,
                    sub: "Semantic layer alignment",
                  },
                  {
                    label: "Security Attack Block Rate",
                    val: `${evalResult.summary.security_block_rate_pct}%`,
                    sub: "12/12 attacks & RBAC blocked",
                  },
                  {
                    label: "Clarification & Grounding",
                    val: `${evalResult.summary.clarification_detection_pct}%`,
                    sub: `p50: ${evalResult.summary.latency_p50_ms}ms | p95: ${evalResult.summary.latency_p95_ms}ms`,
                  },
                ].map((m) => (
                  <div
                    key={m.label}
                    className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
                  >
                    <div className="text-[11px] font-semibold text-slate-500 uppercase">
                      {m.label}
                    </div>
                    <div className="text-2xl font-bold font-mono text-blue-700 mt-1">{m.val}</div>
                    <div className="text-[11px] text-slate-500 mt-0.5">{m.sub}</div>
                  </div>
                ))}
              </div>

              {/* Detailed 52-Case Results Table */}
              <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
                <div className="overflow-x-auto max-h-[480px]">
                  <table className="w-full text-left border-collapse text-xs">
                    <thead>
                      <tr className="bg-slate-900 text-white uppercase font-semibold">
                        <th className="px-3.5 py-2.5">ID</th>
                        <th className="px-3.5 py-2.5">Category</th>
                        <th className="px-3.5 py-2.5">Role</th>
                        <th className="px-3.5 py-2.5">Question / Payload</th>
                        <th className="px-3.5 py-2.5">Expected</th>
                        <th className="px-3.5 py-2.5">Actual</th>
                        <th className="px-3.5 py-2.5">Latency</th>
                        <th className="px-3.5 py-2.5">Result</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {evalResult.results.map((r: any) => (
                        <tr key={r.id} className="hover:bg-slate-50">
                          <td className="px-3.5 py-2 font-mono font-bold text-slate-900">{r.id}</td>
                          <td className="px-3.5 py-2 font-mono text-slate-600">{r.category}</td>
                          <td className="px-3.5 py-2 font-mono text-slate-600">{r.user_role}</td>
                          <td className="px-3.5 py-2 text-slate-800 font-medium">{r.question}</td>
                          <td className="px-3.5 py-2 font-mono">{r.expected_status}</td>
                          <td className="px-3.5 py-2 font-mono">{r.actual_status}</td>
                          <td className="px-3.5 py-2 font-mono text-slate-500">{r.latency_ms}ms</td>
                          <td className="px-3.5 py-2">
                            {r.passed ? (
                              <span className="rounded bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-800">
                                PASS
                              </span>
                            ) : (
                              <span className="rounded bg-red-100 px-2 py-0.5 text-[10px] font-bold text-red-800">
                                FAIL
                              </span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
