import { Suspense } from "react";
import { cookies } from "next/headers";
import { getCampaign, getMe } from "@/lib/api";
import { CampaignHeader } from "./campaign-header";
import { TabNav } from "./tab-nav";
import { OverviewTab } from "./overview-tab";
import { AnalyticsTab } from "./analytics-tab";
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

  const [campaign, me] = await Promise.all([getCampaign(id).catch(() => null), getMe()]);
  // Campaign management (audience, upload, DNC, pause/resume) is supervisor+;
  // agents reach the run-the-queue surfaces via the dialler, not here. The
  // nav already hides Campaigns below supervisor — this is defence-in-depth
  // plus honest UI for anyone landing via a direct link.
  const canManage = ["owner", "admin", "supervisor"].includes(me?.role ?? "");
  const effectiveTab = canManage ? tab : "overview";

  if (!campaign) {
    return (
      <div className="py-20 text-center text-sm text-muted-foreground">Campaign not found.</div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Renders immediately — no data dependency */}
      <CampaignHeader campaign={campaign} canManage={canManage} />

      {/* Tab bar — client component, URL-driven, useTransition for smooth switching */}
      <TabNav campaignId={id} canManage={canManage} />

      {/* Each tab streams independently; stale tab content stays visible during transition */}
      {effectiveTab === "overview" && <OverviewTab campaign={campaign} />}

      {effectiveTab === "analytics" && (
        <Suspense fallback={<div className="py-16 text-center text-sm text-muted-foreground">Loading analytics…</div>}>
          <AnalyticsTab campaignId={id} />
        </Suspense>
      )}

      {effectiveTab === "contacts" && (
        <>
          <AddAudienceForm campaignId={id} />
          <Suspense fallback={<RecipientsSkeleton />}>
            <RecipientsSection campaignId={id} />
          </Suspense>
        </>
      )}

      {effectiveTab === "upload" && <UploadTab campaignId={id} />}

      {effectiveTab === "dnc" && (
        <Suspense fallback={<DNCSkeleton />}>
          <DNCSection orgId={orgId} />
        </Suspense>
      )}
    </div>
  );
}
