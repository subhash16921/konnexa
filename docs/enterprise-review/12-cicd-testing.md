# Enterprise Review 12 — CI/CD & testing

Scope: `.github/workflows/*` (pr-validate, ci, cd, reusable `_build/_deploy/_validate`)
and the test strategy. Graded against GitHub Actions security and WAF Op-Ex.

---

## Current state

| Aspect | Current |
|---|---|
| PR validation | `ruff` (py), `az bicep build`, `eslint`+`typecheck` (web), branch-naming, `pr-checks` aggregator |
| **Tests in CI** | **none — `pytest` never runs**; the 5 `test_webhooks.py` failures are invisible |
| CI build | path-filtered (`dorny/paths-filter`) → ACR; dispatches CD |
| CD | `workflow_dispatch`, artifact-based conditional deploy; image-preservation + migration job ✅ |
| Cloud auth | **OIDC** (`azure/login`) — no stored cloud creds ✅ |
| Secrets | PG password read from **Key Vault at deploy** (not GitHub) ✅ |
| Branch protection | rulesets: require PR, required checks, branch naming, no direct push ✅ (admin bypass **on**) |
| Action pinning | **floating major tags** (`@v4/@v3/@v6/@v2`) — not SHA-pinned |
| Permissions | reusable workflows have **explicit least-priv `permissions:`** ✅ |
| Env protection | GitHub Environments referenced, but **no required-reviewer gate** (esp. PRD) |
| Scanning | **no Dependabot / CodeQL / secret-scanning** config in repo |

**Already strong:** OIDC (passwordless cloud auth), path-filtered builds, reusable workflows with least-priv permissions, branch protection + required checks + branch-naming, dated revisions, KV-sourced DB password, the (now-fixed) image-preservation + migration patterns.

---

## Findings

### Testing — the headline gap
1. **No test gate.** PR validation runs lint/typecheck/bicep only — **`pytest` never runs**, so backend test regressions can't block a merge and the suite's health is unknown to CI. **P1.**
2. **5 broken `test_webhooks.py` tests** (pre-existing `SessionLocal`-vs-test-DB isolation) — these must be **fixed first**, or adding the gate blocks every PR. **P1 (prerequisite).**
3. **No migration test** (review #11) — add `alembic upgrade head` against a throwaway Postgres to CI. **P1.**
4. **No frontend tests** (no Jest/Playwright) and **no integration/e2e** — we've relied on manual smoke tests all along. **P2.**

### Security — CI/CD supply chain
5. **Actions not SHA-pinned.** Floating tags (`@v4`, third-party `dorny/paths-filter@v3`, `dawidd6/action-download-artifact@v6`) — a hijacked tag runs arbitrary code in CI **with cloud OIDC access**. **Pin to full commit SHA** (at least third-party). **P1.**
6. **No Dependabot / dependency review** for npm/pip/actions → no automated vuln/update alerts. Enable both. **P1.**
7. **No GitHub secret scanning / push protection** → committed secrets aren't caught. Enable. **P1.**
8. **No CodeQL (SAST).** Enable for Python + JS. **P1/P2.**
9. **Deploy SP over-privileged** (`Contributor`, review #7) — the CI identity is the blast radius of a compromised pipeline. **P1 (see #7).**
10. ✅ OIDC + KV-sourced secrets — already best-practice.

### Reliability / Op-Ex
11. **No PRD deploy approval.** Environments are referenced but lack **required reviewers / wait timer** — a merge to `main` auto-deploys to prod. Add **environment protection rules** for **PRD** (and likely SVT). **P1.**
12. **Admin bypass on branch protection is enabled** — minimize it for PRD-affecting checks. **P2.**
13. **No automated rollback** on failed health (dated revisions enable *manual* rollback via revision activation). **P2.**
14. **No build provenance / SLSA attestation.** **P2 (advanced).**

---

## Prioritized actions

| # | Action | Pillar | Effort | Env |
|---|--------|--------|--------|-----|
| **P1** | Fix the **5 webhook tests**, then add a **`pytest` gate** (+ migration smoke) to PR validation | Testing/Op-Ex | Med | CI |
| **P1** | **SHA-pin actions**; enable **Dependabot**, **secret scanning/push protection**, **CodeQL** | Security | Low-Med | repo |
| **P1** | **PRD environment protection** (required reviewers) for prod deploys | Reliability | Low | PRD |
| **P1** | Reduce **deploy SP** privilege (drop Contributor — see #7) | Security | Med | all |
| **P2** | Frontend/e2e tests; minimize admin bypass; rollback automation; SLSA provenance | Testing/Op-Ex | Med | all |

**Quickest, highest-value sequence:** (1) fix the 5 webhook tests → add the **pytest + migration gate** (closes the recurring "tests don't gate" gap behind reviews #9/#11); (2) **SHA-pin actions + Dependabot + secret scanning**; (3) **PRD approval gate**. The pipeline mechanics are genuinely good — the gaps are **test gating** and **supply-chain/scanning + prod-deploy approval**.

---

## Sources
- [GitHub Actions security hardening](https://docs.github.com/en/actions/security-guides/security-hardening-for-github-actions)
- [Pin actions to a full-length commit SHA](https://docs.github.com/en/actions/security-guides/security-hardening-for-github-actions#using-third-party-actions)
- [Environment protection rules](https://docs.github.com/en/actions/deployment/targeting-different-environments/using-environments-for-deployment)
