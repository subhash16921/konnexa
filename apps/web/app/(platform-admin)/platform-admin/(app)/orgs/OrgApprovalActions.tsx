"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

interface Props {
  orgId: string;
  orgName: string;
}

export default function OrgApprovalActions({ orgId, orgName }: Props) {
  const router = useRouter();
  const [loading, setLoading] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function act(action: "approve" | "reject") {
    if (loading) return;
    const confirmMsg =
      action === "reject"
        ? `Reject "${orgName}"? This cannot be undone.`
        : `Approve "${orgName}" and start Twilio provisioning?`;
    if (!confirm(confirmMsg)) return;

    setLoading(action);
    setError(null);
    try {
      const res = await fetch(`/api/platform-admin/orgs/${orgId}/${action}`, { method: "POST" });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        setError((body as { detail?: string }).detail ?? `${action} failed`);
      } else {
        router.refresh();
      }
    } catch {
      setError("Network error");
    } finally {
      setLoading(null);
    }
  }

  return (
    <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
      <button
        onClick={() => act("approve")}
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
          opacity: loading && loading !== "approve" ? 0.5 : 1,
          transition: "background 0.15s",
        }}
      >
        {loading === "approve" ? "Approving…" : "Approve"}
      </button>
      <button
        onClick={() => act("reject")}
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
          opacity: loading && loading !== "reject" ? 0.5 : 1,
          transition: "border-color 0.15s, color 0.15s",
        }}
      >
        {loading === "reject" ? "Rejecting…" : "Reject"}
      </button>
      {error && (
        <span style={{ color: "#ef4444", fontSize: 11, marginLeft: 4 }}>{error}</span>
      )}
    </div>
  );
}
