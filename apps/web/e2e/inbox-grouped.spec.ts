import { test, expect } from "@playwright/test";

import { API, platformToken } from "./helpers";

// NeoDove-pattern inbox: one row per CUSTOMER, channel threads folded into a
// single timeline; the composer's channel toggle picks (or opens) the thread.
test("inbox groups a customer's channel threads into one row with a merged timeline", async ({
  page,
  request,
}) => {
  const stamp = Date.now();
  const email = `inboxgrp-${stamp}@example.com`;
  const password = "inboxgrp-password-1";

  const reg = await request.post(`${API}/v1/auth/register`, {
    data: {
      org_name: `E2E InboxGrp ${stamp}`,
      org_slug: `e2e-inboxgrp-${stamp}`,
      full_name: "E2E InboxGrp",
      email,
      password,
    },
  });
  expect(reg.status()).toBe(201);
  const { access_token } = await reg.json();
  const auth = { Authorization: `Bearer ${access_token}` };

  // Self-serve trial grants WhatsApp but not SMS — grant it via platform
  // admin (as staff do for paying orgs) so both channels are sendable.
  const orgMe = await request.get(`${API}/v1/organizations/me`, { headers: auth });
  expect(orgMe.status()).toBe(200);
  const orgId = (await orgMe.json()).id as string;
  const staff = await platformToken(request);
  const grant = await request.patch(`${API}/internal/platform/orgs/${orgId}/entitlements`, {
    headers: { Authorization: `Bearer ${staff}` },
    data: { changes: { "sms:outbound": true, "sms:inbound": true } },
  });
  expect(grant.status()).toBe(200);

  // Customer A: WhatsApp thread + SMS thread, one message on each channel.
  // Customer B: WhatsApp only — proves grouping doesn't merge across contacts.
  async function makeContact(name: string) {
    const r = await request.post(`${API}/v1/contacts`, {
      headers: auth,
      data: { display_name: name },
    });
    expect(r.status()).toBe(201);
    return (await r.json()).id as string;
  }
  async function makeConversation(contactId: string, channel: string) {
    const r = await request.post(`${API}/v1/conversations`, {
      headers: auth,
      data: { contact_id: contactId, channel_type: channel },
    });
    expect([200, 201]).toContain(r.status());
    return (await r.json()).id as string;
  }
  async function makeMessage(conversationId: string, body: string) {
    const r = await request.post(`${API}/v1/conversations/messages`, {
      headers: auth,
      data: { conversation_id: conversationId, body, direction: "outbound" },
    });
    expect(r.status()).toBe(201);
  }

  const susheel = await makeContact("Susheel Grouped");
  const waConv = await makeConversation(susheel, "whatsapp");
  const smsConv = await makeConversation(susheel, "sms");
  await makeMessage(waConv, "hello on whatsapp");
  await makeMessage(smsConv, "hello on sms");

  const solo = await makeContact("Solo Whatsapp");
  await makeConversation(solo, "whatsapp");

  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL("**/dashboard");
  await page.goto("/inbox");

  // ONE row for the two-channel customer, showing both channel badges.
  const susheelRow = page.getByRole("button", { name: "Susheel Grouped", exact: true });
  await expect(susheelRow).toHaveCount(1);
  await expect(susheelRow.getByText("whatsapp", { exact: true })).toBeVisible();
  await expect(susheelRow.getByText("sms", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Solo Whatsapp", exact: true })).toHaveCount(1);

  // Merged timeline: messages from BOTH threads in one view.
  await susheelRow.click();
  await expect(page.getByText("hello on whatsapp")).toBeVisible();
  await expect(page.getByText("hello on sms")).toBeVisible();

  // Channel view tabs isolate one channel; "All" restores the merged view.
  const viewTabs = page.getByRole("group", { name: "Filter timeline by channel" });
  await viewTabs.getByText("sms", { exact: true }).click();
  await expect(page.getByText("hello on sms")).toBeVisible();
  await expect(page.getByText("hello on whatsapp")).toBeHidden();
  await viewTabs.getByText("All", { exact: true }).click();
  await expect(page.getByText("hello on whatsapp")).toBeVisible();

  // Channel toggle routes the reply to the right thread.
  await page.getByRole("group", { name: "Send via channel" }).getByText("SMS").click();
  await page.getByLabel("Message body").fill("reply via sms toggle");
  await page.getByRole("button", { name: "Send message" }).click();
  // The composer clears only after the POST succeeds — getByText alone
  // matches the DRAFT still sitting in the textarea (Playwright text engine
  // matches input values), which let every assertion below race the
  // in-flight send. This was the whole identity of the "known flake".
  await expect(page.getByLabel("Message body")).toHaveValue("");
  await expect(page.getByText("reply via sms toggle")).toBeVisible();

  const smsMsgs = await request
    .get(`${API}/v1/conversations/${smsConv}/messages`, { headers: auth })
    .then((r) => r.json());
  expect(smsMsgs.map((m: { body: string }) => m.body)).toContain("reply via sms toggle");

  // Sending on a channel with no thread yet find-or-opens one — and the
  // customer still has exactly one row afterwards.
  await page.getByRole("button", { name: "Solo Whatsapp", exact: true }).click();
  await page.getByRole("group", { name: "Send via channel" }).getByText("SMS").click();
  await page.getByLabel("Message body").fill("first sms to solo");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByLabel("Message body")).toHaveValue(""); // send landed
  await expect(page.getByText("first sms to solo")).toBeVisible();
  await expect(page.getByRole("button", { name: "Solo Whatsapp", exact: true })).toHaveCount(1);

  const soloConvs = await request
    .get(`${API}/v1/conversations?limit=50`, { headers: auth })
    .then((r) => r.json());
  const soloSms = soloConvs.filter(
    (c: { contact_id: string; channel_type: string }) =>
      c.contact_id === solo && c.channel_type === "sms",
  );
  expect(soloSms).toHaveLength(1);
});
