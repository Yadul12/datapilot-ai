import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BookOpen,
  Calculator,
  CheckCircle2,
  Cpu,
  Database,
  Eye,
  GitBranch,
  Lock,
  Network,
  Play,
  Table as TableIcon,
} from "lucide-react";
import { api } from "@/lib/api";

interface DataExplorerProps {
  userRole: string;
}

export const DataExplorer: React.FC<DataExplorerProps> = ({ userRole }) => {
  const [activeTab, setActiveTab] = useState<"datasets" | "relationships" | "metrics" | "mcp">(
    "datasets"
  );
  const [selectedTable, setSelectedTable] = useState<string>("orders");
  const [sampleRows, setSampleRows] = useState<any[] | null>(null);
  const [sampleCols, setSampleCols] = useState<string[]>([]);
  const [sampleLoading, setSampleLoading] = useState<boolean>(false);

  // MCP interactive tool runner state
  const [selectedMcpTool, setSelectedMcpTool] = useState<string>("list_available_datasets");
  const [mcpArgsText, setMcpArgsText] = useState<string>(
    JSON.stringify({ user_role: "executive" }, null, 2)
  );
  const [mcpOutput, setMcpOutput] = useState<any>(null);
  const [mcpLoading, setMcpLoading] = useState<boolean>(false);

  const { data: catalog, isLoading } = useQuery({
    queryKey: ["explorer-catalog", userRole],
    queryFn: () => api.getExplorerCatalog(userRole),
  });

  const { data: mcpToolsData } = useQuery({
    queryKey: ["mcp-tools-list"],
    queryFn: () => api.getMcpTools(),
  });

  const handlePreviewTable = async (tblName: string) => {
    setSelectedTable(tblName);
    setSampleLoading(true);
    try {
      const res = await api.getTableSample(tblName, userRole);
      setSampleCols(res.columns || []);
      setSampleRows(res.rows || []);
    } catch {
      setSampleRows(null);
    } finally {
      setSampleLoading(false);
    }
  };

  const handleSelectMcpTool = (toolName: string) => {
    setSelectedMcpTool(toolName);
    const defaultPayloads: Record<string, any> = {
      list_available_datasets: { user_role: userRole },
      get_database_schema: {
        user_role: userRole,
        tables: ["orders", "order_items", "products"],
      },
      get_table_metadata: {
        table_name: "customers",
        user_role: userRole,
        include_sample_stats: true,
      },
      get_metric_definitions: {
        metric_ids: ["revenue", "average_order_value", "conversion_rate", "gross_margin"],
      },
      run_readonly_query: {
        sql: "SELECT b.name AS brand_name, b.tier, COUNT(p.id) AS active_skus FROM brands b JOIN products p ON b.id = p.brand_id GROUP BY b.name, b.tier ORDER BY active_skus DESC LIMIT 8",
        user_role: userRole,
        max_rows: 10,
      },
      get_available_dimensions: { metric_id: "revenue" },
      get_available_time_ranges: { user_role: userRole },
      retrieve_query_history: { user_role: userRole, limit: 5 },
    };
    setMcpArgsText(JSON.stringify(defaultPayloads[toolName] || { user_role: userRole }, null, 2));
  };

  const handleInvokeMcpTool = async () => {
    setMcpLoading(true);
    try {
      const parsedArgs = JSON.parse(mcpArgsText);
      const res = await api.invokeMcpTool(selectedMcpTool, parsedArgs);
      setMcpOutput(res);
    } catch (err: any) {
      setMcpOutput({ error: err?.message || "MCP invocation failed" });
    } finally {
      setMcpLoading(false);
    }
  };

  if (isLoading || !catalog) {
    return (
      <div className="p-8 text-center text-sm text-slate-500">
        Loading Enterprise Data Catalog & Semantic Layer...
      </div>
    );
  }

  const activeTableMeta =
    catalog.tables.find((t: any) => t.table_name === selectedTable) || catalog.tables[0];

  // Group tables by business domain for the Entity-Relationship Map
  const domainsMap: Record<string, any[]> = {};
  for (const tbl of catalog.tables) {
    if (!domainsMap[tbl.domain]) domainsMap[tbl.domain] = [];
    domainsMap[tbl.domain].push(tbl);
  }

  // Deduplicated join edges across all 13 warehouse tables
  const allJoinEdges: Array<{
    from: string;
    to: string;
    joinKey: string;
    cardinality: string;
  }> = [];
  const seenKeys = new Set<string>();
  for (const tbl of catalog.tables) {
    for (const rel of tbl.relationships || []) {
      const key = `${[tbl.table_name, rel.target_table].sort().join("|")}|${rel.join_key}`;
      if (!seenKeys.has(key)) {
        seenKeys.add(key);
        allJoinEdges.push({
          from: tbl.table_name,
          to: rel.target_table,
          joinKey: rel.join_key,
          cardinality: rel.cardinality,
        });
      }
    }
  }

  return (
    <div className="space-y-6">
      {/* Header & Tabs */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">
            Data Explorer, Semantic Metrics Layer & Official MCP Server
          </h1>
          <p className="text-sm text-slate-500 mt-0.5">
            Inspect the 13 approved warehouse tables, relational join topology, 15 governed semantic
            metrics, and 8 official Python MCP SDK tools.
          </p>
        </div>

        <div className="inline-flex flex-wrap rounded-lg border border-slate-200 bg-white p-1 shadow-sm">
          <button
            type="button"
            onClick={() => setActiveTab("datasets")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === "datasets"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Database className="h-3.5 w-3.5" />
            <span>Approved Schema ({catalog.tables.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("relationships")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === "relationships"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Network className="h-3.5 w-3.5" />
            <span>Table Relationships ({allJoinEdges.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("metrics")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === "metrics"
                ? "bg-blue-600 text-white"
                : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Calculator className="h-3.5 w-3.5" />
            <span>Semantic Metrics ({catalog.semantic_metrics.length})</span>
          </button>
          <button
            type="button"
            onClick={() => setActiveTab("mcp")}
            className={`inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
              activeTab === "mcp" ? "bg-blue-600 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Cpu className="h-3.5 w-3.5" />
            <span>MCP Server Inspector (8)</span>
          </button>
        </div>
      </div>

      {/* TAB 1: APPROVED DATASETS & SCHEMA */}
      {activeTab === "datasets" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          {/* Table List Sidebar */}
          <div className="lg:col-span-4 rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
            <div className="bg-slate-900 text-white px-4 py-3 text-xs font-bold uppercase tracking-wider flex items-center justify-between">
              <span>Approved Warehouse Tables</span>
              <span className="text-blue-300 font-mono">public.*</span>
            </div>
            <div className="divide-y divide-slate-100">
              {catalog.tables.map((t: any) => {
                const isSelected = t.table_name === activeTableMeta.table_name;
                return (
                  <button
                    key={t.table_name}
                    type="button"
                    onClick={() => {
                      setSelectedTable(t.table_name);
                      setSampleRows(null);
                    }}
                    className={`w-full text-left px-4 py-3 flex items-center justify-between transition-colors ${
                      isSelected ? "bg-blue-50 border-l-4 border-l-blue-600" : "hover:bg-slate-50"
                    }`}
                  >
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs font-bold text-slate-900">
                          {t.table_name}
                        </span>
                        <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                          {t.domain}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-500 line-clamp-1 mt-0.5">
                        {t.description}
                      </p>
                    </div>
                    <div className="text-right shrink-0 ml-2">
                      <div className="font-mono text-xs font-semibold text-slate-800">
                        {Number(t.live_row_count).toLocaleString()} rows
                      </div>
                      {t.authorized_for_role ? (
                        <span className="text-[10px] text-emerald-600 font-semibold flex items-center justify-end gap-0.5">
                          <CheckCircle2 className="h-3 w-3" /> Allowed
                        </span>
                      ) : (
                        <span className="text-[10px] text-red-600 font-semibold flex items-center justify-end gap-0.5">
                          <Lock className="h-3 w-3" /> Restricted
                        </span>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          {/* Selected Table Detail & Relationships */}
          <div className="lg:col-span-8 space-y-5">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2.5">
                    <h2 className="text-lg font-bold font-mono text-slate-900">
                      public.{activeTableMeta.table_name}
                    </h2>
                    <span className="rounded-full bg-blue-50 border border-blue-200 px-2.5 py-0.5 text-xs font-semibold text-blue-700">
                      {activeTableMeta.domain}
                    </span>
                    <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-mono text-slate-700">
                      {Number(activeTableMeta.live_row_count).toLocaleString()} live rows
                    </span>
                  </div>
                  <p className="text-xs text-slate-600 mt-1">{activeTableMeta.description}</p>
                </div>

                {activeTableMeta.authorized_for_role && (
                  <button
                    type="button"
                    onClick={() => handlePreviewTable(activeTableMeta.table_name)}
                    disabled={sampleLoading}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-blue-700 shadow-sm"
                  >
                    <Eye className="h-3.5 w-3.5" />
                    <span>{sampleLoading ? "Loading Sample..." : "Load 10 Safe Sample Rows"}</span>
                  </button>
                )}
              </div>

              {/* Foreign Key Relationships */}
              {activeTableMeta.relationships && activeTableMeta.relationships.length > 0 && (
                <div className="rounded-lg border border-indigo-100 bg-indigo-50/50 p-3">
                  <div className="text-[11px] font-bold uppercase tracking-wider text-indigo-800 flex items-center gap-1.5 mb-2">
                    <GitBranch className="h-3.5 w-3.5" />
                    <span>Entity Join Relationships</span>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {activeTableMeta.relationships.map((rel: any, idx: number) => (
                      <button
                        key={idx}
                        type="button"
                        onClick={() => {
                          setSelectedTable(rel.target_table);
                          setSampleRows(null);
                        }}
                        className="rounded border border-indigo-200 bg-white px-2.5 py-1 text-xs font-mono text-indigo-900 hover:border-blue-400 hover:bg-blue-50 transition-colors"
                      >
                        {rel.join_key}{" "}
                        <strong className="text-indigo-600">({rel.cardinality})</strong>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {/* Columns Data Dictionary Table */}
              <div className="overflow-x-auto border border-slate-200 rounded-lg">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold uppercase">
                      <th className="px-3.5 py-2.5">Column Name</th>
                      <th className="px-3.5 py-2.5">PostgreSQL Type</th>
                      <th className="px-3.5 py-2.5">Business Description</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {activeTableMeta.columns.map((col: any) => (
                      <tr key={col.name} className="hover:bg-slate-50">
                        <td className="px-3.5 py-2 font-mono font-semibold text-slate-900">
                          {col.name}
                          {col.name === activeTableMeta.primary_key && (
                            <span className="ml-1.5 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-sans font-bold text-amber-800">
                              PK
                            </span>
                          )}
                        </td>
                        <td className="px-3.5 py-2 font-mono text-blue-700">{col.type}</td>
                        <td className="px-3.5 py-2 text-slate-600">{col.description}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              {/* Sample Data Preview */}
              {sampleRows && (
                <div className="space-y-2 pt-2">
                  <div className="text-xs font-bold text-slate-800 flex items-center gap-1.5">
                    <TableIcon className="h-3.5 w-3.5 text-blue-600" />
                    <span>
                      Live Sample Preview from PostgreSQL ({sampleRows.length} rows, PII columns
                      masked/excluded)
                    </span>
                  </div>
                  <div className="overflow-x-auto border border-slate-200 rounded-lg max-h-64">
                    <table className="w-full text-left border-collapse text-xs">
                      <thead>
                        <tr className="bg-slate-900 text-white font-mono">
                          {sampleCols.map((c) => (
                            <th key={c} className="px-3 py-2 whitespace-nowrap">
                              {c}
                            </th>
                          ))}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 font-mono">
                        {sampleRows.map((r, i) => (
                          <tr key={i} className="hover:bg-slate-50">
                            {sampleCols.map((c) => (
                              <td key={c} className="px-3 py-1.5 whitespace-nowrap text-slate-700">
                                {String(r[c] ?? "NULL")}
                              </td>
                            ))}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* TAB 2: ENTITY-RELATIONSHIP (ER) TOPOLOGY & JOIN MATRIX */}
      {activeTab === "relationships" && (
        <div className="space-y-6">
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {Object.entries(domainsMap).map(([domainName, domainTables]) => (
              <div
                key={domainName}
                className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3"
              >
                <div className="flex items-center justify-between border-b border-slate-100 pb-2">
                  <span className="text-xs font-bold uppercase tracking-wider text-blue-700">
                    {domainName}
                  </span>
                  <span className="text-[11px] font-mono text-slate-500">
                    {domainTables.length} table(s)
                  </span>
                </div>
                <div className="space-y-2">
                  {domainTables.map((t: any) => (
                    <div
                      key={t.table_name}
                      className="rounded-lg border border-slate-200 bg-slate-50/70 p-2.5"
                    >
                      <div className="flex items-center justify-between">
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedTable(t.table_name);
                            setActiveTab("datasets");
                          }}
                          className="font-mono text-xs font-bold text-slate-900 hover:text-blue-600 underline-offset-2 hover:underline"
                        >
                          public.{t.table_name}
                        </button>
                        <span className="font-mono text-[11px] text-slate-600">
                          {Number(t.live_row_count).toLocaleString()} rows
                        </span>
                      </div>
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {(t.relationships || []).map((r: any, i: number) => (
                          <span
                            key={i}
                            className="rounded bg-white border border-indigo-200 px-1.5 py-0.5 text-[10px] font-mono text-indigo-700"
                          >
                            → {r.target_table} ({r.cardinality})
                          </span>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>

          <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
            <div className="bg-slate-900 text-white px-4 py-3 text-xs font-bold uppercase tracking-wider">
              Approved Star & Snowflake Foreign-Key Join Graph ({allJoinEdges.length} Join Paths)
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left border-collapse text-xs">
                <thead>
                  <tr className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold uppercase">
                    <th className="px-4 py-2.5">Source Table</th>
                    <th className="px-4 py-2.5">Target Table</th>
                    <th className="px-4 py-2.5">Governed SQL Join Predicate</th>
                    <th className="px-4 py-2.5">Cardinality</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 font-mono">
                  {allJoinEdges.map((edge, idx) => (
                    <tr key={idx} className="hover:bg-slate-50">
                      <td className="px-4 py-2 font-bold text-slate-900">public.{edge.from}</td>
                      <td className="px-4 py-2 font-bold text-blue-700">public.{edge.to}</td>
                      <td className="px-4 py-2 text-slate-700">ON {edge.joinKey}</td>
                      <td className="px-4 py-2">
                        <span className="rounded bg-indigo-50 border border-indigo-200 px-2 py-0.5 text-[11px] font-semibold text-indigo-700">
                          {edge.cardinality}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB 3: SEMANTIC BUSINESS METRICS LAYER */}
      {activeTab === "metrics" && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {catalog.semantic_metrics.map((m: any) => (
            <div
              key={m.id}
              className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-3 flex flex-col justify-between"
            >
              <div className="space-y-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-2">
                      <BookOpen className="h-4 w-4 text-blue-600" />
                      <h3 className="text-sm font-bold text-slate-900">{m.name}</h3>
                    </div>
                    <span className="text-[11px] font-mono text-slate-400">
                      ID: {m.id} • Domain: {m.domain}
                    </span>
                  </div>
                  <span className="rounded-full bg-blue-50 border border-blue-200 px-2.5 py-0.5 text-xs font-semibold text-blue-700">
                    Unit: {m.units}
                  </span>
                </div>

                <p className="text-xs text-slate-700 leading-relaxed">{m.business_description}</p>

                <div className="rounded-lg bg-slate-900 p-3 text-xs font-mono text-blue-200 space-y-1">
                  <div className="text-[10px] uppercase text-slate-400 font-sans font-bold">
                    Governed Formula & SQL Expression
                  </div>
                  <div>{m.formula}</div>
                  <div className="text-emerald-300">SQL: {m.sql_expression}</div>
                </div>

                <div className="grid grid-cols-2 gap-2 text-xs">
                  <div className="rounded border border-slate-200 bg-slate-50 p-2">
                    <span className="font-semibold text-slate-700 block">Database Sources:</span>
                    <span className="font-mono text-[11px] text-slate-600">
                      {m.database_source.join(", ")}
                    </span>
                  </div>
                  <div className="rounded border border-slate-200 bg-slate-50 p-2">
                    <span className="font-semibold text-slate-700 block">Required Filters:</span>
                    <span className="font-mono text-[11px] text-slate-600">
                      {m.required_filters.length > 0 ? m.required_filters.join(", ") : "None"}
                    </span>
                  </div>
                </div>

                <div className="text-xs text-slate-600 space-y-1">
                  <div>
                    <strong className="text-slate-800">Aggregation Rule:</strong>{" "}
                    {m.aggregation_rules}
                  </div>
                  <div>
                    <strong className="text-amber-800">Known Limitation:</strong>{" "}
                    {m.known_limitations}
                  </div>
                </div>
              </div>

              <div className="pt-2 border-t border-slate-100 flex flex-wrap items-center gap-1">
                <span className="text-[10px] font-semibold text-slate-400 uppercase mr-1">
                  Allowed Dimensions:
                </span>
                {m.allowed_dimensions.map((d: string) => (
                  <span
                    key={d}
                    className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-mono text-slate-700"
                  >
                    {d}
                  </span>
                ))}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* TAB 4: OFFICIAL PYTHON MCP SERVER INSPECTOR */}
      {activeTab === "mcp" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
          <div className="lg:col-span-5 rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
            <div className="bg-slate-900 text-white px-4 py-3">
              <div className="text-xs font-bold uppercase tracking-wider">
                {mcpToolsData?.server_name || "DataPilot-AI-Business-Data-MCP"}
              </div>
              <div className="text-[11px] text-slate-400 font-mono mt-0.5">
                SDK: {mcpToolsData?.sdk || "Official Python MCP SDK v2"} • Transports:{" "}
                {(mcpToolsData?.transports_supported || ["stdio"]).join(", ")}
              </div>
            </div>
            <div className="divide-y divide-slate-100">
              {(mcpToolsData?.tools || []).map((tool: any) => {
                const isSelected = tool.name === selectedMcpTool;
                return (
                  <button
                    key={tool.name}
                    type="button"
                    onClick={() => handleSelectMcpTool(tool.name)}
                    className={`w-full text-left px-4 py-3 transition-colors ${
                      isSelected ? "bg-blue-50 border-l-4 border-l-blue-600" : "hover:bg-slate-50"
                    }`}
                  >
                    <div className="font-mono text-xs font-bold text-blue-700">{tool.name}</div>
                    <p className="text-xs text-slate-600 mt-0.5">{tool.description}</p>
                  </button>
                );
              })}
            </div>
          </div>

          <div className="lg:col-span-7 space-y-4">
            <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-base font-bold font-mono text-slate-900">
                    mcp.call_tool("{selectedMcpTool}")
                  </h3>
                  <p className="text-xs text-slate-500">
                    Execute this MCP tool live through the official Python MCP Server protocol
                    handler.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={handleInvokeMcpTool}
                  disabled={mcpLoading}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-blue-600 px-4 py-2 text-xs font-semibold text-white hover:bg-blue-700 shadow-sm"
                >
                  <Play className="h-3.5 w-3.5" />
                  <span>{mcpLoading ? "Invoking..." : "Invoke MCP Tool"}</span>
                </button>
              </div>

              <div>
                <label className="block text-xs font-semibold text-slate-700 mb-1">
                  JSON Input Arguments:
                </label>
                <textarea
                  rows={5}
                  value={mcpArgsText}
                  onChange={(e) => setMcpArgsText(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 bg-slate-950 p-3 font-mono text-xs text-blue-200"
                />
              </div>

              {mcpOutput && (
                <div className="space-y-2">
                  <div className="text-xs font-bold text-slate-800">
                    Typed MCP Protocol Response:
                  </div>
                  <pre className="max-h-96 overflow-auto rounded-lg bg-slate-900 p-4 font-mono text-xs text-emerald-300">
                    {JSON.stringify(mcpOutput, null, 2)}
                  </pre>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
