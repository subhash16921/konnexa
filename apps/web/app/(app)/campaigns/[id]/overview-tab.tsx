import { Suspense } from "react";
import Link from "next/link";
import { Phone } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getCampaignStats } from "@/lib/api";
import type { Campaign } from "@/lib/api";

async function StatsBar({ campaignId }: { campaignId: string }) {
  const stats = await getCampaignStats(campaignId).catch(() => null);
  if (!stats || stats.total === 0) return null;

  const pct = (n: number, t: number) => (t > 0 ? Math.round((n / t) * 100) : 0);

  return (
    <Card>
      <CardContent className="p-4">
        <div className="mb-3 grid grid-cols-2 gap-4 sm:grid-cols-5 text-center text-sm">
          {[
            { label: "Total", value: stats.total },
            { label: "Dialled", value: stats.dialled },
            { label: "Connected", value: stats.connected },
            { label: "Pending", value: stats.pending },
            { label: "DNC skipped", value: stats.dnc_skipped },
          ].map(({ label, value }) => (
            <div key={label}>
              <p className="text-xl font-bold">{value}</p>
              <p className="text-xs text-muted-foreground">{label}</p>
            </div>
          ))}
        </div>
        <div className="flex h-2 w-full overflow-hidden rounded-full bg-muted">
          <div
            className="bg-emerald-500 transition-all"
            style={{ width: `${pct(stats.connected, stats.total)}%` }}
          />
          <div
            className="bg-cyan-500 transition-all"
            style={{ width: `${pct(stats.dialled - stats.connected, stats.total)}%` }}
          />
        </div>
        <div className="mt-1 flex gap-4 text-xs text-muted-foreground">
          <span className="flex items-center gap-1">
            <span className="inline-block h-2 w-2 rounded-full bg-emerald-500" />
            Connected {pct(stats.connected, stats.total)}%
          </span>
          <span className="flex items-center gap-1">
            <span className="inline-block h-2 w-2 rounded-full bg-cyan-500" />
            Dialled {pct(stats.dialled, stats.total)}%
          </span>
        </div>
      </CardContent>
    </Card>
  );
}

export function OverviewTab({ campaign }: { campaign: Campaign }) {
  return (
    <div className="space-y-4">
      <Suspense fallback={<div className="h-24 animate-pulse rounded-lg border bg-muted/40" />}>
        <StatsBar campaignId={campaign.id} />
      </Suspense>

      <div className="grid gap-4 sm:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Campaign settings</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 text-sm">
            {(
              [
                ["Type", campaign.campaign_type],
                ["Status", campaign.status],
                ["Max daily attempts", campaign.max_daily_attempts],
                ["ACW timeout", `${campaign.acw_timeout_seconds}s`],
                ["AMD", campaign.amd_enabled ? "Enabled" : "Disabled"],
                [
                  "Call window",
                  campaign.calling_hours_start
                    ? `${campaign.calling_hours_start.slice(0, 5)}–${campaign.calling_hours_end?.slice(0, 5)}`
                    : "No restriction",
                ],
                ["Timezone", campaign.campaign_timezone ?? "UTC"],
              ] as [string, string | number][]
            ).map(([label, value]) => (
              <div key={label} className="flex justify-between">
                <span className="text-muted-foreground">{label}</span>
                <span className="font-medium">{String(value)}</span>
              </div>
            ))}
          </CardContent>
        </Card>

        {campaign.campaign_type === "voice" && (
          <Card>
            <CardHeader>
              <CardTitle>Quick actions</CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              <Link href={`/campaigns/${campaign.id}/dialler`} className="block">
                <Button className="w-full" disabled={campaign.status !== "active"}>
                  <Phone className="h-4 w-4" />
                  {campaign.status === "active" ? "Open agent dialler" : "Campaign not active"}
                </Button>
              </Link>
              <Link href="/dialler/dashboard" className="block">
                <Button variant="outline" className="w-full">
                  Supervisor dashboard
                </Button>
              </Link>
            </CardContent>
          </Card>
        )}
      </div>
    </div>
  );
}
