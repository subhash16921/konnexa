"use client";

import { useEffect, useState } from "react";
import { Users } from "lucide-react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useOrg } from "@/components/org-context";

type TagRow = { id: string; name: string };

// Segments v1: enrol contacts into the campaign by stage/source/tag filter.
// Preview shows the match count before anything is enrolled.
export function AddAudienceForm({ campaignId }: { campaignId: string }) {
  const router = useRouter();
  const { lifecycleStages } = useOrg();
  const [stage, setStage] = useState("");
  const [source, setSource] = useState("");
  const [tagId, setTagId] = useState("");
  const [tags, setTags] = useState<TagRow[]>([]);
  const [preview, setPreview] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    fetch("/api/tags")
      .then((r) => (r.ok ? r.json() : []))
      .then((rows) => setTags(Array.isArray(rows) ? rows : []))
      .catch(() => {});
  }, []);

  const hasFilter = Boolean(stage || source || tagId);

  function payload(previewOnly: boolean) {
    return {
      ...(stage ? { lifecycle_stage: stage } : {}),
      ...(source ? { source } : {}),
      ...(tagId ? { tag_ids: [tagId] } : {}),
      preview: previewOnly,
    };
  }

  async function call(previewOnly: boolean) {
    setBusy(true);
    try {
      const res = await fetch(`/api/campaigns/${campaignId}/audience`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload(previewOnly)),
      });
      const data = await res.json();
      if (!res.ok) throw new Error();
      if (previewOnly) {
        setPreview(data.matched);
      } else {
        toast.success(
          `${data.enrolled} contact${data.enrolled === 1 ? "" : "s"} enrolled` +
            (data.skipped_already_enrolled ? ` (${data.skipped_already_enrolled} already in)` : "") +
            (data.flagged_dnc ? ` · ${data.flagged_dnc} on DNC` : ""),
        );
        setPreview(null);
        router.refresh();
      }
    } catch {
      toast.error("Could not apply the audience filter");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="rounded-lg border bg-muted/30 p-4">
      <p className="mb-3 flex items-center gap-1.5 text-sm font-medium">
        <Users className="h-4 w-4" /> Add audience by filter
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <select
          value={stage}
          onChange={(e) => { setStage(e.target.value); setPreview(null); }}
          className="rounded-md border border-input bg-background px-2 py-1.5 text-sm"
          aria-label="Lifecycle stage"
        >
          <option value="">Any stage</option>
          {lifecycleStages.map((s) => (
            <option key={s} value={s}>
              {s.replaceAll("_", " ")}
            </option>
          ))}
        </select>
        <Input
          placeholder="Source (e.g. ctwa)"
          value={source}
          onChange={(e) => { setSource(e.target.value); setPreview(null); }}
          className="h-9 w-40 text-sm"
          aria-label="Contact source"
        />
        {tags.length > 0 && (
          <select
            value={tagId}
            onChange={(e) => { setTagId(e.target.value); setPreview(null); }}
            className="rounded-md border border-input bg-background px-2 py-1.5 text-sm"
            aria-label="Tag"
          >
            <option value="">Any tag</option>
            {tags.map((t) => (
              <option key={t.id} value={t.id}>{t.name}</option>
            ))}
          </select>
        )}
        <Button size="sm" variant="outline" disabled={!hasFilter || busy} onClick={() => void call(true)}>
          Preview
        </Button>
        {preview !== null && (
          <span className="text-sm text-muted-foreground">{preview} matching</span>
        )}
        <Button size="sm" disabled={!hasFilter || busy} onClick={() => void call(false)}>
          {busy ? "Working…" : "Enrol matching contacts"}
        </Button>
      </div>
    </div>
  );
}
