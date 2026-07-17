"use client";

import { useEffect, useState } from "react";
import { KeyRound, Loader2 } from "lucide-react";
import { toast } from "sonner";

import { ConfirmModal } from "@/components/confirm-modal";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface SSOConfig {
  configured: boolean;
  email_domain?: string | null;
  discovery_url?: string | null;
  client_id?: string | null;
  enabled: boolean;
  enforced: boolean;
  domain_verified: boolean;
  verification_record?: string | null;
}

/** Single sign-on configuration (owner/admin). Opt-in: with no config, the org
 * uses password login as normal. */
export function SSOCard() {
  const [cfg, setCfg] = useState<SSOConfig | null>(null);
  const [domain, setDomain] = useState("");
  const [discovery, setDiscovery] = useState("");
  const [clientId, setClientId] = useState("");
  const [clientSecret, setClientSecret] = useState("");
  const [enforced, setEnforced] = useState(false);
  const [saving, setSaving] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const [verifying, setVerifying] = useState(false);

  async function load() {
    const res = await fetch("/api/auth/sso/config");
    if (res.ok) {
      const c: SSOConfig = await res.json();
      setCfg(c);
      setDomain(c.email_domain ?? "");
      setDiscovery(c.discovery_url ?? "");
      setClientId(c.client_id ?? "");
      setEnforced(c.enforced);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const res = await fetch("/api/auth/sso/config", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email_domain: domain.trim(),
          discovery_url: discovery.trim(),
          client_id: clientId.trim(),
          // Blank on edit keeps the stored secret.
          client_secret: clientSecret.trim() || null,
          enabled: true,
          enforced,
        }),
      });
      if (res.ok) {
        setClientSecret("");
        await load();
        toast.success("Single sign-on saved");
      } else {
        const d = await res.json().catch(() => null);
        toast.error(d?.detail ?? "Could not save SSO");
      }
    } finally {
      setSaving(false);
    }
  }

  async function verify() {
    setVerifying(true);
    try {
      const res = await fetch("/api/auth/sso/verify", { method: "POST" });
      if (res.ok) {
        await load();
        toast.success("Domain verified");
      } else {
        const d = await res.json().catch(() => null);
        toast.error(d?.detail ?? "Domain not verified yet");
      }
    } finally {
      setVerifying(false);
    }
  }

  async function remove() {
    const res = await fetch("/api/auth/sso/config", { method: "DELETE" });
    if (res.status === 204) {
      toast.success("Single sign-on removed");
      setCfg({ configured: false, enabled: false, enforced: false, domain_verified: false });
      setDomain("");
      setDiscovery("");
      setClientId("");
    }
    setConfirmRemove(false);
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <KeyRound className="h-4 w-4 text-primary" />
          <CardTitle>Single sign-on (SSO)</CardTitle>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-muted-foreground">
          Let your team sign in with your identity provider (Microsoft Entra / Azure AD, Google
          Workspace, Okta — any OIDC provider). Optional: without SSO, everyone signs in with
          email and password as usual.
        </p>
        {cfg?.configured && cfg.domain_verified && (
          <p className="text-sm font-medium text-emerald-600 dark:text-emerald-400">
            SSO is active for <span className="font-mono">@{cfg.email_domain}</span>
            {cfg.enforced ? " (required — password login disabled for this domain)" : ""}.
          </p>
        )}
        {cfg?.configured && !cfg.domain_verified && (
          <div className="space-y-2 rounded-md border border-amber-300 bg-amber-50 p-3 text-sm dark:border-amber-800 dark:bg-amber-950/30">
            <p className="font-medium text-amber-800 dark:text-amber-300">
              Verify you own @{cfg.email_domain} before SSO activates.
            </p>
            <p className="text-xs text-muted-foreground">
              Add this <span className="font-mono">TXT</span> record to your domain&rsquo;s DNS,
              then click Verify:
            </p>
            <code className="block break-all rounded bg-background px-2 py-1 font-mono text-xs">
              {cfg.verification_record}
            </code>
            <Button size="sm" onClick={() => void verify()} disabled={verifying}>
              {verifying ? <Loader2 className="h-4 w-4 animate-spin" /> : "Verify domain"}
            </Button>
          </div>
        )}

        <form onSubmit={save} className="space-y-3">
          <div>
            <label className="mb-1.5 block text-sm font-medium">Email domain</label>
            <Input
              placeholder="yourcompany.com"
              value={domain}
              onChange={(e) => setDomain(e.target.value)}
              required
            />
          </div>
          <div>
            <label className="mb-1.5 block text-sm font-medium">OIDC discovery URL</label>
            <Input
              placeholder="https://login.microsoftonline.com/<tenant>/v2.0/.well-known/openid-configuration"
              value={discovery}
              onChange={(e) => setDiscovery(e.target.value)}
              required
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label className="mb-1.5 block text-sm font-medium">Client ID</label>
              <Input value={clientId} onChange={(e) => setClientId(e.target.value)} required />
            </div>
            <div>
              <label className="mb-1.5 block text-sm font-medium">
                Client secret {cfg?.configured && "(leave blank to keep)"}
              </label>
              <Input
                type="password"
                value={clientSecret}
                onChange={(e) => setClientSecret(e.target.value)}
                placeholder={cfg?.configured ? "••••••••" : ""}
              />
            </div>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={enforced}
              onChange={(e) => setEnforced(e.target.checked)}
            />
            Require SSO — disable password login for this domain
          </label>
          <div className="flex gap-2">
            <Button type="submit" size="sm" disabled={saving}>
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : "Save SSO"}
            </Button>
            {cfg?.configured && (
              <Button
                type="button"
                size="sm"
                variant="outline"
                className="text-rose-600 hover:border-rose-300 hover:text-rose-700"
                onClick={() => setConfirmRemove(true)}
              >
                Remove SSO
              </Button>
            )}
          </div>
        </form>
      </CardContent>

      <ConfirmModal
        open={confirmRemove}
        heading="Remove single sign-on?"
        body="Your team will go back to email + password login. Any SSO-only enforcement is lifted."
        confirmLabel="Remove SSO"
        onCancel={() => setConfirmRemove(false)}
        onConfirm={() => void remove()}
      />
    </Card>
  );
}
