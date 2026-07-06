import { expect, type APIRequestContext } from "@playwright/test";

export const API = "http://127.0.0.1:8000";
export const INTERNAL_KEY = "e2e-internal-key";
export const ADMIN = { email: "e2e-admin@example.com", password: "e2e-admin-password" };

/** Bootstrap (one-shot per database) then log in as the e2e platform admin. */
export async function platformToken(request: APIRequestContext): Promise<string> {
  await request.post(`${API}/internal/platform/bootstrap`, {
    headers: { "X-Internal-Key": INTERNAL_KEY },
    data: { email: ADMIN.email, full_name: "E2E Admin", password: ADMIN.password },
  });
  const login = await request.post(`${API}/internal/platform/login`, {
    data: { email: ADMIN.email, password: ADMIN.password },
  });
  expect(login.status()).toBe(200);
  return (await login.json()).access_token;
}
