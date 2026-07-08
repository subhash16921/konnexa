# Konnexa SVT — Test Data Suite (fixture orgs, users & credentials)

Companion to [svt-uat-test-plan.md](./svt-uat-test-plan.md). This defines **exactly which organisations and users to create in SVT**, with names, emails, passwords, roles, and entitlements — so every test case in the plan has ready-made data and testers don't invent conflicting fixtures.

> **Security note:** these credentials are for the SVT staging environment only. Never reuse them in production, and never grant these orgs real paid provider resources beyond what testing needs.

> **Email trick:** all user emails use Gmail **plus-addressing** on one real inbox (`subhash1692+…@gmail.com`). Every invite / password-set / alert email lands in that single inbox while remaining a unique address per user — no extra mailboxes needed. Search the inbox for the plus-tag (e.g. `meridian-owner`) to find a given user's mail.

---

## 0. Role glossary (exact names in the product)

| You may say… | Actual role | Where | What they can do |
|---|---|---|---|
| Super admin (Konnexa side) | `platform_admin` | Platform console | Everything staff-side: approvals, entitlements, usage, staff mgmt, audit |
| Sales/staff viewer | `sales` | Platform console | Org visibility + usage + entitlement management for selling/invoicing; no staff mgmt |
| Owner / super admin (client side) | `owner` | Customer portal | Created by registration; full control of the org incl. settings and members |
| Admin | `admin` | Customer portal | Org management (members, dialler settings, campaigns) |
| Supervisor | `supervisor` | Customer portal | Team oversight: dashboards, campaigns, monitoring agents |
| User / caller | `agent` | Customer portal | Day-to-day work: inbox, contacts, calls, dialler sessions, tasks |
| Read-only | `viewer` | Customer portal | Look, don't touch |

Invites can carry `admin / supervisor / agent / viewer`; `owner` only ever comes from org registration.

---

## 1. Platform staff (Konnexa side)

| # | Name | Email (login) | Role | Password | Used in |
|---|---|---|---|---|---|
| S1 | Priya Verma | `subhash1692+staff-priya@gmail.com` | `platform_admin` | `Svt!Padm-2026-Priya` | All PA-* tests |
| S2 | Rohan Iyer | `subhash1692+staff-rohan@gmail.com` | `sales` | `Svt!Sale-2026-Rohan` | PA-6 (usage), PA-4 as sales, PA-9 target |

**How to create:** the first `platform_admin` is bootstrapped by us (Subhash) via the ops script; S2 is then created **through the console** using PA-9 (staff invite with role `sales`) — the invite email arrives at the plus address; set the password from the link. Creating S2 *is* test PA-9.

---

## 2. The three fixture organisations

Three orgs with deliberately different shapes. Together they cover: full-featured usage, the self-serve trial lifecycle, and the locked-down denial/isolation case.

### Org A — "Meridian Realty" (the workhorse: 5 users, everything granted)

The primary org for dialler, AI, campaigns, usage and most CU-* tests.

| Field | Value |
|---|---|
| Org name | `Meridian Realty` |
| Slug | `meridian-realty-svt` |
| Created via | **Self-serve registration** (CU-1) by the owner, then approved (PA-3) |
| Entitlements to grant after approval (PA-4/PA-5) | **All seven**: voice in+out, sms in+out, whatsapp in+out, `ai_assist` |

| # | Name | Email (login) | Role | Password | Primary use |
|---|---|---|---|---|---|
| A1 | Anita Mehra | `subhash1692+meridian-owner@gmail.com` | `owner` | `Svt!MerOwn-2026` | Registration (CU-1/2), Settings (CU-3), member invites |
| A2 | Vikram Shah | `subhash1692+meridian-admin@gmail.com` | `admin` | `Svt!MerAdm-2026` | Dialler setup (disposition codes, campaigns), templates, DNC |
| A3 | Farah Khan | `subhash1692+meridian-super@gmail.com` | `supervisor` | `Svt!MerSup-2026` | Dialler dashboard/monitoring while agents call |
| A4 | Arjun Nair | `subhash1692+meridian-agent1@gmail.com` | `agent` | `Svt!MerAg1-2026` | Main dialler agent — CU-8/9/10 (ACW + AI) |
| A5 | Sneha Kulkarni | `subhash1692+meridian-agent2@gmail.com` | `agent` | `Svt!MerAg2-2026` | Second agent — concurrent-session sanity, task assignment |

### Org B — "BlueLeaf Traders" (the trial org: 3 users, default trial only)

Exercises the self-serve **14-day trial** exactly as a real signup would see it: WhatsApp in+out and outbound voice ONLY — nothing granted manually.

| Field | Value |
|---|---|
| Org name | `BlueLeaf Traders` |
| Slug | `blueleaf-traders-svt` |
| Created via | Self-serve registration, then approved |
| Entitlements | **Leave the trial defaults untouched** (verify expiry date shows in Settings and in the console panel) |

| # | Name | Email (login) | Role | Password | Primary use |
|---|---|---|---|---|---|
| B1 | Kabir Anand | `subhash1692+blueleaf-owner@gmail.com` | `owner` | `Svt!BluOwn-2026` | Trial-state Settings; attempts SMS (should be refused — CU-4) |
| B2 | Meera Pillai | `subhash1692+blueleaf-agent@gmail.com` | `agent` | `Svt!BluAg-2026` | Trial-scope calling/WhatsApp |
| B3 | Dev Bhatt | `subhash1692+blueleaf-viewer@gmail.com` | `viewer` | `Svt!BluVw-2026` | Read-only checks: can browse, cannot act |

### Org C — "Kite & Co" (the denial org: 1 user, zero grants)

Staff-created org (console flow) → starts with **nothing** granted. Exists to prove fail-closed enforcement and cross-tenant isolation.

| Field | Value |
|---|---|
| Org name | `Kite & Co` |
| Slug | `kite-co-svt` |
| Created via | **Platform console** (staff creates the org and sends the owner invite) |
| Entitlements | **None. Ever.** (Do not grant anything to this org — its job is to be refused) |

| # | Name | Email (login) | Role | Password | Primary use |
|---|---|---|---|---|---|
| C1 | Ishaan Rao | `subhash1692+kite-owner@gmail.com` | `owner` | `Svt!KitOwn-2026` | Every action should be cleanly refused (CU-4); isolation checks (X-1/X-2) |

---

## 3. Setup order (doing this IS the first day of testing)

Creating the fixtures exercises real product flows — record PASS/FAIL as you go:

1. **S1** signs into the console (PA-1).
2. **A1** self-registers Meridian Realty (CU-1) → **S1** approves (PA-3) → A1 sets password via email link (CU-2).
3. **S1** grants Meridian all seven services (PA-4 + PA-5).
4. **A1** invites A2–A5 from the members screen with the roles above → each accepts via their plus-address email and sets their password. (Invite links are single-use — verify a reused link is rejected.)
5. **B1** self-registers BlueLeaf → approve → B1 invites B2 (agent) and B3 (viewer). Grant **nothing** — confirm the trial entitlements + expiry are visible on both sides.
6. **S1** creates Kite & Co from the console with C1 as owner → C1 sets password from the owner-invite email. Grant nothing.
7. **S1** invites S2 as `sales` staff (PA-9).
8. Seed Meridian working data (as A2): 3–5 disposition codes (`interested`, `not_interested`, `callback_requested`, `wrong_number`), a contacts CSV (8–10 rows using numbers the testers control), one WhatsApp template, one voice campaign with 3–5 recipients, one DNC number.

> **Phone numbers:** dialler and click-to-call tests need 2–3 real handsets the testers control. Do not put strangers' numbers in campaign CSVs.

---

## 4. Additional test cases these fixtures unlock

Append these to the main plan:

### X-1 · Cross-tenant isolation — customer side ⚠️ Critical class
1. Sign in as **C1 (Kite & Co)**. Browse Contacts, Inbox, Calls, Tasks, Campaigns, Dashboard.
2. **Expected:** completely empty — not one contact, message, call, note, or stat from Meridian or BlueLeaf may ever be visible. Repeat spot-checks as **B3 (viewer)**.
3. Any leakage = **Critical**, stop and report immediately.

### X-2 · Cross-tenant isolation — staff side
1. As **S1**, open Meridian's org detail, then BlueLeaf's, then Kite's.
2. **Expected:** each org's Usage panel shows only that org's numbers (Meridian has traffic; Kite must be all-zero/absent AI rows); members lists don't blend; audit entries are attributed to the right org.

### X-3 · Role boundaries inside one org (Meridian)
1. As **A4 (agent)**: verify no access to member management or org settings edit; dialler works.
2. As **A3 (supervisor)**: dialler dashboard shows A4's live session; cannot manage members.
3. As **B3 (viewer)**: every mutating button is absent/disabled; browsing works.
4. **Expected:** role limits hold server-side (a refused action shows a clean error, never a crash).

### X-4 · Two agents, one dialler campaign (Meridian)
1. A4 and A5 both start sessions on the same campaign (two browsers).
2. **Expected:** recipients are dialled once each (no double-dialling the same contact); each agent's ACW is their own; AI notes (if enabled) appear only on the call's own agent screen.

### X-5 · Trial expiry preview (BlueLeaf, console side)
1. As **S1**, view BlueLeaf's entitlement panel.
2. **Expected:** trial services show granted with an expiry timestamp ~14 days from registration; `sms:*`, `voice:inbound`, `ai_assist` show not granted. (Actually waiting out the expiry is out of scope; the display + refusals are the test.)

### X-6 · AI spend visibility stays per-org (after CU-10 runs on Meridian)
1. As **S1**: Meridian's Usage panel shows AI rows; BlueLeaf's and Kite's show none.
2. **Expected:** AI usage/cost never bleeds across orgs.

---

## 5. Quick credential card (print/share with testers)

```
CONSOLE  https://svt.app.getkonnexa.com/platform-admin
  platform_admin  subhash1692+staff-priya@gmail.com   Svt!Padm-2026-Priya
  sales           subhash1692+staff-rohan@gmail.com   Svt!Sale-2026-Rohan

PORTAL   https://svt.app.getkonnexa.com
  Meridian Realty (all services + AI)
    owner       subhash1692+meridian-owner@gmail.com   Svt!MerOwn-2026
    admin       subhash1692+meridian-admin@gmail.com   Svt!MerAdm-2026
    supervisor  subhash1692+meridian-super@gmail.com   Svt!MerSup-2026
    agent       subhash1692+meridian-agent1@gmail.com  Svt!MerAg1-2026
    agent       subhash1692+meridian-agent2@gmail.com  Svt!MerAg2-2026
  BlueLeaf Traders (trial only)
    owner       subhash1692+blueleaf-owner@gmail.com   Svt!BluOwn-2026
    agent       subhash1692+blueleaf-agent@gmail.com   Svt!BluAg-2026
    viewer      subhash1692+blueleaf-viewer@gmail.com  Svt!BluVw-2026
  Kite & Co (nothing granted — refusal org)
    owner       subhash1692+kite-owner@gmail.com       Svt!KitOwn-2026
```
