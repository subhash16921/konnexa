"use client";

import { useState } from "react";

export default function PlatformForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const res = await fetch("/api/platform-admin/forgot-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email }),
      });
      if (!res.ok) {
        setError("Something went wrong — try again");
        return;
      }
      setSent(true);
    } catch {
      setError("Could not reach the server");
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="pa-login-root">
      <div className="pa-login-card">
        <div className="pa-login-logo">
          <span className="pa-logo-mark">K</span>
          <span className="pa-logo-label">Konnexa Platform</span>
        </div>
        <div className="pa-login-header">
          <h1>Reset your password</h1>
          <p>We&apos;ll email you a single-use reset link (expires in 1 hour)</p>
        </div>

        {sent ? (
          <p className="pa-success">
            If an account exists for <strong>{email}</strong>, a reset link is on its way.
          </p>
        ) : (
          <form onSubmit={handleSubmit} className="pa-login-form">
            <div className="pa-field">
              <label htmlFor="email">Email</label>
              <input
                id="email"
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                placeholder="you@konnexa.com"
                autoFocus
              />
            </div>
            {error && <div className="pa-error">{error}</div>}
            <button type="submit" className="pa-btn-primary" disabled={loading}>
              {loading ? "Sending…" : "Send reset link"}
            </button>
          </form>
        )}

        <p className="pa-login-note">
          <a href="/platform-admin/login">Back to sign in</a>
        </p>
      </div>
      <style>{`
        .pa-login-root { min-height: 100vh; background: #0a0c14; display: flex; align-items: center; justify-content: center; padding: 24px; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
        .pa-login-card { width: 100%; max-width: 380px; background: #141720; border: 1px solid #222640; border-radius: 12px; padding: 36px 32px 28px; }
        .pa-login-logo { display: flex; align-items: center; gap: 10px; margin-bottom: 28px; }
        .pa-logo-mark { width: 32px; height: 32px; background: #4f72f8; border-radius: 8px; display: flex; align-items: center; justify-content: center; font-size: 15px; font-weight: 700; color: #fff; flex-shrink: 0; }
        .pa-logo-label { font-size: 13px; font-weight: 600; color: #9ca3af; letter-spacing: 0.02em; text-transform: uppercase; }
        .pa-login-header { margin-bottom: 24px; }
        .pa-login-header h1 { font-size: 20px; font-weight: 600; color: #f1f2f6; margin: 0 0 4px; }
        .pa-login-header p { font-size: 13px; color: #6b7280; margin: 0; }
        .pa-login-form { display: flex; flex-direction: column; gap: 16px; }
        .pa-field { display: flex; flex-direction: column; gap: 6px; }
        .pa-field label { font-size: 12px; font-weight: 500; color: #9ca3af; letter-spacing: 0.03em; }
        .pa-field input { background: #0a0c14; border: 1px solid #2d3148; border-radius: 7px; padding: 9px 12px; font-size: 14px; color: #f1f2f6; outline: none; transition: border-color 0.15s; width: 100%; box-sizing: border-box; }
        .pa-field input:focus { border-color: #4f72f8; }
        .pa-error { background: rgba(239,68,68,0.12); border: 1px solid rgba(239,68,68,0.3); border-radius: 6px; padding: 8px 12px; font-size: 13px; color: #f87171; }
        .pa-success { background: rgba(16,185,129,0.1); border: 1px solid rgba(16,185,129,0.25); border-radius: 6px; padding: 12px; font-size: 13px; color: #34d399; }
        .pa-success strong { color: #f1f2f6; }
        .pa-btn-primary { background: #4f72f8; color: #fff; border: none; border-radius: 7px; padding: 10px 16px; font-size: 14px; font-weight: 500; cursor: pointer; transition: background 0.15s, opacity 0.15s; margin-top: 4px; }
        .pa-btn-primary:hover:not(:disabled) { background: #3d5ee0; }
        .pa-btn-primary:disabled { opacity: 0.55; cursor: not-allowed; }
        .pa-login-note { margin: 20px 0 0; font-size: 11px; color: #4b5563; text-align: center; }
        .pa-login-note a { color: #4f72f8; text-decoration: none; }
      `}</style>
    </div>
  );
}
