import { getCampaignRecipients } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { RefreshButton } from "./refresh-button";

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
        {recipients.length === 0 ? (
          <p className="py-8 text-center text-sm text-muted-foreground">
            No contacts yet. Upload a CSV from the &ldquo;Upload CSV&rdquo; tab.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b text-left text-xs text-muted-foreground">
                  <th className="pb-2 pr-3 font-medium">Contact</th>
                  <th className="pb-2 pr-3 font-medium">Phone</th>
                  <th className="pb-2 pr-3 font-medium">Status</th>
                  <th className="pb-2 pr-3 font-medium">Attempts</th>
                  <th className="pb-2 font-medium">Disposition</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {recipients.map((r) => (
                  <tr key={r.id} className={r.is_dnc ? "opacity-50" : ""}>
                    <td className="py-2 pr-3 font-medium">
                      {r.display_name ?? "—"}
                      {r.is_dnc && (
                        <Badge tone="rose" className="ml-2 text-xs">
                          DNC
                        </Badge>
                      )}
                    </td>
                    <td className="py-2 pr-3 text-muted-foreground">{r.phone ?? "—"}</td>
                    <td className="py-2 pr-3">
                      <Badge tone={STATUS_TONE[r.status] ?? "slate"}>{r.status}</Badge>
                    </td>
                    <td className="py-2 pr-3 text-muted-foreground">{r.attempt_count}</td>
                    <td className="py-2">
                      {r.disposition_code ? (
                        <span className="font-mono text-xs">{r.disposition_code}</span>
                      ) : (
                        "—"
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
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
