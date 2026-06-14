import { CheckCircle2, Clock3, MoreHorizontal, Send, UserPlus } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { conversations, contacts, thread } from "@/lib/data";
import { cn } from "@/lib/utils";

export default function InboxPage() {
  const activeContact = contacts[0];

  return (
    <>
      <PageHeader
        title="Inbox"
        description="WhatsApp and SMS conversations connected to contact records, assignments, notes, and follow-up tasks."
        action={{ label: "Assign", icon: UserPlus }}
      />

      <div className="grid min-h-[calc(100vh-9rem)] gap-4 xl:grid-cols-[330px_1fr_330px]">
        <Card className="overflow-hidden">
          <div className="border-b px-4 py-3">
            <h2 className="text-sm font-semibold">Open conversations</h2>
          </div>
          <div className="divide-y">
            {conversations.map((conversation, index) => (
              <button
                key={conversation.name}
                className={cn(
                  "flex w-full items-start gap-3 px-4 py-3 text-left transition-colors hover:bg-muted",
                  index === 0 && "bg-cyan-50"
                )}
              >
                <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-md bg-primary text-sm font-semibold text-primary-foreground">
                  {conversation.name
                    .split(" ")
                    .map((part) => part[0])
                    .join("")}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <p className="truncate text-sm font-semibold">{conversation.name}</p>
                    <span className="text-xs text-muted-foreground">{conversation.time}</span>
                  </div>
                  <p className="mt-1 truncate text-sm text-muted-foreground">{conversation.subject}</p>
                  <div className="mt-2 flex items-center gap-2">
                    <Badge tone={conversation.stage === "Inquiry" ? "cyan" : "slate"}>{conversation.stage}</Badge>
                    {conversation.unread > 0 ? <Badge tone="rose">{conversation.unread}</Badge> : null}
                  </div>
                </div>
              </button>
            ))}
          </div>
        </Card>

        <Card className="flex min-h-[540px] flex-col overflow-hidden">
          <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold">Asha Menon</h2>
              <p className="truncate text-xs text-muted-foreground">WhatsApp inquiry, owned by Neha</p>
            </div>
            <Button variant="ghost" size="icon" aria-label="Conversation actions">
              <MoreHorizontal className="h-4 w-4" />
            </Button>
          </div>
          <div className="flex-1 space-y-3 overflow-y-auto bg-background p-4">
            {thread.map((message) => (
              <div
                key={`${message.time}-${message.body}`}
                className={cn("flex", message.direction === "outbound" ? "justify-end" : "justify-start")}
              >
                <div
                  className={cn(
                    "max-w-[78%] rounded-lg px-3 py-2 text-sm shadow-panel",
                    message.direction === "outbound" ? "bg-primary text-primary-foreground" : "border bg-card"
                  )}
                >
                  <p>{message.body}</p>
                  <p
                    className={cn(
                      "mt-1 text-right text-[11px]",
                      message.direction === "outbound" ? "text-primary-foreground/75" : "text-muted-foreground"
                    )}
                  >
                    {message.time}
                  </p>
                </div>
              </div>
            ))}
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

        <Card className="overflow-hidden">
          <div className="border-b px-4 py-3">
            <h2 className="text-sm font-semibold">Contact context</h2>
          </div>
          <div className="space-y-4 p-4">
            <section>
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="truncate text-base font-semibold">{activeContact.name}</p>
                  <p className="text-sm text-muted-foreground">{activeContact.channels.join(" · ")}</p>
                </div>
                <Badge tone="cyan">{activeContact.stage}</Badge>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                {activeContact.tags.map((tag) => (
                  <Badge key={tag} tone="slate">
                    {tag}
                  </Badge>
                ))}
              </div>
            </section>

            <section className="rounded-lg border bg-background p-3">
              <p className="text-xs font-medium uppercase text-muted-foreground">Owner</p>
              <p className="mt-2 text-sm font-semibold">{activeContact.owner}</p>
              <div className="mt-3 flex items-center gap-2 text-sm text-emerald-700">
                <CheckCircle2 className="h-4 w-4" />
                Assigned
              </div>
            </section>

            <section className="rounded-lg border bg-background p-3">
              <p className="text-xs font-medium uppercase text-muted-foreground">Open task</p>
              <p className="mt-2 text-sm font-semibold">Call back re: enterprise pricing</p>
              <p className="mt-1 text-xs text-muted-foreground">Due today, 10:30</p>
            </section>
          </div>
        </Card>
      </div>
    </>
  );
}

