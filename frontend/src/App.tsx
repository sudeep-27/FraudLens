import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { AuthProvider, useAuth } from "@/hooks/useAuth";
import { ThemeProvider } from "@/hooks/useTheme";
import { ToastProvider } from "@/hooks/useToast";
import { AppLayout } from "@/layouts/AppLayout";
import { AccessDeniedPage } from "@/pages/AccessDeniedPage";
import { AccountsPage } from "@/pages/AccountsPage";
import { AlertDetailPage } from "@/pages/AlertDetailPage";
import { AnalyticsPage } from "@/pages/AnalyticsPage";
import { ApprovalsPage } from "@/pages/ApprovalsPage";
import { AuditLogsPage } from "@/pages/AuditLogsPage";
import { CreateTransactionPage } from "@/pages/CreateTransactionPage";
import { CustomerFraudReportPage } from "@/pages/CustomerFraudReportPage";
import { CustomersPage } from "@/pages/CustomersPage";
import { CustomerTransactionsPage } from "@/pages/CustomerTransactionsPage";
import { DashboardRouter } from "@/pages/DashboardRouter";
import { DatasetImportPage } from "@/pages/DatasetImportPage";
import { EvaluationPage } from "@/pages/EvaluationPage";
import { FraudAlertsPage } from "@/pages/FraudAlertsPage";
import { FraudRulesPage } from "@/pages/FraudRulesPage";
import { InvestigationsListPage } from "@/pages/InvestigationsListPage";
import { InvestigationWorkspacePage } from "@/pages/InvestigationWorkspacePage";
import { LiveMonitorPage } from "@/pages/LiveMonitorPage";
import { LoginPage } from "@/pages/LoginPage";
import { NotFoundPage } from "@/pages/NotFoundPage";
import { NotificationsPage } from "@/pages/NotificationsPage";
import { PasswordResetPage } from "@/pages/PasswordResetPage";
import { ProfilePage } from "@/pages/ProfilePage";
import { RegisterPage } from "@/pages/RegisterPage";
import { RelationshipGraphPage } from "@/pages/RelationshipGraphPage";
import { ReportsPage } from "@/pages/ReportsPage";
import { RuleConfigPage } from "@/pages/RuleConfigPage";
import { SimulatorPage } from "@/pages/SimulatorPage";
import { SystemSettingsPage } from "@/pages/SystemSettingsPage";
import { TransactionDetailPage } from "@/pages/TransactionDetailPage";
import { TransactionsListPage } from "@/pages/TransactionsListPage";
import { UserManagementPage } from "@/pages/UserManagementPage";
import { WatchlistsPage } from "@/pages/WatchlistsPage";
import type { UserRole } from "@/types";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: { retry: 1, refetchOnWindowFocus: false },
  },
});

const ProtectedRoute: React.FC<{ roles?: UserRole[]; children: React.ReactNode }> = ({ roles, children }) => {
  const { user, loading } = useAuth();
  if (loading) {
    return <div className="min-h-screen flex items-center justify-center text-sm text-muted-foreground">Loading FraudLens...</div>;
  }
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role)) return <Navigate to="/access-denied" replace />;
  return <>{children}</>;
};

export const App: React.FC = () => (
  <QueryClientProvider client={queryClient}>
    <ThemeProvider>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route path="/reset-password" element={<PasswordResetPage />} />

              <Route
                path="/"
                element={
                  <ProtectedRoute>
                    <AppLayout />
                  </ProtectedRoute>
                }
              >
                <Route index element={<Navigate to="/dashboard" replace />} />
                <Route path="dashboard" element={<DashboardRouter />} />
                <Route path="profile" element={<ProfilePage />} />
                <Route path="notifications" element={<NotificationsPage />} />
                <Route path="accounts" element={<AccountsPage />} />
                <Route path="transactions/:transactionId" element={<TransactionDetailPage />} />

                <Route
                  path="transactions/new"
                  element={<ProtectedRoute roles={["admin", "customer"]}><CreateTransactionPage /></ProtectedRoute>}
                />
                <Route
                  path="my-transactions"
                  element={<ProtectedRoute roles={["customer"]}><CustomerTransactionsPage /></ProtectedRoute>}
                />
                <Route
                  path="report-fraud"
                  element={<ProtectedRoute roles={["customer"]}><CustomerFraudReportPage /></ProtectedRoute>}
                />

                <Route
                  path="transactions"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><TransactionsListPage /></ProtectedRoute>}
                />
                <Route
                  path="monitor"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><LiveMonitorPage /></ProtectedRoute>}
                />
                <Route
                  path="alerts"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><FraudAlertsPage /></ProtectedRoute>}
                />
                <Route
                  path="alerts/:alertId"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><AlertDetailPage /></ProtectedRoute>}
                />
                <Route
                  path="investigations"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><InvestigationsListPage /></ProtectedRoute>}
                />
                <Route
                  path="investigations/:caseId"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><InvestigationWorkspacePage /></ProtectedRoute>}
                />
                <Route
                  path="graph"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><RelationshipGraphPage /></ProtectedRoute>}
                />
                <Route
                  path="approvals"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><ApprovalsPage /></ProtectedRoute>}
                />
                <Route
                  path="customers"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><CustomersPage /></ProtectedRoute>}
                />
                <Route
                  path="rules"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><FraudRulesPage /></ProtectedRoute>}
                />
                <Route
                  path="rules/:ruleId"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><RuleConfigPage /></ProtectedRoute>}
                />
                <Route
                  path="watchlists"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><WatchlistsPage /></ProtectedRoute>}
                />
                <Route
                  path="analytics"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><AnalyticsPage /></ProtectedRoute>}
                />
                <Route
                  path="reports"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><ReportsPage /></ProtectedRoute>}
                />
                <Route
                  path="evaluations"
                  element={<ProtectedRoute roles={["admin", "fraud_analyst", "fraud_manager"]}><EvaluationPage /></ProtectedRoute>}
                />
                <Route
                  path="imports"
                  element={<ProtectedRoute roles={["admin", "fraud_manager"]}><DatasetImportPage /></ProtectedRoute>}
                />
                <Route
                  path="simulator"
                  element={<ProtectedRoute roles={["admin", "fraud_manager"]}><SimulatorPage /></ProtectedRoute>}
                />
                <Route
                  path="audit-logs"
                  element={<ProtectedRoute roles={["admin", "fraud_manager"]}><AuditLogsPage /></ProtectedRoute>}
                />
                <Route
                  path="users"
                  element={<ProtectedRoute roles={["admin"]}><UserManagementPage /></ProtectedRoute>}
                />
                <Route
                  path="settings"
                  element={<ProtectedRoute roles={["admin"]}><SystemSettingsPage /></ProtectedRoute>}
                />

                <Route path="access-denied" element={<AccessDeniedPage />} />
                <Route path="*" element={<NotFoundPage />} />
              </Route>
            </Routes>
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </ThemeProvider>
  </QueryClientProvider>
);

export default App;
