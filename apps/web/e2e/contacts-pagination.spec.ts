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
  // on page 2 and must only appear after Load more. Seed in parallel to keep the
  // spec fast and independent of per-request latency.
  const results = await Promise.all(
    Array.from({ length: 51 }, (_, i) =>
      request.post(`${API}/v1/contacts`, {
        headers: { Authorization: `Bearer ${access_token}` },
        data: { display_name: `Contact ${String(i).padStart(3, "0")}` },
      }),
    ),
  );
  for (const r of results) expect(r.status()).toBe(201);

  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/dashboard");

  await page.goto("/contacts");
  // Count rows by their accessible name ("Contact NNN") — order-independent, so
  // it holds regardless of how same-timestamp inserts tie-break.
  const rows = page.getByRole("button", { name: /^Contact \d{3}$/ });
  const loadMore = page.getByRole("button", { name: "Load more" });

  await expect(rows).toHaveCount(50); // first page caps at 50
  await expect(loadMore).toBeVisible();

  await loadMore.click();

  await expect(rows).toHaveCount(51); // 51st appended
  await expect(loadMore).toHaveCount(0); // no further page

});
