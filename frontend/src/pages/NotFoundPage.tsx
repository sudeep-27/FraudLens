import React from "react";
import { Link } from "react-router-dom";
import { FileQuestion } from "lucide-react";
import { Button } from "@/components/ui/primitives";

export const NotFoundPage: React.FC = () => (
  <div className="min-h-[70vh] flex flex-col items-center justify-center text-center px-4">
    <FileQuestion className="w-12 h-12 text-muted-foreground mb-3" />
    <h1 className="text-2xl font-bold">404 — Page Not Found</h1>
    <p className="text-sm text-muted-foreground max-w-md mt-2">
      The requested FraudLens page or resource could not be located.
    </p>
    <Link to="/dashboard" className="mt-5">
      <Button>Go to Dashboard</Button>
    </Link>
  </div>
);
