import { test, expect } from "@playwright/test";

const API = "http://127.0.0.1:8000";

test("login: wrong password rejected, correct password lands on dashboard", async ({
  page,
  request,
}) => {
  const stamp = Date.now();
  const email = `agent-${stamp}@example.com`;
  const password = "correct-password-1";

  const r = await request.post(`${API}/v1/auth/register`, {
    data: {
      org_name: `E2E Org ${stamp}`,
      org_slug: `e2e-org-${stamp}`,
      full_name: "E2E Agent",
      email,
      password,
    },
  });
  expect(r.status()).toBe(201);

  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill("wrong-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Invalid credentials")).toBeVisible();

  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/dashboard");

  // Header user menu proves an authenticated shell rendered for the right user
  await page.getByRole("button", { name: "Account menu" }).click();
  await expect(page.getByText(email)).toBeVisible();
});

test("unauthenticated visit to an app page redirects to login", async ({ page }) => {
  await page.goto("/dashboard");
  await page.waitForURL("**/login");
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
});
