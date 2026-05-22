import { FilePlus2, MessageSquareText, Phone } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getContacts } from "@/lib/api";

export default async function PatientsPage() {
  const contacts = await getContacts().catch(() => []);
  const active = contacts[0] ?? null;

  return (
    <>
      <PageHeader
        title="Patient detail"
        description="A contact-first record with dental context layered on top: channels, conversations, notes, tasks, appointments, and recall history."
        action={{ label: "Add contact", icon: FilePlus2 }}
      />

      <div className="grid gap-5 xl:grid-cols-[360px_1fr]">
        <Card className="overflow-hidden">
          <CardHeader>
            <CardTitle>Contacts</CardTitle>
          </CardHeader>
          {contacts.length === 0 ? (
            <p className="px-4 py-8 text-center text-sm text-muted-foreground">No contacts yet.</p>
          ) : (
            <div className="divide-y">
              {contacts.map((contact) => (
                <button
                  key={contact.id}
                  className="flex w-full items-start justify-between gap-3 px-4 py-3 text-left hover:bg-muted"
                >
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold">{contact.display_name}</p>
                    <p className="mt-1 truncate text-xs text-muted-foreground">
                      {contact.channels[0]?.channel_value ?? "No channel"}
                    </p>
                  </div>
                  <Badge tone={contact.lifecycle_stage === "lead" ? "cyan" : "emerald"}>
                    {contact.lifecycle_stage}
                  </Badge>
                </button>
              ))}
            </div>
          )}
        </Card>

        {active ? (
          <div className="space-y-5">
            <Card>
              <CardContent className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-xl font-semibold">{active.display_name}</h2>
                    <Badge tone={active.lifecycle_stage === "lead" ? "cyan" : "emerald"}>
                      {active.lifecycle_stage}
                    </Badge>
                  </div>
                  <p className="mt-1 text-sm text-muted-foreground">
                    {active.channels[0]
                      ? `${active.channels[0].channel_type} · ${active.channels[0].channel_value}`
                      : "No contact channel on file"}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {active.source && (
                      <Badge tone="slate">{active.source}</Badge>
                    )}
                    <Badge tone="slate">Consent: {active.consent_status}</Badge>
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
                  <CardTitle>Appointment</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-sm text-muted-foreground">No appointment on file</p>
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle>Recall</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-sm text-muted-foreground">No recall rule active</p>
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle>Campaign history</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-sm text-muted-foreground">No campaigns sent</p>
                </CardContent>
              </Card>
            </div>

            <Card>
              <CardHeader>
                <CardTitle>Timeline</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="flex items-center justify-between gap-3 rounded-lg border bg-background px-3 py-2">
                  <span className="text-sm text-muted-foreground">Contact created</span>
                  <span className="text-xs text-muted-foreground">
                    {new Date(active.created_at).toLocaleDateString("en-IN", {
                      day: "numeric",
                      month: "short",
                      year: "numeric",
                    })}
                  </span>
                </div>
              </CardContent>
            </Card>
          </div>
        ) : (
          <Card>
            <CardContent className="py-12 text-center text-sm text-muted-foreground">
              Select a contact to view their record.
            </CardContent>
          </Card>
        )}
      </div>
    </>
  );
}
