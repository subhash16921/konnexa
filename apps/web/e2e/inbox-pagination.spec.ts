import { test, expect } from "@playwright/test";

import { API } from "./helpers";

// Story ID-32: inbox conversation list pages past the first 50 via "Load more".
test("inbox conversation list loads more past the first page", async ({ page, request }) => {
  const stamp = Date.now();
  const email = `inboxpg-${stamp}@example.com`;
  const password = "inboxpg-password-1";

  const reg = await request.post(`${API}/v1/auth/register`, {
    data: {
      org_name: `E2E InboxPg ${stamp}`,
      org_slug: `e2e-inboxpg-${stamp}`,
      full_name: "E2E InboxPg",
      email,
      password,
    },
  });
  expect(reg.status()).toBe(201);
  const { access_token } = await reg.json();
  const auth = { Authorization: `Bearer ${access_token}` };

  // 51 conversations (each needs a contact) → first page 50, one more behind
  // the cursor. Seed in parallel.
  const contacts = await Promise.all(
    Array.from({ length: 51 }, (_, i) =>
      request
        .post(`${API}/v1/contacts`, {
          headers: auth,
          data: { display_name: `Conv ${String(i).padStart(3, "0")}` },
        })
        .then(async (r) => {
          expect(r.status()).toBe(201);
          return (await r.json()).id as string;
        }),
    ),
  );
  const convs = await Promise.all(
    contacts.map((contactId) =>
      request.post(`${API}/v1/conversations`, {
        headers: auth,
        data: { contact_id: contactId, channel_type: "whatsapp" },
      }),
    ),
  );
  for (const r of convs) expect(r.status()).toBe(201);

  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/dashboard");

  await page.goto("/inbox");
  // Conversation rows are buttons whose accessible name starts with the
  // contact name; count is order-independent.
  const rows = page.getByRole("button", { name: /^Conv \d{3}/ });
  const loadMore = page.getByRole("button", { name: "Load more" });

  await expect(rows).toHaveCount(50);
  await expect(loadMore).toBeVisible();

  await loadMore.click();

  await expect(rows).toHaveCount(51);
  await expect(loadMore).toHaveCount(0);
});
