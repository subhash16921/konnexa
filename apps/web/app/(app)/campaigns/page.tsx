import { Megaphone, Send } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getCampaigns } from "@/lib/api";

export default async function CampaignsPage() {
  const campaigns = await getCampaigns().catch(() => []);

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
            {campaigns.length === 0 ? (
              <p className="py-8 text-center text-sm text-muted-foreground">
                No campaigns yet.
              </p>
            ) : (
              campaigns.map((campaign) => (
                <div key={campaign.id} className="rounded-lg border bg-background p-4">
                  <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold">{campaign.name}</p>
                      {Object.keys(campaign.audience_filter).length > 0 && (
                        <p className="mt-1 text-sm text-muted-foreground">
                          {Object.entries(campaign.audience_filter)
                            .map(([k, v]) => `${k}: ${v}`)
                            .join(" · ")}
                        </p>
                      )}
                    </div>
                    <Badge tone={campaign.status === "running" ? "cyan" : "slate"}>
                      {campaign.status}
                    </Badge>
                  </div>
                  <div className="mt-4 grid gap-3 text-sm md:grid-cols-3">
                    <div>
                      <p className="text-xs text-muted-foreground">Status</p>
                      <p className="mt-1 font-semibold capitalize">{campaign.status}</p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Scheduled</p>
                      <p className="mt-1 font-semibold">
                        {campaign.scheduled_at
                          ? new Date(campaign.scheduled_at).toLocaleDateString("en-IN")
                          : "—"}
                      </p>
                    </div>
                    <div>
                      <p className="text-xs text-muted-foreground">Template</p>
                      <p className="mt-1 font-semibold">
                        {campaign.template_id ? campaign.template_id.slice(0, 8) + "…" : "None"}
                      </p>
                    </div>
                  </div>
                </div>
              ))
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Audience builder</CardTitle>
          </CardHeader>
          <CardContent>
            <div className="space-y-3">
              {["Cleaning due", "Consented to WhatsApp", "Last visit before Dec 2025"].map(
                (filter) => (
                  <div key={filter} className="rounded-md border bg-background px-3 py-2 text-sm">
                    {filter}
                  </div>
                )
              )}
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
