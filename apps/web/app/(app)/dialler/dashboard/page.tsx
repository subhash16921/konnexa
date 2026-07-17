"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Radio, Eye, Mic, Users } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { AgentSessionSnapshot } from "@/lib/api";

const AGENT_STATUS_TONE: Record<string, "cyan" | "emerald" | "orange" | "slate" | "rose"> = {
  on_call: "emerald",
  dialling: "cyan",
  acw: "orange",
  idle: "slate",
  paused: "orange",
};

type MonitorMode = "listen" | "whisper" | "barge";

interface MonitorState {
  callId: string;
  mode: MonitorMode;
}

export default function SupervisorDashboard() {
  const [snapshots, setSnapshots] = useState<AgentSessionSnapshot[]>([]);
  // Agent NAMES, not UUID prefixes — supervisors think in people.
  const [memberNames, setMemberNames] = useState<Record<string, string>>({});
  useEffect(() => {
    fetch("/api/members")
      .then((r) => (r.ok ? r.json() : []))
      .then((rows: { user_id: string; full_name: string }[]) =>
        setMemberNames(Object.fromEntries(rows.map((m) => [m.user_id, m.full_name]))),
      )
      .catch(() => {});
  }, []);
  const [connected, setConnected] = useState(false);
  const [monitors, setMonitors] = useState<Record<string, MonitorState>>({});
  const [error, setError] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const esRef = useRef<EventSource | null>(null);
  const forbiddenRef = useRef(false);

  const loadSnapshot = useCallback(async () => {
    try {
      const res = await fetch("/api/dialler/dashboard");
      if (res.status === 403) {
        // Supervisor+ surface. Show a real permission screen — a silent
        // empty grid plus a fake "reconnecting…" banner read as an outage.
        forbiddenRef.current = true;
        setForbidden(true);
        esRef.current?.close();
        return;
      }
      if (res.ok) setSnapshots(await res.json());
    } catch {}
  }, []);

  useEffect(() => {
    loadSnapshot();

    const es = new EventSource("/api/dialler/dashboard/stream");
    esRef.current = es;

    es.onopen = () => { setConnected(true); setError(null); };

    es.onmessage = (e) => {
      try {
        const event = JSON.parse(e.data) as { type: string };
        // Refresh snapshot on any event
        if (event.type) loadSnapshot();
      } catch {}
    };

    es.onerror = () => {
      if (forbiddenRef.current) { es.close(); return; }
      setConnected(false);
      setError("Lost connection to live updates — attempting to reconnect…");
      // EventSource auto-reconnects
    };

    return () => {
      es.close();
      esRef.current = null;
    };
  }, [loadSnapshot]);

  async function startMonitor(callId: string, mode: MonitorMode) {
    const res = await fetch(`/api/dialler/calls/${callId}/monitor`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    });
    if (res.ok) {
      setMonitors((m) => ({ ...m, [callId]: { callId, mode } }));
    } else {
      const data = await res.json().catch(() => ({}));
      setError(data.detail ?? "Failed to start monitoring");
    }
  }

  async function updateMonitor(callId: string, mode: MonitorMode) {
    const res = await fetch(`/api/dialler/calls/${callId}/monitor`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    });
    if (res.ok) {
      setMonitors((m) => ({ ...m, [callId]: { callId, mode } }));
    }
  }

  async function stopMonitor(callId: string) {
    const res = await fetch(`/api/dialler/calls/${callId}/monitor`, {
      method: "DELETE",
    });
    if (res.ok) {
      setMonitors((m) => {
        const next = { ...m };
        delete next[callId];
        return next;
      });
    }
  }

  const activeAgents = snapshots.filter((s) => s.session_status === "active");

  if (forbidden) {
    return (
      <div className="flex flex-col items-center gap-3 py-24 text-center">
        <Users className="h-8 w-8 text-muted-foreground/40" />
        <h1 className="text-lg font-semibold">Supervisor access required</h1>
        <p className="max-w-md text-sm text-muted-foreground">
          The live dialler dashboard (agent monitoring, listen/whisper/barge) is available to
          supervisors, admins and owners. Ask your admin if you need access.
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-semibold">Supervisor dashboard</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Real-time view of all active dialler sessions.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span
            className={`h-2 w-2 rounded-full ${connected ? "bg-green-500" : "bg-amber-500 animate-pulse"}`}
          />
          <span className="text-xs text-muted-foreground">
            {connected ? "Live" : "Reconnecting…"}
          </span>
          <Button size="sm" variant="outline" onClick={loadSnapshot}>
            Refresh
          </Button>
        </div>
      </div>

      {error && (
        <p className="text-sm text-amber-600 dark:text-amber-400">{error}</p>
      )}

      {/* Summary stats */}
      <div className="grid gap-3 sm:grid-cols-3">
        {[
          { label: "Active agents", value: activeAgents.length, icon: Users },
          {
            label: "On call",
            value: activeAgents.filter((s) => s.agent_status === "on_call").length,
            icon: Radio,
          },
          {
            label: "Dialling",
            value: activeAgents.filter((s) => s.agent_status === "dialling").length,
            icon: Radio,
          },
        ].map(({ label, value, icon: Icon }) => (
          <Card key={label}>
            <CardContent className="flex items-center gap-3 p-4">
              <Icon className="h-5 w-5 text-muted-foreground" />
              <div>
                <p className="text-2xl font-bold">{value}</p>
                <p className="text-xs text-muted-foreground">{label}</p>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {/* Agent table */}
      <Card>
        <CardHeader>
          <CardTitle>Active sessions</CardTitle>
        </CardHeader>
        <CardContent>
          {activeAgents.length === 0 ? (
            <p className="py-8 text-center text-sm text-muted-foreground">
              No active dialler sessions right now.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b text-left text-xs text-muted-foreground">
                    <th className="pb-2 pr-4 font-medium">Agent</th>
                    <th className="pb-2 pr-4 font-medium">Status</th>
                    <th className="pb-2 pr-4 font-medium">Call</th>
                    <th className="pb-2 pr-4 font-medium">Campaign stats</th>
                    <th className="pb-2 font-medium">Monitor</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {activeAgents.map((snap) => {
                    const callId = snap.current_campaign_call_id;
                    const monitor = callId ? monitors[callId] : undefined;
                    const stats = snap.campaign_stats;
                    const isOnCall = snap.agent_status === "on_call";

                    return (
                      <tr key={snap.session_id}>
                        <td className="py-3 pr-4">
                          <span className="text-sm font-medium">
                            {memberNames[snap.agent_user_id] ?? `${snap.agent_user_id.slice(0, 8)}…`}
                          </span>
                        </td>
                        <td className="py-3 pr-4">
                          <Badge tone={AGENT_STATUS_TONE[snap.agent_status ?? "idle"] ?? "slate"}>
                            {snap.agent_status ?? "idle"}
                          </Badge>
                        </td>
                        <td className="py-3 pr-4">
                          {callId ? (
                            <span className="font-mono text-xs text-muted-foreground">
                              {callId.slice(0, 8)}…
                            </span>
                          ) : (
                            <span className="text-muted-foreground">—</span>
                          )}
                        </td>
                        <td className="py-3 pr-4">
                          <span className="text-xs text-muted-foreground">
                            {stats.connected}/{stats.total} connected
                          </span>
                        </td>
                        <td className="py-3">
                          {isOnCall && callId ? (
                            <div className="flex items-center gap-1">
                              {!monitor ? (
                                <>
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    className="h-7 px-2 text-xs"
                                    onClick={() => startMonitor(callId, "listen")}
                                    title="Listen (silent)"
                                  >
                                    <Eye className="h-3 w-3" />
                                    Listen
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    className="h-7 px-2 text-xs"
                                    onClick={() => startMonitor(callId, "whisper")}
                                    title="Whisper (agent only)"
                                  >
                                    <Mic className="h-3 w-3" />
                                    Whisper
                                  </Button>
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    className="h-7 px-2 text-xs"
                                    onClick={() => startMonitor(callId, "barge")}
                                    title="Barge (all parties)"
                                  >
                                    Barge
                                  </Button>
                                </>
                              ) : (
                                <>
                                  <Badge tone="cyan" className="text-xs">
                                    {monitor.mode}
                                  </Badge>
                                  {monitor.mode !== "whisper" && (
                                    <Button
                                      size="sm"
                                      variant="ghost"
                                      className="h-7 px-2 text-xs"
                                      onClick={() => updateMonitor(callId, "whisper")}
                                    >
                                      → Whisper
                                    </Button>
                                  )}
                                  {monitor.mode !== "barge" && (
                                    <Button
                                      size="sm"
                                      variant="ghost"
                                      className="h-7 px-2 text-xs"
                                      onClick={() => updateMonitor(callId, "barge")}
                                    >
                                      → Barge
                                    </Button>
                                  )}
                                  <Button
                                    size="sm"
                                    variant="ghost"
                                    className="h-7 px-2 text-xs text-red-500"
                                    onClick={() => stopMonitor(callId)}
                                  >
                                    Leave
                                  </Button>
                                </>
                              )}
                            </div>
                          ) : (
                            <span className="text-xs text-muted-foreground">Not on call</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
