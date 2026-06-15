"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { FilePlus2, MessageSquareText, Phone, Search, X } from "lucide-react";

import { Softphone } from "@/components/softphone";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { cn } from "@/lib/utils";

interface ContactChannel {
  id: string;
  channel_type: string;
  channel_value: string;
  is_primary: boolean;
}

interface Contact {
  id: string;
  display_name: string;
  given_name: string | null;
  family_name: string | null;
  lifecycle_stage: string;
  source: string | null;
  consent_status: string;
  created_at: string;
  channels: ContactChannel[];
}

const LIFECYCLE_TONES: Record<string, "cyan" | "emerald" | "slate"> = {
  lead: "cyan",
  patient: "emerald",
  inactive: "slate",
};

const LIFECYCLE_OPTIONS = ["lead", "patient", "inactive"];

function initials(name: string) {
  return name.split(" ").map((w) => w[0]).join("").toUpperCase().slice(0, 2);
}

function primaryChannel(contact: Contact) {
  return contact.channels.find((c) => c.is_primary) ?? contact.channels[0] ?? null;
}

function voiceChannel(contact: Contact) {
  return contact.channels.find((c) => c.channel_type === "voice") ?? null;
}

// ── Add Contact Modal ─────────────────────────────────────────────────────────

interface NewContactModalProps {
  onClose: () => void;
  onCreated: (contact: Contact) => void;
}

function NewContactModal({ onClose, onCreated }: NewContactModalProps) {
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
          <button onClick={onClose} className="text-muted-foreground hover:text-foreground">
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4 px-5 py-5">
          <div className="space-y-2">
            <label htmlFor="display-name" className="text-sm font-medium">
              Full name <span className="text-rose-500">*</span>
            </label>
            <Input
              id="display-name"
              placeholder="Priya Rao"
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
              required
              autoFocus
            />
          </div>

          <div className="space-y-2">
            <label htmlFor="phone" className="text-sm font-medium">
              Phone number
            </label>
            <Input
              id="phone"
              type="tel"
              placeholder="+91 98765 43210"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
            />
          </div>

          <div className="space-y-2">
            <label htmlFor="whatsapp" className="text-sm font-medium">
              WhatsApp number
            </label>
            <Input
              id="whatsapp"
              placeholder="+91 98765 43210"
              value={whatsapp}
              onChange={(e) => setWhatsapp(e.target.value)}
            />
          </div>

          <div className="space-y-2">
            <label htmlFor="lifecycle" className="text-sm font-medium">
              Stage
            </label>
            <select
              id="lifecycle"
              value={lifecycle}
              onChange={(e) => setLifecycle(e.target.value)}
              className="w-full rounded-md border bg-background px-3 py-2 text-sm"
            >
              {LIFECYCLE_OPTIONS.map((o) => (
                <option key={o} value={o}>
                  {o.charAt(0).toUpperCase() + o.slice(1)}
                </option>
              ))}
            </select>
          </div>

          {error && (
            <p className="rounded-md bg-rose-50 px-3 py-2 text-sm text-rose-700">{error}</p>
          )}

          <div className="flex gap-2 pt-1">
            <Button type="button" variant="outline" className="flex-1" onClick={onClose}>
              Cancel
            </Button>
            <Button type="submit" className="flex-1" disabled={submitting}>
              {submitting ? "Saving…" : "Add contact"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── Contact Detail Panel ──────────────────────────────────────────────────────

interface ContactDetailProps {
  contact: Contact;
  onMessage: () => void;
  messagingLoading: boolean;
}

function ContactDetail({ contact, onMessage, messagingLoading }: ContactDetailProps) {
  const channel = primaryChannel(contact);
  const voice = voiceChannel(contact);
  const tone = LIFECYCLE_TONES[contact.lifecycle_stage] ?? "slate";
  const [showDialer, setShowDialer] = useState(false);

  const dialNumber = voice?.channel_value ?? channel?.channel_value ?? "";

  return (
    <div className="space-y-5">
      {/* Header */}
      <Card>
        <CardContent className="flex flex-col gap-4 pt-5 md:flex-row md:items-start md:justify-between">
          <div className="flex items-center gap-3">
            <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-primary/10 text-sm font-semibold text-primary">
              {initials(contact.display_name)}
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-xl font-semibold">{contact.display_name}</h2>
                <Badge tone={tone}>{contact.lifecycle_stage}</Badge>
              </div>
              <p className="mt-0.5 text-sm text-muted-foreground">
                {channel
                  ? `${channel.channel_type} · ${channel.channel_value}`
                  : "No contact channel on file"}
              </p>
            </div>
          </div>
          <div className="flex shrink-0 flex-wrap gap-2">
            <Button
              variant="outline"
              size="sm"
              onClick={() => setShowDialer((v) => !v)}
            >
              <Phone className="h-4 w-4" />
              {showDialer ? "Hide dialer" : "Call"}
            </Button>
            <Button size="sm" disabled={messagingLoading} onClick={onMessage}>
              <MessageSquareText className="h-4 w-4" />
              {messagingLoading ? "Opening…" : "Message"}
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Inline softphone */}
      {showDialer && (
        <Softphone
          toNumber={dialNumber}
          contactName={contact.display_name}
          onCallEnd={() => setShowDialer(false)}
        />
      )}

      {/* Info */}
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
            <p className="mt-0.5 capitalize">{contact.consent_status.replace("_", " ")}</p>
          </div>
          {contact.source && (
            <div>
              <p className="text-xs font-medium uppercase text-muted-foreground">Source</p>
              <p className="mt-0.5">{contact.source}</p>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Placeholders */}
      <div className="grid gap-5 lg:grid-cols-3">
        {[
          { title: "Calls", body: "No calls yet" },
          { title: "Campaign history", body: "No campaigns sent" },
          { title: "Tasks", body: "No tasks assigned" },
        ].map(({ title, body }) => (
          <Card key={title}>
            <CardHeader>
              <CardTitle>{title}</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-sm text-muted-foreground">{body}</p>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Timeline */}
      <Card>
        <CardHeader>
          <CardTitle>Timeline</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="flex items-center justify-between gap-3 rounded-lg border bg-muted/30 px-3 py-2">
            <span className="text-sm text-muted-foreground">Contact created</span>
            <span className="text-xs text-muted-foreground">
              {new Date(contact.created_at).toLocaleDateString("en-IN", {
                day: "numeric",
                month: "short",
                year: "numeric",
              })}
            </span>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function PatientsPage() {
  const router = useRouter();
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [showModal, setShowModal] = useState(false);
  const [startingConv, setStartingConv] = useState(false);

  useEffect(() => {
    loadContacts();
  }, []);

  async function loadContacts() {
    setLoading(true);
    try {
      const res = await fetch("/api/contacts");
      if (res.ok) setContacts(await res.json());
    } finally {
      setLoading(false);
    }
  }

  function handleCreated(contact: Contact) {
    setContacts((prev) => [contact, ...prev]);
    setSelectedId(contact.id);
    setShowModal(false);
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

  const filtered = contacts.filter(
    (c) =>
      c.display_name.toLowerCase().includes(search.toLowerCase()) ||
      c.channels.some((ch) => ch.channel_value.includes(search))
  );

  const selected = contacts.find((c) => c.id === selectedId) ?? null;

  return (
    <>
      {showModal && (
        <NewContactModal onClose={() => setShowModal(false)} onCreated={handleCreated} />
      )}

      <div className="mb-5 flex items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold tracking-normal">Contacts</h1>
        <Button onClick={() => setShowModal(true)}>
          <FilePlus2 className="h-4 w-4" />
          Add contact
        </Button>
      </div>

      <div className="grid gap-5 xl:grid-cols-[340px_1fr]">
        {/* Left: contacts list */}
        <div className="flex flex-col gap-3">
          <div className="relative">
            <Search className="absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
            <Input
              placeholder="Search contacts…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="pl-9"
            />
          </div>

          <Card className="overflow-hidden">
            {loading ? (
              <p className="px-4 py-8 text-center text-sm text-muted-foreground">Loading…</p>
            ) : filtered.length === 0 ? (
              <p className="px-4 py-8 text-center text-sm text-muted-foreground">
                {search ? "No contacts match your search." : "No contacts yet. Add your first one."}
              </p>
            ) : (
              <div className="divide-y">
                {filtered.map((contact) => {
                  const channel = primaryChannel(contact);
                  const tone = LIFECYCLE_TONES[contact.lifecycle_stage] ?? "slate";
                  return (
                    <button
                      key={contact.id}
                      onClick={() => setSelectedId(contact.id)}
                      className={cn(
                        "flex w-full items-center gap-3 px-4 py-3 text-left transition-colors hover:bg-muted",
                        selectedId === contact.id && "bg-muted"
                      )}
                    >
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
                        {initials(contact.display_name)}
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm font-medium">{contact.display_name}</p>
                        <p className="truncate text-xs text-muted-foreground">
                          {channel?.channel_value ?? "No channel"}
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

        {/* Right: detail panel */}
        {selected ? (
          <ContactDetail
            contact={selected}
            onMessage={handleMessage}
            messagingLoading={startingConv}
          />
        ) : (
          <Card>
            <CardContent className="py-16 text-center text-sm text-muted-foreground">
              Select a contact to view their record.
            </CardContent>
          </Card>
        )}
      </div>
    </>
  );
}
