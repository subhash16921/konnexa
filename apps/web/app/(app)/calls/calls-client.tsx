"use client";

import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Download,
  MessageSquare,
  Pencil,
  Phone,
  Play,
  PhoneIncoming,
  PhoneMissed,
  PhoneOutgoing,
  X,
} from "lucide-react";

import type { Call } from "@/lib/api";
import { toast } from "sonner";
import { useSoftphone } from "@/components/softphone-context";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

// ── constants ──────────────────────────────────────────────────────────────

const LIMIT = 50;

const STATUS_TONE: Record<string, "emerald" | "rose" | "orange" | "slate" | "cyan"> = {
  completed: "emerald",
  failed: "rose",
  "no-answer": "rose",
  missed: "rose",
  busy: "orange",
  initiated: "cyan",
  ringing: "rose",
  "in-progress": "cyan",
  canceled: "slate",
};

// Ringing in history = call ended without being answered = missed
function displayStatus(status: string): string {
  return status === "ringing" ? "missed" : status;
}

// ── helpers ────────────────────────────────────────────────────────────────

function encodeCursor(startedAt: string | null, id: string): string {
  return btoa(JSON.stringify([startedAt, id]))
    .replace(/\+/g, "-")
    .replace(/\//g, "_");
}

function formatDuration(seconds: number | null) {
  if (!seconds) return "—";
  const m = Math.floor(seconds / 60).toString().padStart(2, "0");
  const s = (seconds % 60).toString().padStart(2, "0");
  return `${m}:${s}`;
}

function formatTime(iso: string | null) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

function durationSeconds(call: Call): number {
  return call.duration_seconds ?? 0;
}

function startedAtMs(call: Call): number {
  return call.started_at ? new Date(call.started_at).getTime() : 0;
}

// ── components ─────────────────────────────────────────────────────────────

function DirectionIcon({ direction, status }: { direction: string; status: string }) {
  const missed = status === "no-answer" || status === "missed";
  if (missed) return <PhoneMissed className="h-4 w-4 text-rose-500" aria-label="Missed" />;
  if (direction === "inbound")
    return <PhoneIncoming className="h-4 w-4 text-emerald-500" aria-label="Inbound" />;
  return <PhoneOutgoing className="h-4 w-4 text-primary" aria-label="Outbound" />;
}

function SkeletonRows({ n }: { n: number }) {
  return (
    <>
      {Array.from({ length: n }).map((_, i) => (
        <tr key={i} className="border-b">
          <td className="px-4 py-3">
            <div className="h-4 w-20 animate-pulse rounded bg-muted" />
          </td>
          <td className="px-4 py-3">
            <div className="h-4 w-28 animate-pulse rounded bg-muted" />
          </td>
          <td className="px-4 py-3">
            <div className="h-4 w-28 animate-pulse rounded bg-muted" />
          </td>
          <td className="px-4 py-3">
            <div className="h-4 w-24 animate-pulse rounded bg-muted" />
          </td>
          <td className="px-4 py-3">
            <div className="h-4 w-12 animate-pulse rounded bg-muted" />
          </td>
          <td className="px-4 py-3">
            <div className="h-5 w-16 animate-pulse rounded-full bg-muted" />
          </td>
          <td className="px-4 py-3">
            <div className="h-4 w-20 animate-pulse rounded bg-muted" />
          </td>
          <td className="px-4 py-3" />
        </tr>
      ))}
    </>
  );
}

// ── filter bar ─────────────────────────────────────────────────────────────

type Filters = { direction: string; status: string; from_date: string; to_date: string };

function FilterBar({
  filters,
  onChange,
}: {
  filters: Filters;
  onChange: (f: Partial<Filters>) => void;
}) {
  const hasActive = filters.direction || filters.status || filters.from_date || filters.to_date;
  const dirTabs = [
    { value: "", label: "All" },
    { value: "inbound", label: "Inbound" },
    { value: "outbound", label: "Outbound" },
  ];
  const sel =
    "rounded-md border border-input bg-background px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring";
  const inp =
    "rounded-md border border-input bg-background px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring";

  return (
    <div className="flex flex-wrap items-center gap-2 border-b px-4 py-3">
      {/* Direction tabs */}
      <div className="flex overflow-hidden rounded-md border">
        {dirTabs.map((tab) => (
          <button
            key={tab.value}
            onClick={() => onChange({ direction: tab.value })}
            className={`px-3 py-1.5 text-xs font-medium transition-colors ${
              filters.direction === tab.value
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </div>

      {/* Status */}
      <select
        className={sel}
        value={filters.status}
        onChange={(e) => onChange({ status: e.target.value })}
      >
        <option value="">All statuses</option>
        <option value="completed">Completed</option>
        <option value="no-answer">No answer</option>
        <option value="busy">Busy</option>
        <option value="failed">Failed</option>
        <option value="in-progress">In progress</option>
      </select>

      {/* Date range */}
      <input
        type="date"
        className={inp}
        value={filters.from_date}
        onChange={(e) => onChange({ from_date: e.target.value })}
        aria-label="From date"
      />
      <span className="text-xs text-muted-foreground">to</span>
      <input
        type="date"
        className={inp}
        value={filters.to_date}
        onChange={(e) => onChange({ to_date: e.target.value })}
        aria-label="To date"
      />

      {hasActive && (
        <button
          onClick={() => onChange({ direction: "", status: "", from_date: "", to_date: "" })}
          className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
        >
          <X className="h-3 w-3" /> Clear
        </button>
      )}
    </div>
  );
}

// ── sort header ────────────────────────────────────────────────────────────

type SortField = "started_at" | "duration";
type SortDir = "asc" | "desc";

function SortTh({
  field,
  label,
  sort,
  onSort,
}: {
  field: SortField;
  label: string;
  sort: { field: SortField | null; dir: SortDir };
  onSort: (f: SortField) => void;
}) {
  const active = sort.field === field;
  return (
    <th
      className="cursor-pointer select-none px-4 py-3 font-medium"
      onClick={() => onSort(field)}
    >
      <span className="flex items-center gap-1">
        {label}
        {active ? (
          sort.dir === "asc" ? (
            <ChevronUp className="h-3 w-3" />
          ) : (
            <ChevronDown className="h-3 w-3" />
          )
        ) : (
          <ChevronDown className="h-3 w-3 opacity-30" />
        )}
      </span>
    </th>
  );
}

// ── inline notes editor ────────────────────────────────────────────────────

type AiNote = {
  status: string;
  summary: string | null;
  suggested_disposition: string | null;
  language: string | null;
};

function ExpandedCallRow({ call }: { call: Call }) {
  // Recording player + the call's AI note (outside the dialler's ACW popup,
  // this is the only surface where a softphone call's note is visible).
  const [note, setNote] = useState<AiNote | null>(null);
  useEffect(() => {
    let alive = true;
    fetch(`/api/calls/${call.id}/ai-notes`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (alive) setNote(d);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [call.id]);

  return (
    <div className="space-y-2">
      {call.recording_url && (
        <audio
          controls
          autoPlay
          preload="none"
          src={`/api/calls/${call.id}/recording`}
          className="h-9 w-full"
          aria-label="Call recording player"
        />
      )}
      {note?.status === "completed" && (
        <div className="rounded-md border bg-background px-3 py-2 text-sm">
          <p className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
            AI call note{note.language ? ` · ${note.language}` : ""}
          </p>
          <p className="leading-relaxed">{note.summary}</p>
          {note.suggested_disposition && (
            <p className="mt-1 text-xs text-muted-foreground">
              Suggested disposition: {note.suggested_disposition.replaceAll("_", " ")}
            </p>
          )}
        </div>
      )}
      {note && note.status !== "completed" && (
        <p className="text-xs text-muted-foreground">
          AI note: {note.status === "failed" ? "could not be generated" : "processing…"}
        </p>
      )}
    </div>
  );
}

function NotesCell({
  call,
  onSaved,
}: {
  call: Call;
  onSaved: (id: string, disposition: string | null, notes: string | null) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [disposition, setDisposition] = useState(call.disposition ?? "");
  const [notes, setNotes] = useState(call.notes ?? "");
  const [saving, setSaving] = useState(false);

  async function handleSave() {
    setSaving(true);
    try {
      const res = await fetch(`/api/voice/calls/${call.id}/disposition`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          disposition: disposition || null,
          notes: notes || null,
        }),
      });
      if (res.ok) {
        onSaved(call.id, disposition || null, notes || null);
        setEditing(false);
        toast.success("Disposition saved");
      } else {
        toast.error("Failed to save disposition");
      }
    } catch {
      toast.error("Could not reach server");
    } finally {
      setSaving(false);
    }
  }

  function handleCancel() {
    setDisposition(call.disposition ?? "");
    setNotes(call.notes ?? "");
    setEditing(false);
  }

  if (editing) {
    return (
      <div className="space-y-1.5 py-1" onClick={(e) => e.stopPropagation()}>
        <input
          className="w-full rounded border border-input bg-background px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-ring"
          placeholder="Disposition"
          value={disposition}
          onChange={(e) => setDisposition(e.target.value)}
          autoFocus
        />
        <textarea
          className="w-full resize-none rounded border border-input bg-background px-2 py-1 text-xs focus:outline-none focus:ring-1 focus:ring-ring"
          placeholder="Notes…"
          rows={2}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
        />
        <div className="flex gap-1">
          <button
            onClick={handleSave}
            disabled={saving}
            className="rounded bg-primary px-2 py-0.5 text-[11px] font-medium text-primary-foreground disabled:opacity-60"
          >
            {saving ? "…" : "Save"}
          </button>
          <button
            onClick={handleCancel}
            className="rounded px-2 py-0.5 text-[11px] text-muted-foreground hover:text-foreground"
          >
            Cancel
          </button>
        </div>
      </div>
    );
  }

  return (
    <div
      className="group flex cursor-pointer items-center gap-1"
      onClick={() => setEditing(true)}
      title="Click to edit"
    >
      {call.disposition ? (
        <>
          <span className="text-muted-foreground">{call.disposition}</span>
          {call.notes && (
            <MessageSquare className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
          )}
        </>
      ) : (
        <span className="text-muted-foreground/40">—</span>
      )}
      <Pencil className="h-3 w-3 shrink-0 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100" />
    </div>
  );
}

// ── csv export ─────────────────────────────────────────────────────────────

function exportCSV(calls: Call[]) {
  const headers = [
    "Direction",
    "From",
    "To",
    "Contact",
    "Started",
    "Duration (s)",
    "Status",
    "Disposition",
    "Notes",
  ];
  const rows = calls.map((c) => [
    c.direction,
    c.from_number ?? "",
    c.to_number ?? "",
    c.contact_name ?? "",
    c.started_at ?? "",
    c.duration_seconds ?? "",
    c.status,
    c.disposition ?? "",
    c.notes ?? "",
  ]);
  const csv = [headers, ...rows]
    .map((row) => row.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(","))
    .join("\n");
  const blob = new Blob([csv], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `calls-${new Date().toISOString().slice(0, 10)}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

// ── main component ─────────────────────────────────────────────────────────

export function CallsClient({
  initialCalls,
  initialHasMore,
}: {
  initialCalls: Call[];
  initialHasMore: boolean;
}) {
  const [calls, setCalls] = useState<Call[]>(initialCalls);
  const [playingId, setPlayingId] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadingFilter, setLoadingFilter] = useState(false);
  const [hasMore, setHasMore] = useState(initialHasMore);
  const [cursor, setCursor] = useState<string | null>(() => {
    if (initialCalls.length === 0) return null;
    const last = initialCalls[initialCalls.length - 1];
    return encodeCursor(last.started_at, last.id);
  });
  const [error, setError] = useState<string | null>(null);
  const [sseConnected, setSseConnected] = useState(true);
  const [filters, setFilters] = useState<Filters>({
    direction: "",
    status: "",
    from_date: "",
    to_date: "",
  });
  const [sort, setSort] = useState<{ field: SortField | null; dir: SortDir }>({
    field: null,
    dir: "desc",
  });
  const { setCollapsed, requestDial } = useSoftphone();
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const hasFilters = !!(
    filters.direction ||
    filters.status ||
    filters.from_date ||
    filters.to_date
  );

  // Sorted display list (client-side)
  const displayCalls = [...calls].sort((a, b) => {
    if (!sort.field) return 0;
    if (sort.field === "duration") {
      const diff = durationSeconds(a) - durationSeconds(b);
      return sort.dir === "asc" ? diff : -diff;
    }
    const diff = startedAtMs(a) - startedAtMs(b);
    return sort.dir === "asc" ? diff : -diff;
  });

  function handleSort(field: SortField) {
    setSort((prev) =>
      prev.field === field
        ? { field, dir: prev.dir === "asc" ? "desc" : "asc" }
        : { field, dir: "desc" },
    );
  }

  // Debounced filter fetch
  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(async () => {
      if (!hasFilters) {
        setCalls(initialCalls);
        setHasMore(initialHasMore);
        return;
      }
      setLoadingFilter(true);
      setError(null);
      try {
        const qs = new URLSearchParams({ limit: "200" });
        if (filters.direction) qs.set("direction", filters.direction);
        if (filters.status) qs.set("status", filters.status);
        if (filters.from_date) qs.set("from_date", new Date(filters.from_date).toISOString());
        if (filters.to_date) {
          const to = new Date(filters.to_date);
          to.setHours(23, 59, 59, 999);
          qs.set("to_date", to.toISOString());
        }
        const res = await fetch(`/api/calls?${qs}`);
        if (!res.ok) throw new Error(`Server error ${res.status}`);
        setCalls(await res.json());
        setHasMore(false);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to fetch");
      } finally {
        setLoadingFilter(false);
      }
    }, 400);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [filters, hasFilters, initialCalls, initialHasMore]);

  // SSE real-time updates (only when no filters active)
  useEffect(() => {
    const es = new EventSource("/api/voice/calls/stream");
    es.onopen = () => setSseConnected(true);
    es.onerror = () => setSseConnected(false);
    es.onmessage = (e) => {
      setSseConnected(true);
      if (hasFilters) return;
      try {
        const call = JSON.parse(e.data) as Call;
        setCalls((prev) => {
          const i = prev.findIndex((c) => c.id === call.id);
          if (i === -1) return [call, ...prev];
          // The SSE frame is a lightweight event shape (no recording_url,
          // ai_summary or contact_id) — merge over the existing row so a
          // disposition save doesn't blank the Recording button and AI
          // summary until the next reload (RBAC audit P2).
          const next = [...prev];
          next[i] = {
            ...prev[i],
            ...call,
            contact_name: call.contact_name ?? prev[i].contact_name,
            recording_url: call.recording_url ?? prev[i].recording_url,
            ai_summary: call.ai_summary ?? prev[i].ai_summary,
          };
          return next;
        });
      } catch {
        // ignore keepalive / malformed frames
      }
    };
    return () => es.close();
  }, [hasFilters]);

  const fetchMore = useCallback(
    async (after: string) => {
      const params = new URLSearchParams({ limit: String(LIMIT), after });
      try {
        const res = await fetch(`/api/calls?${params}`);
        if (!res.ok) throw new Error(`Server error ${res.status}`);
        const data: Call[] = await res.json();
        setCalls((prev) => [...prev, ...data]);
        setHasMore(data.length === LIMIT);
        if (data.length > 0) {
          const last = data[data.length - 1];
          setCursor(encodeCursor(last.started_at, last.id));
        }
        setError(null);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load more calls");
      }
    },
    [],
  );

  const handleLoadMore = async () => {
    if (!cursor || loadingMore) return;
    setLoadingMore(true);
    await fetchMore(cursor);
    setLoadingMore(false);
  };

  function handleNotesSaved(id: string, disposition: string | null, notes: string | null) {
    setCalls((prev) =>
      prev.map((c) => (c.id === id ? { ...c, disposition, notes } : c)),
    );
  }

  return (
    <>
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-normal">Calls</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Inbound and outbound call history.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span
            role="status"
            aria-label={sseConnected ? "Live updates active" : "Live updates disconnected"}
            title={sseConnected ? "Live updates active" : "Live updates disconnected"}
            className={`h-2 w-2 rounded-full ${sseConnected ? "bg-emerald-500" : "bg-slate-400"}`}
          />
          <Button
            variant="outline"
            size="sm"
            onClick={() => exportCSV(displayCalls)}
            aria-label="Export call log as CSV"
          >
            <Download className="h-4 w-4" />
            Export CSV
          </Button>
          <Button
            onClick={() => setCollapsed(false)}
            aria-label="Open softphone to make a new call"
            className="w-full sm:w-auto"
          >
            <Phone className="h-4 w-4" />
            New call
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Call history</CardTitle>
        </CardHeader>

        <FilterBar
          filters={filters}
          onChange={(p) => setFilters((prev) => ({ ...prev, ...p }))}
        />

        <CardContent className="overflow-x-auto p-0">
          {error ? (
            <div className="px-4 py-8 text-center">
              <p className="text-sm text-destructive">{error}</p>
            </div>
          ) : loadingFilter ? (
            <table className="w-full min-w-[700px] text-sm">
              <tbody>
                <SkeletonRows n={8} />
              </tbody>
            </table>
          ) : displayCalls.length === 0 ? (
            <div className="flex flex-col items-center gap-2 px-4 py-12 text-center">
              <p className="text-sm font-medium text-muted-foreground">No calls found</p>
              {hasFilters && (
                <button
                  onClick={() =>
                    setFilters({ direction: "", status: "", from_date: "", to_date: "" })
                  }
                  className="text-xs text-primary hover:underline"
                >
                  Clear filters
                </button>
              )}
              {!hasFilters && (
                <p className="text-xs text-muted-foreground">
                  Click <strong>New call</strong> to make your first call.
                </p>
              )}
            </div>
          ) : (
            <>
              <table className="w-full min-w-[700px] text-sm">
                <thead className="border-b bg-muted/60 text-left text-xs uppercase text-muted-foreground">
                  <tr>
                    <th className="px-4 py-3 font-medium">Direction</th>
                    <th className="px-4 py-3 font-medium">From</th>
                    <th className="px-4 py-3 font-medium">To</th>
                    <SortTh field="started_at" label="Started" sort={sort} onSort={handleSort} />
                    <SortTh field="duration" label="Duration" sort={sort} onSort={handleSort} />
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 font-medium">Disposition / Notes</th>
                    <th className="px-4 py-3 font-medium" />
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {displayCalls.map((call) => {
                    const target =
                      call.direction === "inbound" ? call.from_number : call.to_number;
                    return (
                      <Fragment key={call.id}>
                      <tr className="hover:bg-muted/40">
                        <td className="px-4 py-3">
                          <div className="flex items-center gap-2">
                            <DirectionIcon direction={call.direction} status={call.status} />
                            <span className="capitalize">{call.direction}</span>
                          </div>
                        </td>
                        <td className="px-4 py-3">
                          {call.direction === "inbound" && call.contact_name ? (
                            <div>
                              <div className="font-medium">{call.contact_name}</div>
                              <div className="font-mono text-xs text-muted-foreground">
                                {call.from_number}
                              </div>
                            </div>
                          ) : (
                            <span className="font-mono text-xs">{call.from_number ?? "—"}</span>
                          )}
                        </td>
                        <td className="px-4 py-3">
                          {call.direction !== "inbound" && call.contact_name ? (
                            <div>
                              <div className="font-medium">{call.contact_name}</div>
                              <div className="font-mono text-xs text-muted-foreground">
                                {call.to_number}
                              </div>
                            </div>
                          ) : (
                            <span className="font-mono text-xs">{call.to_number ?? "—"}</span>
                          )}
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">
                          {formatTime(call.started_at)}
                        </td>
                        <td className="px-4 py-3">{formatDuration(call.duration_seconds)}</td>
                        <td className="px-4 py-3">
                          <Badge tone={STATUS_TONE[call.status] ?? "slate"}>{displayStatus(call.status)}</Badge>
                        </td>
                        <td className="max-w-md px-4 py-3">
                          <NotesCell call={call} onSaved={handleNotesSaved} />
                          {call.ai_summary && (
                            <p
                              className="mt-1 line-clamp-2 text-xs italic text-muted-foreground"
                              title={call.ai_summary}
                            >
                              ✨ {call.ai_summary}
                            </p>
                          )}
                        </td>
                        <td className="px-4 py-3 text-right">
                          <div className="flex items-center justify-end gap-1">
                            {call.recording_url && (
                              <Button
                                variant="ghost"
                                aria-label={
                                  playingId === call.id ? "Hide recording" : "Play recording"
                                }
                                aria-pressed={playingId === call.id}
                                onClick={() =>
                                  setPlayingId((prev) => (prev === call.id ? null : call.id))
                                }
                                className="h-8 gap-1.5 px-2 text-xs"
                              >
                                <Play className="h-3.5 w-3.5" /> Recording
                              </Button>
                            )}
                            {target && (
                              <Button
                                variant="ghost"
                                aria-label={`Call back ${target}`}
                                onClick={() => requestDial(target)}
                                className="h-8 gap-1.5 px-2 text-xs"
                              >
                                <Phone className="h-3.5 w-3.5" /> Call back
                              </Button>
                            )}
                          </div>
                        </td>
                      </tr>
                      {playingId === call.id && (
                        <tr className="bg-muted/20">
                          <td colSpan={8} className="px-4 py-2">
                            {/* Audio streams through our authenticated proxy —
                                Twilio media URLs are never playable directly. */}
                            <ExpandedCallRow call={call} />
                          </td>
                        </tr>
                      )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>

              {hasMore && !hasFilters && (
                <div className="flex justify-center border-t px-4 py-3">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={handleLoadMore}
                    disabled={loadingMore}
                  >
                    {loadingMore ? "Loading…" : "Load more"}
                  </Button>
                </div>
              )}

              {hasFilters && (
                <div className="border-t px-4 py-2 text-xs text-muted-foreground">
                  {displayCalls.length} result{displayCalls.length !== 1 ? "s" : ""} (filtered)
                </div>
              )}
            </>
          )}
        </CardContent>
      </Card>
    </>
  );
}
