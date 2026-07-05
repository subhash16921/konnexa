"use client";

import { useState } from "react";

import InviteLinkBox from "./InviteLinkBox";

interface Props {
  orgId: string;
  ownerEmail?: string | null;
}

export default function ResendInviteAction({ orgId, ownerEmail }: Props) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [inviteUrl, setInviteUrl] = useState<string | null>(null);
  const [invitedEmail, setInvitedEmail] = useState<string | null>(ownerEmail ?? null);
  const [emailSent, setEmailSent] = useState(false);

  async function resend() {
    if (loading) return;
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(`/api/platform-admin/orgs/${orgId}/resend-invite`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ send_email: true }),
      });
      const body = (await res.json().catch(() => ({}))) as {
        detail?: string;
        invite_url?: string;
        owner_email?: string;
        email_sent?: boolean;
      };
      if (!res.ok) {
        setError(body.detail ?? "Resend failed");
        return;
      }
      setInviteUrl(body.invite_url ?? null);
      setInvitedEmail(body.owner_email ?? ownerEmail ?? null);
      setEmailSent(body.email_sent ?? false);
    } catch {
      setError("Network error");
    } finally {
      setLoading(false);
    }
  }

  if (inviteUrl) {
    return (
      <div style={{ display: "flex", flexDirection: "column", gap: 6, maxWidth: 360 }}>
        <span style={{ color: "#10b981", fontSize: 11, fontWeight: 500 }}>
          ✓ New invite issued
          {emailSent && invitedEmail
            ? ` — emailed to ${invitedEmail}`
            : emailSent
              ? " — emailed to the owner"
              : ""}{" "}
          (previous link revoked)
        </span>
        <InviteLinkBox url={inviteUrl} />
      </div>
    );
  }

  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
      <button
        onClick={resend}
        disabled={loading}
        style={{
          background: "transparent",
          color: "#4f72f8",
          border: "1px solid rgba(79,114,248,0.4)",
          borderRadius: 6,
          padding: "4px 10px",
          fontSize: 11,
          fontWeight: 500,
          cursor: loading ? "not-allowed" : "pointer",
          whiteSpace: "nowrap",
          transition: "border-color 0.15s",
        }}
      >
        {loading ? "Sending…" : "Resend invite"}
      </button>
      {error && <span style={{ color: "#ef4444", fontSize: 11 }}>{error}</span>}
    </div>
  );
}
