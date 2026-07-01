"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Check,
  CheckCheck,
  CheckCircle2,
  Clock3,
  MessageSquarePlus,
  Send,
  X,
} from "lucide-react";

import type { Contact, Conversation, Message } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";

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

type Filters = { status: string; channel_type: string };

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
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
        body: JSON.stringify({ contact_id: selectedContact.id, subject: subject || null }),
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
            <label htmlFor="subject" className="text-sm font-medium">
              Subject <span className="text-xs text-muted-foreground">(optional)</span>
            </label>
            <Input
              id="subject"
              placeholder="e.g. Appointment follow-up"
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

// ── main client ────────────────────────────────────────────────────────────

export function InboxClient({
  initialConversations,
  initialContacts,
}: {
  initialConversations: Conversation[];
  initialContacts: Contact[];
}) {
  const [conversations, setConversations] = useState<Conversation[]>(initialConversations);
  const [filters, setFilters] = useState<Filters>({ status: "", channel_type: "" });
  const [loadingConvs, setLoadingConvs] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(
    initialConversations[0]?.id ?? null,
  );
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [loadingMsgs, setLoadingMsgs] = useState(false);
  const [sending, setSending] = useState(false);
  const [showModal, setShowModal] = useState(false);
  const [togglingStatus, setTogglingStatus] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const filtersRef = useRef(filters);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // Keep filtersRef in sync without making fetchConversations depend on filters state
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
      const res = await fetch(`/api/conversations?${qs}`);
      if (res.ok) setConversations(await res.json());
    } finally {
      if (showLoader) setLoadingConvs(false);
    }
  }, []);

  // Debounced fetch on filter change
  useEffect(() => {
    const t = setTimeout(() => fetchConversations(true), 300);
    return () => clearTimeout(t);
  }, [filters, fetchConversations]);

  // 30s background poll
  useEffect(() => {
    if (pollRef.current) clearInterval(pollRef.current);
    pollRef.current = setInterval(() => fetchConversations(false), 30_000);
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [fetchConversations]);

  // Load messages when conversation selected
  useEffect(() => {
    if (!selectedId) return;
    setLoadingMsgs(true);
    fetch(`/api/conversations/${selectedId}/messages`)
      .then((r) => r.json())
      .then((data) => setMessages(data))
      .finally(() => setLoadingMsgs(false));
  }, [selectedId]);

  // Auto-scroll to bottom on new messages
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const selected = conversations.find((c) => c.id === selectedId) ?? null;
  const activeContact = selected
    ? initialContacts.find((c) => c.id === selected.contact_id) ?? null
    : null;

  async function sendMessage() {
    if (!draft.trim() || !selectedId || sending) return;
    setSending(true);
    const body = draft.trim();
    setDraft("");
    try {
      const res = await fetch("/api/conversations/messages", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ conversation_id: selectedId, body, direction: "outbound" }),
      });
      if (res.ok) {
        const msg = await res.json();
        setMessages((prev) => [...prev, msg]);
        setConversations((prev) =>
          prev.map((c) =>
            c.id === selectedId ? { ...c, last_message_at: msg.created_at } : c,
          ),
        );
      }
    } finally {
      setSending(false);
    }
  }

  async function toggleStatus() {
    if (!selected || togglingStatus) return;
    const nextStatus = selected.status === "open" ? "resolved" : "open";
    setTogglingStatus(true);
    try {
      const res = await fetch(`/api/conversations/${selected.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: nextStatus }),
      });
      if (res.ok) {
        const updated: Conversation = await res.json();
        setConversations((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
      }
    } finally {
      setTogglingStatus(false);
    }
  }

  function handleCreated(conv: Conversation) {
    setConversations((prev) => [conv, ...prev]);
    setSelectedId(conv.id);
    setMessages([]);
    setShowModal(false);
  }

  const listLabel =
    filters.status === "open"
      ? "Open"
      : filters.status === "resolved"
        ? "Resolved"
        : "All";

  return (
    <>
      {showModal && (
        <NewConversationModal
          contacts={initialContacts}
          onClose={() => setShowModal(false)}
          onCreated={handleCreated}
        />
      )}

      <div className="mb-5 flex items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-normal">Inbox</h1>
        <Button onClick={() => setShowModal(true)}>
          <MessageSquarePlus className="h-4 w-4" />
          New conversation
        </Button>
      </div>

      <div className="grid min-h-[calc(100vh-9rem)] gap-4 xl:grid-cols-[300px_1fr_280px]">
        {/* Left: conversation list */}
        <Card className="overflow-hidden">
          <FilterBar filters={filters} onChange={(p) => setFilters((prev) => ({ ...prev, ...p }))} />

          <div className="border-b px-4 py-2.5">
            <h2 className="text-xs font-semibold uppercase text-muted-foreground">
              {listLabel}
              {!loadingConvs && conversations.length > 0 && (
                <span className="ml-1">({conversations.length})</span>
              )}
            </h2>
          </div>

          {loadingConvs ? (
            <ConvSkeleton />
          ) : conversations.length === 0 ? (
            <div className="flex flex-col items-center gap-2 px-4 py-10 text-center">
              <p className="text-sm text-muted-foreground">No conversations</p>
              {(filters.status || filters.channel_type) && (
                <button
                  onClick={() => setFilters({ status: "", channel_type: "" })}
                  className="text-xs text-primary hover:underline"
                >
                  Clear filters
                </button>
              )}
            </div>
          ) : (
            <div role="list" className="divide-y overflow-y-auto">
              {conversations.map((conv) => {
                const name = conv.contact_display_name ?? conv.subject ?? "Unknown";
                return (
                  <button
                    key={conv.id}
                    aria-pressed={selectedId === conv.id}
                    aria-label={name}
                    onClick={() => setSelectedId(conv.id)}
                    className={cn(
                      "flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-muted",
                      selectedId === conv.id && "bg-muted",
                    )}
                  >
                    <div
                      aria-hidden="true"
                      className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary"
                    >
                      {initials(name)}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-1">
                        <p className="truncate text-sm font-semibold">{name}</p>
                        <span className="shrink-0 text-[11px] text-muted-foreground">
                          {conv.last_message_at ? formatDate(conv.last_message_at) : "—"}
                        </span>
                      </div>
                      {conv.subject && (
                        <p className="mt-0.5 truncate text-xs text-muted-foreground">
                          {conv.subject}
                        </p>
                      )}
                      <div className="mt-1.5 flex gap-1.5">
                        <Badge tone={conv.status === "open" ? "cyan" : "slate"}>
                          {conv.status}
                        </Badge>
                        <Badge tone="slate">{conv.channel_type}</Badge>
                        {conv.priority !== "normal" && (
                          <Badge tone="orange">{conv.priority}</Badge>
                        )}
                      </div>
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </Card>

        {/* Middle: message thread */}
        <Card className="flex flex-col overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold">
                {selected
                  ? (selected.contact_display_name ?? selected.subject ?? "Conversation")
                  : "No conversation selected"}
              </h2>
              {selected && (
                <p className="truncate text-xs capitalize text-muted-foreground">
                  {selected.channel_type} · {selected.priority} priority
                </p>
              )}
            </div>
            {selected && (
              <Button
                variant="outline"
                size="sm"
                onClick={toggleStatus}
                disabled={togglingStatus}
                className="shrink-0"
              >
                {togglingStatus
                  ? "…"
                  : selected.status === "open"
                    ? "Resolve"
                    : "Reopen"}
              </Button>
            )}
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto bg-muted/10 p-4">
            {!selected ? (
              <p className="text-center text-sm text-muted-foreground">
                Select a conversation to start messaging.
              </p>
            ) : loadingMsgs ? (
              <div className="space-y-3">
                {Array.from({ length: 4 }).map((_, i) => (
                  <div
                    key={i}
                    className={cn("flex", i % 2 === 0 ? "justify-end" : "justify-start")}
                  >
                    <div className="h-10 w-48 animate-pulse rounded-2xl bg-muted" />
                  </div>
                ))}
              </div>
            ) : messages.length === 0 ? (
              <p className="text-center text-sm text-muted-foreground">
                No messages yet — send the first one.
              </p>
            ) : (
              messages.map((msg) => (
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
                      <span>
                        {msg.sent_at ? formatTime(msg.sent_at) : formatTime(msg.created_at)}
                      </span>
                      {msg.direction === "outbound" && <MsgStatusIcon status={msg.status} />}
                    </div>
                  </div>
                </div>
              ))
            )}
            <div ref={bottomRef} />
          </div>

          <div className="border-t bg-background p-3">
            <Textarea
              placeholder={selected ? "Type a message…" : "Select a conversation first"}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              disabled={!selected}
              aria-label="Message body"
              className="resize-none"
              rows={2}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  sendMessage();
                }
              }}
            />
            <div className="mt-2 flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Clock3 className="h-3.5 w-3.5" aria-hidden="true" />
                24h service window
              </div>
              <Button
                size="sm"
                onClick={sendMessage}
                disabled={!draft.trim() || !selected || sending}
                aria-label="Send message"
              >
                <Send className="h-4 w-4" />
                {sending ? "Sending…" : "Send"}
              </Button>
            </div>
          </div>
        </Card>

        {/* Right: contact context */}
        <Card className="overflow-hidden">
          <div className="border-b px-4 py-3">
            <h2 className="text-sm font-semibold">Contact context</h2>
          </div>
          {activeContact ? (
            <div className="space-y-3 p-4">
              <div className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="truncate font-semibold">{activeContact.display_name}</p>
                  <p className="text-sm capitalize text-muted-foreground">
                    {activeContact.lifecycle_stage}
                  </p>
                </div>
                <Badge tone={activeContact.lifecycle_stage === "lead" ? "cyan" : "emerald"}>
                  {activeContact.lifecycle_stage}
                </Badge>
              </div>

              <div className="flex flex-wrap gap-1.5">
                <Badge tone="slate">
                  Consent: {activeContact.consent_status.replace("_", " ")}
                </Badge>
                {activeContact.source && <Badge tone="slate">{activeContact.source}</Badge>}
              </div>

              {activeContact.channels.length > 0 && (
                <div className="rounded-lg border bg-muted/30 p-3">
                  <p className="mb-2 text-xs font-medium uppercase text-muted-foreground">
                    Channel
                  </p>
                  <div className="flex items-center gap-2 text-sm text-emerald-700">
                    <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden="true" />
                    <span className="truncate">
                      {activeContact.channels[0].channel_type} ·{" "}
                      {activeContact.channels[0].channel_value}
                    </span>
                  </div>
                </div>
              )}

              <div className="rounded-lg border bg-muted/30 p-3">
                <p className="mb-1 text-xs font-medium uppercase text-muted-foreground">
                  Open tasks
                </p>
                <p className="text-sm text-muted-foreground">No open tasks</p>
              </div>
            </div>
          ) : (
            <p className="px-4 py-8 text-center text-sm text-muted-foreground">
              Select a conversation to see contact details.
            </p>
          )}
        </Card>
      </div>
    </>
  );
}
