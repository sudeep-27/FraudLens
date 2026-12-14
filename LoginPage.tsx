import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Lock, Mail, Shield } from "lucide-react";
import { Button, Card, CardContent, Input, Label } from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { getApiErrorMessage } from "@/services/api";

const schema = z.object({
  email: z.string().email("Enter a valid email address"),
  password: z.string().min(1, "Password is required"),
});

type FormValues = z.infer<typeof schema>;

export const LoginPage: React.FC = () => {
  const { login } = useAuth();
  const { toast } = useToast();
  const navigate = useNavigate();
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const onSubmit = async (values: FormValues) => {
    setServerError(null);
    try {
      const user = await login(values.email, values.password);
      toast({ title: `Welcome back, ${user.full_name}`, variant: "success" });
      navigate("/dashboard");
    } catch (err) {
      setServerError(getApiErrorMessage(err));
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-950 px-4 py-8">
      <div className="w-full max-w-md space-y-6">
        <div className="text-center text-white">
          <div className="w-12 h-12 rounded-xl bg-blue-600 flex items-center justify-center mx-auto mb-3 shadow-lg">
            <Shield className="w-7 h-7" />
          </div>
          <h1 className="text-2xl font-bold tracking-tight">FraudLens</h1>
          <p className="text-xs text-slate-400 mt-1">
            Explainable Transaction Fraud Detection & Investigation Platform
          </p>
        </div>

        <Card className="border-slate-800 bg-slate-900 text-slate-100">
          <CardContent className="p-6 space-y-4">
            <div>
              <h2 className="text-lg font-semibold">Sign in to your account</h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Role-based secure access for Administrators, Analysts, Managers, and Customers
              </p>
            </div>

            {serverError && (
              <div className="rounded-md border border-red-700 bg-red-950/60 p-3 text-xs text-red-200">
                {serverError}
              </div>
            )}

            <form onSubmit={handleSubmit(onSubmit)} className="space-y-4">
              <div>
                <Label htmlFor="email" className="text-slate-300">Email Address</Label>
                <div className="relative">
                  <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                  <Input
                    id="email"
                    type="email"
                    placeholder="name@fraudlens.local"
                    className="pl-9 bg-slate-950 border-slate-700 text-white"
                    {...register("email")}
                  />
                </div>
                {errors.email && <p className="text-xs text-red-400 mt-1">{errors.email.message}</p>}
              </div>

              <div>
                <div className="flex items-center justify-between mb-1.5">
                  <Label htmlFor="password" className="text-slate-300 mb-0">Password</Label>
                  <Link to="/reset-password" className="text-xs text-blue-400 hover:underline">
                    Forgot password?
                  </Link>
                </div>
                <div className="relative">
                  <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
                  <Input
                    id="password"
                    type="password"
                    placeholder="••••••••"
                    className="pl-9 bg-slate-950 border-slate-700 text-white"
                    {...register("password")}
                  />
                </div>
                {errors.password && <p className="text-xs text-red-400 mt-1">{errors.password.message}</p>}
              </div>

              <Button type="submit" className="w-full" disabled={isSubmitting}>
                {isSubmitting ? "Signing in..." : "Sign In"}
              </Button>
            </form>

            <div className="pt-3 border-t border-slate-800 text-center text-xs text-slate-400">
              New banking customer?{" "}
              <Link to="/register" className="text-blue-400 hover:underline font-medium">
                Create Customer Account
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
};
