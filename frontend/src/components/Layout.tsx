import React from "react";
import { NavLink, Outlet } from "react-router-dom";
import {
  BarChart3,
  Bot,
  Database,
  FileSpreadsheet,
  History,
  Lock,
  ShieldCheck,
  Sliders,
  Sparkles,
} from "lucide-react";

export interface RoleContextType {
  userRole: string;
  setUserRole: (role: string) => void;
}

export const ROLES = [
  { id: "executive", label: "Executive Leadership (Full Access)" },
  { id: "bi_analyst", label: "Senior BI Analyst (Full Access)" },
  { id: "marketing_manager", label: "Marketing Manager (Scoped)" },
  { id: "supply_chain_ops", label: "Supply Chain Planner (Scoped)" },
  { id: "restricted_viewer", label: "Restricted Viewer (Catalog Only)" },
];

interface LayoutProps {
  userRole: string;
  setUserRole: (r: string) => void;
}

export const Layout: React.FC<LayoutProps> = ({ userRole, setUserRole }) => {
  const navItems = [
    { to: "/", label: "Executive Overview", icon: BarChart3, end: true },
    { to: "/analyst", label: "AI Business Analyst", icon: Bot },
    { to: "/explorer", label: "Data Explorer & MCP", icon: Database },
    { to: "/history", label: "Query History", icon: History },
    { to: "/reports", label: "Reports & Exports", icon: FileSpreadsheet },
    { to: "/admin", label: "Admin & Evaluation", icon: Sliders },
  ];

  return (
    <div className="min-h-screen flex bg-slate-50 text-slate-900">
      {/* Dark Navy Enterprise Sidebar */}
      <aside className="w-64 bg-navy-900 text-slate-200 flex flex-col justify-between shrink-0 border-r border-slate-800">
        <div>
          {/* Brand Logo Header */}
          <div className="px-5 py-5 border-b border-slate-800/80 flex items-center gap-3">
            <div className="h-9 w-9 rounded-lg bg-blue-600 flex items-center justify-center text-white shadow-md shadow-blue-600/30">
              <Sparkles className="h-5 w-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold text-base tracking-tight text-white">DataPilot AI</span>
                <span className="rounded bg-blue-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-blue-300 border border-blue-400/30">
                  MCP BI
                </span>
              </div>
              <p className="text-[11px] text-slate-400">Natural Language Business Analyst</p>
            </div>
          </div>

          {/* Synthetic Demo Dataset Disclosure Banner in Sidebar */}
          <div className="mx-3 mt-4 rounded-lg bg-amber-500/10 border border-amber-400/30 p-2.5">
            <div className="flex items-center gap-1.5 text-amber-300 text-xs font-semibold">
              <Database className="h-3.5 w-3.5 shrink-0" />
              <span>DEMO DATASET (SEED 42)</span>
            </div>
            <p className="text-[11px] text-amber-200/80 mt-1 leading-relaxed">
              100% synthetic retail data warehouse (10K customers, 50K orders, 100K items, 13
              tables).
            </p>
          </div>

          {/* Navigation Links */}
          <nav className="mt-5 px-3 space-y-1" aria-label="Main Navigation">
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) =>
                    `flex items-center gap-3 rounded-lg px-3.5 py-2.5 text-sm font-medium transition-all ${
                      isActive
                        ? "bg-blue-600 text-white shadow-sm"
                        : "text-slate-300 hover:bg-slate-800/80 hover:text-white"
                    }`
                  }
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{item.label}</span>
                </NavLink>
              );
            })}
          </nav>
        </div>

        {/* Bottom Security & Read-Only Connection Status */}
        <div className="p-4 border-t border-slate-800/80 space-y-2.5 bg-slate-950/40">
          <div className="flex items-center gap-2 text-xs text-emerald-400 font-medium">
            <ShieldCheck className="h-4 w-4 shrink-0" />
            <span>SQLGlot AST Guard Active</span>
          </div>
          <div className="flex items-center gap-2 text-[11px] text-slate-400">
            <Lock className="h-3.5 w-3.5 shrink-0 text-blue-400" />
            <span>DB Role: datapilot_readonly</span>
          </div>
          <div className="text-[10px] text-slate-500">LangGraph 12-Node NL2SQL • Python MCP v2</div>
        </div>
      </aside>

      {/* Main Content Workspace */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Enterprise Governance Bar */}
        <header className="h-14 bg-white border-b border-slate-200 px-6 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-3">
            <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 border border-amber-300 px-3 py-1 text-xs font-semibold text-amber-800">
              <span className="h-2 w-2 rounded-full bg-amber-500" />
              Demo Dataset • Deterministic Semantic NL2SQL Mode
            </span>
            <span className="hidden md:inline-flex items-center gap-1.5 rounded-full bg-emerald-50 border border-emerald-200 px-3 py-1 text-xs font-medium text-emerald-700">
              <ShieldCheck className="h-3.5 w-3.5" />
              Read-Only PostgreSQL 16 Enforced (5s Timeout • 500 Row Cap)
            </span>
          </div>

          {/* Active RBAC Role Switcher */}
          <div className="flex items-center gap-2">
            <label htmlFor="global-role-selector" className="text-xs font-medium text-slate-500">
              Active RBAC Role:
            </label>
            <select
              id="global-role-selector"
              value={userRole}
              onChange={(e) => setUserRole(e.target.value)}
              className="rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-semibold text-slate-800 focus:border-blue-600 focus:outline-none"
            >
              {ROLES.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.label}
                </option>
              ))}
            </select>
          </div>
        </header>

        {/* Page Outlet */}
        <main className="flex-1 overflow-y-auto p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
};
