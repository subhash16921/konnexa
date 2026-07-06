import { test, expect } from "@playwright/test";

import { ADMIN, API, platformToken } from "./helpers";

test("platform login → dashboard KPIs → orgs list search", async ({ page, request }) => {
  await platformToken(request); // ensures the admin account exists

  await page.goto("/platform-admin/login");
  await page.getByLabel("Email").fill(ADMIN.email);
  await page.getByLabel("Password").fill(ADMIN.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/platform-admin/orgs");

  // Dashboard KPIs
  await page.goto("/platform-admin");
  await expect(page.getByText("Pending approvals")).toBeVisible();
  await expect(page.getByText("Provisioning failures")).toBeVisible();
  await expect(page.getByText("Active staff")).toBeVisible();
});

test("staff invite link → set password → signed into portal", async ({ page, request }) => {
  const token = await platformToken(request);
  const stamp = Date.now();
  const email = `staff-${stamp}@example.com`;

  const created = await request.post(`${API}/internal/platform/users`, {
    headers: { Authorization: `Bearer ${token}` },
    data: { email, full_name: "E2E Staff", platform_role: "sales", send_email: false },
  });
  expect(created.status()).toBe(201);
  const inviteUrl: string = (await created.json()).invite_url;
  expect(inviteUrl).toContain("/platform-admin/set-password?token=");

  // The public set-password page must render (not bounce to login)
  await page.goto(inviteUrl);
  await expect(page.getByRole("heading", { name: "Set your password" })).toBeVisible();
  await expect(page.getByLabel("Email")).toHaveValue(email);

  await page.getByLabel("Choose a password").fill("staff-password-12");
  await page.getByLabel("Confirm password").fill("staff-password-12");
  await page.getByRole("button", { name: "Set password & sign in" }).click();
  await page.waitForURL("**/platform-admin/orgs");

  // Single use
  await page.goto(inviteUrl);
  await expect(page.getByText(/already been used or has expired/)).toBeVisible();
});

test("org detail page shows owner, status, and audit trail", async ({ page, request }) => {
  const token = await platformToken(request);
  const auth = { Authorization: `Bearer ${token}` };
  const stamp = Date.now();

  const created = await request.post(`${API}/internal/platform/orgs`, {
    headers: auth,
    data: {
      org_name: `Detail Org ${stamp}`,
      org_slug: `detail-org-${stamp}`,
      owner_full_name: "Detail Owner",
      owner_email: `owner-detail-${stamp}@example.com`,
    },
  });
  expect(created.status()).toBe(201);
  const orgId = (await created.json()).org.id;
  await request.post(`${API}/internal/platform/orgs/${orgId}/approve`, {
    headers: auth,
    data: { send_email: false },
  });

  // Sign in via UI, then open the detail page
  await page.goto("/platform-admin/login");
  await page.getByLabel("Email").fill(ADMIN.email);
  await page.getByLabel("Password").fill(ADMIN.password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/platform-admin/orgs");

  await page.goto(`/platform-admin/orgs/${orgId}`);
  await expect(page.getByRole("heading", { name: `Detail Org ${stamp}` })).toBeVisible();
  await expect(page.getByText(`owner-detail-${stamp}@example.com`).first()).toBeVisible();
  await expect(page.getByText("Awaiting set-password")).toBeVisible();
  // Audit trail records the approval
  await expect(page.getByText("approve_org")).toBeVisible();
});
