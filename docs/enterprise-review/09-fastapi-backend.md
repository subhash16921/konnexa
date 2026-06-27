# Enterprise Review 09 — FastAPI backend

Scope: `apps/api` — app wiring (`app/main.py`), auth (`app/api/deps.py`,
`app/core/security.py`), config, validation, rate limiting, error handling, CORS.
Graded against FastAPI/OWASP API security and WAF Security/Op-Ex.

> These overlap the **Phase-1 app-security items** in `docs/securityReview.md`
> (deferred by the user) — but several are real vulnerabilities, not just
> hardening, so they're called out as P0 here.

---

## Current state

| Aspect | Current |
|---|---|
| Framework | FastAPI, clean routes/services/models/schemas; Pydantic v2 ✅; SQLAlchemy 2.0 ✅ |
| Errors | structured RFC-7807-style handlers ✅ |
| Correlation | `X-Request-ID` middleware ✅ |
| Auth | JWT **HS256**, **bcrypt** password hashing ✅, 8 h expiry |
| **JWT secret** | **defaults to `change-me-in-production-use-a-long-random-string`** |
| **Org resolution** | `get_organization_id` reads the JWT `org_id` **— or falls back to an `X-Organization-Id` header** |
| Webhooks | `TWILIO_VALIDATE_WEBHOOKS` defaults **false** (signature check off) |
| Rate limiting | SlowAPI with **`default_limits=[]`**; only 2 dialler routes limited — **auth endpoints unlimited** |
| Security headers | **none** (no HSTS / nosniff / frame-options / CSP) |
| CORS | origins from config ✅; `allow_credentials=True`, `methods=["*"]`, `headers=["*"]` |

**Already good:** clean architecture, Pydantic validation, bcrypt, structured errors, correlation id, config-driven (non-wildcard) CORS origins.

---

## Findings

### Security — two real vulnerabilities (P0)
1. **`X-Organization-Id` is a cross-tenant auth bypass.** `get_organization_id` falls back to the **`X-Organization-Id` header when no Bearer token is present** — so an **unauthenticated** caller can act as **any organization** by setting that header on the many routes that depend on it (contacts, conversations, calls, …). This is a **multi-tenant data-isolation breach**. It exists for tests but must be **hard-disabled outside test/local** (gate on `settings.environment`). **P0 — most severe finding in the review.**
2. **JWT secret defaults to a public placeholder.** If `JWT_SECRET_KEY` isn't overridden, tokens are **forgeable by anyone** (the default string is in the repo). It's likely **not set in DEV today** → forgeable tokens now. **Action:** generate a strong secret, store in Key Vault, inject in every env; optionally **fail startup** in non-local if it's still the default. **P0.**

### Security — hardening (P1)
3. **No security headers.** Add a middleware: **HSTS**, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, **CSP**, `Referrer-Policy`, `Permissions-Policy`.
4. **Auth endpoints aren't rate-limited.** `login` / `register` / `accept-invite` are open to **brute force / credential stuffing / enumeration**. Add per-route SlowAPI limits (e.g. 5–10/min/IP). (`default_limits=[]` means no global protection either.)
5. **Webhook signature validation off.** `TWILIO_VALIDATE_WEBHOOKS=false` → anyone can POST **forged** Twilio webhooks to `/v1/webhooks/*` and inject messages/calls/status. **Enable in prod** (and verify the signature uses the correct per-subaccount auth token).

### Security — refinements (P2)
6. **CORS:** tighten `methods`/`headers` from `["*"]` to the needed set; ensure origins are **HTTPS-only** in prod (config already drives this).
7. **JWT:** HS256 is fine for one service; add **`iss`/`aud`** claims; consider short-lived access + refresh, and a revocation story. Password policy is min-8 — consider strength/breach checks.

### Operational Excellence / Reliability
1. ✅ Correlation id — but it isn't tied into App Insights (which isn't initialized; review #8). **Link request-id → telemetry.**
2. `/healthz` is liveness-only; add a **readiness** check that verifies DB + Redis reachability. **P2.**
3. Structured errors are good; ensure they don't leak internals (the 422 echoes validator text — minor).

### Performance
- Most routes are **sync** (`def`) → run in a threadpool; SSE endpoints are async ✅. Fine, but DB/Redis pooling (reviews #2/#3) governs real concurrency. Cursor pagination already present ✅.

---

## Prioritized actions

| # | Action | Pillar | Effort | Env |
|---|--------|--------|--------|-----|
| **P0** | **Disable the `X-Organization-Id` fallback** outside test/local (gate on `environment`) | Security | Low | all |
| **P0** | **Strong `JWT_SECRET_KEY` from Key Vault** in every env; fail-fast if default in non-local | Security | Low | all |
| **P1** | **Security-headers** middleware (HSTS/nosniff/frame/CSP) | Security | Low | all |
| **P1** | **Rate-limit auth endpoints** (login/register/accept-invite) | Security | Low | all |
| **P1** | **Enable Twilio webhook signature validation** (`TWILIO_VALIDATE_WEBHOOKS=true`) in prod | Security | Low | SVT/PRD |
| **P2** | Tighten CORS methods/headers + HTTPS-only origins; JWT `iss`/`aud`; readiness probe; link request-id → telemetry | Security/Op-Ex | Med | all |

**Quickest, highest-value wins:** the two **P0s** — both are small code/config changes that close real holes (cross-tenant bypass, forgeable tokens). Then security headers + auth rate-limits + webhook validation. The architecture itself is clean; the gaps are auth-edge security controls.

---

## Sources
- [FastAPI security](https://fastapi.tiangolo.com/tutorial/security/) · [OWASP API Security Top 10](https://owasp.org/API-Security/editions/2023/en/0x11-t10/)
- [WAF security pillar](https://learn.microsoft.com/en-us/azure/well-architected/security/)
- `docs/securityReview.md` (Phase-1 app-security backlog)
