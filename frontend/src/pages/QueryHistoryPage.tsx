import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { ArrowUpRight, CheckCircle2, Clock, HelpCircle, Search, ShieldAlert } from "lucide-react";
import { api } from "@/lib/api";

export const QueryHistoryPage: React.FC = () => {
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [roleFilter, setRoleFilter] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const navigate = useNavigate();

  const { data, isLoading, refetch } = useQuery({
    queryKey: ["query-history", statusFilter, roleFilter, searchQuery],
    queryFn: () =>
      api.getQueryHistory({
        status: statusFilter,
        user_role: roleFilter,
        search: searchQuery,
      }),
  });

  const stats = data?.stats || {
    total_queries: 0,
    approved_queries: 0,
    blocked_queries: 0,
    clarification_queries: 0,
  };
  const items = data?.items || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Audited Query History & Execution Log
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Immutable audit trail of every natural-language question, generated SQL query, AST
            validation decision, and execution latency.
          </p>
        </div>
        <button
          type="button"
          onClick={() => refetch()}
          className="rounded-lg border border-slate-300 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          Refresh Audit Log
        </button>
      </div>

      {/* Summary KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
          <div className="text-xs font-semibold text-slate-500 uppercase">
            Total Audited Requests
          </div>
          <div className="text-2xl font-bold font-mono text-slate-900 mt-1">
            {stats.total_queries}
          </div>
        </div>
        <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-4 shadow-sm">
          <div className="text-xs font-semibold text-emerald-700 uppercase">
            Approved & Executed
          </div>
          <div className="text-2xl font-bold font-mono text-emerald-800 mt-1">
            {stats.approved_queries}
          </div>
        </div>
        <div className="rounded-xl border border-red-200 bg-red-50/40 p-4 shadow-sm">
          <div className="text-xs font-semibold text-red-700 uppercase">
            Blocked Security Attempts
          </div>
          <div className="text-2xl font-bold font-mono text-red-800 mt-1">
            {stats.blocked_queries}
          </div>
        </div>
        <div className="rounded-xl border border-amber-200 bg-amber-50/40 p-4 shadow-sm">
          <div className="text-xs font-semibold text-amber-700 uppercase">
            Clarification Prompts
          </div>
          <div className="text-2xl font-bold font-mono text-amber-800 mt-1">
            {stats.clarification_queries}
          </div>
        </div>
      </div>

      {/* Filter Bar */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[240px]">
          <Search className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search questions or generated SQL..."
            className="w-full rounded-lg border border-slate-300 bg-slate-50 pl-9 pr-3 py-1.5 text-xs text-slate-900 focus:border-blue-600 focus:bg-white focus:outline-none"
          />
        </div>

        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700"
          aria-label="Filter by validation status"
        >
          <option value="all">All Statuses</option>
          <option value="approved">Approved</option>
          <option value="blocked">Blocked by Security</option>
          <option value="clarification_needed">Clarification Needed</option>
        </select>

        <select
          value={roleFilter}
          onChange={(e) => setRoleFilter(e.target.value)}
          className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-xs font-semibold text-slate-700"
          aria-label="Filter by user role"
        >
          <option value="all">All RBAC Roles</option>
          <option value="executive">Executive</option>
          <option value="bi_analyst">BI Analyst</option>
          <option value="marketing_manager">Marketing Manager</option>
          <option value="supply_chain_ops">Supply Chain Ops</option>
          <option value="restricted_viewer">Restricted Viewer</option>
        </select>
      </div>

      {/* History List */}
      {isLoading ? (
        <div className="p-8 text-center text-sm text-slate-500">Loading query audit trail...</div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          No audited queries match the selected filters.
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((item: any) => (
            <div
              key={item.id}
              className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    {item.validation_status === "approved" && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 border border-emerald-200 px-2.5 py-0.5 text-xs font-semibold text-emerald-700">
                        <CheckCircle2 className="h-3.5 w-3.5" />
                        Approved
                      </span>
                    )}
                    {item.validation_status === "blocked" && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-red-50 border border-red-200 px-2.5 py-0.5 text-xs font-semibold text-red-700">
                        <ShieldAlert className="h-3.5 w-3.5" />
                        Blocked
                      </span>
                    )}
                    {item.validation_status === "clarification_needed" && (
                      <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 border border-amber-200 px-2.5 py-0.5 text-xs font-semibold text-amber-700">
                        <HelpCircle className="h-3.5 w-3.5" />
                        Clarification
                      </span>
                    )}
                    <span className="font-mono text-xs text-slate-500">
                      Role: <strong>{item.user_role}</strong>
                    </span>
                    <span className="font-mono text-xs text-slate-400">ID: {item.request_id}</span>
                  </div>
                  <h3 className="text-sm font-bold text-slate-900">{item.question}</h3>
                </div>

                <div className="flex items-center gap-3 text-xs text-slate-500">
                  <span className="font-mono">
                    {item.execution_time_ms}ms • {item.row_count} rows
                  </span>
                  <span className="flex items-center gap-1 font-mono">
                    <Clock className="h-3.5 w-3.5" />
                    {item.created_at.slice(0, 19).replace("T", " ")}
                  </span>
                  <button
                    type="button"
                    onClick={() => navigate(`/analyst?q=${encodeURIComponent(item.question)}`)}
                    className="inline-flex items-center gap-1 rounded-lg border border-blue-200 bg-blue-50 px-2.5 py-1 text-xs font-semibold text-blue-700 hover:bg-blue-100"
                  >
                    <span>Re-run</span>
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              {item.generated_sql && (
                <pre className="rounded-lg bg-slate-950 p-3 font-mono text-xs text-blue-200 overflow-x-auto">
                  {item.generated_sql}
                </pre>
              )}

              {item.block_reasons && item.block_reasons.length > 0 && (
                <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-800">
                  <strong>Security / Validation Rejection Reasons:</strong>{" "}
                  {item.block_reasons.join(" • ")}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
};
