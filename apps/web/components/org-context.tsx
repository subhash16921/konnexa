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
  /** Org's pipeline vocabulary; defaults until /organizations/me resolves. */
  lifecycleStages: string[];
  /** True once the entitlements fetch has settled (success OR failure). Lets
   * background work (e.g. softphone device init) wait for a definitive map
   * without breaking fail-open: a failed load settles with `entitlements`
   * still null, and null always renders/behaves as fully granted. */
  entitlementsLoaded: boolean;
  /** Membership role of the signed-in user. Display state only (server
   * enforces) — `null` until /auth/me resolves; a failed load stays null and
   * the UI renders everything (fail-open, same rule as entitlements). */
  role: string | null;
  userId: string | null;
}

const OrgContext = createContext<OrgContextValue>({
  entitlements: null,
  lifecycleStages: ["lead", "prospect", "customer", "inactive"],
  entitlementsLoaded: false,
  role: null,
  userId: null,
});

const ROLE_RANK: Record<string, number> = {
  owner: 5,
  admin: 4,
  supervisor: 3,
  agent: 2,
  viewer: 1,
};

/** True when the role is loaded AND ranks below `min`. While the role is
 * unknown (null) this returns false — nothing hides on a flaky fetch. */
export function roleBelow(role: string | null, min: keyof typeof ROLE_RANK): boolean {
  if (!role) return false;
  return (ROLE_RANK[role] ?? 0) < ROLE_RANK[min];
}

const MESSAGING_SERVICES = [
  "sms:inbound",
  "sms:outbound",
  "whatsapp:inbound",
  "whatsapp:outbound",
] as const;

const OUTBOUND_MESSAGING_SERVICES = ["sms:outbound", "whatsapp:outbound"] as const;

export function OrgProvider({ children }: { children: React.ReactNode }) {
  const [entitlements, setEntitlements] = useState<Entitlements | null>(null);
  const [lifecycleStages, setLifecycleStages] = useState<string[]>([
    "lead",
    "prospect",
    "customer",
    "inactive",
  ]);
  const [entitlementsLoaded, setEntitlementsLoaded] = useState(false);
  const [role, setRole] = useState<string | null>(null);
  const [userId, setUserId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/auth/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((me: { role?: string; user_id?: string } | null) => {
        if (cancelled || !me) return;
        setRole(me.role ?? null);
        setUserId(me.user_id ?? null);
      })
      .catch(() => {
        // Leave null — UI shows everything; the server is the enforcer.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    let cancelled = false;
    fetch("/api/organizations/me")
      .then((r) => (r.ok ? r.json() : null))
      .then(
        (org: { entitlements?: Entitlements; lifecycle_stages?: string[] | null } | null) => {
          if (cancelled) return;
          if (org?.entitlements) setEntitlements(org.entitlements);
          if (org?.lifecycle_stages?.length) setLifecycleStages(org.lifecycle_stages);
          setEntitlementsLoaded(true);
        },
      )
      .catch(() => {
        // Leave null — UI shows everything; the server is the enforcer.
        if (!cancelled) setEntitlementsLoaded(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <OrgContext.Provider
      value={{ entitlements, lifecycleStages, entitlementsLoaded, role, userId }}
    >
      {children}
    </OrgContext.Provider>
  );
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

const VOICE_SERVICES = ["voice:inbound", "voice:outbound"] as const;

/** The single seam for "can this person use voice at all" — the softphone's
 * only gate. Today the answer is org-level (either voice service effective);
 * per-user voice privileges, when they land, become one extra condition here.
 * `null` → true: loading state never hides anything (the server enforces). */
export function canUseVoice(entitlements: Entitlements | null): boolean {
  return entitlements === null || VOICE_SERVICES.some((s) => entitlements[s] === true);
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
