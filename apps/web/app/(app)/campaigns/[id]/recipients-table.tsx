"use client";

import { useState } from "react";

function formatRelative(iso: string | null): string {
  if (!iso) return "—";
  const diffMs = Date.now() - new Date(iso).getTime();
  const mins = Math.floor(diffMs / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days === 1) return "yesterday";
  return `${days}d ago`;
}

import { Badge } from "@/components/ui/badge";
import type { CampaignRecipient } from "@/lib/api";

const STATUS_TONE: Record<string, "cyan" | "emerald" | "slate" | "rose" | "orange"> = {
  pending: "slate",
  dialling: "cyan",
  answered: "emerald",
  no_answer: "slate",
  busy: "orange",
  failed: "rose",
  exhausted: "rose",
  dnc_skipped: "rose",
};

const STATUS_FILTERS = [
  { value: "", label: "All" },
  { value: "pending", label: "Pending" },
  { value: "answered", label: "Answered" },
  { value: "no_answer", label: "No answer" },
  { value: "busy", label: "Busy" },
  { value: "failed", label: "Failed" },
  { value: "exhausted", label: "Exhausted" },
  { value: "dnc_skipped", label: "DNC" },
];

export function RecipientsTable({ recipients }: { recipients: CampaignRecipient[] }) {
  const [statusFilter, setStatusFilter] = useState("");

  const displayed = statusFilter
    ? recipients.filter((r) => r.status === statusFilter)
    : recipients;

  if (recipients.length === 0) {
    return (
      <p className="py-8 text-center text-sm text-muted-foreground">
        No contacts yet. Upload a CSV from the &ldquo;Upload CSV&rdquo; tab.
      </p>
    );
  }

  return (
    <div>
      {/* Status filter tabs */}
      <div className="mb-3 flex flex-wrap gap-1.5 border-b pb-3">
        {STATUS_FILTERS.map((f) => {
          const count =
            f.value === "" ? recipients.length : recipients.filter((r) => r.status === f.value).length;
          if (f.value !== "" && count === 0) return null;
          return (
            <button
              key={f.value}
              onClick={() => setStatusFilter(f.value)}
              className={`rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors ${
                statusFilter === f.value
                  ? "border-primary bg-primary text-primary-foreground"
                  : "border-input text-muted-foreground hover:text-foreground"
              }`}
            >
              {f.label} <span className="opacity-70">({count})</span>
            </button>
          );
        })}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b text-left text-xs text-muted-foreground">
              <th className="pb-2 pr-3 font-medium">Contact</th>
              <th className="pb-2 pr-3 font-medium">Phone</th>
              <th className="pb-2 pr-3 font-medium">Status</th>
              <th className="pb-2 pr-3 font-medium">Attempts</th>
              <th className="pb-2 pr-3 font-medium">Last attempt</th>
              <th className="pb-2 font-medium">Disposition</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {displayed.length === 0 ? (
              <tr>
                <td colSpan={5} className="py-8 text-center text-muted-foreground">
                  No recipients match this filter.
                </td>
              </tr>
            ) : (
              displayed.map((r) => (
                <tr key={r.id} className={r.is_dnc ? "opacity-50" : ""}>
                  <td className="py-2 pr-3 font-medium">
                    {r.display_name ?? "—"}
                    {r.is_dnc && (
                      <Badge tone="rose" className="ml-2 text-xs">
                        DNC
                      </Badge>
                    )}
                  </td>
                  <td className="py-2 pr-3 text-muted-foreground">{r.phone ?? "—"}</td>
                  <td className="py-2 pr-3">
                    <Badge tone={STATUS_TONE[r.status] ?? "slate"}>{r.status}</Badge>
                  </td>
                  <td className="py-2 pr-3 text-muted-foreground">{r.attempt_count}</td>
                  <td className="py-2 pr-3 text-muted-foreground">
                    {formatRelative(r.last_attempt_at)}
                  </td>
                  <td className="py-2">
                    {r.disposition_code ? (
                      <span className="font-mono text-xs">{r.disposition_code}</span>
                    ) : (
                      "—"
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
