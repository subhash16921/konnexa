import { test, expect } from "@playwright/test";

import { API, platformToken } from "./helpers";

// Story 1.6 state A: an org with no voice service gets a muted subscription
// explanation — never a token fetch, never a red error.
test("voice-less org sees subscription state in the softphone, no token fetch", async ({
  page,
  request,
}) => {
  const stamp = Date.now();
  const email = `voiceless-${stamp}@example.com`;
  const password = "voiceless-password-1";

  const reg = await request.post(`${API}/v1/auth/register`, {
    data: {
      org_name: `E2E Voiceless ${stamp}`,
      org_slug: `e2e-voiceless-${stamp}`,
      full_name: "E2E Voiceless",
      email,
      password,
    },
  });
  expect(reg.status()).toBe(201);
  const { access_token } = await reg.json();

  const me = await request.get(`${API}/v1/organizations/me`, {
    headers: { Authorization: `Bearer ${access_token}` },
  });
  expect(me.status()).toBe(200);
  const orgId = (await me.json()).id as string;

  // Persist the agent as "available" BEFORE the gate exists: fresh users default
  // to offline, and an offline agent never fetches a token anyway — without this
  // the zero-token-requests assertion below would pass vacuously.
  const avail = await request.patch(`${API}/v1/voice/availability`, {
    headers: { Authorization: `Bearer ${access_token}` },
    data: { status: "available" },
  });
  expect(avail.status()).toBe(200);

  // Trial orgs hold voice:outbound as their only voice service — revoking it
  // leaves the org genuinely voice-less. Done before login so the app reads
  // the final entitlements map on first load.
  const admin = await platformToken(request);
  const patch = await request.patch(`${API}/internal/platform/orgs/${orgId}/entitlements`, {
    headers: { Authorization: `Bearer ${admin}` },
    data: { changes: { "voice:outbound": false } },
  });
  expect(patch.status()).toBe(200);

  // State A must never even ask for a voice token.
  const tokenRequests: string[] = [];
  page.on("request", (r) => {
    if (r.url().includes("/api/voice/token")) tokenRequests.push(r.url());
  });

  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/dashboard");

  await page.getByRole("button", { name: "Expand softphone" }).click();
  await expect(
    page.getByText("Voice calling isn't part of your subscription — contact Konnexa"),
  ).toBeVisible();
  // Muted state: no dial pad, no availability toggle, no error tone.
  await expect(page.getByPlaceholder("+1 (555) 000-0000")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "available", exact: true })).toHaveCount(0);
  await expect(page.getByText("Error", { exact: true })).toHaveCount(0);
  expect(tokenRequests).toHaveLength(0);
});
