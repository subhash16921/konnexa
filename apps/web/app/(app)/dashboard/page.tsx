import { Suspense } from "react";
import { Plus } from "lucide-react";

import { PageHeader } from "@/components/page-header";
import { DashboardSections, DashboardSectionsSkeleton } from "./dashboard-sections";

export default function DashboardPage() {
  return (
    <>
      <PageHeader
        title="Dashboard"
        description="Clinic communication, task load, appointment movement, and recall pressure across the active organization."
        action={{ label: "New task", icon: Plus }}
      />
      <Suspense fallback={<DashboardSectionsSkeleton />}>
        <DashboardSections />
      </Suspense>
    </>
  );
}
