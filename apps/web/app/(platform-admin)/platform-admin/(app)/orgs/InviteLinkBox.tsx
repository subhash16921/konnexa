"use client";

import { useState } from "react";

export default function InviteLinkBox({ url }: { url: string }) {
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard unavailable (http / permissions) — leave the text selectable.
    }
  }

  return (
    <div
      style={{
        display: "flex",
        alignItems: "center",
        gap: 8,
        background: "#0a0c14",
        border: "1px solid #1c2038",
        borderRadius: 6,
        padding: "6px 8px",
      }}
    >
      <span
        style={{
          fontFamily: "ui-monospace, Menlo, monospace",
          fontSize: 11,
          color: "#9ca3af",
          overflow: "hidden",
          textOverflow: "ellipsis",
          whiteSpace: "nowrap",
          flex: 1,
        }}
        title={url}
      >
        {url}
      </span>
      <button
        onClick={copy}
        style={{
          background: copied ? "rgba(16,185,129,0.15)" : "#1c2038",
          color: copied ? "#10b981" : "#d1d5db",
          border: "none",
          borderRadius: 5,
          padding: "4px 10px",
          fontSize: 11,
          fontWeight: 500,
          cursor: "pointer",
          whiteSpace: "nowrap",
          transition: "background 0.15s, color 0.15s",
        }}
      >
        {copied ? "Copied ✓" : "Copy link"}
      </button>
    </div>
  );
}
