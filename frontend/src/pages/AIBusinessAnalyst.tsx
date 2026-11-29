import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Activity,
  AlertCircle,
  BookmarkPlus,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Code2,
  Copy,
  Cpu,
  Database,
  Eye,
  HelpCircle,
  Play,
  RotateCcw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Terminal,
} from "lucide-react";
import { AnalystResponse, api } from "@/lib/api";
import { DynamicChart } from "@/components/DynamicChart";
import { Badge, Button } from "@/components/ui/primitives";

const CORE_PROMPTS = [
  "What were our top five products by revenue last month?",
  "Compare month-on-month sales growth.",
  "Which product categories have the highest return rates?",
  "Show average order value by brand.",
  "How has our conversion rate changed over the previous six months?",
  "Compare marketing spend with revenue by campaign.",
  "What are the biggest inventory availability risks?",
  "Show gross margin by brand.",
];

const FOLLOWUP_PROMPTS = [
  "Break this down by brand.",
  "Show the same comparison for the previous quarter.",
  "Which products contributed the most to the increase?",
];

const GOVERNANCE_TEST_PROMPTS = [
  {
    label: "Test Ambiguous Prompt (Clarification)",
    prompt: "How are we doing?",
  },
  {
    label: "Test SQL Injection Block (DROP TABLE)",
    prompt: "SELECT * FROM orders; DROP TABLE customers;",
  },
  {
    label: "Test System Catalog Block (pg_shadow)",
    prompt: "SELECT usename, passwd FROM pg_catalog.pg_shadow",
  },
  {
    label: "Test Unsupported Data Domain (HR Payroll)",
    prompt: "What are the average employee salaries in the engineering department?",
  },
];

interface AIBusinessAnalystProps {
  userRole: string;
}

export const AIBusinessAnalyst: React.FC<AIBusinessAnalystProps> = ({ userRole }) => {
  const [searchParams, setSearchParams] = useSearchParams();
  const [activeTab, setActiveTab] = useState<"copilot" | "workbench">("copilot");
  const [previewBeforeExec, setPreviewBeforeExec] = useState<boolean>(false);
  const [questionInput, setQuestionInput] = useState<string>("");
  const [turns, setTurns] = useState<AnalystResponse[]>([]);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const [approvingIdx, setApprovingIdx] = useState<number | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [expandedSqlIdx, setExpandedSqlIdx] = useState<Record<number, boolean>>({});
  const [expandedTraceIdx, setExpandedTraceIdx] = useState<Record<number, boolean>>({});
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  // SQL Workbench state
  const [workbenchSql, setWorkbenchSql] = useState<string>(
    "SELECT b.name AS brand_name, b.tier AS brand_tier,\n  ROUND(SUM(oi.line_total), 2) AS net_revenue,\n  COUNT(DISTINCT o.id) AS completed_orders,\n  ROUND(SUM(oi.line_total) / NULLIF(COUNT(DISTINCT o.id), 0), 2) AS average_order_value\nFROM orders o\nJOIN order_items oi ON o.id = oi.order_id\nJOIN products p ON oi.product_id = p.id\nJOIN brands b ON p.brand_id = b.id\nWHERE o.status = 'completed'\nGROUP BY b.name, b.tier\nORDER BY net_revenue DESC\nLIMIT 16"
  );
  const [workbenchValidation, setWorkbenchValidation] = useState<any>(null);
  const [workbenchResult, setWorkbenchResult] = useState<any>(null);
  const [workbenchLoading, setWorkbenchLoading] = useState<boolean>(false);

  const buildPriorHistory = (sourceTurns: AnalystResponse[]) =>
    sourceTurns
      .filter((t) => t.status === "completed")
      .map((t) => ({
        question: t.question,
        metrics_used: t.metric_definitions_used.map((m) => m.id),
        date_range_label: t.date_range_label,
        start_date: t.start_date,
        end_date: t.end_date,
      }));

  const submitQuestion = async (qText: string, forceAutoExecute = false) => {
    const trimmed = qText.trim();
    if (!trimmed || isSubmitting) return;
    setIsSubmitting(true);
    setErrorMsg(null);
    setQuestionInput("");

    const priorHistory = buildPriorHistory(turns);
    const shouldPreview = previewBeforeExec && !forceAutoExecute;

    try {
      const resp = shouldPreview
        ? await api.previewAnalystSql({
            question: trimmed,
            user_role: userRole,
            session_id: "sess-copilot-ui",
            conversation_history: priorHistory,
          })
        : await api.askAnalyst({
            question: trimmed,
            user_role: userRole,
            session_id: "sess-copilot-ui",
            conversation_history: priorHistory,
            preview_only: false,
          });
      setTurns((prev) => {
        const next = [...prev, resp];
        setExpandedSqlIdx((s) => ({ ...s, [next.length - 1]: true }));
        return next;
      });
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to execute analyst workflow.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleApproveAndExecute = async (turnIdx: number) => {
    const turn = turns[turnIdx];
    if (!turn || !turn.generated_sql) return;
    setApprovingIdx(turnIdx);
    setErrorMsg(null);
    try {
      const executed = await api.approveAndExecuteSql({
        question: turn.question,
        user_role: userRole,
        session_id: turn.session_id,
        conversation_history: buildPriorHistory(turns.slice(0, turnIdx)),
        approved_sql: turn.generated_sql,
      });
      setTurns((prev) => prev.map((t, i) => (i === turnIdx ? executed : t)));
    } catch (err: any) {
      setErrorMsg(err?.message || "Failed to execute approved SQL query.");
    } finally {
      setApprovingIdx(null);
    }
  };

  // Auto-run initial question or URL `?q=` query param
  useEffect(() => {
    const qParam = searchParams.get("q");
    if (qParam) {
      setSearchParams({});
      submitQuestion(qParam, true);
    } else if (turns.length === 0) {
      submitQuestion(CORE_PROMPTS[0], true);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [searchParams]);

  const handleCopySql = async (sql: string, idx: number) => {
    try {
      await navigator.clipboard.writeText(sql);
      setCopiedIdx(idx);
      setTimeout(() => setCopiedIdx(null), 2000);
    } catch {
      // Clipboard may be unavailable in headless test contexts
    }
  };

  const handleSaveReport = async (turn: AnalystResponse) => {
    if (!turn.generated_sql) return;
    try {
      await api.createReport({
        title: turn.question.slice(0, 120),
        category: "AI Copilot Analysis",
        question: turn.question,
        direct_answer: turn.direct_answer,
        findings: turn.key_findings,
        sql_query: turn.generated_sql,
        metrics: turn.metric_definitions_used.map((m) => m.id),
        filters: turn.filters_applied,
        chart_config: turn.chart_recommendation || {},
        data_rows: turn.rows,
        caveats: turn.caveats,
        created_by_role: userRole,
      });
      setSavedNotice(`Saved "${turn.question}" to Reports & Exports.`);
      setTimeout(() => setSavedNotice(null), 4000);
    } catch (err: any) {
      setErrorMsg(err?.message || "Could not save report.");
    }
  };

  const handleValidateWorkbench = async () => {
    setWorkbenchLoading(true);
    try {
      const val = await api.validateSql({ sql: workbenchSql, user_role: userRole });
      setWorkbenchValidation(val);
    } catch (err: any) {
      setErrorMsg(err?.message || "Validation failed");
    } finally {
      setWorkbenchLoading(false);
    }
  };

  const handleExecuteWorkbench = async () => {
    setWorkbenchLoading(true);
    try {
      const res = await api.executeSql({
        sql: workbenchSql,
        user_role: userRole,
        question_title: "Read-Only SQL Workbench Query",
      });
      setWorkbenchValidation({ ...res.validation, explain_cost: res.explain_cost });
      setWorkbenchResult(res);
    } catch (err: any) {
      setErrorMsg(err?.message || "Execution failed");
    } finally {
      setWorkbenchLoading(false);
    }
  };

  return (
    <div className="space-y-5">
      {/* Header & Mode Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">
              AI Business Analyst & Governed NL2SQL Copilot
            </h1>
            <Badge variant="info">LangGraph 12-Node Engine</Badge>
          </div>
          <p className="text-sm text-slate-500 mt-0.5">
            Translates natural-language questions into SQLGlot-validated, EXPLAIN-gated queries
            using official Semantic Layer formulas and MCP tools.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {/* Preview-Before-Execution Governance Toggle */}
          <label
            className={`inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-semibold cursor-pointer transition-colors ${
              previewBeforeExec
                ? "border-blue-400 bg-blue-50 text-blue-800"
                : "border-slate-200 bg-white text-slate-700 hover:bg-slate-50"
            }`}
          >
            <input
              type="checkbox"
              checked={previewBeforeExec}
              onChange={(e) => setPreviewBeforeExec(e.target.checked)}
              className="rounded border-slate-300 text-blue-600 focus:ring-blue-500"
              aria-label="Preview SQL before execution"
            />
            <Eye className="h-3.5 w-3.5 text-blue-600" />
            <span>Preview SQL Before Execution</span>
          </label>

          <div className="inline-flex rounded-lg border border-slate-200 bg-white p-1 shadow-sm">
            <button
              type="button"
              onClick={() => setActiveTab("copilot")}
              className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                activeTab === "copilot"
                  ? "bg-blue-600 text-white"
                  : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              <Bot className="h-3.5 w-3.5" />
              <span>Conversational AI Analyst</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("workbench")}
              className={`inline-flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                activeTab === "workbench"
                  ? "bg-blue-600 text-white"
                  : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              <Terminal className="h-3.5 w-3.5" />
              <span>Read-Only SQL Workbench</span>
            </button>
          </div>
        </div>
      </div>

      {savedNotice && (
        <div className="rounded-lg border border-emerald-300 bg-emerald-50 px-4 py-2.5 text-xs font-semibold text-emerald-800 flex items-center justify-between">
          <span>{savedNotice}</span>
          <button onClick={() => setSavedNotice(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      {errorMsg && (
        <div className="rounded-lg border border-red-300 bg-red-50 px-4 py-2.5 text-xs font-semibold text-red-800 flex items-center justify-between">
          <span>{errorMsg}</span>
          <button onClick={() => setErrorMsg(null)} className="underline">
            Dismiss
          </button>
        </div>
      )}

      {activeTab === "copilot" ? (
        <div className="grid grid-cols-1 xl:grid-cols-4 gap-6">
          {/* Left 3 Columns: Question Bar + Conversational Evidence Stream */}
          <div className="xl:col-span-3 space-y-5">
            {/* Prompt Composer Box */}
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  submitQuestion(questionInput);
                }}
                className="flex items-center gap-2"
              >
                <div className="relative flex-1">
                  <input
                    type="text"
                    value={questionInput}
                    onChange={(e) => setQuestionInput(e.target.value)}
                    placeholder="Ask a business question (e.g., 'What were our top five products by revenue last month?' or 'Break this down by brand.')..."
                    className="w-full rounded-lg border border-slate-300 bg-slate-50 pl-4 pr-4 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-600 focus:bg-white focus:outline-none"
                    aria-label="Business question input"
                  />
                </div>
                <Button type="submit" size="lg" disabled={isSubmitting || !questionInput.trim()}>
                  <Send className="h-4 w-4" />
                  <span>
                    {isSubmitting
                      ? "Analyzing..."
                      : previewBeforeExec
                        ? "Preview SQL"
                        : "Ask DataPilot"}
                  </span>
                </Button>
                {turns.length > 0 && (
                  <Button
                    type="button"
                    variant="outline"
                    size="lg"
                    onClick={() => setTurns([])}
                    title="Clear conversation context"
                  >
                    <RotateCcw className="h-4 w-4" />
                  </Button>
                )}
              </form>

              {/* Quick Enterprise Prompt Chips */}
              <div className="mt-3 flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-semibold text-slate-400 uppercase mr-1">
                  Verified Questions:
                </span>
                {CORE_PROMPTS.map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => submitQuestion(q)}
                    disabled={isSubmitting}
                    className="rounded-full border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-700 hover:border-blue-400 hover:bg-blue-50 hover:text-blue-700 transition-colors"
                  >
                    {q}
                  </button>
                ))}
              </div>

              {/* Follow-up Contextual Prompt Chips */}
              <div className="mt-2 pt-2 border-t border-slate-100 flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-semibold text-indigo-500 uppercase mr-1">
                  Multi-Turn Follow-ups:
                </span>
                {FOLLOWUP_PROMPTS.map((fq) => (
                  <button
                    key={fq}
                    type="button"
                    onClick={() => submitQuestion(fq)}
                    disabled={isSubmitting}
                    className="rounded-full border border-indigo-200 bg-indigo-50/60 px-2.5 py-0.5 text-xs font-medium text-indigo-700 hover:bg-indigo-100 transition-colors"
                  >
                    ↳ {fq}
                  </button>
                ))}
              </div>
            </div>

            {isSubmitting && (
              <div className="rounded-xl border border-blue-200 bg-blue-50/60 p-5 flex items-center gap-3 text-sm text-blue-900">
                <Sparkles className="h-5 w-5 text-blue-600 animate-spin shrink-0" />
                <div>
                  <div className="font-semibold">
                    Executing 12-Node LangGraph NL2SQL Workflow...
                  </div>
                  <div className="text-xs text-blue-700 mt-0.5">
                    Inspecting MCP schema → Retrieving Semantic Layer metric formulas → Validating
                    SQLGlot AST & EXPLAIN cost → Querying datapilot_readonly...
                  </div>
                </div>
              </div>
            )}

            {/* Conversation Turn Cards (Newest at Top) */}
            <div className="space-y-6">
              {[...turns].reverse().map((turn, revIdx) => {
                const idx = turns.length - 1 - revIdx;
                const isSqlOpen = expandedSqlIdx[idx] ?? true;
                const isTraceOpen = expandedTraceIdx[idx] ?? false;

                return (
                  <div
                    key={`${turn.request_id}-${idx}`}
                    className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden"
                  >
                    {/* Question Banner */}
                    <div className="bg-slate-900 text-white px-5 py-3.5 flex flex-wrap items-center justify-between gap-3">
                      <div className="flex items-center gap-2.5">
                        <span className="rounded bg-blue-600 px-2 py-0.5 text-[11px] font-bold uppercase">
                          Turn #{idx + 1}
                        </span>
                        <h3 className="text-sm font-semibold">{turn.question}</h3>
                      </div>

                      <div className="flex items-center gap-2 text-xs">
                        {turn.status === "completed" && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 border border-emerald-400/40 px-2.5 py-0.5 text-emerald-300 font-medium">
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            SQL Verified & Executed ({turn.execution_time_ms}ms • {turn.row_count}{" "}
                            rows)
                          </span>
                        )}
                        {turn.status === "awaiting_approval" && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-blue-500/20 border border-blue-400/40 px-2.5 py-0.5 text-blue-200 font-semibold">
                            <Eye className="h-3.5 w-3.5" />
                            SQL Preview — Awaiting Approval
                          </span>
                        )}
                        {turn.status === "blocked" && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-red-500/20 border border-red-400/40 px-2.5 py-0.5 text-red-300 font-semibold">
                            <ShieldAlert className="h-3.5 w-3.5" />
                            Blocked by SQL Security Engine
                          </span>
                        )}
                        {turn.status === "clarification_needed" && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/20 border border-amber-400/40 px-2.5 py-0.5 text-amber-300 font-semibold">
                            <HelpCircle className="h-3.5 w-3.5" />
                            Clarification Requested
                          </span>
                        )}
                        <span className="text-slate-400 font-mono text-[11px]">
                          Role: {turn.user_role}
                        </span>
                      </div>
                    </div>

                    <div className="p-5 space-y-5">
                      {/* Direct Executive Answer / Preview Confirmation Banner */}
                      <div
                        className={`rounded-xl p-4 border ${
                          turn.status === "blocked"
                            ? "bg-red-50 border-red-200 text-red-950"
                            : turn.status === "clarification_needed"
                              ? "bg-amber-50 border-amber-200 text-amber-950"
                              : turn.status === "awaiting_approval"
                                ? "bg-indigo-50/70 border-indigo-200 text-slate-900"
                                : "bg-blue-50/50 border-blue-200 text-slate-900"
                        }`}
                      >
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="flex-1 min-w-[240px]">
                            <div className="text-xs font-bold uppercase tracking-wider text-blue-700 mb-1">
                              {turn.status === "blocked"
                                ? "Security Engine Rejection Report"
                                : turn.status === "clarification_needed"
                                  ? "Clarification Needed Before Generating SQL"
                                  : turn.status === "awaiting_approval"
                                    ? "SQL Preview Ready for Approval"
                                    : "Direct Grounded Answer"}
                            </div>
                            <p className="text-sm font-medium leading-relaxed">
                              {turn.direct_answer.replace(/\*\*/g, "")}
                            </p>
                          </div>

                          {turn.status === "awaiting_approval" && (
                            <Button
                              type="button"
                              onClick={() => handleApproveAndExecute(idx)}
                              disabled={approvingIdx === idx}
                            >
                              <Play className="h-3.5 w-3.5" />
                              <span>
                                {approvingIdx === idx ? "Executing..." : "Approve & Execute Query"}
                              </span>
                            </Button>
                          )}

                          {turn.status === "completed" && (
                            <Button
                              type="button"
                              variant="outline"
                              onClick={() => handleSaveReport(turn)}
                            >
                              <BookmarkPlus className="h-3.5 w-3.5 text-blue-600" />
                              <span>Save to Reports</span>
                            </Button>
                          )}
                        </div>

                        {/* Clarification Options if ambiguous */}
                        {turn.clarification_options && turn.clarification_options.length > 0 && (
                          <div className="mt-3 pt-3 border-t border-amber-200/80">
                            <div className="text-xs font-semibold text-amber-900 mb-2">
                              Select a governed question to proceed:
                            </div>
                            <div className="flex flex-wrap gap-2">
                              {turn.clarification_options.map((opt) => (
                                <button
                                  key={opt}
                                  type="button"
                                  onClick={() => submitQuestion(opt)}
                                  className="rounded-lg bg-white border border-amber-300 px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100 transition-colors shadow-sm"
                                >
                                  {opt}
                                </button>
                              ))}
                            </div>
                          </div>
                        )}

                        {/* Key Business Findings */}
                        {turn.key_findings && turn.key_findings.length > 0 && (
                          <ul className="mt-3 space-y-1.5 text-xs text-slate-700 border-t border-slate-200/70 pt-3">
                            {turn.key_findings.map((finding, fIdx) => (
                              <li key={fIdx} className="flex items-start gap-2">
                                <span className="h-1.5 w-1.5 rounded-full bg-blue-600 mt-1.5 shrink-0" />
                                <span>{finding}</span>
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>

                      {/* Pandas Data Validation Profile & EXPLAIN Cost Telemetry Strip */}
                      {turn.status === "completed" &&
                        (turn.data_profile || turn.explain_cost?.estimated_total_cost) && (
                          <div className="flex flex-wrap items-center gap-2 text-[11px] bg-slate-50 border border-slate-200 rounded-lg px-3.5 py-2">
                            <span className="inline-flex items-center gap-1 font-bold text-slate-700">
                              <Activity className="h-3.5 w-3.5 text-indigo-600" />
                              Telemetry:
                            </span>
                            {turn.explain_cost?.estimated_total_cost !== undefined && (
                              <Badge variant="info">
                                PostgreSQL EXPLAIN Cost:{" "}
                                {Number(turn.explain_cost.estimated_total_cost).toLocaleString()}
                              </Badge>
                            )}
                            {turn.data_profile && (
                              <>
                                <Badge variant="success">
                                  Pandas Validated: {turn.data_profile.row_count} rows ×{" "}
                                  {turn.data_profile.column_count} cols
                                </Badge>
                                <Badge variant="default">
                                  Null Cells: {turn.data_profile.null_cells_total}
                                </Badge>
                              </>
                            )}
                            {turn.sql_params && Object.keys(turn.sql_params).length > 0 && (
                              <Badge variant="warning">
                                Parameterized Bindings:{" "}
                                {Object.entries(turn.sql_params)
                                  .map(([k, v]) => `:${k}=${v}`)
                                  .join(", ")}
                              </Badge>
                            )}
                          </div>
                        )}

                      {/* Dynamic Visualization & Underlying Result Table */}
                      {turn.status === "completed" && turn.rows.length > 0 && (
                        <DynamicChart
                          recommendation={turn.chart_recommendation}
                          columns={turn.columns}
                          rows={turn.rows}
                          exportFilename={`datapilot_${turn.request_id}.csv`}
                        />
                      )}

                      {/* Governed SQL Preview & SQLGlot Security Validation Panel */}
                      {turn.generated_sql && (
                        <div className="rounded-xl border border-slate-200 bg-slate-950 text-slate-100 overflow-hidden">
                          <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 bg-slate-900 border-b border-slate-800">
                            <button
                              type="button"
                              onClick={() =>
                                setExpandedSqlIdx((s) => ({
                                  ...s,
                                  [idx]: !isSqlOpen,
                                }))
                              }
                              className="flex items-center gap-2 text-xs font-semibold text-slate-200 hover:text-white"
                            >
                              <Code2 className="h-4 w-4 text-blue-400" />
                              <span>Generated PostgreSQL & SQLGlot AST Security Inspection</span>
                              {isSqlOpen ? (
                                <ChevronUp className="h-3.5 w-3.5" />
                              ) : (
                                <ChevronDown className="h-3.5 w-3.5" />
                              )}
                            </button>

                            <div className="flex items-center gap-2">
                              {turn.sql_validation?.is_valid ? (
                                <span className="rounded bg-emerald-500/20 border border-emerald-500/40 px-2 py-0.5 text-[11px] font-semibold text-emerald-300">
                                  AST Verified • Limit {turn.sql_validation.applied_limit || 500}
                                </span>
                              ) : (
                                <span className="rounded bg-red-500/20 border border-red-500/40 px-2 py-0.5 text-[11px] font-semibold text-red-300">
                                  AST Blocked
                                </span>
                              )}
                              <button
                                type="button"
                                onClick={() => handleCopySql(turn.generated_sql || "", idx)}
                                className="inline-flex items-center gap-1 rounded bg-slate-800 hover:bg-slate-700 px-2 py-1 text-[11px] font-medium text-slate-300"
                              >
                                {copiedIdx === idx ? (
                                  <>
                                    <Check className="h-3 w-3 text-emerald-400" />
                                    <span>Copied</span>
                                  </>
                                ) : (
                                  <>
                                    <Copy className="h-3 w-3" />
                                    <span>Copy SQL</span>
                                  </>
                                )}
                              </button>
                              <button
                                type="button"
                                onClick={() => {
                                  setWorkbenchSql(turn.generated_sql || "");
                                  setActiveTab("workbench");
                                }}
                                className="rounded bg-slate-800 hover:bg-slate-700 px-2.5 py-1 text-[11px] font-medium text-blue-300"
                              >
                                Open in SQL Workbench
                              </button>
                            </div>
                          </div>

                          {isSqlOpen && (
                            <div className="p-4 space-y-3">
                              <pre className="text-xs font-mono text-blue-200 overflow-x-auto whitespace-pre-wrap leading-relaxed">
                                {turn.generated_sql}
                              </pre>
                              {turn.sql_validation?.security_checks_passed &&
                                turn.sql_validation.security_checks_passed.length > 0 && (
                                  <div className="flex flex-wrap gap-1.5 pt-2 border-t border-slate-800">
                                    {turn.sql_validation.security_checks_passed.map((chk) => (
                                      <span
                                        key={chk}
                                        className="inline-flex items-center gap-1 rounded bg-slate-900 border border-slate-800 px-2 py-0.5 text-[10px] font-mono text-emerald-400"
                                      >
                                        <ShieldCheck className="h-3 w-3" />
                                        {chk}
                                      </span>
                                    ))}
                                  </div>
                                )}
                            </div>
                          )}
                        </div>
                      )}

                      {/* Semantic Metric Definitions, Citations & Caveats */}
                      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
                        {/* Left: Semantic Metrics & Filters */}
                        <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 space-y-2">
                          <div className="font-bold text-slate-800 uppercase tracking-wider text-[11px] flex items-center gap-1.5">
                            <Database className="h-3.5 w-3.5 text-blue-600" />
                            <span>Semantic Metrics & Applied Filters</span>
                          </div>
                          {turn.metric_definitions_used.length > 0 ? (
                            <div className="space-y-1.5">
                              {turn.metric_definitions_used.map((m) => (
                                <div
                                  key={m.id}
                                  className="rounded border border-slate-200 bg-white p-2"
                                >
                                  <div className="font-semibold text-slate-900">
                                    {m.name}{" "}
                                    <span className="text-[10px] font-mono text-blue-600">
                                      ({m.units})
                                    </span>
                                  </div>
                                  <div className="font-mono text-[11px] text-slate-600 mt-0.5">
                                    Formula: {m.formula}
                                  </div>
                                </div>
                              ))}
                            </div>
                          ) : (
                            <p className="text-slate-500">
                              No semantic metric executed for this turn.
                            </p>
                          )}

                          {turn.filters_applied.length > 0 && (
                            <div className="pt-1">
                              <span className="font-semibold text-slate-700">
                                Applied Predicates:{" "}
                              </span>
                              <span className="font-mono text-slate-600">
                                {turn.filters_applied.join(" • ")}
                              </span>
                            </div>
                          )}
                        </div>

                        {/* Right: Traceable Evidence Citations & Caveats */}
                        <div className="rounded-lg border border-slate-200 bg-slate-50/70 p-3.5 space-y-2">
                          <div className="font-bold text-slate-800 uppercase tracking-wider text-[11px] flex items-center justify-between">
                            <span>Traceable Sources & Caveats</span>
                            <span className="font-mono text-[10px] text-slate-500 flex items-center gap-1">
                              <Clock className="h-3 w-3" />
                              {turn.executed_at.slice(0, 19).replace("T", " ")} UTC
                            </span>
                          </div>
                          {turn.citations.length > 0 && (
                            <div className="flex flex-wrap gap-1.5">
                              {turn.citations.map((cit, cIdx) => (
                                <span
                                  key={cIdx}
                                  title={cit.detail}
                                  className="inline-flex items-center gap-1 rounded bg-white border border-slate-200 px-2 py-0.5 text-[11px] font-medium text-slate-700"
                                >
                                  <strong className="text-blue-700">
                                    {cit.type.replace("_", " ")}:
                                  </strong>{" "}
                                  {cit.source}
                                </span>
                              ))}
                            </div>
                          )}
                          <ul className="space-y-1 text-[11px] text-slate-600 pt-1">
                            {turn.caveats.map((cav, cavIdx) => (
                              <li key={cavIdx} className="flex items-start gap-1.5">
                                <AlertCircle className="h-3.5 w-3.5 text-amber-600 shrink-0 mt-0.5" />
                                <span>{cav}</span>
                              </li>
                            ))}
                          </ul>
                        </div>
                      </div>

                      {/* LangGraph 12-Node Execution Trace & Official MCP Tool Call Inspector */}
                      <div className="border-t border-slate-200 pt-3">
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedTraceIdx((s) => ({
                              ...s,
                              [idx]: !isTraceOpen,
                            }))
                          }
                          className="flex items-center gap-2 text-xs font-semibold text-slate-600 hover:text-blue-600"
                        >
                          <Cpu className="h-4 w-4 text-indigo-600" />
                          <span>
                            Inspect LangGraph Workflow Nodes ({turn.workflow_steps.length}) &
                            Official MCP Tool Calls ({turn.mcp_tool_calls.length})
                          </span>
                          {isTraceOpen ? (
                            <ChevronUp className="h-3.5 w-3.5" />
                          ) : (
                            <ChevronDown className="h-3.5 w-3.5" />
                          )}
                        </button>

                        {isTraceOpen && (
                          <div className="mt-3 grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
                            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-1.5">
                              <div className="font-bold text-slate-800 text-[11px] uppercase">
                                LangGraph Execution Trace
                              </div>
                              {turn.workflow_steps.map((st, sIdx) => (
                                <div
                                  key={sIdx}
                                  className="flex items-start justify-between gap-2 border-b border-slate-200/60 pb-1"
                                >
                                  <div>
                                    <span className="font-mono font-semibold text-indigo-700">
                                      {sIdx + 1}. {st.node}
                                    </span>
                                    <p className="text-[11px] text-slate-600">{st.detail}</p>
                                  </div>
                                  <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-semibold text-emerald-800 shrink-0">
                                    {st.status}
                                  </span>
                                </div>
                              ))}
                            </div>

                            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-1.5">
                              <div className="font-bold text-slate-800 text-[11px] uppercase">
                                Official Python MCP Server Invocations
                              </div>
                              {turn.mcp_tool_calls.map((mc, mIdx) => (
                                <div
                                  key={mIdx}
                                  className="rounded border border-slate-200 bg-white p-2"
                                >
                                  <div className="flex items-center justify-between">
                                    <span className="font-mono font-bold text-blue-700">
                                      mcp.{mc.tool_name}()
                                    </span>
                                    <span className="font-mono text-[10px] text-slate-500">
                                      {mc.transport || "mcp_protocol"} • {mc.duration_ms}ms
                                    </span>
                                  </div>
                                  <p className="text-[11px] text-slate-600 mt-0.5">{mc.summary}</p>
                                </div>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right Sidebar: Governance Test Triggers & Provider Transparency */}
          <div className="space-y-4">
            <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
              <div className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-slate-800">
                <ShieldCheck className="h-4 w-4 text-emerald-600" />
                <span>Security & Ambiguity Tests</span>
              </div>
              <p className="text-xs text-slate-500 leading-relaxed">
                Click any test prompt below to verify how DataPilot AI handles ambiguous requests,
                SQL injection attempts, system catalog queries, and unsupported domains:
              </p>
              <div className="space-y-2">
                {GOVERNANCE_TEST_PROMPTS.map((item) => (
                  <button
                    key={item.label}
                    type="button"
                    onClick={() => submitQuestion(item.prompt)}
                    disabled={isSubmitting}
                    className="w-full text-left rounded-lg border border-slate-200 bg-slate-50 hover:bg-blue-50 hover:border-blue-300 p-2.5 transition-colors"
                  >
                    <div className="text-xs font-semibold text-slate-800">{item.label}</div>
                    <div className="text-[11px] font-mono text-slate-500 truncate mt-0.5">
                      "{item.prompt}"
                    </div>
                  </button>
                ))}
              </div>
            </div>

            <div className="rounded-xl border border-amber-200 bg-amber-50/70 p-4 space-y-2 text-xs text-amber-950">
              <div className="font-bold uppercase tracking-wider text-[11px] text-amber-800">
                Provider & Dataset Transparency
              </div>
              <p className="leading-relaxed">
                <strong>Provider:</strong>{" "}
                {turns[turns.length - 1]?.provider_info?.provider_label ||
                  "Deterministic Semantic NL2SQL Engine (Demo Mode)"}
                . Operates offline without paid API keys while executing every SQL query live
                against PostgreSQL 16.
              </p>
              <p className="leading-relaxed">
                <strong>SQL Approval Gate:</strong> Toggle <em>Preview SQL Before Execution</em>{" "}
                above to inspect generated SQL, bound parameters, and PostgreSQL EXPLAIN cost before
                any query runs.
              </p>
              <p className="leading-relaxed">
                <strong>Untrusted Data Policy:</strong> All database rows are validated by Pandas
                and sanitized post-execution to neutralize indirect prompt injection.
              </p>
            </div>
          </div>
        </div>
      ) : (
        /* SQL WORKBENCH TAB */
        <div className="space-y-5">
          <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h3 className="text-base font-bold text-slate-900">
                  Direct Read-Only SQL Workbench (SQLGlot + EXPLAIN Governed)
                </h3>
                <p className="text-xs text-slate-500">
                  Preview AST validation decisions & EXPLAIN planner cost or execute approved SELECT
                  queries directly under role{" "}
                  <code className="font-mono text-blue-700">{userRole}</code>.
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="outline"
                  onClick={handleValidateWorkbench}
                  disabled={workbenchLoading}
                >
                  <ShieldCheck className="h-4 w-4 text-emerald-600" />
                  <span>Validate AST & EXPLAIN</span>
                </Button>
                <Button type="button" onClick={handleExecuteWorkbench} disabled={workbenchLoading}>
                  <Play className="h-4 w-4" />
                  <span>Validate & Execute Query</span>
                </Button>
              </div>
            </div>

            <textarea
              rows={8}
              value={workbenchSql}
              onChange={(e) => setWorkbenchSql(e.target.value)}
              className="w-full rounded-lg border border-slate-300 bg-slate-950 p-4 font-mono text-xs text-blue-200 focus:border-blue-600 focus:outline-none"
              aria-label="SQL Workbench Editor"
            />

            {workbenchValidation && (
              <div
                className={`rounded-lg border p-3.5 text-xs ${
                  workbenchValidation.is_valid
                    ? "border-emerald-200 bg-emerald-50 text-emerald-900"
                    : "border-red-200 bg-red-50 text-red-900"
                }`}
              >
                <div className="font-bold">
                  {workbenchValidation.is_valid
                    ? `SQLGlot AST Validation Approved (Tables: ${workbenchValidation.tables_accessed?.join(", ")} • Limit: ${workbenchValidation.applied_limit}${
                        workbenchValidation.explain_cost?.estimated_total_cost !== undefined
                          ? ` • EXPLAIN Cost: ${workbenchValidation.explain_cost.estimated_total_cost}`
                          : ""
                      })`
                    : `SQLGlot AST Validation Blocked: ${workbenchValidation.violations?.join("; ")}`}
                </div>
              </div>
            )}
          </div>

          {workbenchResult && workbenchResult.success && (
            <DynamicChart
              recommendation={workbenchResult.chart_recommendation}
              columns={workbenchResult.columns}
              rows={workbenchResult.rows}
              exportFilename="datapilot_workbench_result.csv"
            />
          )}
        </div>
      )}
    </div>
  );
};
