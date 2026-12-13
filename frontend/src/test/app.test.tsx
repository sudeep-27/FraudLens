import React from "react";
import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { LoginPage } from "@/pages/LoginPage";
import { RegisterPage } from "@/pages/RegisterPage";
import { AccessDeniedPage } from "@/pages/AccessDeniedPage";
import { RiskBadge, StatusBadge, ErrorState } from "@/components/ui/primitives";
import { ToastProvider } from "@/hooks/useToast";
import { ThemeProvider } from "@/hooks/useTheme";

const mockLogin = vi.fn();
const mockRegister = vi.fn();

vi.mock("@/hooks/useAuth", () => ({
  useAuth: () => ({
    user: null,
    loading: false,
    login: mockLogin,
    register: mockRegister,
    logout: vi.fn(),
    refreshUser: vi.fn(),
  }),
  AuthProvider: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

function renderWithProviders(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <ThemeProvider>
        <ToastProvider>
          <MemoryRouter>{ui}</MemoryRouter>
        </ToastProvider>
      </ThemeProvider>
    </QueryClientProvider>
  );
}

describe("FraudLens Frontend Component & Form Tests", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders Login form and validates email/password", async () => {
    renderWithProviders(<LoginPage />);
    expect(screen.getByText(/Sign in to your account/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));
    await waitFor(() => {
      expect(screen.getByText(/Enter a valid email address/i)).toBeInTheDocument();
      expect(screen.getByText(/Password is required/i)).toBeInTheDocument();
    });
  });

  it("submits valid Login credentials", async () => {
    mockLogin.mockResolvedValueOnce({ full_name: "Admin", role: "admin" });
    renderWithProviders(<LoginPage />);

    fireEvent.change(screen.getByLabelText(/Email Address/i), { target: { value: "admin@fraudlens.local" } });
    fireEvent.change(screen.getByLabelText(/Password/i), { target: { value: "Secret123!" } });
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));

    await waitFor(() => {
      expect(mockLogin).toHaveBeenCalledWith("admin@fraudlens.local", "Secret123!");
    });
  });

  it("renders Registration form and validates password length", async () => {
    renderWithProviders(<RegisterPage />);
    expect(screen.getByText(/Create Customer Account/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Register/i }));
    await waitFor(() => {
      expect(screen.getByText(/Full name must be at least 2 characters/i)).toBeInTheDocument();
    });
  });

  it("displays accessible textual risk labels alongside colours", () => {
    render(
      <div>
        <RiskBadge level="critical" score={87} />
        <RiskBadge level="low" score={12} />
        <StatusBadge status="on_hold" />
      </div>
    );
    expect(screen.getByText(/Critical Risk/i)).toBeInTheDocument();
    expect(screen.getByText(/Low Risk/i)).toBeInTheDocument();
    expect(screen.getByText(/On Hold/i)).toBeInTheDocument();
  });

  it("renders Access Denied and ErrorState retry action", () => {
    const onRetry = vi.fn();
    renderWithProviders(
      <div>
        <AccessDeniedPage />
        <ErrorState message="Network timeout" onRetry={onRetry} />
      </div>
    );
    expect(screen.getByText(/Access Denied/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Retry/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});
