import React from "react";
import { useAuth } from "@/hooks/useAuth";
import { AdminDashboard } from "@/pages/AdminDashboard";
import { AnalystDashboard } from "@/pages/AnalystDashboard";
import { CustomerDashboard } from "@/pages/CustomerDashboard";
import { ManagerDashboard } from "@/pages/ManagerDashboard";

export const DashboardRouter: React.FC = () => {
  const { user } = useAuth();
  if (!user) return null;
  if (user.role === "admin") return <AdminDashboard />;
  if (user.role === "fraud_analyst") return <AnalystDashboard />;
  if (user.role === "fraud_manager") return <ManagerDashboard />;
  return <CustomerDashboard />;
};
