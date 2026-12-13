import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Shield } from "lucide-react";
import { Button, Card, CardContent, Input, Label } from "@/components/ui/primitives";
import { api, getApiErrorMessage } from "@/services/api";
import { useToast } from "@/hooks/useToast";

export const PasswordResetPage: React.FC = () => {
  const { toast } = useToast();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [generatedToken, setGeneratedToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const requestReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await api.post("/auth/forgot-password", { email });
      if (res.data.local_reset_token) {
        setGeneratedToken(res.data.local_reset_token);
        setToken(res.data.local_reset_token);
      }
      toast({ title: "Reset token generated", description: res.data.message, variant: "success" });
    } catch (err) {
      setError(getApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  const confirmReset = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await api.post("/auth/reset-password", { token, new_password: newPassword });
      toast({ title: "Password updated", description: "Please sign in with your new password.", variant: "success" });
      navigate("/login");
    } catch (err) {
      setError(getApiErrorMessage(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-950 px-4 py-8">
      <div className="w-full max-w-md space-y-5">
        <div className="text-center text-white">
          <div className="w-10 h-10 rounded-lg bg-blue-600 flex items-center justify-center mx-auto mb-2">
            <Shield className="w-6 h-6" />
          </div>
          <h1 className="text-xl font-bold">Local Password Reset</h1>
          <p className="text-xs text-slate-400 mt-1">Generate and apply an expiring local reset token</p>
        </div>

        <Card className="border-slate-800 bg-slate-900 text-slate-100">
          <CardContent className="p-6 space-y-5">
            {error && <div className="rounded bg-red-950/70 border border-red-700 p-3 text-xs text-red-200">{error}</div>}

            <form onSubmit={requestReset} className="space-y-3">
              <Label className="text-slate-300">1. Account Email</Label>
              <div className="flex gap-2">
                <Input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="user@fraudlens.local"
                  className="bg-slate-950 border-slate-700 text-white"
                />
                <Button type="submit" disabled={loading}>Generate</Button>
              </div>
              {generatedToken && (
                <div className="text-xs bg-slate-950 border border-blue-800 rounded p-2.5 text-blue-300 break-all">
                  Local Dev Reset Token: <code>{generatedToken}</code>
                </div>
              )}
            </form>

            <form onSubmit={confirmReset} className="space-y-3 pt-4 border-t border-slate-800">
              <div>
                <Label className="text-slate-300">2. Reset Token</Label>
                <Input
                  required
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  className="bg-slate-950 border-slate-700 text-white"
                />
              </div>
              <div>
                <Label className="text-slate-300">New Password (min 8 characters)</Label>
                <Input
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="bg-slate-950 border-slate-700 text-white"
                />
              </div>
              <Button type="submit" className="w-full" disabled={loading}>
                Reset Password
              </Button>
            </form>

            <div className="text-center text-xs text-slate-400">
              <Link to="/login" className="text-blue-400 hover:underline">Back to Sign In</Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
};
