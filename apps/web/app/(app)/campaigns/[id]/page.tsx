import { Suspense } from "react";
import { cookies } from "next/headers";
import { getCampaign } from "@/lib/api";
import { CampaignHeader } from "./campaign-header";
import { TabNav } from "./tab-nav";
import { OverviewTab } from "./overview-tab";
import { RecipientsSection, RecipientsSkeleton } from "./recipients-section";
import { UploadTab } from "./upload-tab";
import { AddAudienceForm } from "./add-audience-form";
import { DNCSection, DNCSkeleton } from "./dnc-section";

function decodeJwt(token: string): { org_id?: string; sub?: string } | null {
  try {
    return JSON.parse(Buffer.from(token.split(".")[1], "base64url").toString());
  } catch {
    return null;
  }
}

export default async function CampaignDetailPage({
  params,
  searchParams,
}: {
  params: Promise<{ id: string }>;
  searchParams: Promise<{ tab?: string }>;
}) {
  const [{ id }, sp] = await Promise.all([params, searchParams]);
  const tab = sp.tab ?? "overview";

  const cookieStore = await cookies();
  const token = cookieStore.get("token")?.value ?? "";
  const orgId = decodeJwt(token)?.org_id ?? "";

  const campaign = await getCampaign(id).catch(() => null);

  if (!campaign) {
    return (
      <div className="py-20 text-center text-sm text-muted-foreground">Campaign not found.</div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Renders immediately — no data dependency */}
      <CampaignHeader campaign={campaign} />

      {/* Tab bar — client component, URL-driven, useTransition for smooth switching */}
      <TabNav campaignId={id} />

      {/* Each tab streams independently; stale tab content stays visible during transition */}
      {tab === "overview" && <OverviewTab campaign={campaign} />}

      {tab === "contacts" && (
        <>
          <AddAudienceForm campaignId={id} />
          <Suspense fallback={<RecipientsSkeleton />}>
            <RecipientsSection campaignId={id} />
          </Suspense>
        </>
      )}

      {tab === "upload" && <UploadTab campaignId={id} />}

      {tab === "dnc" && (
        <Suspense fallback={<DNCSkeleton />}>
          <DNCSection orgId={orgId} />
        </Suspense>
      )}
    </div>
  );
}
