import React, { useState } from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bell,
  Briefcase,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Cpu,
  CreditCard,
  FileSpreadsheet,
  FileText,
  FlaskConical,
  GitFork,
  History,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Menu,
  Moon,
  PlusCircle,
  Settings,
  Shield,
  ShieldAlert,
  Sliders,
  Sun,
  User as UserIcon,
  Users,
  Wallet,
} from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { useTheme } from "@/hooks/useTheme";
import { api } from "@/services/api";
import { cn, formatDateTime, formatLabel } from "@/utils/format";
import type { UserRole } from "@/types";

interface NavItem {
  label: string;
  to: string;
  icon: React.ReactNode;
  roles: UserRole[];
}

const NAV_ITEMS: NavItem[] = [
  { label: "Dashboard", to: "/dashboard", icon: <LayoutDashboard className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager", "customer"] },
  { label: "Live Monitor", to: "/monitor", icon: <Activity className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager"] },
  { label: "Transactions", to: "/transactions", icon: <CreditCard className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager"] },
  { label: "My Transactions", to: "/my-transactions", icon: <CreditCard className="w-4 h-4" />, roles: ["customer"] },
  { label: "New Transaction", to: "/transactions/new", icon: <PlusCircle className="w-4 h-4" />, roles: ["admin", "customer"] },
  { label: "Fraud Alerts", to: "/alerts", icon: <ShieldAlert className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager"] },
  { label: "Investigations", to: "/investigations", icon: <Briefcase className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager"] },
  { label: "Approvals", to: "/approvals", icon: <CheckCircle2 className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager"] },
  { label: "Relationship Graph", to: "/graph", icon: <GitFork className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager"] },
  { label: "Customers", to: "/customers", icon: <Users className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager"] },
  { label: "Accounts", to: "/accounts", icon: <Wallet className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager", "customer"] },
  { label: "Report Fraud", to: "/report-fraud", icon: <AlertTriangle className="w-4 h-4" />, roles: ["customer"] },
  { label: "Fraud Rules", to: "/rules", icon: <Sliders className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager"] },
  { label: "Watchlists", to: "/watchlists", icon: <ListChecks className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager"] },
  { label: "Analytics", to: "/analytics", icon: <BarChart3 className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager"] },
  { label: "Reports", to: "/reports", icon: <FileText className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager"] },
  { label: "CSV Import", to: "/imports", icon: <FileSpreadsheet className="w-4 h-4" />, roles: ["admin", "fraud_manager"] },
  { label: "Simulator", to: "/simulator", icon: <Cpu className="w-4 h-4" />, roles: ["admin", "fraud_manager"] },
  { label: "Rule Evaluation", to: "/evaluations", icon: <FlaskConical className="w-4 h-4" />, roles: ["admin", "fraud_analyst", "fraud_manager"] },
  { label: "User Management", to: "/users", icon: <Shield className="w-4 h-4" />, roles: ["admin"] },
  { label: "Audit Logs", to: "/audit-logs", icon: <History className="w-4 h-4" />, roles: ["admin", "fraud_manager"] },
  { label: "System Settings", to: "/settings", icon: <Settings className="w-4 h-4" />, roles: ["admin"] },
];

export const AppLayout: React.FC = () => {
  const { user, logout } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const location = useLocation();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);

  const { data: notifData } = useQuery({
    queryKey: ["notifications-bell"],
    queryFn: async () => (await api.get("/notifications?page_size=6")).data,
    refetchInterval: 15000,
    enabled: !!user,
  });

  const visibleNav = NAV_ITEMS.filter((item) => user && item.roles.includes(user.role));
  const pathSegments = location.pathname.split("/").filter(Boolean);

  const markRead = async (id: string) => {
    await api.patch(`/notifications/${id}/read`);
    qc.invalidateQueries({ queryKey: ["notifications-bell"] });
  };

  return (
    <div className="min-h-screen flex bg-background text-foreground">
      {/* Sidebar */}
      <aside
        className={cn(
          "no-print fixed inset-y-0 left-0 z-40 flex flex-col bg-slate-950 text-slate-100 border-r border-slate-800 transition-all duration-200 lg:static",
          collapsed ? "w-16" : "w-64",
          mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        )}
      >
        <div className="h-14 flex items-center justify-between px-4 border-b border-slate-800">
          <Link to="/dashboard" className="flex items-center gap-2.5 overflow-hidden">
            <div className="w-8 h-8 rounded-md bg-blue-600 flex items-center justify-center shrink-0">
              <Shield className="w-5 h-5 text-white" />
            </div>
            {!collapsed && (
              <div className="leading-tight">
                <span className="font-bold text-sm tracking-wide block text-white">FraudLens</span>
                <span className="text-[10px] text-slate-400 block">Risk & Investigation</span>
              </div>
            )}
          </Link>
          <button
            onClick={() => setCollapsed(!collapsed)}
            className="hidden lg:flex p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-white"
            aria-label="Toggle sidebar"
          >
            {collapsed ? <ChevronRight className="w-4 h-4" /> : <ChevronLeft className="w-4 h-4" />}
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto py-3 px-2 space-y-0.5">
          {visibleNav.map((item) => {
            const active =
              location.pathname === item.to ||
              (item.to !== "/dashboard" && item.to !== "/transactions" && location.pathname.startsWith(item.to));
            return (
              <Link
                key={item.to}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className={cn(
                  "flex items-center gap-3 px-3 py-2 rounded-md text-sm font-medium transition-colors",
                  active
                    ? "bg-blue-600/20 text-blue-400 border-l-2 border-blue-500"
                    : "text-slate-300 hover:bg-slate-900 hover:text-white"
                )}
                title={collapsed ? item.label : undefined}
              >
                <span className="shrink-0">{item.icon}</span>
                {!collapsed && <span className="truncate">{item.label}</span>}
              </Link>
            );
          })}
        </nav>

        {!collapsed && user && (
          <div className="p-3 border-t border-slate-800 text-xs text-slate-400">
            <div className="font-medium text-slate-200 truncate">{user.full_name}</div>
            <div className="text-[11px] text-blue-400">{formatLabel(user.role)}</div>
          </div>
        )}
      </aside>

      {mobileOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/50 lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="no-print h-14 border-b border-border bg-card px-4 lg:px-6 flex items-center justify-between gap-4 sticky top-0 z-20">
          <div className="flex items-center gap-3 min-w-0">
            <button
              onClick={() => setMobileOpen(!mobileOpen)}
              className="lg:hidden p-1.5 rounded-md border border-border hover:bg-accent"
              aria-label="Open menu"
            >
              <Menu className="w-4 h-4" />
            </button>
            <div className="flex items-center gap-1.5 text-xs text-muted-foreground truncate">
              <Link to="/dashboard" className="hover:text-foreground font-medium">
                FraudLens
              </Link>
              {pathSegments.map((seg, idx) => (
                <React.Fragment key={idx}>
                  <span>/</span>
                  <span className="capitalize text-foreground font-medium truncate max-w-[140px]">
                    {seg.replace(/-/g, " ")}
                  </span>
                </React.Fragment>
              ))}
            </div>
          </div>

          <div className="flex items-center gap-2 relative">
            <button
              onClick={toggleTheme}
              className="p-2 rounded-md border border-border hover:bg-accent text-muted-foreground hover:text-foreground"
              aria-label="Toggle theme"
              title="Toggle light/dark theme"
            >
              {theme === "dark" ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>

            {/* Notifications Bell */}
            <div className="relative">
              <button
                onClick={() => {
                  setNotifOpen(!notifOpen);
                  setProfileOpen(false);
                }}
                className="p-2 rounded-md border border-border hover:bg-accent relative"
                aria-label="Notifications"
              >
                <Bell className="w-4 h-4" />
                {(notifData?.unread_count || 0) > 0 && (
                  <span className="absolute -top-1 -right-1 bg-red-600 text-white text-[10px] font-bold rounded-full min-w-[18px] h-[18px] flex items-center justify-center px-1">
                    {notifData.unread_count}
                  </span>
                )}
              </button>
              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 rounded-lg border border-border bg-card shadow-xl z-50">
                  <div className="flex items-center justify-between px-4 py-2.5 border-b border-border">
                    <span className="text-xs font-semibold">Notifications</span>
                    <Link
                      to="/notifications"
                      onClick={() => setNotifOpen(false)}
                      className="text-xs text-blue-600 hover:underline"
                    >
                      View all
                    </Link>
                  </div>
                  <div className="max-h-72 overflow-y-auto divide-y divide-border">
                    {(notifData?.items || []).length === 0 ? (
                      <div className="p-4 text-xs text-muted-foreground text-center">No notifications</div>
                    ) : (
                      (notifData?.items || []).map((n: any) => (
                        <div
                          key={n.id}
                          onClick={() => markRead(n.id)}
                          className={cn("p-3 text-xs cursor-pointer hover:bg-accent/60", !n.is_read && "bg-blue-50/40 dark:bg-blue-950/20")}
                        >
                          <div className="font-semibold flex items-center justify-between gap-2">
                            <span className="truncate">{n.title}</span>
                            {!n.is_read && <span className="w-2 h-2 rounded-full bg-blue-600 shrink-0" />}
                          </div>
                          <p className="text-muted-foreground mt-0.5 line-clamp-2">{n.message}</p>
                          <span className="text-[10px] text-muted-foreground mt-1 block">{formatDateTime(n.created_at)}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* Profile Dropdown */}
            <div className="relative">
              <button
                onClick={() => {
                  setProfileOpen(!profileOpen);
                  setNotifOpen(false);
                }}
                className="flex items-center gap-2 rounded-md border border-border px-2.5 py-1.5 hover:bg-accent text-xs font-medium"
              >
                <UserIcon className="w-4 h-4 text-blue-600" />
                <span className="hidden sm:inline max-w-[130px] truncate">{user?.full_name}</span>
              </button>
              {profileOpen && (
                <div className="absolute right-0 mt-2 w-52 rounded-lg border border-border bg-card shadow-xl z-50 py-1 text-sm">
                  <div className="px-3 py-2 border-b border-border">
                    <div className="font-semibold text-xs truncate">{user?.full_name}</div>
                    <div className="text-[11px] text-muted-foreground truncate">{user?.email}</div>
                  </div>
                  <Link
                    to="/profile"
                    onClick={() => setProfileOpen(false)}
                    className="flex items-center gap-2 px-3 py-2 text-xs hover:bg-accent"
                  >
                    <UserIcon className="w-3.5 h-3.5" /> Profile & Security
                  </Link>
                  <Link
                    to="/notifications"
                    onClick={() => setProfileOpen(false)}
                    className="flex items-center gap-2 px-3 py-2 text-xs hover:bg-accent"
                  >
                    <Bell className="w-3.5 h-3.5" /> Notifications
                  </Link>
                  <button
                    onClick={async () => {
                      setProfileOpen(false);
                      await logout();
                      navigate("/login");
                    }}
                    className="w-full flex items-center gap-2 px-3 py-2 text-xs text-red-600 hover:bg-red-50 dark:hover:bg-red-950/30"
                  >
                    <LogOut className="w-3.5 h-3.5" /> Sign Out
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="flex-1 p-4 lg:p-6 max-w-[1600px] w-full mx-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
};
