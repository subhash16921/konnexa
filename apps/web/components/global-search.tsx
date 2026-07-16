"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { MessageSquareText, Phone, Search, User } from "lucide-react";

import { Input } from "@/components/ui/input";

type Results = {
  contacts: { id: string; display_name: string; lifecycle_stage: string; channel_value: string | null }[];
  conversations: { id: string; contact_id: string; contact_display_name: string; channel_type: string; status: string }[];
  calls: { id: string; direction: string; status: string; other_party: string | null; contact_name: string | null; started_at: string | null }[];
};

const EMPTY: Results = { contacts: [], conversations: [], calls: [] };

// The top-bar search, for real: debounced type-ahead over contacts,
// conversations, and calls; click (or Enter for the top hit) navigates.
export function GlobalSearch() {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [results, setResults] = useState<Results>(EMPTY);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const boxRef = useRef<HTMLDivElement>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    const term = q.trim();
    if (term.length < 2) {
      setResults(EMPTY);
      setOpen(false);
      return;
    }
    debounceRef.current = setTimeout(async () => {
      setLoading(true);
      try {
        const res = await fetch(`/api/search?q=${encodeURIComponent(term)}`);
        if (res.ok) {
          setResults(await res.json());
          setOpen(true);
        }
      } finally {
        setLoading(false);
      }
    }, 250);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [q]);

  useEffect(() => {
    function onDown(e: MouseEvent) {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, []);

  function go(href: string) {
    setOpen(false);
    setQ("");
    router.push(href);
  }

  const total =
    results.contacts.length + results.conversations.length + results.calls.length;

  return (
    <div ref={boxRef} className="relative min-w-0 flex-1">
      <div className="flex items-center gap-2">
        <Search className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden="true" />
        <Input
          className="max-w-xl border-0 bg-muted shadow-none"
          placeholder="Search contacts, conversations, calls"
          aria-label="Global search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onFocus={() => q.trim().length >= 2 && total > 0 && setOpen(true)}
          onKeyDown={(e) => {
            if (e.key === "Escape") setOpen(false);
            if (e.key === "Enter") {
              const c = results.contacts[0];
              const conv = results.conversations[0];
              if (c) go(`/contacts?select=${c.id}`);
              else if (conv) go(`/inbox?contact=${conv.contact_id}`);
            }
          }}
        />
      </div>
      {open && (
        <div className="absolute left-6 top-full z-50 mt-1 max-h-96 w-full max-w-xl overflow-y-auto rounded-lg border bg-background shadow-lg">
          {total === 0 && !loading && (
            <p className="px-4 py-3 text-sm text-muted-foreground">No matches for “{q.trim()}”</p>
          )}
          {results.contacts.length > 0 && (
            <div className="py-1">
              <p className="px-4 py-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">Contacts</p>
              {results.contacts.map((c) => (
                <button key={c.id} onClick={() => go(`/contacts?select=${c.id}`)} className="flex w-full items-center gap-2 px-4 py-2 text-left text-sm hover:bg-muted">
                  <User className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                  <span className="font-medium">{c.display_name}</span>
                  <span className="ml-auto truncate text-xs text-muted-foreground">{c.channel_value ?? c.lifecycle_stage}</span>
                </button>
              ))}
            </div>
          )}
          {results.conversations.length > 0 && (
            <div className="border-t py-1">
              <p className="px-4 py-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">Conversations</p>
              {results.conversations.map((c) => (
                <button key={c.id} onClick={() => go(`/inbox?contact=${c.contact_id}`)} className="flex w-full items-center gap-2 px-4 py-2 text-left text-sm hover:bg-muted">
                  <MessageSquareText className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                  <span className="font-medium">{c.contact_display_name}</span>
                  <span className="ml-auto text-xs text-muted-foreground">{c.channel_type} · {c.status}</span>
                </button>
              ))}
            </div>
          )}
          {results.calls.length > 0 && (
            <div className="border-t py-1">
              <p className="px-4 py-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">Calls</p>
              {results.calls.map((c) => (
                <button key={c.id} onClick={() => go("/calls")} className="flex w-full items-center gap-2 px-4 py-2 text-left text-sm hover:bg-muted">
                  <Phone className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                  <span className="font-medium">{c.contact_name ?? c.other_party ?? "Unknown"}</span>
                  <span className="ml-auto text-xs text-muted-foreground">{c.direction} · {c.status}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
