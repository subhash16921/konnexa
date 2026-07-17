"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  Check,
  CheckCheck,
  CheckCircle2,
  ClipboardList,
  Clock3,
  ExternalLink,
  FileText,
  Lock,
  MessageSquarePlus,
  Phone,
  Send,
  X,
} from "lucide-react";

import type { Contact, Conversation, Member, Message, Task, Template } from "@/lib/api";
import { ContactExtraDetails } from "@/components/contact-extra-details";
import { FollowUpButton } from "@/components/follow-up-button";
import { useKeyboard } from "@/hooks/use-keyboard";
import { notify, playMessageChirp } from "@/lib/notifications";
import {
  hasNoOutboundMessaging,
  isServiceMissing,
  upgradePrompt,
  roleBelow,
  useOrg,
} from "@/components/org-context";
import { useSoftphone } from "@/components/softphone-context";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";
import { toast } from "sonner";

// ── types ──────────────────────────────────────────────────────────────────

type Note = {
  id: string;
  body: string;
  created_at: string;
  author_user_id?: string | null;
};

type ThreadItem =
  | { kind: "message"; data: Message; ts: string }
  | { kind: "note"; data: Note; ts: string };

// One inbox row per customer: their conversations across channels, folded.
// The per-channel Conversation model stays intact underneath (routing,
// campaigns, webhooks) — this is a presentation grouping only.
type ContactGroup = {
  contactId: string;
  name: string;
  /** Sorted by last activity, newest first. */
  conversations: Conversation[];
  latest: Conversation;
  lastMessageAt: string | null;
  channels: string[];
  anyOpen: boolean;
};

// ── helpers ────────────────────────────────────────────────────────────────

function initials(name: string) {
  return name
    .split(" ")
    .map((w) => w[0])
    .join("")
    .toUpperCase()
    .slice(0, 2);
}

function formatTime(iso: string) {
  return new Date(iso).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function formatDate(iso: string) {
  const d = new Date(iso);
  const now = new Date();
  const isToday =
    d.getDate() === now.getDate() &&
    d.getMonth() === now.getMonth() &&
    d.getFullYear() === now.getFullYear();
  return isToday
    ? formatTime(iso)
    : d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

function formatDueShort(iso: string | null): string {
  if (!iso) return "No due date";
  const d = new Date(iso);
  const now = new Date();
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const tomorrowStart = new Date(todayStart.getTime() + 86_400_000);
  if (d < now) return "Overdue";
  if (d < tomorrowStart) return "Due today";
  if (d < new Date(tomorrowStart.getTime() + 86_400_000)) return "Due tomorrow";
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

function mergeThread(messages: Message[], notes: Note[]): ThreadItem[] {
  const items: ThreadItem[] = [
    ...messages.map((m) => ({
      kind: "message" as const,
      data: m,
      ts: m.sent_at ?? m.created_at,
    })),
    ...notes.map((n) => ({ kind: "note" as const, data: n, ts: n.created_at })),
  ];
  return items.sort((a, b) => new Date(a.ts).getTime() - new Date(b.ts).getTime());
}

function activityKey(c: Conversation): string {
  return c.last_message_at ?? c.created_at;
}

function groupByContact(conversations: Conversation[]): ContactGroup[] {
  const byContact = new Map<string, Conversation[]>();
  for (const c of conversations) {
    const list = byContact.get(c.contact_id);
    if (list) list.push(c);
    else byContact.set(c.contact_id, [c]);
  }
  const groups: ContactGroup[] = [];
  for (const [contactId, convs] of byContact) {
    const sorted = [...convs].sort((a, b) => activityKey(b).localeCompare(activityKey(a)));
    const latest = sorted[0];
    groups.push({
      contactId,
      name: latest.contact_display_name ?? latest.subject ?? "Unknown",
      conversations: sorted,
      latest,
      lastMessageAt: sorted.reduce<string | null>(
        (m, c) => (c.last_message_at && (!m || c.last_message_at > m) ? c.last_message_at : m),
        null,
      ),
      channels: [...new Set(sorted.map((c) => c.channel_type))],
      anyOpen: sorted.some((c) => c.status === "open"),
    });
  }
  return groups.sort((a, b) => activityKey(b.latest).localeCompare(activityKey(a.latest)));
}

// ── message status icon ────────────────────────────────────────────────────

function MsgStatusIcon({ status }: { status: string }) {
  if (status === "queued" || status === "accepted")
    return <Clock3 className="h-3 w-3 opacity-60" aria-label="Queued" />;
  if (status === "delivered")
    return <CheckCheck className="h-3 w-3 opacity-80" aria-label="Delivered" />;
  if (status === "read")
    return <CheckCheck className="h-3 w-3 text-blue-300" aria-label="Read" />;
  if (status === "failed" || status === "undelivered")
    return <X className="h-3 w-3 text-red-300" aria-label="Failed" />;
  return <Check className="h-3 w-3 opacity-70" aria-label="Sent" />;
}

// ── conversation list skeleton ─────────────────────────────────────────────

function ConvSkeleton() {
  return (
    <div className="divide-y">
      {Array.from({ length: 6 }).map((_, i) => (
        <div key={i} className="flex items-start gap-3 px-4 py-3">
          <div className="h-9 w-9 shrink-0 animate-pulse rounded-full bg-muted" />
          <div className="min-w-0 flex-1 space-y-2 pt-0.5">
            <div className="flex justify-between gap-2">
              <div className="h-3.5 w-28 animate-pulse rounded bg-muted" />
              <div className="h-3 w-10 animate-pulse rounded bg-muted" />
            </div>
            <div className="h-3 w-16 animate-pulse rounded bg-muted" />
          </div>
        </div>
      ))}
    </div>
  );
}

// ── filter bar ─────────────────────────────────────────────────────────────

type Filters = { status: string; channel_type: string; assigned_to: string };

function FilterBar({
  filters,
  onChange,
}: {
  filters: Filters;
  onChange: (f: Partial<Filters>) => void;
}) {
  const tabs: { value: string; label: string }[] = [
    { value: "", label: "All" },
    { value: "open", label: "Open" },
    { value: "resolved", label: "Resolved" },
  ];
  const sel =
    "rounded-md border border-input bg-background px-3 py-1.5 text-xs focus:outline-none focus:ring-1 focus:ring-ring";

  return (
    <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2.5">
      <div className="flex overflow-hidden rounded-md border">
        {tabs.map((tab) => (
          <button
            key={tab.value}
            onClick={() => onChange({ status: tab.value })}
            className={cn(
              "px-3 py-1.5 text-xs font-medium transition-colors",
              filters.status === tab.value
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:text-foreground",
            )}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <select
        className={sel}
        value={filters.channel_type}
        onChange={(e) => onChange({ channel_type: e.target.value })}
      >
        <option value="">All channels</option>
        <option value="whatsapp">WhatsApp</option>
        <option value="sms">SMS</option>
        <option value="voice">Voice</option>
      </select>
      <button
        onClick={() => onChange({ assigned_to: filters.assigned_to === "me" ? "" : "me" })}
        className={cn(
          "rounded-md border px-3 py-1.5 text-xs font-medium transition-colors",
          filters.assigned_to === "me"
            ? "border-primary bg-primary text-primary-foreground"
            : "border-input text-muted-foreground hover:text-foreground",
        )}
        title="Only conversations assigned to me"
      >
        Mine
      </button>
    </div>
  );
}

// ── new conversation modal ─────────────────────────────────────────────────

function NewConversationModal({
  contacts,
  onClose,
  onCreated,
}: {
  contacts: Contact[];
  onClose: () => void;
  onCreated: (conv: Conversation) => void;
}) {
  const [search, setSearch] = useState("");
  const [selectedContact, setSelectedContact] = useState<Contact | null>(null);
  const [subject, setSubject] = useState("");
  const [channelType, setChannelType] = useState("whatsapp");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Multi-number orgs pick the sending number; single-number orgs never see it.
  const [accounts, setAccounts] = useState<
    { id: string; channel_type: string; phone_number: string }[]
  >([]);
  const [fromAccountId, setFromAccountId] = useState("");

  useEffect(() => {
    fetch("/api/numbers/accounts")
      .then((r) => (r.ok ? r.json() : []))
      .then(setAccounts)
      .catch(() => {});
  }, []);
  const channelAccounts = accounts.filter((a) => a.channel_type === channelType);

  const filtered = contacts.filter((c) =>
    c.display_name.toLowerCase().includes(search.toLowerCase()),
  );

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!selectedContact) return;
    setError(null);
    setSubmitting(true);
    try {
      const res = await fetch("/api/conversations", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          contact_id: selectedContact.id,
          channel_type: channelType,
          subject: subject || null,
          ...(channelAccounts.length > 1 && fromAccountId
            ? { channel_account_id: fromAccountId }
            : {}),
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.detail ?? "Failed to create conversation");
        return;
      }
      onCreated({ ...data, contact_display_name: selectedContact.display_name });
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
          <h2 className="text-base font-semibold">New conversation</h2>
          <button
            onClick={onClose}
            aria-label="Close"
            className="text-muted-foreground hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-4 px-5 py-5">
          <div className="space-y-2">
            <label className="text-sm font-medium">
              Contact <span className="text-rose-500">*</span>
            </label>
            {selectedContact ? (
              <div className="flex items-center justify-between rounded-md border bg-muted/30 px-3 py-2">
                <span className="text-sm font-medium">{selectedContact.display_name}</span>
                <button
                  type="button"
                  aria-label="Remove selected contact"
                  onClick={() => setSelectedContact(null)}
                  className="text-muted-foreground hover:text-foreground"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ) : (
              <div className="space-y-1">
                <Input
                  placeholder="Search contacts…"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  aria-label="Search contacts"
                  autoFocus
                />
                {search && (
                  <div className="max-h-40 overflow-y-auto rounded-md border bg-background shadow-sm">
                    {filtered.length === 0 ? (
                      <p className="px-3 py-2 text-sm text-muted-foreground">No results</p>
                    ) : (
                      filtered.slice(0, 8).map((c) => (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => {
                            setSelectedContact(c);
                            setSearch("");
                          }}
                          className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-muted"
                        >
                          <span
                            aria-hidden="true"
                            className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-[10px] font-semibold text-primary"
                          >
                            {initials(c.display_name)}
                          </span>
                          {c.display_name}
                        </button>
                      ))
                    )}
                  </div>
                )}
              </div>
            )}
          </div>

          <div className="space-y-2">
            <label htmlFor="nc-channel" className="text-sm font-medium">
              Channel
            </label>
            <select
              id="nc-channel"
              value={channelType}
              onChange={(e) => {
                setChannelType(e.target.value);
                setFromAccountId("");
              }}
              className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
            >
              <option value="whatsapp">WhatsApp</option>
              <option value="sms">SMS</option>
            </select>
          </div>

          {channelAccounts.length > 1 && (
            <div className="space-y-2">
              <label htmlFor="nc-from" className="text-sm font-medium">
                Send from
              </label>
              <select
                id="nc-from"
                value={fromAccountId}
                onChange={(e) => setFromAccountId(e.target.value)}
                className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
              >
                <option value="">Default number</option>
                {channelAccounts.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.phone_number}
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="space-y-2">
            <label htmlFor="subject" className="text-sm font-medium">
              Subject <span className="text-xs text-muted-foreground">(optional)</span>
            </label>
            <Input
              id="subject"
              placeholder="e.g. Pricing follow-up"
              value={subject}
              onChange={(e) => setSubject(e.target.value)}
            />
          </div>

          {error && (
            <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>
          )}

          <div className="flex gap-2 pt-1">
            <Button type="button" variant="outline" className="flex-1" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" className="flex-1" disabled={submitting || !selectedContact}>
              {submitting ? "Creating…" : "Start conversation"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── contact sidebar ────────────────────────────────────────────────────────

function ContactSidebar({ contact }: { contact: Contact }) {
  const [tasks, setTasks] = useState<Task[]>([]);

  useEffect(() => {
    fetch(`/api/contacts/${contact.id}/tasks`)
      .then((r) => (r.ok ? r.json() : []))
      .then((data: Task[]) => setTasks(data.filter((t) => t.status !== "completed")))
      .catch(() => {});
  }, [contact.id]);

  return (
    <div className="space-y-3 p-4">
      {/* Identity */}
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="truncate font-semibold">{contact.display_name}</p>
          <p className="text-sm capitalize text-muted-foreground">{contact.lifecycle_stage}</p>
        </div>
        <a
          href={`/contacts?select=${contact.id}`}
          aria-label="Open contact record"
          className="shrink-0 text-muted-foreground hover:text-foreground"
        >
          <ExternalLink className="h-4 w-4" />
        </a>
      </div>

      <div className="flex flex-wrap gap-1.5">
        <Badge tone={contact.lifecycle_stage === "lead" ? "cyan" : "emerald"}>
          {contact.lifecycle_stage}
        </Badge>
        <Badge tone="slate">Consent: {contact.consent_status.replace("_", " ")}</Badge>
        {contact.source && <Badge tone="slate">{contact.source}</Badge>}
      </div>

      {/* Channels */}
      {contact.channels.length > 0 && (
        <div className="rounded-lg border bg-muted/30 p-3">
          <p className="mb-2 text-xs font-medium uppercase text-muted-foreground">Channel</p>
          <div className="space-y-1">
            {contact.channels.map((ch) => (
              <div key={ch.id} className="flex items-center gap-2 text-sm">
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" aria-hidden="true" />
                <span className="truncate text-xs">
                  {ch.channel_type} · {ch.channel_value}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Imported/vertical fields (contact.metadata) */}
      <ContactExtraDetails metadata={contact.metadata} compact />

      {/* Open tasks */}
      <div className="rounded-lg border bg-muted/30 p-3">
        <div className="mb-2 flex items-center justify-between">
          <p className="text-xs font-medium uppercase text-muted-foreground">Open tasks</p>
          {tasks.length > 0 && (
            <Badge tone={tasks.some((t) => t.priority === "high") ? "rose" : "orange"}>
              {tasks.length}
            </Badge>
          )}
        </div>
        {tasks.length === 0 ? (
          <p className="text-xs text-muted-foreground">No open tasks</p>
        ) : (
          <div className="space-y-2">
            {tasks.slice(0, 3).map((t) => (
              <div key={t.id} className="flex items-start gap-2">
                <ClipboardList className="mt-0.5 h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                <div className="min-w-0">
                  <p className="truncate text-xs font-medium">{t.title}</p>
                  <p
                    className={cn(
                      "text-[11px]",
                      t.due_at && new Date(t.due_at) < new Date()
                        ? "text-rose-600"
                        : "text-muted-foreground",
                    )}
                  >
                    {formatDueShort(t.due_at)}
                  </p>
                </div>
                {t.priority === "high" && (
                  <Badge tone="rose" className="ml-auto shrink-0 text-[10px]">
                    high
                  </Badge>
                )}
              </div>
            ))}
            {tasks.length > 3 && (
              <a href="/tasks" className="block text-[11px] text-muted-foreground hover:text-foreground">
                +{tasks.length - 3} more →
              </a>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

// ── template picker ────────────────────────────────────────────────────────

function extractVars(body: string): string[] {
  const matches = [...body.matchAll(/\{\{([^}]+)\}\}/g)];
  return [...new Set(matches.map((m) => m[1].trim()))];
}

function renderTemplate(body: string, vars: Record<string, string>): string {
  return body.replace(/\{\{([^}]+)\}\}/g, (_, k) => vars[k.trim()] ?? `{{${k.trim()}}}`);
}

function TemplatePickerModal({
  channelType,
  onClose,
  onInsert,
}: {
  channelType: string;
  onClose: () => void;
  onInsert: (text: string) => void;
}) {
  const [templates, setTemplates] = useState<Template[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<Template | null>(null);
  const [vars, setVars] = useState<Record<string, string>>({});

  useEffect(() => {
    void (async () => {
      try {
        const res = await fetch("/api/templates");
        if (res.ok) {
          const all: Template[] = await res.json();
          // Channel-matched templates plus "canned" quick replies (channel-agnostic).
          setTemplates(
            all.filter(
              (t) => t.kind === channelType || t.channel_type === channelType || t.kind === "canned",
            ),
          );
        }
      } finally {
        setLoading(false);
      }
    })();
  }, [channelType]);

  const varKeys = selected ? extractVars(selected.body) : [];

  const filtered = templates.filter((t) =>
    t.name.toLowerCase().includes(search.toLowerCase()) ||
    t.body.toLowerCase().includes(search.toLowerCase()),
  );

  function handleSelect(t: Template) {
    setSelected(t);
    const initial: Record<string, string> = {};
    extractVars(t.body).forEach((k) => { initial[k] = ""; });
    setVars(initial);
  }

  function handleInsert() {
    if (!selected) return;
    onInsert(renderTemplate(selected.body, vars));
    onClose();
  }

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 sm:items-center px-4 pb-4 sm:pb-0">
      <div className="flex w-full max-w-xl flex-col rounded-xl border bg-background shadow-xl" style={{ maxHeight: "80vh" }}>
        <div className="flex items-center justify-between border-b px-4 py-3">
          <h2 className="text-sm font-semibold">Insert template</h2>
          <button onClick={onClose} aria-label="Close" className="text-muted-foreground hover:text-foreground">
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex flex-1 overflow-hidden">
          {/* Template list */}
          <div className="flex w-48 shrink-0 flex-col border-r">
            <div className="p-2">
              <input
                autoFocus
                placeholder="Search…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="h-8 w-full rounded-md border border-input bg-background px-2 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
              />
            </div>
            <div className="flex-1 overflow-y-auto">
              {loading && (
                <p className="px-3 py-4 text-center text-xs text-muted-foreground">Loading…</p>
              )}
              {!loading && filtered.length === 0 && (
                <p className="px-3 py-4 text-center text-xs text-muted-foreground">
                  No templates found
                </p>
              )}
              {filtered.map((t) => (
                <button
                  key={t.id}
                  onClick={() => handleSelect(t)}
                  className={cn(
                    "w-full px-3 py-2 text-left text-xs transition-colors hover:bg-muted",
                    selected?.id === t.id && "bg-primary/10 font-medium text-primary",
                  )}
                >
                  <span className="block truncate">{t.name}</span>
                  <span className="mt-0.5 block truncate text-muted-foreground">{t.language}</span>
                </button>
              ))}
            </div>
          </div>

          {/* Preview + variable fill */}
          <div className="flex flex-1 flex-col overflow-y-auto p-4">
            {!selected ? (
              <p className="m-auto text-center text-sm text-muted-foreground">
                Select a template to preview
              </p>
            ) : (
              <div className="space-y-4">
                <div>
                  <p className="mb-1 text-xs font-medium uppercase text-muted-foreground">Preview</p>
                  <div className="rounded-lg border bg-muted/30 p-3 text-sm whitespace-pre-wrap">
                    {renderTemplate(selected.body, vars)}
                  </div>
                </div>
                {varKeys.length > 0 && (
                  <div>
                    <p className="mb-2 text-xs font-medium uppercase text-muted-foreground">Variables</p>
                    <div className="space-y-2">
                      {varKeys.map((k) => (
                        <label key={k} className="block space-y-1 text-sm">
                          <span className="font-mono text-xs text-primary">{`{{${k}}}`}</span>
                          <input
                            value={vars[k] ?? ""}
                            onChange={(e) => setVars((prev) => ({ ...prev, [k]: e.target.value }))}
                            placeholder={`Enter ${k}…`}
                            className="flex h-8 w-full rounded-md border border-input bg-background px-2 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
                          />
                        </label>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>

        <div className="border-t px-4 py-3 flex justify-end gap-2">
          <Button variant="outline" size="sm" onClick={onClose}>Cancel</Button>
          <Button size="sm" disabled={!selected} onClick={handleInsert}>
            Insert
          </Button>
        </div>
      </div>
    </div>
  );
}

// ── main client ────────────────────────────────────────────────────────────

export function InboxClient({
  initialConversations,
  initialCursor = null,
  initialContacts,
  members,
}: {
  initialConversations: Conversation[];
  initialCursor?: string | null;
  initialContacts: Contact[];
  members: Member[];
}) {
  const router = useRouter();
  const searchParams = useSearchParams();
  const memberName = (id: string | null | undefined) =>
    id ? (members.find((m) => m.user_id === id)?.full_name ?? null) : null;
  const [conversations, setConversations] = useState<Conversation[]>(initialConversations);
  // Keyset "Load more": cursor for the next page (null = no more), seeded from
  // the server-rendered first page's X-Next-Cursor.
  const [nextCursor, setNextCursor] = useState<string | null>(initialCursor);
  const [loadingMore, setLoadingMore] = useState(false);
  // Pages the user has expanded to. The SSE/poll refresh REPLACES the list, so
  // it must refetch everything currently shown — limit grows with pages, capped
  // at the backend max (200 = 4 pages); past that a poll trims back to 200.
  const pagesRef = useRef(1);
  const [filters, setFilters] = useState<Filters>({
    status: searchParams.get("status") ?? "",
    channel_type: searchParams.get("channel_type") ?? "",
    assigned_to: searchParams.get("assigned_to") ?? "",
  });
  const [loadingConvs, setLoadingConvs] = useState(false);
  const [selectedContactId, setSelectedContactId] = useState<string | null>(
    // Deep link (?contact=<id>) — global search and screen-pop land here.
    searchParams.get("contact") ?? initialConversations[0]?.contact_id ?? null,
  );
  // Which channel the Reply composer sends on; re-defaulted per selection.
  const [replyChannel, setReplyChannel] = useState<"whatsapp" | "sms">("whatsapp");
  // Thread view filter (Intercom-style channel views): "" = merged timeline.
  const [channelView, setChannelView] = useState<string>("");
  // Track last-seen last_message_at per conversation to detect new messages
  const [seenAt, setSeenAt] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      initialConversations
        .filter((c) => c.last_message_at)
        .map((c) => [c.id, c.last_message_at!]),
    ),
  );
  const [messages, setMessages] = useState<Message[]>([]);
  const [notes, setNotes] = useState<Note[]>([]);
  const [draft, setDraft] = useState("");
  const [composeMode, setComposeMode] = useState<"reply" | "note">("reply");
  const [loadingMsgs, setLoadingMsgs] = useState(false);
  const [sending, setSending] = useState(false);
  const [showModal, setShowModal] = useState(false);
  const [showTemplatePicker, setShowTemplatePicker] = useState(false);
  const [togglingStatus, setTogglingStatus] = useState(false);
  const [showCallPicker, setShowCallPicker] = useState(false);
  const { requestDial } = useSoftphone();
  const bottomRef = useRef<HTMLDivElement>(null);
  const filtersRef = useRef(filters);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  // Newest last_message_at seen so far — null until the first fetch settles,
  // so the initial page load never fires a notification.
  const lastActivityRef = useRef<number | null>(null);
  const [bulkMode, setBulkMode] = useState(false);
  const [bulkSelected, setBulkSelected] = useState<Set<string>>(new Set());
  const [bulkBusy, setBulkBusy] = useState(false);
  const sseRef = useRef<EventSource | null>(null);
  const sseReconnectRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useKeyboard(
    {
      n: () => setShowModal(true),
      N: () => setShowModal(true),
      Escape: () => setShowModal(false),
    },
    !showModal,
  );

  useEffect(() => {
    filtersRef.current = filters;
  }, [filters]);

  const fetchConversations = useCallback(async (showLoader = false) => {
    const f = filtersRef.current;
    if (showLoader) setLoadingConvs(true);
    try {
      const qs = new URLSearchParams();
      if (f.status) qs.set("status", f.status);
      if (f.channel_type) qs.set("channel_type", f.channel_type);
      // Refresh everything the user has expanded to, not just page one.
      qs.set("limit", String(Math.min(pagesRef.current * 50, 200)));
      const res = await fetch(`/api/conversations?${qs}`);
      if (res.ok) {
        const next: Conversation[] = await res.json();
        // Chirp + notify when a conversation's last activity moved forward
        // while the agent isn't looking — without this, a backgrounded tab
        // means silently missed WhatsApp/SMS messages.
        const prev = lastActivityRef.current;
        if (prev !== null) {
          const fresh = next.filter((c) => {
            const t = c.last_message_at ? new Date(c.last_message_at).getTime() : 0;
            return t > prev;
          });
          if (fresh.length > 0 && document.visibilityState !== "visible") {
            playMessageChirp();
            notify(
              fresh.length === 1 ? "New message" : `${fresh.length} new messages`,
              fresh.length === 1
                ? `New activity from ${fresh[0].contact_display_name ?? "a contact"}`
                : "New activity in your inbox",
              "konnexa-inbox",
            );
          }
        }
        lastActivityRef.current = next.reduce(
          (m, c) => Math.max(m, c.last_message_at ? new Date(c.last_message_at).getTime() : 0),
          0,
        );
        const noFilters = !f.status && !f.channel_type;
        setConversations((prev) => {
          // A refresh REPLACES the list. An unfiltered refresh coming back
          // empty while rows are on screen is a transient race (observed in
          // CI: it wiped the list mid-"Load more", leaving only page 2) —
          // keep what we have; the next poll/SSE refresh re-syncs.
          if (next.length === 0 && noFilters && prev.length > 0) return prev;
          return next;
        });
        setNextCursor(res.headers.get("X-Next-Cursor"));
      }
    } finally {
      if (showLoader) setLoadingConvs(false);
    }
  }, []);

  useEffect(() => {
    // Filter change = a new view: collapse back to page one.
    pagesRef.current = 1;
    const t = setTimeout(() => fetchConversations(true), 300);
    return () => clearTimeout(t);
  }, [filters, fetchConversations]);

  // Append the next keyset page for the current filter view.
  const loadMore = useCallback(async () => {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    // Bump BEFORE the fetch: an SSE/poll refresh racing this append computes
    // its limit from pagesRef — with the old value it would REPLACE the list
    // with page one and eat the appended rows (the CI 50-vs-51 failure).
    const prevPages = pagesRef.current;
    pagesRef.current = Math.min(pagesRef.current + 1, 4);
    try {
      const f = filtersRef.current;
      const qs = new URLSearchParams();
      if (f.status) qs.set("status", f.status);
      if (f.channel_type) qs.set("channel_type", f.channel_type);
      if (f.assigned_to) qs.set("assigned_to", f.assigned_to);
      qs.set("after", nextCursor);
      const res = await fetch(`/api/conversations?${qs}`);
      if (res.ok) {
        const more = (await res.json()) as Conversation[];
        // Dedupe guard against cursor-boundary shifts under live updates.
        setConversations((prev) => {
          const seen = new Set(prev.map((c) => c.id));
          return [...prev, ...more.filter((c) => !seen.has(c.id))];
        });
        setNextCursor(res.headers.get("X-Next-Cursor"));
      } else {
        pagesRef.current = prevPages;
      }
    } catch (err) {
      pagesRef.current = prevPages;
      throw err;
    } finally {
      setLoadingMore(false);
    }
  }, [nextCursor, loadingMore]);

  // Quiet re-fetch of the open thread (no skeleton): picks up delivery-status
  // ticks and messages that arrived on the customer's other channels. Reads
  // the selection from a ref so SSE/poll callbacks never go stale.
  const selectedConvIdsRef = useRef("");
  const refreshThread = useCallback(async () => {
    const idsStr = selectedConvIdsRef.current;
    if (!idsStr) return;
    const ids = idsStr.split(",");
    try {
      const pages = await Promise.all(
        ids.map((id) =>
          fetch(`/api/conversations/${id}/messages`).then((r) => (r.ok ? r.json() : [])),
        ),
      );
      // Apply only if the agent hasn't switched customers mid-flight.
      if (selectedConvIdsRef.current === idsStr) {
        setMessages((pages as Message[][]).flat());
      }
    } catch {
      // Best-effort refresh; the next tick retries.
    }
  }, []);

  // SSE for real-time updates; 60s poll as fallback heartbeat
  useEffect(() => {
    function connect() {
      if (sseRef.current) sseRef.current.close();
      const es = new EventSource("/api/conversations/stream");
      sseRef.current = es;
      es.onmessage = () => {
        void fetchConversations(false);
        void refreshThread();
      };
      es.onerror = () => {
        es.close();
        sseRef.current = null;
        if (sseReconnectRef.current) clearTimeout(sseReconnectRef.current);
        sseReconnectRef.current = setTimeout(connect, 5_000);
      };
    }
    connect();
    return () => {
      sseRef.current?.close();
      if (sseReconnectRef.current) clearTimeout(sseReconnectRef.current);
    };
  }, [fetchConversations, refreshThread]);

  useEffect(() => {
    if (pollRef.current) clearInterval(pollRef.current);
    pollRef.current = setInterval(() => {
      void fetchConversations(false);
      void refreshThread();
    }, 60_000);
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [fetchConversations, refreshThread]);

  const groups = useMemo(() => groupByContact(conversations), [conversations]);
  const selectedGroup = selectedContactId
    ? (groups.find((g) => g.contactId === selectedContactId) ?? null)
    : null;
  // Stable key for the selected group's conversation set — the thread reloads
  // when a new channel thread joins the group (e.g. first send on a channel).
  const selectedConvIds = selectedGroup
    ? selectedGroup.conversations
        .map((c) => c.id)
        .sort()
        .join(",")
    : "";

  // Load messages + notes across ALL of the customer's conversations and
  // merge into one timeline (NeoDove pattern: the person, not the channel,
  // is the unit of work).
  useEffect(() => {
    selectedConvIdsRef.current = selectedConvIds;
    if (!selectedConvIds) return;
    const ids = selectedConvIds.split(",");
    let cancelled = false;
    setLoadingMsgs(true);
    setMessages([]);
    setNotes([]);
    Promise.all([
      Promise.all(
        ids.map((id) =>
          fetch(`/api/conversations/${id}/messages`).then((r) => (r.ok ? r.json() : [])),
        ),
      ),
      Promise.all(
        ids.map((id) =>
          fetch(`/api/conversations/${id}/notes`).then((r) => (r.ok ? r.json() : [])),
        ),
      ),
    ])
      .then(([msgPages, notePages]) => {
        if (cancelled) return;
        setMessages((msgPages as Message[][]).flat());
        setNotes((notePages as Note[][]).flat());
      })
      .finally(() => {
        if (!cancelled) setLoadingMsgs(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedConvIds]);

  // Default the composer to the channel the customer last used — for the
  // deep-link (?contact=) mount path only. Row clicks set the default
  // synchronously in their handler: this effect runs AFTER paint, so under
  // load it could land after the user already clicked the channel toggle and
  // silently re-route their reply to the wrong thread (live e2e race).
  const channelDefaultedFor = useRef<string | null>(null);
  useEffect(() => {
    if (!selectedGroup || channelDefaultedFor.current === selectedContactId) return;
    channelDefaultedFor.current = selectedContactId;
    const lastMessaging = selectedGroup.conversations.find(
      (c) => c.channel_type === "whatsapp" || c.channel_type === "sms",
    );
    setReplyChannel((lastMessaging?.channel_type as "whatsapp" | "sms") ?? "whatsapp");
    setChannelView("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedContactId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, notes]);

  const { entitlements, role } = useOrg();
  // Viewer is read-only (server-enforced) — hide every write affordance.
  const readOnly = roleBelow(role, "agent");
  // Display state only (AD-3): the server already rejects non-entitled sends.
  // Thread stays readable; only the Reply composer is gated. Notes never are.
  const replyBlocked =
    selectedGroup !== null && isServiceMissing(entitlements, `${replyChannel}:outbound`);
  const composeBlocked = composeMode === "reply" && replyBlocked;
  const activeContact = selectedGroup
    ? (initialContacts.find((c) => c.id === selectedGroup.contactId) ?? null)
    : null;

  // Notes are channel-less and stay visible in every view.
  const threadItems = mergeThread(
    channelView ? messages.filter((m) => m.channel_type === channelView) : messages,
    notes,
  );
  const multiChannelThread = (selectedGroup?.channels.length ?? 0) > 1;

  async function sendReply() {
    if (!draft.trim() || !selectedGroup || sending) return;
    setSending(true);
    const body = draft.trim();
    try {
      // Send on the chosen channel's thread; open one if the customer has
      // none yet (POST is find-or-open, so this is dedupe-safe).
      let conv = selectedGroup.conversations.find((c) => c.channel_type === replyChannel);
      let newConv: Conversation | null = null;
      if (!conv) {
        const created = await fetch("/api/conversations", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            contact_id: selectedGroup.contactId,
            channel_type: replyChannel,
          }),
        });
        if (!created.ok) {
          toast.error(`Could not start a ${replyChannel === "sms" ? "SMS" : "WhatsApp"} thread`);
          return;
        }
        newConv = {
          ...(await created.json()),
          contact_display_name: selectedGroup.name,
        } as Conversation;
        conv = newConv;
      }
      const convId = conv.id;
      const res = await fetch("/api/conversations/messages", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ conversation_id: convId, body, direction: "outbound" }),
      });
      if (res.ok) {
        const msg: Message = await res.json();
        setDraft("");
        setMessages((prev) => (prev.some((m) => m.id === msg.id) ? prev : [...prev, msg]));
        // Register the new thread only AFTER the message exists server-side:
        // adding it earlier triggers a thread refetch that can race the send
        // and drop the message from view until the next refresh.
        if (newConv) {
          const added = newConv;
          setConversations((prev) =>
            prev.some((c) => c.id === added.id)
              ? prev.map((c) => (c.id === added.id ? { ...c, last_message_at: msg.created_at } : c))
              : [{ ...added, last_message_at: msg.created_at }, ...prev],
          );
        } else {
          setConversations((prev) =>
            prev.map((c) => (c.id === convId ? { ...c, last_message_at: msg.created_at } : c)),
          );
        }
      } else {
        toast.error("Failed to send message — please try again");
      }
    } catch {
      toast.error("Could not reach server");
    } finally {
      setSending(false);
    }
  }

  async function sendNote() {
    if (!draft.trim() || !selectedGroup || sending) return;
    setSending(true);
    const body = draft.trim();
    try {
      const res = await fetch(`/api/conversations/${selectedGroup.latest.id}/notes`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ body }),
      });
      if (res.ok) {
        const note: Note = await res.json();
        setDraft("");
        setNotes((prev) => [...prev, note]);
      } else {
        toast.error("Failed to save note — please try again");
      }
    } catch {
      toast.error("Could not reach server");
    } finally {
      setSending(false);
    }
  }

  function handleSend() {
    if (composeMode === "note") {
      void sendNote();
    } else {
      if (composeBlocked) return; // Enter key path; button is already disabled
      void sendReply();
    }
  }

  // Patch several conversation ids with the same body; sync local state.
  async function patchMany(ids: string[], patch: Record<string, unknown>): Promise<number> {
    const results = await Promise.allSettled(
      ids.map(async (id) => {
        const res = await fetch(`/api/conversations/${id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(patch),
        });
        if (!res.ok) throw new Error(String(res.status));
        const updated: Conversation = await res.json();
        setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      }),
    );
    return results.filter((r) => r.status === "rejected").length;
  }

  // Resolve/reopen the whole customer: every channel thread moves together —
  // a half-resolved customer would silently reappear via the other channel.
  async function toggleStatus() {
    if (!selectedGroup || togglingStatus) return;
    const resolving = selectedGroup.anyOpen;
    const ids = selectedGroup.conversations
      .filter((c) => (resolving ? c.status !== "resolved" : c.status !== "open"))
      .map((c) => c.id);
    if (ids.length === 0) return;
    setTogglingStatus(true);
    try {
      const failed = await patchMany(ids, { status: resolving ? "resolved" : "open" });
      if (failed > 0) toast.error("Failed to update conversation status");
      else toast.success(`Conversation ${resolving ? "resolved" : "reopened"}`);
    } catch {
      toast.error("Could not reach server");
    } finally {
      setTogglingStatus(false);
    }
  }

  // Bulk select-and-act on customers (resolve / assign many at once).
  async function bulkPatch(patch: Record<string, unknown>) {
    if (bulkSelected.size === 0) return;
    setBulkBusy(true);
    try {
      const ids = groups
        .filter((g) => bulkSelected.has(g.contactId))
        .flatMap((g) => g.conversations.map((c) => c.id));
      const failed = await patchMany(ids, patch);
      const customers = bulkSelected.size;
      if (failed > 0) toast.error(`${failed} of ${ids.length} updates failed`);
      else toast.success(`${customers} customer${customers > 1 ? "s" : ""} updated`);
      setBulkSelected(new Set());
      setBulkMode(false);
      await fetchConversations(false);
    } finally {
      setBulkBusy(false);
    }
  }

  async function patchGroup(group: ContactGroup, patch: Record<string, unknown>) {
    try {
      const failed = await patchMany(
        group.conversations.map((c) => c.id),
        patch,
      );
      if (failed > 0) toast.error("Failed to update conversation");
    } catch {
      toast.error("Could not reach server");
    }
  }

  return (
    <>
      <div className="mb-4 flex items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-normal">Inbox</h1>
        {/* title lives on the wrapper: the Button's disabled style sets
            pointer-events-none, which suppresses tooltips on the button itself */}
        <span
          title={
            hasNoOutboundMessaging(entitlements)
              ? "Messaging is not part of your subscription — contact Konnexa"
              : undefined
          }
        >
          <Button
            size="sm"
            onClick={() => setShowModal(true)}
            disabled={hasNoOutboundMessaging(entitlements) || readOnly}
          >
            <MessageSquarePlus className="h-4 w-4" />
            New conversation
          </Button>
        </span>
      </div>

      {showModal && (
        <NewConversationModal
          contacts={initialContacts}
          onClose={() => setShowModal(false)}
          onCreated={(conv) => {
            // POST is find-or-open: guard against re-adding an existing thread.
            setConversations((prev) =>
              prev.some((c) => c.id === conv.id) ? prev : [conv, ...prev],
            );
            setSelectedContactId(conv.contact_id);
            if (conv.channel_type === "whatsapp" || conv.channel_type === "sms") {
              setReplyChannel(conv.channel_type);
            }
            setShowModal(false);
          }}
        />
      )}

      {showTemplatePicker && selectedGroup && (
        <TemplatePickerModal
          channelType={replyChannel}
          onClose={() => setShowTemplatePicker(false)}
          onInsert={(text) => setDraft((prev) => (prev ? `${prev}\n${text}` : text))}
        />
      )}

      <div className="grid h-[calc(100vh-9rem)] gap-4 xl:grid-cols-[280px_1fr_260px]">
        {/* Left: conversation list */}
        <Card className="flex flex-col overflow-hidden">
          <FilterBar filters={filters} onChange={(f) => setFilters((prev) => ({ ...prev, ...f }))} />
          <div className="flex items-center justify-between border-b px-4 py-1.5">
            <button
              onClick={() => {
                setBulkMode((v) => !v);
                setBulkSelected(new Set());
              }}
              className="text-xs text-muted-foreground hover:text-foreground"
            >
              {bulkMode ? "Cancel selection" : "Select"}
            </button>
            {bulkMode && (
              <span className="text-xs text-muted-foreground">{bulkSelected.size} selected</span>
            )}
          </div>
          <div className="flex-1 overflow-y-auto">
            {loadingConvs ? (
              <ConvSkeleton />
            ) : groups.length === 0 ? (
              <p className="px-4 py-8 text-center text-sm text-muted-foreground">
                No conversations match these filters.
              </p>
            ) : (
              <div className="divide-y">
                {groups.map((group) => {
                  const name = group.name;
                  const ini = initials(name);
                  const isSelected = group.contactId === selectedContactId;
                  const unread =
                    !isSelected &&
                    group.conversations.some(
                      (c) => c.last_message_at && c.last_message_at > (seenAt[c.id] ?? ""),
                    );
                  return (
                    <button
                      key={group.contactId}
                      onClick={() => {
                        if (bulkMode) {
                          setBulkSelected((prev) => {
                            const next = new Set(prev);
                            if (next.has(group.contactId)) next.delete(group.contactId);
                            else next.add(group.contactId);
                            return next;
                          });
                          return;
                        }
                        setSelectedContactId(group.contactId);
                        {
                          // Mark as defaulted so the mount-path effect skips —
                          // it runs post-paint and could otherwise override a
                          // toggle click the user makes right after selecting.
                          channelDefaultedFor.current = group.contactId;
                          const lastMessaging = group.conversations.find(
                            (c) => c.channel_type === "whatsapp" || c.channel_type === "sms",
                          );
                          setReplyChannel(
                            (lastMessaging?.channel_type as "whatsapp" | "sms") ?? "whatsapp",
                          );
                          setChannelView("");
                        }
                        setSeenAt((prev) => {
                          const next = { ...prev };
                          for (const c of group.conversations) {
                            if (c.last_message_at) next[c.id] = c.last_message_at;
                          }
                          return next;
                        });
                      }}
                      aria-pressed={bulkMode ? bulkSelected.has(group.contactId) : isSelected}
                      aria-label={name}
                      className={cn(
                        "flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-muted/60",
                        !bulkMode && isSelected && "bg-muted",
                        bulkMode && bulkSelected.has(group.contactId) && "bg-primary/5",
                      )}
                    >
                      {bulkMode && (
                        <input
                          type="checkbox"
                          readOnly
                          checked={bulkSelected.has(group.contactId)}
                          className="mt-2.5 h-4 w-4 shrink-0 accent-primary"
                          aria-hidden="true"
                          tabIndex={-1}
                        />
                      )}
                      <span
                        aria-hidden="true"
                        className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary"
                      >
                        {ini}
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-baseline justify-between gap-1">
                          <span className={cn("truncate text-sm", unread ? "font-semibold" : "font-medium")}>{name}</span>
                          <div className="flex shrink-0 items-center gap-1.5">
                            {unread && (
                              <span className="h-2 w-2 rounded-full bg-blue-500" aria-label="Unread" />
                            )}
                            <span className="text-[11px] text-muted-foreground">
                              {group.lastMessageAt ? formatDate(group.lastMessageAt) : ""}
                            </span>
                          </div>
                        </div>
                        {/* Quiet metadata line, not pills — chips styled as
                            buttons invited clicks that did nothing (Customer
                            Zero feedback; Intercom-style quiet markers). */}
                        <div className="mt-1 flex items-center gap-1 text-[11px] text-muted-foreground">
                          <span className={cn(group.anyOpen && "font-medium text-cyan-600")}>
                            {group.anyOpen ? "open" : group.latest.status}
                          </span>
                          {group.channels.map((ch) => (
                            <span key={ch} className="before:mr-1 before:content-['·']">
                              {ch}
                            </span>
                          ))}
                          {group.latest.priority !== "normal" && (
                            <Badge tone="orange">{group.latest.priority}</Badge>
                          )}
                        </div>
                      </div>
                    </button>
                  );
                })}
                {nextCursor && (
                  <div className="p-3 text-center">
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
              </div>
            )}
          </div>
          {bulkMode && bulkSelected.size > 0 && !readOnly && (
            <div className="flex flex-wrap items-center gap-2 border-t bg-muted/40 px-3 py-2">
              <Button size="sm" variant="outline" disabled={bulkBusy} onClick={() => void bulkPatch({ status: "resolved" })}>
                Resolve
              </Button>
              <Button size="sm" variant="outline" disabled={bulkBusy} onClick={() => void bulkPatch({ status: "open" })}>
                Reopen
              </Button>
              <select
                className="rounded-md border border-input bg-background px-2 py-1 text-xs"
                disabled={bulkBusy}
                defaultValue=""
                onChange={(e) => {
                  if (e.target.value) void bulkPatch({ assigned_to_user_id: e.target.value });
                  e.target.value = "";
                }}
                aria-label="Assign selected conversations"
              >
                <option value="" disabled>Assign to…</option>
                {members.map((m) => (
                  <option key={m.id} value={m.user_id}>{m.full_name}</option>
                ))}
              </select>
            </div>
          )}
        </Card>

        {/* Middle: message thread */}
        <Card className="flex flex-col overflow-hidden">
          <div className="flex flex-col gap-2 border-b px-4 py-3">
            <div className="flex items-center justify-between gap-3">
              <div className="min-w-0">
                <h2 className="truncate text-sm font-semibold">
                  {selectedGroup ? selectedGroup.name : "No conversation selected"}
                </h2>
                {selectedGroup && (
                  <p className="truncate text-xs capitalize text-muted-foreground">
                    {selectedGroup.channels.join(" · ")}
                  </p>
                )}
              </div>
              {selectedGroup && (() => {
                const callableChannels = activeContact?.channels.filter(
                  (ch) => ch.channel_type === "sms" || ch.channel_type === "voice",
                ) ?? [];
                return callableChannels.length > 0 ? (
                  <div className="relative shrink-0">
                    <Button
                      variant="outline"
                      size="sm"
                      aria-label="Call contact"
                      onClick={() => {
                        if (callableChannels.length === 1) {
                          requestDial(callableChannels[0].channel_value, activeContact?.display_name, activeContact?.id);
                        } else {
                          setShowCallPicker((v) => !v);
                        }
                      }}
                    >
                      <Phone className="h-3.5 w-3.5" />
                    </Button>
                    {showCallPicker && callableChannels.length > 1 && (
                      <div className="absolute right-0 top-full z-20 mt-1 min-w-[160px] rounded-lg border bg-background shadow-lg">
                        {callableChannels.map((ch) => (
                          <button
                            key={ch.id}
                            className="flex w-full flex-col px-3 py-2 text-left text-xs hover:bg-muted"
                            onClick={() => {
                              requestDial(ch.channel_value, activeContact?.display_name, activeContact?.id);
                              setShowCallPicker(false);
                            }}
                          >
                            <span className="font-medium capitalize">{ch.channel_type}</span>
                            <span className="text-muted-foreground">{ch.channel_value}</span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ) : null;
              })()}
              {selectedGroup && (
                <FollowUpButton
                  contactId={selectedGroup.contactId}
                  contactName={selectedGroup.name}
                />
              )}
              {selectedGroup && !readOnly && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={toggleStatus}
                  disabled={togglingStatus}
                  className="shrink-0"
                >
                  {togglingStatus ? "…" : selectedGroup.anyOpen ? "Resolve" : "Reopen"}
                </Button>
              )}
            </div>
            {selectedGroup && (
              <div className="flex flex-wrap items-center gap-2">
                {multiChannelThread && (
                  <div
                    className="flex overflow-hidden rounded-md border"
                    role="group"
                    aria-label="Filter timeline by channel"
                  >
                    {["", ...selectedGroup.channels].map((ch) => (
                      <button
                        key={ch || "all"}
                        type="button"
                        onClick={() => setChannelView(ch)}
                        aria-pressed={channelView === ch}
                        className={cn(
                          "px-2.5 py-1 text-xs font-medium capitalize transition-colors",
                          channelView === ch
                            ? "bg-primary text-primary-foreground"
                            : "text-muted-foreground hover:text-foreground",
                        )}
                      >
                        {ch === "" ? "All" : ch}
                      </button>
                    ))}
                  </div>
                )}
                <select
                  className="rounded border border-input bg-background px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-ring"
                  value={selectedGroup.latest.priority}
                  onChange={(e) => patchGroup(selectedGroup, { priority: e.target.value })}
                  aria-label="Conversation priority"
                >
                  <option value="low">Low priority</option>
                  <option value="normal">Normal priority</option>
                  <option value="high">High priority</option>
                  <option value="urgent">Urgent</option>
                </select>
                <select
                  className="rounded border border-input bg-background px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-ring"
                  value={selectedGroup.latest.assigned_to_user_id ?? ""}
                  onChange={(e) =>
                    patchGroup(selectedGroup, {
                      assigned_to_user_id: e.target.value || null,
                    })
                  }
                  aria-label="Assign to agent"
                >
                  <option value="">Unassigned</option>
                  {members.map((m) => (
                    <option key={m.user_id} value={m.user_id}>
                      {m.full_name}
                    </option>
                  ))}
                </select>
              </div>
            )}
          </div>

          {/* Thread */}
          <div className="flex-1 space-y-3 overflow-y-auto bg-muted/10 p-4">
            {!selectedGroup ? (
              <p className="text-center text-sm text-muted-foreground">
                Select a conversation to start messaging.
              </p>
            ) : loadingMsgs ? (
              <div className="space-y-3">
                {Array.from({ length: 4 }).map((_, i) => (
                  <div key={i} className={cn("flex", i % 2 === 0 ? "justify-end" : "justify-start")}>
                    <div className="h-10 w-48 animate-pulse rounded-2xl bg-muted" />
                  </div>
                ))}
              </div>
            ) : threadItems.length === 0 ? (
              <p className="text-center text-sm text-muted-foreground">
                No messages yet — send the first one.
              </p>
            ) : (
              threadItems.map((item) => {
                if (item.kind === "note") {
                  return (
                    <div key={item.data.id} className="flex justify-center">
                      <div className="w-full max-w-[90%] rounded-lg border border-amber-200 bg-amber-50 px-4 py-2.5 dark:border-amber-800 dark:bg-amber-950/40">
                        <div className="mb-1.5 flex items-center gap-1.5">
                          <Lock className="h-3 w-3 text-amber-600" aria-hidden="true" />
                          <span className="text-[11px] font-semibold uppercase tracking-wide text-amber-700 dark:text-amber-400">
                            Internal note
                            {memberName(item.data.author_user_id)
                              ? ` — ${memberName(item.data.author_user_id)}`
                              : ""}
                          </span>
                        </div>
                        <p className="text-sm leading-relaxed text-foreground">{item.data.body}</p>
                        <p className="mt-1 text-right text-[11px] text-amber-600/70">
                          {formatTime(item.data.created_at)}
                        </p>
                      </div>
                    </div>
                  );
                }

                const msg = item.data;
                return (
                  <div
                    key={msg.id}
                    className={cn(
                      "flex",
                      msg.direction === "outbound" ? "justify-end" : "justify-start",
                    )}
                  >
                    <div
                      className={cn(
                        "max-w-[72%] rounded-2xl px-4 py-2 text-sm",
                        msg.direction === "outbound"
                          ? "rounded-br-sm bg-primary text-primary-foreground"
                          : "rounded-bl-sm border bg-background",
                      )}
                    >
                      <p className="leading-relaxed">{msg.body}</p>
                      <div
                        className={cn(
                          "mt-1 flex items-center justify-end gap-1 text-[11px]",
                          msg.direction === "outbound"
                            ? "text-primary-foreground/70"
                            : "text-muted-foreground",
                        )}
                      >
                        {multiChannelThread && (
                          <span className="font-medium uppercase tracking-wide">
                            {msg.channel_type === "whatsapp" ? "WA" : msg.channel_type}
                          </span>
                        )}
                        <span>
                          {msg.sent_at ? formatTime(msg.sent_at) : formatTime(msg.created_at)}
                        </span>
                        {msg.direction === "outbound" && <MsgStatusIcon status={msg.status} />}
                      </div>
                    </div>
                  </div>
                );
              })
            )}
            <div ref={bottomRef} />
          </div>

          {/* Compose */}
          <div className="border-t bg-background">
            {/* Reply / Note toggle */}
            <div className="flex border-b">
              <button
                onClick={() => setComposeMode("reply")}
                className={cn(
                  "flex-1 py-2 text-xs font-medium transition-colors",
                  composeMode === "reply"
                    ? "border-b-2 border-primary text-primary"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                Reply
              </button>
              <button
                onClick={() => setComposeMode("note")}
                className={cn(
                  "flex-1 py-2 text-xs font-medium transition-colors",
                  composeMode === "note"
                    ? "border-b-2 border-amber-500 text-amber-600"
                    : "text-muted-foreground hover:text-foreground",
                )}
              >
                <Lock className="mr-1 inline h-3 w-3" aria-hidden="true" />
                Internal note
              </button>
            </div>

            <div className="p-3">
              <Textarea
                placeholder={
                  readOnly
                    ? "Your role is view-only"
                    : !selectedGroup
                      ? "Select a conversation first"
                      : composeMode === "note"
                        ? "Add an internal note — only visible to your team…"
                        : composeBlocked
                          ? upgradePrompt(replyChannel)
                          : `Type a ${replyChannel === "sms" ? "SMS" : "WhatsApp"} message…`
                }
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                disabled={!selectedGroup || composeBlocked || readOnly}
                aria-label={composeMode === "note" ? "Internal note body" : "Message body"}
                className={cn(
                  "resize-none",
                  composeMode === "note" &&
                    "border-amber-200 bg-amber-50/50 focus-visible:ring-amber-400 dark:border-amber-800 dark:bg-amber-950/20",
                )}
                rows={2}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    handleSend();
                  }
                }}
              />
              <div className="mt-2 flex items-center justify-between gap-2">
                {composeMode === "reply" ? (
                  <div className="flex items-center gap-2">
                    {selectedGroup && (
                      <div
                        className="flex overflow-hidden rounded-md border"
                        role="group"
                        aria-label="Send via channel"
                      >
                        {(["whatsapp", "sms"] as const).map((ch) => (
                          <button
                            key={ch}
                            type="button"
                            onClick={() => setReplyChannel(ch)}
                            aria-pressed={replyChannel === ch}
                            className={cn(
                              "px-2.5 py-1 text-xs font-medium transition-colors",
                              replyChannel === ch
                                ? "bg-primary text-primary-foreground"
                                : "text-muted-foreground hover:text-foreground",
                            )}
                          >
                            {ch === "whatsapp" ? "WhatsApp" : "SMS"}
                          </button>
                        ))}
                      </div>
                    )}
                    {composeBlocked && selectedGroup ? (
                      <div className="flex items-center gap-1.5 text-xs font-medium text-amber-600">
                        <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                        {upgradePrompt(replyChannel)}
                      </div>
                    ) : replyChannel === "whatsapp" ? (
                      // 24h session window is a WhatsApp concept — showing it
                      // on SMS was misleading (SMS has no session window).
                      <div className="hidden items-center gap-1.5 text-xs text-muted-foreground sm:flex">
                        <Clock3 className="h-3.5 w-3.5" aria-hidden="true" />
                        24h service window
                      </div>
                    ) : null}
                    {selectedGroup && !composeBlocked && (
                      <button
                        type="button"
                        onClick={() => setShowTemplatePicker(true)}
                        className="flex items-center gap-1 rounded-md px-2 py-1 text-xs text-muted-foreground hover:bg-muted hover:text-foreground"
                        title="Insert template"
                      >
                        <FileText className="h-3.5 w-3.5" />
                        Template
                      </button>
                    )}
                  </div>
                ) : (
                  <div className="flex items-center gap-1.5 text-xs text-amber-600">
                    <Lock className="h-3.5 w-3.5" aria-hidden="true" />
                    Not sent to customer
                  </div>
                )}
                <Button
                  size="sm"
                  onClick={handleSend}
                  disabled={!draft.trim() || !selectedGroup || sending || composeBlocked || readOnly}
                  aria-label={composeMode === "note" ? "Save internal note" : "Send message"}
                  className={
                    composeMode === "note"
                      ? "bg-amber-500 hover:bg-amber-600 text-white"
                      : undefined
                  }
                >
                  {composeMode === "note" ? (
                    <>
                      <Lock className="h-4 w-4" />
                      {sending ? "Saving…" : "Save note"}
                    </>
                  ) : (
                    <>
                      <Send className="h-4 w-4" />
                      {sending
                        ? "Sending…"
                        : `Send ${replyChannel === "sms" ? "SMS" : "WhatsApp"}`}
                    </>
                  )}
                </Button>
              </div>
            </div>
          </div>
        </Card>

        {/* Right: contact context */}
        <Card className="overflow-hidden">
          <div className="border-b px-4 py-3">
            <h2 className="text-sm font-semibold">Contact</h2>
          </div>
          <div className="overflow-y-auto">
            {activeContact ? (
              <ContactSidebar contact={activeContact} />
            ) : (
              <p className="px-4 py-8 text-center text-sm text-muted-foreground">
                Select a conversation to see contact details.
              </p>
            )}
          </div>
        </Card>
      </div>
    </>
  );
}
