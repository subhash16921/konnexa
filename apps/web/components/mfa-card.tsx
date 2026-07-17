"use client";

import { useEffect, useState } from "react";
import { KeyRound, Loader2, ShieldCheck, ShieldAlert } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

type Phase = "idle" | "setup" | "backup";

/** Two-factor authentication (TOTP) enrolment + management, for every role.
 * Setup uses a manual entry key (every authenticator app supports "enter a
 * key"); the code is verified before MFA turns on, and backup codes are shown
 * once. */
export function MfaCard() {
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [orgRequired, setOrgRequired] = useState(false);
  const [phase, setPhase] = useState<Phase>("idle");
  const [secret, setSecret] = useState("");
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [backupCodes, setBackupCodes] = useState<string[]>([]);

  async function loadStatus() {
    try {
      const res = await fetch("/api/auth/mfa/status");
      if (res.ok) {
        const s = await res.json();
        setEnabled(s.enabled);
        setOrgRequired(s.org_required);
      } else {
        setEnabled(false);
      }
    } catch {
      setEnabled(false);
    }
  }

  useEffect(() => {
    loadStatus();
  }, []);

  async function beginSetup() {
    setBusy(true);
    try {
      const res = await fetch("/api/auth/mfa/setup", { method: "POST" });
      if (!res.ok) {
        toast.error("Could not start setup");
        return;
      }
      const s = await res.json();
      setSecret(s.secret);
      setPhase("setup");
    } finally {
      setBusy(false);
    }
  }

  async function confirmEnable(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await fetch("/api/auth/mfa/enable", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: code.trim() }),
      });
      if (res.status === 200) {
        const { backup_codes } = await res.json();
        setBackupCodes(backup_codes);
        setCode("");
        setEnabled(true);
        setPhase("backup");
        toast.success("Two-factor authentication is on");
        return;
      }
      const b = await res.json().catch(() => null);
      toast.error(b?.detail ?? "Invalid code");
    } finally {
      setBusy(false);
    }
  }

  async function disable(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const res = await fetch("/api/auth/mfa/disable", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code: code.trim() }),
      });
      if (res.status === 204) {
        setEnabled(false);
        setCode("");
        toast.success("Two-factor authentication turned off");
        return;
      }
      const b = await res.json().catch(() => null);
      toast.error(b?.detail ?? "Could not disable");
    } finally {
      setBusy(false);
    }
  }

  function downloadCodes() {
    const blob = new Blob([backupCodes.join("\n") + "\n"], { type: "text/plain" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "konnexa-backup-codes.txt";
    a.click();
  }

  const grouped = secret.replace(/(.{4})/g, "$1 ").trim();

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <KeyRound className="h-4 w-4 text-primary" />
          <CardTitle>Two-factor authentication</CardTitle>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {enabled === null ? (
          <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
        ) : enabled && phase !== "backup" ? (
          <>
            <p className="flex items-center gap-2 text-sm font-medium text-emerald-600 dark:text-emerald-400">
              <ShieldCheck className="h-4 w-4" /> Enabled — a code is required at every sign-in.
            </p>
            {orgRequired ? (
              <p className="text-sm text-muted-foreground">
                Your organisation requires two-factor authentication, so it can&rsquo;t be turned
                off.
              </p>
            ) : (
              <form onSubmit={disable} className="space-y-2">
                <label className="block text-sm font-medium">
                  Turn off — enter a current code or a backup code
                </label>
                <Input
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  placeholder="123456"
                />
                <Button type="submit" variant="outline" disabled={busy || !code.trim()}>
                  {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : "Turn off"}
                </Button>
              </form>
            )}
          </>
        ) : phase === "backup" ? (
          <div className="space-y-3">
            <p className="flex items-center gap-2 text-sm font-medium">
              <ShieldCheck className="h-4 w-4 text-emerald-600" /> Save your backup codes
            </p>
            <p className="text-sm text-muted-foreground">
              Each code works once if you lose your authenticator. Store them somewhere safe —
              they won&rsquo;t be shown again.
            </p>
            <div className="grid grid-cols-2 gap-1.5 rounded-md border bg-muted/40 p-3 font-mono text-sm">
              {backupCodes.map((c) => (
                <span key={c}>{c}</span>
              ))}
            </div>
            <div className="flex gap-2">
              <Button variant="outline" onClick={downloadCodes}>
                Download codes
              </Button>
              <Button onClick={() => setPhase("idle")}>Done</Button>
            </div>
          </div>
        ) : phase === "setup" ? (
          <form onSubmit={confirmEnable} className="space-y-3">
            <p className="text-sm text-muted-foreground">
              In your authenticator app (Google Authenticator, Microsoft Authenticator, Authy, …)
              add an account and enter this setup key:
            </p>
            <div className="rounded-md border bg-muted/40 p-3 font-mono text-sm tracking-wider break-all">
              {grouped}
            </div>
            <div>
              <label className="mb-1.5 block text-sm font-medium">
                Then enter the 6-digit code it shows
              </label>
              <Input
                value={code}
                onChange={(e) => setCode(e.target.value)}
                inputMode="numeric"
                autoComplete="one-time-code"
                placeholder="123456"
                autoFocus
              />
            </div>
            <div className="flex gap-2">
              <Button type="submit" disabled={busy || code.trim().length < 6}>
                {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : "Verify & enable"}
              </Button>
              <Button type="button" variant="outline" onClick={() => setPhase("idle")}>
                Cancel
              </Button>
            </div>
          </form>
        ) : (
          <>
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <ShieldAlert className="h-4 w-4 text-amber-500" />
              {orgRequired
                ? "Your organisation requires two-factor authentication. Set it up now."
                : "Add a second factor with an authenticator app for stronger account security."}
            </p>
            <Button onClick={beginSetup} disabled={busy}>
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : "Set up two-factor"}
            </Button>
          </>
        )}
      </CardContent>
    </Card>
  );
}
