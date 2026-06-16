import { getCampaign, getCampaignRecipients } from "@/lib/api";
import { cookies } from "next/headers";
import { CampaignDetail } from "./campaign-detail";

function decodeJwt(token: string): { org_id?: string; sub?: string } | null {
  try {
    return JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString());
  } catch {
    return null;
  }
}

export default async function CampaignDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value ?? "";
  const jwt = decodeJwt(token);
  const orgId = jwt?.org_id ?? "";

  const [campaign, recipients] = await Promise.all([
    getCampaign(id).catch(() => null),
    getCampaignRecipients(id).catch(() => []),
  ]);

  if (!campaign) {
    return (
      <div className="py-20 text-center text-sm text-muted-foreground">
        Campaign not found.
      </div>
    );
  }

  return <CampaignDetail campaign={campaign} recipients={recipients} orgId={orgId} />;
}
