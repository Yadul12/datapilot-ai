import React, { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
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
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  AlertTriangle,
  ArrowUpRight,
  Bot,
  DollarSign,
  PackageCheck,
  Percent,
  ShoppingBag,
  TrendingUp,
  Users,
} from "lucide-react";
import { api, formatMetricValue } from "@/lib/api";

const COLORS = ["#2563EB", "#0EA5E9", "#4F46E5", "#10B981", "#F59E0B", "#6366F1"];

export const ExecutiveOverview: React.FC = () => {
  const [period, setPeriod] = useState<string>("full");
  const navigate = useNavigate();

  const { data, isLoading, error } = useQuery({
    queryKey: ["executive-overview", period],
    queryFn: () => api.getExecutiveDashboard(period),
  });

  const askInCopilot = (question: string) => {
    navigate(`/analyst?q=${encodeURIComponent(question)}`);
  };

  if (isLoading) {
    return (
      <div className="space-y-6 animate-pulse">
        <div className="h-10 w-72 bg-slate-200 rounded-lg" />
        <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-6 gap-4">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="h-28 bg-white rounded-xl border border-slate-200 p-4" />
          ))}
        </div>
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
          <div className="h-80 bg-white rounded-xl border border-slate-200" />
          <div className="h-80 bg-white rounded-xl border border-slate-200" />
        </div>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-red-800">
        <h3 className="font-semibold text-base">Failed to load Executive Overview</h3>
        <p className="text-sm mt-1">{(error as Error)?.message || "Backend unreachable"}</p>
      </div>
    );
  }

  const { kpis, charts } = data;

  const kpiCards = [
    {
      label: "Recognized Revenue",
      value: formatMetricValue(kpis.revenue, "USD"),
      sub: `GMV: ${formatMetricValue(kpis.gmv, "USD")}`,
      icon: DollarSign,
      accent: "text-blue-600 bg-blue-50",
      prompt: "Compare month-on-month sales growth.",
    },
    {
      label: "Completed Orders",
      value: formatMetricValue(kpis.orders, "number"),
      sub: `${formatMetricValue(kpis.active_customers, "number")} active buyers`,
      icon: ShoppingBag,
      accent: "text-indigo-600 bg-indigo-50",
      prompt: "What were our top five products by revenue last month?",
    },
    {
      label: "Average Order Value",
      value: formatMetricValue(kpis.average_order_value, "USD"),
      sub: "Net revenue / completed orders",
      icon: TrendingUp,
      accent: "text-sky-600 bg-sky-50",
      prompt: "Show average order value by brand.",
    },
    {
      label: "Conversion Rate",
      value: formatMetricValue(kpis.conversion_rate, "percentage"),
      sub: `${formatMetricValue(kpis.total_sessions, "number")} total sessions`,
      icon: Percent,
      accent: "text-emerald-600 bg-emerald-50",
      prompt: "How has our conversion rate changed over the previous six months?",
    },
    {
      label: "Customer Retention",
      value: formatMetricValue(kpis.customer_retention, "percentage"),
      sub: "Repeat multi-order buyer share",
      icon: Users,
      accent: "text-violet-600 bg-violet-50",
      prompt: "What is our repeat purchase rate by loyalty tier?",
    },
    {
      label: "Marketing Spend",
      value: formatMetricValue(kpis.marketing_spend, "USD"),
      sub: `Blended ROAS: ${kpis.blended_roas}x`,
      icon: ArrowUpRight,
      accent: "text-amber-600 bg-amber-50",
      prompt: "Compare marketing spend with revenue by campaign.",
    },
  ];

  return (
    <div className="space-y-6">
      {/* Top Header & Time Horizon Selector */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">
              Executive Business Intelligence Overview
            </h1>
            <span className="rounded-md bg-blue-50 border border-blue-200 px-2.5 py-0.5 text-xs font-semibold text-blue-700">
              Live PostgreSQL Warehouse
            </span>
          </div>
          <p className="text-sm text-slate-500 mt-0.5">
            {data.period_label} • Governed by DataPilot Semantic Metrics Layer
          </p>
        </div>

        <div className="flex items-center gap-2">
          <div
            className="inline-flex rounded-lg border border-slate-200 bg-white p-1 shadow-sm"
            role="group"
            aria-label="Time horizon selector"
          >
            {[
              { id: "full", label: "Full History" },
              { id: "ytd_2026", label: "FY 2026 YTD" },
              { id: "q3_2026", label: "Q3 2026" },
              { id: "last_month", label: "Last Month (Oct)" },
            ].map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setPeriod(p.id)}
                className={`rounded-md px-3 py-1.5 text-xs font-semibold transition-colors ${
                  period === p.id ? "bg-blue-600 text-white" : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => navigate("/analyst")}
            className="inline-flex items-center gap-1.5 rounded-lg bg-navy-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 shadow-sm transition-colors"
          >
            <Bot className="h-4 w-4 text-blue-400" />
            <span>Open AI Analyst</span>
          </button>
        </div>
      </div>

      {/* 6 Core Semantic KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
        {kpiCards.map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.label}
              className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm hover:border-blue-300 transition-all flex flex-col justify-between"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                    {card.label}
                  </span>
                  <div className={`p-2 rounded-lg ${card.accent}`}>
                    <Icon className="h-4 w-4" />
                  </div>
                </div>
                <div className="mt-2 text-xl font-bold font-mono tabular-nums text-slate-900">
                  {card.value}
                </div>
                <p className="text-[11px] text-slate-500 mt-1">{card.sub}</p>
              </div>

              <button
                type="button"
                onClick={() => askInCopilot(card.prompt)}
                className="mt-3 pt-2 border-t border-slate-100 text-left text-[11px] font-semibold text-blue-600 hover:text-blue-800 flex items-center justify-between"
              >
                <span>Drill down in AI Analyst</span>
                <ArrowUpRight className="h-3 w-3" />
              </button>
            </div>
          );
        })}
      </div>

      {/* Inventory Health Banner */}
      <div className="rounded-xl border border-slate-200 bg-white px-5 py-3.5 shadow-sm flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="p-2 rounded-lg bg-emerald-50 text-emerald-700">
            <PackageCheck className="h-5 w-5" />
          </div>
          <div>
            <div className="text-xs font-semibold text-slate-800">
              Supply Chain & Inventory Snapshot (2026-11-28)
            </div>
            <div className="text-xs text-slate-500">
              In-Stock Availability:{" "}
              <strong className="font-mono text-emerald-700">{kpis.inventory_availability}%</strong>{" "}
              • Current Stockout Rate:{" "}
              <strong className="font-mono text-amber-700">{kpis.stockout_rate}%</strong> across 24
              retail & digital fulfilment hubs.
            </div>
          </div>
        </div>
        <button
          type="button"
          onClick={() => askInCopilot("What are the biggest inventory availability risks?")}
          className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-amber-50 px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100 transition-colors"
        >
          <AlertTriangle className="h-3.5 w-3.5 text-amber-600" />
          <span>Inspect Inventory Risks in AI Copilot</span>
        </button>
      </div>

      {/* Primary Charts Row 1 */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Monthly Revenue & Orders Trajectory */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Monthly Recognized Revenue & Conversion Trend
              </h3>
              <p className="text-xs text-slate-500">
                Completed order revenue ($ USD) and digital conversion rate (%)
              </p>
            </div>
            <button
              type="button"
              onClick={() => askInCopilot("Compare month-on-month sales growth.")}
              className="text-xs font-semibold text-blue-600 hover:underline"
            >
              Inspect SQL →
            </button>
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart
                data={charts.monthly_trend}
                margin={{ top: 10, right: 20, left: 10, bottom: 15 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis dataKey="month" tick={{ fontSize: 11, fill: "#475569" }} />
                <YAxis
                  yAxisId="left"
                  tick={{ fontSize: 11, fill: "#475569" }}
                  tickFormatter={(v) => `$${(Number(v) / 1000).toFixed(0)}k`}
                />
                <YAxis
                  yAxisId="right"
                  orientation="right"
                  tick={{ fontSize: 11, fill: "#10B981" }}
                  tickFormatter={(v) => `${v}%`}
                />
                <Tooltip />
                <Legend wrapperStyle={{ fontSize: "12px" }} />
                <Line
                  yAxisId="left"
                  type="monotone"
                  dataKey="revenue"
                  name="Net Revenue ($)"
                  stroke="#2563EB"
                  strokeWidth={2.5}
                  dot={{ r: 3 }}
                />
                <Line
                  yAxisId="right"
                  type="monotone"
                  dataKey="conversion_rate"
                  name="Conversion Rate (%)"
                  stroke="#10B981"
                  strokeWidth={2}
                  dot={{ r: 3 }}
                />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Brand Revenue & AOV Benchmark */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Top Brand Portfolio Performance (Revenue & AOV)
              </h3>
              <p className="text-xs text-slate-500">
                Leading consumer brands ranked by recognized net revenue
              </p>
            </div>
            <button
              type="button"
              onClick={() => askInCopilot("Show average order value by brand.")}
              className="text-xs font-semibold text-blue-600 hover:underline"
            >
              Inspect SQL →
            </button>
          </div>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={charts.brand_performance}
                margin={{ top: 10, right: 20, left: 10, bottom: 25 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis
                  dataKey="brand_name"
                  tick={{ fontSize: 11, fill: "#475569" }}
                  angle={-15}
                  textAnchor="end"
                  interval={0}
                />
                <YAxis
                  tick={{ fontSize: 11, fill: "#475569" }}
                  tickFormatter={(v) => `$${(Number(v) / 1000).toFixed(0)}k`}
                />
                <Tooltip
                  formatter={(v: any, name: any) => [
                    formatMetricValue(Number(v), "USD"),
                    String(name),
                  ]}
                />
                <Legend wrapperStyle={{ fontSize: "12px" }} />
                <Bar
                  dataKey="revenue"
                  name="Recognized Revenue ($)"
                  fill="#2563EB"
                  radius={[4, 4, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      {/* Primary Charts Row 2 */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Category Return Rate vs Stockout Matrix */}
        <div className="lg:col-span-2 rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Merchandising Category Return Rate & Stockout Risk
              </h3>
              <p className="text-xs text-slate-500">
                Quality return percentage vs. point-in-time inventory stockout percentage
              </p>
            </div>
            <button
              type="button"
              onClick={() =>
                askInCopilot("Which product categories have the highest return rates?")
              }
              className="text-xs font-semibold text-blue-600 hover:underline"
            >
              Analyze Returns →
            </button>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart
                data={charts.category_matrix}
                margin={{ top: 10, right: 20, left: 10, bottom: 30 }}
              >
                <CartesianGrid strokeDasharray="3 3" stroke="#E2E8F0" />
                <XAxis
                  dataKey="category_name"
                  tick={{ fontSize: 10, fill: "#475569" }}
                  angle={-18}
                  textAnchor="end"
                  interval={0}
                />
                <YAxis tick={{ fontSize: 11, fill: "#475569" }} tickFormatter={(v) => `${v}%`} />
                <Tooltip formatter={(v: any) => `${v}%`} />
                <Legend wrapperStyle={{ fontSize: "12px" }} />
                <Bar
                  dataKey="return_rate"
                  name="Return Rate (%)"
                  fill="#F59E0B"
                  radius={[4, 4, 0, 0]}
                />
                <Bar
                  dataKey="stockout_rate"
                  name="Stockout Rate (%)"
                  fill="#EF4444"
                  radius={[4, 4, 0, 0]}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Regional Revenue Share */}
        <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-bold text-slate-900">Revenue Share by Region</h3>
              <p className="text-xs text-slate-500">Geographic distribution of completed sales</p>
            </div>
            <button
              type="button"
              onClick={() => askInCopilot("Show revenue and completed orders by region.")}
              className="text-xs font-semibold text-blue-600 hover:underline"
            >
              Details →
            </button>
          </div>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={charts.regional_split}
                  dataKey="revenue"
                  nameKey="region"
                  cx="50%"
                  cy="50%"
                  innerRadius={48}
                  outerRadius={78}
                  paddingAngle={2}
                >
                  {charts.regional_split.map((_: any, i: number) => (
                    <Cell key={i} fill={COLORS[i % COLORS.length]} />
                  ))}
                </Pie>
                <Tooltip formatter={(v: any) => formatMetricValue(Number(v), "USD")} />
                <Legend wrapperStyle={{ fontSize: "11px" }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
};
