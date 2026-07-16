"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

// Multi-number "send from" for message campaigns: the engine uses the
// campaign's channel_account_id when set (falling back to the org's first
// active number). Hidden entirely for single-number orgs and voice campaigns.
export function SendFromSelect({
  campaignId,
  campaignType,
  status,
  value,
}: {
  campaignId: string;
  campaignType: string;
  status: string;
  value: string | null;
}) {
  const router = useRouter();
  const [accounts, setAccounts] = useState<{ id: string; phone_number: string }[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (campaignType === "voice") return;
    fetch(`/api/numbers/accounts?channel_type=${campaignType}`)
      .then((r) => (r.ok ? r.json() : []))
      .then(setAccounts)
      .catch(() => {});
  }, [campaignType]);

  if (campaignType === "voice" || accounts.length < 2) return null;
  const editable = status === "draft" || status === "scheduled" || status === "paused";

  async function change(accountId: string) {
    setBusy(true);
    try {
      const res = await fetch(`/api/campaigns/${campaignId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ channel_account_id: accountId || null }),
      });
      if (!res.ok) throw new Error();
      toast.success("Sending number updated");
      router.refresh();
    } catch {
      toast.error("Could not update the sending number");
    } finally {
      setBusy(false);
    }
  }

  return (
    <label className="flex items-center gap-2 text-xs text-muted-foreground">
      Send from
      <select
        value={value ?? ""}
        onChange={(e) => void change(e.target.value)}
        disabled={busy || !editable}
        title={editable ? undefined : "Pause the campaign to change the sending number"}
        className="rounded-md border border-input bg-background px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-ring disabled:opacity-60"
        aria-label="Campaign sending number"
      >
        <option value="">Default number</option>
        {accounts.map((a) => (
          <option key={a.id} value={a.id}>
            {a.phone_number}
          </option>
        ))}
      </select>
    </label>
  );
}
