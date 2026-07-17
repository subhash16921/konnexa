"use client";

import { useEffect, useState } from "react";
import { Copy, Loader2, Trash2, Webhook } from "lucide-react";
import { toast } from "sonner";

import { ConfirmModal } from "@/components/confirm-modal";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface Endpoint {
  id: string;
  url: string;
  events: string[];
  active: boolean;
  last_delivery_at: string | null;
  last_error: string | null;
  failure_count: number;
}

/** Outbound-webhook management (owner/admin): register endpoints, choose events,
 * see the signing secret once, send a test, enable/disable, delete. */
export function WebhooksCard() {
  const [endpoints, setEndpoints] = useState<Endpoint[]>([]);
  const [eventTypes, setEventTypes] = useState<Record<string, string>>({});
  const [url, setUrl] = useState("");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [creating, setCreating] = useState(false);
  const [newSecret, setNewSecret] = useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Endpoint | null>(null);
  const [deleting, setDeleting] = useState(false);

  async function load() {
    const [e, t] = await Promise.all([
      fetch("/api/webhook-endpoints").then((r) => (r.ok ? r.json() : [])),
      fetch("/api/webhook-endpoints/events").then((r) => (r.ok ? r.json() : {})),
    ]);
    setEndpoints(e);
    setEventTypes(t);
  }

  useEffect(() => {
    load();
  }, []);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (selected.size === 0) {
      toast.error("Select at least one event");
      return;
    }
    setCreating(true);
    try {
      const res = await fetch("/api/webhook-endpoints", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: url.trim(), events: [...selected] }),
      });
      if (res.status === 201) {
        const created = await res.json();
        setNewSecret(created.secret);
        setUrl("");
        setSelected(new Set());
        await load();
      } else {
        const d = await res.json().catch(() => null);
        toast.error(d?.detail ?? "Could not create endpoint");
      }
    } finally {
      setCreating(false);
    }
  }

  async function toggleActive(ep: Endpoint) {
    const res = await fetch(`/api/webhook-endpoints/${ep.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ active: !ep.active }),
    });
    if (res.ok) await load();
  }

  async function test(ep: Endpoint) {
    const res = await fetch(`/api/webhook-endpoints/${ep.id}/test`, { method: "POST" });
    const d = await res.json().catch(() => null);
    if (d?.delivered) toast.success("Test event delivered");
    else toast.error(`Test failed: ${d?.last_error ?? "unknown"}`);
    await load();
  }

  async function remove() {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const res = await fetch(`/api/webhook-endpoints/${deleteTarget.id}`, { method: "DELETE" });
      if (res.status === 204) {
        toast.success("Endpoint removed");
        await load();
      }
    } finally {
      setDeleting(false);
      setDeleteTarget(null);
    }
  }

  function toggleEvent(ev: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(ev)) next.delete(ev);
      else next.add(ev);
      return next;
    });
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <Webhook className="h-4 w-4 text-primary" />
          <CardTitle>Webhooks</CardTitle>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-muted-foreground">
          Get a signed <code className="rounded bg-muted px-1 py-0.5 text-xs">POST</code> to your
          URL when events happen, instead of polling. Verify the{" "}
          <code className="rounded bg-muted px-1 py-0.5 text-xs">X-Konnexa-Signature</code> header
          (HMAC-SHA256 of the body with your secret).
        </p>

        {newSecret && (
          <div className="space-y-2 rounded-md border border-emerald-300 bg-emerald-50 p-3 dark:border-emerald-800 dark:bg-emerald-950/30">
            <p className="text-sm font-medium text-emerald-800 dark:text-emerald-300">
              Signing secret — copy it now, it won&rsquo;t be shown again:
            </p>
            <div className="flex items-center gap-2">
              <code className="flex-1 break-all rounded bg-background px-2 py-1 font-mono text-xs">
                {newSecret}
              </code>
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  navigator.clipboard.writeText(newSecret);
                  toast.success("Copied");
                }}
              >
                <Copy className="h-4 w-4" />
              </Button>
            </div>
            <Button size="sm" variant="ghost" onClick={() => setNewSecret(null)}>
              Done
            </Button>
          </div>
        )}

        {endpoints.length > 0 && (
          <div className="divide-y rounded-md border text-sm">
            {endpoints.map((ep) => (
              <div key={ep.id} className="flex items-center justify-between gap-2 px-3 py-2">
                <div className="min-w-0">
                  <p className="truncate font-medium">{ep.url}</p>
                  <p className="text-xs text-muted-foreground">
                    {ep.events.join(", ")}
                    {!ep.active && " · disabled"}
                    {ep.failure_count > 0 && ` · ${ep.failure_count} recent failure(s)`}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1">
                  <Button size="sm" variant="ghost" onClick={() => void test(ep)}>
                    Test
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => void toggleActive(ep)}>
                    {ep.active ? "Disable" : "Enable"}
                  </Button>
                  <button
                    onClick={() => setDeleteTarget(ep)}
                    className="text-muted-foreground transition-colors hover:text-rose-600"
                    aria-label="Remove endpoint"
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        <form onSubmit={create} className="space-y-3 border-t pt-4">
          <p className="text-sm font-medium">Add an endpoint</p>
          <Input
            placeholder="https://your-app.com/webhooks/konnexa"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            required
          />
          <div className="flex flex-wrap gap-2">
            {Object.entries(eventTypes).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => toggleEvent(id)}
                title={label}
                className={
                  selected.has(id)
                    ? "rounded-full border border-primary bg-primary px-3 py-1 text-xs font-medium text-primary-foreground"
                    : "rounded-full border border-input px-3 py-1 text-xs text-muted-foreground hover:text-foreground"
                }
              >
                {id}
              </button>
            ))}
          </div>
          <Button type="submit" size="sm" disabled={creating || !url.trim()}>
            {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : "Add endpoint"}
          </Button>
        </form>
      </CardContent>

      <ConfirmModal
        open={!!deleteTarget}
        heading="Remove this webhook endpoint?"
        body="Konnexa will stop sending events to this URL immediately."
        confirmLabel="Remove"
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => void remove()}
        busy={deleting}
      />
    </Card>
  );
}
