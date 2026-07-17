"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { toast } from "sonner";
import {
  ClipboardList,
  Download,
  FilePlus2,
  Filter,
  MessageSquareText,
  Phone,
  Plus,
  Search,
  Star,
  Tag as TagIcon,
  Trash2,
  Upload,
  X,
} from "lucide-react";

import type { Call, Contact, ContactChannel, Conversation, Tag, Task } from "@/lib/api";
import { ConfirmModal } from "@/components/confirm-modal";
import { ContactCustomFields } from "@/components/contact-custom-fields";
import { ContactExtraDetails } from "@/components/contact-extra-details";
import { FollowUpButton } from "@/components/follow-up-button";
import { roleBelow, useOrg } from "@/components/org-context";
import { useSoftphone } from "@/components/softphone-context";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useKeyboard } from "@/hooks/use-keyboard";
import { cn } from "@/lib/utils";

// ── Constants ─────────────────────────────────────────────────────────────────

const LIFECYCLE_TONES: Record<string, "cyan" | "emerald" | "slate"> = {
  lead: "cyan",
  customer: "emerald",
  inactive: "slate",
};

const TAG_TONE_MAP: Record<string, "slate" | "cyan" | "emerald" | "rose" | "orange"> = {
  slate: "slate",
  cyan: "cyan",
  emerald: "emerald",
  rose: "rose",
  orange: "orange",
};

function TagChip({
  tag,
  onRemove,
}: {
  tag: Tag;
  onRemove?: (id: string) => void;
}) {
  const tone = TAG_TONE_MAP[tag.color] ?? "slate";
  return (
    <Badge tone={tone} className="gap-1">
      {tag.name}
      {onRemove && (
        <button
          onClick={(e) => { e.stopPropagation(); onRemove(tag.id); }}
          aria-label={`Remove tag ${tag.name}`}
          className="ml-0.5 rounded-full opacity-70 hover:opacity-100"
        >
          <X className="h-2.5 w-2.5" />
        </button>
      )}
    </Badge>
  );
}

// Fallback until /organizations/me resolves; orgs may define their own
// pipeline (org.lifecycle_stages) — see useOrg().lifecycleStages.
const LIFECYCLE_OPTIONS = ["lead", "customer", "inactive"];

function useStageOptions(current?: string): string[] {
  const { lifecycleStages } = useOrg();
  const base = lifecycleStages.length ? lifecycleStages : LIFECYCLE_OPTIONS;
  // A contact whose stage predates a vocabulary change must stay selectable.
  return current && !base.includes(current) ? [...base, current] : base;
}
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
  tag_id: string;
}

const EMPTY_FILTERS: Filters = {
  lifecycle_stage: "",
  consent_status: "",
  source: "",
  tag_id: "",
};

function FilterBar({
  filters,
  tags,
  onChange,
}: {
  filters: Filters;
  tags: Tag[];
  onChange: (f: Filters) => void;
}) {
  const stageOptions = useStageOptions();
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
        {stageOptions.map((o) => (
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
      <select
        aria-label="Filter by source"
        value={filters.source}
        onChange={(e) => onChange({ ...filters, source: e.target.value })}
        className="h-8 rounded-md border bg-background px-2 text-xs"
      >
        <option value="">All sources</option>
        <option value="manual">Manual</option>
        <option value="import">Import</option>
        <option value="web">Web</option>
        <option value="referral">Referral</option>
        <option value="campaign">Campaign</option>
      </select>
      {tags.length > 0 && (
        <select
          aria-label="Filter by tag"
          value={filters.tag_id}
          onChange={(e) => onChange({ ...filters, tag_id: e.target.value })}
          className="h-8 rounded-md border bg-background px-2 text-xs"
        >
          <option value="">All tags</option>
          {tags.map((t) => (
            <option key={t.id} value={t.id}>{t.name}</option>
          ))}
        </select>
      )}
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
  const stageOptions = useStageOptions();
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
              {stageOptions.map((o) => <option key={o} value={o}>{label(o)}</option>)}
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
  const stageOptions = useStageOptions(contact.lifecycle_stage);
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
              {stageOptions.map((o) => <option key={o} value={o}>{label(o)}</option>)}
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

// ── Activity timeline ─────────────────────────────────────────────────────────

type TimelineEvent =
  | { kind: "call"; data: Call; ts: string }
  | { kind: "task"; data: Task; ts: string }
  | { kind: "conversation"; data: Conversation; ts: string };

function TimelineIcon({ kind }: { kind: TimelineEvent["kind"] }) {
  if (kind === "call")
    return (
      <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-blue-100 dark:bg-blue-950">
        <Phone className="h-3.5 w-3.5 text-blue-600 dark:text-blue-400" />
      </div>
    );
  if (kind === "task")
    return (
      <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-orange-100 dark:bg-orange-950">
        <ClipboardList className="h-3.5 w-3.5 text-orange-600 dark:text-orange-400" />
      </div>
    );
  return (
    <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-emerald-100 dark:bg-emerald-950">
      <MessageSquareText className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
    </div>
  );
}

function HistoryPanel({ contactId }: { contactId: string }) {
  const [events, setEvents] = useState<TimelineEvent[] | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setEvents(null);
    setLoading(true);
    let cancelled = false;

    Promise.all([
      fetch(`/api/contacts/${contactId}/calls`).then((r) => r.ok ? r.json() : []),
      fetch(`/api/contacts/${contactId}/tasks`).then((r) => r.ok ? r.json() : []),
      fetch(`/api/contacts/${contactId}/conversations`).then((r) => r.ok ? r.json() : []),
    ])
      .then(([calls, tasks, convos]: [Call[], Task[], Conversation[]]) => {
        if (cancelled) return;
        const items: TimelineEvent[] = [
          ...calls.map((c) => ({ kind: "call" as const, data: c, ts: c.started_at ?? c.ended_at ?? "" })),
          ...tasks.map((t) => ({ kind: "task" as const, data: t, ts: t.due_at ?? t.created_at })),
          ...convos.map((c) => ({
            kind: "conversation" as const,
            data: c,
            ts: c.last_message_at ?? c.created_at,
          })),
        ];
        items.sort((a, b) => new Date(b.ts).getTime() - new Date(a.ts).getTime());
        setEvents(items);
      })
      .finally(() => { if (!cancelled) setLoading(false); });

    return () => { cancelled = true; };
  }, [contactId]);

  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm">Activity timeline</CardTitle>
      </CardHeader>
      <CardContent>
        {loading ? (
          <div className="space-y-3">
            {[...Array(4)].map((_, i) => (
              <div key={i} className="flex gap-3">
                <div className="h-7 w-7 animate-pulse rounded-full bg-muted" />
                <div className="flex-1 space-y-1.5 pt-1">
                  <div className="h-3.5 w-32 animate-pulse rounded bg-muted" />
                  <div className="h-3 w-20 animate-pulse rounded bg-muted" />
                </div>
              </div>
            ))}
          </div>
        ) : !events || events.length === 0 ? (
          <p className="py-4 text-center text-sm text-muted-foreground">No activity yet</p>
        ) : (
          <div className="relative space-y-4">
            {/* Vertical line */}
            <div className="absolute left-3.5 top-0 h-full w-px bg-border" aria-hidden="true" />
            {events.map((event, idx) => {
              const dateStr = new Date(event.ts).toLocaleDateString("en-IN", {
                day: "numeric",
                month: "short",
                hour: "2-digit",
                minute: "2-digit",
                hour12: false,
              });

              let title = "";
              let subtitle = "";

              if (event.kind === "call") {
                const c = event.data;
                const statusLabel = c.status === "ringing" ? "missed" : c.status;
                title = `${c.direction === "inbound" ? "Inbound" : "Outbound"} call · ${statusLabel}`;
                subtitle = c.duration_seconds != null
                  ? `${Math.floor(c.duration_seconds / 60)}m ${c.duration_seconds % 60}s`
                  : "";
              } else if (event.kind === "task") {
                const t = event.data;
                title = t.title;
                subtitle = `${t.status} · ${t.priority} priority`;
              } else {
                const c = event.data;
                title = c.subject ?? `${c.channel_type} conversation`;
                subtitle = c.status;
              }

              return (
                <div key={`${event.kind}-${event.data.id}-${idx}`} className="relative flex gap-3 pl-1">
                  <TimelineIcon kind={event.kind} />
                  <div className="min-w-0 flex-1 pt-0.5">
                    <p className="truncate text-sm font-medium">{title}</p>
                    <div className="mt-0.5 flex items-center gap-2 text-xs text-muted-foreground">
                      {subtitle && <span>{subtitle}</span>}
                      {subtitle && <span>·</span>}
                      <span>{dateStr}</span>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

// ── Tag selector ──────────────────────────────────────────────────────────────

function TagSelector({
  contactId,
  contactTags,
  allTags,
  onChanged,
}: {
  contactId: string;
  contactTags: Tag[];
  allTags: Tag[];
  onChanged: (tags: Tag[]) => void;
}) {
  const appliedIds = new Set(contactTags.map((t) => t.id));
  const available = allTags.filter((t) => !appliedIds.has(t.id));
  const [adding, setAdding] = useState(false);

  async function handleAdd(tag: Tag) {
    const res = await fetch(`/api/contacts/${contactId}/tags`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ tag_id: tag.id }),
    });
    if (res.ok) {
      onChanged(await res.json());
      setAdding(false);
    } else {
      toast.error("Failed to add tag");
    }
  }

  async function handleRemove(tagId: string) {
    const res = await fetch(`/api/contacts/${contactId}/tags/${tagId}`, { method: "DELETE" });
    if (res.ok) {
      onChanged(contactTags.filter((t) => t.id !== tagId));
    } else {
      toast.error("Failed to remove tag");
    }
  }

  return (
    <div>
      <div className="flex flex-wrap gap-1.5">
        {contactTags.map((t) => (
          <TagChip key={t.id} tag={t} onRemove={(id) => void handleRemove(id)} />
        ))}
        {available.length > 0 && (
          adding ? (
            <div className="flex flex-wrap gap-1 rounded-md border bg-background p-2">
              {available.map((t) => (
                <button
                  key={t.id}
                  onClick={() => void handleAdd(t)}
                  className="rounded-full border px-2 py-0.5 text-xs hover:bg-muted"
                >
                  {t.name}
                </button>
              ))}
              <button
                onClick={() => setAdding(false)}
                className="rounded-full px-2 py-0.5 text-xs text-muted-foreground hover:text-foreground"
              >
                Cancel
              </button>
            </div>
          ) : (
            <button
              onClick={() => setAdding(true)}
              className="flex items-center gap-1 rounded-full border border-dashed px-2 py-0.5 text-xs text-muted-foreground hover:text-foreground"
            >
              <Plus className="h-3 w-3" /> Add tag
            </button>
          )
        )}
        {contactTags.length === 0 && !adding && available.length === 0 && (
          <p className="text-xs text-muted-foreground">No tags — create some in Settings.</p>
        )}
      </div>
    </div>
  );
}

// ── Channels panel ────────────────────────────────────────────────────────────

const CHANNEL_TYPES = ["voice", "sms", "whatsapp"] as const;

function ChannelsPanel({
  contactId,
  channels,
  onChanged,
}: {
  contactId: string;
  channels: ContactChannel[];
  onChanged: (updated: ContactChannel[]) => void;
}) {
  const [adding, setAdding] = useState(false);
  const [newType, setNewType] = useState<string>("voice");
  const [newValue, setNewValue] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  async function handleAdd(e: React.FormEvent) {
    e.preventDefault();
    if (!newValue.trim()) return;
    setSaving(true);
    setError(null);
    try {
      const res = await fetch(`/api/contacts/${contactId}/channels`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          channel_type: newType,
          channel_value: newValue.trim(),
          is_primary: channels.length === 0,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.detail ?? "Failed to add channel");
        return;
      }
      onChanged(data);
      setNewValue("");
      setAdding(false);
    } catch {
      setError("Could not connect to server");
    } finally {
      setSaving(false);
    }
  }

  async function handleSetPrimary(chId: string) {
    const res = await fetch(`/api/contacts/${contactId}/channels/${chId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_primary: true }),
    });
    if (res.ok) onChanged(await res.json());
  }

  async function handleDelete(chId: string) {
    setDeletingId(chId);
    try {
      const res = await fetch(`/api/contacts/${contactId}/channels/${chId}`, {
        method: "DELETE",
      });
      if (res.ok) onChanged(channels.filter((c) => c.id !== chId));
    } finally {
      setDeletingId(null);
    }
  }

  const inp =
    "rounded-md border border-input bg-background px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring";

  return (
    <div>
      {channels.length === 0 ? (
        <p className="text-sm text-muted-foreground">No channels yet.</p>
      ) : (
        <div className="divide-y rounded-lg border">
          {channels.map((ch) => (
            <div key={ch.id} className="flex items-center gap-2 px-3 py-2">
              <span className="w-20 shrink-0 text-xs font-medium capitalize text-muted-foreground">
                {ch.channel_type}
              </span>
              <span className="flex-1 truncate font-mono text-sm">{ch.channel_value}</span>
              <div className="flex shrink-0 items-center gap-1">
                {ch.is_primary ? (
                  <Star className="h-3.5 w-3.5 fill-amber-400 text-amber-400" aria-label="Primary" />
                ) : (
                  <button
                    onClick={() => void handleSetPrimary(ch.id)}
                    className="text-muted-foreground/40 hover:text-amber-400"
                    title="Set as primary"
                    aria-label="Set as primary"
                  >
                    <Star className="h-3.5 w-3.5" />
                  </button>
                )}
                <button
                  onClick={() => void handleDelete(ch.id)}
                  disabled={deletingId === ch.id}
                  className="text-muted-foreground hover:text-rose-600 disabled:opacity-40"
                  aria-label={`Remove ${ch.channel_value}`}
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {adding ? (
        <form onSubmit={(e) => void handleAdd(e)} className="mt-3 space-y-2">
          <div className="flex gap-2">
            <select
              className={`${inp} w-28 shrink-0`}
              value={newType}
              onChange={(e) => setNewType(e.target.value)}
            >
              {CHANNEL_TYPES.map((t) => (
                <option key={t} value={t}>{t}</option>
              ))}
            </select>
            <input
              className={`${inp} flex-1`}
              placeholder="+44 7700 900000"
              value={newValue}
              onChange={(e) => setNewValue(e.target.value)}
              autoFocus
            />
          </div>
          {error && <p className="text-xs text-rose-600">{error}</p>}
          <div className="flex gap-2">
            <button
              type="submit"
              disabled={saving || !newValue.trim()}
              className="rounded-md bg-primary px-3 py-1.5 text-xs font-medium text-primary-foreground disabled:opacity-60"
            >
              {saving ? "Adding…" : "Add"}
            </button>
            <button
              type="button"
              onClick={() => { setAdding(false); setError(null); setNewValue(""); }}
              className="rounded-md px-3 py-1.5 text-xs text-muted-foreground hover:text-foreground"
            >
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <button
          onClick={() => setAdding(true)}
          className="mt-2 flex items-center gap-1 text-xs text-primary hover:underline"
        >
          <Plus className="h-3 w-3" /> Add channel
        </button>
      )}
    </div>
  );
}

// ── Contact Detail Panel ──────────────────────────────────────────────────────

function AdAttribution({ contact }: { contact: Contact }) {
  // CTWA (click-to-WhatsApp ad) attribution, stamped by the inbound handler
  // (Story 3.4). Keys are lowercased Twilio Referral* params. Gated on the
  // metadata alone: the backend keeps an earlier source (webhook:/csv) while
  // still stamping ctwa — that attribution must stay visible.
  const ctwa = contact.metadata?.ctwa as Record<string, string> | undefined;
  if (!ctwa) return null;
  // The URL is ad-creative-controlled: only ever link http(s), never
  // javascript:/data: schemes.
  const sourceUrl = /^https?:\/\//i.test(ctwa.sourceurl ?? "") ? ctwa.sourceurl : undefined;
  return (
    <div className="sm:col-span-2">
      <p className="text-xs font-medium uppercase text-muted-foreground">Ad attribution</p>
      <div className="mt-0.5 space-y-0.5">
        {ctwa.headline && <p>{ctwa.headline}</p>}
        {ctwa.sourceid && (
          <p className="text-xs text-muted-foreground">
            {ctwa.sourcetype ? `${ctwa.sourcetype} · ` : ""}id {ctwa.sourceid}
          </p>
        )}
        {sourceUrl && (
          <a
            href={sourceUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="block truncate text-xs text-primary hover:underline"
          >
            {sourceUrl}
          </a>
        )}
      </div>
    </div>
  );
}

function ContactDetail({
  contact,
  allTags,
  onMessage,
  messagingLoading,
  onEdit,
  onDelete,
  onChannelsChanged,
  onTagsChanged,
}: {
  contact: Contact;
  allTags: Tag[];
  onMessage: () => void;
  messagingLoading: boolean;
  onEdit: () => void;
  onDelete: () => void;
  onChannelsChanged: (channels: ContactChannel[]) => void;
  onTagsChanged: (tags: Tag[]) => void;
}) {
  const { role } = useOrg();
  const canDelete = !roleBelow(role, "supervisor");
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
              onClick={() => requestDial(dialNumber, contact.display_name, contact.id)}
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
            <FollowUpButton contactId={contact.id} contactName={contact.display_name} />
            <Button variant="outline" size="sm" onClick={onEdit} aria-label="Edit contact">
              Edit
            </Button>
            {canDelete && (
              <Button
                variant="outline"
                size="sm"
                onClick={onDelete}
                aria-label="Delete contact"
                className="text-rose-600 hover:border-rose-300 hover:text-rose-700"
              >
                <Trash2 className="h-4 w-4" />
              </Button>
            )}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Contact info</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4 text-sm">
          <div className="grid gap-3 sm:grid-cols-2">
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
            <AdAttribution contact={contact} />
            <div>
              <p className="text-xs font-medium uppercase text-muted-foreground">Added</p>
              <p className="mt-0.5">
                {new Date(contact.created_at).toLocaleDateString("en-IN", {
                  day: "numeric",
                  month: "short",
                  year: "numeric",
                })}
              </p>
            </div>
          </div>
          <ContactCustomFields contactId={contact.id} metadata={contact.metadata} />
          <ContactExtraDetails metadata={contact.metadata} />
          <div>
            <p className="mb-2 text-xs font-medium uppercase text-muted-foreground">Channels</p>
            <ChannelsPanel
              contactId={contact.id}
              channels={contact.channels}
              onChanged={onChannelsChanged}
            />
          </div>
          <div>
            <p className="mb-2 text-xs font-medium uppercase text-muted-foreground">Tags</p>
            <TagSelector
              contactId={contact.id}
              contactTags={contact.tags}
              allTags={allTags}
              onChanged={onTagsChanged}
            />
          </div>
        </CardContent>
      </Card>

      <HistoryPanel contactId={contact.id} />
    </div>
  );
}

// ── CSV import ────────────────────────────────────────────────────────────────

type CsvFieldKey =
  | "display_name"
  | "phone_number"
  | "whatsapp_number"
  | "source"
  | "lifecycle_stage"
  | "consent_status";

const CSV_FIELDS: { key: CsvFieldKey; label: string }[] = [
  { key: "display_name", label: "Name" },
  { key: "phone_number", label: "Phone" },
  { key: "whatsapp_number", label: "WhatsApp" },
  { key: "source", label: "Source" },
  { key: "lifecycle_stage", label: "Lifecycle stage" },
  { key: "consent_status", label: "Consent status" },
];

// Canonical header names understood by the server-side AliasFieldResolver
// (apps/api services/contact_import.py). Mapped columns are renamed to these
// before upload; unmapped columns pass through into contact metadata.
const CANONICAL_HEADER: Record<CsvFieldKey, string> = {
  display_name: "name",
  phone_number: "phone",
  whatsapp_number: "whatsapp",
  source: "source",
  lifecycle_stage: "lifecycle_stage",
  consent_status: "consent_status",
};

type ImportStep = "upload" | "map" | "importing" | "done";
type ServerImportResult = {
  total_rows: number;
  imported: number;
  updated: number;
  unchanged: number;
  skipped_invalid_phone: number;
  skipped_dnc: number;
  skipped_duplicate: number;
  errors: string[];
};

function csvCell(v: string): string {
  return /[",\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v;
}

// Full-text state machine (not line-split) so newlines inside quoted cells
// — routine in address/notes columns — survive the round trip to the server.
function parseCSV(text: string): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let inQ = false;
  let wasQuoted = false;
  const pushField = () => {
    row.push(wasQuoted ? field : field.trim());
    field = "";
    wasQuoted = false;
  };
  const pushRow = () => {
    pushField();
    if (row.length > 1 || row[0] !== "") rows.push(row);
    row = [];
  };
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (inQ) {
      if (ch === '"') {
        if (text[i + 1] === '"') { field += '"'; i++; }
        else inQ = false;
      } else {
        field += ch;
      }
    } else if (ch === '"' && field.trim() === "") {
      inQ = true;
      wasQuoted = true;
      field = "";
    } else if (ch === ",") {
      pushField();
    } else if (ch === "\n") {
      pushRow();
    } else if (ch !== "\r") {
      field += ch;
    }
  }
  if (field !== "" || wasQuoted || row.length > 0) pushRow();
  return rows;
}

function csvAutoDetect(header: string): CsvFieldKey | "" {
  const h = header.toLowerCase().replace(/[^a-z\s]/g, "").trim();
  if (["name", "full name", "contact name", "fullname", "display name"].includes(h)) return "display_name";
  if (["phone", "mobile", "phone number", "telephone", "cell", "mobile number"].includes(h)) return "phone_number";
  if (["whatsapp", "wa", "whatsapp number", "wa number"].includes(h)) return "whatsapp_number";
  if (["source", "lead source"].includes(h)) return "source";
  if (["stage", "lifecycle", "lifecycle stage", "status"].includes(h)) return "lifecycle_stage";
  if (["consent", "consent status"].includes(h)) return "consent_status";
  return "";
}

function downloadImportTemplate() {
  const csv = [
    "Name,Phone,WhatsApp,Source,Lifecycle Stage,Consent Status",
    'Jane Smith,+919876543210,,referral,lead,opted_in',
    'John Doe,,+447700900000,website,customer,opted_in',
  ].join("\n");
  const blob = new Blob([csv], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "contacts-import-template.csv";
  a.click();
  URL.revokeObjectURL(url);
}

function ContactImportModal({
  onClose,
  onImported,
}: {
  onClose: () => void;
  onImported: () => void;
}) {
  const [step, setStep] = useState<ImportStep>("upload");
  const [csvRows, setCsvRows] = useState<string[][]>([]);
  const [mapping, setMapping] = useState<Partial<Record<CsvFieldKey, number>>>({});
  const [result, setResult] = useState<ServerImportResult | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const headers = csvRows[0] ?? [];
  const dataRows = csvRows.slice(1);

  function loadFile(file: File) {
    const reader = new FileReader();
    reader.onload = (e) => {
      const text = e.target?.result as string;
      const rows = parseCSV(text);
      if (rows.length < 2) {
        toast.error("CSV must have a header row and at least one data row");
        return;
      }
      const auto: Partial<Record<CsvFieldKey, number>> = {};
      rows[0].forEach((h, i) => {
        const f = csvAutoDetect(h);
        if (f) auto[f] = i;
      });
      setCsvRows(rows);
      setMapping(auto);
      setStep("map");
    };
    reader.readAsText(file);
  }

  async function runImport() {
    if (mapping.phone_number === undefined && mapping.whatsapp_number === undefined) {
      toast.error("Map the Phone or WhatsApp column before importing");
      return;
    }
    setStep("importing");

    // Rebuild the CSV with mapped columns renamed to canonical headers and
    // placed first (so the server resolver prefers them over any unmapped
    // alias column); unmapped columns pass through → contact metadata.
    // One source column may feed several fields (e.g. one number as both
    // Phone and WhatsApp) — it is emitted once per mapped field.
    const claimed = new Set<number>();
    const cols: { header: string; idx: number }[] = [];
    for (const { key } of CSV_FIELDS) {
      const col = mapping[key];
      if (col !== undefined) {
        claimed.add(col);
        cols.push({ header: CANONICAL_HEADER[key], idx: col });
      }
    }
    headers.forEach((h, i) => {
      if (!claimed.has(i)) cols.push({ header: h, idx: i });
    });
    const lines = [
      cols.map((c) => csvCell(c.header)).join(","),
      ...dataRows.map((row) => cols.map((c) => csvCell(row[c.idx] ?? "")).join(",")),
    ];
    const fd = new FormData();
    fd.append("file", new Blob([lines.join("\n")], { type: "text/csv" }), "contacts.csv");

    try {
      const res = await fetch("/api/contacts/import", { method: "POST", body: fd });
      const data = (await res.json().catch(() => null)) as
        | (ServerImportResult & { detail?: string; error?: string })
        | null;
      if (!res.ok || !data) {
        toast.error(data?.detail ?? data?.error ?? "Import failed");
        setStep("map");
        return;
      }
      setResult(data);
      setStep("done");
      onImported();
    } catch {
      toast.error("Could not connect to server");
      setStep("map");
    }
  }

  function downloadErrors() {
    if (!result) return;
    // Leading '=' '+' '-' '@' would execute as a formula when the report is
    // opened in Excel — neutralize cells that start with one.
    const guard = (e: string) => (/^[=+\-@]/.test(e) ? `'${e}` : e);
    const csv = ["Error", ...result.errors.map((e) => `"${guard(e).replace(/"/g, '""')}"`)].join(
      "\n",
    );
    const blob = new Blob([csv], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "import-errors.csv";
    a.click();
    URL.revokeObjectURL(url);
  }

  const skippedCount = result
    ? result.skipped_invalid_phone + result.skipped_dnc + result.skipped_duplicate
    : 0;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 px-4">
      <div
        className="flex w-full max-w-2xl flex-col rounded-xl border bg-background shadow-xl"
        style={{ maxHeight: "90vh" }}
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b px-5 py-4">
          <h2 className="text-base font-semibold">
            {step === "upload" && "Import contacts from CSV"}
            {step === "map" && `Map columns — ${dataRows.length} row${dataRows.length !== 1 ? "s" : ""} detected`}
            {step === "importing" && `Importing ${dataRows.length} row${dataRows.length !== 1 ? "s" : ""}…`}
            {step === "done" && "Import complete"}
          </h2>
          <button onClick={onClose} aria-label="Close" className="text-muted-foreground hover:text-foreground">
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5">
          {step === "upload" && (
            <div className="space-y-4">
              <div
                onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
                onDragLeave={() => setDragging(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragging(false);
                  const f = e.dataTransfer.files[0];
                  if (f?.name.endsWith(".csv")) loadFile(f);
                  else toast.error("Please drop a .csv file");
                }}
                onClick={() => fileRef.current?.click()}
                className={cn(
                  "flex cursor-pointer flex-col items-center gap-3 rounded-lg border-2 border-dashed py-12 text-center transition-colors",
                  dragging
                    ? "border-primary bg-primary/5"
                    : "border-muted-foreground/25 hover:border-primary/50",
                )}
              >
                <Upload className="h-8 w-8 text-muted-foreground/50" />
                <div>
                  <p className="text-sm font-medium">Drop a CSV file here, or click to browse</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    UTF-8, comma-separated, with a header row
                  </p>
                </div>
                <input
                  ref={fileRef}
                  type="file"
                  accept=".csv"
                  className="hidden"
                  onChange={(e) => { const f = e.target.files?.[0]; if (f) loadFile(f); }}
                />
              </div>
              <div className="rounded-lg border bg-muted/30 p-4 text-sm">
                <p className="font-medium">Expected columns</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Phone or WhatsApp (required) · Name · Source · Lifecycle Stage · Consent Status —
                  any other columns are saved on each contact as additional details
                </p>
                <button
                  onClick={downloadImportTemplate}
                  className="mt-2 flex items-center gap-1.5 text-xs text-primary hover:underline"
                >
                  <Download className="h-3.5 w-3.5" /> Download template CSV
                </button>
              </div>
            </div>
          )}

          {step === "map" && (
            <div className="space-y-4">
              <div className="grid gap-3 sm:grid-cols-2">
                {CSV_FIELDS.map(({ key, label }) => (
                  <label key={key} className="space-y-1.5 text-sm">
                    <span className="font-medium text-muted-foreground">{label}</span>
                    <select
                      className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus:outline-none focus:ring-1 focus:ring-ring"
                      value={mapping[key] ?? ""}
                      onChange={(e) =>
                        setMapping((prev) => ({
                          ...prev,
                          [key]: e.target.value === "" ? undefined : Number(e.target.value),
                        }))
                      }
                    >
                      <option value="">— skip —</option>
                      {headers.map((h, i) => (
                        <option key={i} value={i}>{h || `Column ${i + 1}`}</option>
                      ))}
                    </select>
                  </label>
                ))}
              </div>
              <p className="rounded-md bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
                Columns left unmapped are not lost — they are saved on each contact and shown
                under &ldquo;Additional details&rdquo;.
              </p>
              <div>
                <p className="mb-2 text-xs font-medium uppercase text-muted-foreground">
                  Preview (first 3 rows)
                </p>
                <div className="overflow-x-auto rounded-lg border text-xs">
                  <table className="w-full min-w-max">
                    <thead className="bg-muted/50">
                      <tr>
                        {headers.map((h, i) => (
                          <th key={i} className="px-3 py-2 text-left font-medium">
                            {h || `Col ${i + 1}`}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y">
                      {dataRows.slice(0, 3).map((row, ri) => (
                        <tr key={ri}>
                          {row.map((cell, ci) => (
                            <td key={ci} className="px-3 py-2 text-muted-foreground">
                              {cell || "—"}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          )}

          {step === "importing" && (
            <div className="space-y-3 py-10 text-center">
              <div className="mx-auto h-2 w-48 overflow-hidden rounded-full bg-muted">
                <div className="h-full w-1/2 animate-pulse rounded-full bg-primary" />
              </div>
              <p className="text-sm text-muted-foreground">
                Please wait — do not close this window
              </p>
            </div>
          )}

          {step === "done" && result && (
            <div className="space-y-4">
              <div className="grid grid-cols-3 gap-3 text-center">
                <div className="rounded-lg border bg-emerald-50 p-4 dark:bg-emerald-950/30">
                  <p className="text-2xl font-bold text-emerald-600">{result.imported}</p>
                  <p className="mt-1 text-xs text-muted-foreground">Imported</p>
                </div>
                <div className="rounded-lg border bg-cyan-50 p-4 dark:bg-cyan-950/30">
                  <p className="text-2xl font-bold text-cyan-600">{result.updated}</p>
                  <p className="mt-1 text-xs text-muted-foreground">Updated</p>
                </div>
                <div className="rounded-lg border bg-orange-50 p-4 dark:bg-orange-950/30">
                  <p className="text-2xl font-bold text-orange-500">{skippedCount}</p>
                  <p className="mt-1 text-xs text-muted-foreground">Skipped</p>
                </div>
              </div>
              {(skippedCount > 0 || result.unchanged > 0) && (
                <p className="text-xs text-muted-foreground">
                  {result.skipped_invalid_phone} invalid number
                  {result.skipped_invalid_phone !== 1 ? "s" : ""} ·{" "}
                  {result.skipped_dnc} on DNC list · {result.skipped_duplicate} duplicate
                  {result.skipped_duplicate !== 1 ? "s" : ""}
                  {result.unchanged > 0 ? ` · ${result.unchanged} already up to date` : ""}
                </p>
              )}
              {result.errors.length > 0 && (
                <button
                  onClick={downloadErrors}
                  className="flex items-center gap-1.5 text-sm text-primary hover:underline"
                >
                  <Download className="h-4 w-4" /> Download error report ({result.errors.length}{" "}
                  rows)
                </button>
              )}
              {result.imported + result.updated > 0 && (
                <p className="text-sm text-muted-foreground">
                  {result.imported} new contact{result.imported !== 1 ? "s" : ""} added
                  {result.updated > 0
                    ? `, ${result.updated} existing contact${result.updated !== 1 ? "s" : ""} updated`
                    : ""}
                  .
                </p>
              )}
            </div>
          )}
        </div>

        {/* Footer */}
        <div className="border-t px-5 py-4">
          <div className="flex justify-end gap-2">
            {step === "done" && <Button onClick={onClose}>Close</Button>}
            {step === "map" && (
              <>
                <Button variant="outline" onClick={() => setStep("upload")}>Back</Button>
                <Button
                  onClick={() => void runImport()}
                  disabled={
                    mapping.phone_number === undefined && mapping.whatsapp_number === undefined
                  }
                >
                  Import {dataRows.length} contact{dataRows.length !== 1 ? "s" : ""}
                </Button>
              </>
            )}
            {step === "upload" && (
              <Button variant="outline" onClick={onClose}>Cancel</Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

// ── Client shell ──────────────────────────────────────────────────────────────

export function ContactsClient({
  initialContacts,
  initialCursor = null,
  initialTags,
}: {
  initialContacts: Contact[];
  initialCursor?: string | null;
  initialTags: Tag[];
}) {
  const router = useRouter();
  const searchParams = useSearchParams();
  // Import/Export/Delete are supervisor+ (server-enforced; hiding is honesty).
  const { role } = useOrg();
  const canManageBook = !roleBelow(role, "supervisor");

  const [contacts, setContacts] = useState<Contact[]>(initialContacts);
  const [tags, setTags] = useState<Tag[]>(initialTags);
  const [loadingList, setLoadingList] = useState(false);
  // Keyset "Load more": cursor for the next page (null = no more), seeded from
  // the server-rendered first page's X-Next-Cursor.
  const [nextCursor, setNextCursor] = useState<string | null>(initialCursor);
  const [loadingMore, setLoadingMore] = useState(false);
  const [search, setSearch] = useState("");
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [selectedId, setSelectedId] = useState<string | null>(
    searchParams.get("select"),
  );
  // Deep link (?select=<id>, used by the softphone screen-pop): the contact
  // may live beyond the first page — fetch and prepend so the panel renders.
  useEffect(() => {
    const want = searchParams.get("select");
    if (!want) return;
    setContacts((prev) => {
      if (prev.some((c) => c.id === want)) return prev;
      void fetch(`/api/contacts/${want}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((c: Contact | null) => {
          if (c) setContacts((cur) => (cur.some((x) => x.id === c.id) ? cur : [c, ...cur]));
        })
        .catch(() => {});
      return prev;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const [bulkSelected, setBulkSelected] = useState<Set<string>>(new Set());
  const [bulkDeleting, setBulkDeleting] = useState(false);
  const [showBulkDeleteConfirm, setShowBulkDeleteConfirm] = useState(false);
  const [showBulkTagPicker, setShowBulkTagPicker] = useState(false);
  const [bulkTagging, setBulkTagging] = useState(false);
  const [showNewModal, setShowNewModal] = useState(false);
  const [showImportModal, setShowImportModal] = useState(false);
  const [editContact, setEditContact] = useState<Contact | null>(null);
  const [deleteContact, setDeleteContact] = useState<Contact | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [startingConv, setStartingConv] = useState(false);

  // Debounced server-side search + filter fetch
  const fetchRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Snapshot of the SSR view. While the live search+filters still equal it,
  // the server-rendered page (which "Load more" pages from) is authoritative
  // and must not be reset — that reset raced a fast Load-more and wiped the
  // appended page (the CI flake). Keyed off actual change, so React
  // StrictMode's dev double-invoke can't re-arm it.
  const initialViewRef = useRef<string>(
    JSON.stringify({ q: "", lifecycle_stage: "", consent_status: "", source: "", tag_id: "" }),
  );
  useEffect(() => {
    const currentView = JSON.stringify({
      q: search,
      lifecycle_stage: filters.lifecycle_stage,
      consent_status: filters.consent_status,
      source: filters.source,
      tag_id: filters.tag_id,
    });
    if (currentView === initialViewRef.current) {
      return; // unchanged from the SSR view — leave the initial list intact
    }
    if (fetchRef.current) clearTimeout(fetchRef.current);
    fetchRef.current = setTimeout(async () => {
      const params = new URLSearchParams();
      if (search) params.set("q", search);
      if (filters.lifecycle_stage) params.set("lifecycle_stage", filters.lifecycle_stage);
      if (filters.consent_status) params.set("consent_status", filters.consent_status);
      if (filters.source) params.set("source", filters.source);
      if (filters.tag_id) params.set("tag_id", filters.tag_id);

      // Only fetch if something changed from defaults, otherwise use initial data
      const hasAny =
        search ||
        filters.lifecycle_stage ||
        filters.consent_status ||
        filters.source ||
        filters.tag_id;
      if (!hasAny) {
        setContacts(initialContacts);
        setNextCursor(initialCursor);
        return;
      }

      setLoadingList(true);
      try {
        const res = await fetch(`/api/contacts?${params}`);
        if (res.ok) {
          setContacts(await res.json());
          setNextCursor(res.headers.get("X-Next-Cursor"));
        }
      } finally {
        setLoadingList(false);
      }
    }, 300);
    return () => { if (fetchRef.current) clearTimeout(fetchRef.current); };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search, filters]);

  const noModalOpen = !showNewModal && !showImportModal && !editContact && !deleteContact;

  function currentFilterParams() {
    const params = new URLSearchParams();
    if (search) params.set("q", search);
    if (filters.lifecycle_stage) params.set("lifecycle_stage", filters.lifecycle_stage);
    if (filters.consent_status) params.set("consent_status", filters.consent_status);
    if (filters.source) params.set("source", filters.source);
    if (filters.tag_id) params.set("tag_id", filters.tag_id);
    return params;
  }

  async function refreshContacts() {
    try {
      const res = await fetch(`/api/contacts?${currentFilterParams()}`);
      if (res.ok) {
        setContacts(await res.json());
        setNextCursor(res.headers.get("X-Next-Cursor"));
      }
    } catch { /* ignore */ }
  }

  // Append the next keyset page for the current search/filter view.
  async function loadMore() {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const params = currentFilterParams();
      params.set("after", nextCursor);
      const res = await fetch(`/api/contacts?${params}`);
      if (res.ok) {
        const more = (await res.json()) as Contact[];
        // Guard against a duplicate row if the cursor boundary shifts under edits.
        setContacts((prev) => {
          const seen = new Set(prev.map((c) => c.id));
          return [...prev, ...more.filter((c) => !seen.has(c.id))];
        });
        setNextCursor(res.headers.get("X-Next-Cursor"));
      }
    } finally {
      setLoadingMore(false);
    }
  }

  useKeyboard(
    {
      n: () => setShowNewModal(true),
      N: () => setShowNewModal(true),
      Escape: () => {
        setShowNewModal(false);
        setEditContact(null);
        setDeleteContact(null);
      },
    },
    noModalOpen,
  );

  function handleCreated(contact: Contact) {
    setContacts((prev) => [contact, ...prev]);
    setSelectedId(contact.id);
    setShowNewModal(false);
    toast.success("Contact added");
  }

  function handleUpdated(updated: Contact) {
    setContacts((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
    setEditContact(null);
    toast.success("Contact updated");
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
        toast.success("Contact deleted");
      } else {
        toast.error("Failed to delete contact");
      }
    } catch {
      toast.error("Could not connect to server");
    } finally {
      setDeleting(false);
    }
  }

  function exportContactsCSV() {
    // Server-side export: complete book (not just loaded rows), supervisor+
    // enforced, and audit-logged — the client-side blob was invisible to the
    // server and the canonical lead-theft path (RBAC audit 2026-07-16).
    window.location.assign("/api/contacts/export");
  }

  async function handleBulkTag(tagId: string) {
    setBulkTagging(true);
    const ids = [...bulkSelected];
    const results = await Promise.allSettled(
      ids.map((id) =>
        fetch(`/api/contacts/${id}/tags`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ tag_id: tagId }),
        }),
      ),
    );
    const ok = results.filter((r) => r.status === "fulfilled").length;
    setBulkTagging(false);
    setShowBulkTagPicker(false);
    if (ok > 0) {
      toast.success(`Tag applied to ${ok} contact${ok !== 1 ? "s" : ""}`);
      void refreshContacts();
    } else {
      toast.error("Failed to apply tag");
    }
  }

  async function handleBulkDelete() {
    setBulkDeleting(true);
    try {
      await Promise.all(
        [...bulkSelected].map((id) => fetch(`/api/contacts/${id}`, { method: "DELETE" })),
      );
      setContacts((prev) => prev.filter((c) => !bulkSelected.has(c.id)));
      if (selectedId && bulkSelected.has(selectedId)) setSelectedId(null);
      setBulkSelected(new Set());
      setShowBulkDeleteConfirm(false);
      toast.success(`${bulkSelected.size} contact${bulkSelected.size !== 1 ? "s" : ""} deleted`);
    } catch {
      toast.error("Some deletes failed");
    } finally {
      setBulkDeleting(false);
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
      if (res.ok) {
        router.push("/inbox");
      } else {
        toast.error("Could not start conversation");
      }
    } catch {
      toast.error("Could not reach server");
    } finally {
      setStartingConv(false);
    }
  }

  const selected = contacts.find((c) => c.id === selectedId) ?? null;

  return (
    <>
      {showNewModal && (
        <NewContactModal onClose={() => setShowNewModal(false)} onCreated={handleCreated} />
      )}
      {showImportModal && (
        <ContactImportModal
          onClose={() => setShowImportModal(false)}
          onImported={() => void refreshContacts()}
        />
      )}
      {editContact && (
        <EditContactModal
          contact={editContact}
          onClose={() => setEditContact(null)}
          onUpdated={handleUpdated}
        />
      )}
      <ConfirmModal
        open={!!deleteContact}
        heading="Delete contact?"
        body={
          deleteContact ? (
            <>
              <span className="font-medium text-foreground">{deleteContact.display_name}</span> will be
              archived and no longer appear in your contact list.
            </>
          ) : null
        }
        onCancel={() => setDeleteContact(null)}
        onConfirm={handleDelete}
        busy={deleting}
      />

      <ConfirmModal
        open={showBulkDeleteConfirm}
        heading={`Delete ${bulkSelected.size} contact${bulkSelected.size !== 1 ? "s" : ""}?`}
        body="These contacts will be archived and removed from all lists."
        onCancel={() => setShowBulkDeleteConfirm(false)}
        onConfirm={handleBulkDelete}
        busy={bulkDeleting}
      />

      <div className="mb-5 flex items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-normal">Contacts</h1>
        <div className="flex items-center gap-2">
          {canManageBook && (
            <>
              <Button
                variant="outline"
                size="sm"
                onClick={exportContactsCSV}
                title="Export as CSV"
              >
                <Download className="h-4 w-4" /> Export CSV
              </Button>
              <Button variant="outline" size="sm" onClick={() => setShowImportModal(true)}>
                <Upload className="h-4 w-4" /> Import CSV
              </Button>
            </>
          )}
          <Button onClick={() => setShowNewModal(true)}>
            <FilePlus2 className="h-4 w-4" /> Add contact
          </Button>
        </div>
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
          <FilterBar filters={filters} tags={tags} onChange={setFilters} />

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
              <>
                {bulkSelected.size > 0 && (
                  <div className="relative flex items-center justify-between gap-2 border-b bg-muted/40 px-4 py-2">
                    <span className="text-xs font-medium">
                      {bulkSelected.size} selected
                    </span>
                    <div className="flex gap-2">
                      <div className="relative">
                        <button
                          onClick={() => setShowBulkTagPicker((v) => !v)}
                          disabled={bulkTagging}
                          className="flex items-center gap-1 rounded-md px-2 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-foreground disabled:opacity-50"
                        >
                          <TagIcon className="h-3 w-3" /> Tag
                        </button>
                        {showBulkTagPicker && (
                          <div className="absolute right-0 top-full z-20 mt-1 w-44 rounded-lg border bg-background shadow-lg">
                            {tags.length === 0 ? (
                              <p className="px-3 py-2 text-xs text-muted-foreground">No tags yet</p>
                            ) : (
                              <div className="max-h-48 overflow-y-auto py-1">
                                {tags.map((t) => (
                                  <button
                                    key={t.id}
                                    onClick={() => void handleBulkTag(t.id)}
                                    className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs hover:bg-muted"
                                  >
                                    <span
                                      className="h-2 w-2 rounded-full"
                                      style={{ background: t.color ?? "#94a3b8" }}
                                    />
                                    {t.name}
                                  </button>
                                ))}
                              </div>
                            )}
                          </div>
                        )}
                      </div>
                      {canManageBook && (
                        <button
                          onClick={() => setShowBulkDeleteConfirm(true)}
                          className="flex items-center gap-1 rounded-md px-2 py-1 text-xs text-rose-600 hover:bg-rose-50"
                        >
                          <Trash2 className="h-3 w-3" /> Delete
                        </button>
                      )}
                      <button
                        onClick={() => { setBulkSelected(new Set()); setShowBulkTagPicker(false); }}
                        className="rounded-md px-2 py-1 text-xs text-muted-foreground hover:text-foreground"
                      >
                        Clear
                      </button>
                    </div>
                  </div>
                )}
                <div role="list" className="divide-y">
                {contacts.map((contact) => {
                  const ch = primaryChannel(contact);
                  const tone = LIFECYCLE_TONES[contact.lifecycle_stage] ?? "slate";
                  const isChecked = bulkSelected.has(contact.id);
                  return (
                    <div
                      key={contact.id}
                      className={cn(
                        "flex w-full items-center gap-2 px-3 py-3 text-left transition-colors hover:bg-muted",
                        selectedId === contact.id && "bg-muted",
                        isChecked && "bg-blue-50 dark:bg-blue-950/20",
                      )}
                    >
                      <input
                        type="checkbox"
                        checked={isChecked}
                        onChange={(e) => {
                          e.stopPropagation();
                          setBulkSelected((prev) => {
                            const next = new Set(prev);
                            next.has(contact.id) ? next.delete(contact.id) : next.add(contact.id);
                            return next;
                          });
                        }}
                        className="cursor-pointer"
                        aria-label={`Select ${contact.display_name}`}
                      />
                      <button
                        aria-pressed={selectedId === contact.id}
                        aria-label={contact.display_name}
                        onClick={() => setSelectedId(contact.id)}
                        className="flex min-w-0 flex-1 items-center gap-3 text-left"
                      >
                        <div aria-hidden className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
                          {initials(contact.display_name)}
                        </div>
                        <div className="min-w-0 flex-1">
                          <p className="truncate text-sm font-medium">{contact.display_name}</p>
                          <p className="truncate text-xs text-muted-foreground">
                            {ch?.channel_value ?? "No channel"}
                          </p>
                          {contact.tags.length > 0 && (
                            <div className="mt-1 flex flex-wrap gap-1">
                              {contact.tags.slice(0, 2).map((t) => (
                                <TagChip key={t.id} tag={t} />
                              ))}
                              {contact.tags.length > 2 && (
                                <span className="text-[10px] text-muted-foreground">
                                  +{contact.tags.length - 2}
                                </span>
                              )}
                            </div>
                          )}
                        </div>
                        <Badge tone={tone}>{contact.lifecycle_stage}</Badge>
                      </button>
                    </div>
                  );
                })}
                </div>
                {nextCursor && (
                  <div className="border-t p-3 text-center">
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => void loadMore()}
                      disabled={loadingMore}
                    >
                      {loadingMore ? "Loading…" : "Load more"}
                    </Button>
                  </div>
                )}
              </>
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
            onChannelsChanged={(channels) =>
              setContacts((prev) =>
                prev.map((c) => (c.id === selected.id ? { ...c, channels } : c)),
              )
            }
            allTags={tags}
            onTagsChanged={(newTags) =>
              setContacts((prev) =>
                prev.map((c) => (c.id === selected.id ? { ...c, tags: newTags } : c)),
              )
            }
          />
        ) : selectedId && loadingList ? (
          <DetailSkeleton />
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
