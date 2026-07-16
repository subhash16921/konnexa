"use client";

import { useState } from "react";
import { Pause, Play, Rocket } from "lucide-react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";

// Drives PATCH /campaigns/{id}/status — the transition endpoint with the
// entitlement + DLT gates and the dispatch hook. (The generic campaign PATCH
// silently drops `status`, which made the old Pause button a no-op.)
export function PauseResumeButton({
  campaignId,
  status,
}: {
  campaignId: string;
  status: string;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);

  const isDraft = status === "draft" || status === "scheduled";
  const isActive = status === "active" || status === "running";
  const isPaused = status === "paused";
  if (!isDraft && !isActive && !isPaused) return null;

  async function transition(next: "active" | "paused") {
    setBusy(true);
    try {
      const res = await fetch(`/api/campaigns/${campaignId}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: next }),
      });
      if (!res.ok) {
        const detail = (await res.json().catch(() => ({})))?.detail ?? "";
        if (String(detail).includes("dlt_template_unregistered")) {
          toast.error("SMS campaigns need a DLT-registered template before launch");
        } else if (String(detail).includes("entitlement_missing")) {
          toast.error("This channel isn't part of your subscription — contact Konnexa");
        } else {
          toast.error("Failed to update campaign status");
        }
        return;
      }
      toast.success(
        next === "paused"
          ? "Campaign paused"
          : isDraft
            ? "Campaign launched — messages are on their way"
            : "Campaign resumed",
      );
      router.refresh();
    } catch {
      toast.error("Could not reach server");
    } finally {
      setBusy(false);
    }
  }

  if (isDraft) {
    return (
      <Button onClick={() => void transition("active")} disabled={busy}>
        <Rocket className="h-4 w-4" />
        {busy ? "Launching…" : "Launch"}
      </Button>
    );
  }

  return (
    <Button
      variant="outline"
      onClick={() => void transition(isActive ? "paused" : "active")}
      disabled={busy}
    >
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
