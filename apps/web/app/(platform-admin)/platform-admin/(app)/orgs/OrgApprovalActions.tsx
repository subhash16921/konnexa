"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import InviteLinkBox from "./InviteLinkBox";

interface Props {
  orgId: string;
  orgName: string;
  ownerEmail?: string | null;
}

export default function OrgApprovalActions({ orgId, orgName, ownerEmail }: Props) {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [sendEmail, setSendEmail] = useState(true);
  const [loading, setLoading] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [approved, setApproved] = useState(false);
  const [inviteUrl, setInviteUrl] = useState<string | null>(null);
  const [invitedEmail, setInvitedEmail] = useState<string | null>(ownerEmail ?? null);
  const [emailSent, setEmailSent] = useState(false);

  async function approve() {
    if (loading) return;
    setLoading("approve");
    setError(null);
    try {
      const res = await fetch(`/api/platform-admin/orgs/${orgId}/approve`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ send_email: sendEmail }),
      });
      const body = (await res.json().catch(() => ({}))) as {
        detail?: string;
        invite_url?: string | null;
        owner_email?: string | null;
        email_sent?: boolean;
      };
      if (!res.ok) {
        setError(body.detail ?? "Approve failed");
        return;
      }
      setApproved(true);
      setInviteUrl(body.invite_url ?? null);
      setInvitedEmail(body.owner_email ?? ownerEmail ?? null);
      setEmailSent(body.email_sent ?? false);
      router.refresh();
    } catch {
      setError("Network error");
    } finally {
      setLoading(null);
    }
  }

  async function reject() {
    if (loading) return;
    if (!confirm(`Reject "${orgName}"? This cannot be undone.`)) return;

    setLoading("reject");
    setError(null);
    try {
      const res = await fetch(`/api/platform-admin/orgs/${orgId}/reject`, { method: "POST" });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        setError((body as { detail?: string }).detail ?? "Reject failed");
      } else {
        router.refresh();
      }
    } catch {
      setError("Network error");
    } finally {
      setLoading(null);
    }
  }

  // Post-approval: show the invite link so the admin can copy it (essential
  // when the email was not sent, e.g. the owner has no working inbox yet).
  if (approved) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 6, maxWidth: 380 }}>
        <span style={{ color: "#10b981", fontSize: 12, fontWeight: 500 }}>
          ✓ Approved
          {emailSent && invitedEmail
            ? ` — invitation emailed to ${invitedEmail}`
            : emailSent
              ? " — invitation emailed to the owner"
              : ""}
        </span>
        {inviteUrl && <InviteLinkBox url={inviteUrl} />}
      </div>
    );
  }

  if (confirming) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 8, maxWidth: 380 }}>
        <label
          style={{
            display: "flex",
            alignItems: "center",
            gap: 7,
            fontSize: 12,
            color: "#d1d5db",
            cursor: "pointer",
          }}
        >
          <input
            type="checkbox"
            checked={sendEmail}
            onChange={(e) => setSendEmail(e.target.checked)}
            style={{ accentColor: "#4f72f8" }}
          />
          Send invitation email{ownerEmail ? ` to ${ownerEmail}` : " to the owner"}
        </label>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <button
            onClick={approve}
            disabled={loading !== null}
            style={{
              background: loading === "approve" ? "#065f46" : "#10b981",
              color: "#fff",
              border: "none",
              borderRadius: 6,
              padding: "5px 12px",
              fontSize: 12,
              fontWeight: 500,
              cursor: loading ? "not-allowed" : "pointer",
            }}
          >
            {loading === "approve" ? "Approving…" : `Approve "${orgName}"`}
          </button>
          <button
            onClick={() => setConfirming(false)}
            disabled={loading !== null}
            style={{
              background: "transparent",
              color: "#9ca3af",
              border: "1px solid #2d3148",
              borderRadius: 6,
              padding: "5px 12px",
              fontSize: 12,
              fontWeight: 500,
              cursor: "pointer",
            }}
          >
            Cancel
          </button>
          {error && <span style={{ color: "#ef4444", fontSize: 11 }}>{error}</span>}
        </div>
      </div>
    );
  }

  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
      <button
        onClick={() => setConfirming(true)}
        disabled={loading !== null}
        style={{
          background: "#10b981",
          color: "#fff",
          border: "none",
          borderRadius: 6,
          padding: "5px 12px",
          fontSize: 12,
          fontWeight: 500,
          cursor: loading ? "not-allowed" : "pointer",
          transition: "background 0.15s",
        }}
      >
        Approve
      </button>
      <button
        onClick={reject}
        disabled={loading !== null}
        style={{
          background: "transparent",
          color: "#ef4444",
          border: "1px solid rgba(239,68,68,0.35)",
          borderRadius: 6,
          padding: "5px 12px",
          fontSize: 12,
          fontWeight: 500,
          cursor: loading ? "not-allowed" : "pointer",
          transition: "border-color 0.15s, color 0.15s",
        }}
      >
        {loading === "reject" ? "Rejecting…" : "Reject"}
      </button>
      {error && <span style={{ color: "#ef4444", fontSize: 11, marginLeft: 4 }}>{error}</span>}
    </div>
  );
}
