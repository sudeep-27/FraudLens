import React from "react";
import { Link } from "react-router-dom";
import { ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/primitives";

export const AccessDeniedPage: React.FC = () => (
  <div className="min-h-[70vh] flex flex-col items-center justify-center text-center px-4">
    <ShieldAlert className="w-12 h-12 text-red-600 mb-3" />
    <h1 className="text-2xl font-bold">Access Denied</h1>
    <p className="text-sm text-muted-foreground max-w-md mt-2">
      Your current role does not have permission to view this resource. Contact an administrator if you require access.
    </p>
    <Link to="/dashboard" className="mt-5">
      <Button>Return to Dashboard</Button>
    </Link>
  </div>
);
