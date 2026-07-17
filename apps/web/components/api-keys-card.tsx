"use client";

import { useEffect, useState } from "react";
import { Copy, KeyRound, Loader2, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { ConfirmModal } from "@/components/confirm-modal";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface ApiKey {
  id: string;
  name: string;
  prefix: string;
  scopes: string[];
  last_used_at: string | null;
  created_at: string;
}

/** API-key management (owner/admin): create keys for the public API, see the
 * secret once, revoke. */
export function ApiKeysCard() {
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [scopeOptions, setScopeOptions] = useState<Record<string, string>>({});
  const [creating, setCreating] = useState(false);
  const [name, setName] = useState("");
  const [selectedScopes, setSelectedScopes] = useState<Set<string>>(new Set());
  const [newSecret, setNewSecret] = useState<string | null>(null);
  const [revokeTarget, setRevokeTarget] = useState<ApiKey | null>(null);
  const [revoking, setRevoking] = useState(false);

  async function load() {
    const [k, s] = await Promise.all([
      fetch("/api/api-keys").then((r) => (r.ok ? r.json() : [])),
      fetch("/api/api-keys/scopes").then((r) => (r.ok ? r.json() : {})),
    ]);
    setKeys(k);
    setScopeOptions(s);
  }

  useEffect(() => {
    load();
  }, []);

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (selectedScopes.size === 0) {
      toast.error("Select at least one scope");
      return;
    }
    setCreating(true);
    try {
      const res = await fetch("/api/api-keys", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: name.trim(), scopes: [...selectedScopes] }),
      });
      if (res.status === 201) {
        const created = await res.json();
        setNewSecret(created.secret);
        setName("");
        setSelectedScopes(new Set());
        await load();
      } else {
        const d = await res.json().catch(() => null);
        toast.error(d?.detail ?? "Could not create key");
      }
    } finally {
      setCreating(false);
    }
  }

  async function revoke() {
    if (!revokeTarget) return;
    setRevoking(true);
    try {
      const res = await fetch(`/api/api-keys/${revokeTarget.id}`, { method: "DELETE" });
      if (res.status === 204) {
        toast.success("Key revoked");
        await load();
      } else {
        toast.error("Could not revoke key");
      }
    } finally {
      setRevoking(false);
      setRevokeTarget(null);
    }
  }

  function toggleScope(s: string) {
    setSelectedScopes((prev) => {
      const next = new Set(prev);
      if (next.has(s)) next.delete(s);
      else next.add(s);
      return next;
    });
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <KeyRound className="h-4 w-4 text-primary" />
          <CardTitle>API keys</CardTitle>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-muted-foreground">
          Programmatic access to the Konnexa API. Authenticate with the{" "}
          <code className="rounded bg-muted px-1 py-0.5 text-xs">X-API-Key</code> header. The
          secret is shown once at creation — store it securely.
        </p>

        {newSecret && (
          <div className="space-y-2 rounded-md border border-emerald-300 bg-emerald-50 p-3 dark:border-emerald-800 dark:bg-emerald-950/30">
            <p className="text-sm font-medium text-emerald-800 dark:text-emerald-300">
              Your new key — copy it now, it won&rsquo;t be shown again:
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

        {/* Existing keys */}
        {keys.length > 0 && (
          <div className="divide-y rounded-md border text-sm">
            {keys.map((k) => (
              <div key={k.id} className="flex items-center justify-between gap-2 px-3 py-2">
                <div className="min-w-0">
                  <p className="font-medium">
                    {k.name} <span className="font-mono text-xs text-muted-foreground">kxk_{k.prefix}…</span>
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {k.scopes.join(", ")} ·{" "}
                    {k.last_used_at
                      ? `last used ${new Date(k.last_used_at).toLocaleDateString()}`
                      : "never used"}
                  </p>
                </div>
                <button
                  onClick={() => setRevokeTarget(k)}
                  className="shrink-0 text-muted-foreground transition-colors hover:text-rose-600"
                  aria-label="Revoke key"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))}
          </div>
        )}

        {/* Create */}
        <form onSubmit={create} className="space-y-3 border-t pt-4">
          <p className="text-sm font-medium">Create a key</p>
          <Input
            placeholder="Key name (e.g. Zapier integration)"
            value={name}
            onChange={(e) => setName(e.target.value)}
            required
          />
          <div className="flex flex-wrap gap-2">
            {Object.entries(scopeOptions).map(([id, label]) => (
              <button
                key={id}
                type="button"
                onClick={() => toggleScope(id)}
                className={
                  selectedScopes.has(id)
                    ? "rounded-full border border-primary bg-primary px-3 py-1 text-xs font-medium text-primary-foreground"
                    : "rounded-full border border-input px-3 py-1 text-xs text-muted-foreground hover:text-foreground"
                }
                title={label}
              >
                {id}
              </button>
            ))}
          </div>
          <Button type="submit" size="sm" disabled={creating || !name.trim()}>
            {creating ? <Loader2 className="h-4 w-4 animate-spin" /> : "Create key"}
          </Button>
        </form>
      </CardContent>

      <ConfirmModal
        open={!!revokeTarget}
        heading={`Revoke "${revokeTarget?.name}"?`}
        body="Any integration using this key will immediately stop working. This cannot be undone."
        confirmLabel="Revoke key"
        onCancel={() => setRevokeTarget(null)}
        onConfirm={() => void revoke()}
        busy={revoking}
      />
    </Card>
  );
}
