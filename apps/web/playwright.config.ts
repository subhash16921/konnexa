import { defineConfig, devices } from "@playwright/test";

// Smoke suite for the money flows: login, owner invite → set password,
// forgot password. Boots the real API (isolated konnexa_e2e database) and
// the Next.js dev server; specs live in ./e2e.
export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false, // small suite; serial keeps server logs readable
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  timeout: 60_000,
  use: {
    baseURL: "http://127.0.0.1:3000",
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "bash e2e/start-api.sh",
      url: "http://127.0.0.1:8000/healthz",
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
      stdout: "pipe",
      stderr: "pipe",
    },
    {
      // Production build — the dev server's lazy compile + slow hydration
      // makes clicks race hydration (native form submits, flaky tests).
      command: "npm run build && npm run start",
      url: "http://127.0.0.1:3000/login",
      reuseExistingServer: !process.env.CI,
      timeout: 300_000,
      env: {
        API_BASE_URL: "http://127.0.0.1:8000",
        NEXT_PUBLIC_API_URL: "http://127.0.0.1:8000",
      },
    },
  ],
});
