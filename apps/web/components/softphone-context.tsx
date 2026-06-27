"use client";

import { createContext, useCallback, useContext, useState } from "react";

interface PendingDial {
  number: string;
  contactName?: string;
}

interface SoftphoneContextValue {
  /** Collapsed (compact bar) vs expanded (full panel). */
  collapsed: boolean;
  setCollapsed: (v: boolean) => void;
  /** A dial request from elsewhere (Call / Call back) — consumed by the widget. */
  pendingDial?: PendingDial;
  requestDial: (number: string, contactName?: string) => void;
  clearPendingDial: () => void;
  /** Bumped whenever a call ends, so views (e.g. Calls) can refresh history. */
  callEndedAt: number;
  notifyCallEnded: () => void;
}

const SoftphoneContext = createContext<SoftphoneContextValue | null>(null);

export function SoftphoneProvider({ children }: { children: React.ReactNode }) {
  const [collapsed, setCollapsed] = useState(true);
  const [pendingDial, setPendingDial] = useState<PendingDial | undefined>(undefined);
  const [callEndedAt, setCallEndedAt] = useState(0);

  const requestDial = useCallback((number: string, contactName?: string) => {
    setPendingDial({ number, contactName });
    setCollapsed(false);
  }, []);

  const clearPendingDial = useCallback(() => setPendingDial(undefined), []);
  const notifyCallEnded = useCallback(() => setCallEndedAt(Date.now()), []);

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
