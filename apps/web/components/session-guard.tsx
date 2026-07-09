"use client";

import { useEffect } from "react";

/** Redirects to login when any same-origin /api/* call answers 401 mid-session.
 *
 * Page navigations are covered by the middleware (cookie gone) and by the
 * server-side apiFetch redirect; this guard covers the remaining gap — client
 * components fetching through the /api proxies from a long-lived tab after the
 * JWT has expired, which would otherwise fail silently. Mirrors the
 * platform-admin plane's paFetch 401 handling.
 */
export function SessionGuard() {
  useEffect(() => {
    const original = window.fetch;
    let redirected = false;

    window.fetch = async (...args: Parameters<typeof fetch>) => {
      const res = await original(...args);
      if (res.status === 401 && !redirected) {
        const input = args[0];
        const url =
          typeof input === "string" ? input : input instanceof URL ? input.pathname : input.url;
        if (url.startsWith("/api/")) {
          redirected = true;
          window.location.assign("/login?expired=1");
        }
      }
      return res;
    };

    return () => {
      window.fetch = original;
    };
  }, []);

  return null;
}
