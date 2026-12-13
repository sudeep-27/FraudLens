import React, { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { Shield } from "lucide-react";
import { Button, Card, CardContent, Input, Label } from "@/components/ui/primitives";
import { useAuth } from "@/hooks/useAuth";
import { useToast } from "@/hooks/useToast";
import { getApiErrorMessage } from "@/services/api";

const schema = z.object({
  full_name: z.string().min(2, "Full name must be at least 2 characters"),
  email: z.string().email("Enter a valid email address"),
  phone: z.string().min(6, "Enter a valid phone number"),
  city: z.string().min(2, "City is required"),
  country: z.string().min(2, "Country is required"),
  password: z.string().min(8, "Password must be at least 8 characters"),
});

type FormValues = z.infer<typeof schema>;

export const RegisterPage: React.FC = () => {
  const { register: registerCustomer } = useAuth();
  const { toast } = useToast();
  const navigate = useNavigate();
  const [serverError, setServerError] = useState<string | null>(null);

  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: { country: "India" },
  });

  const onSubmit = async (values: FormValues) => {
    setServerError(null);
    try {
      await registerCustomer(values);
      toast({
        title: "Customer account created",
        description: "You can now sign in and open a synthetic account.",
        variant: "success",
      });
      navigate("/login");
    } catch (err) {
      setServerError(getApiErrorMessage(err));
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-950 px-4 py-8">
      <div className="w-full max-w-lg space-y-5">
        <div className="text-center text-white">
          <div className="w-10 h-10 rounded-lg bg-blue-600 flex items-center justify-center mx-auto mb-2">
            <Shield className="w-6 h-6" />
          </div>
          <h1 className="text-xl font-bold">Create Customer Account</h1>
          <p className="text-xs text-slate-400 mt-1">Public registration creates simulated customer accounts only</p>
        </div>

        <Card className="border-slate-800 bg-slate-900 text-slate-100">
          <CardContent className="p-6">
            {serverError && (
              <div className="mb-4 rounded-md border border-red-700 bg-red-950/60 p-3 text-xs text-red-200">
                {serverError}
              </div>
            )}
            <form onSubmit={handleSubmit(onSubmit)} className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="sm:col-span-2">
                <Label className="text-slate-300">Full Name</Label>
                <Input className="bg-slate-950 border-slate-700 text-white" {...register("full_name")} />
                {errors.full_name && <p className="text-xs text-red-400 mt-1">{errors.full_name.message}</p>}
              </div>
              <div>
                <Label className="text-slate-300">Email</Label>
                <Input type="email" className="bg-slate-950 border-slate-700 text-white" {...register("email")} />
                {errors.email && <p className="text-xs text-red-400 mt-1">{errors.email.message}</p>}
              </div>
              <div>
                <Label className="text-slate-300">Phone</Label>
                <Input className="bg-slate-950 border-slate-700 text-white" placeholder="+91-9800000000" {...register("phone")} />
                {errors.phone && <p className="text-xs text-red-400 mt-1">{errors.phone.message}</p>}
              </div>
              <div>
                <Label className="text-slate-300">City</Label>
                <Input className="bg-slate-950 border-slate-700 text-white" placeholder="Mumbai" {...register("city")} />
                {errors.city && <p className="text-xs text-red-400 mt-1">{errors.city.message}</p>}
              </div>
              <div>
                <Label className="text-slate-300">Country</Label>
                <Input className="bg-slate-950 border-slate-700 text-white" {...register("country")} />
                {errors.country && <p className="text-xs text-red-400 mt-1">{errors.country.message}</p>}
              </div>
              <div className="sm:col-span-2">
                <Label className="text-slate-300">Password (min 8 chars)</Label>
                <Input type="password" className="bg-slate-950 border-slate-700 text-white" {...register("password")} />
                {errors.password && <p className="text-xs text-red-400 mt-1">{errors.password.message}</p>}
              </div>
              <div className="sm:col-span-2">
                <Button type="submit" className="w-full" disabled={isSubmitting}>
                  {isSubmitting ? "Creating Account..." : "Register"}
                </Button>
              </div>
            </form>
            <div className="mt-4 text-center text-xs text-slate-400">
              Already registered?{" "}
              <Link to="/login" className="text-blue-400 hover:underline">
                Back to Sign In
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
};
