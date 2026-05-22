import { FilePlus2, MessageSquareText, Phone } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { patients } from "@/lib/data";

export default function PatientsPage() {
  const activePatient = patients[1];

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
          <div className="divide-y">
            {patients.map((patient) => (
              <button key={patient.name} className="flex w-full items-start justify-between gap-3 px-4 py-3 text-left hover:bg-muted">
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold">{patient.name}</p>
                  <p className="mt-1 truncate text-xs text-muted-foreground">{patient.next}</p>
                </div>
                <Badge tone={patient.stage === "Lead" ? "cyan" : "emerald"}>{patient.stage}</Badge>
              </button>
            ))}
          </div>
        </Card>

        <div className="space-y-5">
          <Card>
            <CardContent className="flex flex-col gap-4 md:flex-row md:items-start md:justify-between">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-xl font-semibold">{activePatient.name}</h2>
                  <Badge tone="emerald">{activePatient.stage}</Badge>
                </div>
                <p className="mt-1 text-sm text-muted-foreground">Primary WhatsApp contact, owner {activePatient.owner}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {activePatient.tags.map((tag) => (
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
                <CardTitle>Appointment</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm font-semibold">{activePatient.next}</p>
                <p className="mt-2 text-sm text-muted-foreground">Implant review with Dr. Rao</p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Recall</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm font-semibold">{activePatient.recall}</p>
                <p className="mt-2 text-sm text-muted-foreground">6-month cleaning rule</p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Campaign history</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm font-semibold">2 sent, 1 replied</p>
                <p className="mt-2 text-sm text-muted-foreground">Latest: treatment follow-up</p>
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Timeline</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {["WhatsApp reply received", "Implant review booked", "Post-treatment task completed"].map((event) => (
                <div key={event} className="flex items-center justify-between gap-3 rounded-lg border bg-background px-3 py-2">
                  <span className="text-sm">{event}</span>
                  <span className="text-xs text-muted-foreground">May 2026</span>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      </div>
    </>
  );
}

