"use client";

import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

interface FieldDef {
  id: string;
  key: string;
  label: string;
  field_type: string;
  options: string[] | null;
  required: boolean;
}

/** Renders the org's admin-defined custom fields on a contact, editable inline.
 * Saves the whole set via PATCH /contacts/{id} {custom_fields}. */
export function ContactCustomFields({
  contactId,
  metadata,
  onSaved,
}: {
  contactId: string;
  metadata: Record<string, unknown> | null | undefined;
  onSaved?: (metadata: Record<string, unknown>) => void;
}) {
  const [defs, setDefs] = useState<FieldDef[]>([]);
  const [values, setValues] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    fetch("/api/custom-fields")
      .then((r) => (r.ok ? r.json() : []))
      .then((d: FieldDef[]) => {
        setDefs(d);
        const init: Record<string, string> = {};
        for (const f of d) {
          const v = metadata?.[f.key];
          init[f.key] = v === undefined || v === null ? "" : String(v);
        }
        setValues(init);
      })
      .catch(() => {});
    // metadata is a stable prop per contact selection
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [contactId]);

  if (defs.length === 0) return null;

  async function save() {
    setSaving(true);
    try {
      const custom_fields: Record<string, unknown> = {};
      for (const f of defs) {
        const raw = values[f.key] ?? "";
        if (f.field_type === "boolean") custom_fields[f.key] = raw === "true";
        else custom_fields[f.key] = raw;
      }
      const res = await fetch(`/api/contacts/${contactId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ custom_fields }),
      });
      if (res.ok) {
        const updated = await res.json();
        onSaved?.(updated.metadata ?? {});
        toast.success("Fields saved");
      } else {
        const d = await res.json().catch(() => null);
        toast.error(d?.detail ?? "Could not save fields");
      }
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-3">
      <p className="text-xs font-medium uppercase text-muted-foreground">Custom fields</p>
      {defs.map((f) => (
        <div key={f.id}>
          <label className="mb-1 block text-xs text-muted-foreground">
            {f.label}
            {f.required && <span className="text-rose-500"> *</span>}
          </label>
          {f.field_type === "select" ? (
            <select
              className="w-full rounded-md border border-input bg-background px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
              value={values[f.key] ?? ""}
              onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}
            >
              <option value="">—</option>
              {(f.options ?? []).map((o) => (
                <option key={o} value={o}>
                  {o}
                </option>
              ))}
            </select>
          ) : f.field_type === "boolean" ? (
            <select
              className="w-full rounded-md border border-input bg-background px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
              value={values[f.key] ?? "false"}
              onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}
            >
              <option value="false">No</option>
              <option value="true">Yes</option>
            </select>
          ) : (
            <Input
              type={f.field_type === "number" ? "number" : f.field_type === "date" ? "date" : "text"}
              value={values[f.key] ?? ""}
              onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}
            />
          )}
        </div>
      ))}
      <Button size="sm" variant="outline" onClick={save} disabled={saving}>
        {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : "Save custom fields"}
      </Button>
    </div>
  );
}
