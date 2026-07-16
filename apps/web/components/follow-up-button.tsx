"use client";

import { useEffect, useRef, useState } from "react";
import { CalendarClock } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

// One-tap follow-up scheduling (persona gap #1: the follow-up engine).
// Creates a Task assigned to the current agent, due at a preset time —
// it then surfaces in the tasks queue, the dashboard follow-ups tile,
// and overdue-first ordering. No new model: follow-ups ARE tasks.
const PRESETS: { label: string; due: () => Date }[] = [
  {
    label: "Later today",
    due: () => {
      const d = new Date();
      d.setHours(18, 0, 0, 0);
      if (d.getTime() >= Date.now()) return d;
      // Past 18:00 — nudge two hours out, but never spill into tomorrow
      // (that would mislabel a "later today" task as due overnight).
      const soon = new Date(Date.now() + 2 * 3600_000);
      const endOfDay = new Date();
      endOfDay.setHours(23, 59, 0, 0);
      return soon < endOfDay ? soon : endOfDay;
    },
  },
  {
    label: "Tomorrow",
    due: () => {
      const d = new Date();
      d.setDate(d.getDate() + 1);
      d.setHours(10, 0, 0, 0);
      return d;
    },
  },
  {
    label: "In 3 days",
    due: () => {
      const d = new Date();
      d.setDate(d.getDate() + 3);
      d.setHours(10, 0, 0, 0);
      return d;
    },
  },
  {
    label: "Next week",
    due: () => {
      const d = new Date();
      d.setDate(d.getDate() + 7);
      d.setHours(10, 0, 0, 0);
      return d;
    },
  },
];

export function FollowUpButton({
  contactId,
  contactName,
  size = "sm",
}: {
  contactId: string;
  contactName: string;
  size?: "sm" | "default";
}) {
  const [open, setOpen] = useState(false);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    function onDown(e: MouseEvent) {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  async function schedule(due: Date, label: string) {
    setBusy(true);
    try {
      const me = await fetch("/api/auth/me").then((r) => (r.ok ? r.json() : null));
      const res = await fetch("/api/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: note.trim()
            ? `Follow up with ${contactName}: ${note.trim()}`
            : `Follow up with ${contactName}`,
          contact_id: contactId,
          due_at: due.toISOString(),
          priority: "normal",
          ...(me?.user_id ? { assigned_to_user_id: me.user_id } : {}),
        }),
      });
      if (!res.ok) throw new Error();
      toast.success(`Follow-up scheduled — ${label.toLowerCase()}`);
      setNote("");
      setOpen(false);
    } catch {
      toast.error("Could not schedule the follow-up");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="relative" ref={boxRef}>
      <Button
        variant="outline"
        size={size}
        aria-label={`Schedule follow-up with ${contactName}`}
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
      >
        <CalendarClock className="h-3.5 w-3.5" />
        Follow-up
      </Button>
      {open && (
        <div className="absolute right-0 top-full z-30 mt-1 w-64 rounded-lg border bg-background p-3 shadow-lg">
          <p className="mb-2 text-xs font-medium text-muted-foreground">
            Follow up with {contactName}
          </p>
          <Input
            placeholder="What's it about? (optional)"
            value={note}
            onChange={(e) => setNote(e.target.value)}
            className="mb-2 h-8 text-sm"
            aria-label="Follow-up note"
          />
          <div className="grid grid-cols-2 gap-1.5">
            {PRESETS.map((p) => (
              <button
                key={p.label}
                type="button"
                disabled={busy}
                onClick={() => void schedule(p.due(), p.label)}
                className="rounded-md border px-2 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground disabled:opacity-50"
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
