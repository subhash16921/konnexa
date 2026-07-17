"""Single sign-on: public OIDC authorize/exchange (login) and per-org config
(owner/admin). SSO is opt-in — orgs without a config use password login as
normal; an `enforced` config disables password login for its verified domain.

A config only routes or enforces logins once its email domain is DNS-verified
(sso.is_active) — this prevents claiming a domain you don't own."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routes.audit_logs import write_audit_log
from app.core.config import settings
from app.core.limiter import limiter
from app.core.permissions import require_role
from app.core.security import create_access_token
from app.db.session import get_db
from app.models.identity import Membership, OrgSSOConfig, User
from app.schemas.auth import TokenResponse
from app.services import sso

router = APIRouter(prefix="/auth/sso", tags=["sso"])

_BIND_COOKIE = "sso_bind"


# ── Login flow (public) ──────────────────────────────────────────────────────


class AuthorizeRequest(BaseModel):
    email: str
    redirect_uri: str = Field(min_length=1, max_length=500)


def _active_config_for_domain(db: Session, domain: str) -> OrgSSOConfig | None:
    config = db.scalar(select(OrgSSOConfig).where(OrgSSOConfig.email_domain == domain))
    return config if config and sso.is_active(config) else None


@router.post("/authorize")
@limiter.limit("20/minute")
def authorize(
    request: Request, payload: AuthorizeRequest, response: Response, db: Session = Depends(get_db)
) -> dict:
    """Return the identity-provider URL to redirect to, if the email's domain
    has an active (enabled + verified) SSO connection. 404 otherwise (the caller
    falls back to password login)."""
    domain = sso.domain_of(payload.email.strip().lower())
    config = _active_config_for_domain(db, domain)
    if config is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="No SSO configured for this domain"
        )
    try:
        url, bind = sso.build_authorize_url(config, payload.redirect_uri)
    except sso.SSOError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    # Bind the flow to this browser: the callback must present this cookie back.
    response.set_cookie(
        _BIND_COOKIE,
        bind,
        max_age=600,
        httponly=True,
        secure=settings.environment not in {"local", "test"},
        samesite="lax",
        path="/",
    )
    return {"authorize_url": url}


class ExchangeRequest(BaseModel):
    code: str = Field(min_length=1)
    state: str = Field(min_length=1)


@router.post("/exchange", response_model=TokenResponse)
@limiter.limit("20/minute")
def exchange(
    request: Request,
    payload: ExchangeRequest,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    """Complete the OIDC callback: verify the code + browser binding, JIT-
    provision the user, and issue a Konnexa session."""
    from app.services.sso import _decode_state

    try:
        cfg_id = uuid.UUID(_decode_state(payload.state)["cfg"])
    except (sso.SSOError, KeyError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    config = db.get(OrgSSOConfig, cfg_id)
    if config is None or not sso.is_active(config):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown SSO config")

    bind = request.cookies.get(_BIND_COOKIE)
    response.delete_cookie(_BIND_COOKIE, path="/")
    try:
        profile = sso.exchange_code(config, payload.code, payload.state, bind)
    except sso.SSOError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    email = profile["email"]
    if sso.domain_of(email) != config.email_domain:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your email domain is not permitted for this workspace",
        )

    user = db.scalar(select(User).where(User.email == email))
    if user is not None and not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is inactive")

    created = False
    if user is None:
        user = User(email=email, full_name=profile["name"], password_hash=None)
        db.add(user)
        db.flush()
        created = True

    # Membership lookup is NOT filtered by status: a *deactivated* member must
    # not be silently re-admitted with a fresh agent membership.
    membership = db.scalar(
        select(Membership).where(
            Membership.user_id == user.id,
            Membership.organization_id == config.organization_id,
        )
    )
    if membership is not None and membership.status != "active":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your access to this workspace has been deactivated.",
        )
    if membership is None:
        membership = Membership(
            organization_id=config.organization_id, user_id=user.id, role="agent"
        )
        db.add(membership)
        db.flush()

    write_audit_log(
        db,
        organization_id=config.organization_id,
        actor_user_id=user.id,
        action="auth.sso_login",
        target_type="user",
        target_id=user.id,
        payload={"jit_provisioned": created},
    )
    db.commit()

    token = create_access_token(
        user_id=str(user.id), org_id=str(config.organization_id), role=membership.role
    )
    return TokenResponse(access_token=token)


# ── Config (owner/admin) ─────────────────────────────────────────────────────


class SSOConfigRead(BaseModel):
    configured: bool
    provider: str | None = None
    email_domain: str | None = None
    discovery_url: str | None = None
    client_id: str | None = None
    enabled: bool = False
    enforced: bool = False
    domain_verified: bool = False
    # The DNS TXT record the admin must publish to prove domain ownership.
    verification_record: str | None = None
    # client_secret is write-only — never returned.


class SSOConfigWrite(BaseModel):
    email_domain: str = Field(min_length=3, max_length=180)
    discovery_url: str = Field(min_length=1, max_length=500)
    client_id: str = Field(min_length=1, max_length=200)
    client_secret: str | None = Field(default=None, max_length=500)
    enabled: bool = True
    enforced: bool = False

    @property
    def domain(self) -> str:
        return self.email_domain.strip().lower().lstrip("@")


def _config_read(c: OrgSSOConfig) -> SSOConfigRead:
    return SSOConfigRead(
        configured=True,
        provider=c.provider,
        email_domain=c.email_domain,
        discovery_url=c.discovery_url,
        client_id=c.client_id,
        enabled=c.enabled,
        enforced=c.enforced,
        domain_verified=c.domain_verified_at is not None,
        verification_record=f"konnexa-verification={c.verification_token}",
    )


@router.get("/config", response_model=SSOConfigRead)
def get_config(
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> SSOConfigRead:
    _, membership = auth
    c = db.scalar(
        select(OrgSSOConfig).where(OrgSSOConfig.organization_id == membership.organization_id)
    )
    return _config_read(c) if c else SSOConfigRead(configured=False)


@router.put("/config", response_model=SSOConfigRead)
def upsert_config(
    payload: SSOConfigWrite,
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> SSOConfigRead:
    user, membership = auth
    c = db.scalar(
        select(OrgSSOConfig).where(OrgSSOConfig.organization_id == membership.organization_id)
    )
    domain_owner = db.scalar(
        select(OrgSSOConfig).where(OrgSSOConfig.email_domain == payload.domain)
    )
    if domain_owner is not None and (c is None or domain_owner.id != c.id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That email domain is already linked to another workspace",
        )
    # Enforced SSO can only be turned on once the domain is verified AND the org
    # actually has a working config — otherwise an admin could lock everyone out.
    domain_changed = c is not None and c.email_domain != payload.domain
    if c is None:
        if not payload.client_secret:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="client_secret is required when configuring SSO",
            )
        c = OrgSSOConfig(
            organization_id=membership.organization_id,
            provider="oidc",
            verification_token=sso.new_verification_token(),
        )
        db.add(c)
    c.email_domain = payload.domain
    c.discovery_url = payload.discovery_url
    c.client_id = payload.client_id
    if payload.client_secret:  # blank on edit = keep the existing secret
        c.client_secret = payload.client_secret
    c.enabled = payload.enabled
    if domain_changed:
        # Changing the domain invalidates the prior verification.
        c.domain_verified_at = None
        c.verification_token = sso.new_verification_token()
    if payload.enforced and c.domain_verified_at is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verify your domain before requiring SSO (otherwise you could be locked out).",
        )
    c.enforced = payload.enforced
    write_audit_log(
        db,
        organization_id=membership.organization_id,
        actor_user_id=user.id,
        action="auth.sso_configured",
        target_type="organization",
        target_id=membership.organization_id,
        payload={"domain": c.email_domain, "enforced": c.enforced},
    )
    db.commit()
    db.refresh(c)
    return _config_read(c)


@router.post("/config/verify", response_model=SSOConfigRead)
def verify_config_domain(
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> SSOConfigRead:
    """Check the DNS TXT record and mark the domain verified if it matches."""
    from datetime import UTC, datetime

    user, membership = auth
    c = db.scalar(
        select(OrgSSOConfig).where(OrgSSOConfig.organization_id == membership.organization_id)
    )
    if c is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No SSO config")
    if not sso.verify_domain(c):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="DNS TXT record not found yet. Add it and allow a few minutes for propagation.",
        )
    c.domain_verified_at = datetime.now(UTC)
    write_audit_log(
        db,
        organization_id=membership.organization_id,
        actor_user_id=user.id,
        action="auth.sso_domain_verified",
        target_type="organization",
        target_id=membership.organization_id,
        payload={"domain": c.email_domain},
    )
    db.commit()
    db.refresh(c)
    return _config_read(c)


@router.delete("/config", status_code=204)
def delete_config(
    auth: tuple = Depends(require_role("owner", "admin")),
    db: Session = Depends(get_db),
) -> None:
    user, membership = auth
    c = db.scalar(
        select(OrgSSOConfig).where(OrgSSOConfig.organization_id == membership.organization_id)
    )
    if c is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No SSO config")
    write_audit_log(
        db,
        organization_id=membership.organization_id,
        actor_user_id=user.id,
        action="auth.sso_removed",
        target_type="organization",
        target_id=membership.organization_id,
    )
    db.delete(c)
    db.commit()
