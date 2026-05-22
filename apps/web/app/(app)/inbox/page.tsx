"use client";

import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Clock3, MessageSquarePlus, MoreHorizontal, Send, X } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";

// ── Types ────────────────────────────────────────────────────────────────────

interface Conversation {
  id: string;
  contact_id: string;
  contact_display_name: string | null;
  subject: string | null;
  status: string;
  priority: string;
  last_message_at: string | null;
  created_at: string;
}

interface Message {
  id: string;
  conversation_id: string;
  direction: "inbound" | "outbound";
  body: string | null;
  status: string;
  sent_at: string | null;
  created_at: string;
}

interface Contact {
  id: string;
  display_name: string;
  lifecycle_stage: string;
  consent_status: string;
  source: string | null;
  channels: { channel_type: string; channel_value: string; is_primary: boolean }[];
}

// ── Helpers ──────────────────────────────────────────────────────────────────

function initials(name: string) {
  return name.split(" ").map((w) => w[0]).join("").toUpperCase().slice(0, 2);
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

// ── New Conversation Modal ───────────────────────────────────────────────────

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
    c.display_name.toLowerCase().includes(search.toLowerCase())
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
          subject: subject || null,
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
          <button onClick={onClose} className="text-muted-foreground hover:text-foreground">
            <X className="h-4 w-4" />
          </button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-4 px-5 py-5">
          <div className="space-y-2">
            <label className="text-sm font-medium">
              Patient <span className="text-rose-500">*</span>
            </label>
            {selectedContact ? (
              <div className="flex items-center justify-between rounded-md border bg-muted/30 px-3 py-2">
                <span className="text-sm font-medium">{selectedContact.display_name}</span>
                <button
                  type="button"
                  onClick={() => setSelectedContact(null)}
                  className="text-muted-foreground hover:text-foreground"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            ) : (
              <div className="space-y-1">
                <Input
                  placeholder="Search patients…"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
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
                          onClick={() => { setSelectedContact(c); setSearch(""); }}
                          className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-muted"
                        >
                          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-[10px] font-semibold text-primary">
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

// ── Page ─────────────────────────────────────────────────────────────────────

export default function InboxPage() {
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [loadingMsgs, setLoadingMsgs] = useState(false);
  const [sending, setSending] = useState(false);
  const [showModal, setShowModal] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    Promise.all([
      fetch("/api/conversations").then((r) => r.json()),
      fetch("/api/contacts").then((r) => r.json()),
    ]).then(([convs, ctcts]) => {
      setConversations(convs);
      setContacts(ctcts);
      if (convs.length > 0) setSelectedId(convs[0].id);
    });
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    setLoadingMsgs(true);
    fetch(`/api/conversations/${selectedId}/messages`)
      .then((r) => r.json())
      .then((data) => { setMessages(data); })
      .finally(() => setLoadingMsgs(false));
  }, [selectedId]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  const selected = conversations.find((c) => c.id === selectedId) ?? null;
  const activeContact = selected
    ? contacts.find((c) => c.id === selected.contact_id) ?? null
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
            c.id === selectedId ? { ...c, last_message_at: msg.created_at } : c
          )
        );
      }
    } finally {
      setSending(false);
    }
  }

  function handleCreated(conv: Conversation) {
    setConversations((prev) => [conv, ...prev]);
    setSelectedId(conv.id);
    setMessages([]);
    setShowModal(false);
  }

  return (
    <>
      {showModal && (
        <NewConversationModal
          contacts={contacts}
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
          <div className="border-b px-4 py-3">
            <h2 className="text-sm font-semibold">
              Open
              {conversations.length > 0 && (
                <span className="ml-1 text-muted-foreground">({conversations.length})</span>
              )}
            </h2>
          </div>
          {conversations.length === 0 ? (
            <p className="px-4 py-8 text-center text-sm text-muted-foreground">
              No conversations yet.
            </p>
          ) : (
            <div className="divide-y overflow-y-auto">
              {conversations.map((conv) => {
                const name = conv.contact_display_name ?? conv.subject ?? "Unknown";
                return (
                  <button
                    key={conv.id}
                    onClick={() => setSelectedId(conv.id)}
                    className={cn(
                      "flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-muted",
                      selectedId === conv.id && "bg-muted"
                    )}
                  >
                    <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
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
                <p className="truncate text-xs text-muted-foreground">
                  {selected.status} · {selected.priority} priority
                </p>
              )}
            </div>
            {selected && (
              <Button variant="ghost" size="icon">
                <MoreHorizontal className="h-4 w-4" />
              </Button>
            )}
          </div>

          <div className="flex-1 space-y-3 overflow-y-auto bg-muted/10 p-4">
            {!selected ? (
              <p className="text-center text-sm text-muted-foreground">
                Select a conversation to start messaging.
              </p>
            ) : loadingMsgs ? (
              <p className="text-center text-sm text-muted-foreground">Loading messages…</p>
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
                    msg.direction === "outbound" ? "justify-end" : "justify-start"
                  )}
                >
                  <div
                    className={cn(
                      "max-w-[72%] rounded-2xl px-4 py-2 text-sm",
                      msg.direction === "outbound"
                        ? "rounded-br-sm bg-primary text-primary-foreground"
                        : "rounded-bl-sm border bg-background"
                    )}
                  >
                    <p className="leading-relaxed">{msg.body}</p>
                    <p
                      className={cn(
                        "mt-1 text-right text-[11px]",
                        msg.direction === "outbound"
                          ? "text-primary-foreground/70"
                          : "text-muted-foreground"
                      )}
                    >
                      {msg.sent_at ? formatTime(msg.sent_at) : formatTime(msg.created_at)}
                    </p>
                  </div>
                </div>
              ))
            )}
            <div ref={bottomRef} />
          </div>

          <div className="border-t bg-background p-3">
            <Textarea
              placeholder={selected ? "Type a WhatsApp message…" : "Select a conversation first"}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              disabled={!selected}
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
                <Clock3 className="h-3.5 w-3.5" />
                24h service window
              </div>
              <Button size="sm" onClick={sendMessage} disabled={!draft.trim() || !selected || sending}>
                <Send className="h-4 w-4" />
                {sending ? "Sending…" : "Send"}
              </Button>
            </div>
          </div>
        </Card>

        {/* Right: contact context */}
        <Card className="overflow-hidden">
          <div className="border-b px-4 py-3">
            <h2 className="text-sm font-semibold">Patient context</h2>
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
                <Badge
                  tone={activeContact.lifecycle_stage === "lead" ? "cyan" : "emerald"}
                >
                  {activeContact.lifecycle_stage}
                </Badge>
              </div>

              <div className="flex flex-wrap gap-1.5">
                <Badge tone="slate">
                  Consent: {activeContact.consent_status.replace("_", " ")}
                </Badge>
                {activeContact.source && (
                  <Badge tone="slate">{activeContact.source}</Badge>
                )}
              </div>

              {activeContact.channels.length > 0 && (
                <div className="rounded-lg border bg-muted/30 p-3">
                  <p className="mb-2 text-xs font-medium uppercase text-muted-foreground">
                    Channel
                  </p>
                  <div className="flex items-center gap-2 text-sm text-emerald-700">
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                    <span className="truncate">
                      {activeContact.channels[0].channel_type} ·{" "}
                      {activeContact.channels[0].channel_value}
                    </span>
                  </div>
                </div>
              )}

              <div className="rounded-lg border bg-muted/30 p-3">
                <p className="mb-1 text-xs font-medium uppercase text-muted-foreground">
                  Appointment
                </p>
                <p className="text-sm text-muted-foreground">No appointment on file</p>
              </div>

              <div className="rounded-lg border bg-muted/30 p-3">
                <p className="mb-1 text-xs font-medium uppercase text-muted-foreground">
                  Open tasks
                </p>
                <p className="text-sm text-muted-foreground">No open tasks</p>
              </div>
            </div>
          ) : (
            <p className="px-4 py-8 text-center text-sm text-muted-foreground">
              Select a conversation to see patient details.
            </p>
          )}
        </Card>
      </div>
    </>
  );
}
