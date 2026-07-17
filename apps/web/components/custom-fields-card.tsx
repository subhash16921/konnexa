"use client";

import { useEffect, useState } from "react";
import { Loader2, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { ConfirmModal } from "@/components/confirm-modal";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";

interface FieldDef {
  id: string;
  key: string;
  label: string;
  field_type: string;
  options: string[] | null;
  required: boolean;
  sort_order: number;
}

const TYPES = ["text", "number", "date", "select", "boolean"];

/** Admin-defined custom fields on contacts (owner/admin). */
export function CustomFieldsCard() {
  const [fields, setFields] = useState<FieldDef[]>([]);
  const [label, setLabel] = useState("");
  const [type, setType] = useState("text");
  const [options, setOptions] = useState("");
  const [required, setRequired] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<FieldDef | null>(null);

  async function load() {
    const res = await fetch("/api/custom-fields");
    if (res.ok) setFields(await res.json());
  }
  useEffect(() => {
    load();
  }, []);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      const res = await fetch("/api/custom-fields", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          label: label.trim(),
          field_type: type,
          options:
            type === "select"
              ? options.split(",").map((o) => o.trim()).filter(Boolean)
              : null,
          required,
        }),
      });
      if (res.status === 201) {
        setLabel("");
        setOptions("");
        setRequired(false);
        setType("text");
        await load();
        toast.success("Field added");
      } else {
        const d = await res.json().catch(() => null);
        toast.error(d?.detail ?? "Could not add field");
      }
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!deleteTarget) return;
    const res = await fetch(`/api/custom-fields/${deleteTarget.id}`, { method: "DELETE" });
    if (res.status === 204) {
      await load();
      toast.success("Field removed");
    }
    setDeleteTarget(null);
  }

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <Plus className="h-4 w-4 text-primary" />
          <CardTitle>Custom contact fields</CardTitle>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-muted-foreground">
          Add typed fields that appear on every contact (e.g. Account tier, Renewal date). Agents
          fill them in on the contact page; they show up in exports and the API.
        </p>

        {fields.length > 0 && (
          <div className="divide-y rounded-md border text-sm">
            {fields.map((f) => (
              <div key={f.id} className="flex items-center justify-between gap-2 px-3 py-2">
                <div>
                  <span className="font-medium">{f.label}</span>{" "}
                  <span className="text-xs text-muted-foreground">
                    {f.field_type}
                    {f.field_type === "select" && f.options ? ` (${f.options.join(", ")})` : ""}
                    {f.required ? " · required" : ""}
                  </span>
                </div>
                <button
                  onClick={() => setDeleteTarget(f)}
                  className="text-muted-foreground transition-colors hover:text-rose-600"
                  aria-label="Remove field"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            ))}
          </div>
        )}

        <form onSubmit={add} className="space-y-3 border-t pt-4">
          <div className="grid gap-3 sm:grid-cols-2">
            <Input
              placeholder="Field name (e.g. Account tier)"
              value={label}
              onChange={(e) => setLabel(e.target.value)}
              required
            />
            <select
              className="rounded-md border border-input bg-background px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
              value={type}
              onChange={(e) => setType(e.target.value)}
            >
              {TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </div>
          {type === "select" && (
            <Input
              placeholder="Options, comma-separated (e.g. gold, silver, bronze)"
              value={options}
              onChange={(e) => setOptions(e.target.value)}
            />
          )}
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={required}
              onChange={(e) => setRequired(e.target.checked)}
            />
            Required
          </label>
          <Button type="submit" size="sm" disabled={saving || !label.trim()}>
            {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : "Add field"}
          </Button>
        </form>
      </CardContent>

      <ConfirmModal
        open={!!deleteTarget}
        heading={`Remove "${deleteTarget?.label}"?`}
        body="The field stops showing on contacts. Values already entered stay stored but hidden."
        confirmLabel="Remove"
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => void remove()}
      />
    </Card>
  );
}
