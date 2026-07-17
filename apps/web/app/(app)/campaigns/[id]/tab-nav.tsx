"use client";

import { useState, useTransition } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Loader2 } from "lucide-react";

type Tab = "overview" | "analytics" | "contacts" | "upload" | "dnc";

const TABS: { key: Tab; label: string; manage?: boolean }[] = [
  { key: "overview", label: "Overview" },
  { key: "analytics", label: "Analytics", manage: true },
  { key: "contacts", label: "Contacts", manage: true },
  { key: "upload", label: "Upload CSV", manage: true },
  { key: "dnc", label: "DNC list", manage: true },
];

export function TabNav({
  campaignId,
  canManage = true,
}: {
  campaignId: string;
  canManage?: boolean;
}) {
  const tabs = canManage ? TABS : TABS.filter((t) => !t.manage);
  const router = useRouter();
  const searchParams = useSearchParams();
  const activeTab = (searchParams.get("tab") ?? "overview") as Tab;
  const [isPending, startTransition] = useTransition();
  const [pendingTab, setPendingTab] = useState<Tab | null>(null);

  const navigate = (tab: Tab) => {
    if (tab === activeTab) return;
    setPendingTab(tab);
    startTransition(() => {
      router.push(`/campaigns/${campaignId}?tab=${tab}`);
    });
  };

  return (
    <div className="border-b">
      <div className="flex gap-0">
        {tabs.map(({ key, label }) => (
          <button
            key={key}
            onClick={() => navigate(key)}
            disabled={isPending}
            className={`flex items-center gap-1.5 border-b-2 -mb-px px-4 py-2 text-sm font-medium transition-colors ${
              activeTab === key
                ? "border-primary text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground"
            }`}
          >
            {isPending && pendingTab === key && (
              <Loader2 className="h-3 w-3 animate-spin" />
            )}
            {label}
          </button>
        ))}
      </div>
    </div>
  );
}
