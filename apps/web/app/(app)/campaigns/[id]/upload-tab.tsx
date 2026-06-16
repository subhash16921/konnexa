"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Upload } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

export function UploadTab({ campaignId }: { campaignId: string }) {
  const router = useRouter();
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadResult, setUploadResult] = useState<Record<string, unknown> | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  async function handleUpload(e: React.FormEvent) {
    e.preventDefault();
    if (!uploadFile) return;
    setUploading(true);
    setUploadResult(null);
    setUploadError(null);

    const fd = new FormData();
    fd.append("file", uploadFile);

    try {
      const res = await fetch(`/api/campaigns/${campaignId}/contacts/upload`, {
        method: "POST",
        body: fd,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail ?? `Error ${res.status}`);
      setUploadResult(data);
      setUploadFile(null);
      if (fileRef.current) fileRef.current.value = "";
      toast.success(`Uploaded — ${data.added ?? 0} contacts added`);
      router.refresh();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Upload failed";
      setUploadError(msg);
      toast.error(msg);
    } finally {
      setUploading(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Upload contacts (CSV)</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-muted-foreground">
          CSV must include a phone column (accepts: <code>phone</code>, <code>mobile</code>,{" "}
          <code>telephone</code>). Optional: <code>name</code>, <code>email</code>. Duplicate phones
          and DNC numbers are automatically skipped.
        </p>

        <form onSubmit={handleUpload} className="space-y-3">
          <div
            className="flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed border-muted-foreground/30 bg-muted/20 p-8 text-center transition-colors hover:border-muted-foreground/50"
            onClick={() => fileRef.current?.click()}
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              const f = e.dataTransfer.files[0];
              if (f) setUploadFile(f);
            }}
          >
            <Upload className="mb-2 h-6 w-6 text-muted-foreground" />
            {uploadFile ? (
              <p className="text-sm font-medium">{uploadFile.name}</p>
            ) : (
              <>
                <p className="text-sm font-medium">Drag &amp; drop a CSV file here</p>
                <p className="text-xs text-muted-foreground">or click to browse</p>
              </>
            )}
            <input
              ref={fileRef}
              type="file"
              accept=".csv"
              className="hidden"
              onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)}
            />
          </div>

          {uploadError && <p className="text-sm text-rose-500">{uploadError}</p>}

          {uploadResult && (
            <div className="rounded-md bg-emerald-50 p-3 text-sm text-emerald-800 dark:bg-emerald-900/20 dark:text-emerald-300">
              <p className="font-medium">Upload complete</p>
              <ul className="mt-1 space-y-0.5 text-xs">
                {Object.entries(uploadResult).map(([k, v]) => (
                  <li key={k}>
                    {k.replace(/_/g, " ")}: {String(v)}
                  </li>
                ))}
              </ul>
            </div>
          )}

          <Button type="submit" disabled={!uploadFile || uploading}>
            <Upload className="h-4 w-4" />
            {uploading ? "Uploading…" : "Upload"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
