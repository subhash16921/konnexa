"use client";

import { useState } from "react";
import { Pause, Play } from "lucide-react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";

export function PauseResumeButton({
  campaignId,
  status,
}: {
  campaignId: string;
  status: string;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);

  const isActive = status === "active" || status === "running";
  const isPaused = status === "paused";
  if (!isActive && !isPaused) return null;

  async function toggle() {
    setBusy(true);
    try {
      const next = isActive ? "paused" : "active";
      const res = await fetch(`/api/campaigns/${campaignId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: next }),
      });
      if (!res.ok) throw new Error();
      toast.success(next === "paused" ? "Campaign paused" : "Campaign resumed");
      router.refresh();
    } catch {
      toast.error("Failed to update campaign status");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Button variant="outline" onClick={toggle} disabled={busy}>
      {isActive ? (
        <>
          <Pause className="h-4 w-4" />
          {busy ? "Pausing…" : "Pause"}
        </>
      ) : (
        <>
          <Play className="h-4 w-4" />
          {busy ? "Resuming…" : "Resume"}
        </>
      )}
    </Button>
  );
}
