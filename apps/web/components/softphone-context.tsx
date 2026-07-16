"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";

import { notify, playRingBurst } from "@/lib/notifications";

interface PendingDial {
  number: string;
  contactName?: string;
  contactId?: string;
}

interface SoftphoneContextValue {
  collapsed: boolean;
  setCollapsed: (v: boolean) => void;
  pendingDial?: PendingDial;
  requestDial: (number: string, contactName?: string, contactId?: string) => void;
  clearPendingDial: () => void;
  callEndedAt: number;
  notifyCallEnded: () => void;
  /** Call record ID for the most recent inbound call — used to enter ACW after hang-up. */
  inboundCallId: string | null;
  clearInboundCallId: () => void;
}

const SoftphoneContext = createContext<SoftphoneContextValue | null>(null);

export function SoftphoneProvider({ children }: { children: React.ReactNode }) {
  const [collapsed, setCollapsed] = useState(true);
  const [pendingDial, setPendingDial] = useState<PendingDial | undefined>(undefined);
  const [callEndedAt, setCallEndedAt] = useState(0);
  const [inboundCallId, setInboundCallId] = useState<string | null>(null);

  // Watch the org's call SSE stream. When an inbound call enters "ringing" state
  // (created by the server when routing to this agent), capture the call ID so the
  // softphone can submit ACW disposition after hang-up.
  useEffect(() => {
    const es = new EventSource("/api/voice/calls/stream");
    es.onmessage = (e) => {
      try {
        const call = JSON.parse(e.data as string) as {
          id: string;
          direction: string;
          status: string;
        };
        if (call.direction === "inbound" && call.status === "ringing") {
          setInboundCallId(call.id);
          // Agents miss calls when the tab is backgrounded — ring + notify.
          playRingBurst();
          notify("Incoming call", "A caller is ringing in Konnexa — click to answer.", call.id);
        }
      } catch {
        // ignore keepalive / malformed frames
      }
    };
    return () => es.close();
  }, []);

  const requestDial = useCallback(
    (number: string, contactName?: string, contactId?: string) => {
      setPendingDial({ number, contactName, contactId });
      setCollapsed(false);
    },
    [],
  );

  const clearPendingDial = useCallback(() => setPendingDial(undefined), []);
  const notifyCallEnded = useCallback(() => setCallEndedAt(Date.now()), []);
  const clearInboundCallId = useCallback(() => setInboundCallId(null), []);

  return (
    <SoftphoneContext.Provider
      value={{
        collapsed,
        setCollapsed,
        pendingDial,
        requestDial,
        clearPendingDial,
        callEndedAt,
        notifyCallEnded,
        inboundCallId,
        clearInboundCallId,
      }}
    >
      {children}
    </SoftphoneContext.Provider>
  );
}

export function useSoftphone(): SoftphoneContextValue {
  const ctx = useContext(SoftphoneContext);
  if (!ctx) throw new Error("useSoftphone must be used within a SoftphoneProvider");
  return ctx;
}
