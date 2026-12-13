import { test, expect } from "@playwright/test";
import fs from "fs";
import path from "path";
import { fileURLToPath } from "url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

function loadDevCreds(): Record<string, { email: string; password: string }> {
  const credPath = path.resolve(__dirname, "../../../data/dev_credentials.txt");
  const text = fs.readFileSync(credPath, "utf-8");
  const map: Record<string, { email: string; password: string }> = {};
  for (const line of text.split("\n")) {
    const m = line.match(/^(\w+)\s*\|\s*Email:\s*(\S+)\s*\|\s*Password:\s*(\S+)/);
    if (m) {
      map[m[1].toLowerCase()] = { email: m[2], password: m[3] };
    }
  }
  return map;
}

test("Full end-to-end FraudLens workflow: customer -> analyst -> manager -> persistence", async ({ page }) => {
  const creds = loadDevCreds();

  // 1. Register a brand-new customer
  const uniqueEmail = `pw.${Date.now()}@test.local`;
  await page.goto("/register");
  await page.locator('input[name="full_name"]').fill("Playwright Customer");
  await page.locator('input[name="email"]').fill(uniqueEmail);
  await page.locator('input[name="phone"]').fill("+91-9876543219");
  await page.locator('input[name="city"]').fill("Mumbai");
  await page.locator('input[name="password"]').fill("Password123!");
  await page.getByRole("button", { name: "Register" }).click();
  await expect(page).toHaveURL(/\/login/);

  // 2. Customer signs in
  await page.locator("#email").fill(uniqueEmail);
  await page.locator("#password").fill("Password123!");
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByText("My Banking Overview")).toBeVisible();

  // 3. Customer opens a synthetic account
  await page.goto("/accounts");
  await page.getByRole("button", { name: /Open Synthetic Account/i }).click();
  await page.locator('input[type="number"]').first().fill("95000");
  await page.getByRole("button", { name: "Create Account" }).click();
  await expect(page.getByText(/FL-/).first()).toBeVisible();

  // 4. Customer submits a high-risk suspicious transaction (₹75,000 from London)
  await page.goto("/transactions/new");
  await page.locator('input[name="amount"]').fill("75000");
  await page.locator('select[name="merchant_category"]').selectOption("gambling");
  await page.locator('input[name="location_city"]').fill("London");
  await page.locator('input[name="location_country"]').fill("United Kingdom");
  await page.locator('input[name="device_identifier"]').fill("DEV-PW-UNKNOWN");
  await page.getByRole("button", { name: "Submit Transaction" }).click();
  await expect(page.getByText(/Evaluation Outcome/i)).toBeVisible();
  const alertLine = await page.getByText(/Alert Created:/i).textContent();
  const alertCodeMatch = alertLine?.match(/ALT-\d{4}-\d+/);
  expect(alertCodeMatch).toBeTruthy();
  const createdAlertCode = alertCodeMatch![0];

  // 5. Sign out and sign in as Fraud Analyst
  await page.getByRole("button", { name: /Playwright Customer/i }).click();
  await page.getByRole("button", { name: /Sign Out/i }).click();
  await expect(page).toHaveURL(/\/login/);

  await page.locator("#email").fill(creds.fraud_analyst.email);
  await page.locator("#password").fill(creds.fraud_analyst.password);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByText("Fraud Analyst Workbench")).toBeVisible();

  // 6. Search exact newly created alert, open it, open investigation & recommend block
  await page.goto("/alerts");
  await expect(page.getByText("Fraud Alert Queue")).toBeVisible();
  await page.getByPlaceholder("Search alert code...").fill(createdAlertCode);
  await expect(page.getByText(createdAlertCode)).toBeVisible();
  await page.getByRole("button", { name: /Inspect/i }).first().click();
  await expect(page.getByText("Explainable Fraud Evidence")).toBeVisible();
  await page.getByRole("button", { name: /Open Investigation Case/i }).click();
  await expect(page.getByText("Findings & Recommended Action")).toBeVisible();

  await page.locator("textarea").first().fill("Playwright analyst verified suspicious London gambling transfer.");
  await page.getByRole("button", { name: /Submit Recommendation/i }).click();
  await expect(page.getByText(/Approval Requests/i)).toBeVisible();

  // 7. Sign out and sign in as Fraud Manager to approve
  await page.getByRole("button", { name: /Priya Nair/i }).click();
  await page.getByRole("button", { name: /Sign Out/i }).click();
  await expect(page).toHaveURL(/\/login/);

  await page.locator("#email").fill(creds.fraud_manager.email);
  await page.locator("#password").fill(creds.fraud_manager.password);
  await page.getByRole("button", { name: "Sign In" }).click();
  await expect(page.getByText("Fraud Manager Operations Overview")).toBeVisible();

  await page.goto("/approvals");
  await page.getByRole("button", { name: "Approve" }).first().click();
  await page.getByPlaceholder(/State rationale/i).fill("Manager approved permanent block in Playwright E2E");
  await page.getByRole("button", { name: /Confirm approved/i }).click();

  // 8. Reload page to verify persistence and check Reports page
  await page.reload();
  await expect(page.getByText("Human Approval Governance")).toBeVisible();
  await page.goto("/reports");
  await expect(page.getByText("Reports & Document Generation")).toBeVisible();
});
