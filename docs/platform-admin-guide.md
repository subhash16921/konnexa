# Konnexa Platform Admin — Guide for Business Users

This guide explains the Organisations page in the platform admin portal: what every column means,
how the approval and Twilio provisioning flow works, and what each platform role can do.

---

## Platform Roles

There are two types of platform staff accounts:

| Role | What they can do |
|---|---|
| **Platform Admin** | See all organisations. Approve or reject pending orgs. Full access to all settings. |
| **Sales** | Create new organisations. See all organisations (read-only). Cannot approve or reject; can only view status. |

A sales person can create an org but the provisioning pipeline does not start until a platform admin
approves it. This prevents Twilio subaccounts being created for trial or cancelled leads.

---

## The Organisations Page

### Pending Approval section

Orgs that have been created by sales but have not yet been reviewed by a platform admin appear here.

| Column | What it shows |
|---|---|
| **Organisation** | Name of the client company |
| **Slug** | Short URL-safe identifier (used in API paths and internal references) |
| **Seats** | Active users / seat cap, e.g. `1 / 5`. Active users are anyone who can currently log in (owner + staff). Deactivated accounts do not count. |
| **Actions / Status** | Platform admins see **Approve** and **Reject** buttons. Sales staff see a read-only **Pending approval** badge — they cannot take action here. |

### All Organisations section

Orgs that have been approved (or rejected) move to this table. Same columns plus:

| Column | What it shows |
|---|---|
| **Twilio** | Status of the Twilio communication subaccount for this org. See details below. |
| **Status** | Whether the organisation account itself is Active or Inactive. |
| **Approval** | The approval decision: `approved` or `rejected`. |

---

## The Seats Column

**Seats** shows `active users / seat cap` — for example `1 / 5`.

- **Active users**: everyone who can currently log in (owner + any staff the client has added). Deactivated accounts are excluded and free up a slot.
- **Seat cap**: the maximum the org is allowed. Set when the org is created and editable by a platform admin.

When an org is first created, this reads `1 / 5` — the owner takes one seat and four remain free. The owner always counts; they have a login and can use the platform.

---

## The Twilio Column

Twilio is the underlying communication provider Konnexa uses for calls, SMS, and WhatsApp. Each
organisation on Konnexa gets its own isolated Twilio subaccount, which is what allows organisations
to have their own phone numbers, call logs, and message history completely separate from each other.

### Twilio statuses

| Status | Meaning |
|---|---|
| **Unprovisioned** | No Twilio subaccount has been created yet. The org is still pending approval. |
| **Provisioning** | A platform admin has approved the org. Konnexa is in the process of creating the Twilio subaccount in the background. This typically takes a few seconds to a minute. |
| **Active** | The Twilio subaccount has been successfully created. The organisation can now use calls, SMS, and WhatsApp. |
| **Failed** | Something went wrong during Twilio provisioning. A platform admin needs to investigate. |

### What happens when a platform admin clicks Approve

1. The organisation's approval status changes to **Approved**.
2. Konnexa immediately starts the Twilio provisioning process in the background.
3. The Twilio status changes to **Provisioning** while the subaccount is being created.
4. Once Twilio confirms the subaccount is ready, the status changes to **Active** automatically.
5. The client receives an approval notification email.

The provisioning step is automatic — no manual action in Twilio is needed. The status updates on
the next page load.

### Why you might see different Twilio statuses for the same org

Because provisioning happens asynchronously (in the background), the status you see depends on
**when you loaded the page**:

- If you open the orgs page immediately after clicking Approve, you may see **Provisioning**.
- If you reload the page a moment later after the background task completes, you will see **Active**.

There is no bug here — this is normal async behaviour. The provisioning is fast (usually under 30
seconds). Refreshing the page will always show the latest status.

---

## Org Approval Lifecycle

```
New org created (by sales)
        │
        ▼
   ┌─────────────┐
   │   PENDING   │  ← Visible in the "Pending approval" queue
   └─────────────┘
        │
   Platform admin reviews
        │
   ┌────┴────┐
   ▼         ▼
APPROVED   REJECTED
   │
   │  (Twilio provisioning starts automatically)
   │
   ▼
Twilio: Provisioning
   │
   │  (background task completes)
   │
   ▼
Twilio: Active  ← Org is now fully live and can use communication channels
```

Once an org is **Active**, client staff can log in, invite team members, and start using calls, SMS,
and WhatsApp through their Konnexa workspace.

---

## Frequently Asked Questions

**Why can Rinky (sales) create orgs but not approve them?**  
Approval is a second-pairs-of-eyes control. Sales staff should not be able to self-approve their
own client accounts, as this bypasses the review step. Only platform admins approve.

**Why does Rinky see the same orgs as Subhash?**  
Both sales and platform admin roles see all organisations. Sales staff are read-only — they cannot
approve, reject, or modify any org, but they can track the full client list for coordination.

**Can an approved org be deactivated later?**  
Yes. A platform admin can set an org's Status to Inactive, which prevents the client from logging
in without deleting their data.

**What if Twilio provisioning fails?**  
The Twilio column will show **Failed**. Contact the engineering team — a retry or manual
investigation in the Twilio console may be needed.
