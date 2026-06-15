"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import type { Call, Device } from "@twilio/voice-sdk";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

type PhoneStatus = "idle" | "connecting" | "ringing" | "in-call" | "error";

interface SoftphoneProps {
  toNumber?: string;
  contactName?: string;
  onCallEnd?: () => void;
}

export function Softphone({ toNumber, contactName, onCallEnd }: SoftphoneProps) {
  const deviceRef = useRef<Device | null>(null);
  const callRef = useRef<Call | null>(null);

  const [status, setStatus] = useState<PhoneStatus>("idle");
  const [dialNumber, setDialNumber] = useState(toNumber ?? "");
  const [duration, setDuration] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const stopTimer = () => {
    if (timerRef.current) clearInterval(timerRef.current);
    timerRef.current = null;
  };

  const startTimer = () => {
    setDuration(0);
    timerRef.current = setInterval(() => setDuration((d) => d + 1), 1000);
  };

  const formatDuration = (s: number) => {
    const m = Math.floor(s / 60).toString().padStart(2, "0");
    const sec = (s % 60).toString().padStart(2, "0");
    return `${m}:${sec}`;
  };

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
    deviceRef.current = device;
    return device;
  }, []);

  useEffect(() => {
    return () => {
      stopTimer();
      deviceRef.current?.destroy();
    };
  }, []);

  const handleCall = async () => {
    if (!dialNumber.trim()) return;
    setError(null);
    setStatus("connecting");

    const device = deviceRef.current ?? (await initDevice());
    if (!device) return;

    try {
      const call = await device.connect({
        params: { To: dialNumber.trim() },
      });
      callRef.current = call;

      call.on("ringing", () => setStatus("ringing"));
      call.on("accept", () => {
        setStatus("in-call");
        startTimer();
      });
      call.on("disconnect", () => {
        setStatus("idle");
        stopTimer();
        callRef.current = null;
        onCallEnd?.();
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
  };

  const handleHangup = () => {
    callRef.current?.disconnect();
    deviceRef.current?.disconnectAll();
    setStatus("idle");
    stopTimer();
    onCallEnd?.();
  };

  const statusBadge: Record<PhoneStatus, { label: string; tone: "slate" | "cyan" | "emerald" | "rose" | "orange" }> = {
    idle: { label: "Ready", tone: "slate" },
    connecting: { label: "Connecting…", tone: "cyan" },
    ringing: { label: "Ringing…", tone: "orange" },
    "in-call": { label: formatDuration(duration), tone: "emerald" },
    error: { label: "Error", tone: "rose" },
  };

  const { label, tone } = statusBadge[status];

  return (
    <div className="flex flex-col gap-3 rounded-xl border bg-card p-4 shadow-sm">
      <div className="flex items-center justify-between">
        <span className="text-sm font-semibold">{contactName ?? "Softphone"}</span>
        <Badge tone={tone}>{label}</Badge>
      </div>

      {status !== "in-call" && status !== "ringing" && (
        <Input
          type="tel"
          placeholder="+1 (555) 000-0000"
          value={dialNumber}
          onChange={(e) => setDialNumber(e.target.value)}
          disabled={status === "connecting"}
          className="font-mono"
        />
      )}

      {status === "in-call" || status === "ringing" ? (
        <Button variant="destructive" onClick={handleHangup} className="w-full">
          Hang up
        </Button>
      ) : (
        <Button
          onClick={handleCall}
          disabled={status === "connecting" || !dialNumber.trim()}
          className="w-full"
        >
          {status === "connecting" ? "Connecting…" : "Call"}
        </Button>
      )}

      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}
