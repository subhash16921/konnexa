import Link from "next/link";
import { ArrowLeft, Phone } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import type { Campaign } from "@/lib/api";
import { PauseResumeButton } from "./pause-resume-button";
import { SendFromSelect } from "./send-from-select";

const STATUS_TONE: Record<string, "cyan" | "emerald" | "slate" | "rose" | "orange"> = {
  active: "cyan",
  running: "cyan",
  completed: "emerald",
  draft: "slate",
  paused: "orange",
  cancelled: "rose",
};

export function CampaignHeader({
  campaign,
  canManage = true,
}: {
  campaign: Campaign;
  canManage?: boolean;
}) {
  return (
    <div>
      <Link
        href="/campaigns"
        className="mb-2 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="h-3 w-3" /> All campaigns
      </Link>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-semibold">{campaign.name}</h1>
            <Badge tone={STATUS_TONE[campaign.status] ?? "slate"}>{campaign.status}</Badge>
          </div>
          <p className="mt-1 text-sm text-muted-foreground capitalize">
            {campaign.campaign_type} campaign
            {campaign.calling_hours_start
              ? ` · ${campaign.calling_hours_start.slice(0, 5)}–${campaign.calling_hours_end?.slice(0, 5)}`
              : ""}
            {campaign.campaign_timezone ? ` ${campaign.campaign_timezone}` : ""}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {canManage && (
            <>
              <SendFromSelect
                campaignId={campaign.id}
                campaignType={campaign.campaign_type}
                status={campaign.status}
                value={campaign.channel_account_id}
              />
              <PauseResumeButton campaignId={campaign.id} status={campaign.status} />
            </>
          )}
          {campaign.campaign_type === "voice" && campaign.status === "active" && (
            <Link href={`/campaigns/${campaign.id}/dialler`}>
              <Button>
                <Phone className="h-4 w-4" />
                Start dialling
              </Button>
            </Link>
          )}
        </div>
      </div>
    </div>
  );
}
