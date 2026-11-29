import React, { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  BarChart3,
  Download,
  LineChart as LineChartIcon,
  PieChart as PieChartIcon,
  ScatterChart as ScatterIcon,
  Table as TableIcon,
} from "lucide-react";
import { ChartRecommendationType, exportRowsToCsv, formatMetricValue } from "@/lib/api";

const CHART_PALETTE = [
  "#2563EB",
  "#0EA5E9",
  "#4F46E5",
  "#10B981",
  "#F59E0B",
  "#6366F1",
  "#EC4899",
  "#14B8A6",
];

interface DynamicChartProps {
  recommendation?: ChartRecommendationType | null;
  columns: string[];
  rows: Record<string, any>[];
  exportFilename?: string;
}

export const DynamicChart: React.FC<DynamicChartProps> = ({
  recommendation,
  columns,
  rows,
  exportFilename = "datapilot_query_result.csv",
}) => {
  const defaultType =
    recommendation?.suitable_for_chart && recommendation?.chart_type
      ? recommendation.chart_type
      : "table";

  const [activeChartType, setActiveChartType] = useState<string>(defaultType);

  if (!rows || rows.length === 0) {
    return (
      <div className="rounded-lg border border-slate-200 bg-slate-50 p-6 text-center text-sm text-slate-500">
        No data rows returned for this query.
      </div>
    );
  }

  const xKey = recommendation?.x_key || columns[0];
  const yKeys =
    recommendation?.y_keys && recommendation.y_keys.length > 0
      ? recommendation.y_keys
      : columns.slice(1, 3);
  const unit = recommendation?.unit || "number";

  const chartOptions = [
    { id: "bar", label: "Bar", icon: BarChart3 },
    { id: "line", label: "Line", icon: LineChartIcon },
    { id: "grouped_bar", label: "Grouped", icon: BarChart3 },
    { id: "donut", label: "Donut", icon: PieChartIcon },
    { id: "scatter", label: "Scatter", icon: ScatterIcon },
    { id: "table", label: "Table", icon: TableIcon },
  ];

  const humanize = (s: string) =>
    s
      .replace(/_/g, " ")
      .replace(/\b\w/g, (l) => l.toUpperCase())
      .replace("Aov", "AOV")
      .replace("Roas", "ROAS")
      .replace("Pct", "%")
      .replace("Usd", "($)");

  return (
    <div className="rounded-xl border border-slate-200 bg-white shadow-sm overflow-hidden">
      {/* Header & Controls Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 bg-slate-50/70 px-4 py-3">
        <div>
          <div className="flex items-center gap-2">
            <h4 className="text-sm font-semibold text-slate-900">
              {recommendation?.title || "Analytical Query Output"}
            </h4>
            {recommendation?.chart_type && (
              <span className="rounded-full bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700 border border-blue-200">
                Recommended: {recommendation.chart_type.replace("_", " ").toUpperCase()}
              </span>
            )}
          </div>
          {recommendation?.reason && (
            <p className="text-xs text-slate-500 mt-0.5">{recommendation.reason}</p>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {recommendation?.suitable_for_chart !== false && (
            <div
              className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5"
              role="group"
              aria-label="Switch chart type"
            >
              {chartOptions.map((opt) => {
                const Icon = opt.icon;
                const isActive = activeChartType === opt.id;
                return (
                  <button
                    key={opt.id}
                    type="button"
                    onClick={() => setActiveChartType(opt.id)}
                    className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
                      isActive
                        ? "bg-blue-600 text-white shadow-sm"
                        : "text-slate-600 hover:bg-slate-100"
                    }`}
                  >
                    <Icon className="h-3.5 w-3.5" />
                    <span>{opt.label}</span>
                  </button>
                );
              })}
            </div>
          )}

          <button
            type="button"
            onClick={() => exportRowsToCsv(exportFilename, rows)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 transition-colors"
            title="Export result table to CSV"
          >
            <Download className="h-3.5 w-3.5 text-slate-500" />
            <span>CSV</span>
          </button>
        </div>
      </div>

      {/* Visualization Canvas */}
      {activeChartType !== "table" && recommendation?.suitable_for_chart !== false && (
        <div className="p-4 h-72 w-full">
          <ResponsiveContainer width="100%" height="100%">
            {activeChartType === "line" ? (
              <LineChart data={rows} margin={{ top: 10, right: 24, left: 12, bottom: 20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis
                  dataKey={xKey}
                  tick={{ fontSize: 11, fill: "#475569" }}
                  angle={-15}
                  textAnchor="end"
                />
                <YAxis
                  tick={{ fontSize: 11, fill: "#475569" }}
                  tickFormatter={(v) => formatMetricValue(v, unit, yKeys[0])}
                />
                <Tooltip
                  formatter={(val: any, name: any) => [
                    formatMetricValue(Number(val), unit, String(name)),
                    humanize(String(name)),
                  ]}
                  contentStyle={{
                    borderRadius: "8px",
                    border: "1px solid #CBD5E1",
                    fontSize: "12px",
                  }}
                />
                <Legend wrapperStyle={{ fontSize: "12px" }} />
                {yKeys.map((yk, idx) => (
                  <Line
                    key={yk}
                    type="monotone"
                    dataKey={yk}
                    name={humanize(yk)}
                    stroke={CHART_PALETTE[idx % CHART_PALETTE.length]}
                    strokeWidth={2.5}
                    dot={{ r: 3.5 }}
                    activeDot={{ r: 5 }}
                  />
                ))}
              </LineChart>
            ) : activeChartType === "donut" ? (
              <PieChart>
                <Pie
                  data={rows.slice(0, 8)}
                  dataKey={yKeys[0]}
                  nameKey={xKey}
                  cx="50%"
                  cy="50%"
                  innerRadius={55}
                  outerRadius={90}
                  paddingAngle={2}
                  label={({ name, percent }) =>
                    `${String(name).slice(0, 16)} (${((percent || 0) * 100).toFixed(1)}%)`
                  }
                >
                  {rows.slice(0, 8).map((_, index) => (
                    <Cell
                      key={`cell-${index}`}
                      fill={CHART_PALETTE[index % CHART_PALETTE.length]}
                    />
                  ))}
                </Pie>
                <Tooltip formatter={(val: any) => formatMetricValue(Number(val), unit, yKeys[0])} />
                <Legend wrapperStyle={{ fontSize: "12px" }} />
              </PieChart>
            ) : activeChartType === "scatter" ? (
              <ScatterChart margin={{ top: 10, right: 24, left: 12, bottom: 20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis
                  type="number"
                  dataKey={yKeys[0]}
                  name={humanize(yKeys[0])}
                  tick={{ fontSize: 11, fill: "#475569" }}
                />
                <YAxis
                  type="number"
                  dataKey={yKeys[1] || yKeys[0]}
                  name={humanize(yKeys[1] || yKeys[0])}
                  tick={{ fontSize: 11, fill: "#475569" }}
                />
                <Tooltip cursor={{ strokeDasharray: "3 3" }} />
                <Scatter name={recommendation?.title || "Items"} data={rows} fill="#2563EB" />
              </ScatterChart>
            ) : (
              <BarChart data={rows} margin={{ top: 10, right: 24, left: 12, bottom: 28 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis
                  dataKey={xKey}
                  tick={{ fontSize: 11, fill: "#475569" }}
                  angle={-18}
                  textAnchor="end"
                  interval={0}
                />
                <YAxis
                  tick={{ fontSize: 11, fill: "#475569" }}
                  tickFormatter={(v) => formatMetricValue(v, unit, yKeys[0])}
                />
                <Tooltip
                  formatter={(val: any, name: any) => [
                    formatMetricValue(Number(val), unit, String(name)),
                    humanize(String(name)),
                  ]}
                  contentStyle={{
                    borderRadius: "8px",
                    border: "1px solid #CBD5E1",
                    fontSize: "12px",
                  }}
                />
                <Legend wrapperStyle={{ fontSize: "12px" }} />
                {(activeChartType === "grouped_bar" ? yKeys.slice(0, 2) : yKeys.slice(0, 1)).map(
                  (yk, idx) => (
                    <Bar
                      key={yk}
                      dataKey={yk}
                      name={humanize(yk)}
                      fill={CHART_PALETTE[idx % CHART_PALETTE.length]}
                      radius={[4, 4, 0, 0]}
                    />
                  )
                )}
              </BarChart>
            )}
          </ResponsiveContainer>
        </div>
      )}

      {/* Always provide expandable or direct Underlying Data Table inspection */}
      <div className="border-t border-slate-100 overflow-x-auto max-h-64">
        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="bg-slate-50 border-b border-slate-200 text-slate-600 font-semibold uppercase tracking-wider">
              {columns.map((col) => (
                <th key={col} className="px-3.5 py-2.5 whitespace-nowrap">
                  {humanize(col)}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {rows.slice(0, 50).map((row, rIdx) => (
              <tr key={rIdx} className="hover:bg-blue-50/40 transition-colors">
                {columns.map((col) => {
                  const val = row[col];
                  const isNum = typeof val === "number";
                  return (
                    <td
                      key={col}
                      className={`px-3.5 py-2 whitespace-nowrap ${
                        isNum
                          ? "font-mono tabular-nums text-slate-900 font-medium"
                          : "text-slate-700"
                      }`}
                    >
                      {isNum ? formatMetricValue(val, undefined, col) : String(val ?? "—")}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
};
