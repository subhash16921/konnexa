# Konnexa — SVT User Acceptance Test Plan

**Environment:** SVT (staging) · Customer app: `https://svt.app.getkonnexa.com` · Platform console: `https://svt.app.getkonnexa.com/platform-admin`
**Version under test:** Epics 1 & 2 ("Built to Billable" — Entitlements & Billing Visibility + AI Call Notes)
**Audience:** a business tester with no prior context. Read Part 1 once; then execute Part 2 (Platform Admin) and Part 3 (Customer portal) in order — later tests reuse data created by earlier ones.
**Date:** 2026-07-07
**Test data:** use the pre-defined fixture orgs, users and credentials in [svt-test-data.md](./svt-test-data.md) — its setup order doubles as the first day of testing, and its section 4 adds cross-tenant isolation and role-boundary cases (X-1 … X-6) to this plan.

---

## Part 1 — What Konnexa is (context you need before testing)

### 1.1 The product in one paragraph

Konnexa is a **multi-channel communications platform for SMB sales teams in India**. A client organisation ("org") signs up, gets approved by Konnexa staff, and can then talk to its customers over **Voice calls** (regular phone calls and calls made directly from the browser), **SMS**, and **WhatsApp** — all from one web portal with a shared contact book (CRM), a shared inbox, tasks, message templates, and bulk campaigns. Its flagship sales feature is a **power dialler**: an agent starts a session and the system dials contacts from a campaign list one after another, connecting each answered call to the agent's browser.

### 1.2 The two products you will test

| Portal | Who uses it | What it's for |
|---|---|---|
| **Customer portal** (`/`) | The client org's people — owners, admins, agents | Day-to-day selling: contacts, inbox, calls/dialler, tasks, templates, campaigns, settings |
| **Platform console** (`/platform-admin`) | Konnexa's own staff (us) | Approving new orgs, granting **entitlements** (which services an org has paid for), viewing per-org **usage** for invoicing, audit trail, staff management |

They are two views of one system: what staff grants in the console is what the customer can (and cannot) do in the portal — this pairing is the core of what you're testing.

### 1.3 Entitlements — the billing model (Epic 1)

Orgs don't get everything; they subscribe to **services**. There are exactly seven:

`voice:inbound` · `voice:outbound` · `sms:inbound` · `sms:outbound` · `whatsapp:inbound` · `whatsapp:outbound` · `ai_assist`

Rules to verify throughout:

- Staff-created orgs start with **nothing** granted; self-serve signups get a **14-day trial** of WhatsApp (both directions) + outbound voice only.
- Enforcement is **server-side and fail-closed**: an org without a service gets a clear "not included in your plan" style refusal even if it somehow reaches the button.
- The customer portal **shows** the subscription state (Settings) and hides/disables what's missing — but hiding is courtesy; the server is the guard.
- Staff changes take effect **immediately** (no re-login needed).

### 1.4 AI Call Notes — what's new (Epic 2)

For orgs with the **`ai_assist`** service: when a dialler call ends, the platform transcribes the call recording (Hindi / Hinglish / English), and an AI drafts the agent's wrap-up — a short English **summary**, a **suggested disposition** (call outcome code), and a **draft follow-up task**. These appear pre-filled on the agent's After-Call-Work (ACW) screen, marked "AI-suggested". The agent stays in control: everything is editable, one click clears all AI content, and saving goes through the exact same actions as before.

**Design principle you must verify:** AI can *never* block or break calling. If AI is off, slow, or failing, the agent's screen is identical to the product without AI, plus at most a small "AI notes unavailable" note.

Staff-side, the console's Usage panel shows each org's AI consumption (STT minutes, tokens, estimated ₹), and a ₹2,000/month spend alert emails Konnexa staff.

### 1.5 Known limitations in SVT (do NOT report these as bugs)

| # | Behaviour | Why |
|---|---|---|
| L1 | AI notes show "AI notes unavailable" on every call | The AI provider keys (speech-to-text + LLM) may not be configured in SVT yet. The correct behaviour is exactly this graceful notice. If keys ARE configured, expect real AI notes within ~20s of hang-up. |
| L2 | WhatsApp/SMS messages may not actually deliver | Per-org WhatsApp sender onboarding and India DLT registration are manual/pending (DLT enforcement ships in Epic 4). Test the flows and statuses, not carrier delivery. |
| L3 | Emails (owner invites, alerts) come from `noreply@getkonnexa.com` and may land in spam | Check spam before reporting. |
| L4 | The Usage panel is refreshed at most daily unless you press **Refresh** | By design — press Refresh when numbers look stale. |
| L5 | Calls only record (and thus can only produce AI notes) for **dialler** calls | Plain click-to-call recording is a later story. |

---

## Part 2 — Platform Admin test cases

**Persona:** Konnexa staff. You will need a **platform admin login** (provided separately by Subhash). Sign in at `/platform-admin`.

> Execute in order. Note actual results next to each ID. "Expected" describes a PASS.

### PA-1 · Sign in & dashboard
1. Open `/platform-admin`, sign in with staff credentials.
2. **Expected:** dashboard loads with KPI cards (org counts, pending approvals, etc.). No errors in the page.

### PA-2 · Org search & detail
1. Open the Orgs list. Search for an org by name; paginate if there are many.
2. Open one org's detail page.
3. **Expected:** detail shows org info, members list, Twilio provisioning status, Entitlements panel, Usage panel, audit trail.

### PA-3 · Approve a self-serve signup (do PA-3 after CU-1 creates one)
1. After the customer-side tester registers a new org (test CU-1), find it in the console with status *pending approval*.
2. Approve it.
3. **Expected:** status flips to approved; the owner receives a "set your password" email (single-use link, 72h expiry); Twilio provisioning kicks off automatically (status becomes active, or shows a retriable error with a **Retry provisioning** button — try it if shown).

### PA-4 · Entitlements — grant & revoke
1. On the test org's detail page, open the Entitlements panel. Note the current state (self-serve trial = WhatsApp in+out and voice:outbound, with an expiry date).
2. Grant `sms:outbound`. Revoke `whatsapp:outbound`.
3. **Expected:** toggles save instantly; the panel shows *granted* vs *effective* states and expiry where applicable; each change appears in the org's **audit trail** with before/after values.
4. Coordinate with the customer-side tester: within seconds, their Settings page and composer options must reflect the change (no re-login). **This immediate cross-portal effect is a key PASS criterion.**

### PA-5 · Entitlements — grant `ai_assist`
1. Grant `ai_assist` to the test org (needed for Part 3's AI tests).
2. **Expected:** panel + audit as above.

### PA-6 · Usage panel (invoicing numbers)
1. After the customer side has made calls / sent messages (CU-8 onward), open the org's Usage panel.
2. **Expected:** a table with *Month to date* and *Last month* columns: WhatsApp/SMS messages by direction, call minutes in/out, active seats, an "as of <time>" stamp, and — once AI has run — three **AI rows** (STT minutes, tokens, est. cost ₹). Numbers must be **non-zero** matching real activity. ⚠️ If everything reads zero despite real traffic, that is a **HIGH severity bug** (report immediately — this specific defect was fixed in this release and needs confirmation).
3. Press **Refresh**: numbers recompute; a failed refresh must show a visible warning rather than silently keeping stale numbers.

### PA-7 · Audit log
1. Open the global audit viewer. Filter/scan for your PA-4/PA-5 entitlement changes and the org approval.
2. **Expected:** each staff action is recorded with actor, timestamp, and meaningful detail.

### PA-8 · AI kill switch
1. With the customer tester mid-session, revoke `ai_assist` (toggle off).
2. Customer side makes one more dialler call.
3. **Expected:** that call produces **no** AI notes (agent sees the normal screen / "unavailable" note); calling itself is unaffected. Re-grant afterwards.

### PA-9 · Staff management (optional, if you have a second staff account to spare)
1. Invite a staff member (sales role), change their role, deactivate them.
2. **Expected:** invite arrives as a link (never a password); role changes take effect; deactivated staff cannot sign in; all of it audited.

---

## Part 3 — Customer portal test cases

**Persona:** a client org. You will play two roles: the **org owner/admin** (sets things up) and an **agent** (uses the dialler). One person can do both.

### CU-1 · Self-serve registration
1. Open the customer portal, choose registration. Register a new org (pick a unique name/slug; use a real inbox you control for the owner email).
2. **Expected:** registration succeeds into a *pending approval* state; you cannot use the product yet. (Now hand over to PA-3.)

### CU-2 · Owner onboarding
1. After approval, open the "set your password" email link; set a password; sign in.
2. **Expected:** you land on the dashboard of your new org. The link works exactly once.

### CU-3 · Settings — see what you're subscribed to
1. Open **Settings**.
2. **Expected:** a subscription/services section listing the seven services with your trial states (WhatsApp in/out + outbound calls, with trial expiry). Services you lack are shown as not included — with explanatory text, not broken buttons.
3. Cross-check live with PA-4: when staff grants/revokes, this page updates on next load — and menus/composers across the app follow (e.g. no SMS option in the composer while `sms:outbound` is off).

### CU-4 · Enforcement is server-side (the "fail-closed" test)
1. While a service is revoked (coordinate with PA-4), try to use it anyway — e.g. attempt to send a message on the revoked channel or activate a campaign of that type.
2. **Expected:** a clear, non-crashing refusal ("not included in your plan" style). Nothing sends. UI may hide the option entirely — also a PASS.

### CU-5 · Contacts (the CRM core)
1. Create a contact manually (name + phone). Edit it. Add a tag.
2. Import a small CSV of contacts (5–10 rows, with a phone column). Include one duplicate phone.
3. **Expected:** import reports created/skipped counts; the duplicate is not doubled; contacts are searchable/filterable; each contact page shows history tabs (conversations, calls, tasks).

### CU-6 · Inbox & messaging (subject to L2)
1. From a contact, compose a WhatsApp message (trial includes it).
2. **Expected:** the conversation thread appears in the Inbox with a message status. Delivery beyond the platform depends on sender onboarding (L2) — the flow, thread, and status display are what you're testing.

### CU-7 · Tasks
1. Create a task manually from a contact. Complete it.
2. **Expected:** task lifecycle works (open → done), assignable, visible in the Tasks screen with filters.

### CU-8 · Click-to-call & softphone
1. From a contact with a real phone number you control, click call. Allow microphone access.
2. **Expected:** browser softphone connects the call (trial includes outbound voice); the call appears afterwards in the **Calls** screen with duration and status.

### CU-9 · Power dialler — the flagship flow (also feeds PA-6 and CU-10)
Setup (owner/admin):
1. Create disposition codes under the dialler settings if none exist (e.g. `interested`, `not_interested`, `callback_requested` — the callback one is special).
2. Create a **voice campaign**; upload 3–5 recipients via CSV (use numbers you control; keep it small).
3. Activate the campaign.

Agent flow:
4. Open the campaign's **Agent dialler** page, press **Start dialling**, allow the microphone.
5. **Expected:** the dialler auto-dials the first recipient; when they answer, your browser is in the call; the status card shows phases (*Dialling → On call → After call work*) and a live call timer.
6. Hang up (or let the contact hang up). **Expected:** the **ACW screen** appears with a countdown timer, a disposition dropdown, a note field, and **Save & dial next**.
7. Pick `callback_requested`, set the callback date/time, save. **Expected:** a callback task is created (check Tasks); the dialler moves to the next contact automatically.
8. On another call, let the ACW timer expire without saving. **Expected:** the call is auto-dispositioned and the dialler continues — no dead end.
9. Also try **Pause** and **End session**. **Expected:** clean stops, no stuck states.

### CU-10 · AI Call Notes on ACW (Epic 2 — the headline test)
**Precondition:** `ai_assist` granted (PA-5). Behaviour depends on whether AI keys are configured in SVT (see L1) — **both outcomes below are defined; verify whichever applies.**

**A. If AI is fully configured:**
1. Run a dialler call (CU-9) and speak for ~30+ seconds (Hindi, Hinglish, or English — mention something actionable, e.g. "send me the brochure tomorrow").
2. On ACW: **Expected within ~20s:** a short English **summary** pre-fills the note box, a **disposition** may pre-select, and a **follow-up task** block may appear with an editable title — each marked with a violet **"AI-suggested"** badge.
3. Edit the note → its badge disappears (your text is never overwritten by AI).
4. Click **Clear AI suggestions** → all AI content is removed in one action; anything you typed yourself stays.
5. Save with the task checkbox ticked. **Expected:** disposition saves as normal AND the task appears in Tasks linked to the contact.
6. Run one more call and submit ACW *before* AI arrives. **Expected:** normal save; no error; next call unaffected. **Crucially: AI content from a previous call must NEVER appear on a later call's screen.**

**B. If AI keys are not configured in SVT:**
1. Run a dialler call.
2. **Expected:** the ACW screen is exactly the normal one plus a single muted line "AI notes unavailable for this call." No spinners, no errors, no timing changes. That IS the pass.

### CU-11 · Bulk campaign (WhatsApp template)
1. Create a message template; create a WhatsApp campaign with a few recipients (subject to L2); add one recipient's number to the DNC (do-not-contact) list first.
2. Activate.
3. **Expected:** campaign detail shows per-recipient progress; the DNC number is skipped; pause/resume works.

### CU-12 · Dashboard
1. Open the dashboard after the above activity.
2. **Expected:** stats reflect your real activity (calls, messages, tasks) without errors.

---

## Part 4 — Reporting results

For each test ID record: **PASS / FAIL / BLOCKED** + a sentence. For failures include:

1. Test ID and step number, timestamp (with timezone), and the org/contact used
2. What you expected vs what happened (screenshot if visual)
3. Severity: **Critical** (calling/messaging broken, data loss, cross-org data visible), **High** (a promised feature doesn't work — e.g. entitlement not enforced, usage numbers zero, AI content leaking between calls), **Medium** (works but wrong/confusing), **Low** (cosmetic)

**Anything cross-tenant is automatically Critical:** if you ever see another org's contacts, calls, notes, or numbers, stop and report immediately.

Send results to Subhash. Unclear expected behaviour? Ask rather than guess — some "odd" behaviours above (L1–L5) are by design.
