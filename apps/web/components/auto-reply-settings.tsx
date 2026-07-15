"use client";

import { useEffect, useState } from "react";
import { MoonStar } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const DAYS: [string, string][] = [
  ["1", "Mon"],
  ["2", "Tue"],
  ["3", "Wed"],
  ["4", "Thu"],
  ["5", "Fri"],
  ["6", "Sat"],
  ["7", "Sun"],
];

function minutesToTime(m: number): string {
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
}

function timeToMinutes(t: string): number {
  const [h, m] = t.split(":").map(Number);
  return (h || 0) * 60 + (m || 0);
}

/**
 * Tenant-facing after-hours auto-reply settings (WhatsApp). Inbound messages
 * outside the working window get the reply text — once per conversation per
 * off-hours stretch (server-side dedupe).
 */
export function AutoReplySettings() {
  const [loaded, setLoaded] = useState(false);
  const [saving, setSaving] = useState(false);
  const [enabled, setEnabled] = useState(false);
  const [start, setStart] = useState("09:00");
  const [end, setEnd] = useState("19:00");
  const [days, setDays] = useState("123456");
  const [message, setMessage] = useState("");

  useEffect(() => {
    fetch("/api/organizations/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (d) {
          setEnabled(Boolean(d.auto_reply_enabled));
          setStart(minutesToTime(d.business_hours_start ?? 540));
          setEnd(minutesToTime(d.business_hours_end ?? 1140));
          setDays(d.business_days ?? "123456");
          setMessage(d.auto_reply_message ?? "");
        }
      })
      .catch(() => undefined)
      .finally(() => setLoaded(true));
  }, []);

  async function save() {
    if (enabled && !message.trim()) {
      toast.error("Add a reply message before enabling");
      return;
    }
    setSaving(true);
    try {
      const res = await fetch("/api/organizations/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          auto_reply_enabled: enabled,
          business_hours_start: timeToMinutes(start),
          business_hours_end: timeToMinutes(end),
          business_days: days,
          auto_reply_message: message,
        }),
      });
      if (res.ok) toast.success("After-hours auto-reply saved");
      else toast.error((await res.json()).detail ?? "Failed to save");
    } catch {
      toast.error("Could not connect to server");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <MoonStar className="h-4 w-4 text-primary" />
          <CardTitle>After-hours auto-reply</CardTitle>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-muted-foreground">
          Reply automatically to WhatsApp messages that arrive outside working hours — once per
          conversation, in your organisation&apos;s timezone.
        </p>
        {loaded && (
          <>
            <label className="flex items-center gap-2 text-sm font-medium">
              <input
                type="checkbox"
                className="h-4 w-4 accent-primary"
                checked={enabled}
                onChange={(e) => setEnabled(e.target.checked)}
              />
              Enable auto-reply
            </label>
            <div className="flex flex-wrap items-center gap-3">
              <label className="text-sm">
                <span className="mb-1 block text-xs text-muted-foreground">Working from</span>
                <input
                  type="time"
                  value={start}
                  onChange={(e) => setStart(e.target.value)}
                  className="rounded-md border border-input bg-background px-2 py-1.5 text-sm"
                />
              </label>
              <label className="text-sm">
                <span className="mb-1 block text-xs text-muted-foreground">Until</span>
                <input
                  type="time"
                  value={end}
                  onChange={(e) => setEnd(e.target.value)}
                  className="rounded-md border border-input bg-background px-2 py-1.5 text-sm"
                />
              </label>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {DAYS.map(([d, label]) => {
                const active = days.includes(d);
                return (
                  <button
                    key={d}
                    type="button"
                    onClick={() =>
                      setDays((prev) =>
                        active
                          ? prev.replace(d, "")
                          : [...prev, d].sort().join("").replace(/,/g, ""),
                      )
                    }
                    className={`rounded-full border px-3 py-1 text-xs ${
                      active
                        ? "border-primary bg-primary/10 text-primary"
                        : "border-input text-muted-foreground"
                    }`}
                    aria-pressed={active}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
            <textarea
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              maxLength={1000}
              rows={3}
              placeholder="Thanks for reaching out! Our team is offline right now — we'll reply as soon as we're back."
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              aria-label="Auto-reply message"
            />
            <Button size="sm" onClick={() => void save()} disabled={saving}>
              {saving ? "Saving…" : "Save auto-reply"}
            </Button>
          </>
        )}
      </CardContent>
    </Card>
  );
}
