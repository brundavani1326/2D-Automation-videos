import React, { Component, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  LayoutDashboard,
  PenTool,
  Clapperboard,
  Users,
  Image as ImageIcon,
  Mic,
  Cpu,
  Film,
  ShieldCheck,
  PanelLeftClose,
  PanelLeftOpen,
  Menu,
  X,
  Plus,
  Sparkles,
} from "lucide-react";
import { storytoonApi } from "../api/client";

interface NavItem {
  to: string;
  label: string;
  icon: React.ComponentType<{ className?: string }>;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard },
  { to: "/create", label: "Create Cartoon", icon: PenTool },
  { to: "/storyboard", label: "Storyboard", icon: Clapperboard },
  { to: "/characters", label: "Characters", icon: Users },
  { to: "/backgrounds", label: "Backgrounds", icon: ImageIcon },
  { to: "/voices", label: "Voice Studio", icon: Mic },
  { to: "/generation", label: "Generation Studio", icon: Cpu },
  { to: "/videos", label: "My Videos", icon: Film },
  { to: "/approvals", label: "Asset Approval", icon: ShieldCheck },
];

interface BoundaryState {
  error: Error | null;
}

class StudioErrorBoundary extends Component<
  { children: React.ReactNode; resetKey: string },
  BoundaryState
> {
  state: BoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): BoundaryState {
    return { error };
  }

  componentDidUpdate(prevProps: { resetKey: string }) {
    if (prevProps.resetKey !== this.props.resetKey && this.state.error) {
      this.setState({ error: null });
    }
  }

  render() {
    if (this.state.error) {
      return (
        <div
          role="alert"
          className="rounded-2xl border border-[#EF4444]/40 bg-[#171725] p-6 text-sm text-[#F8FAFC]"
        >
          <h2 className="font-bold text-[#EF4444]">Unexpected Studio View Error</h2>
          <p className="mt-2 text-xs text-[#94A3B8]">{this.state.error.message}</p>
        </div>
      );
    }
    return this.props.children;
  }
}

export function StudioLayout() {
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const navigate = useNavigate();
  const location = useLocation();

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: storytoonApi.getHealth,
    refetchInterval: 15000,
    retry: 1,
  });

  const health = healthQuery.data;

  const renderLinks = (isMobile = false) =>
    NAV_ITEMS.map((item) => {
      const Icon = item.icon;
      return (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.to === "/"}
          onClick={() => {
            if (isMobile) setMobileOpen(false);
          }}
          className={({ isActive }) =>
            `group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors ${
              isActive
                ? "bg-[#8B5CF6]/20 text-[#F8FAFC] ring-1 ring-[#8B5CF6]/50"
                : "text-[#94A3B8] hover:bg-[#202032] hover:text-[#F8FAFC]"
            }`
          }
          title={collapsed && !isMobile ? item.label : undefined}
        >
          <Icon className="h-5 w-5 shrink-0 text-current" />
          {(!collapsed || isMobile) && (
            <span className="truncate">{item.label}</span>
          )}
        </NavLink>
      );
    });

  return (
    <div className="flex min-h-screen bg-[#0D0D17] text-[#F8FAFC]">
      {/* Desktop collapsible sidebar */}
      <aside
        className={`hidden shrink-0 flex-col border-r border-[#2B2B42] bg-[#171725] transition-all duration-200 lg:flex ${
          collapsed ? "w-20" : "w-64"
        }`}
      >
        <div className="flex h-16 items-center justify-between border-b border-[#2B2B42] px-4">
          <div className="flex items-center gap-2.5 overflow-hidden">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-[#8B5CF6] to-[#22D3EE] text-[#0D0D17]">
              <Sparkles className="h-5 w-5" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <p className="truncate text-sm font-bold tracking-tight text-[#F8FAFC]">
                  StoryToon
                </p>
                <p className="truncate text-[11px] text-[#94A3B8]">
                  AI Cartoon Studio
                </p>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={() => setCollapsed((v) => !v)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="rounded-lg p-1.5 text-[#94A3B8] hover:bg-[#202032] hover:text-[#F8FAFC]"
          >
            {collapsed ? (
              <PanelLeftOpen className="h-4 w-4" />
            ) : (
              <PanelLeftClose className="h-4 w-4" />
            )}
          </button>
        </div>

        <nav
          aria-label="Primary navigation"
          className="studio-scrollbar flex-1 space-y-1 overflow-y-auto p-3"
        >
          {renderLinks(false)}
        </nav>

        <div className="border-t border-[#2B2B42] p-3">
          <div className="rounded-xl bg-[#202032] p-3 text-xs">
            <div className="flex items-center gap-2">
              <span
                className={`h-2.5 w-2.5 rounded-full ${
                  health?.ok ? "bg-[#22C55E]" : "bg-[#EF4444]"
                }`}
              />
              {!collapsed && (
                <span className="font-medium text-[#F8FAFC]">
                  {health?.ok ? "Backend Online" : "Backend Offline"}
                </span>
              )}
            </div>
            {!collapsed && health ? (
              <p className="mt-1 text-[11px] text-[#94A3B8]">
                Worker: {health.worker_running ? "Active" : "Stopped"} • DB:{" "}
                {health.database_integrity}
              </p>
            ) : null}
          </div>
        </div>
      </aside>

      {/* Mobile drawer sidebar */}
      {mobileOpen ? (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-black/60 backdrop-blur-sm"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-50 flex w-72 max-w-[85vw] flex-col border-r border-[#2B2B42] bg-[#171725]">
            <div className="flex h-16 items-center justify-between border-b border-[#2B2B42] px-4">
              <div className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-[#8B5CF6] to-[#22D3EE] text-[#0D0D17]">
                  <Sparkles className="h-5 w-5" />
                </div>
                <span className="text-sm font-bold text-[#F8FAFC]">
                  StoryToon AI
                </span>
              </div>
              <button
                type="button"
                onClick={() => setMobileOpen(false)}
                aria-label="Close navigation menu"
                className="rounded-lg p-1.5 text-[#94A3B8] hover:bg-[#202032]"
              >
                <X className="h-5 w-5" />
              </button>
            </div>
            <nav className="flex-1 space-y-1 overflow-y-auto p-3">
              {renderLinks(true)}
            </nav>
          </aside>
        </div>
      ) : null}

      {/* Main content area */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-[#2B2B42] bg-[#0D0D17]/90 px-4 backdrop-blur-md sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              aria-label="Open navigation menu"
              className="rounded-lg border border-[#2B2B42] bg-[#171725] p-2 text-[#F8FAFC] lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="hidden items-center gap-2 text-xs text-[#94A3B8] sm:flex">
              <span className="rounded-md bg-[#171725] px-2 py-1 font-mono text-[#22D3EE]">
                127.0.0.1:8000
              </span>
              <span>•</span>
              <span>Panchatantra Automation Studio</span>
            </div>
          </div>

          <div className="flex items-center gap-3">
            {health?.active_job_id ? (
              <button
                type="button"
                onClick={() => navigate("/generation")}
                className="hidden items-center gap-2 rounded-full border border-[#22D3EE]/40 bg-[#22D3EE]/10 px-3 py-1 text-xs font-medium text-[#22D3EE] sm:inline-flex"
              >
                <span className="h-2 w-2 animate-ping rounded-full bg-[#22D3EE]" />
                Job Active
              </button>
            ) : null}
            <button
              type="button"
              onClick={() => navigate("/create")}
              className="inline-flex items-center gap-2 rounded-xl bg-[#8B5CF6] px-3.5 py-2 text-xs font-semibold text-white shadow-glow transition hover:bg-[#7C3AED] sm:text-sm"
            >
              <Plus className="h-4 w-4" />
              <span>Create New Cartoon</span>
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 sm:px-6 lg:px-8">
          <StudioErrorBoundary resetKey={location.pathname + location.search}>
            <Outlet />
          </StudioErrorBoundary>
        </main>
      </div>
    </div>
  );
}
