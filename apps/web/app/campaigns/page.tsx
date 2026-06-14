import { Megaphone, Send } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { campaigns } from "@/lib/data";

export default function CampaignsPage() {
  return (
    <>
      <PageHeader
        title="Campaigns"
        description="One campaign is one execution against a selected audience, with recipient history separated from reusable template content."
        action={{ label: "Create campaign", icon: Megaphone }}
      />

      <div className="grid gap-5 xl:grid-cols-[1fr_360px]">
        <Card>
          <CardHeader>
            <CardTitle>Campaign runs</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {campaigns.map((campaign) => (
              <div key={campaign.name} className="rounded-lg border bg-background p-4">
                <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold">{campaign.name}</p>
                    <p className="mt-1 text-sm text-muted-foreground">{campaign.audience}</p>
                  </div>
                  <Badge tone={campaign.status === "Running" ? "cyan" : "slate"}>{campaign.status}</Badge>
                </div>
                <div className="mt-4 grid gap-3 text-sm md:grid-cols-3">
                  <div>
                    <p className="text-xs text-muted-foreground">Recipients</p>
                    <p className="mt-1 font-semibold">{campaign.recipients}</p>
                  </div>
                  <div>
                    <p className="text-xs text-muted-foreground">Sent</p>
                    <p className="mt-1 font-semibold">{campaign.sent}</p>
                  </div>
                  <div>
                    <p className="text-xs text-muted-foreground">Remaining</p>
                    <p className="mt-1 font-semibold">{campaign.recipients - campaign.sent}</p>
                  </div>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Selected contacts</CardTitle>
            <Badge tone="emerald">126</Badge>
          </CardHeader>
          <CardContent>
            <div className="space-y-3">
              {["Cleaning due", "Consented to WhatsApp", "Last visit before Dec 2025"].map((filter) => (
                <div key={filter} className="rounded-md border bg-background px-3 py-2 text-sm">
                  {filter}
                </div>
              ))}
            </div>
            <Button className="mt-4 w-full">
              <Send className="h-4 w-4" />
              Schedule send
            </Button>
          </CardContent>
        </Card>
      </div>
    </>
  );
}

