"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { use } from "react";
import { useParams } from "next/navigation";
import { ArrowLeft, Phone, PhoneOff, Clock, CheckCircle, AlertTriangle, Sparkles } from "lucide-react";
import { ErrorBoundary, type FallbackProps } from "react-error-boundary";
import { toast } from "sonner";

import type { Call, Device } from "@twilio/voice-sdk";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ContactExtraDetails } from "@/components/contact-extra-details";
import { useOrg } from "@/components/org-context";
import type { AgentState, CallAINotes, DispositionCode } from "@/lib/api";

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

/** Muted inline marker for AI pre-filled fields (Story 2.3). */
function AISuggestedBadge() {
  return (
    <span className="inline-flex items-center gap-1 text-xs font-normal text-violet-600 dark:text-violet-400">
      <Sparkles className="h-3 w-3" />
      AI-suggested
    </span>
  );
}

type AiNotesState = "idle" | "polling" | "applied" | "unavailable" | "cleared";

function DiallerContent({ params }: Params) {
  const { id: campaignId } = use(params);
  const { entitlements } = useOrg();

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
  // Imported extras (contact.metadata) for the contact currently being
  // dialled — fetched per contact so the agent has context during the call.
  const [currentContactMeta, setCurrentContactMeta] = useState<Record<string, unknown> | null>(
    null,
  );

  // AI notes pre-fill (Story 2.3). The entitlement check here is a display/
  // behavior gate only (AD-3); server-side, ai_assist is enforced at pipeline
  // entry (AD-6) — the notes GET is tenancy-scoped, not entitlement-gated.
  // Absence of notes must leave the pre-AI screen untouched (NFR-2).
  const [aiNotes, setAiNotes] = useState<CallAINotes | null>(null);
  const [aiState, setAiState] = useState<AiNotesState>("idle");
  const [aiApplied, setAiApplied] = useState<{ note: boolean; code: boolean }>({
    note: false,
    code: false,
  });
  const [aiTaskTitle, setAiTaskTitle] = useState("");
  const [createAiTask, setCreateAiTask] = useState(false);

  const deviceRef = useRef<Device | null>(null);
  const callRef = useRef<Call | null>(null);
  const callTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const acwTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const aiPollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  // Fields the agent touched during this ACW — AI pre-fill never clobbers them.
  const dirtyFieldsRef = useRef<Set<"note" | "code">>(new Set());
  // Ref mirror of aiApplied so cleanup/reset paths read fresh values without
  // impure state updaters; kept in sync everywhere aiApplied changes.
  const aiAppliedRef = useRef<{ note: boolean; code: boolean }>({ note: false, code: false });
  // Call id whose AI outcome (applied/failed/cleared) is settled — an effect
  // re-run must never re-apply over the agent's Clear or edits.
  const aiHandledRef = useRef<string | null>(null);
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

  // Fetch the current contact whenever the dialler moves to a new one, so
  // the contact card can show imported extras. Failures degrade silently —
  // the card falls back to name + phone.
  const currentContactId = agentState?.current_contact_id ?? null;
  useEffect(() => {
    setCurrentContactMeta(null);
    if (!currentContactId) return;
    let cancelled = false;
    fetch(`/api/contacts/${currentContactId}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((c: { metadata?: Record<string, unknown> } | null) => {
        if (!cancelled && c?.metadata) setCurrentContactMeta(c.metadata);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [currentContactId]);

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
        // A reload mid-ACW can resolve this after AI applied a code — never
        // overwrite a value that's already set.
        if (def) setSelectedCode((prev) => prev || def.code);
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

  const stopAiPoll = useCallback(() => {
    if (aiPollRef.current) clearInterval(aiPollRef.current);
    aiPollRef.current = null;
  }, []);

  // Poll AI notes while in ACW (≤2s interval, AD-4: GET /v1/calls/{id}/ai-notes only).
  // Never polls when the org lacks ai_assist or the call id is unknown — the
  // screen then stays identical to the pre-AI product (AC-3).
  const aiCallId = agentState?.current_call_id || null;
  useEffect(() => {
    if (phase !== "acw") {
      // Leaving ACW: stop and reset for the next call. Fields AI wrote are
      // cleared too — on timer expiry (no Save) they must not leak into the
      // next call's form as unbadged, agent-looking text.
      stopAiPoll();
      if (aiAppliedRef.current.note) setDispositionNote("");
      if (aiAppliedRef.current.code) {
        const def = dispositionCodes.find((c) => c.is_default);
        setSelectedCode(def ? def.code : "");
      }
      aiAppliedRef.current = { note: false, code: false };
      setAiNotes(null);
      setAiState("idle");
      setAiApplied({ note: false, code: false });
      setAiTaskTitle("");
      setCreateAiTask(false);
      dirtyFieldsRef.current = new Set();
      aiHandledRef.current = null;
      return;
    }
    if (!entitlements?.ai_assist) return;
    if (!aiCallId) {
      setAiState("unavailable");
      return;
    }
    // This call's AI outcome is settled (applied, failed, or cleared) — a
    // re-run (e.g. dispositionCodes identity changing on a mid-ACW reload)
    // must not re-fetch and re-apply over the agent's choices.
    if (aiHandledRef.current === aiCallId) return;

    // Guards in-flight responses that resolve after ACW ended or the call
    // changed — stale notes must never reach the next call's form.
    let cancelled = false;

    setAiState("polling");
    const applyNotes = (notes: CallAINotes) => {
      setAiNotes(notes);
      const dirty = dirtyFieldsRef.current;
      const applied = { note: false, code: false };
      if (notes.summary && !dirty.has("note")) {
        // The manual note field caps at 500 chars server-side — never let an
        // AI summary turn the save into a 422.
        setDispositionNote(notes.summary.slice(0, 500));
        applied.note = true;
      }
      if (
        notes.suggested_disposition &&
        !dirty.has("code") &&
        // Zero codes = free-text input where any string is valid.
        (dispositionCodes.length === 0 ||
          dispositionCodes.some((c) => c.code === notes.suggested_disposition))
      ) {
        setSelectedCode(notes.suggested_disposition);
        applied.code = true;
      }
      if (notes.task_draft?.title) {
        setAiTaskTitle(notes.task_draft.title.slice(0, 220));
        setCreateAiTask(true);
      }
      aiAppliedRef.current = applied;
      setAiApplied(applied);
      setAiState("applied");
    };

    const poll = async () => {
      try {
        const res = await fetch(`/api/calls/${aiCallId}/ai-notes`);
        if (cancelled) return; // ACW ended while this request was in flight
        if (res.status === 404) return; // pipeline hasn't written a row yet — keep waiting
        if (!res.ok) return; // transient — keep waiting, never surface an error (NFR-2)
        const notes: CallAINotes = await res.json();
        if (cancelled) return;
        if (notes.status === "completed") {
          stopAiPoll();
          aiHandledRef.current = aiCallId;
          applyNotes(notes);
        } else if (notes.status === "failed") {
          stopAiPoll();
          aiHandledRef.current = aiCallId;
          setAiState("unavailable");
        }
        // pending → keep polling until ACW ends
      } catch {
        // network blip — keep polling quietly
      }
    };
    poll();
    aiPollRef.current = setInterval(poll, 2000);
    return () => {
      cancelled = true;
      stopAiPoll();
    };
  }, [phase, aiCallId, entitlements?.ai_assist, dispositionCodes, stopAiPoll]);

  // One action clears the AI suggestions (AC-1) — only fields AI actually
  // wrote; content the agent typed is never wiped.
  function clearAiSuggestions() {
    if (aiAppliedRef.current.note) setDispositionNote("");
    if (aiAppliedRef.current.code) {
      const def = dispositionCodes.find((c) => c.is_default);
      setSelectedCode(def ? def.code : "");
      // An AI-suggested callback code may have prompted a datetime — don't
      // let it ride along hidden under a non-callback code.
      setCallbackAt("");
    }
    setAiTaskTitle("");
    setCreateAiTask(false);
    aiAppliedRef.current = { note: false, code: false };
    setAiApplied({ note: false, code: false });
    // Belt and braces: even if the effect re-ran, these fields are now dirty.
    dirtyFieldsRef.current = new Set(["note", "code"]);
    setAiState("cleared");
  }

  // Unregister the Twilio Device when the component unmounts (e.g. user navigates away
  // without explicitly ending the session), so no zombie WebSocket connection is left open.
  useEffect(() => {
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
      if (callTimerRef.current) clearInterval(callTimerRef.current);
      if (acwTimerRef.current) clearInterval(acwTimerRef.current);
      if (aiPollRef.current) clearInterval(aiPollRef.current);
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
    // The backend rejects callback_requested without a datetime (422) — catch
    // it here instead of failing the save (an AI-suggested callback code makes
    // this path common).
    if (selectedCode === "callback_requested" && !callbackAt) {
      toast.error("Pick a callback date & time first");
      return;
    }
    setSubmitting(true);
    try {
      const body: Record<string, unknown> = {
        code: selectedCode,
        note: dispositionNote || null,
      };
      if (callbackAt) body.scheduled_callback_at = new Date(callbackAt).toISOString();

      const res = await fetch(
        `/api/dialler/calls/${agentState.current_campaign_call_id}/disposition`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        },
      );
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.detail ?? `Could not save disposition (${res.status})`);
      }

      // Capture task inputs before the phase transition — leaving ACW resets
      // the AI state these live in.
      const taskTitle = createAiTask ? aiTaskTitle.trim().slice(0, 220) : "";
      const taskContactId = agentState.current_contact_id || undefined;
      if (createAiTask && !taskTitle) {
        toast.warning("Follow-up task skipped — the title was empty");
      }

      setDispositionNote("");
      setCallbackAt("");
      if (acwTimerRef.current) clearInterval(acwTimerRef.current);
      toast.success("Disposition saved");
      setPhase("waiting");

      // Confirmed AI task draft → the existing manual tasks endpoint (AD-4:
      // no new writers). After the phase transition so a slow POST can never
      // delay dial-next or clobber a newer phase; failure only toasts.
      if (taskTitle) {
        try {
          const taskRes = await fetch("/api/tasks", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              title: taskTitle,
              contact_id: taskContactId,
              priority: "normal",
            }),
          });
          if (!taskRes.ok) throw new Error();
          toast.success("Follow-up task created");
        } catch {
          toast.error("Could not create the follow-up task");
        }
      }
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
          <CardContent className="space-y-3">
            <div>
              <p className="text-xl font-semibold">{agentState.current_contact_name}</p>
              {agentState.current_contact_phone && (
                <p className="mt-1 font-mono text-muted-foreground">{agentState.current_contact_phone}</p>
              )}
            </div>
            <ContactExtraDetails metadata={currentContactMeta} compact />
          </CardContent>
        </Card>
      )}

      {/* Disposition form (ACW phase) */}
      {phase === "acw" && agentState?.current_campaign_call_id && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Clock className="h-4 w-4 text-amber-500" />
                <CardTitle className="text-base">After call work</CardTitle>
              </div>
              {aiState === "applied" && (
                <Button variant="ghost" size="sm" onClick={clearAiSuggestions}>
                  Clear AI suggestions
                </Button>
              )}
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="space-y-1">
              <label className="flex items-center gap-2 text-sm font-medium">
                Disposition
                {aiApplied.code && <AISuggestedBadge />}
              </label>
              {dispositionCodes.length > 0 ? (
                <select
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm"
                  value={selectedCode}
                  onChange={(e) => {
                    dirtyFieldsRef.current.add("code");
                    aiAppliedRef.current.code = false;
                    setAiApplied((p) => ({ ...p, code: false }));
                    setSelectedCode(e.target.value);
                  }}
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
                  onChange={(e) => {
                    dirtyFieldsRef.current.add("code");
                    aiAppliedRef.current.code = false;
                    setAiApplied((p) => ({ ...p, code: false }));
                    setSelectedCode(e.target.value);
                  }}
                />
              )}
            </div>

            <div className="space-y-1">
              <label className="flex items-center gap-2 text-sm font-medium">
                Note (optional)
                {aiApplied.note && <AISuggestedBadge />}
              </label>
              <textarea
                className="flex min-h-[72px] w-full rounded-md border border-input bg-background px-3 py-2 text-sm shadow-sm resize-none"
                placeholder="Call notes…"
                value={dispositionNote}
                onChange={(e) => {
                  dirtyFieldsRef.current.add("note");
                  aiAppliedRef.current.note = false;
                  setAiApplied((p) => ({ ...p, note: false }));
                  setDispositionNote(e.target.value);
                }}
              />
            </div>

            {aiState === "applied" && aiNotes?.task_draft && (
              <div className="space-y-2 rounded-md border border-input p-3">
                <label className="flex items-center gap-2 text-sm font-medium">
                  <input
                    type="checkbox"
                    checked={createAiTask}
                    onChange={(e) => setCreateAiTask(e.target.checked)}
                  />
                  Create follow-up task
                  <AISuggestedBadge />
                </label>
                <input
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm"
                  maxLength={220}
                  value={aiTaskTitle}
                  onChange={(e) => setAiTaskTitle(e.target.value)}
                  disabled={!createAiTask}
                />
                {(aiNotes.task_draft.description || aiNotes.task_draft.due_hint) && (
                  <p className="text-xs text-muted-foreground">
                    {aiNotes.task_draft.description}
                    {aiNotes.task_draft.description && aiNotes.task_draft.due_hint && " — "}
                    {aiNotes.task_draft.due_hint && `due ${aiNotes.task_draft.due_hint}`}
                  </p>
                )}
              </div>
            )}

            {aiState === "unavailable" && (
              <p className="text-xs text-muted-foreground">AI notes unavailable for this call.</p>
            )}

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
