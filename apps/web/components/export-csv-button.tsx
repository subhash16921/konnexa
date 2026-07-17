"use client";

import { Download } from "lucide-react";

import type { ReportsSummary } from "@/lib/api";

function csvEscape(v: string | number): string {
  const s = String(v);
  return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

/** Client-side CSV download of the report the page already holds — no extra API. */
export function ExportCsvButton({ report }: { report: ReportsSummary }) {
  function download() {
    const summary: [string, number][] = [
      ["Total conversations", report.total_conversations],
      ["Conversations open", report.conversations_open],
      ["Conversations resolved", report.conversations_resolved],
      ["Total calls", report.total_calls],
      ["Calls completed", report.calls_completed],
      ["Calls missed", report.calls_missed],
      ["Calls inbound", report.calls_inbound],
      ["Calls outbound", report.calls_outbound],
      ["Tasks open", report.tasks_open],
      ["Tasks completed", report.tasks_completed],
      ["Tasks high priority", report.tasks_high_priority],
      ["Messages sent", report.messages_sent],
      ["Messages received", report.messages_received],
    ];
    const lines = [
      `Konnexa ${report.scope === "personal" ? "personal activity" : "organisation"} report — last ${report.period_days} days`,
      "",
      "Metric,Value",
      ...summary.map(([k, v]) => `${csvEscape(k)},${v}`),
      "",
      "Date,Conversations",
      ...report.conversations_by_day.map((d) => `${d.date},${d.count}`),
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `konnexa-report-${report.scope === "personal" ? "personal-" : ""}${report.period_days}d-${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <button
      onClick={download}
      className="inline-flex items-center gap-1.5 rounded-md border border-input bg-background px-3 py-1.5 text-sm hover:bg-accent hover:text-accent-foreground"
    >
      <Download className="h-3.5 w-3.5" /> Export CSV
    </button>
  );
}
