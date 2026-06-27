# Enterprise Review 10 — Next.js frontend

Scope: `apps/web` — auth/session (`middleware.ts`, `app/api/login/route.ts`, the
`/api/*` BFF proxies), `next.config`, headers, SSR/caching. Graded against the
[Next.js security guides](https://nextjs.org/docs/app/guides/authentication) and
2026 Next.js security best practices.

---

## Current state

| Aspect | Current |
|---|---|
| Architecture | **BFF**: client → `/api/*` Next route → backend, attaching the JWT from an **httpOnly** cookie ✅ |
| Token cookie | `httpOnly: true` ✅, `sameSite: "strict"` ✅, `path:/`, `maxAge` 8 h — **no `secure` flag** |
| Route protection | `middleware.ts` redirects to `/login` if the `token` cookie is absent ✅ |
| Proxy auth | each `/api/*` route reads the cookie and 401s if missing ✅ (defense in depth) |
| Headers / CSP | **none** (`next.config` only sets `output: "standalone"`) |
| Rendering | mostly **client components** + `fetch` in `useEffect` via the proxies |
| Build | standalone output ✅ |

**Already strong:** the **BFF pattern is implemented correctly** — the JWT lives in an httpOnly cookie, is never exposed to client JS, and the server-side proxies attach it; `sameSite=strict`; middleware route-gating; React's default XSS escaping; small standalone image.

---

## Findings

### Security
1. **Auth cookie missing `secure`.** Without `secure: true` the session cookie can be sent over plain HTTP. In prod (HTTPS-only) it should be **`secure: true`**. **P1.**
2. **Next.js middleware-bypass CVE (CVE-2025-29927).** Attackers could skip middleware via an `x-middleware-subrequest` header — fixed in **15.2.3+**. Since middleware does the auth redirect, a vulnerable version weakens gating. **Mitigated** by the fact that every `/api/*` proxy + the backend independently validate the token (a bypass yields page shells, not data), but **verify/upgrade to ≥ 15.2.3**. **P1.**
3. **No security headers / CSP.** Add via `next.config` `headers()` or middleware: **HSTS**, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, **CSP** (nonce-based ideal), `Referrer-Policy`, `Permissions-Policy`. **P1.**
4. ✅ httpOnly + sameSite=strict + BFF — tokens aren't reachable by XSS.
5. **No token refresh/rotation** — 8 h fixed then re-login. **P2.**
6. Confirm no `dangerouslySetInnerHTML` with untrusted data (React escapes by default). **P2 (quick audit).**

> The real cross-tenant risk lives in the **backend** (`X-Organization-Id` bypass, review #9) — the frontend can't fix that; fix it server-side.

### Performance
1. **Heavily client-rendered** (`"use client"` + `useEffect` fetches). Moving initial data to **React Server Components / server-side fetch** would cut client JS and speed first paint for read pages (Inbox/Contacts/Calls). **P2.**
2. Standalone output ✅; consider `next/image` for any raster assets. **P2.**

### Reliability / Op-Ex
1. SSE `EventSource` auto-reconnects ✅.
2. **No web telemetry** — add App Insights/web-vitals client SDK for RUM (pairs with review #8). **P2.**
3. Add route-level **error boundaries** (`error.tsx`) for graceful failures. **P2.**

### Accessibility
- Some `aria-label`s present; run a focused **a11y audit** (labels, focus order, contrast) for enterprise/WCAG. **P2.**

---

## Prioritized actions

| # | Action | Pillar | Effort | Env |
|---|--------|--------|--------|-----|
| **P1** | Add **`secure: true`** to the auth cookie (prod) | Security | Low | all |
| **P1** | **Verify/upgrade Next.js ≥ 15.2.3** (CVE-2025-29927) | Security | Low | all |
| **P1** | **Security headers + CSP** (`next.config`/middleware) | Security | Low-Med | all |
| **P2** | RSC/server-side data for read pages; web telemetry (web-vitals); error boundaries; token refresh; a11y audit | Perf/Op-Ex | Med | all |

**Quickest wins:** `secure` cookie flag, confirm the Next.js patch version, and add security headers/CSP. The session architecture (BFF + httpOnly) is already the recommended design — gaps are transport/header hardening and (perf) more server rendering.

---

## Sources
- [Next.js authentication guide](https://nextjs.org/docs/app/guides/authentication) · [Data security](https://nextjs.org/docs/app/guides/data-security)
- [CVE-2025-29927 — middleware authorization bypass](https://nextjs.org/blog) (fixed 15.2.3)
- [Next.js security best practices 2026](https://www.authgear.com/post/nextjs-security-best-practices/)
