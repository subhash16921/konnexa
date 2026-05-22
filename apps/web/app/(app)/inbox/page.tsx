import { CheckCircle2, Clock3, MoreHorizontal, Send, UserPlus } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { formatTime, getContact, getConversations, getMessages, initials } from "@/lib/api";
import { cn } from "@/lib/utils";

export default async function InboxPage() {
  const conversations = await getConversations().catch(() => []);
  const first = conversations[0] ?? null;

  const [messages, activeContact] = await Promise.all([
    first ? getMessages(first.id).catch(() => []) : Promise.resolve([]),
    first ? getContact(first.contact_id).catch(() => null) : Promise.resolve(null),
  ]);

  return (
    <>
      <PageHeader
        title="Inbox"
        description="WhatsApp conversations connected to contact records, appointment status, assignment, notes, and follow-up work."
        action={{ label: "Assign", icon: UserPlus }}
      />

      <div className="grid min-h-[calc(100vh-9rem)] gap-4 xl:grid-cols-[330px_1fr_330px]">
        {/* Conversation list */}
        <Card className="overflow-hidden">
          <div className="border-b px-4 py-3">
            <h2 className="text-sm font-semibold">
              Open conversations{" "}
              {conversations.length > 0 && (
                <span className="ml-1 text-muted-foreground">({conversations.length})</span>
              )}
            </h2>
          </div>
          {conversations.length === 0 ? (
            <p className="px-4 py-8 text-center text-sm text-muted-foreground">No open conversations.</p>
          ) : (
            <div className="divide-y">
              {conversations.map((conv, index) => (
                <button
                  key={conv.id}
                  className={cn(
                    "flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-muted",
                    index === 0 && "bg-cyan-50"
                  )}
                >
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-primary text-sm font-semibold text-primary-foreground">
                    {initials(conv.subject ?? conv.contact_id.slice(0, 6))}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2">
                      <p className="truncate text-sm font-semibold">
                        {conv.subject ?? "Conversation"}
                      </p>
                      <span className="text-xs text-muted-foreground">
                        {conv.last_message_at ? formatTime(conv.last_message_at) : "—"}
                      </span>
                    </div>
                    <p className="mt-1 truncate text-sm text-muted-foreground">
                      {conv.priority !== "normal" ? `Priority: ${conv.priority}` : conv.status}
                    </p>
                    <div className="mt-2 flex items-center gap-2">
                      <Badge tone={conv.status === "open" ? "cyan" : "slate"}>{conv.status}</Badge>
                    </div>
                  </div>
                </button>
              ))}
            </div>
          )}
        </Card>

        {/* Message thread */}
        <Card className="flex min-h-[540px] flex-col overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold">
                {activeContact?.display_name ?? first?.subject ?? "Select a conversation"}
              </h2>
              <p className="truncate text-xs text-muted-foreground">
                {first ? `${first.status} · ${first.priority} priority` : "No conversation selected"}
              </p>
            </div>
            {first && (
              <Button variant="ghost" size="icon" aria-label="Conversation actions">
                <MoreHorizontal className="h-4 w-4" />
              </Button>
            )}
          </div>
          <div className="flex-1 space-y-3 overflow-y-auto bg-background p-4">
            {messages.length === 0 ? (
              <p className="text-center text-sm text-muted-foreground">
                {first ? "No messages in this conversation yet." : "No conversation selected."}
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
                      "max-w-[78%] rounded-lg px-3 py-2 text-sm shadow-panel",
                      msg.direction === "outbound"
                        ? "bg-primary text-primary-foreground"
                        : "border bg-card"
                    )}
                  >
                    <p>{msg.body}</p>
                    <p
                      className={cn(
                        "mt-1 text-right text-[11px]",
                        msg.direction === "outbound"
                          ? "text-primary-foreground/75"
                          : "text-muted-foreground"
                      )}
                    >
                      {msg.sent_at ? formatTime(msg.sent_at) : ""}
                    </p>
                  </div>
                </div>
              ))
            )}
          </div>
          <div className="border-t p-3">
            <Textarea placeholder="Type WhatsApp reply" />
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-xs text-muted-foreground">
                <Clock3 className="h-4 w-4" />
                24h service window open
              </div>
              <Button>
                <Send className="h-4 w-4" />
                Send
              </Button>
            </div>
          </div>
        </Card>

        {/* Contact context panel */}
        <Card className="overflow-hidden">
          <div className="border-b px-4 py-3">
            <h2 className="text-sm font-semibold">Patient context</h2>
          </div>
          {activeContact ? (
            <div className="space-y-4 p-4">
              <section>
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="truncate text-base font-semibold">{activeContact.display_name}</p>
                    <p className="text-sm text-muted-foreground">{activeContact.lifecycle_stage}</p>
                  </div>
                  <Badge tone={activeContact.lifecycle_stage === "lead" ? "cyan" : "emerald"}>
                    {activeContact.lifecycle_stage}
                  </Badge>
                </div>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Badge tone="slate">Consent: {activeContact.consent_status}</Badge>
                  {activeContact.source && <Badge tone="slate">{activeContact.source}</Badge>}
                </div>
              </section>

              <section className="rounded-lg border bg-background p-3">
                <p className="text-xs font-medium uppercase text-muted-foreground">
                  Appointment status
                </p>
                <p className="mt-2 text-sm text-muted-foreground">No appointment on file</p>
              </section>

              <section className="rounded-lg border bg-background p-3">
                <p className="text-xs font-medium uppercase text-muted-foreground">Open task</p>
                <p className="mt-2 text-sm text-muted-foreground">No open tasks</p>
              </section>

              {activeContact.channels.length > 0 && (
                <section className="rounded-lg border bg-background p-3">
                  <p className="text-xs font-medium uppercase text-muted-foreground">Channel</p>
                  <div className="mt-2 flex items-center gap-2 text-sm text-emerald-700">
                    <CheckCircle2 className="h-4 w-4" />
                    {activeContact.channels[0].channel_type} ·{" "}
                    {activeContact.channels[0].channel_value}
                  </div>
                </section>
              )}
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
