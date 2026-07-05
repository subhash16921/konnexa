"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

interface Field {
  id: string;
  label: string;
  type: "text" | "email" | "password";
  placeholder?: string;
  hint?: string;
  pattern?: string;
  minLength?: number;
  maxLength?: number;
  required?: boolean;
}

// maxLength values mirror the API's Pydantic constraints (CreateOrgRequest in
// platform_admin.py) so the form can't submit something the API will 422 on.
const FIELDS: Field[] = [
  {
    id: "org_name",
    label: "Organisation name",
    type: "text",
    placeholder: "Acme Dental Group",
    maxLength: 180,
    required: true,
  },
  {
    id: "org_slug",
    label: "Slug",
    type: "text",
    placeholder: "acme-dental",
    hint: "Lowercase letters, numbers, hyphens only. Used in the URL.",
    pattern: "^[a-z0-9-]+$",
    maxLength: 100,
    required: true,
  },
  {
    id: "owner_full_name",
    label: "Owner name",
    type: "text",
    placeholder: "Dr. Jane Smith",
    maxLength: 180,
    required: true,
  },
  {
    id: "owner_email",
    label: "Owner email",
    type: "email",
    placeholder: "jane@acmedental.com",
    hint: "The invitation to set a password is sent here once the org is approved.",
    maxLength: 320,
    required: true,
  },
];

type FormValues = {
  org_name: string;
  org_slug: string;
  owner_full_name: string;
  owner_email: string;
  seat_limit: string;
  timezone: string;
};

const INITIAL: FormValues = {
  org_name: "",
  org_slug: "",
  owner_full_name: "",
  owner_email: "",
  seat_limit: "10",
  timezone: "Asia/Kolkata",
};

const TIMEZONES = [
  "Asia/Kolkata",
  "Asia/Dubai",
  "Asia/Singapore",
  "Asia/Tokyo",
  "Europe/London",
  "Europe/Berlin",
  "America/New_York",
  "America/Chicago",
  "America/Los_Angeles",
  "Australia/Sydney",
];

function slugify(name: string) {
  return name
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

export default function NewOrgPage() {
  const router = useRouter();
  const [values, setValues] = useState<FormValues>(INITIAL);
  // Tracks whether the user has typed into the Slug field directly, so the
  // auto-derive-from-name behavior only ever applies before that happens —
  // otherwise it would overwrite a manual edit on the very next keystroke.
  const [slugEdited, setSlugEdited] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<{ owner_email: string; org_name: string } | null>(null);
  const [loading, setLoading] = useState(false);

  function set(field: keyof FormValues, value: string) {
    if (field === "org_slug") setSlugEdited(true);
    setValues((v) => {
      const next = { ...v, [field]: value };
      if (field === "org_name" && !slugEdited) {
        next.org_slug = slugify(value);
      }
      return next;
    });
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);

    try {
      const res = await fetch("/api/platform-admin/orgs", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...values,
          seat_limit: parseInt(values.seat_limit, 10),
        }),
      });

      const data = (await res.json()) as {
        detail?: string;
        error?: string;
        org?: { name: string };
        owner_email?: string;
      };

      if (!res.ok) {
        setError(data.detail ?? data.error ?? "Failed to create organisation");
        return;
      }

      setSuccess({
        owner_email: data.owner_email ?? values.owner_email,
        org_name: data.org?.name ?? values.org_name,
      });
      setValues(INITIAL);
      setSlugEdited(false);
    } catch {
      setError("Could not reach the server");
    } finally {
      setLoading(false);
    }
  }

  if (success) {
    return (
      <div className="pa-page">
        <div className="pa-success-card">
          <div className="pa-success-icon">✓</div>
          <h2>Organisation created</h2>
          <p>
            <strong>{success.org_name}</strong> is pending approval. Once approved, the owner
            receives an invitation to set their password — no credentials to share manually.
          </p>
          <div className="pa-cred-box">
            <div className="pa-cred-row">
              <span className="pa-cred-label">Owner</span>
              <span className="pa-cred-value">{success.owner_email}</span>
            </div>
            <div className="pa-cred-row">
              <span className="pa-cred-label">Next step</span>
              <span className="pa-cred-value">Approve the org to send the invite</span>
            </div>
          </div>
          <div className="pa-success-actions">
            <button className="pa-btn-primary" onClick={() => setSuccess(null)}>
              Create another
            </button>
            <button className="pa-btn-secondary" onClick={() => router.push("/platform-admin/orgs")}>
              View all orgs
            </button>
          </div>
        </div>

        <style>{successStyles}</style>
      </div>
    );
  }

  return (
    <div className="pa-page">
      <div className="pa-page-header">
        <div>
          <h1 className="pa-page-title">New client organisation</h1>
          <p className="pa-page-sub">
            Creates the org and owner account. Twilio provisioning starts once the org is
            approved.
          </p>
        </div>
      </div>

      <form onSubmit={handleSubmit} className="pa-form">
        <div className="pa-form-section">
          <h2 className="pa-section-title">Organisation</h2>
          <div className="pa-fields">
            {FIELDS.slice(0, 2).map((f) => (
              <div className="pa-field" key={f.id}>
                <label htmlFor={f.id}>{f.label}</label>
                <input
                  id={f.id}
                  type={f.type}
                  value={values[f.id as keyof FormValues]}
                  onChange={(e) => set(f.id as keyof FormValues, e.target.value)}
                  placeholder={f.placeholder}
                  pattern={f.pattern}
                  minLength={f.minLength}
                  maxLength={f.maxLength}
                  required={f.required}
                />
                {f.hint && <span className="pa-hint">{f.hint}</span>}
              </div>
            ))}
            <div className="pa-field-row">
              <div className="pa-field">
                <label htmlFor="seat_limit">Seat limit</label>
                <input
                  id="seat_limit"
                  type="number"
                  min="1"
                  max="1000"
                  value={values.seat_limit}
                  onChange={(e) => set("seat_limit", e.target.value)}
                  required
                />
              </div>
              <div className="pa-field">
                <label htmlFor="timezone">Timezone</label>
                <select
                  id="timezone"
                  value={values.timezone}
                  onChange={(e) => set("timezone", e.target.value)}
                >
                  {TIMEZONES.map((tz) => (
                    <option key={tz} value={tz}>{tz}</option>
                  ))}
                </select>
              </div>
            </div>
          </div>
        </div>

        <div className="pa-form-divider" />

        <div className="pa-form-section">
          <h2 className="pa-section-title">Owner account</h2>
          <p className="pa-section-desc">This person will be the org owner. They set their own password via a single-use invite link issued when the org is approved.</p>
          <div className="pa-fields">
            {FIELDS.slice(2).map((f) => (
              <div className="pa-field" key={f.id}>
                <label htmlFor={f.id}>{f.label}</label>
                <input
                  id={f.id}
                  type={f.type}
                  value={values[f.id as keyof FormValues]}
                  onChange={(e) => set(f.id as keyof FormValues, e.target.value)}
                  placeholder={f.placeholder}
                  minLength={f.minLength}
                  maxLength={f.maxLength}
                  required={f.required}
                />
                {f.hint && <span className="pa-hint">{f.hint}</span>}
              </div>
            ))}
          </div>
        </div>

        {error && <div className="pa-error">{error}</div>}

        <div className="pa-form-footer">
          <button type="submit" className="pa-btn-primary" disabled={loading}>
            {loading ? "Creating…" : "Create organisation"}
          </button>
        </div>
      </form>

      <style>{formStyles}</style>
    </div>
  );
}

const formStyles = `
  .pa-page { max-width: 640px; }
  .pa-page-header { margin-bottom: 28px; }
  .pa-page-title { font-size: 22px; font-weight: 600; color: #f1f2f6; margin: 0 0 4px; }
  .pa-page-sub { font-size: 13px; color: #6b7280; margin: 0; }
  .pa-form {
    background: #141720;
    border: 1px solid #1c2038;
    border-radius: 12px;
    overflow: hidden;
  }
  .pa-form-section { padding: 24px 28px; }
  .pa-form-divider { height: 1px; background: #1c2038; }
  .pa-section-title {
    font-size: 13px;
    font-weight: 600;
    color: #9ca3af;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    margin: 0 0 16px;
  }
  .pa-section-desc { font-size: 12px; color: #6b7280; margin: -10px 0 16px; }
  .pa-fields { display: flex; flex-direction: column; gap: 14px; }
  .pa-field-row { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
  .pa-field { display: flex; flex-direction: column; gap: 6px; }
  .pa-field label { font-size: 12px; font-weight: 500; color: #9ca3af; }
  .pa-field input, .pa-field select {
    background: #0a0c14;
    border: 1px solid #2d3148;
    border-radius: 7px;
    padding: 9px 12px;
    font-size: 13px;
    color: #f1f2f6;
    outline: none;
    width: 100%;
    transition: border-color 0.15s;
    -webkit-appearance: none;
  }
  .pa-field input:focus, .pa-field select:focus { border-color: #4f72f8; }
  .pa-field input::placeholder { color: #4b5563; }
  .pa-hint { font-size: 11px; color: #4b5563; }
  .pa-error {
    margin: 0 28px;
    background: rgba(239,68,68,0.1);
    border: 1px solid rgba(239,68,68,0.25);
    border-radius: 6px;
    padding: 9px 12px;
    font-size: 13px;
    color: #f87171;
  }
  .pa-form-footer { padding: 20px 28px; border-top: 1px solid #1c2038; }
  .pa-btn-primary {
    display: inline-block;
    background: #4f72f8;
    color: #fff;
    border: none;
    border-radius: 7px;
    padding: 9px 20px;
    font-size: 13px;
    font-weight: 500;
    cursor: pointer;
    text-decoration: none;
    transition: background 0.15s, opacity 0.15s;
  }
  .pa-btn-primary:hover:not(:disabled) { background: #3d5ee0; }
  .pa-btn-primary:disabled { opacity: 0.55; cursor: not-allowed; }
`;

const successStyles = `
  .pa-page { max-width: 520px; }
  .pa-success-card {
    background: #141720;
    border: 1px solid #1c2038;
    border-radius: 12px;
    padding: 36px 32px;
    text-align: center;
  }
  .pa-success-icon {
    width: 44px;
    height: 44px;
    background: rgba(16,185,129,0.15);
    color: #10b981;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 20px;
    font-weight: 700;
    margin: 0 auto 20px;
  }
  .pa-success-card h2 { font-size: 18px; font-weight: 600; color: #f1f2f6; margin: 0 0 8px; }
  .pa-success-card p { font-size: 13px; color: #9ca3af; margin: 0 0 20px; }
  .pa-success-card strong { color: #f1f2f6; }
  .pa-cred-box {
    background: #0a0c14;
    border: 1px solid #1c2038;
    border-radius: 8px;
    padding: 14px 16px;
    text-align: left;
    margin-bottom: 24px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .pa-cred-row { display: flex; gap: 12px; align-items: baseline; }
  .pa-cred-label { font-size: 11px; color: #6b7280; min-width: 72px; flex-shrink: 0; }
  .pa-cred-value { font-size: 12px; color: #d1d5db; font-family: ui-monospace, Menlo, monospace; word-break: break-all; }
  .pa-success-actions { display: flex; gap: 10px; justify-content: center; }
  .pa-btn-primary {
    background: #4f72f8;
    color: #fff;
    border: none;
    border-radius: 7px;
    padding: 9px 16px;
    font-size: 13px;
    font-weight: 500;
    cursor: pointer;
    transition: background 0.15s;
  }
  .pa-btn-primary:hover { background: #3d5ee0; }
  .pa-btn-secondary {
    background: transparent;
    color: #9ca3af;
    border: 1px solid #2d3148;
    border-radius: 7px;
    padding: 9px 16px;
    font-size: 13px;
    font-weight: 500;
    cursor: pointer;
    transition: color 0.12s, border-color 0.12s;
  }
  .pa-btn-secondary:hover { color: #d1d5db; border-color: #4b5563; }
`;
