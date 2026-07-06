import { test, expect } from "@playwright/test";

test("forgot password: reachable from login, always reports success", async ({ page }) => {
  await page.goto("/login");
  await page.getByRole("link", { name: "Forgot password?" }).click();
  await page.waitForURL("**/forgot-password");

  // Deliberately an address that may not exist — the page must respond
  // identically either way (no user enumeration).
  await page.getByLabel("Email").fill("whoever@example.com");
  await page.getByRole("button", { name: "Send reset link" }).click();
  await expect(page.getByText(/a reset\s+link is on its way/)).toBeVisible();

  await page.getByRole("link", { name: "Back to sign in" }).click();
  await page.waitForURL("**/login");
});
