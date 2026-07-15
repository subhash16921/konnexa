"use client";

/**
 * Browser notifications + audio cues for events an agent must not miss
 * (ringing calls, new inbound messages) while the tab is backgrounded.
 *
 * Design constraints:
 *  - Permission can only be requested from a user gesture — the app-shell bell
 *    button is that gesture. Until granted we fall back to sound only (audio
 *    is allowed after any prior interaction with the page).
 *  - Preference lives in localStorage; default ON so the first bell click
 *    (permission grant) is the only setup an agent ever does.
 *  - Sounds are synthesised with WebAudio — no audio assets to ship.
 */

const PREF_KEY = "konnexa.notifications";

export function notificationsEnabled(): boolean {
  if (typeof window === "undefined") return false;
  return window.localStorage.getItem(PREF_KEY) !== "off";
}

export function setNotificationsEnabled(on: boolean): void {
  window.localStorage.setItem(PREF_KEY, on ? "on" : "off");
}

export function permissionState(): NotificationPermission | "unsupported" {
  if (typeof window === "undefined" || !("Notification" in window)) return "unsupported";
  return Notification.permission;
}

export async function requestPermission(): Promise<NotificationPermission | "unsupported"> {
  if (typeof window === "undefined" || !("Notification" in window)) return "unsupported";
  if (Notification.permission === "default") {
    return Notification.requestPermission();
  }
  return Notification.permission;
}

/** Show a notification (if enabled + permitted). Clicking focuses the app. */
export function notify(title: string, body: string, tag?: string): void {
  if (!notificationsEnabled()) return;
  if (permissionState() !== "granted") return;
  // Suppress when the user is already looking at the app.
  if (document.visibilityState === "visible" && document.hasFocus()) return;
  try {
    const n = new Notification(title, { body, tag, icon: "/favicon.ico" });
    n.onclick = () => {
      window.focus();
      n.close();
    };
  } catch {
    // Some browsers (mobile) require a ServiceWorker — fail silently.
  }
}

let audioCtx: AudioContext | null = null;

function ctx(): AudioContext | null {
  if (typeof window === "undefined") return null;
  try {
    audioCtx ??= new AudioContext();
    if (audioCtx.state === "suspended") void audioCtx.resume();
    return audioCtx;
  } catch {
    return null;
  }
}

function tone(freq: number, start: number, duration: number, volume = 0.08): void {
  const c = ctx();
  if (!c) return;
  const osc = c.createOscillator();
  const gain = c.createGain();
  osc.type = "sine";
  osc.frequency.value = freq;
  gain.gain.setValueAtTime(0, c.currentTime + start);
  gain.gain.linearRampToValueAtTime(volume, c.currentTime + start + 0.02);
  gain.gain.linearRampToValueAtTime(0, c.currentTime + start + duration);
  osc.connect(gain).connect(c.destination);
  osc.start(c.currentTime + start);
  osc.stop(c.currentTime + start + duration + 0.05);
}

/** Two-tone chirp for a new inbound message. */
export function playMessageChirp(): void {
  if (!notificationsEnabled()) return;
  tone(880, 0, 0.1);
  tone(1175, 0.12, 0.14);
}

/** Classic dual-tone ring burst for an incoming call (call repeatedly while ringing). */
export function playRingBurst(): void {
  if (!notificationsEnabled()) return;
  tone(440, 0, 0.35, 0.1);
  tone(480, 0, 0.35, 0.1);
  tone(440, 0.45, 0.35, 0.1);
  tone(480, 0.45, 0.35, 0.1);
}
