"use client";

import { createContext, useContext, useEffect, useState } from "react";

/** Effective service grants for the current org, keyed by service id
 * (`sms:outbound`, `whatsapp:inbound`, …, `ai_assist`).
 *
 * Display state only — the server enforces entitlements at every action
 * boundary (AD-3). `null` means "not loaded yet / failed to load": consumers
 * must render everything in that state (fail-open UI; the API still denies).
 */
export type Entitlements = Record<string, boolean>;

interface OrgContextValue {
  entitlements: Entitlements | null;
}

const OrgContext = createContext<OrgContextValue>({ entitlements: null });

const MESSAGING_SERVICES = [
  "sms:inbound",
  "sms:outbound",
  "whatsapp:inbound",
  "whatsapp:outbound",
] as const;

const OUTBOUND_MESSAGING_SERVICES = ["sms:outbound", "whatsapp:outbound"] as const;

export function OrgProvider({ children }: { children: React.ReactNode }) {
  const [entitlements, setEntitlements] = useState<Entitlements | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/organizations/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((org: { entitlements?: Entitlements } | null) => {
        if (!cancelled && org?.entitlements) setEntitlements(org.entitlements);
      })
      .catch(() => {
        // Leave null — UI shows everything; the server is the enforcer.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return <OrgContext.Provider value={{ entitlements }}>{children}</OrgContext.Provider>;
}

export function useOrg(): OrgContextValue {
  return useContext(OrgContext);
}

/** True only when entitlements are loaded AND the service is not effective.
 * Loading state never hides or disables anything. */
export function isServiceMissing(entitlements: Entitlements | null, service: string): boolean {
  return entitlements !== null && entitlements[service] !== true;
}

/** Loaded and no messaging service at all — the whole Inbox is irrelevant. */
export function hasNoMessaging(entitlements: Entitlements | null): boolean {
  return entitlements !== null && MESSAGING_SERVICES.every((s) => entitlements[s] !== true);
}

/** Loaded and nothing can be sent — gates "New conversation". */
export function hasNoOutboundMessaging(entitlements: Entitlements | null): boolean {
  return (
    entitlements !== null && OUTBOUND_MESSAGING_SERVICES.every((s) => entitlements[s] !== true)
  );
}

export const CHANNEL_LABELS: Record<string, string> = {
  sms: "SMS",
  whatsapp: "WhatsApp",
  voice: "Voice",
};

/** The AC-mandated upgrade prompt, e.g. "SMS is not part of your subscription — contact Konnexa". */
export function upgradePrompt(channel: string): string {
  return `${CHANNEL_LABELS[channel] ?? channel} is not part of your subscription — contact Konnexa`;
}
