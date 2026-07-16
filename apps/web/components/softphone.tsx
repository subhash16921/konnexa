"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { Call, Device } from "@twilio/voice-sdk";
import { ChevronDown, ChevronUp, ExternalLink, GripVertical, Phone } from "lucide-react";

import { canUseVoice, isServiceMissing, useOrg } from "@/components/org-context";
import { useSoftphone } from "@/components/softphone-context";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type PhoneStatus =
  | "idle"
  | "connecting"
  | "ringing"
  | "in-call"
  | "incoming"
  | "wrap-up"
  | "error";
// Why the softphone can't be used at all — distinct from PhoneStatus so a missing
// subscription reads as a plan state, never as a phone error. "ok" = fully live.
type VoiceGate = "ok" | "no-subscription" | "provisioning";
type AvailabilityStatus = "available" | "busy" | "break" | "offline";

// Call disposition codes for After-Call Work. Kept ≤10, clear names, per the
// disposition-code standard.
const DISPOSITIONS = [
  "Completed",
  "Callback requested",
  "Voicemail",
  "No answer",
  "Not interested",
  "Wrong number",
  "Follow-up needed",
] as const;

// Seconds of After-Call Work before auto-returning the agent to ready (ACW timeout).
const ACW_TIMEOUT = 120;

const AVAILABILITY_DOT: Record<AvailabilityStatus, string> = {
  available: "bg-emerald-500",
  busy: "bg-orange-500",
  break: "bg-orange-400",
  offline: "bg-slate-400",
};

// Not-Ready reason codes (AUX codes) shown when an agent goes on Break.
// Kept to 5, activity-specific and respectful, per CCaaS best practice.
const NOT_READY_REASONS = ["Lunch", "Meeting", "Training", "Personal", "Short break"] as const;

// One voice-error vocabulary for every path (device errors, call errors,
// dial failures). 31005 arrives BOTH as a device error with err.code and as a
// call-level ConnectionError whose code only appears in the message — mapping
// just one path leaked raw SDK text to agents (found live, twice).
function isNormalCallOutcome(err: unknown): boolean {
  const message = err instanceof Error ? err.message : String(err);
  const code = (err as { code?: number })?.code;
  return (
    code === 31005 || code === 31003 || message.includes("31005") ||
    message.includes("31003") || message.includes("HANGUP")
  );
}

function friendlyVoiceError(err: unknown): string {
  const message = err instanceof Error ? err.message : String(err);
  const code = (err as { code?: number })?.code;
  if (code === 31005 || message.includes("31005") || message.includes("HANGUP")) {
    return "Call ended — the other side was busy or declined.";
  }
  if (code === 31003 || message.includes("31003")) {
    return "Call timed out — no answer.";
  }
  if (code === 31201 || message.toLowerCase().includes("microphone")) {
    return "Microphone unavailable — check browser permissions.";
  }
  return message;
}

export function Softphone() {
  const { collapsed, setCollapsed, pendingDial, clearPendingDial, notifyCallEnded,
    inboundCallId, clearInboundCallId } =
    useSoftphone();
  const { entitlements, entitlementsLoaded } = useOrg();

  const deviceRef = useRef<Device | null>(null);
  const callRef = useRef<Call | null>(null);
  // Id of the Call record for the active/just-ended call (for ACW disposition).
  const callIdRef = useRef<string | null>(null);
  // Organization id from the voice token — passed to Twilio as a custom param so the
  // TwiML action URL carries RLS context for the outbound call status callback.
  const orgIdRef = useRef<string | null>(null);

  // Draggable position (Aircall-style grip): null = default bottom-right.
  // Persisted per browser so the agent's chosen spot survives reloads —
  // the widget can otherwise cover content with no way to move it.
  const [pos, setPos] = useState<{ x: number; y: number } | null>(null);
  const dragRef = useRef<{ dx: number; dy: number } | null>(null);

  useEffect(() => {
    try {
      const saved = localStorage.getItem("konnexa-softphone-pos");
      if (!saved) return;
      const p = JSON.parse(saved) as { x: number; y: number };
      // A position saved on a larger screen must not strand it off-viewport.
      if (p.x >= 0 && p.y >= 0 && p.x < window.innerWidth - 80 && p.y < window.innerHeight - 40) {
        setPos(p);
      }
    } catch {
      // Corrupt storage → default corner.
    }
  }, []);

  // The WHOLE header is the drag surface (users grab the bar, not a tiny
  // grip). A 6px movement threshold separates drag from the collapse click.
  const draggedRef = useRef(false);

  function startDrag(e: React.PointerEvent<HTMLElement>) {
    const box = (e.currentTarget.closest("[data-softphone]") as HTMLElement).getBoundingClientRect();
    dragRef.current = { dx: e.clientX - box.left, dy: e.clientY - box.top };
    draggedRef.current = false;
    e.currentTarget.setPointerCapture(e.pointerId);
  }

  function onDrag(e: React.PointerEvent<HTMLElement>) {
    if (!dragRef.current) return;
    const width = 288; // w-72
    const x = Math.min(Math.max(e.clientX - dragRef.current.dx, 8), window.innerWidth - width - 8);
    const y = Math.min(Math.max(e.clientY - dragRef.current.dy, 8), window.innerHeight - 48);
    if (!draggedRef.current) {
      const cur = pos ?? {
        x: window.innerWidth - width - 16,
        y: (document.querySelector("[data-softphone]") as HTMLElement)?.getBoundingClientRect().top ?? y,
      };
      if (Math.abs(x - cur.x) < 6 && Math.abs(y - cur.y) < 6) return;
      draggedRef.current = true;
    }
    setPos({ x, y });
  }

  function endDrag(e: React.PointerEvent<HTMLElement>) {
    if (!dragRef.current) return;
    dragRef.current = null;
    e.currentTarget.releasePointerCapture(e.pointerId);
    if (draggedRef.current) {
      setPos((p) => {
        if (p) localStorage.setItem("konnexa-softphone-pos", JSON.stringify(p));
        return p;
      });
    }
  }

  const [status, setStatus] = useState<PhoneStatus>("idle");
  const [dialNumber, setDialNumber] = useState("");
  const [activeContact, setActiveContact] = useState<string | undefined>(undefined);
  const [duration, setDuration] = useState(0);
  const [acwDisposition, setAcwDisposition] = useState("");
  const [acwNotes, setAcwNotes] = useState("");
  const [acwSeconds, setAcwSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [incomingFrom, setIncomingFrom] = useState<string | null>(null);
  // Screen-pop: the current call's contact id, resolved from the peer number.
  const [callContactId, setCallContactId] = useState<string | null>(null);
  // Known contact id for the dial in flight (click-to-call from a contact).
  const dialContactIdRef = useRef<string | null>(null);
  // Unanswered-call auto-disposition: logged once per call record, editable.
  const [autoLogged, setAutoLogged] = useState(false);
  const autoLoggedCallRef = useRef<string | null>(null);
  const [availability, setAvailability] = useState<AvailabilityStatus>("offline");
  const [availabilityReason, setAvailabilityReason] = useState<string | null>(null);
  const [pendingAvailability, setPendingAvailability] = useState<AvailabilityStatus | null>(null);
  const [showReasonPicker, setShowReasonPicker] = useState(false);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  // Tracks when the tab was last hidden so we can decide whether to refresh the token on restore.
  const hiddenAtRef = useRef<number>(0);
  // Incremented to retrigger the device-init effect after an auto-teardown (e.g. token expiry).
  const [deviceKey, setDeviceKey] = useState(0);
  // Server-reported gate from a failed token mint (403 entitlement / 503 unprovisioned).
  const [voiceGate, setVoiceGate] = useState<VoiceGate>("ok");

  // A — don't attempt: entitlements say the org has no voice service at all.
  // B — the server said so on a token mint. Either way the widget mutes itself.
  const gateReason: Exclude<VoiceGate, "ok"> | null = !canUseVoice(entitlements)
    ? "no-subscription"
    : voiceGate !== "ok"
      ? voiceGate
      : null;
  const outboundMissing = isServiceMissing(entitlements, "voice:outbound");
  // The gate never preempts a live call or an in-progress wrap-up — yanking the
  // Hang-up button or the ACW form is worse than any stale entitlement display.
  // It takes over once the widget is back to rest.
  const callOrWrapUp =
    status === "connecting" ||
    status === "ringing" ||
    status === "in-call" ||
    status === "incoming" ||
    status === "wrap-up";
  const gateActive = gateReason !== null && !callOrWrapUp;

  const stopTimer = useCallback(() => {
    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = null;
  }, []);

  const startTimer = useCallback(() => {
    setDuration(0);
    timerRef.current = setInterval(() => setDuration((d) => d + 1), 1000);
  }, []);

  const formatDuration = (s: number) => {
    const m = Math.floor(s / 60)
      .toString()
      .padStart(2, "0");
    const sec = (s % 60).toString().padStart(2, "0");
    return `${m}:${sec}`;
  };

  // Load current availability (+ reason) on mount
  useEffect(() => {
    fetch("/api/voice/availability")
      .then((r) => (r.ok ? r.json() : null))
      .then((d) => {
        if (!d) return;
        setAvailability(d.availability_status);
        setAvailabilityReason(d.availability_reason ?? null);
      })
      .catch(() => {});
  }, []);

  const setAvailabilityRemote = useCallback(async (s: AvailabilityStatus, reason?: string) => {
    const r = s === "break" ? (reason ?? null) : null;
    setAvailability(s);
    setAvailabilityReason(r);
    await fetch("/api/voice/availability", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status: s, reason: r }),
    });
  }, []);

  // Presence never controls the live call. If the agent changes state mid-call,
  // defer it (pending) and apply once the call ends — the CCaaS standard.
  // Going to Break (when idle) prompts for a Not-Ready reason code first.
  // Unanswered/declined calls auto-log a "No answer" disposition (enterprise
  // standard: every attempt gets an outcome) — one tap to edit, zero taps to
  // keep dialling. Guarded per call record so device- and call-level error
  // events can't double-log.
  function autoLogNoAnswer() {
    const id = callIdRef.current;
    if (!id || autoLoggedCallRef.current === id) return;
    autoLoggedCallRef.current = id;
    void fetch(`/api/voice/calls/${id}/disposition`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ disposition: "No answer" }),
    })
      .then((r) => {
        if (r.ok) setAutoLogged(true);
      })
      .catch(() => {});
  }

  // Call-outcome notices are transient (Genesys-style toast semantics): they
  // dismiss themselves and never outlive the next agent action. Hard faults
  // (status === "error") stay until Retry.
  useEffect(() => {
    if (!error || status === "error") return;
    const t = setTimeout(() => setError(null), 8000);
    return () => clearTimeout(t);
  }, [error, status]);

  const handleAvailabilityClick = (s: AvailabilityStatus) => {
    const onCall =
      status === "connecting" ||
      status === "ringing" ||
      status === "in-call" ||
      status === "incoming";
    if (onCall) {
      setPendingAvailability(s === availability ? null : s);
      return;
    }
    setShowReasonPicker(false);
    if (error && status !== "error") setError(null);
    if (s === "break") {
      setShowReasonPicker(true);
      return;
    }
    setPendingAvailability(null);
    void setAvailabilityRemote(s);
  };

  const chooseReason = (reason: string) => {
    setShowReasonPicker(false);
    void setAvailabilityRemote("break", reason);
  };

  // Apply a deferred presence change once the call has ended.
  useEffect(() => {
    if (status === "idle" && pendingAvailability) {
      void setAvailabilityRemote(pendingAvailability);
      setPendingAvailability(null);
    }
  }, [status, pendingAvailability, setAvailabilityRemote]);

  // Never miss a call because the widget was minimized — auto-expand on activity.
  useEffect(() => {
    if (
      status === "incoming" ||
      status === "ringing" ||
      status === "in-call" ||
      status === "wrap-up"
    ) {
      setCollapsed(false);
    }
  }, [status, setCollapsed]);

  const initDevice = useCallback(async () => {
    let res: Response;
    try {
      res = await fetch("/api/voice/token");
    } catch {
      // Genuine network failure — the only family that deserves red (+ Retry).
      setError("Could not reach the server");
      setStatus("error");
      return null;
    }
    if (!res.ok) {
      // Map the failure: a missing entitlement or an unprovisioned org is a plan
      // state, not an error. Body is the API problem envelope ({detail: string}).
      // Both mappings require the backend's detail marker — a bare 403/503 from
      // ingress or a proxy during a deploy must stay a retryable error, never a
      // reassuring plan state. Only reset a resting status: a wrap-up form or a
      // live-call screen is never clobbered by a background token failure.
      const body = (await res.json().catch(() => null)) as { detail?: unknown } | null;
      const detail = typeof body?.detail === "string" ? body.detail : "";
      if (res.status === 403 && detail.startsWith("entitlement_missing")) {
        setVoiceGate("no-subscription");
        setStatus((s) => (s === "connecting" || s === "error" ? "idle" : s));
      } else if (res.status === 503 && detail.startsWith("Missing Twilio config")) {
        setVoiceGate("provisioning");
        setStatus((s) => (s === "connecting" || s === "error" ? "idle" : s));
      } else {
        setError("Could not fetch voice token");
        setStatus("error");
      }
      return null;
    }

    // Success path: parse, build, register. Any rejection here must surface as a
    // retryable red error — never an unhandled rejection or a stuck "Connecting…".
    try {
      const tokenData = await res.json();
      const { token } = tokenData;
      // Store org_id so it can be passed as a custom param to Twilio on each call,
      // allowing the TwiML action URL to carry RLS context for the status callback.
      orgIdRef.current = tokenData.organization_id ?? null;

      const { Device: TwilioDevice } = await import("@twilio/voice-sdk");
      const device = new TwilioDevice(token, { logLevel: "warn" });

      device.on("error", (err: Error & { code?: number }) => {
        // 31205 = Access Token expired. Tear down silently and reinit so the agent
        // doesn't see a hard error — the init effect reruns when deviceKey increments.
        if (err.code === 31205) {
          device.destroy();
          deviceRef.current = null;
          setDeviceKey((k) => k + 1);
          return;
        }
        setError(friendlyVoiceError(err));
        if (isNormalCallOutcome(err)) {
          autoLogNoAnswer();
          setStatus("idle");
        } else {
          setStatus("error");
        }
        stopTimer();
      });

      // Proactively refresh the token before it expires (fires 3 min before TTL).
      device.on("tokenWillExpire", async () => {
        const res = await fetch("/api/voice/token");
        if (res.ok) {
          const data = await res.json();
          device.updateToken(data.token);
          if (data.organization_id) orgIdRef.current = data.organization_id;
        }
      });

      // Handle incoming calls
      device.on("incoming", (call: Call) => {
        callRef.current = call;
        setIncomingFrom(call.parameters?.From ?? "Unknown");
        setActiveContact(call.parameters?.From ?? "Incoming");
        setStatus("incoming");

        call.on("disconnect", () => {
          stopTimer();
          callRef.current = null;
          notifyCallEnded();
          // Enter ACW if we have a call record ID (same pattern as outbound).
          if (callIdRef.current) {
            setStatus("wrap-up");
          } else {
            setStatus("idle");
            setActiveContact(undefined);
          }
          setIncomingFrom(null);
        });
        call.on("cancel", () => {
          setStatus("idle");
          callRef.current = null;
          setIncomingFrom(null);
          callIdRef.current = null;
          clearInboundCallId();
        });
      });

      try {
        await device.register();
      } catch (err) {
        device.destroy();
        throw err;
      }
      deviceRef.current = device;
      return device;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start the softphone");
      setStatus("error");
      return null;
    }
  }, [notifyCallEnded, stopTimer, clearInboundCallId]);

  // Register the device when the agent goes available; tear down when offline
  // or when the gate takes over (a registered device behind a muted widget would
  // ring with no UI to answer). deviceKey increment (from the 31205 error handler
  // or Retry) also triggers a reinit here. Device init additionally waits for the
  // entitlements fetch to settle so a voice-less org never fires a token fetch;
  // a failed load settles as null and initializes anyway (fail-open).
  useEffect(() => {
    if (gateActive) {
      if (deviceRef.current) {
        deviceRef.current.destroy();
        deviceRef.current = null;
      }
      return;
    }
    if (
      gateReason === null &&
      entitlementsLoaded &&
      availability === "available" &&
      !deviceRef.current
    ) {
      void initDevice();
    }
    if (availability === "offline" && deviceRef.current) {
      deviceRef.current.destroy();
      deviceRef.current = null;
    }
  }, [availability, initDevice, deviceKey, gateReason, gateActive, entitlementsLoaded]);

  // A gated agent must not stay routable: inbound routing matches on the
  // persisted availability_status, and the gated panel has no toggle to fix it
  // manually. Deferred while a call/wrap-up is live (gateActive handles that).
  useEffect(() => {
    if (gateActive && availability !== "offline") {
      void setAvailabilityRemote("offline");
    }
  }, [gateActive, availability, setAvailabilityRemote]);

  // A server-set gate (403/503 on token mint) is re-checked when the tab regains
  // focus, so completed provisioning or a fresh grant doesn't require a page
  // reload. The agent is offline by then — clearing the gate can't fetch-storm;
  // the next attempt happens when they go Available.
  useEffect(() => {
    if (voiceGate === "ok") return;
    const onVisible = () => {
      if (document.visibilityState === "visible") setVoiceGate("ok");
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, [voiceGate]);

  // Retry after a red failure: a broken Device may still exist (SDK transport
  // error) and the init effect only fires on !deviceRef.current — drop it and
  // any stale call before re-running init via the deviceKey mechanism.
  const handleRetry = () => {
    deviceRef.current?.destroy();
    deviceRef.current = null;
    callRef.current = null;
    setError(null);
    setStatus("idle");
    setDeviceKey((k) => k + 1);
  };

  // Refresh the voice token when the tab regains focus after being hidden >30 min.
  // Covers the case where the browser throttled tokenWillExpire while backgrounded.
  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === "hidden") {
        hiddenAtRef.current = Date.now();
        return;
      }
      if (
        availability === "available" &&
        deviceRef.current &&
        Date.now() - hiddenAtRef.current > 30 * 60 * 1000
      ) {
        void fetch("/api/voice/token")
          .then((r) => (r.ok ? r.json() : null))
          .then((data) => {
            if (data?.token && deviceRef.current) {
              deviceRef.current.updateToken(data.token as string);
              if (data.organization_id) orgIdRef.current = data.organization_id as string;
            }
          })
          .catch(() => {});
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, [availability]);

  useEffect(() => {
    return () => {
      stopTimer();
      deviceRef.current?.destroy();
    };
  }, [stopTimer]);

  // Place an outbound call to a specific number (used by the dial button and by
  // click-to-call / Call-back from other pages).
  const dial = useCallback(
    async (number: string) => {
      const to = number.trim();
      if (!to) return;
      setError(null);
      setAutoLogged(false);
      setAcwNotes("");
      setAcwDisposition("");
      setStatus("connecting");

      const device = deviceRef.current ?? (await initDevice());
      if (!device) return;

      try {
        const params: Record<string, string> = { To: to };
        if (orgIdRef.current) params.OrgId = orgIdRef.current;
        const call = await device.connect({ params });
        callRef.current = call;

        call.on("ringing", () => setStatus("ringing"));
        call.on("accept", () => {
          setStatus("in-call");
          startTimer();
          // Record the call (and keep its id for After-Call Work) — best-effort.
          void (async () => {
            try {
              const res = await fetch("/api/voice/calls", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  to_number: to,
                  twilio_call_sid: call.parameters?.CallSid,
                  ...(dialContactIdRef.current ? { contact_id: dialContactIdRef.current } : {}),
                }),
              });
              const data = await res.json();
              if (data?.id) callIdRef.current = data.id;
            } catch {
              // best-effort
            }
          })();
        });
        call.on("disconnect", () => {
          stopTimer();
          callRef.current = null;
          notifyCallEnded();
          setDialNumber("");
          // Outbound calls enter After-Call Work for disposition; otherwise idle.
          if (callIdRef.current) {
            setStatus("wrap-up");
          } else {
            setStatus("idle");
            setActiveContact(undefined);
          }
        });
        call.on("error", (err: Error) => {
          if (isNormalCallOutcome(err)) autoLogNoAnswer();
          setError(friendlyVoiceError(err));
          setStatus("error");
          stopTimer();
        });
      } catch (err) {
        setError(friendlyVoiceError(err));
        setStatus("error");
      }
    },
    [initDevice, startTimer, stopTimer, notifyCallEnded],
  );

  const handleCall = () => void dial(dialNumber);

  // Click-to-call from elsewhere (Contacts "Call", Calls "Call back"): expand,
  // prefill, and dial immediately when the agent can. Never interrupt a live call.
  // Held (not dropped) until entitlements settle — acting early could auto-dial
  // on an org whose token can't dial out, surfacing a raw Twilio SDK error.
  // While gated or outbound-missing, still expand — the widget body explains why
  // nothing dials — but don't prefill controls that can't use the number.
  useEffect(() => {
    if (!pendingDial || status !== "idle" || !entitlementsLoaded) return;
    const { number, contactName, contactId } = pendingDial;
    clearPendingDial();
    setCollapsed(false);
    if (gateActive || outboundMissing) return;
    setDialNumber(number);
    setActiveContact(contactName);
    if (contactId) setCallContactId(contactId);
    dialContactIdRef.current = contactId ?? null;
    if (availability !== "offline") void dial(number);
  }, [
    pendingDial,
    status,
    clearPendingDial,
    setCollapsed,
    availability,
    dial,
    gateActive,
    outboundMissing,
    entitlementsLoaded,
  ]);

  const handleAccept = () => {
    callRef.current?.accept();
    // Pin the inbound call record ID for ACW disposition after hang-up.
    if (inboundCallId) {
      callIdRef.current = inboundCallId;
      clearInboundCallId();
    }
    setAcwNotes("");
    setAcwDisposition("");
    setStatus("in-call");
    startTimer();
  };

  const handleReject = () => {
    callRef.current?.reject();
    setStatus("idle");
    setIncomingFrom(null);
    callRef.current = null;
  };

  const handleHangup = () => {
    // The call's "disconnect" handler manages the state transition (→ wrap-up).
    callRef.current?.disconnect();
    deviceRef.current?.disconnectAll();
  };

  // After-Call Work: complete wrap-up, post the disposition + notes, go ready.
  const completeWrapUp = useCallback(async () => {
    const id = callIdRef.current;
    const disposition = acwDisposition;
    const notes = acwNotes;
    callIdRef.current = null;
    setStatus("idle");
    setActiveContact(undefined);
    setAcwDisposition("");
    setAcwNotes("");
    setAcwSeconds(0);
    if (id && (disposition || notes)) {
      await fetch(`/api/voice/calls/${id}/disposition`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ disposition: disposition || null, notes: notes || null }),
      }).catch(() => {});
    }
  }, [acwDisposition, acwNotes]);

  // ACW timer — counts up; auto-returns to ready at the ACW timeout.
  useEffect(() => {
    if (status !== "wrap-up") return;
    setAcwSeconds(0);
    const id = setInterval(() => setAcwSeconds((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [status]);

  useEffect(() => {
    if (status === "wrap-up" && acwSeconds >= ACW_TIMEOUT) {
      void completeWrapUp();
    }
  }, [status, acwSeconds, completeWrapUp]);

  const statusLabel: Record<PhoneStatus, string> = {
    idle: "Ready",
    connecting: "Connecting…",
    ringing: "Ringing…",
    "in-call": formatDuration(duration),
    incoming: "Incoming call",
    "wrap-up": "Wrap-up",
    error: "Error",
  };

  const statusTone: Record<PhoneStatus, "slate" | "cyan" | "emerald" | "rose" | "orange"> = {
    idle: "slate",
    connecting: "cyan",
    ringing: "orange",
    "in-call": "emerald",
    incoming: "orange",
    "wrap-up": "orange",
    error: "rose",
  };

  // Resolve the live call's peer number to a contact for the screen-pop
  // button (Genesys/Talkdesk: the agent always has one-click access to the
  // customer record from the active interaction).
  const peerNumber =
    status === "incoming" || (incomingFrom && status === "in-call" && !dialNumber)
      ? incomingFrom
      : dialNumber || incomingFrom;
  useEffect(() => {
    const live = ["connecting", "ringing", "in-call", "incoming", "wrap-up"].includes(status);
    if (!live) {
      setCallContactId(null);
      return;
    }
    if (!peerNumber) return;
    let cancelled = false;
    fetch(`/api/contacts?q=${encodeURIComponent(peerNumber)}`)
      .then((r) => (r.ok ? r.json() : []))
      .then((rows: { id: string }[]) => {
        if (!cancelled && Array.isArray(rows) && rows[0]) setCallContactId(rows[0].id);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
     
  }, [status, peerNumber]);

  // The header badge shows the EFFECTIVE state: the call state while on a call
  // ("On call" + timer), wrap-up while in ACW, otherwise the agent's presence —
  // never the ambiguous line-idle "Ready".
  const onCall =
    status === "connecting" ||
    status === "ringing" ||
    status === "in-call" ||
    status === "incoming";
  const presenceLabel =
    availability === "available"
      ? "Available"
      : availability === "break"
        ? availabilityReason
          ? `Break · ${availabilityReason}`
          : "On break"
        : "Offline";
  const headerLabel = gateActive
    ? gateReason === "provisioning"
      ? "Setting up"
      : "Unavailable"
    : status === "error"
      ? "Error"
      : status === "wrap-up"
        ? `Wrap-up ${formatDuration(acwSeconds)}`
        : status === "in-call"
          ? `On call ${formatDuration(duration)}`
          : onCall
            ? statusLabel[status]
            : presenceLabel;
  const headerTone =
    gateActive
      ? "slate"
      : status === "error"
        ? "rose"
        : status === "wrap-up"
          ? "orange"
          : onCall
            ? "cyan"
            : availability === "available"
              ? "emerald"
              : availability === "break"
                ? "orange"
                : "slate";
  const headerDot = gateActive
    ? "bg-slate-400"
    : status === "wrap-up"
      ? "bg-orange-400"
      : onCall
        ? "bg-cyan-500"
        : AVAILABILITY_DOT[availability];

  return (
    <div
      data-softphone
      className={`fixed z-50 flex w-72 flex-col overflow-hidden rounded-xl border bg-card shadow-lg ${
        pos ? "" : "bottom-4 right-4"
      }`}
      // When parked low on the screen, expansion (incoming call → wrap-up
      // form) must scroll inside the widget, never clip below the viewport.
      style={pos ? { left: pos.x, top: pos.y, maxHeight: `calc(100vh - ${pos.y + 8}px)` } : undefined}
    >
      {/* Header — always visible (presence + call status), per embedded-softphone
          standard. The WHOLE bar drags (6px threshold); a clean click collapses. */}
      <button
        onClick={() => {
          if (draggedRef.current) return; // drag release, not a click
          setCollapsed(!collapsed);
        }}
        onPointerDown={startDrag}
        onPointerMove={onDrag}
        onPointerUp={endDrag}
        className="flex w-full cursor-move touch-none items-center justify-between gap-2 border-b px-3 py-2 text-left hover:bg-muted/40"
        aria-label={collapsed ? "Expand softphone" : "Collapse softphone"}
      >
        <div className="flex min-w-0 items-center gap-2">
          <span aria-hidden className="-ml-1 shrink-0 text-muted-foreground">
            <GripVertical className="h-4 w-4" />
          </span>
          <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${headerDot}`} />
          <span className="truncate text-sm font-semibold">
            {gateActive ? "Softphone" : (activeContact ?? "Softphone")}
          </span>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <Badge tone={headerTone}>{headerLabel}</Badge>
          {collapsed ? (
            <ChevronUp className="h-4 w-4 text-muted-foreground" />
          ) : (
            <ChevronDown className="h-4 w-4 text-muted-foreground" />
          )}
        </div>
      </button>

      {/* Muted gate state — a plan/provisioning fact, not a phone error. No
          availability toggle, no dial pad, nothing red. */}
      {!collapsed && gateActive && (
        <div className="p-3">
          <p className="text-center text-xs text-muted-foreground">
            {gateReason === "provisioning"
              ? "Voice is being set up for your workspace"
              : "Voice calling isn't part of your subscription — contact Konnexa"}
          </p>
        </div>
      )}

      {!collapsed && !gateActive && (
        <div className="flex flex-col gap-3 overflow-y-auto p-3">
          {/* Availability toggle */}
          <div className="flex gap-1.5">
            {(["available", "break", "offline"] as AvailabilityStatus[]).map((s) => (
              <button
                key={s}
                onClick={() => handleAvailabilityClick(s)}
                className={`flex-1 rounded-md border px-2 py-1 text-xs font-medium capitalize transition-colors ${
                  availability === s
                    ? s === "available"
                      ? "border-emerald-500 bg-emerald-50 text-emerald-700"
                      : s === "break"
                        ? "border-orange-400 bg-orange-50 text-orange-700"
                        : "border-slate-400 bg-slate-100 text-slate-700"
                    : "border-transparent text-muted-foreground hover:border-border"
                } ${pendingAvailability === s ? "ring-1 ring-orange-400 ring-offset-1" : ""}`}
              >
                {s}
              </button>
            ))}
          </div>

          {/* Not-Ready reason code picker (shown when going on Break) */}
          {showReasonPicker && (
            <div className="flex flex-col gap-1.5 rounded-md border bg-muted/30 p-2">
              <p className="text-xs font-medium text-muted-foreground">Reason for break</p>
              <div className="flex flex-wrap gap-1.5">
                {NOT_READY_REASONS.map((reason) => (
                  <button
                    key={reason}
                    onClick={() => chooseReason(reason)}
                    className="rounded-md border px-2 py-1 text-xs hover:border-orange-400 hover:bg-orange-50"
                  >
                    {reason}
                  </button>
                ))}
              </div>
            </div>
          )}

          {availability === "break" && availabilityReason && !showReasonPicker && (
            <p className="text-center text-xs text-orange-600">
              On break · <span className="font-medium">{availabilityReason}</span>
            </p>
          )}

          {pendingAvailability && (
            <p className="text-center text-xs text-orange-600">
              Switching to <span className="font-medium capitalize">{pendingAvailability}</span>{" "}
              after this call
            </p>
          )}

          {/* Incoming call screen */}
          {status === "incoming" && (
            <div className="flex flex-col gap-2 rounded-lg border border-orange-200 bg-orange-50 p-3">
              <p className="text-sm font-medium text-orange-800">📞 Incoming from {incomingFrom}</p>
              <div className="flex gap-2">
                <Button
                  onClick={handleAccept}
                  className="flex-1 bg-emerald-600 hover:bg-emerald-700"
                >
                  Accept
                </Button>
                <Button onClick={handleReject} variant="destructive" className="flex-1">
                  Reject
                </Button>
              </div>
            </div>
          )}

          {/* After-Call Work (wrap-up) — disposition + notes before going ready */}
          {status === "wrap-up" && (
            <div className="flex flex-col gap-2 rounded-lg border border-orange-200 bg-orange-50/60 p-3">
              <div className="flex items-center justify-between">
                <p className="text-sm font-medium text-orange-800">Wrap-up</p>
                <span className="text-xs tabular-nums text-orange-600">
                  {formatDuration(acwSeconds)}
                </span>
              </div>
              <select
                value={acwDisposition}
                onChange={(e) => setAcwDisposition(e.target.value)}
                className="rounded-md border bg-background px-2 py-1.5 text-sm"
              >
                <option value="">Select disposition…</option>
                {DISPOSITIONS.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
              <textarea
                value={acwNotes}
                onChange={(e) => setAcwNotes(e.target.value)}
                placeholder="Notes (optional)"
                rows={2}
                className="resize-none rounded-md border bg-background px-2 py-1.5 text-sm"
              />
              {callContactId && (
                <a
                  href={`/contacts?select=${callContactId}`}
                  target="_blank"
                  rel="noopener"
                  className="flex items-center justify-center gap-1.5 rounded-md border bg-background px-2 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
                  aria-label="Open customer page"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  View contact
                </a>
              )}
              <Button onClick={() => void completeWrapUp()} className="w-full">
                Done
              </Button>
            </div>
          )}

          {/* Dial pad */}
          {status !== "in-call" &&
            status !== "ringing" &&
            status !== "incoming" &&
            status !== "wrap-up" && (
              <Input
                type="tel"
                placeholder="+1 (555) 000-0000"
                value={dialNumber}
                onChange={(e) => {
                  setDialNumber(e.target.value);
                  if (error && status !== "error") setError(null);
                }}
                disabled={status === "connecting" || outboundMissing}
                className="font-mono"
              />
            )}

          {/* In-call notes — same fields as wrap-up, available live (Genesys/
              Talkdesk pattern); whatever is typed pre-fills ACW on hang-up. */}
          {status === "in-call" && (
            <div className="flex flex-col gap-2">
              {callContactId && (
                <a
                  href={`/contacts?select=${callContactId}`}
                  target="_blank"
                  rel="noopener"
                  className="flex items-center justify-center gap-1.5 rounded-md border px-2 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                  aria-label="Open customer page"
                >
                  <ExternalLink className="h-3.5 w-3.5" />
                  View contact
                </a>
              )}
              <textarea
                value={acwNotes}
                onChange={(e) => setAcwNotes(e.target.value)}
                placeholder="Call notes — carried into wrap-up…"
                rows={3}
                aria-label="In-call notes"
                className="resize-none rounded-md border bg-background px-2 py-1.5 text-sm"
              />
              <select
                value={acwDisposition}
                onChange={(e) => setAcwDisposition(e.target.value)}
                aria-label="Disposition (early)"
                className="rounded-md border bg-background px-2 py-1.5 text-sm text-muted-foreground"
              >
                <option value="">Disposition (pick anytime)…</option>
                {DISPOSITIONS.map((d) => (
                  <option key={d} value={d}>
                    {d}
                  </option>
                ))}
              </select>
            </div>
          )}

          {/* Call / Hangup */}
          {status === "in-call" || status === "ringing" ? (
            <Button variant="destructive" onClick={handleHangup} className="w-full">
              Hang up
            </Button>
          ) : status !== "incoming" && status !== "wrap-up" ? (
            <Button
              onClick={handleCall}
              disabled={
                status === "connecting" ||
                !dialNumber.trim() ||
                availability === "offline" ||
                outboundMissing
              }
              className="w-full"
            >
              <Phone className="h-4 w-4" />
              {status === "connecting" ? "Connecting…" : "Call"}
            </Button>
          ) : null}

          {/* Inbound-only org: receiving works, dialing isn't in the plan. Shown
              only with the dial view — never under a live voice call. */}
          {outboundMissing &&
            status !== "in-call" &&
            status !== "ringing" &&
            status !== "incoming" &&
            status !== "wrap-up" && (
              <p className="text-center text-xs text-muted-foreground">
                Outbound calling is not part of your subscription — contact Konnexa
              </p>
            )}

          {availability === "offline" && status === "idle" && (
            <p className="text-center text-xs text-muted-foreground">
              Set status to Available to make or receive calls
            </p>
          )}

          {error && <p className="text-xs text-destructive">{error}</p>}
          {autoLogged && error && (
            <p className="text-xs text-muted-foreground">
              Logged as “No answer” ·{" "}
              <button
                type="button"
                className="underline hover:text-foreground"
                onClick={() => {
                  setAcwDisposition("No answer");
                  setAutoLogged(false);
                  setError(null);
                  setStatus("wrap-up");
                }}
              >
                Edit
              </button>
            </p>
          )}
          {status === "error" && (
            <Button variant="outline" onClick={handleRetry} className="w-full">
              Retry
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
