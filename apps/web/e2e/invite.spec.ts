import { test, expect } from "@playwright/test";

import { API, platformToken } from "./helpers";

test("owner invite: approve → invite link → set password → logged-in dashboard", async ({
  page,
  request,
}) => {
  const token = await platformToken(request);
  const auth = { Authorization: `Bearer ${token}` };
  const stamp = Date.now();
  const ownerEmail = `owner-${stamp}@example.com`;

  const created = await request.post(`${API}/internal/platform/orgs`, {
    headers: auth,
    data: {
      org_name: `Invite Org ${stamp}`,
      org_slug: `invite-org-${stamp}`,
      owner_full_name: "Invited Owner",
      owner_email: ownerEmail,
    },
  });
  expect(created.status()).toBe(201);
  const orgId = (await created.json()).org.id;

  const approved = await request.post(`${API}/internal/platform/orgs/${orgId}/approve`, {
    headers: auth,
    data: { send_email: false },
  });
  expect(approved.status()).toBe(200);
  const inviteUrl: string = (await approved.json()).invite_url;
  expect(inviteUrl).toContain("/set-password?token=");

  // The whole point: the link must land on the set-password form (not /login)
  await page.goto(inviteUrl);
  await expect(page.getByRole("heading", { name: "Set your password" })).toBeVisible();
  await expect(page.getByLabel("Email")).toHaveValue(ownerEmail);

  await page.getByLabel("Choose a password").fill("owner-password-1");
  await page.getByLabel("Confirm password").fill("owner-password-1");
  await page.getByRole("button", { name: "Set password & sign in" }).click();
  await page.waitForURL("**/dashboard");

  // Single use: revisiting the link shows the used/expired state
  await page.goto(inviteUrl);
  await expect(page.getByText(/already been used or has expired/)).toBeVisible();
});
