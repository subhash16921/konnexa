"use client";

import { useEffect, useState } from "react";
import { Loader2, ShieldCheck } from "lucide-react";
import { toast } from "sonner";

import { ConfirmModal } from "@/components/confirm-modal";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface ContactHit {
  id: string;
  display_name: string;
}

/** DPDP / data-subject console (owner/admin): retention policy + export and
 * right-to-erasure for an individual contact. */
export function DataPrivacyCard() {
  const [recordingDays, setRecordingDays] = useState("");
  const [messageDays, setMessageDays] = useState("");
  const [savingPolicy, setSavingPolicy] = useState(false);

  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<ContactHit[]>([]);
  const [selected, setSelected] = useState<ContactHit | null>(null);
  const [confirmErase, setConfirmErase] = useState(false);
  const [erasing, setErasing] = useState(false);

  useEffect(() => {
    fetch("/api/organizations/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((o) => {
        if (!o) return;
        setRecordingDays(o.recording_retention_days ? String(o.recording_retention_days) : "");
        setMessageDays(o.message_retention_days ? String(o.message_retention_days) : "");
      })
      .catch(() => {});
  }, []);

  async function savePolicy() {
    setSavingPolicy(true);
    try {
      const body: Record<string, number | null> = {
        recording_retention_days: recordingDays ? Number(recordingDays) : null,
        message_retention_days: messageDays ? Number(messageDays) : null,
      };
      const res = await fetch("/api/organizations/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        const d = await res.json().catch(() => null);
        toast.error(d?.detail ?? "Could not save retention policy");
        return;
      }
      toast.success("Retention policy saved");
    } finally {
      setSavingPolicy(false);
    }
  }

  async function runRetention() {
    const res = await fetch("/api/privacy/retention/run", { method: "POST" });
    if (res.ok) {
      const { redacted } = await res.json();
      toast.success(`Retention run complete — ${redacted} message(s) redacted`);
    } else {
      toast.error("Could not run retention");
    }
  }

  async function search(q: string) {
    setQuery(q);
    setSelected(null);
    if (q.trim().length < 2) {
      setHits([]);
      return;
    }
    const res = await fetch(`/api/contacts?q=${encodeURIComponent(q)}&limit=8`);
    if (res.ok) {
      const rows = await res.json();
      setHits(rows.map((r: ContactHit) => ({ id: r.id, display_name: r.display_name })));
    }
  }

  async function erase() {
    if (!selected) return;
    setErasing(true);
    try {
      const res = await fetch(`/api/privacy/contacts/${selected.id}/erase`, { method: "POST" });
      if (res.ok) {
        const { counts } = await res.json();
        toast.success(
          `Erased — ${counts.messages} message(s), ${counts.calls} call(s), ${counts.channels} channel(s) scrubbed`,
        );
        setSelected(null);
        setQuery("");
        setHits([]);
      } else {
        const d = await res.json().catch(() => null);
        toast.error(d?.detail ?? "Could not erase contact");
      }
    } finally {
      setErasing(false);
      setConfirmErase(false);
    }
  }

  const numField =
    "w-24 rounded-md border border-input bg-background px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring";

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-primary" />
          <CardTitle>Data &amp; privacy</CardTitle>
        </div>
      </CardHeader>
      <CardContent className="space-y-5">
        {/* Retention policy */}
        <div className="space-y-3">
          <p className="text-sm font-medium">Retention policy</p>
          <p className="text-xs text-muted-foreground">
            Leave blank to keep data indefinitely. Message bodies and call recordings older than
            the window are redacted; thread and call metadata are kept.
          </p>
          <div className="flex flex-wrap items-center gap-4">
            <label className="flex items-center gap-2 text-sm">
              Recordings
              <input
                className={numField}
                inputMode="numeric"
                placeholder="days"
                value={recordingDays}
                onChange={(e) => setRecordingDays(e.target.value.replace(/\D/g, ""))}
              />
            </label>
            <label className="flex items-center gap-2 text-sm">
              Messages
              <input
                className={numField}
                inputMode="numeric"
                placeholder="days"
                value={messageDays}
                onChange={(e) => setMessageDays(e.target.value.replace(/\D/g, ""))}
              />
            </label>
            <Button size="sm" onClick={savePolicy} disabled={savingPolicy}>
              {savingPolicy ? <Loader2 className="h-4 w-4 animate-spin" /> : "Save policy"}
            </Button>
            <Button size="sm" variant="outline" onClick={runRetention}>
              Run now
            </Button>
          </div>
        </div>

        {/* Data-subject request */}
        <div className="space-y-3 border-t pt-4">
          <p className="text-sm font-medium">Data-subject request</p>
          <p className="text-xs text-muted-foreground">
            Export everything you hold about a contact, or erase their personal data on request
            (DPDP / GDPR). Erasure is irreversible.
          </p>
          <Input
            placeholder="Search a contact by name…"
            value={query}
            onChange={(e) => void search(e.target.value)}
          />
          {hits.length > 0 && !selected && (
            <div className="max-h-40 overflow-y-auto rounded-md border text-sm">
              {hits.map((h) => (
                <button
                  key={h.id}
                  onClick={() => setSelected(h)}
                  className="block w-full px-3 py-1.5 text-left hover:bg-muted"
                >
                  {h.display_name}
                </button>
              ))}
            </div>
          )}
          {selected && (
            <div className="flex flex-wrap items-center gap-2 rounded-md border bg-muted/40 px-3 py-2 text-sm">
              <span className="font-medium">{selected.display_name}</span>
              <div className="ml-auto flex gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() =>
                    window.location.assign(`/api/privacy/contacts/${selected.id}/export`)
                  }
                >
                  Export data
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  className="text-rose-600 hover:border-rose-300 hover:text-rose-700"
                  onClick={() => setConfirmErase(true)}
                >
                  Erase
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setSelected(null)}>
                  Clear
                </Button>
              </div>
            </div>
          )}
        </div>
      </CardContent>

      <ConfirmModal
        open={confirmErase}
        heading={`Erase ${selected?.display_name ?? "this contact"}?`}
        body="This permanently removes their name, phone numbers, message and note contents, and call recordings. It cannot be undone. An audit record of the erasure is kept."
        confirmLabel="Erase permanently"
        onCancel={() => setConfirmErase(false)}
        onConfirm={() => void erase()}
        busy={erasing}
      />
    </Card>
  );
}
