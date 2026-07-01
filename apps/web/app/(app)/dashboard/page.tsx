import { Suspense } from "react";

import { RefreshButton } from "@/app/(app)/campaigns/[id]/refresh-button";
import { AutoRefresh } from "./auto-refresh";
import { DashboardSections, DashboardSectionsSkeleton } from "./dashboard-sections";

export default function DashboardPage() {
  return (
    <>
      <div className="mb-5 flex items-center justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-normal">Dashboard</h1>
          <p className="mt-1 max-w-3xl text-sm text-muted-foreground">
            Live view of open conversations, task load, calls, and messages across your organisation.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <RefreshButton />
        </div>
      </div>
      <AutoRefresh />
      <Suspense fallback={<DashboardSectionsSkeleton />}>
        <DashboardSections />
      </Suspense>
    </>
  );
}
