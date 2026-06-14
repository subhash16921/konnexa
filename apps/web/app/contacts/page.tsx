import { FilePlus2, MessageSquareText, Phone } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { contacts } from "@/lib/data";

export default function ContactsPage() {
  const activeContact = contacts[1];

  return (
    <>
      <PageHeader
        title="Contacts"
        description="Contact records with linked channels (WhatsApp, SMS, Voice), conversation history, notes, tasks, and call log."
        action={{ label: "Add contact", icon: FilePlus2 }}
      />

      <div className="grid gap-5 xl:grid-cols-[360px_1fr]">
        <Card className="overflow-hidden">
          <CardHeader>
            <CardTitle>All contacts</CardTitle>
          </CardHeader>
          <div className="divide-y">
            {contacts.map((contact) => (
              <button key={contact.name} className="flex w-full items-start justify-between gap-3 px-4 py-3 text-left hover:bg-muted">
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold">{contact.name}</p>
                  <p className="mt-1 truncate text-xs text-muted-foreground">{contact.channels.join(" · ")}</p>
                </div>
                <Badge tone={contact.stage === "Lead" ? "cyan" : "emerald"}>{contact.stage}</Badge>
              </button>
            ))}
          </div>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardContent className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-xl font-semibold">{activeContact.name}</h2>
                  <Badge tone="emerald">{activeContact.stage}</Badge>
                </div>
                <p className="mt-1 text-sm text-muted-foreground">Owner: {activeContact.owner}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {activeContact.tags.map((tag) => (
                    <Badge key={tag} tone="slate">
                      {tag}
                    </Badge>
                  ))}
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                <Button variant="outline">
                  <Phone className="h-4 w-4" />
                  Call
                </Button>
                <Button>
                  <MessageSquareText className="h-4 w-4" />
                  Message
                </Button>
              </div>
            </CardContent>
          </Card>

          <div className="grid gap-5 lg:grid-cols-3">
            <Card>
              <CardHeader>
                <CardTitle>Channels</CardTitle>
              </CardHeader>
              <CardContent>
                {activeContact.channels.map((ch) => (
                  <p key={ch} className="text-sm font-semibold">{ch}</p>
                ))}
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Open tasks</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm font-semibold">1 open</p>
                <p className="mt-2 text-sm text-muted-foreground">Call back re: enterprise pricing</p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Campaign history</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm font-semibold">1 sent, 1 replied</p>
                <p className="mt-2 text-sm text-muted-foreground">Latest: onboarding SMS</p>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Timeline</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {["WhatsApp reply received", "Outbound call completed (4m 22s)", "Onboarding SMS delivered"].map((event) => (
                <div key={event} className="flex items-center justify-between gap-3 rounded-lg border bg-background px-3 py-2">
                  <span className="text-sm">{event}</span>
                  <span className="text-xs text-muted-foreground">Jun 2026</span>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}

