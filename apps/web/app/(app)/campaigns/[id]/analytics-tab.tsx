import { MessageSquareText, PhoneCall } from "lucide-react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getCampaignAnalytics } from "@/lib/api";

function pct(v: number | null): string {
  return v === null ? "—" : `${Math.round(v * 100)}%`;
}

function Stat({ label, value, sub }: { label: string; value: string | number; sub?: string }) {
  return (
    <div className="rounded-lg border p-4">
      <p className="text-xs uppercase text-muted-foreground">{label}</p>
      <p className="mt-1 text-2xl font-semibold">{value}</p>
      {sub && <p className="mt-0.5 text-xs text-muted-foreground">{sub}</p>}
    </div>
  );
}

/** Per-campaign outcome analytics (supervisor+). Server component. */
export async function AnalyticsTab({ campaignId }: { campaignId: string }) {
  const a = await getCampaignAnalytics(campaignId).catch(() => null);
  if (!a) {
    return (
      <div className="py-16 text-center text-sm text-muted-foreground">
        Analytics aren&rsquo;t available for this campaign yet.
      </div>
    );
  }

  const isVoice = a.calls_attempted > 0;

  return (
    <div className="space-y-6">
      <section>
        <div className="mb-3 flex items-center gap-2">
          <MessageSquareText className="h-4 w-4 text-primary" />
          <h3 className="text-sm font-medium">Delivery funnel</h3>
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Stat label="Recipients" value={a.total_recipients} />
          <Stat
            label="Sent"
            value={a.sent + a.delivered}
            sub={`${a.delivered} delivered · ${a.sent} sent`}
          />
          <Stat label="Failed" value={a.failed} sub={a.exhausted ? `${a.exhausted} exhausted` : undefined} />
          <Stat
            label="Replies"
            value={a.replies}
            sub={`${pct(a.reply_rate)} reply rate`}
          />
        </div>
        <p className="mt-2 text-xs text-muted-foreground">
          Reply rate = distinct contacts who sent any inbound message after the campaign went out,
          over those reached (sent + delivered).
        </p>
      </section>

      {isVoice && (
        <section>
          <div className="mb-3 flex items-center gap-2">
            <PhoneCall className="h-4 w-4 text-primary" />
            <h3 className="text-sm font-medium">Call outcomes</h3>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Attempted" value={a.calls_attempted} />
            <Stat
              label="Connected"
              value={a.calls_connected}
              sub={`${pct(a.connect_rate)} connect rate`}
            />
            <Stat
              label="Talk time"
              value={`${Math.round(a.total_talk_seconds / 60)}m`}
              sub={`${a.total_talk_seconds}s total`}
            />
          </div>
          {a.dispositions.length > 0 && (
            <Card className="mt-4">
              <CardHeader>
                <CardTitle className="text-sm">Dispositions</CardTitle>
              </CardHeader>
              <CardContent>
                <div className="divide-y text-sm">
                  {a.dispositions.map((d) => (
                    <div key={d.code} className="flex items-center justify-between py-1.5">
                      <span className="capitalize">{d.code.replace(/_/g, " ")}</span>
                      <span className="font-medium">{d.count}</span>
                    </div>
                  ))}
                </div>
              </CardContent>
            </Card>
          )}
        </section>
      )}
    </div>
  );
}
