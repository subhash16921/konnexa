import { Suspense } from "react";
import Link from "next/link";
import { Phone } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getCampaignStats } from "@/lib/api";
import type { Campaign } from "@/lib/api";

async function StatsBar({ campaignId }: { campaignId: string }) {
  const stats = await getCampaignStats(campaignId).catch(() => null);
  if (!stats) return null;
  if (stats.total === 0) {
    return (
      <p className="py-6 text-center text-sm text-muted-foreground">
        No recipients yet — upload contacts to see delivery stats.
      </p>
    );
  }

  const pct = (n: number) => (stats.total > 0 ? Math.round((n / stats.total) * 100) : 0);
  const connected = stats.connected;
  const deliveryRate =
    stats.dialled > 0 ? Math.round((connected / stats.dialled) * 100) : null;
  const dialledOnly = Math.max(0, stats.dialled - connected);

  const segments = [
    { pct: pct(connected), cls: "bg-emerald-500", label: "Connected", value: connected },
    { pct: pct(dialledOnly > 0 ? dialledOnly : 0), cls: "bg-cyan-400", label: "No answer", value: dialledOnly > 0 ? dialledOnly : 0 },
    { pct: pct(stats.exhausted), cls: "bg-rose-400", label: "Exhausted", value: stats.exhausted },
    { pct: pct(stats.dnc_skipped), cls: "bg-slate-300", label: "DNC", value: stats.dnc_skipped },
    { pct: pct(stats.pending), cls: "bg-muted", label: "Pending", value: stats.pending },
  ];

  return (
    <Card>
      <CardContent className="p-4">
        <div className="mb-4 grid grid-cols-3 gap-3 sm:grid-cols-6 text-center text-sm">
          {[
            { label: "Total", value: stats.total, cls: "text-foreground" },
            { label: "Connected", value: connected, cls: "text-emerald-600 font-semibold" },
            { label: "Dialled", value: stats.dialled, cls: "text-cyan-600" },
            { label: "Pending", value: stats.pending, cls: "text-muted-foreground" },
            { label: "Exhausted", value: stats.exhausted, cls: "text-rose-600" },
            { label: "DNC skipped", value: stats.dnc_skipped, cls: "text-slate-500" },
          ].map(({ label, value, cls }) => (
            <div key={label} className="rounded-lg border bg-background p-2">
              <p className={`text-xl font-bold ${cls}`}>{value}</p>
              <p className="text-xs text-muted-foreground">{label}</p>
            </div>
          ))}
        </div>

        {deliveryRate !== null && (
          <p className="mb-2 text-xs text-muted-foreground">
            Delivery rate:{" "}
            <span className="font-semibold text-emerald-600">{deliveryRate}%</span>
            {" "}({connected} connected of {stats.dialled} dialled)
          </p>
        )}

        <div className="flex h-3 w-full overflow-hidden rounded-full bg-muted">
          {segments.map((s) =>
            s.pct > 0 ? (
              <div
                key={s.label}
                title={`${s.label}: ${s.value} (${s.pct}%)`}
                className={`${s.cls} transition-all`}
                style={{ width: `${s.pct}%` }}
              />
            ) : null,
          )}
        </div>

        <div className="mt-2 flex flex-wrap gap-3 text-xs text-muted-foreground">
          {segments
            .filter((s) => s.value > 0)
            .map((s) => (
              <span key={s.label} className="flex items-center gap-1">
                <span className={`inline-block h-2 w-2 rounded-full ${s.cls}`} />
                {s.label} {pct(s.value)}%
              </span>
            ))}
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
