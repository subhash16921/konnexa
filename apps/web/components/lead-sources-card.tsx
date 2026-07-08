"use client";

import { useCallback, useEffect, useState } from "react";
import { Check, ChevronDown, ChevronRight, Copy, Loader2, Plus, Trash2, Webhook } from "lucide-react";
import { toast } from "sonner";

import { ConfirmModal } from "@/components/confirm-modal";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface LeadWebhook {
  id: string;
  name: string;
  field_mapping: Record<string, string>;
  automation: { task?: { enabled: boolean; title: string }; campaign_id?: string };
  last_delivery_at: string | null;
  last_delivery_status: string | null;
  created_at: string;
}

interface LeadWebhookCreated extends LeadWebhook {
  url: string;
  token: string;
}

interface Delivery {
  id: string;
  received_at: string;
  status: string;
  error: string | null;
  raw_payload: Record<string, unknown>;
}

interface CampaignOption {
  id: string;
  name: string;
  status: string;
}

interface MappingRow {
  key: string;
  target: string;
}

const MAPPING_TARGETS = ["phone", "name", "given_name", "family_name", "email"];
const FINISHED = new Set(["completed", "cancelled", "archived"]);

function statusBadge(status: string | null) {
  if (!status) return <span className="rounded-full border bg-muted px-2 py-0.5 text-xs text-muted-foreground">never delivered</span>;
  const styles: Record<string, string> = {
    ok: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/30 dark:text-emerald-400",
    invalid: "bg-amber-50 text-amber-700 dark:bg-amber-950/30 dark:text-amber-400",
    error: "bg-rose-50 text-rose-700 dark:bg-rose-950/30 dark:text-rose-400",
    failed: "bg-rose-50 text-rose-700 dark:bg-rose-950/30 dark:text-rose-400",
    processed: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/30 dark:text-emerald-400",
  };
  return (
    <span className={`rounded-full border px-2 py-0.5 text-xs font-medium ${styles[status] ?? "bg-muted text-muted-foreground"}`}>
      {status}
    </span>
  );
}

function snippets(url: string, token: string, mapping: MappingRow[]) {
  const sample: Record<string, string> = {};
  const rows = mapping.filter((r) => r.key.trim());
  if (rows.length === 0) {
    sample.phone = "+919876543210";
    sample.name = "Meena Kumar";
  } else {
    for (const r of rows) sample[r.key] = r.target === "phone" ? "+919876543210" : `<${r.target}>`;
  }
  const body = JSON.stringify(sample, null, 2);
  return [
    {
      label: "Generic (curl)",
      text: `curl -X POST '${url}' \\\n  -H 'Authorization: Bearer ${token}' \\\n  -H 'Content-Type: application/json' \\\n  -d '${JSON.stringify(sample)}'`,
    },
    {
      label: "Zapier",
      text: `1. Add action "Webhooks by Zapier" → POST\n2. URL: ${url}\n3. Payload type: JSON — map your trigger fields, e.g.\n${body}\n4. Headers: Authorization = Bearer ${token}`,
    },
    {
      label: "Pabbly Connect",
      text: `1. Add action "API by Pabbly" → POST\n2. Endpoint URL: ${url}\n3. Set header Authorization = Bearer ${token}\n4. JSON body — map your trigger fields, e.g.\n${body}`,
    },
  ];
}

export function LeadSourcesCard({ canManage }: { canManage: boolean }) {
  const [webhooks, setWebhooks] = useState<LeadWebhook[]>([]);
  const [campaigns, setCampaigns] = useState<CampaignOption[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);

  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState("");
  const [mapping, setMapping] = useState<MappingRow[]>([]);
  const [taskEnabled, setTaskEnabled] = useState(false);
  const [taskTitle, setTaskTitle] = useState("Follow up with {name}");
  const [campaignId, setCampaignId] = useState("");
  const [creating, setCreating] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [created, setCreated] = useState<LeadWebhookCreated | null>(null);
  const [createdMapping, setCreatedMapping] = useState<MappingRow[]>([]);
  const [copied, setCopied] = useState<string | null>(null);

  const [confirmDelete, setConfirmDelete] = useState<LeadWebhook | null>(null);
  const [deleting, setDeleting] = useState(false);

  const [expanded, setExpanded] = useState<string | null>(null);
  const [deliveries, setDeliveries] = useState<Record<string, Delivery[]>>({});
  const [loadingDeliveries, setLoadingDeliveries] = useState<string | null>(null);
  const [deliveriesError, setDeliveriesError] = useState<string | null>(null);

  const load = useCallback(async () => {
    // A failed list fetch must never masquerade as "no lead sources yet" —
    // an admin with live integrations would read that as data loss.
    try {
      const res = await fetch("/api/leads/webhooks");
      if (!res.ok) throw new Error(`Error ${res.status}`);
      setWebhooks(await res.json());
      setLoadError(false);
    } catch {
      setLoadError(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!canManage) return;
    void load();
    void (async () => {
      try {
        const res = await fetch("/api/campaigns");
        if (!res.ok) return; // enrolment select just shows "Off"
        const data = await res.json();
        const list: CampaignOption[] = Array.isArray(data) ? data : (data.items ?? []);
        setCampaigns(list.filter((c) => !FINISHED.has(c.status)));
      } catch {
        // non-fatal: campaign enrolment stays available via recreate later
      }
    })();
  }, [canManage, load]);

  if (!canManage) return null;

  const copy = async (value: string, key: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(key);
      setTimeout(() => setCopied(null), 1500);
    } catch {
      toast.error("Copy failed — select the text and copy manually.");
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setCreating(true);
    setFormError(null);
    const field_mapping: Record<string, string> = {};
    for (const row of mapping) {
      // Both sides required: an empty target would land as a "" metadata key.
      if (row.key.trim() && row.target.trim()) field_mapping[row.key.trim()] = row.target.trim();
    }
    const automation: LeadWebhook["automation"] = {};
    if (taskEnabled) automation.task = { enabled: true, title: taskTitle };
    if (campaignId) automation.campaign_id = campaignId;
    try {
      const res = await fetch("/api/leads/webhooks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, field_mapping, automation }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        // Pydantic 422s carry an error array — surface the messages, not JSON.
        const detail =
          typeof data.detail === "string"
            ? data.detail
            : Array.isArray(data.detail)
              ? data.detail
                  .map((e: { msg?: string }) => e.msg ?? "")
                  .filter(Boolean)
                  .join("; ")
              : `Error ${res.status}`;
        throw new Error(detail || `Error ${res.status}`);
      }
      setCreated(data as LeadWebhookCreated);
      setCreatedMapping(mapping);
      setShowForm(false);
      setName("");
      setMapping([]);
      setTaskEnabled(false);
      setTaskTitle("Follow up with {name}");
      setCampaignId("");
      toast.success("Lead source created — copy the token now, it is shown only once.");
      void load();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to create lead source");
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async () => {
    if (!confirmDelete) return;
    setDeleting(true);
    try {
      const res = await fetch(`/api/leads/webhooks/${confirmDelete.id}`, { method: "DELETE" });
      if (!res.ok) throw new Error(`Error ${res.status}`);
      toast.success(`"${confirmDelete.name}" revoked — its token stopped working immediately.`);
      if (created?.id === confirmDelete.id) setCreated(null);
      setConfirmDelete(null);
      void load();
    } catch {
      toast.error("Failed to revoke lead source");
    } finally {
      setDeleting(false);
    }
  };

  const toggleDeliveries = async (id: string) => {
    if (expanded === id) {
      setExpanded(null);
      return;
    }
    setExpanded(id);
    setDeliveriesError(null);
    // Always refetch on expand: cached results go stale against
    // last_delivery_at, and a cached failure must never read as "no
    // deliveries yet" forever.
    setLoadingDeliveries(id);
    try {
      const res = await fetch(`/api/leads/webhooks/${id}/deliveries`);
      if (!res.ok) throw new Error(`Error ${res.status}`);
      const data: Delivery[] = await res.json();
      setDeliveries((prev) => ({ ...prev, [id]: data }));
    } catch {
      setDeliveriesError(id);
    } finally {
      setLoadingDeliveries(null);
    }
  };

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Webhook className="h-4 w-4 text-primary" />
            <CardTitle>Lead sources</CardTitle>
          </div>
          {!showForm && !created && (
            <Button size="sm" variant="outline" onClick={() => setShowForm(true)}>
              <Plus className="h-4 w-4" /> Add lead source
            </Button>
          )}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {/* One-time token reveal */}
        {created && (
          <div className="space-y-3 rounded-lg border border-amber-300 bg-amber-50/60 p-3 dark:border-amber-700 dark:bg-amber-950/20">
            <p className="text-sm font-medium">
              &ldquo;{created.name}&rdquo; is live. Copy the token now — it is shown only once.
            </p>
            {[
              { label: "Webhook URL", value: created.url, key: "url" },
              { label: "Bearer token", value: created.token, key: "token" },
            ].map(({ label, value, key }) => (
              <div key={key} className="rounded-lg border bg-background p-2">
                <p className="mb-1 text-xs text-muted-foreground">{label}</p>
                <div className="flex items-center gap-2">
                  <code className="flex-1 truncate text-xs">{value}</code>
                  <button
                    onClick={() => void copy(value, key)}
                    className="shrink-0 text-muted-foreground hover:text-foreground"
                    aria-label={`Copy ${label}`}
                  >
                    {copied === key ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                  </button>
                </div>
              </div>
            ))}
            <div className="space-y-2">
              <p className="text-xs font-medium uppercase text-muted-foreground">Setup snippets</p>
              {snippets(created.url, created.token, createdMapping).map((s) => (
                <div key={s.label} className="rounded-lg border bg-background p-2">
                  <div className="mb-1 flex items-center justify-between">
                    <p className="text-xs font-medium">{s.label}</p>
                    <button
                      onClick={() => void copy(s.text, s.label)}
                      className="text-muted-foreground hover:text-foreground"
                      aria-label={`Copy ${s.label} snippet`}
                    >
                      {copied === s.label ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                    </button>
                  </div>
                  <pre className="max-h-40 overflow-auto whitespace-pre-wrap break-all text-xs text-muted-foreground">{s.text}</pre>
                </div>
              ))}
            </div>
            <Button size="sm" variant="outline" onClick={() => setCreated(null)}>
              Done — I saved the token
            </Button>
          </div>
        )}

        {/* Existing webhooks */}
        {loading ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : loadError ? (
          <div className="flex items-center justify-between rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">
            <span>Couldn&apos;t load lead sources.</span>
            <Button size="sm" variant="outline" onClick={() => void load()}>
              Retry
            </Button>
          </div>
        ) : webhooks.length === 0 && !created ? (
          <p className="text-sm text-muted-foreground">
            No lead sources yet. Connect your website form, Zapier, or Pabbly to feed leads straight into Contacts.
          </p>
        ) : (
          <div className="divide-y rounded-lg border">
            {webhooks.map((w) => (
              <div key={w.id} className="px-3 py-2.5">
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-sm font-medium">{w.name}</p>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      created {new Date(w.created_at).toLocaleDateString()}
                      {w.last_delivery_at
                        ? ` · last delivery ${new Date(w.last_delivery_at).toLocaleString()}`
                        : ""}
                    </p>
                    <div className="mt-1 flex flex-wrap items-center gap-1.5">
                      {statusBadge(w.last_delivery_status)}
                      {w.automation?.task?.enabled && (
                        <span className="rounded-full border bg-muted px-2 py-0.5 text-xs text-muted-foreground">auto-task</span>
                      )}
                      {w.automation?.campaign_id && (
                        <span className="rounded-full border bg-muted px-2 py-0.5 text-xs text-muted-foreground">campaign</span>
                      )}
                    </div>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <button
                      onClick={() => void toggleDeliveries(w.id)}
                      className="flex items-center gap-0.5 text-xs text-muted-foreground hover:text-foreground"
                      aria-expanded={expanded === w.id}
                    >
                      {expanded === w.id ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
                      Deliveries
                    </button>
                    <button
                      onClick={() => setConfirmDelete(w)}
                      className="text-muted-foreground hover:text-rose-600"
                      aria-label={`Revoke ${w.name}`}
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </div>
                {expanded === w.id && (
                  <div className="mt-2 space-y-1.5">
                    {loadingDeliveries === w.id ? (
                      <p className="text-xs text-muted-foreground">Loading deliveries…</p>
                    ) : deliveriesError === w.id ? (
                      <p className="text-xs text-rose-600">
                        Couldn&apos;t load deliveries — collapse and try again.
                      </p>
                    ) : (deliveries[w.id] ?? []).length === 0 ? (
                      <p className="text-xs text-muted-foreground">No deliveries yet.</p>
                    ) : (
                      (deliveries[w.id] ?? []).map((d) => (
                        <div key={d.id} className="rounded-md border bg-muted/30 p-2">
                          <div className="flex items-center justify-between gap-2">
                            <p className="text-xs text-muted-foreground">{new Date(d.received_at).toLocaleString()}</p>
                            {statusBadge(d.status)}
                          </div>
                          {d.error && <p className="mt-1 break-all text-xs text-rose-600">{d.error}</p>}
                          <pre className="mt-1 max-h-28 overflow-auto text-xs text-muted-foreground">
                            {JSON.stringify(d.raw_payload, null, 2)}
                          </pre>
                        </div>
                      ))
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {/* Create form */}
        {showForm && (
          <form onSubmit={(e) => void handleCreate(e)} className="space-y-3 rounded-lg border bg-muted/30 p-4">
            <p className="text-sm font-medium">New lead source</p>
            <Input
              placeholder="Name, e.g. website-form"
              value={name}
              onChange={(e) => setName(e.target.value)}
              required
              maxLength={72}
            />
            <div className="space-y-2">
              <p className="text-xs font-medium uppercase text-muted-foreground">Field mapping (optional)</p>
              <p className="text-xs text-muted-foreground">
                Leave empty to accept common keys (phone/mobile, name, email). One row must map to phone when used.
              </p>
              {mapping.map((row, i) => (
                <div key={i} className="flex items-center gap-2">
                  <Input
                    placeholder="payload key"
                    value={row.key}
                    onChange={(e) =>
                      setMapping((prev) => prev.map((r, j) => (j === i ? { ...r, key: e.target.value } : r)))
                    }
                    className="text-sm"
                  />
                  <span className="text-xs text-muted-foreground">→</span>
                  <Input
                    list="lead-mapping-targets"
                    placeholder="target"
                    value={row.target}
                    onChange={(e) =>
                      setMapping((prev) => prev.map((r, j) => (j === i ? { ...r, target: e.target.value } : r)))
                    }
                    className="text-sm"
                  />
                  <button
                    type="button"
                    onClick={() => setMapping((prev) => prev.filter((_, j) => j !== i))}
                    className="text-muted-foreground hover:text-rose-600"
                    aria-label="Remove mapping row"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
              <datalist id="lead-mapping-targets">
                {MAPPING_TARGETS.map((t) => (
                  <option key={t} value={t} />
                ))}
              </datalist>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setMapping((prev) => [...prev, { key: "", target: prev.length === 0 ? "phone" : "" }])}
              >
                <Plus className="h-3.5 w-3.5" /> Add mapping
              </Button>
            </div>
            <div className="space-y-2">
              <p className="text-xs font-medium uppercase text-muted-foreground">Automation</p>
              <label className="flex items-center gap-1.5 text-sm">
                <input
                  type="checkbox"
                  checked={taskEnabled}
                  onChange={(e) => setTaskEnabled(e.target.checked)}
                  className="h-4 w-4 rounded border-gray-300"
                />
                Create a follow-up task for each new lead
              </label>
              {taskEnabled && (
                <div>
                  <Input value={taskTitle} onChange={(e) => setTaskTitle(e.target.value)} maxLength={200} />
                  <p className="mt-1 text-xs text-muted-foreground">
                    Placeholders: {"{name}"}, {"{phone}"}, {"{source}"}
                  </p>
                </div>
              )}
              <label className="block text-sm">
                <span className="mb-1 block text-xs text-muted-foreground">Enrol new leads in a campaign</span>
                <select
                  value={campaignId}
                  onChange={(e) => setCampaignId(e.target.value)}
                  className="w-full rounded-md border bg-background px-3 py-2 text-sm"
                >
                  <option value="">Off</option>
                  {campaigns.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {formError && <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{formError}</p>}
            <div className="flex gap-2">
              <Button type="submit" size="sm" disabled={creating}>
                {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Plus className="h-4 w-4" />}
                {creating ? "Creating…" : "Create lead source"}
              </Button>
              <Button type="button" size="sm" variant="outline" onClick={() => setShowForm(false)}>
                Cancel
              </Button>
            </div>
          </form>
        )}
      </CardContent>

      <ConfirmModal
        open={confirmDelete !== null}
        heading={confirmDelete ? `Revoke "${confirmDelete.name}"?` : ""}
        body="Its token stops working immediately and any integration using it will fail. Past deliveries stay in the audit log but are no longer viewable here. This cannot be undone."
        confirmLabel="Revoke"
        busyLabel="Revoking…"
        busy={deleting}
        onConfirm={() => void handleDelete()}
        onCancel={() => setConfirmDelete(null)}
      />
    </Card>
  );
}
