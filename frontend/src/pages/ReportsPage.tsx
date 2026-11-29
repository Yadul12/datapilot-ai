import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Download, FileSpreadsheet, FileText, Plus, Sparkles, Trash2, X } from "lucide-react";
import { API_BASE_URL, api } from "@/lib/api";
import { DynamicChart } from "@/components/DynamicChart";
import { Button } from "@/components/ui/primitives";

export const ReportsPage: React.FC = () => {
  const navigate = useNavigate();
  const { data, isLoading, refetch } = useQuery({
    queryKey: ["saved-reports"],
    queryFn: () => api.getReports(),
  });

  const [showCreateModal, setShowCreateModal] = useState<boolean>(false);
  const [newTitle, setNewTitle] = useState<string>("");
  const [newCategory, setNewCategory] = useState<string>("Executive Analysis");
  const [newQuestion, setNewQuestion] = useState<string>("Show gross margin by brand.");
  const [creating, setCreating] = useState<boolean>(false);
  const [createErr, setCreateErr] = useState<string | null>(null);

  const reports = data?.reports || [];

  const handleDelete = async (id: number) => {
    await api.deleteReport(id);
    refetch();
  };

  const handleGenerateAndSaveReport = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newQuestion.trim()) return;
    setCreating(true);
    setCreateErr(null);
    try {
      const analysis = await api.askAnalyst({
        question: newQuestion.trim(),
        user_role: "executive",
        session_id: "sess-report-builder",
        conversation_history: [],
      });
      if (analysis.status !== "completed" || !analysis.generated_sql) {
        setCreateErr(
          analysis.direct_answer || "Could not generate an executable analysis for this question."
        );
        return;
      }
      await api.createReport({
        title: newTitle.trim() || newQuestion.trim().slice(0, 120),
        category: newCategory,
        question: analysis.question,
        direct_answer: analysis.direct_answer,
        findings: analysis.key_findings,
        sql_query: analysis.generated_sql,
        metrics: analysis.metric_definitions_used.map((m) => m.id),
        filters: analysis.filters_applied,
        chart_config: analysis.chart_recommendation || {},
        data_rows: analysis.rows,
        caveats: analysis.caveats,
        created_by_role: "executive",
      });
      setShowCreateModal(false);
      setNewTitle("");
      refetch();
    } catch (err: any) {
      setCreateErr(err?.message || "Failed to generate report.");
    } finally {
      setCreating(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Saved Executive Reports & Briefings
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Persistent analytical briefings with verified SQL, interactive visualizations, ReportLab
            PDF export, and CSV downloads.
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Button type="button" variant="outline" onClick={() => navigate("/analyst")}>
            <Sparkles className="h-4 w-4 text-blue-600" />
            <span>Open AI Analyst</span>
          </Button>
          <Button type="button" onClick={() => setShowCreateModal(true)}>
            <Plus className="h-4 w-4" />
            <span>Generate New Report</span>
          </Button>
        </div>
      </div>

      {/* Create Report Modal */}
      {showCreateModal && (
        <div className="fixed inset-0 z-50 bg-slate-900/60 flex items-center justify-center p-4">
          <div className="w-full max-w-lg rounded-xl bg-white border border-slate-200 shadow-xl overflow-hidden">
            <div className="bg-slate-900 text-white px-5 py-3.5 flex items-center justify-between">
              <h3 className="text-sm font-bold">Generate & Save Executive Briefing</h3>
              <button
                type="button"
                onClick={() => setShowCreateModal(false)}
                className="text-slate-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <form onSubmit={handleGenerateAndSaveReport} className="p-5 space-y-4 text-xs">
              <div>
                <label className="block font-semibold text-slate-700 mb-1">
                  Report Title (optional)
                </label>
                <input
                  type="text"
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  placeholder="e.g., Q4 Brand Gross Margin Audit"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                />
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">Business Category</label>
                <select
                  value={newCategory}
                  onChange={(e) => setNewCategory(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs bg-white"
                >
                  <option value="Executive Analysis">Executive Analysis</option>
                  <option value="Merchandising & Pricing">Merchandising & Pricing</option>
                  <option value="Marketing & Growth">Marketing & Growth</option>
                  <option value="Supply Chain & Inventory">Supply Chain & Inventory</option>
                </select>
              </div>
              <div>
                <label className="block font-semibold text-slate-700 mb-1">
                  Natural-Language Business Question
                </label>
                <textarea
                  rows={3}
                  value={newQuestion}
                  onChange={(e) => setNewQuestion(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-xs"
                  required
                />
              </div>
              {createErr && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-red-800 font-medium">
                  {createErr}
                </div>
              )}
              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" onClick={() => setShowCreateModal(false)}>
                  Cancel
                </Button>
                <Button type="submit" disabled={creating}>
                  {creating ? "Running LangGraph & Saving..." : "Run Analysis & Save Report"}
                </Button>
              </div>
            </form>
          </div>
        </div>
      )}

      {isLoading ? (
        <div className="p-8 text-center text-sm text-slate-500">Loading saved reports...</div>
      ) : reports.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-10 text-center space-y-3">
          <FileSpreadsheet className="h-8 w-8 text-slate-400 mx-auto" />
          <div className="text-sm font-semibold text-slate-800">No saved reports yet</div>
          <p className="text-xs text-slate-500">
            Click "Generate New Report" or run any question in the AI Business Analyst and click
            "Save to Reports".
          </p>
        </div>
      ) : (
        <div className="space-y-6">
          {reports.map((rep: any) => {
            const cols =
              rep.data_rows && rep.data_rows.length > 0 ? Object.keys(rep.data_rows[0]) : [];
            return (
              <div
                key={rep.id}
                className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden"
              >
                <div className="bg-slate-900 text-white px-5 py-4 flex flex-wrap items-center justify-between gap-4">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="rounded bg-blue-600 px-2 py-0.5 text-[11px] font-bold">
                        {rep.category}
                      </span>
                      <h2 className="text-base font-bold">{rep.title}</h2>
                    </div>
                    <p className="text-xs text-slate-300 mt-1">
                      Question: "{rep.question}" • Saved by role:{" "}
                      <span className="font-mono">{rep.created_by_role}</span>
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <a
                      href={`${API_BASE_URL}/reports/${rep.id}/pdf`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-500 transition-colors"
                    >
                      <FileText className="h-3.5 w-3.5" />
                      <span>Export PDF</span>
                    </a>
                    <a
                      href={`${API_BASE_URL}/reports/${rep.id}/csv`}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-semibold text-slate-200 hover:bg-slate-700 transition-colors"
                    >
                      <Download className="h-3.5 w-3.5" />
                      <span>Download CSV</span>
                    </a>
                    <button
                      type="button"
                      onClick={() => handleDelete(rep.id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-red-800/60 bg-red-950/50 px-2.5 py-1.5 text-xs text-red-300 hover:bg-red-900/50"
                      title="Delete report"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                <div className="p-5 space-y-4">
                  <div className="rounded-lg border border-blue-200 bg-blue-50/50 p-4">
                    <div className="text-xs font-bold uppercase text-blue-700 mb-1">
                      Executive Finding
                    </div>
                    <p className="text-sm font-medium text-slate-900">
                      {rep.direct_answer.replace(/\*\*/g, "")}
                    </p>
                    {rep.findings && rep.findings.length > 0 && (
                      <ul className="mt-2.5 space-y-1 text-xs text-slate-700">
                        {rep.findings.map((f: string, i: number) => (
                          <li key={i}>• {f}</li>
                        ))}
                      </ul>
                    )}
                  </div>

                  {rep.data_rows && rep.data_rows.length > 0 && (
                    <DynamicChart
                      recommendation={{
                        chart_type: rep.chart_config?.chart_type || "bar",
                        available_chart_types: ["bar", "line", "grouped_bar", "donut", "table"],
                        suitable_for_chart: true,
                        title: rep.chart_config?.title || rep.title,
                        subtitle: "",
                        x_key: rep.chart_config?.x_key || cols[0],
                        y_keys: rep.chart_config?.y_keys || cols.slice(1, 3),
                        x_label: "",
                        y_label: rep.chart_config?.y_label || "",
                        unit: rep.chart_config?.unit || "USD",
                        reason: "Saved report visualization",
                      }}
                      columns={cols}
                      rows={rep.data_rows}
                      exportFilename={`datapilot_report_${rep.id}.csv`}
                    />
                  )}

                  <div className="rounded-lg bg-slate-950 p-3.5">
                    <div className="text-[10px] font-bold uppercase text-slate-400 mb-1">
                      Governed Read-Only SQL Query
                    </div>
                    <pre className="font-mono text-xs text-blue-200 overflow-x-auto">
                      {rep.sql_query}
                    </pre>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
};
