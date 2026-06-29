"use client";

import { useCallback, useEffect, useState } from "react";
import { MessageSquare, Phone, PhoneIncoming, PhoneOutgoing, PhoneMissed } from "lucide-react";

import { useSoftphone } from "@/components/softphone-context";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

interface Call {
  id: string;
  direction: string;
  call_type: string;
  status: string;
  from_number: string | null;
  to_number: string | null;
  duration_seconds: number | null;
  started_at: string | null;
  ended_at: string | null;
  twilio_call_sid: string | null;
  disposition: string | null;
  notes: string | null;
  contact_name: string | null;
}

const LIMIT = 50;

const STATUS_TONE: Record<string, "emerald" | "rose" | "orange" | "slate" | "cyan"> = {
  completed: "emerald",
  failed: "rose",
  "no-answer": "rose",
  busy: "orange",
  initiated: "cyan",
  ringing: "cyan",
  "in-progress": "cyan",
  canceled: "slate",
};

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
  return new Date(iso).toLocaleString(undefined, {
    day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false,
  });
}

function DirectionIcon({ direction, status }: { direction: string; status: string }) {
  const missed = status === "no-answer" || status === "missed";
  if (missed) return <PhoneMissed className="h-4 w-4 text-rose-500" />;
  if (direction === "inbound") return <PhoneIncoming className="h-4 w-4 text-emerald-500" />;
  return <PhoneOutgoing className="h-4 w-4 text-primary" />;
}

export default function CallsPage() {
  const [calls, setCalls] = useState<Call[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [hasMore, setHasMore] = useState(false);
  const [cursor, setCursor] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sseConnected, setSseConnected] = useState(true);
  const { setCollapsed, requestDial } = useSoftphone();

  const fetchCalls = useCallback(async (after: string | null, append: boolean) => {
    const params = new URLSearchParams({ limit: String(LIMIT) });
    if (after) params.set("after", after);
    try {
      const res = await fetch(`/api/calls?${params}`);
      if (!res.ok) throw new Error(`Server error ${res.status}`);
      const data: Call[] = await res.json();
      setCalls((prev) => append ? [...prev, ...data] : data);
      setHasMore(data.length === LIMIT);
      if (data.length > 0) {
        const last = data[data.length - 1];
        setCursor(encodeCursor(last.started_at, last.id));
      }
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load calls");
    }
  }, []);

  useEffect(() => {
    fetchCalls(null, false).finally(() => setLoading(false));
  }, [fetchCalls]);

  // Real-time call updates via SSE — upsert each pushed Call event into the list
  // (new calls prepend; status/duration changes replace in place). No polling.
  useEffect(() => {
    const es = new EventSource("/api/voice/calls/stream");
    es.onopen = () => setSseConnected(true);
    es.onerror = () => setSseConnected(false);
    es.onmessage = (e) => {
      setSseConnected(true);
      try {
        const call = JSON.parse(e.data) as Call;
        setCalls((prev) => {
          const i = prev.findIndex((c) => c.id === call.id);
          if (i === -1) return [call, ...prev];
          const next = [...prev];
          // SSE events don't carry the resolved contact name — keep the existing one.
          next[i] = { ...call, contact_name: call.contact_name ?? prev[i].contact_name };
          return next;
        });
      } catch {
        // ignore keepalive / malformed frames
      }
    };
    return () => es.close();
  }, []);

  const handleLoadMore = async () => {
    if (!cursor || loadingMore) return;
    setLoadingMore(true);
    await fetchCalls(cursor, true);
    setLoadingMore(false);
  };

  return (
    <>
      <div className="mb-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          <h1 className="text-2xl font-semibold tracking-normal">Calls</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Inbound and outbound call history across your organisation.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <span
            title={sseConnected ? "Live updates active" : "Live updates disconnected"}
            className={`h-2 w-2 rounded-full ${sseConnected ? "bg-emerald-500" : "bg-slate-400"}`}
          />
          <Button onClick={() => setCollapsed(false)} className="w-full sm:w-auto">
            <Phone className="h-4 w-4" />
            New call
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Call history</CardTitle>
        </CardHeader>
        <CardContent className="overflow-x-auto p-0">
          {loading ? (
            <p className="px-4 py-8 text-center text-sm text-muted-foreground">Loading…</p>
          ) : error ? (
            <div className="px-4 py-8 text-center">
              <p className="text-sm text-destructive">{error}</p>
              <Button
                variant="outline"
                size="sm"
                className="mt-3"
                onClick={() => { setLoading(true); fetchCalls(null, false).finally(() => setLoading(false)); }}
              >
                Retry
              </Button>
            </div>
          ) : calls.length === 0 ? (
            <p className="px-4 py-8 text-center text-sm text-muted-foreground">
              No calls yet. Click <strong>New call</strong> to make your first call.
            </p>
          ) : (
            <>
              <table className="w-full min-w-[640px] text-sm">
                <thead className="border-b bg-muted/60 text-left text-xs uppercase text-muted-foreground">
                  <tr>
                    <th className="px-4 py-3 font-medium">Direction</th>
                    <th className="px-4 py-3 font-medium">From</th>
                    <th className="px-4 py-3 font-medium">To</th>
                    <th className="px-4 py-3 font-medium">Started</th>
                    <th className="px-4 py-3 font-medium">Duration</th>
                    <th className="px-4 py-3 font-medium">Status</th>
                    <th className="px-4 py-3 font-medium">Disposition</th>
                    <th className="px-4 py-3 font-medium" />
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {calls.map((call) => {
                    const target =
                      call.direction === "inbound" ? call.from_number : call.to_number;
                    return (
                      <tr key={call.id} className="hover:bg-muted/40">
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
                          <Badge tone={STATUS_TONE[call.status] ?? "slate"}>{call.status}</Badge>
                        </td>
                        <td className="px-4 py-3 text-muted-foreground">
                          {call.disposition ? (
                            <span
                              title={call.notes ?? undefined}
                              className={`flex items-center gap-1 ${call.notes ? "cursor-help" : ""}`}
                            >
                              {call.disposition}
                              {call.notes && (
                                <MessageSquare className="h-3.5 w-3.5 text-muted-foreground" />
                              )}
                            </span>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="px-4 py-3 text-right">
                          {target && (
                            <Button
                              variant="ghost"
                              onClick={() => requestDial(target)}
                              className="h-8 gap-1.5 px-2 text-xs"
                            >
                              <Phone className="h-3.5 w-3.5" /> Call back
                            </Button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              {hasMore && (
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
            </>
          )}
        </CardContent>
      </Card>
    </>
  );
}
