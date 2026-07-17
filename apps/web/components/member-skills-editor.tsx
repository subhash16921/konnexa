"use client";

import { useEffect, useState } from "react";
import { Loader2, X } from "lucide-react";
import { toast } from "sonner";

/** Inline skill-tag editor for one member (owner/admin/supervisor).
 * Skills drive inbound call routing — see numbers "required skill". */
export function MemberSkillsEditor({ memberId }: { memberId: string }) {
  const [skills, setSkills] = useState<string[]>([]);
  const [input, setInput] = useState("");
  const [loaded, setLoaded] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    fetch(`/api/members/${memberId}/skills`)
      .then((r) => (r.ok ? r.json() : []))
      .then((s: string[]) => {
        setSkills(s);
        setLoaded(true);
      })
      .catch(() => setLoaded(true));
  }, [memberId]);

  async function persist(next: string[]) {
    setSaving(true);
    try {
      const res = await fetch(`/api/members/${memberId}/skills`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ skills: next }),
      });
      if (res.ok) {
        setSkills(await res.json());
      } else {
        const d = await res.json().catch(() => null);
        toast.error(d?.detail ?? "Could not save skills");
      }
    } finally {
      setSaving(false);
    }
  }

  function add() {
    const s = input.trim().toLowerCase();
    if (!s || skills.includes(s)) {
      setInput("");
      return;
    }
    const next = [...skills, s];
    setInput("");
    void persist(next);
  }

  if (!loaded) return null;

  return (
    <div className="flex flex-wrap items-center gap-1.5 pl-7 text-xs">
      <span className="text-muted-foreground">Skills:</span>
      {skills.map((s) => (
        <span
          key={s}
          className="inline-flex items-center gap-1 rounded-full bg-muted px-2 py-0.5 font-medium"
        >
          {s}
          <button
            onClick={() => void persist(skills.filter((x) => x !== s))}
            aria-label={`Remove ${s}`}
            className="text-muted-foreground hover:text-rose-600"
          >
            <X className="h-3 w-3" />
          </button>
        </span>
      ))}
      {skills.length === 0 && <span className="text-muted-foreground/60">none</span>}
      <input
        value={input}
        onChange={(e) => setInput(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            add();
          }
        }}
        onBlur={add}
        placeholder="add skill…"
        className="w-24 rounded border border-input bg-background px-1.5 py-0.5 text-xs focus:outline-none focus:ring-1 focus:ring-ring"
      />
      {saving && <Loader2 className="h-3 w-3 animate-spin text-muted-foreground" />}
    </div>
  );
}
