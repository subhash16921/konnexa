"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { use } from "react";
import { useParams } from "next/navigation";
import { ArrowLeft, Phone, PhoneOff, Clock, CheckCircle, AlertTriangle } from "lucide-react";
import { ErrorBoundary, type FallbackProps } from "react-error-boundary";
import { toast } from "sonner";

import type { Call, Device } from "@twilio/voice-sdk";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { AgentState, DispositionCode } from "@/lib/api";

interface Params {
  params: Promise<{ id: string }>;
}

type DiallerPhase =
  | "loading"
  | "no_session"
  | "starting"
  | "waiting"
  | "dialling"
  | "on_call"
  | "acw"
  | "paused"
  | "error";

const PHASE_LABELS: Record<DiallerPhase, string> = {
  loading: "Loading…",
  no_session: "Not in a session",
  starting: "Starting session…",
  waiting: "Waiting for next dial",
  dialling: "Dialling contact…",
  on_call: "On call",
  acw: "After call work",
  paused: "Paused — outside calling hours",
  error: "Error",
};

const PHASE_TONE: Record<DiallerPhase, "cyan" | "emerald" | "slate" | "orange" | "rose"> = {
  loading: "slate",
  no_session: "slate",
  starting: "slate",
  waiting: "orange",
  dialling: "cyan",
  on_call: "emerald",
  acw: "orange",
  paused: "orange",
  error: "rose",
};

function DiallerErrorFallback({ error, resetErrorBoundary }: FallbackProps) {
  const routeParams = useParams<{ id: string }>();
  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <div className="rounded-lg border border-rose-200 bg-rose-50 p-6 dark:border-rose-900 dark:bg-rose-950/30">
        <div className="flex items-start gap-3">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600 dark:text-rose-400" />
          <div className="min-w-0">
            <h2 className="text-base font-semibold text-rose-700 dark:text-rose-400">
              Dialler crashed
            </h2>
            <p className="mt-1 text-sm text-rose-600 dark:text-rose-300">
              {error instanceof Error
                ? error.message
                : "An unexpected error occurred. Your session may still be active — check with your supervisor."}
            </p>
          </div>
        </div>
        <div className="mt-4 flex gap-2">
          <Button variant="outline" size="sm" onClick={resetErrorBoundary}>
            Try again
          </Button>
          <Link href={`/campaigns/${routeParams.id}`}>
            <Button variant="ghost" size="sm">
              <ArrowLeft className="h-4 w-4" />
              Back to campaign
            </Button>
          </Link>
        </div>
      </div>
    </div>
  );
}

function DiallerContent({ params }: Params) {
  const { id: campaignId } = use(params);

  const [phase, setPhase] = useState<DiallerPhase>("loading");
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [agentState, setAgentState] = useState<AgentState | null>(null);
  const [dispositionCodes, setDispositionCodes] = useState<DispositionCode[]>([]);
  const [selectedCode, setSelectedCode] = useState("");
  const [dispositionNote, setDispositionNote] = useState("");
  const [callbackAt, setCallbackAt] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [callDuration, setCallDuration] = useState(0);
  const [acwSecondsLeft, setAcwSecondsLeft] = useState(0);
  const [orgId, setOrgId] = useState("");
  const [acwTimeout, setAcwTimeout] = useState(30);
  const [error, setError] = useState<string | null>(null);

  const deviceRef = useRef<Device | null>(null);
  const callRef = useRef<Call | null>(null);
  const callTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const acwTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const connectingRef = useRef(false);

  const stopCallTimer = () => {
    if (callTimerRef.current) clearInterval(callTimerRef.current);
    callTimerRef.current = null;
  };

  const startCallTimer = () => {
    setCallDuration(0);
    callTimerRef.current = setInterval(() => setCallDuration((d) => d + 1), 1000);
  };

  const formatTime = (s: number) =>
    `${Math.floor(s / 60).toString().padStart(2, "0")}:${(s % 60).toString().padStart(2, "0")}`;

  const mapStatusToPhase = useCallback((status: string | null) => {
    switch (status) {
      case "dialling": setPhase("dialling"); break;
      case "on_call": setPhase("on_call"); break;
      case "acw": setPhase("acw"); break;
      case "paused": setPhase("paused"); break;
      case "idle": setPhase("waiting"); break;
      default: setPhase("waiting");
    }
  }, []);

  // Load org_id and disposition codes on mount
  useEffect(() => {
    fetch("/api/auth/me")
      .then((r) => r.json())
      .then((data: { org_id: string; user_id: string }) => {
        setOrgId(data.org_id);
        return fetch(`/api/organizations/${data.org_id}/disposition-codes`);
      })
      .then((r) => r.json())
      .then((codes: DispositionCode[]) => {
        setDispositionCodes(codes.sort((a, b) => a.sort_order - b.sort_order));
        const def = codes.find((c) => c.is_default);
        if (def) setSelectedCode(def.code);
      })
      .catch(() => {});

    // Fetch campaign settings for acw_timeout
    fetch(`/api/campaigns/${campaignId}`)
      .then((r) => r.json())
      .then((c: { acw_timeout_seconds: number }) => setAcwTimeout(c.acw_timeout_seconds))
      .catch(() => {});

    // Check if there's already an active session
    fetch("/api/dialler/sessions/me")
      .then((r) => r.json())
      .then((state: AgentState) => {
        setAgentState(state);
        if (state.session_id && state.campaign_id === campaignId) {
          setSessionId(state.session_id);
          mapStatusToPhase(state.status ?? "idle");
        } else if (state.session_id && state.campaign_id !== campaignId) {
          setPhase("no_session");
          setError("You have an active session in a different campaign.");
        } else {
          setPhase("no_session");
        }
      })
      .catch(() => setPhase("no_session"));
  }, [campaignId, mapStatusToPhase]);

  // Init Twilio Device
  const initDevice = useCallback(async () => {
    if (deviceRef.current) return deviceRef.current;
    const { Device: TwilioDevice } = await import("@twilio/voice-sdk");
    const res = await fetch("/api/voice/token");
    if (!res.ok) throw new Error("Could not fetch voice token");
    const { token } = await res.json();
    const device = new TwilioDevice(token, { logLevel: "warn" });
    device.on("error", (err: Error) => {
      setError(err.message);
      setPhase("error");
    });
    // Refresh token before it expires (Twilio fires this ~3 min before expiry)
    device.on("tokenWillExpire", async () => {
      try {
        const r = await fetch("/api/voice/token");
        if (r.ok) {
          const { token: newToken } = await r.json();
          device.updateToken(newToken);
        }
      } catch {
        // non-fatal; the device will eventually error if token expires
      }
    });
    await device.register();
    deviceRef.current = device;
    return device;
  }, []);

  // Connect agent browser to the conference for a given campaign_call_id
  const connectToConference = useCallback(async (campaignCallId: string) => {
    if (connectingRef.current) return;
    connectingRef.current = true;
    try {
      const device = await initDevice();
      const call = await device.connect({
        params: { campaign_call_id: campaignCallId },
      });
      callRef.current = call;

      call.on("accept", () => {
        setPhase("on_call");
        startCallTimer();
      });

      call.on("disconnect", () => {
        stopCallTimer();
        callRef.current = null;
        connectingRef.current = false;
        // Phase will be updated by poll
      });

      call.on("error", (err: Error) => {
        setError(`Call error: ${err.message}`);
        connectingRef.current = false;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to connect");
      connectingRef.current = false;
    }
  }, [initDevice]);

  // Start ACW countdown
  const startAcwTimer = useCallback((timeout: number) => {
    setAcwSecondsLeft(timeout);
    if (acwTimerRef.current) clearInterval(acwTimerRef.current);
    acwTimerRef.current = setInterval(() => {
      setAcwSecondsLeft((s) => {
        if (s <= 1) {
          if (acwTimerRef.current) clearInterval(acwTimerRef.current);
          return 0;
        }
        return s - 1;
      });
    }, 1000);
  }, []);

  // Poll agent state every 1.5s when in a session
  useEffect(() => {
    if (!sessionId) return;

    let prevStatus: string | null = null;

    const poll = async () => {
      try {
        const res = await fetch("/api/dialler/sessions/me");
        if (!res.ok) return;
        const state: AgentState = await res.json();
        setAgentState(state);

        const status = state.status;
        if (status !== prevStatus) {
          prevStatus = status;

          if (status === "dialling" && state.current_campaign_call_id) {
            setPhase("dialling");
            // Connect browser to conference
            connectToConference(state.current_campaign_call_id);
          } else if (status === "on_call") {
            setPhase("on_call");
          } else if (status === "acw") {
            setPhase("acw");
            stopCallTimer();
            startAcwTimer(acwTimeout);
          } else if (status === "idle") {
            setPhase("waiting");
          } else if (status === "paused") {
            setPhase("paused");
          }
        }
      } catch {}
    };

    pollRef.current = setInterval(poll, 1500);
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [sessionId, acwTimeout, connectToConference, startAcwTimer]);

  // Unregister the Twilio Device when the component unmounts (e.g. user navigates away
  // without explicitly ending the session), so no zombie WebSocket connection is left open.
  useEffect(() => {
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
      if (callTimerRef.current) clearInterval(callTimerRef.current);
      if (acwTimerRef.current) clearInterval(acwTimerRef.current);
      deviceRef.current?.unregister();
      deviceRef.current = null;
    };
  }, []);

  async function startSession() {
    setPhase("starting");
    setError(null);
    try {
      const res = await fetch("/api/dialler/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ campaign_id: campaignId }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail ?? `Error ${res.status}`);
      }
      const session = await res.json();
      setSessionId(session.id);
      setPhase("waiting");
      await initDevice();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to start session";
      setError(msg);
      toast.error(msg);
      setPhase("no_session");
    }
  }

  async function pauseSession() {
    if (!sessionId) return;
    await fetch(`/api/dialler/sessions/${sessionId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "pause" }),
    });
    setPhase("paused");
  }

  async function resumeSession() {
    if (!sessionId) return;
    await fetch(`/api/dialler/sessions/${sessionId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "resume" }),
    });
    setPhase("waiting");
  }

  async function endSession() {
    if (!sessionId) return;
    if (callRef.current) callRef.current.disconnect();
    await fetch(`/api/dialler/sessions/${sessionId}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action: "end" }),
    });
    if (pollRef.current) clearInterval(pollRef.current);
    stopCallTimer();
    if (acwTimerRef.current) clearInterval(acwTimerRef.current);
    deviceRef.current?.unregister();
    deviceRef.current = null;
    setSessionId(null);
    setAgentState(null);
    setPhase("no_session");
  }

  async function submitDisposition() {
    if (!agentState?.current_campaign_call_id || !selectedCode) return;
    setSubmitting(true);
    try {
      const body: Record<string, unknown> = {
        code: selectedCode,
        note: dispositionNote || null,
      };
      if (callbackAt) body.scheduled_callback_at = new Date(callbackAt).toISOString();

      await fetch(`/api/dialler/calls/${agentState.current_campaign_call_id}/disposition`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      setDispositionNote("");
      setCallbackAt("");
      if (acwTimerRef.current) clearInterval(acwTimerRef.current);
      toast.success("Disposition saved");
      setPhase("waiting");
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to submit disposition";
      setError(msg);
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  }

  const selectedCodeObj = dispositionCodes.find((c) => c.code === selectedCode);

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <div>
        <Link
          href={`/campaigns/${campaignId}`}
          className="mb-2 inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-3 w-3" /> Back to campaign
        </Link>
        <h1 className="text-2xl font-semibold">Agent dialler</h1>
      </div>

      {/* Status card */}
      <Card>
        <CardContent className="p-6">
          <div className="flex items-center justify-between">
            <div>
              <Badge tone={PHASE_TONE[phase]}>{PHASE_LABELS[phase]}</Badge>
              {phase === "on_call" && (
                <p className="mt-1 text-2xl font-mono font-bold">{formatTime(callDuration)}</p>
              )}
              {phase === "acw" && (
                <p className="mt-1 text-sm text-muted-foreground">
                  ACW timer: <span className="font-mono font-bold">{acwSecondsLeft}s</span>
                </p>
              )}
            </div>
            <div className="flex gap-2">
              {phase === "no_session" && (
                <Button onClick={startSession}>
                  <Phone className="h-4 w-4" />
                  Start dialling
                </Button>
              )}
              {(phase === "waiting" || phase === "dialling" || phase === "on_call" || phase === "acw") && (
                <>
                  <Button variant="outline" onClick={pauseSession} disabled={phase === "dialling" || phase === "on_call"}>
                    Pause
                  </Button>
                  <Button variant="destructive" size="sm" onClick={endSession}>
                    <PhoneOff className="h-4 w-4" />
                    End session
                  </Button>
                </>
              )}
              {phase === "paused" && (
                <>
                  <Button onClick={resumeSession}>Resume</Button>
                  <Button variant="destructive" size="sm" onClick={endSession}>
                    End session
                  </Button>
                </>
              )}
            </div>
          </div>

          {error && <p className="mt-3 text-sm text-red-500">{error}</p>}
        </CardContent>
      </Card>

      {/* Contact card (dialling / on_call / acw) */}
      {agentState?.current_contact_name && (phase === "dialling" || phase === "on_call" || phase === "acw") && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">
              {phase === "dialling" ? "Dialling…" : phase === "on_call" ? "In call with" : "Last call"}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className="text-xl font-semibold">{agentState.current_contact_name}</p>
            {agentState.current_contact_phone && (
              <p className="mt-1 font-mono text-muted-foreground">{agentState.current_contact_phone}</p>
            )}
          </CardContent>
        </Card>
      )}

      {/* Disposition form (ACW phase) */}
      {phase === "acw" && agentState?.current_campaign_call_id && (
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2">
              <Clock className="h-4 w-4 text-amber-500" />
              <CardTitle className="text-base">After call work</CardTitle>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1">
              <label className="text-sm font-medium">Disposition</label>
              {dispositionCodes.length > 0 ? (
                <select
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm"
                  value={selectedCode}
                  onChange={(e) => setSelectedCode(e.target.value)}
                >
                  {dispositionCodes.map((dc) => (
                    <option key={dc.id} value={dc.code}>{dc.label}</option>
                  ))}
                </select>
              ) : (
                <input
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm"
                  placeholder="e.g. interested, not_interested, voicemail"
                  value={selectedCode}
                  onChange={(e) => setSelectedCode(e.target.value)}
                />
              )}
            </div>

            <div className="space-y-1">
              <label className="text-sm font-medium">Note (optional)</label>
              <textarea
                className="flex min-h-[72px] w-full rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm resize-none"
                placeholder="Call notes…"
                value={dispositionNote}
                onChange={(e) => setDispositionNote(e.target.value)}
              />
            </div>

            {selectedCodeObj?.code === "callback_requested" && (
              <div className="space-y-1">
                <label className="text-sm font-medium">Callback date & time</label>
                <input
                  type="datetime-local"
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm"
                  value={callbackAt}
                  onChange={(e) => setCallbackAt(e.target.value)}
                />
              </div>
            )}

            <Button
              onClick={submitDisposition}
              disabled={!selectedCode || submitting}
              className="w-full"
            >
              <CheckCircle className="h-4 w-4" />
              {submitting ? "Saving…" : "Save & dial next"}
            </Button>
          </CardContent>
        </Card>
      )}

      {/* Waiting hint */}
      {phase === "waiting" && (
        <p className="text-center text-sm text-muted-foreground">
          The dialler will automatically connect you to the next contact.
        </p>
      )}
    </div>
  );
}

export default function DiallerPage({ params }: Params) {
  return (
    <ErrorBoundary FallbackComponent={DiallerErrorFallback}>
      <DiallerContent params={params} />
    </ErrorBoundary>
  );
}
