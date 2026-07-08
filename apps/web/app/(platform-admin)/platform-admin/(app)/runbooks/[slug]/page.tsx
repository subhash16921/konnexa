import fs from "node:fs";
import path from "node:path";

import { marked } from "marked";
import Link from "next/link";
import { notFound } from "next/navigation";

// India onboarding runbooks (Story 4.2, FR-13) served in-console: platform
// staff must not need GitHub repo access to operate. Content is bundled from
// apps/web/content/runbooks (synced copies of docs/onboarding/*). This page
// sits under the server-side cookie-gated platform-admin layout.

const RUNBOOKS: Record<string, string> = {
  "dlt-runbook": "DLT Registration (India SMS)",
  "whatsapp-sender-runbook": "WhatsApp Sender (Twilio + Meta)",
  "number-procurement-india": "India Number Procurement (Twilio)",
};

export function generateStaticParams() {
  return Object.keys(RUNBOOKS).map((slug) => ({ slug }));
}

export default async function RunbookPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  if (!(slug in RUNBOOKS)) notFound();

  const file = path.join(process.cwd(), "content", "runbooks", `${slug}.md`);
  let markdown: string;
  try {
    markdown = fs.readFileSync(file, "utf-8");
  } catch {
    notFound();
  }

  const html = await marked.parse(markdown);

  return (
    <div style={{ maxWidth: "860px" }}>
      <p style={{ marginBottom: "1rem" }}>
        <Link href="/platform-admin/orgs">← Back to orgs</Link>
        <span style={{ margin: "0 0.5rem", color: "var(--pa-muted, #64748B)" }}>·</span>
        {Object.entries(RUNBOOKS).map(([s, label], i) => (
          <span key={s}>
            {i > 0 && <span style={{ margin: "0 0.35rem" }}>·</span>}
            {s === slug ? (
              <strong>{label}</strong>
            ) : (
              <Link href={`/platform-admin/runbooks/${s}`}>{label}</Link>
            )}
          </span>
        ))}
      </p>
      <article
        className="pa-runbook"
        // Trusted content: our own repo markdown rendered server-side — no
        // user input reaches this page.
        dangerouslySetInnerHTML={{ __html: html }}
      />
      <style
        dangerouslySetInnerHTML={{
          __html: `
            .pa-runbook { line-height: 1.65; font-size: 14.5px; }
            .pa-runbook h1 { font-size: 1.5rem; margin: 0 0 1rem; }
            .pa-runbook h2 { font-size: 1.15rem; margin: 1.75rem 0 0.6rem; }
            .pa-runbook h3 { font-size: 1rem; margin: 1.25rem 0 0.5rem; }
            .pa-runbook p, .pa-runbook ul, .pa-runbook ol { margin: 0 0 0.75rem; }
            .pa-runbook ul, .pa-runbook ol { padding-left: 1.4rem; }
            .pa-runbook li { margin-bottom: 0.3rem; }
            .pa-runbook blockquote { border-left: 3px solid #F59E0B; background: rgba(245,158,11,0.08); padding: 0.6rem 0.9rem; margin: 0 0 1rem; border-radius: 6px; }
            .pa-runbook table { border-collapse: collapse; width: 100%; margin: 0 0 1rem; font-size: 13.5px; display: block; overflow-x: auto; }
            .pa-runbook th, .pa-runbook td { border: 1px solid rgba(100,116,139,0.35); padding: 6px 10px; text-align: left; }
            .pa-runbook code { background: rgba(100,116,139,0.15); padding: 1px 5px; border-radius: 4px; font-size: 0.9em; }
            .pa-runbook a { text-decoration: underline; }
          `,
        }}
      />
    </div>
  );
}
