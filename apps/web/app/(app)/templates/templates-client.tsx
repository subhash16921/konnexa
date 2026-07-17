"use client";

import { useState } from "react";
import { CopyPlus, Eye, FileText, Pencil, RefreshCw, Trash2, X } from "lucide-react";
import { toast } from "sonner";

import { ConfirmModal } from "@/components/confirm-modal";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useKeyboard } from "@/hooks/use-keyboard";
import type { Template } from "@/lib/api";

// ── helpers ────────────────────────────────────────────────────────────────

const LANGUAGES = ["en", "hi", "es", "fr", "pt", "ar", "id", "ms"];
// "canned" = internal quick reply — insertable in the inbox composer on any
// channel; never submitted to a provider for approval.
const KINDS = ["whatsapp", "sms", "canned"];

function approvalTone(status: string): "emerald" | "rose" | "orange" {
  if (status === "approved") return "emerald";
  if (status === "rejected") return "rose";
  return "orange";
}

function parseVariables(raw: string): Record<string, unknown> | null {
  if (!raw.trim()) return {};
  try {
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

// Highlight {{variable}} patterns in template body
function renderPreview(body: string): React.ReactNode {
  const parts = body.split(/({{[^}]+}})/g);
  return parts.map((part, i) =>
    /^{{[^}]+}}$/.test(part) ? (
      <span key={i} className="rounded bg-cyan-100 px-1 font-mono text-xs text-cyan-700 dark:bg-cyan-950 dark:text-cyan-300">
        {part}
      </span>
    ) : (
      <span key={i}>{part}</span>
    ),
  );
}

// ── template modal (create + edit) ────────────────────────────────────────

function TemplateModal({
  template,
  onClose,
  onSaved,
  onCreated,
}: {
  template?: Template;
  onClose: () => void;
  onSaved?: (t: Template) => void;
  onCreated?: (t: Template) => void;
}) {
  const isEdit = !!template;
  const [name, setName] = useState(template?.name ?? "");
  const [body, setBody] = useState(template?.body ?? "");
  const [language, setLanguage] = useState(template?.language ?? "en");
  const [kind, setKind] = useState(template?.kind ?? "whatsapp");
  const [providerName, setProviderName] = useState(template?.provider_template_name ?? "");
  const [dltTemplateId, setDltTemplateId] = useState(template?.dlt_template_id ?? "");
  const [dltHeader, setDltHeader] = useState(template?.dlt_header ?? "");
  const [variablesRaw, setVariablesRaw] = useState(
    template?.variables ? JSON.stringify(template.variables, null, 2) : "",
  );
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) { setError("Name is required"); return; }
    if (!body.trim()) { setError("Body is required"); return; }
    const variables = parseVariables(variablesRaw);
    if (variables === null) { setError("Variables must be valid JSON"); return; }

    setSaving(true);
    setError("");
    try {
      const payload: Record<string, unknown> = {
        name: name.trim(),
        body: body.trim(),
        language,
        // Channel (kind) is fixed at creation — it's tied to DLT/approval and
        // the update endpoint ignores it, so don't pretend it's editable.
        ...(isEdit ? {} : { kind }),
        provider_template_name: providerName.trim() || null,
        dlt_template_id: dltTemplateId.trim() || null,
        dlt_header: dltHeader.trim() || null,
        variables,
      };
      const url = isEdit ? `/api/templates/${template!.id}` : "/api/templates";
      const method = isEdit ? "PATCH" : "POST";
      const res = await fetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail ?? `Error ${res.status}`);
      }
      const saved: Template = await res.json();
      if (isEdit) onSaved?.(saved);
      else onCreated?.(saved);
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  const sel =
    "w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-ring";
  const inp =
    "w-full rounded-md border border-input bg-background px-3 py-2 text-sm placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div className="w-full max-w-lg rounded-xl border bg-background p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-base font-semibold">{isEdit ? "Edit template" : "New template"}</h2>
          <button onClick={onClose} className="text-muted-foreground hover:text-foreground">
            <X className="h-4 w-4" />
          </button>
        </div>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1.5 block text-sm font-medium">Name</label>
            <input className={inp} value={name} onChange={(e) => setName(e.target.value)} placeholder="Follow-up reminder" autoFocus />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1.5 block text-sm font-medium">Channel</label>
              <select
                className={sel}
                value={kind}
                onChange={(e) => setKind(e.target.value)}
                disabled={isEdit}
              >
                {KINDS.map((k) => <option key={k} value={k}>{k}</option>)}
              </select>
            </div>
            <div>
              <label className="mb-1.5 block text-sm font-medium">Language</label>
              <select className={sel} value={language} onChange={(e) => setLanguage(e.target.value)}>
                {LANGUAGES.map((l) => <option key={l} value={l}>{l}</option>)}
              </select>
            </div>
          </div>
          <div>
            <label className="mb-1.5 block text-sm font-medium">Body</label>
            <textarea
              className={`${inp} resize-none font-mono`}
              rows={4}
              value={body}
              onChange={(e) => setBody(e.target.value)}
              placeholder="Hi {{name}}, following up on our call — are you free on {{date}}?"
            />
            <p className="mt-1 text-xs text-muted-foreground">Use {"{{variable_name}}"} for placeholders.</p>
          </div>
          <div>
            <label className="mb-1.5 block text-sm font-medium">
              Provider template name <span className="font-normal text-muted-foreground">(optional)</span>
            </label>
            <input className={inp} value={providerName} onChange={(e) => setProviderName(e.target.value)} placeholder="follow_up_v2" />
            {kind === "sms" && (
              <div className="mt-3 grid grid-cols-2 gap-3">
                <div>
                  <label className="mb-1.5 block text-sm font-medium">DLT template ID</label>
                  <input
                    className={inp}
                    value={dltTemplateId}
                    onChange={(e) => setDltTemplateId(e.target.value)}
                    placeholder="1107..."
                    maxLength={40}
                  />
                  <p className="mt-1 text-xs text-muted-foreground">
                    Required to activate SMS campaigns using this template (India DLT).
                  </p>
                </div>
                <div>
                  <label className="mb-1.5 block text-sm font-medium">
                    DLT header <span className="font-normal text-muted-foreground">(optional)</span>
                  </label>
                  <input
                    className={inp}
                    value={dltHeader}
                    onChange={(e) => setDltHeader(e.target.value)}
                    placeholder="KNNEXA"
                    maxLength={40}
                  />
                </div>
              </div>
            )}
            {kind === "whatsapp" && (
              <p className="mt-1.5 rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-700 dark:bg-amber-950/30 dark:text-amber-400">
                WhatsApp templates require Twilio approval before sending. Submit your template name
                in the Twilio Console (Messaging → Content Templates); once it&rsquo;s approved there,
                you can start using it in campaigns.
              </p>
            )}
          </div>
          <div>
            <label className="mb-1.5 block text-sm font-medium">
              Variables <span className="font-normal text-muted-foreground">(JSON, optional)</span>
            </label>
            <textarea
              className={`${inp} resize-none font-mono text-xs`}
              rows={2}
              value={variablesRaw}
              onChange={(e) => setVariablesRaw(e.target.value)}
              placeholder={'{"name": "string", "date": "string"}'}
            />
          </div>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={onClose} disabled={saving}>Cancel</Button>
            <Button type="submit" disabled={saving}>
              {saving ? "Saving…" : isEdit ? "Save changes" : "Create template"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── preview modal ──────────────────────────────────────────────────────────

function PreviewModal({ template, onClose }: { template: Template; onClose: () => void }) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div className="w-full max-w-md rounded-xl border bg-background p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-base font-semibold">Preview — {template.name}</h2>
          <button onClick={onClose} className="text-muted-foreground hover:text-foreground">
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="flex gap-2 flex-wrap mb-4">
          <Badge tone="slate">{template.kind}</Badge>
          <Badge tone="slate">{template.language}</Badge>
          <Badge tone={approvalTone(template.status)}>{template.status}</Badge>
        </div>
        <div className="rounded-lg border bg-muted/30 p-4">
          <p className="whitespace-pre-wrap text-sm leading-6">
            {renderPreview(template.body)}
          </p>
        </div>
        {template.provider_template_name && (
          <p className="mt-3 text-xs text-muted-foreground">
            Provider name: <span className="font-mono">{template.provider_template_name}</span>
          </p>
        )}
        <div className="mt-4 flex justify-end">
          <Button variant="outline" onClick={onClose}>Close</Button>
        </div>
      </div>
    </div>
  );
}

// ── skeleton card ──────────────────────────────────────────────────────────

function SkeletonCard() {
  return (
    <Card>
      <CardHeader>
        <div className="h-5 w-40 animate-pulse rounded bg-muted" />
        <div className="h-5 w-16 animate-pulse rounded-full bg-muted" />
      </CardHeader>
      <CardContent>
        <div className="space-y-2">
          <div className="h-4 w-full animate-pulse rounded bg-muted" />
          <div className="h-4 w-4/5 animate-pulse rounded bg-muted" />
          <div className="h-4 w-3/5 animate-pulse rounded bg-muted" />
        </div>
        <div className="mt-4 h-9 w-full animate-pulse rounded-md bg-muted" />
      </CardContent>
    </Card>
  );
}

// ── main component ─────────────────────────────────────────────────────────

export function TemplatesClient({ initialTemplates }: { initialTemplates: Template[] }) {
  const [templates, setTemplates] = useState<Template[]>(initialTemplates);
  const [loadingTemplates, setLoadingTemplates] = useState(false);
  const [editTemplate, setEditTemplate] = useState<Template | null>(null);
  const [previewTemplate, setPreviewTemplate] = useState<Template | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Template | null>(null);
  const [newTemplateOpen, setNewTemplateOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const noModalOpen = !editTemplate && !newTemplateOpen && !deleteTarget && !previewTemplate;

  useKeyboard(
    {
      n: () => setNewTemplateOpen(true),
      N: () => setNewTemplateOpen(true),
      Escape: () => {
        setEditTemplate(null);
        setNewTemplateOpen(false);
        setDeleteTarget(null);
        setPreviewTemplate(null);
      },
    },
    noModalOpen,
  );

  function handleSaved(updated: Template) {
    setTemplates((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    toast.success("Template saved");
  }

  function handleCreated(created: Template) {
    setTemplates((prev) => [created, ...prev]);
    toast.success("Template created");
  }

  async function refreshTemplates() {
    setLoadingTemplates(true);
    try {
      const res = await fetch("/api/templates");
      if (res.ok) setTemplates(await res.json());
    } finally {
      setLoadingTemplates(false);
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const res = await fetch(`/api/templates/${deleteTarget.id}`, { method: "DELETE" });
      if (!res.ok) throw new Error();
      setTemplates((prev) => prev.filter((t) => t.id !== deleteTarget.id));
      toast.success("Template deleted");
    } catch {
      toast.error("Delete failed");
    } finally {
      setDeleting(false);
      setDeleteTarget(null);
    }
  }

  return (
    <>
      <PageHeader
        title="Templates"
        description="Reusable message content for reminders, follow-ups, and campaigns."
        action={{ label: "New template", icon: CopyPlus, onClick: () => setNewTemplateOpen(true) }}
      />

      {loadingTemplates ? (
        <div className="grid gap-4 lg:grid-cols-3">
          {Array.from({ length: 6 }).map((_, i) => <SkeletonCard key={i} />)}
        </div>
      ) : templates.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center gap-3 py-16 text-center">
            <FileText className="h-8 w-8 text-muted-foreground/40" />
            <p className="text-sm text-muted-foreground">No templates yet.</p>
            <Button size="sm" onClick={() => setNewTemplateOpen(true)}>
              <CopyPlus className="mr-1 h-4 w-4" /> New template
            </Button>
          </CardContent>
        </Card>
      ) : (
        <>
          <div className="mb-3 flex justify-end">
            <Button
              variant="ghost"
              size="sm"
              onClick={() => void refreshTemplates()}
              aria-label="Refresh templates"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Refresh
            </Button>
          </div>
          <div className="grid gap-4 lg:grid-cols-3">
            {templates.map((template) => (
            <Card key={template.id} className="flex flex-col">
              <CardHeader>
                <div className="flex min-w-0 items-start justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-2">
                    <FileText className="h-4 w-4 shrink-0 text-primary" />
                    <CardTitle className="truncate">{template.name}</CardTitle>
                  </div>
                  <Badge tone={template.status === "approved" ? "emerald" : "orange"}>
                    {template.status}
                  </Badge>
                </div>
                <div className="flex gap-1.5">
                  <Badge tone="slate">{template.kind}</Badge>
                  <Badge tone="slate">{template.language}</Badge>
                </div>
              </CardHeader>
              <CardContent className="flex flex-1 flex-col">
                <p className="flex-1 text-sm leading-6 text-muted-foreground line-clamp-3">
                  {template.body}
                </p>
                <div className="mt-4 flex gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    className="flex-1"
                    onClick={() => setPreviewTemplate(template)}
                  >
                    <Eye className="mr-1 h-3.5 w-3.5" /> Preview
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    className="flex-1"
                    onClick={() => setEditTemplate(template)}
                  >
                    <Pencil className="mr-1 h-3.5 w-3.5" /> Edit
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => setDeleteTarget(template)}
                    className="text-muted-foreground hover:text-red-600"
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              </CardContent>
            </Card>
            ))}
          </div>
        </>
      )}

      {(newTemplateOpen || editTemplate) && (
        <TemplateModal
          template={editTemplate ?? undefined}
          onClose={() => { setNewTemplateOpen(false); setEditTemplate(null); }}
          onSaved={handleSaved}
          onCreated={handleCreated}
        />
      )}

      {previewTemplate && (
        <PreviewModal template={previewTemplate} onClose={() => setPreviewTemplate(null)} />
      )}

      <ConfirmModal
        open={!!deleteTarget}
        heading="Delete template?"
        body={
          deleteTarget ? (
            <>
              <span className="font-medium text-foreground">&quot;{deleteTarget.name}&quot;</span> will be
              archived and hidden from the picker. A template in use by an active campaign
              can&rsquo;t be deleted &mdash; pause the campaign first.
            </>
          ) : null
        }
        onCancel={() => setDeleteTarget(null)}
        onConfirm={confirmDelete}
        busy={deleting}
      />
    </>
  );
}
