"use client";

import { useEffect } from "react";

type Shortcuts = Partial<Record<string, (e: KeyboardEvent) => void>>;

export function useKeyboard(shortcuts: Shortcuts, enabled = true) {
  useEffect(() => {
    if (!enabled) return;
    function handler(e: KeyboardEvent) {
      const target = e.target as HTMLElement;
      const inInput =
        target.tagName === "INPUT" ||
        target.tagName === "TEXTAREA" ||
        target.isContentEditable;
      const fn = shortcuts[e.key];
      if (!fn) return;
      if (inInput && e.key !== "Escape") return;
      fn(e);
    }
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [shortcuts, enabled]);
}
