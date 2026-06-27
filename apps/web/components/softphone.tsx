"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { Call, Device } from "@twilio/voice-sdk";
import { ChevronDown, ChevronUp, Phone } from "lucide-react";

import { useSoftphone } from "@/components/softphone-context";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type PhoneStatus = "idle" | "connecting" | "ringing" | "in-call" | "incoming" | "error";
type AvailabilityStatus = "available" | "busy" | "break" | "offline";

const AVAILABILITY_DOT: Record<AvailabilityStatus, string> = {
  available: "bg-emerald-500",
  busy: "bg-orange-500",
  break: "bg-orange-400",
  offline: "bg-slate-400",
};

// Not-Ready reason codes (AUX codes) shown when an agent goes on Break.
// Kept to 5, activity-specific and respectful, per CCaaS best practice.
const NOT_READY_REASONS = ["Lunch", "Meeting", "Training", "Personal", "Short break"] as const;

export function Softphone() {
  const { collapsed, setCollapsed, pendingDial, clearPendingDial, notifyCallEnded } =
    useSoftphone();

  const deviceRef = useRef<Device | null>(null);
  const callRef = useRef<Call | null>(null);

  const [status, setStatus] = useState<PhoneStatus>("idle");
  const [dialNumber, setDialNumber] = useState("");
  const [activeContact, setActiveContact] = useState<string | undefined>(undefined);
  const [duration, setDuration] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [incomingFrom, setIncomingFrom] = useState<string | null>(null);
  const [availability, setAvailability] = useState<AvailabilityStatus>("offline");
  const [availabilityReason, setAvailabilityReason] = useState<string | null>(null);
  const [pendingAvailability, setPendingAvailability] = useState<AvailabilityStatus | null>(null);
  const [showReasonPicker, setShowReasonPicker] = useState(false);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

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
    if (status === "incoming" || status === "ringing" || status === "in-call") {
      setCollapsed(false);
    }
  }, [status, setCollapsed]);

  const initDevice = useCallback(async () => {
    const { Device: TwilioDevice } = await import("@twilio/voice-sdk");

    const res = await fetch("/api/voice/token");
    if (!res.ok) {
      setError("Could not fetch voice token");
      setStatus("error");
      return null;
    }
    const { token } = await res.json();

    const device = new TwilioDevice(token, { logLevel: "warn" });

    device.on("error", (err: Error) => {
      setError(err.message);
      setStatus("error");
      stopTimer();
    });

    // Handle incoming calls
    device.on("incoming", (call: Call) => {
      callRef.current = call;
      setIncomingFrom(call.parameters?.From ?? "Unknown");
      setActiveContact(call.parameters?.From ?? "Incoming");
      setStatus("incoming");

      call.on("disconnect", () => {
        setStatus("idle");
        stopTimer();
        callRef.current = null;
        setActiveContact(undefined);
        notifyCallEnded();
      });
      call.on("cancel", () => {
        setStatus("idle");
        callRef.current = null;
        setIncomingFrom(null);
      });
    });

    await device.register();
    deviceRef.current = device;
    return device;
  }, [notifyCallEnded, stopTimer]);

  // Register the device when the agent goes available; tear down when offline.
  useEffect(() => {
    if (availability === "available" && !deviceRef.current) {
      initDevice();
    }
    if (availability === "offline" && deviceRef.current) {
      deviceRef.current.destroy();
      deviceRef.current = null;
    }
  }, [availability, initDevice]);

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
      setStatus("connecting");

      const device = deviceRef.current ?? (await initDevice());
      if (!device) return;

      try {
        const call = await device.connect({ params: { To: to } });
        callRef.current = call;

        call.on("ringing", () => setStatus("ringing"));
        call.on("accept", () => {
          setStatus("in-call");
          startTimer();
          // Record the call so it shows in history — best-effort.
          void fetch("/api/voice/calls", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ to_number: to, twilio_call_sid: call.parameters?.CallSid }),
          }).catch(() => {});
        });
        call.on("disconnect", () => {
          setStatus("idle");
          stopTimer();
          callRef.current = null;
          setDialNumber("");
          setActiveContact(undefined);
          notifyCallEnded();
        });
        call.on("error", (err: Error) => {
          setError(err.message);
          setStatus("error");
          stopTimer();
        });
      } catch (err) {
        setError(err instanceof Error ? err.message : "Call failed");
        setStatus("error");
      }
    },
    [initDevice, startTimer, stopTimer, notifyCallEnded],
  );

  const handleCall = () => void dial(dialNumber);

  // Click-to-call from elsewhere (Contacts "Call", Calls "Call back"): expand,
  // prefill, and dial immediately when the agent can. Never interrupt a live call.
  useEffect(() => {
    if (!pendingDial || status !== "idle") return;
    const { number, contactName } = pendingDial;
    setDialNumber(number);
    setActiveContact(contactName);
    clearPendingDial();
    setCollapsed(false);
    if (availability !== "offline") void dial(number);
  }, [pendingDial, status, clearPendingDial, setCollapsed, availability, dial]);

  const handleAccept = () => {
    callRef.current?.accept();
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
    callRef.current?.disconnect();
    deviceRef.current?.disconnectAll();
    setStatus("idle");
    stopTimer();
    notifyCallEnded();
  };

  const statusLabel: Record<PhoneStatus, string> = {
    idle: "Ready",
    connecting: "Connecting…",
    ringing: "Ringing…",
    "in-call": formatDuration(duration),
    incoming: "Incoming call",
    error: "Error",
  };

  const statusTone: Record<PhoneStatus, "slate" | "cyan" | "emerald" | "rose" | "orange"> = {
    idle: "slate",
    connecting: "cyan",
    ringing: "orange",
    "in-call": "emerald",
    incoming: "orange",
    error: "rose",
  };

  // The header badge shows the EFFECTIVE state: the call state while on a call
  // ("On call" + timer), otherwise the agent's presence — never the ambiguous
  // line-idle "Ready".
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
  const headerLabel =
    status === "error"
      ? "Error"
      : status === "in-call"
        ? `On call ${formatDuration(duration)}`
        : onCall
          ? statusLabel[status]
          : presenceLabel;
  const headerTone =
    status === "error"
      ? "rose"
      : onCall
        ? "cyan"
        : availability === "available"
          ? "emerald"
          : availability === "break"
            ? "orange"
            : "slate";
  const headerDot = onCall ? "bg-cyan-500" : AVAILABILITY_DOT[availability];

  return (
    <div className="fixed bottom-4 right-4 z-50 w-72 overflow-hidden rounded-xl border bg-card shadow-lg">
      {/* Header — always visible (presence + call status), per embedded-softphone standard */}
      <button
        onClick={() => setCollapsed(!collapsed)}
        className="flex w-full items-center justify-between gap-2 border-b px-3 py-2 text-left hover:bg-muted/40"
        aria-label={collapsed ? "Expand softphone" : "Collapse softphone"}
      >
        <div className="flex min-w-0 items-center gap-2">
          <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${headerDot}`} />
          <span className="truncate text-sm font-semibold">{activeContact ?? "Softphone"}</span>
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

      {!collapsed && (
        <div className="flex flex-col gap-3 p-3">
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

          {/* Dial pad */}
          {status !== "in-call" && status !== "ringing" && status !== "incoming" && (
            <Input
              type="tel"
              placeholder="+1 (555) 000-0000"
              value={dialNumber}
              onChange={(e) => setDialNumber(e.target.value)}
              disabled={status === "connecting"}
              className="font-mono"
            />
          )}

          {/* Call / Hangup */}
          {status === "in-call" || status === "ringing" ? (
            <Button variant="destructive" onClick={handleHangup} className="w-full">
              Hang up
            </Button>
          ) : status !== "incoming" ? (
            <Button
              onClick={handleCall}
              disabled={status === "connecting" || !dialNumber.trim() || availability === "offline"}
              className="w-full"
            >
              <Phone className="h-4 w-4" />
              {status === "connecting" ? "Connecting…" : "Call"}
            </Button>
          ) : null}

          {availability === "offline" && status === "idle" && (
            <p className="text-center text-xs text-muted-foreground">
              Set status to Available to make or receive calls
            </p>
          )}

          {error && <p className="text-xs text-destructive">{error}</p>}
        </div>
      )}
    </div>
  );
}
