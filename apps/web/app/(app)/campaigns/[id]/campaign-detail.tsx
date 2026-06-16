"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, Upload, Phone, Ban, RefreshCw } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { Campaign, CampaignRecipient, CampaignStats, DNCEntry } from "@/lib/api";

const STATUS_TONE: Record<string, "cyan" | "emerald" | "slate" | "rose" | "orange"> = {
  active: "cyan",
  running: "cyan",
  completed: "emerald",
  draft: "slate",
  paused: "orange",
  cancelled: "rose",
  dialling: "cyan",
  answered: "emerald",
  no_answer: "slate",
  busy: "orange",
  failed: "rose",
  exhausted: "rose",
};

type Tab = "overview" | "contacts" | "upload" | "dnc";

interface Props {
  campaign: Campaign;
  recipients: CampaignRecipient[];
  orgId: string;
}

export function CampaignDetail({ campaign, recipients: initialRecipients, orgId }: Props) {
  const [tab, setTab] = useState<Tab>("overview");
  const [recipients, setRecipients] = useState<CampaignRecipient[]>(initialRecipients);
  const [stats, setStats] = useState<CampaignStats | null>(null);
  const [dnc, setDnc] = useState<DNCEntry[]>([]);
  const [dncLoaded, setDncLoaded] = useState(false);
  const [newDncPhone, setNewDncPhone] = useState("");
  const [newDncReason, setNewDncReason] = useState("");
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState<Record<string, unknown> | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    fetch(`/api/dialler/campaigns/${campaign.id}/stats`)
      .then((r) => r.json())
      .then((s: CampaignStats) => setStats(s))
      .catch(() => {});
  }, [campaign.id]);

  const loadDnc = useCallback(async () => {
    if (!orgId) return;
    const res = await fetch(`/api/organizations/${orgId}/dnc`);
    if (res.ok) {
      const data: DNCEntry[] = await res.json();
      setDnc(data);
      setDncLoaded(true);
    }
  }, [orgId]);

  useEffect(() => {
    if (tab === "dnc" && !dncLoaded) loadDnc();
  }, [tab, dncLoaded, loadDnc]);

  const refreshRecipients = useCallback(async () => {
    const res = await fetch(`/api/campaigns/${campaign.id}/recipients`);
    if (res.ok) setRecipients(await res.json());
  }, [campaign.id]);

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!uploadFile) return;
    setUploading(true);
    setUploadResult(null);
    setUploadError(null);

    const fd = new FormData();
    fd.append("file", uploadFile);

    try {
      const res = await fetch(`/api/campaigns/${campaign.id}/contacts/upload`, {
        method: "POST",
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? `Error ${res.status}`);
      setUploadResult(data);
      setUploadFile(null);
      if (fileRef.current) fileRef.current.value = "";
      await refreshRecipients();
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setUploading(false);
    }
  }

  async function handleAddDnc(e: React.FormEvent) {
    e.preventDefault();
    if (!orgId || !newDncPhone) return;
    const res = await fetch(`/api/organizations/${orgId}/dnc`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ phone: newDncPhone, reason: newDncReason || null }),
    });
    if (res.ok) {
      const entry: DNCEntry = await res.json();
      setDnc((d) => [entry, ...d]);
      setNewDncPhone("");
      setNewDncReason("");
    }
  }

  const pct = (n: number, total: number) =>
    total > 0 ? Math.round((n / total) * 100) : 0;

  const TABS: { key: Tab; label: string }[] = [
    { key: "overview", label: "Overview" },
    { key: "contacts", label: `Contacts (${recipients.length})` },
    { key: "upload", label: "Upload CSV" },
    { key: "dnc", label: "DNC list" },
  ];

  return (
    <div className="space-y-5">
      {/* Header */}
      <div>
        <Link
          href="/campaigns"
          className="mb-2 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3 w-3" /> All campaigns
        </Link>
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-2xl font-semibold">{campaign.name}</h1>
              <Badge tone={(STATUS_TONE[campaign.status] ?? "slate")}>{campaign.status}</Badge>
            </div>
            <p className="mt-1 text-sm text-muted-foreground capitalize">
              {campaign.campaign_type} campaign
              {campaign.calling_hours_start
                ? ` · ${campaign.calling_hours_start.slice(0, 5)}–${campaign.calling_hours_end?.slice(0, 5)}`
                : ""}
              {campaign.campaign_timezone ? ` ${campaign.campaign_timezone}` : ""}
            </p>
          </div>
          {campaign.campaign_type === "voice" && campaign.status === "active" && (
            <Link href={`/campaigns/${campaign.id}/dialler`}>
              <Button>
                <Phone className="h-4 w-4" />
                Start dialling
              </Button>
            </Link>
          )}
        </div>
      </div>

      {/* Stats bar */}
      {stats && stats.total > 0 && (
        <Card>
          <CardContent className="p-4">
            <div className="mb-3 grid grid-cols-2 gap-4 sm:grid-cols-5 text-center text-sm">
              {[
                { label: "Total", value: stats.total },
                { label: "Dialled", value: stats.dialled },
                { label: "Connected", value: stats.connected },
                { label: "Pending", value: stats.pending },
                { label: "DNC skipped", value: stats.dnc_skipped },
              ].map(({ label, value }) => (
                <div key={label}>
                  <p className="text-xl font-bold">{value}</p>
                  <p className="text-xs text-muted-foreground">{label}</p>
                </div>
              ))}
            </div>
            <div className="flex h-2 w-full overflow-hidden rounded-full bg-muted">
              <div
                className="bg-green-500 transition-all"
                style={{ width: `${pct(stats.connected, stats.total)}%` }}
              />
              <div
                className="bg-blue-500 transition-all"
                style={{
                  width: `${pct(stats.dialled - stats.connected, stats.total)}%`,
                }}
              />
            </div>
            <div className="mt-1 flex gap-4 text-xs text-muted-foreground">
              <span className="flex items-center gap-1">
                <span className="inline-block h-2 w-2 rounded-full bg-green-500" />
                Connected {pct(stats.connected, stats.total)}%
              </span>
              <span className="flex items-center gap-1">
                <span className="inline-block h-2 w-2 rounded-full bg-blue-500" />
                Dialled {pct(stats.dialled, stats.total)}%
              </span>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Tabs */}
      <div className="border-b">
        <div className="flex gap-0">
          {TABS.map(({ key, label }) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              className={`px-4 py-2 text-sm font-medium transition-colors border-b-2 -mb-px ${
                tab === key
                  ? "border-primary text-foreground"
                  : "border-transparent text-muted-foreground hover:text-foreground"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Tab: Overview */}
      {tab === "overview" && (
        <div className="grid gap-4 sm:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Campaign settings</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 text-sm">
              {[
                ["Type", campaign.campaign_type],
                ["Status", campaign.status],
                ["Max daily attempts", campaign.max_daily_attempts],
                ["ACW timeout", `${campaign.acw_timeout_seconds}s`],
                ["AMD", campaign.amd_enabled ? "Enabled" : "Disabled"],
                ["Call window", campaign.calling_hours_start
                  ? `${campaign.calling_hours_start.slice(0, 5)}–${campaign.calling_hours_end?.slice(0, 5)}`
                  : "No restriction"],
                ["Timezone", campaign.campaign_timezone ?? "UTC"],
              ].map(([label, value]) => (
                <div key={label as string} className="flex justify-between">
                  <span className="text-muted-foreground">{label}</span>
                  <span className="font-medium">{String(value)}</span>
                </div>
              ))}
            </CardContent>
          </Card>

          {campaign.campaign_type === "voice" && (
            <Card>
              <CardHeader>
                <CardTitle>Quick actions</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                <Link href={`/campaigns/${campaign.id}/dialler`} className="block">
                  <Button className="w-full" disabled={campaign.status !== "active"}>
                    <Phone className="h-4 w-4" />
                    {campaign.status === "active" ? "Open agent dialler" : "Campaign not active"}
                  </Button>
                </Link>
                <Link href="/dialler/dashboard" className="block">
                  <Button variant="outline" className="w-full">
                    Supervisor dashboard
                  </Button>
                </Link>
              </CardContent>
            </Card>
          )}
        </div>
      )}

      {/* Tab: Contacts */}
      {tab === "contacts" && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle>Contact list</CardTitle>
            <Button size="sm" variant="ghost" onClick={refreshRecipients}>
              <RefreshCw className="h-3 w-3" />
              Refresh
            </Button>
          </CardHeader>
          <CardContent>
            {recipients.length === 0 ? (
              <p className="py-8 text-center text-sm text-muted-foreground">
                No contacts yet. Upload a CSV from the &ldquo;Upload CSV&rdquo; tab.
              </p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="border-b text-left text-xs text-muted-foreground">
                      <th className="pb-2 pr-3 font-medium">Contact</th>
                      <th className="pb-2 pr-3 font-medium">Phone</th>
                      <th className="pb-2 pr-3 font-medium">Status</th>
                      <th className="pb-2 pr-3 font-medium">Attempts</th>
                      <th className="pb-2 font-medium">Disposition</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {recipients.map((r) => (
                      <tr key={r.id} className={r.is_dnc ? "opacity-50" : ""}>
                        <td className="py-2 pr-3 font-medium">
                          {r.display_name ?? "—"}
                          {r.is_dnc && (
                            <Badge tone="rose" className="ml-2 text-xs">DNC</Badge>
                          )}
                        </td>
                        <td className="py-2 pr-3 text-muted-foreground">{r.phone ?? "—"}</td>
                        <td className="py-2 pr-3">
                          <Badge tone={STATUS_TONE[r.status] ?? "slate"}>{r.status}</Badge>
                        </td>
                        <td className="py-2 pr-3 text-muted-foreground">{r.attempt_count}</td>
                        <td className="py-2">
                          {r.disposition_code ? (
                            <span className="font-mono text-xs">{r.disposition_code}</span>
                          ) : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* Tab: Upload CSV */}
      {tab === "upload" && (
        <Card>
          <CardHeader>
            <CardTitle>Upload contacts (CSV)</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-sm text-muted-foreground">
              CSV must include a phone column (accepts: <code>phone</code>, <code>mobile</code>,{" "}
              <code>telephone</code>). Optional: <code>name</code>, <code>email</code>.
              Duplicate phones and DNC numbers are automatically skipped.
            </p>

            <form onSubmit={handleUpload} className="space-y-3">
              <div
                className="flex flex-col items-center justify-center rounded-lg border-2 border-dashed border-muted-foreground/30 bg-muted/20 p-8 text-center cursor-pointer hover:border-muted-foreground/50 transition-colors"
                onClick={() => fileRef.current?.click()}
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const f = e.dataTransfer.files[0];
                  if (f) setUploadFile(f);
                }}
              >
                <Upload className="mb-2 h-6 w-6 text-muted-foreground" />
                {uploadFile ? (
                  <p className="text-sm font-medium">{uploadFile.name}</p>
                ) : (
                  <>
                    <p className="text-sm font-medium">Drag & drop a CSV file here</p>
                    <p className="text-xs text-muted-foreground">or click to browse</p>
                  </>
                )}
                <input
                  ref={fileRef}
                  type="file"
                  accept=".csv"
                  className="hidden"
                  onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
                />
              </div>

              {uploadError && (
                <p className="text-sm text-red-500">{uploadError}</p>
              )}

              {uploadResult && (
                <div className="rounded-md bg-green-50 p-3 text-sm text-green-800 dark:bg-green-900/20 dark:text-green-300">
                  <p className="font-medium">Upload complete</p>
                  <ul className="mt-1 space-y-0.5 text-xs">
                    {Object.entries(uploadResult).map(([k, v]) => (
                      <li key={k}>{k.replace(/_/g, " ")}: {String(v)}</li>
                    ))}
                  </ul>
                </div>
              )}

              <Button type="submit" disabled={!uploadFile || uploading}>
                <Upload className="h-4 w-4" />
                {uploading ? "Uploading…" : "Upload"}
              </Button>
            </form>
          </CardContent>
        </Card>
      )}

      {/* Tab: DNC */}
      {tab === "dnc" && (
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>Add to DNC list</CardTitle>
            </CardHeader>
            <CardContent>
              <form onSubmit={handleAddDnc} className="flex gap-2">
                <Input
                  placeholder="+91 98765 43210"
                  value={newDncPhone}
                  onChange={(e) => setNewDncPhone(e.target.value)}
                  className="flex-1"
                />
                <Input
                  placeholder="Reason (optional)"
                  value={newDncReason}
                  onChange={(e) => setNewDncReason(e.target.value)}
                  className="flex-1"
                />
                <Button type="submit" disabled={!newDncPhone}>
                  <Ban className="h-4 w-4" />
                  Add
                </Button>
              </form>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>DNC entries ({dnc.length})</CardTitle>
            </CardHeader>
            <CardContent>
              {dnc.length === 0 ? (
                <p className="py-6 text-center text-sm text-muted-foreground">
                  No entries. The DNC list is shared across all campaigns in your organisation.
                </p>
              ) : (
                <div className="space-y-1">
                  {dnc.map((entry) => (
                    <div
                      key={entry.id}
                      className="flex items-center justify-between rounded-md border px-3 py-2 text-sm"
                    >
                      <div>
                        <span className="font-mono font-medium">{entry.phone}</span>
                        {entry.reason && (
                          <span className="ml-2 text-muted-foreground">— {entry.reason}</span>
                        )}
                      </div>
                      <span className="text-xs text-muted-foreground capitalize">{entry.source}</span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  );
}
