"""Thin SendGrid wrapper for transactional emails.

Uses the SendGrid Web API v3 directly via httpx to avoid adding a heavy SDK
dependency. Falls back to a no-op log if SENDGRID_API_KEY is not configured.
"""

from __future__ import annotations

import logging

import httpx

from app.core.config import settings

log = logging.getLogger(__name__)

_SENDGRID_URL = "https://api.sendgrid.com/v3/mail/send"
_FROM_EMAIL = "noreply@getkonnexa.com"
_FROM_NAME = "Konnexa Platform"


def _send(*, to: str, subject: str, html: str) -> None:
    if not settings.sendgrid_api_key:
        log.warning("SENDGRID_API_KEY not set — email suppressed: %s → %s", subject, to)
        return

    payload = {
        "personalizations": [{"to": [{"email": to}]}],
        "from": {"email": _FROM_EMAIL, "name": _FROM_NAME},
        "subject": subject,
        "content": [{"type": "text/html", "value": html}],
    }
    try:
        resp = httpx.post(
            _SENDGRID_URL,
            json=payload,
            headers={"Authorization": f"Bearer {settings.sendgrid_api_key}"},
            timeout=10,
        )
        resp.raise_for_status()
    except Exception:
        log.exception("Failed to send email '%s' to %s", subject, to)


def send_org_approval_request(
    *,
    org_name: str,
    org_slug: str,
    org_id: str,
    owner_email: str,
    submitted_by: str,
) -> None:
    approve_url = f"{settings.platform_admin_url}/orgs?action=approve&id={org_id}"
    reject_url = f"{settings.platform_admin_url}/orgs?action=reject&id={org_id}"
    portal_url = f"{settings.platform_admin_url}/orgs"

    html = f"""
    <div style="font-family:sans-serif;max-width:560px;margin:0 auto;padding:32px 24px">
      <h2 style="margin:0 0 8px;color:#1a1a2e">New org pending approval</h2>
      <p style="color:#6b7280;margin:0 0 24px">
        A new client organisation has been submitted and is waiting for your approval
        before Twilio provisioning begins.
      </p>
      <table style="width:100%;border-collapse:collapse;margin-bottom:28px">
        <tr>
          <td style="padding:8px 0;color:#6b7280;font-size:13px;width:140px">Organisation</td>
          <td style="padding:8px 0;font-weight:600;color:#1a1a2e">{org_name}</td>
        </tr>
        <tr>
          <td style="padding:8px 0;color:#6b7280;font-size:13px">Slug</td>
          <td style="padding:8px 0;font-family:monospace;color:#1a1a2e">{org_slug}</td>
        </tr>
        <tr>
          <td style="padding:8px 0;color:#6b7280;font-size:13px">Owner email</td>
          <td style="padding:8px 0;color:#1a1a2e">{owner_email}</td>
        </tr>
        <tr>
          <td style="padding:8px 0;color:#6b7280;font-size:13px">Submitted by</td>
          <td style="padding:8px 0;color:#1a1a2e">{submitted_by}</td>
        </tr>
      </table>
      <div style="display:flex;gap:12px;margin-bottom:28px">
        <a href="{approve_url}"
           style="background:#10b981;color:#fff;padding:12px 24px;border-radius:7px;
                  text-decoration:none;font-weight:600;font-size:14px">
          ✓ Approve
        </a>
        <a href="{reject_url}"
           style="background:#ef4444;color:#fff;padding:12px 24px;border-radius:7px;
                  text-decoration:none;font-weight:600;font-size:14px">
          ✗ Reject
        </a>
      </div>
      <p style="color:#9ca3af;font-size:12px;margin:0">
        Or review in the
        <a href="{portal_url}" style="color:#4f72f8">platform admin portal</a>.
      </p>
    </div>
    """
    _send(
        to=settings.approval_notification_email,
        subject=f"[Konnexa] New org pending approval: {org_name}",
        html=html,
    )


def send_org_approved(*, org_name: str, owner_email: str) -> None:
    html = f"""
    <div style="font-family:sans-serif;max-width:560px;margin:0 auto;padding:32px 24px">
      <h2 style="margin:0 0 8px;color:#10b981">Organisation approved</h2>
      <p style="color:#374151">
        <strong>{org_name}</strong> has been approved. Twilio provisioning is now
        underway — the owner (<strong>{owner_email}</strong>) can log in once
        provisioning completes.
      </p>
    </div>
    """
    _send(
        to=settings.approval_notification_email,
        subject=f"[Konnexa] Approved: {org_name}",
        html=html,
    )


def send_org_rejected(*, org_name: str, owner_email: str) -> None:
    html = f"""
    <div style="font-family:sans-serif;max-width:560px;margin:0 auto;padding:32px 24px">
      <h2 style="margin:0 0 8px;color:#ef4444">Organisation rejected</h2>
      <p style="color:#374151">
        <strong>{org_name}</strong> (owner: {owner_email}) has been rejected.
        No Twilio provisioning was started.
      </p>
    </div>
    """
    _send(
        to=settings.approval_notification_email,
        subject=f"[Konnexa] Rejected: {org_name}",
        html=html,
    )
