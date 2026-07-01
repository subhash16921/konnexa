"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  FilePlus2,
  Filter,
  MessageSquareText,
  Phone,
  Search,
  Trash2,
  X,
} from "lucide-react";

import type { Call, Contact, Conversation, Task } from "@/lib/api";
import { useSoftphone } from "@/components/softphone-context";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

// ── Constants ─────────────────────────────────────────────────────────────────

const LIFECYCLE_TONES: Record<string, "cyan" | "emerald" | "slate"> = {
  lead: "cyan",
  customer: "emerald",
  patient: "emerald",
  inactive: "slate",
};

const LIFECYCLE_OPTIONS = ["lead", "customer", "inactive"];
const CONSENT_OPTIONS = ["unknown", "opted_in", "opted_out"];

function formatDue(isoString: string | null): string {
  if (!isoString) return "No due date";
  const d = new Date(isoString);
  const now = new Date();
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const tomorrowStart = new Date(todayStart.getTime() + 86_400_000);
  const time = d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false });
  if (d >= todayStart && d < tomorrowStart) return `Today, ${time}`;
  if (d >= tomorrowStart && d < new Date(tomorrowStart.getTime() + 86_400_000))
    return `Tomorrow, ${time}`;
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" }) + `, ${time}`;
}

function initials(name: string) {
  return name
    .split(" ")
    .map((w) => w[0])
    .join("")
    .toUpperCase()
    .slice(0, 2);
}

function primaryChannel(contact: Contact) {
  return contact.channels.find((c) => c.is_primary) ?? contact.channels[0] ?? null;
}

function voiceChannel(contact: Contact) {
  return contact.channels.find((c) => c.channel_type === "voice") ?? null;
}

function label(val: string) {
  return val.replace("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

// ── Toast ─────────────────────────────────────────────────────────────────────

function Toast({ message, type }: { message: string; type: "success" | "error" }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className={cn(
        "fixed bottom-6 right-6 z-[100] flex items-center gap-2 rounded-lg px-4 py-3 text-sm font-medium shadow-lg",
        type === "success"
          ? "bg-emerald-600 text-white"
          : "bg-rose-600 text-white",
      )}
    >
      {type === "success" && <CheckCircle2 className="h-4 w-4 shrink-0" />}
      {message}
    </div>
  );
}

function useToast() {
  const [toast, setToast] = useState<{ message: string; type: "success" | "error" } | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const show = useCallback((message: string, type: "success" | "error" = "success") => {
    if (timerRef.current) clearTimeout(timerRef.current);
    setToast({ message, type });
    timerRef.current = setTimeout(() => setToast(null), 3000);
  }, []);

  return { toast, show };
}

// ── Skeleton ──────────────────────────────────────────────────────────────────

function ContactRowSkeleton() {
  return (
    <div className="flex items-center gap-3 px-4 py-3">
      <div className="h-8 w-8 shrink-0 animate-pulse rounded-full bg-muted" />
      <div className="flex-1 space-y-1.5">
        <div className="h-3 w-2/3 animate-pulse rounded bg-muted" />
        <div className="h-2.5 w-1/2 animate-pulse rounded bg-muted" />
      </div>
      <div className="h-5 w-14 animate-pulse rounded-full bg-muted" />
    </div>
  );
}

function DetailSkeleton() {
  return (
    <div className="space-y-5">
      <Card>
        <CardContent className="flex items-center gap-4 pt-5">
          <div className="h-12 w-12 animate-pulse rounded-full bg-muted" />
          <div className="flex-1 space-y-2">
            <div className="h-4 w-1/3 animate-pulse rounded bg-muted" />
            <div className="h-3 w-1/2 animate-pulse rounded bg-muted" />
          </div>
        </CardContent>
      </Card>
      <Card>
        <CardContent className="grid gap-4 pt-5 sm:grid-cols-2">
          {[...Array(4)].map((_, i) => (
            <div key={i} className="space-y-1.5">
              <div className="h-2.5 w-16 animate-pulse rounded bg-muted" />
              <div className="h-3.5 w-28 animate-pulse rounded bg-muted" />
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}

// ── Filter bar ────────────────────────────────────────────────────────────────

interface Filters {
  lifecycle_stage: string;
  consent_status: string;
  source: string;
}

const EMPTY_FILTERS: Filters = { lifecycle_stage: "", consent_status: "", source: "" };

function FilterBar({
  filters,
  onChange,
}: {
  filters: Filters;
  onChange: (f: Filters) => void;
}) {
  const hasActive = Object.values(filters).some(Boolean);
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Filter className="h-3.5 w-3.5 shrink-0 text-muted-foreground" aria-hidden />
      <select
        aria-label="Filter by stage"
        value={filters.lifecycle_stage}
        onChange={(e) => onChange({ ...filters, lifecycle_stage: e.target.value })}
        className="h-8 rounded-md border bg-background px-2 text-xs"
      >
        <option value="">All stages</option>
        {LIFECYCLE_OPTIONS.map((o) => (
          <option key={o} value={o}>{label(o)}</option>
        ))}
      </select>
      <select
        aria-label="Filter by consent"
        value={filters.consent_status}
        onChange={(e) => onChange({ ...filters, consent_status: e.target.value })}
        className="h-8 rounded-md border bg-background px-2 text-xs"
      >
        <option value="">All consent</option>
        {CONSENT_OPTIONS.map((o) => (
          <option key={o} value={o}>{label(o)}</option>
        ))}
      </select>
      {hasActive && (
        <button
          onClick={() => onChange(EMPTY_FILTERS)}
          className="flex h-8 items-center gap-1 rounded-md border px-2 text-xs text-muted-foreground hover:text-foreground"
          aria-label="Clear filters"
        >
          <X className="h-3 w-3" /> Clear
        </button>
      )}
    </div>
  );
}

// ── New Contact Modal ─────────────────────────────────────────────────────────

function NewContactModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (contact: Contact) => void;
}) {
  const [displayName, setDisplayName] = useState("");
  const [whatsapp, setWhatsapp] = useState("");
  const [phone, setPhone] = useState("");
  const [lifecycle, setLifecycle] = useState("lead");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await fetch("/api/contacts", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          display_name: displayName,
          lifecycle_stage: lifecycle,
          whatsapp_number: whatsapp || undefined,
          phone_number: phone || undefined,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.detail ?? data.error ?? "Failed to create contact");
        return;
      }
      onCreated(data);
    } catch {
      setError("Could not connect to server");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 px-4">
      <div className="w-full max-w-sm rounded-xl border bg-background shadow-xl">
        <div className="flex items-center justify-between border-b px-5 py-4">
          <h2 className="text-base font-semibold">Add contact</h2>
          <button onClick={onClose} aria-label="Close" className="text-muted-foreground hover:text-foreground">
            <X className="h-4 w-4" />
          </button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-4 px-5 py-5">
          <div className="space-y-2">
            <label htmlFor="new-display-name" className="text-sm font-medium">
              Full name <span className="text-rose-500">*</span>
            </label>
            <Input
              id="new-display-name"
              placeholder="Jane Smith"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              required
              autoFocus
            />
          </div>
          <div className="space-y-2">
            <label htmlFor="new-phone" className="text-sm font-medium">Phone number</label>
            <Input id="new-phone" type="tel" placeholder="+91 98765 43210" value={phone} onChange={(e) => setPhone(e.target.value)} />
          </div>
          <div className="space-y-2">
            <label htmlFor="new-whatsapp" className="text-sm font-medium">WhatsApp number</label>
            <Input id="new-whatsapp" placeholder="+91 98765 43210" value={whatsapp} onChange={(e) => setWhatsapp(e.target.value)} />
          </div>
          <div className="space-y-2">
            <label htmlFor="new-lifecycle" className="text-sm font-medium">Stage</label>
            <select
              id="new-lifecycle"
              value={lifecycle}
              onChange={(e) => setLifecycle(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              {LIFECYCLE_OPTIONS.map((o) => <option key={o} value={o}>{label(o)}</option>)}
            </select>
          </div>
          {error && <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}
          <div className="flex gap-2 pt-1">
            <Button type="button" variant="outline" className="flex-1" onClick={onClose}>Cancel</Button>
            <Button type="submit" className="flex-1" disabled={submitting}>
              {submitting ? "Saving…" : "Add contact"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── Edit Contact Modal ────────────────────────────────────────────────────────

function EditContactModal({
  contact,
  onClose,
  onUpdated,
}: {
  contact: Contact;
  onClose: () => void;
  onUpdated: (contact: Contact) => void;
}) {
  const [displayName, setDisplayName] = useState(contact.display_name);
  const [givenName, setGivenName] = useState(contact.given_name ?? "");
  const [familyName, setFamilyName] = useState(contact.family_name ?? "");
  const [lifecycle, setLifecycle] = useState(contact.lifecycle_stage);
  const [consent, setConsent] = useState(contact.consent_status);
  const [source, setSource] = useState(contact.source ?? "");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await fetch(`/api/contacts/${contact.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          display_name: displayName,
          given_name: givenName || null,
          family_name: familyName || null,
          lifecycle_stage: lifecycle,
          consent_status: consent,
          source: source || null,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.detail ?? data.error ?? "Failed to update contact");
        return;
      }
      onUpdated({ ...contact, ...data });
    } catch {
      setError("Could not connect to server");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 px-4">
      <div className="w-full max-w-sm rounded-xl border bg-background shadow-xl">
        <div className="flex items-center justify-between border-b px-5 py-4">
          <h2 className="text-base font-semibold">Edit contact</h2>
          <button onClick={onClose} aria-label="Close" className="text-muted-foreground hover:text-foreground">
            <X className="h-4 w-4" />
          </button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-4 px-5 py-5">
          <div className="space-y-2">
            <label htmlFor="edit-display-name" className="text-sm font-medium">
              Full name <span className="text-rose-500">*</span>
            </label>
            <Input
              id="edit-display-name"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              required
              autoFocus
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2">
              <label htmlFor="edit-given" className="text-sm font-medium">First name</label>
              <Input id="edit-given" value={givenName} onChange={(e) => setGivenName(e.target.value)} />
            </div>
            <div className="space-y-2">
              <label htmlFor="edit-family" className="text-sm font-medium">Last name</label>
              <Input id="edit-family" value={familyName} onChange={(e) => setFamilyName(e.target.value)} />
            </div>
          </div>
          <div className="space-y-2">
            <label htmlFor="edit-lifecycle" className="text-sm font-medium">Stage</label>
            <select
              id="edit-lifecycle"
              value={lifecycle}
              onChange={(e) => setLifecycle(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              {LIFECYCLE_OPTIONS.map((o) => <option key={o} value={o}>{label(o)}</option>)}
            </select>
          </div>
          <div className="space-y-2">
            <label htmlFor="edit-consent" className="text-sm font-medium">Consent</label>
            <select
              id="edit-consent"
              value={consent}
              onChange={(e) => setConsent(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              {CONSENT_OPTIONS.map((o) => <option key={o} value={o}>{label(o)}</option>)}
            </select>
          </div>
          <div className="space-y-2">
            <label htmlFor="edit-source" className="text-sm font-medium">Source</label>
            <Input id="edit-source" placeholder="e.g. referral, website" value={source} onChange={(e) => setSource(e.target.value)} />
          </div>
          {error && <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>}
          <div className="flex gap-2 pt-1">
            <Button type="button" variant="outline" className="flex-1" onClick={onClose}>Cancel</Button>
            <Button type="submit" className="flex-1" disabled={submitting}>
              {submitting ? "Saving…" : "Save changes"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── Confirm Delete Modal ──────────────────────────────────────────────────────

function ConfirmDeleteModal({
  name,
  onCancel,
  onConfirm,
  deleting,
}: {
  name: string;
  onCancel: () => void;
  onConfirm: () => void;
  deleting: boolean;
}) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 px-4">
      <div className="w-full max-w-sm rounded-xl border bg-background shadow-xl">
        <div className="px-5 py-5 text-center">
          <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-full bg-rose-100">
            <Trash2 className="h-5 w-5 text-rose-600" />
          </div>
          <h2 className="text-base font-semibold">Delete contact?</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            <span className="font-medium text-foreground">{name}</span> will be archived and no longer appear in your contact list.
          </p>
        </div>
        <div className="flex gap-3 border-t px-5 py-4">
          <Button variant="outline" className="flex-1" onClick={onCancel} disabled={deleting}>
            Cancel
          </Button>
          <Button
            className="flex-1 bg-rose-600 hover:bg-rose-700"
            onClick={onConfirm}
            disabled={deleting}
          >
            {deleting ? "Deleting…" : "Delete"}
          </Button>
        </div>
      </div>
    </div>
  );
}

// ── History tabs ──────────────────────────────────────────────────────────────

type HistoryTab = "calls" | "tasks" | "conversations";

function HistoryPanel({ contactId }: { contactId: string }) {
  const [tab, setTab] = useState<HistoryTab>("calls");
  const [calls, setCalls] = useState<Call[] | null>(null);
  const [tasks, setTasks] = useState<Task[] | null>(null);
  const [convos, setConvos] = useState<Conversation[] | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      try {
        if (tab === "calls" && calls === null) {
          const res = await fetch(`/api/contacts/${contactId}/calls`);
          if (!cancelled && res.ok) setCalls(await res.json());
        } else if (tab === "tasks" && tasks === null) {
          const res = await fetch(`/api/contacts/${contactId}/tasks`);
          if (!cancelled && res.ok) setTasks(await res.json());
        } else if (tab === "conversations" && convos === null) {
          const res = await fetch(`/api/contacts/${contactId}/conversations`);
          if (!cancelled && res.ok) setConvos(await res.json());
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    load();
    return () => { cancelled = true; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, contactId]);

  // Reset when contact changes
  useEffect(() => {
    setCalls(null);
    setTasks(null);
    setConvos(null);
    setTab("calls");
  }, [contactId]);

  const tabs: { key: HistoryTab; label: string }[] = [
    { key: "calls", label: "Calls" },
    { key: "tasks", label: "Tasks" },
    { key: "conversations", label: "Conversations" },
  ];

  return (
    <Card>
      <CardHeader className="pb-0">
        <div className="flex gap-1 border-b -mx-6 px-6" role="tablist">
          {tabs.map(({ key, label: lbl }) => (
            <button
              key={key}
              role="tab"
              aria-selected={tab === key}
              onClick={() => setTab(key)}
              className={cn(
                "pb-3 px-1 text-sm font-medium border-b-2 transition-colors",
                tab === key
                  ? "border-primary text-foreground"
                  : "border-transparent text-muted-foreground hover:text-foreground",
              )}
            >
              {lbl}
            </button>
          ))}
        </div>
      </CardHeader>
      <CardContent className="pt-4">
        {loading && (
          <div className="space-y-2">
            {[...Array(3)].map((_, i) => (
              <div key={i} className="h-10 animate-pulse rounded-md bg-muted" />
            ))}
          </div>
        )}

        {!loading && tab === "calls" && (
          calls === null || calls.length === 0 ? (
            <p className="py-4 text-center text-sm text-muted-foreground">No calls yet</p>
          ) : (
            <div className="divide-y">
              {calls.map((c) => (
                <div key={c.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <div className="flex items-center gap-2">
                    <Phone className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                    <span className="capitalize">{c.direction}</span>
                    <span className="text-muted-foreground">·</span>
                    <span className={cn("capitalize", c.status === "completed" ? "text-emerald-600" : "text-muted-foreground")}>{c.status}</span>
                  </div>
                  <div className="text-right text-xs text-muted-foreground">
                    {c.started_at ? new Date(c.started_at).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "—"}
                    {c.duration_seconds != null && (
                      <span className="ml-1">· {Math.floor(c.duration_seconds / 60)}m {c.duration_seconds % 60}s</span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )
        )}

        {!loading && tab === "tasks" && (
          tasks === null || tasks.length === 0 ? (
            <p className="py-4 text-center text-sm text-muted-foreground">No tasks assigned</p>
          ) : (
            <div className="divide-y">
              {tasks.map((t) => (
                <div key={t.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className={cn("h-1.5 w-1.5 shrink-0 rounded-full", t.status === "completed" ? "bg-emerald-500" : t.priority === "high" || t.priority === "urgent" ? "bg-rose-500" : "bg-amber-400")} />
                    <span className={cn("truncate", t.status === "completed" && "line-through text-muted-foreground")}>{t.title}</span>
                  </div>
                  <span className="shrink-0 text-xs text-muted-foreground">{formatDue(t.due_at)}</span>
                </div>
              ))}
            </div>
          )
        )}

        {!loading && tab === "conversations" && (
          convos === null || convos.length === 0 ? (
            <p className="py-4 text-center text-sm text-muted-foreground">No conversations yet</p>
          ) : (
            <div className="divide-y">
              {convos.map((c) => (
                <div key={c.id} className="flex items-center justify-between gap-3 py-2.5 text-sm">
                  <div className="flex items-center gap-2 min-w-0">
                    <MessageSquareText className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                    <span className="truncate">{c.subject ?? c.channel_type}</span>
                    <span className={cn("shrink-0 text-xs capitalize", c.status === "open" ? "text-emerald-600" : "text-muted-foreground")}>{c.status}</span>
                  </div>
                  <span className="shrink-0 text-xs text-muted-foreground">
                    {c.last_message_at ? new Date(c.last_message_at).toLocaleDateString("en-IN", { day: "numeric", month: "short" }) : "—"}
                  </span>
                </div>
              ))}
            </div>
          )
        )}
      </CardContent>
    </Card>
  );
}

// ── Contact Detail Panel ──────────────────────────────────────────────────────

function ContactDetail({
  contact,
  onMessage,
  messagingLoading,
  onEdit,
  onDelete,
}: {
  contact: Contact;
  onMessage: () => void;
  messagingLoading: boolean;
  onEdit: () => void;
  onDelete: () => void;
}) {
  const channel = primaryChannel(contact);
  const voice = voiceChannel(contact);
  const tone = LIFECYCLE_TONES[contact.lifecycle_stage] ?? "slate";
  const { requestDial } = useSoftphone();
  const dialNumber = voice?.channel_value ?? channel?.channel_value ?? "";

  return (
    <div className="space-y-5">
      <Card>
        <CardContent className="flex flex-col gap-4 pt-5 md:flex-row md:items-start md:justify-between">
          <div className="flex items-center gap-3">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-primary/10 text-sm font-semibold text-primary">
              {initials(contact.display_name)}
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-xl font-semibold">{contact.display_name}</h2>
                <Badge tone={tone}>{label(contact.lifecycle_stage)}</Badge>
              </div>
              <p className="mt-0.5 text-sm text-muted-foreground">
                {channel ? `${channel.channel_type} · ${channel.channel_value}` : "No contact channel on file"}
              </p>
            </div>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <Button
              variant="outline"
              size="sm"
              disabled={!dialNumber}
              aria-label={`Call ${contact.display_name}`}
              onClick={() => requestDial(dialNumber, contact.display_name)}
            >
              <Phone className="h-4 w-4" /> Call
            </Button>
            <Button
              size="sm"
              disabled={messagingLoading}
              aria-label={`Message ${contact.display_name}`}
              onClick={onMessage}
            >
              <MessageSquareText className="h-4 w-4" />
              {messagingLoading ? "Opening…" : "Message"}
            </Button>
            <Button variant="outline" size="sm" onClick={onEdit} aria-label="Edit contact">
              Edit
            </Button>
            <Button
              variant="outline"
              size="sm"
              onClick={onDelete}
              aria-label="Delete contact"
              className="text-rose-600 hover:border-rose-300 hover:text-rose-700"
            >
              <Trash2 className="h-4 w-4" />
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Contact info</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3 text-sm sm:grid-cols-2">
          <div>
            <p className="text-xs font-medium uppercase text-muted-foreground">Phone</p>
            <p className="mt-0.5">{voice?.channel_value ?? channel?.channel_value ?? "—"}</p>
          </div>
          <div>
            <p className="text-xs font-medium uppercase text-muted-foreground">Stage</p>
            <p className="mt-0.5 capitalize">{contact.lifecycle_stage}</p>
          </div>
          <div>
            <p className="text-xs font-medium uppercase text-muted-foreground">Consent</p>
            <p className="mt-0.5">{label(contact.consent_status)}</p>
          </div>
          <div>
            <p className="text-xs font-medium uppercase text-muted-foreground">Source</p>
            <p className="mt-0.5">{contact.source ?? "—"}</p>
          </div>
          <div className="sm:col-span-2">
            <p className="text-xs font-medium uppercase text-muted-foreground">Added</p>
            <p className="mt-0.5">
              {new Date(contact.created_at).toLocaleDateString("en-IN", {
                day: "numeric",
                month: "short",
                year: "numeric",
              })}
            </p>
          </div>
        </CardContent>
      </Card>

      <HistoryPanel contactId={contact.id} />
    </div>
  );
}

// ── Client shell ──────────────────────────────────────────────────────────────

export function ContactsClient({ initialContacts }: { initialContacts: Contact[] }) {
  const router = useRouter();
  const { toast, show: showToast } = useToast();

  const [contacts, setContacts] = useState<Contact[]>(initialContacts);
  const [loadingList, setLoadingList] = useState(false);
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [showNewModal, setShowNewModal] = useState(false);
  const [editContact, setEditContact] = useState<Contact | null>(null);
  const [deleteContact, setDeleteContact] = useState<Contact | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [startingConv, setStartingConv] = useState(false);

  // Debounced server-side search + filter fetch
  const fetchRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    if (fetchRef.current) clearTimeout(fetchRef.current);
    fetchRef.current = setTimeout(async () => {
      const params = new URLSearchParams();
      if (search) params.set("q", search);
      if (filters.lifecycle_stage) params.set("lifecycle_stage", filters.lifecycle_stage);
      if (filters.consent_status) params.set("consent_status", filters.consent_status);
      if (filters.source) params.set("source", filters.source);

      // Only fetch if something changed from defaults, otherwise use initial data
      const hasAny = search || filters.lifecycle_stage || filters.consent_status || filters.source;
      if (!hasAny) {
        setContacts(initialContacts);
        return;
      }

      setLoadingList(true);
      try {
        const res = await fetch(`/api/contacts?${params}`);
        if (res.ok) setContacts(await res.json());
      } finally {
        setLoadingList(false);
      }
    }, 300);
    return () => { if (fetchRef.current) clearTimeout(fetchRef.current); };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search, filters]);

  function handleCreated(contact: Contact) {
    setContacts((prev) => [contact, ...prev]);
    setSelectedId(contact.id);
    setShowNewModal(false);
    showToast("Contact added");
  }

  function handleUpdated(updated: Contact) {
    setContacts((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
    setEditContact(null);
    showToast("Contact updated");
  }

  async function handleDelete() {
    if (!deleteContact) return;
    setDeleting(true);
    try {
      const res = await fetch(`/api/contacts/${deleteContact.id}`, { method: "DELETE" });
      if (res.ok || res.status === 204) {
        setContacts((prev) => prev.filter((c) => c.id !== deleteContact.id));
        if (selectedId === deleteContact.id) setSelectedId(null);
        setDeleteContact(null);
        showToast("Contact deleted");
      } else {
        showToast("Failed to delete contact", "error");
      }
    } catch {
      showToast("Could not connect to server", "error");
    } finally {
      setDeleting(false);
    }
  }

  async function handleMessage() {
    if (!selectedId) return;
    setStartingConv(true);
    try {
      const res = await fetch("/api/conversations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ contact_id: selectedId }),
      });
      if (res.ok) router.push("/inbox");
    } finally {
      setStartingConv(false);
    }
  }

  const selected = contacts.find((c) => c.id === selectedId) ?? null;

  return (
    <>
      {toast && <Toast message={toast.message} type={toast.type} />}
      {showNewModal && (
        <NewContactModal onClose={() => setShowNewModal(false)} onCreated={handleCreated} />
      )}
      {editContact && (
        <EditContactModal
          contact={editContact}
          onClose={() => setEditContact(null)}
          onUpdated={handleUpdated}
        />
      )}
      {deleteContact && (
        <ConfirmDeleteModal
          name={deleteContact.display_name}
          onCancel={() => setDeleteContact(null)}
          onConfirm={handleDelete}
          deleting={deleting}
        />
      )}

      <div className="mb-5 flex items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-normal">Contacts</h1>
        <Button onClick={() => setShowNewModal(true)}>
          <FilePlus2 className="h-4 w-4" /> Add contact
        </Button>
      </div>

      <div className="grid gap-5 xl:grid-cols-[340px_1fr]">
        <div className="flex flex-col gap-3">
          {/* Search */}
          <div className="relative">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
            <Input
              placeholder="Search contacts…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="pl-9"
              aria-label="Search contacts"
            />
          </div>

          {/* Filters */}
          <FilterBar filters={filters} onChange={setFilters} />

          {/* Contact list */}
          <Card className="overflow-hidden">
            {loadingList ? (
              <div className="divide-y">
                {[...Array(5)].map((_, i) => <ContactRowSkeleton key={i} />)}
              </div>
            ) : contacts.length === 0 ? (
              <div className="flex flex-col items-center gap-3 px-4 py-12 text-center">
                <div className="flex h-12 w-12 items-center justify-center rounded-full bg-muted">
                  <Search className="h-5 w-5 text-muted-foreground" />
                </div>
                <p className="text-sm font-medium">No contacts found</p>
                <p className="text-xs text-muted-foreground">
                  {search || Object.values(filters).some(Boolean)
                    ? "Try adjusting your search or filters."
                    : "Add your first contact to get started."}
                </p>
                {!search && !Object.values(filters).some(Boolean) && (
                  <Button size="sm" variant="outline" onClick={() => setShowNewModal(true)}>
                    <FilePlus2 className="h-3.5 w-3.5" /> Add contact
                  </Button>
                )}
              </div>
            ) : (
              <div role="list" className="divide-y">
                {contacts.map((contact) => {
                  const ch = primaryChannel(contact);
                  const tone = LIFECYCLE_TONES[contact.lifecycle_stage] ?? "slate";
                  return (
                    <button
                      key={contact.id}
                      role="listitem"
                      aria-pressed={selectedId === contact.id}
                      aria-label={contact.display_name}
                      onClick={() => setSelectedId(contact.id)}
                      className={cn(
                        "flex w-full items-center gap-3 px-4 py-3 text-left transition-colors hover:bg-muted",
                        selectedId === contact.id && "bg-muted",
                      )}
                    >
                      <div aria-hidden className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
                        {initials(contact.display_name)}
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium">{contact.display_name}</p>
                        <p className="truncate text-xs text-muted-foreground">
                          {ch?.channel_value ?? "No channel"}
                        </p>
                      </div>
                      <Badge tone={tone}>{contact.lifecycle_stage}</Badge>
                    </button>
                  );
                })}
              </div>
            )}
          </Card>
        </div>

        {selected ? (
          <ContactDetail
            contact={selected}
            onMessage={handleMessage}
            messagingLoading={startingConv}
            onEdit={() => setEditContact(selected)}
            onDelete={() => setDeleteContact(selected)}
          />
        ) : (
          <Card>
            <CardContent className="flex flex-col items-center gap-3 py-20 text-center">
              <div className="flex h-14 w-14 items-center justify-center rounded-full bg-muted">
                <Search className="h-6 w-6 text-muted-foreground" />
              </div>
              <p className="text-sm font-medium text-muted-foreground">Select a contact to view their record</p>
            </CardContent>
          </Card>
        )}
      </div>
    </>
  );
}
