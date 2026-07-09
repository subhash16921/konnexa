import { test, expect } from "@playwright/test";

import { API } from "./helpers";

// Story ID-31: contacts list pages past the first 50 via "Load more" (keyset
// cursor). Without it, an org with >50 contacts silently sees only the first page.
test("contacts list loads more past the first page", async ({ page, request }) => {
  const stamp = Date.now();
  const email = `paging-${stamp}@example.com`;
  const password = "paging-password-1";

  const reg = await request.post(`${API}/v1/auth/register`, {
    data: {
      org_name: `E2E Paging ${stamp}`,
      org_slug: `e2e-paging-${stamp}`,
      full_name: "E2E Paging",
      email,
      password,
    },
  });
  expect(reg.status()).toBe(201);
  const { access_token } = await reg.json();

  // 51 contacts → first page is 50, so a 51st ("Contact 000", the oldest) sits
  // on page 2 and must only appear after Load more. Seed via API for speed.
  for (let i = 0; i < 51; i++) {
    const r = await request.post(`${API}/v1/contacts`, {
      headers: { Authorization: `Bearer ${access_token}` },
      data: { display_name: `Contact ${String(i).padStart(3, "0")}` },
    });
    expect(r.status()).toBe(201);
  }

  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/dashboard");

  await page.goto("/contacts");
  const loadMore = page.getByRole("button", { name: "Load more" });
  await expect(loadMore).toBeVisible();
  // The oldest contact is on page 2 — not rendered yet.
  await expect(page.getByRole("button", { name: "Contact 000", exact: true })).toHaveCount(0);

  await loadMore.click();

  await expect(page.getByRole("button", { name: "Contact 000", exact: true })).toBeVisible();
  await expect(loadMore).toHaveCount(0); // 51 shown, no further page
});
