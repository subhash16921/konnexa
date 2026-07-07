"""Zoho SMTP wrapper for transactional emails.

Uses Python's built-in smtplib over STARTTLS (smtp.zoho.in:587).
Falls back to a no-op log if SMTP_PASSWORD is not configured.
"""

from __future__ import annotations

import logging
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from html import escape as html_escape

from app.core.config import settings

log = logging.getLogger(__name__)


def _safe(value: str) -> str:
    """Tenant-controlled strings → HTML-escaped, header-safe (no CR/LF)."""
    return html_escape(value or "").replace("\r", " ").replace("\n", " ")


def _send(*, to: str, subject: str, html: str) -> None:
    if not settings.smtp_password:
        log.warning("SMTP_PASSWORD not set — email suppressed: %s → %s", subject, to)
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = f"Konnexa Platform <{settings.smtp_user}>"
    msg["To"] = to
    msg.attach(MIMEText(html, "html"))

    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            smtp.ehlo()
            smtp.starttls()
            smtp.login(settings.smtp_user, settings.smtp_password)
            smtp.sendmail(settings.smtp_user, to, msg.as_string())
        # Positive confirmation for App Insights — without this, a successful
        # send is indistinguishable from the function never being called.
        log.info("Email sent: '%s' → %s", subject, to)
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
    org_name = _safe(org_name)
    org_slug = _safe(org_slug)
    owner_email = _safe(owner_email)
    submitted_by = _safe(submitted_by)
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
          &#10003; Approve
        </a>
        <a href="{reject_url}"
           style="background:#ef4444;color:#fff;padding:12px 24px;border-radius:7px;
                  text-decoration:none;font-weight:600;font-size:14px">
          &#10007; Reject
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


def send_owner_invite(*, to: str, owner_name: str, org_name: str, invite_url: str) -> None:
    """Invite the org owner to set their password. Contains a link — never a password."""
    owner_name = _safe(owner_name)
    org_name = _safe(org_name)
    html = f"""
    <div style="font-family:sans-serif;max-width:560px;margin:0 auto;padding:32px 24px">
      <h2 style="margin:0 0 8px;color:#1a1a2e">Your Konnexa workspace is ready</h2>
      <p style="color:#374151;margin:0 0 24px">
        Hi {owner_name},<br><br>
        Your organisation <strong>{org_name}</strong> has been approved on Konnexa.
        Click below to set your password and sign in.
      </p>
      <p style="margin:0 0 24px">
        <a href="{invite_url}"
           style="background:#4f72f8;color:#fff;padding:12px 28px;border-radius:7px;
                  text-decoration:none;font-weight:600;font-size:14px;display:inline-block">
          Set your password
        </a>
      </p>
      <p style="color:#6b7280;font-size:13px;margin:0 0 16px">
        This link can be used once and expires in 72 hours. If it has expired,
        contact your Konnexa representative for a new one.
      </p>
      <p style="color:#9ca3af;font-size:12px;margin:0;word-break:break-all">
        If the button doesn't work, copy this URL into your browser:<br>
        {invite_url}
      </p>
    </div>
    """
    _send(
        to=to,
        subject=f"[Konnexa] Set your password — {org_name} is ready",
        html=html,
    )


def _send_link_email(
    *, to: str, subject: str, heading: str, body: str, cta: str, url: str, expiry: str
) -> None:
    """Shared layout for link-carrying emails. Links only — never passwords."""
    html = f"""
    <div style="font-family:sans-serif;max-width:560px;margin:0 auto;padding:32px 24px">
      <h2 style="margin:0 0 8px;color:#1a1a2e">{heading}</h2>
      <p style="color:#374151;margin:0 0 24px">{body}</p>
      <p style="margin:0 0 24px">
        <a href="{url}"
           style="background:#4f72f8;color:#fff;padding:12px 28px;border-radius:7px;
                  text-decoration:none;font-weight:600;font-size:14px;display:inline-block">
          {cta}
        </a>
      </p>
      <p style="color:#6b7280;font-size:13px;margin:0 0 16px">
        This link can be used once and expires in {expiry}.
      </p>
      <p style="color:#9ca3af;font-size:12px;margin:0;word-break:break-all">
        If the button doesn't work, copy this URL into your browser:<br>
        {url}
      </p>
    </div>
    """
    _send(to=to, subject=subject, html=html)


def send_platform_invite(*, to: str, staff_name: str, invite_url: str) -> None:
    _send_link_email(
        to=to,
        subject="[Konnexa] You've been added to the platform team",
        heading="Welcome to the Konnexa platform team",
        body=(
            f"Hi {staff_name},<br><br>"
            "An administrator has added you to the Konnexa platform admin portal. "
            "Click below to set your password and sign in."
        ),
        cta="Set your password",
        url=invite_url,
        expiry="72 hours",
    )


def send_platform_password_reset(*, to: str, staff_name: str, reset_url: str) -> None:
    _send_link_email(
        to=to,
        subject="[Konnexa] Reset your platform admin password",
        heading="Reset your platform admin password",
        body=(
            f"Hi {staff_name},<br><br>"
            "We received a request to reset your platform portal password. "
            "If you didn't request this, you can safely ignore this email."
        ),
        cta="Reset password",
        url=reset_url,
        expiry="1 hour",
    )


def send_password_reset(*, to: str, user_name: str, reset_url: str) -> None:
    """Password reset link. Contains a link — never a password."""
    html = f"""
    <div style="font-family:sans-serif;max-width:560px;margin:0 auto;padding:32px 24px">
      <h2 style="margin:0 0 8px;color:#1a1a2e">Reset your Konnexa password</h2>
      <p style="color:#374151;margin:0 0 24px">
        Hi {user_name},<br><br>
        We received a request to reset your password. Click below to choose a new one.
        If you didn't request this, you can safely ignore this email — your password
        is unchanged.
      </p>
      <p style="margin:0 0 24px">
        <a href="{reset_url}"
           style="background:#4f72f8;color:#fff;padding:12px 28px;border-radius:7px;
                  text-decoration:none;font-weight:600;font-size:14px;display:inline-block">
          Reset password
        </a>
      </p>
      <p style="color:#6b7280;font-size:13px;margin:0 0 16px">
        This link can be used once and expires in 1 hour.
      </p>
      <p style="color:#9ca3af;font-size:12px;margin:0;word-break:break-all">
        If the button doesn't work, copy this URL into your browser:<br>
        {reset_url}
      </p>
    </div>
    """
    _send(to=to, subject="[Konnexa] Reset your password", html=html)


def send_org_rejected(*, org_name: str, owner_email: str) -> None:
    org_name = _safe(org_name)
    owner_email = _safe(owner_email)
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


def send_ai_spend_alert(*, org_name: str, org_id: str, mtd_inr: str, threshold_inr: int) -> None:
    """Staff alert: an org crossed the monthly AI spend threshold (FR-8, NFR-5)."""
    # Org names are tenant-controlled: escape for the HTML body and strip
    # newlines for the subject header (MIME header-injection guard).
    safe_name = _safe(org_name)
    _send(
        to=settings.approval_notification_email,
        subject=f"AI spend alert: {safe_name} crossed ₹{threshold_inr} this month",
        html=(
            f"<p>Organization <strong>{safe_name}</strong> ({org_id}) has an estimated "
            f"month-to-date AI spend of <strong>₹{mtd_inr}</strong>, crossing the "
            f"₹{threshold_inr} alert threshold.</p>"
            f"<p>Review the Usage panel in the platform console (hit Refresh there — "
            f"the panel is served from a daily rollup and may lag this alert): "
            f'<a href="{settings.platform_admin_url}/orgs/{org_id}">org detail</a>.</p>'
            f"<p>This alert fires once per org per calendar month.</p>"
        ),
    )
