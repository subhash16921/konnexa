"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { Megaphone, Phone, MessageSquare, Plus, X } from "lucide-react";
import { toast } from "sonner";

import { isServiceMissing, upgradePrompt, useOrg } from "@/components/org-context";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import type { Campaign } from "@/lib/api";

const STATUS_TONE: Record<string, "cyan" | "emerald" | "slate" | "rose" | "orange"> = {
  active: "cyan",
  running: "cyan",
  completed: "emerald",
  draft: "slate",
  paused: "orange",
  cancelled: "rose",
};

const TIMEZONES = [
  "Asia/Kolkata",
  "America/New_York",
  "America/Chicago",
  "America/Los_Angeles",
  "Europe/London",
  "Europe/Berlin",
  "Asia/Tokyo",
  "Asia/Singapore",
  "Australia/Sydney",
];

interface Props {
  initialCampaigns: Campaign[];
}

export function CampaignList({ initialCampaigns }: Props) {
  const router = useRouter();
  const { entitlements } = useOrg();
  const [campaigns, setCampaigns] = useState<Campaign[]>(initialCampaigns);
  const [showForm, setShowForm] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [form, setForm] = useState({
    name: "",
    campaign_type: "voice",
    calling_hours_start: "08:00",
    calling_hours_end: "20:00",
    campaign_timezone: "Asia/Kolkata",
    max_daily_attempts: 3,
    acw_timeout_seconds: 30,
    amd_enabled: false,
    voicemail_recording_url: "",
  });

  function set<K extends keyof typeof form>(key: K, value: (typeof form)[K]) {
    setForm((f) => ({ ...f, [key]: value }));
  }

  const selectedTypeMissing = isServiceMissing(entitlements, `${form.campaign_type}:outbound`);

  // Default the select to the first entitled type once entitlements load —
  // never leave a disabled option pre-selected (display only; server enforces).
  useEffect(() => {
    if (entitlements === null) return;
    setForm((f) => {
      if (!isServiceMissing(entitlements, `${f.campaign_type}:outbound`)) return f;
      const firstEntitled = ["voice", "sms", "whatsapp"].find(
        (t) => !isServiceMissing(entitlements, `${t}:outbound`),
      );
      return firstEntitled ? { ...f, campaign_type: firstEntitled } : f;
    });
    // form.campaign_type in deps re-normalizes after the post-create reset to "voice"
  }, [entitlements, form.campaign_type]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    setError(null);

    const body = {
      name: form.name,
      campaign_type: form.campaign_type,
      ...(form.campaign_type === "voice"
        ? {
            calling_hours_start: form.calling_hours_start + ":00",
            calling_hours_end: form.calling_hours_end + ":00",
            campaign_timezone: form.campaign_timezone,
            max_daily_attempts: Number(form.max_daily_attempts),
            acw_timeout_seconds: Number(form.acw_timeout_seconds),
            amd_enabled: form.amd_enabled,
            voicemail_recording_url: form.voicemail_recording_url || null,
          }
        : {}),
    };

    try {
      const res = await fetch("/api/campaigns", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail ?? `Error ${res.status}`);
      }
      const created: Campaign = await res.json();
      setCampaigns((c) => [created, ...c]);
      setShowForm(false);
      setForm({
        name: "",
        campaign_type: "voice",
        calling_hours_start: "08:00",
        calling_hours_end: "20:00",
        campaign_timezone: "Asia/Kolkata",
        max_daily_attempts: 3,
        acw_timeout_seconds: 30,
        amd_enabled: false,
        voicemail_recording_url: "",
      });
      toast.success("Campaign created");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to create campaign";
      setError(msg);
      toast.error(msg);
    } finally {
      setSaving(false);
    }
  }

  async function handleStatusChange(campaignId: string, newStatus: string) {
    const res = await fetch(`/api/campaigns/${campaignId}/status`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: newStatus }),
    });
    if (res.ok) {
      // API returns {status, queue_loaded} — not a Campaign. Optimistic local update.
      setCampaigns((cs) =>
        cs.map((c) => (c.id === campaignId ? { ...c, status: newStatus } : c))
      );
      const label: Record<string, string> = { active: "activated", paused: "paused" };
      toast.success(`Campaign ${label[newStatus] ?? newStatus}`);
    } else {
      const data = await res.json().catch(() => ({}));
      toast.error(data.detail ?? `Failed to update status`);
    }
  }

  return (
    <>
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-normal">Campaigns</h1>
          <p className="mt-1 max-w-3xl text-sm text-muted-foreground">
            Power dialler campaigns for outbound voice calling. Create a campaign, upload
            contacts, then let agents dial through the list.
          </p>
        </div>
        <Button onClick={() => setShowForm((s) => !s)} className="w-full sm:w-auto">
          {showForm ? <X className="h-4 w-4" /> : <Plus className="h-4 w-4" />}
          {showForm ? "Cancel" : "New campaign"}
        </Button>
      </div>

      {showForm && (
        <Card className="mb-6">
          <CardHeader>
            <CardTitle>Create campaign</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={handleCreate} className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-1 sm:col-span-2">
                  <label className="text-sm font-medium">Campaign name</label>
                  <Input
                    required
                    value={form.name}
                    onChange={(e) => set("name", e.target.value)}
                    placeholder="Q3 Lead Re-engagement"
                  />
                </div>

                <div className="space-y-1">
                  <label className="text-sm font-medium">Type</label>
                  <select
                    className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm"
                    value={form.campaign_type}
                    onChange={(e) => set("campaign_type", e.target.value)}
                  >
                    {/* Display gating only (AD-3) — activation is enforced server-side */}
                    <option
                      value="voice"
                      disabled={isServiceMissing(entitlements, "voice:outbound")}
                    >
                      Voice (power dialler)
                      {isServiceMissing(entitlements, "voice:outbound") ? " — not in your subscription" : ""}
                    </option>
                    <option value="sms" disabled={isServiceMissing(entitlements, "sms:outbound")}>
                      SMS{isServiceMissing(entitlements, "sms:outbound") ? " — not in your subscription" : ""}
                    </option>
                    <option
                      value="whatsapp"
                      disabled={isServiceMissing(entitlements, "whatsapp:outbound")}
                    >
                      WhatsApp
                      {isServiceMissing(entitlements, "whatsapp:outbound") ? " — not in your subscription" : ""}
                    </option>
                  </select>
                  {isServiceMissing(entitlements, `${form.campaign_type}:outbound`) && (
                    <p className="text-xs font-medium text-amber-600">
                      {upgradePrompt(form.campaign_type)}
                    </p>
                  )}
                </div>

                {form.campaign_type === "voice" && (
                  <>
                    <div className="space-y-1">
                      <label className="text-sm font-medium">Timezone</label>
                      <select
                        className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm"
                        value={form.campaign_timezone}
                        onChange={(e) => set("campaign_timezone", e.target.value)}
                      >
                        {TIMEZONES.map((tz) => (
                          <option key={tz} value={tz}>{tz}</option>
                        ))}
                      </select>
                    </div>

                    <div className="space-y-1">
                      <label className="text-sm font-medium">Call window start</label>
                      <Input
                        type="time"
                        value={form.calling_hours_start}
                        onChange={(e) => set("calling_hours_start", e.target.value)}
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-sm font-medium">Call window end</label>
                      <Input
                        type="time"
                        value={form.calling_hours_end}
                        onChange={(e) => set("calling_hours_end", e.target.value)}
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-sm font-medium">Max daily attempts per contact</label>
                      <Input
                        type="number"
                        min={1}
                        max={10}
                        value={form.max_daily_attempts}
                        onChange={(e) => set("max_daily_attempts", Number(e.target.value))}
                      />
                    </div>

                    <div className="space-y-1">
                      <label className="text-sm font-medium">ACW timeout (seconds)</label>
                      <Input
                        type="number"
                        min={10}
                        max={300}
                        value={form.acw_timeout_seconds}
                        onChange={(e) => set("acw_timeout_seconds", Number(e.target.value))}
                      />
                    </div>

                    <div className="flex items-center gap-3 sm:col-span-2">
                      <input
                        type="checkbox"
                        id="amd_enabled"
                        checked={form.amd_enabled}
                        onChange={(e) => set("amd_enabled", e.target.checked)}
                        className="h-4 w-4 rounded border-input"
                      />
                      <label htmlFor="amd_enabled" className="text-sm font-medium">
                        Enable answering machine detection (AMD)
                      </label>
                    </div>

                    {form.amd_enabled && (
                      <div className="space-y-1 sm:col-span-2">
                        <label className="text-sm font-medium">Voicemail recording URL</label>
                        <Input
                          type="url"
                          value={form.voicemail_recording_url}
                          onChange={(e) => set("voicemail_recording_url", e.target.value)}
                          placeholder="https://your-cdn.example.com/voicemail.mp3"
                        />
                        <p className="text-xs text-muted-foreground">
                          Publicly accessible MP3 or WAV played when an answering machine is detected.
                        </p>
                      </div>
                    )}
                  </>
                )}
              </div>

              {error && <p className="text-sm text-red-500">{error}</p>}

              <div className="flex justify-end gap-2 pt-2">
                <Button type="button" variant="outline" onClick={() => setShowForm(false)}>
                  Cancel
                </Button>
                <Button type="submit" disabled={saving || selectedTypeMissing}>
                  {saving ? "Creating…" : "Create campaign"}
                </Button>
              </div>
            </form>
          </CardContent>
        </Card>
      )}

      <div className="grid gap-3">
        {campaigns.length === 0 ? (
          <Card>
            <CardContent className="py-12 text-center">
              <Megaphone className="mx-auto mb-3 h-8 w-8 text-muted-foreground/40" />
              <p className="text-sm text-muted-foreground">No campaigns yet. Create one above.</p>
            </CardContent>
          </Card>
        ) : (
          campaigns.map((campaign) => (
            <Card key={campaign.id} className="hover:bg-muted/30 transition-colors">
              <CardContent className="p-4">
                <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      {campaign.campaign_type === "voice" ? (
                        <Phone className="h-4 w-4 shrink-0 text-muted-foreground" />
                      ) : (
                        <MessageSquare className="h-4 w-4 shrink-0 text-muted-foreground" />
                      )}
                      <Link
                        href={`/campaigns/${campaign.id}`}
                        className="truncate text-sm font-semibold hover:underline"
                      >
                        {campaign.name}
                      </Link>
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground capitalize">
                      {campaign.campaign_type}
                      {campaign.campaign_type === "voice" && campaign.calling_hours_start
                        ? ` · ${campaign.calling_hours_start.slice(0, 5)}–${campaign.calling_hours_end?.slice(0, 5)} ${campaign.campaign_timezone ?? ""}`
                        : ""}
                    </p>
                  </div>

                  <div className="flex items-center gap-2">
                    <Badge tone={STATUS_TONE[campaign.status] ?? "slate"}>
                      {campaign.status}
                    </Badge>
                    {campaign.status === "draft" && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleStatusChange(campaign.id, "active")}
                      >
                        Activate
                      </Button>
                    )}
                    {campaign.status === "active" && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleStatusChange(campaign.id, "paused")}
                      >
                        Pause
                      </Button>
                    )}
                    {campaign.status === "paused" && (
                      <Button
                        size="sm"
                        variant="outline"
                        onClick={() => handleStatusChange(campaign.id, "active")}
                      >
                        Resume
                      </Button>
                    )}
                    <Link href={`/campaigns/${campaign.id}`}>
                      <Button size="sm" variant="ghost">View</Button>
                    </Link>
                  </div>
                </div>

                {campaign.campaign_type === "voice" && (
                  <div className="mt-3 grid grid-cols-3 gap-3 text-xs">
                    <div>
                      <p className="text-muted-foreground">ACW timeout</p>
                      <p className="font-medium">{campaign.acw_timeout_seconds}s</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">Max attempts/day</p>
                      <p className="font-medium">{campaign.max_daily_attempts}</p>
                    </div>
                    <div>
                      <p className="text-muted-foreground">AMD</p>
                      <p className="font-medium">{campaign.amd_enabled ? "On" : "Off"}</p>
                    </div>
                  </div>
                )}
              </CardContent>
            </Card>
          ))
        )}
      </div>
    </>
  );
}
