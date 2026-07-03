import { getCampaignRecipients } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { RefreshButton } from "./refresh-button";
import { RecipientsTable } from "./recipients-table";

const STATUS_TONE: Record<string, "cyan" | "emerald" | "slate" | "rose" | "orange"> = {
  pending: "slate",
  dialling: "cyan",
  answered: "emerald",
  no_answer: "slate",
  busy: "orange",
  failed: "rose",
  exhausted: "rose",
  dnc_skipped: "rose",
};

export async function RecipientsSection({ campaignId }: { campaignId: string }) {
  const recipients = await getCampaignRecipients(campaignId);

  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between">
        <CardTitle>Contact list ({recipients.length})</CardTitle>
        <RefreshButton />
      </CardHeader>
      <CardContent>
        <RecipientsTable recipients={recipients} />
      </CardContent>
    </Card>
  );
}

export function RecipientsSkeleton() {
  return (
    <div className="rounded-lg border">
      <div className="flex items-center justify-between border-b p-4">
        <div className="h-5 w-36 animate-pulse rounded bg-muted" />
        <div className="h-8 w-20 animate-pulse rounded bg-muted" />
      </div>
      <div className="space-y-3 p-4">
        {[1, 2, 3, 4, 5].map((i) => (
          <div key={i} className="h-10 animate-pulse rounded bg-muted/40" />
        ))}
      </div>
    </div>
  );
}
