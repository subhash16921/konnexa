"""Per-org OIDC single sign-on (works with Entra ID / Azure AD, Google, Okta…).

Security posture (hardened after the 2026-07-17 adversarial review):
- Domain ownership is proven via a DNS TXT record before SSO routes or enforces
  (`verify_domain`) — a config for an unverified domain is inert.
- ID tokens are verified against the provider's JWKS (RS256 only), with issuer,
  audience, expiry, and nonce all checked; a non-verified email is rejected.
- Provider URLs (discovery, JWKS, token) are fetched with an SSRF guard (https
  only, no private/loopback/link-local hosts).
- The `state` carries a random `bind` value echoed via an httpOnly cookie, so a
  stolen code+state can't be replayed into a victim's browser (login-CSRF).
"""

from __future__ import annotations

import ipaddress
import secrets
import socket
import time
from urllib.parse import urlsplit

import dns.resolver
import httpx
import jwt

from app.core.config import settings
from app.models.identity import OrgSSOConfig

_DISCOVERY_TTL = 3600.0
_discovery_cache: dict[str, tuple[float, dict]] = {}
_STATE_TOKEN_TYPE = "sso_state"
_STATE_TTL_SECONDS = 600
_TXT_PREFIX = "konnexa-verification="


class SSOError(Exception):
    """Any failure in the OIDC exchange — surfaced to the user as a login error."""


# ── SSRF guard ────────────────────────────────────────────────────────────────


def _assert_safe_url(url: str) -> None:
    """https-only, and the host must not resolve to a private/loopback/link-local
    address — provider URLs are admin-supplied and fetched server-side."""
    parts = urlsplit(url)
    if parts.scheme != "https":
        raise SSOError("Identity provider URLs must use https.")
    host = parts.hostname or ""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError as exc:
        raise SSOError(f"Could not resolve identity provider host: {host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise SSOError("Identity provider host is not allowed.")


def _get_json(url: str) -> dict:
    _assert_safe_url(url)
    try:
        resp = httpx.get(url, timeout=httpx.Timeout(10.0))
        resp.raise_for_status()
        return resp.json()
    except SSOError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise SSOError(f"Could not load {url}: {exc}") from exc


def _discover(discovery_url: str) -> dict:
    now = time.monotonic()
    hit = _discovery_cache.get(discovery_url)
    if hit and now - hit[0] < _DISCOVERY_TTL:
        return hit[1]
    doc = _get_json(discovery_url)
    required = ("issuer", "authorization_endpoint", "token_endpoint", "jwks_uri")
    if any(k not in doc for k in required):
        raise SSOError("Identity provider configuration is incomplete.")
    if len(_discovery_cache) > 500:  # bound the cache
        _discovery_cache.clear()
    _discovery_cache[discovery_url] = (now, doc)
    return doc


# ── Domain ownership ──────────────────────────────────────────────────────────


def new_verification_token() -> str:
    return secrets.token_urlsafe(24)


def verify_domain(config: OrgSSOConfig) -> bool:
    """True if a TXT record `konnexa-verification=<token>` exists on the domain."""
    expected = _TXT_PREFIX + config.verification_token
    try:
        answers = dns.resolver.resolve(config.email_domain, "TXT", lifetime=8.0)
    except Exception:  # noqa: BLE001 — NXDOMAIN, timeout, etc. → not verified
        return False
    for rdata in answers:
        for chunk in getattr(rdata, "strings", []):
            if chunk.decode(errors="ignore").strip().strip('"') == expected:
                return True
    return False


def is_active(config: OrgSSOConfig) -> bool:
    """A config only routes/enforces logins once enabled AND domain-verified."""
    return config.enabled and config.domain_verified_at is not None


# ── Authorize / exchange ──────────────────────────────────────────────────────


def build_authorize_url(config: OrgSSOConfig, redirect_uri: str) -> tuple[str, str]:
    """Return (authorize_url, bind). `bind` is echoed to the browser as an
    httpOnly cookie and required back at exchange (login-CSRF defence)."""
    doc = _discover(config.discovery_url)
    nonce = secrets.token_urlsafe(16)
    bind = secrets.token_urlsafe(16)
    state = jwt.encode(
        {
            "token_type": _STATE_TOKEN_TYPE,
            "cfg": str(config.id),
            "nonce": nonce,
            "bind": bind,
            "redirect_uri": redirect_uri,
            "exp": int(time.time()) + _STATE_TTL_SECONDS,
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )
    params = httpx.QueryParams(
        {
            "client_id": config.client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "response_mode": "query",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
        }
    )
    return f"{doc['authorization_endpoint']}?{params}", bind


def _decode_state(state: str) -> dict:
    try:
        claims = jwt.decode(state, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError as exc:
        raise SSOError("Login request expired or invalid — please try again.") from exc
    if claims.get("token_type") != _STATE_TOKEN_TYPE:
        raise SSOError("Invalid login state.")
    return claims


def exchange_code(config: OrgSSOConfig, code: str, state: str, bind: str | None) -> dict:
    """Verify state + browser binding, swap the code for tokens, validate the
    id_token, and return its verified claims (email, name)."""
    claims = _decode_state(state)
    if claims.get("cfg") != str(config.id):
        raise SSOError("Login state does not match this organisation.")
    if not bind or claims.get("bind") != bind:
        raise SSOError("Login could not be verified for this browser — please try again.")
    redirect_uri = claims["redirect_uri"]
    nonce = claims["nonce"]
    doc = _discover(config.discovery_url)

    _assert_safe_url(doc["token_endpoint"])
    try:
        resp = httpx.post(
            doc["token_endpoint"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
                "client_id": config.client_id,
                "client_secret": config.client_secret,
            },
            timeout=httpx.Timeout(10.0),
        )
        resp.raise_for_status()
        id_token = resp.json()["id_token"]
    except SSOError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise SSOError(f"Identity provider rejected the sign-in: {exc}") from exc

    return validate_id_token(config, doc, id_token, nonce)


def validate_id_token(config: OrgSSOConfig, doc: dict, id_token: str, nonce: str) -> dict:
    _assert_safe_url(doc["jwks_uri"])
    try:
        signing_key = jwt.PyJWKClient(doc["jwks_uri"]).get_signing_key_from_jwt(id_token)
        claims = jwt.decode(
            id_token,
            signing_key.key,
            algorithms=["RS256"],
            audience=config.client_id,
            issuer=doc["issuer"],  # required — a missing issuer is a hard failure
        )
    except SSOError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise SSOError(f"Could not verify the identity token: {exc}") from exc
    if claims.get("nonce") != nonce:
        raise SSOError("Login token failed the replay check.")
    # A provider that explicitly says the email is unverified must be rejected.
    if claims.get("email_verified") is False:
        raise SSOError("Your email address is not verified with the identity provider.")
    # Use the directory `email` claim; `preferred_username` is the enterprise UPN
    # fallback (directory-controlled for work accounts). Both must contain '@'.
    email = (claims.get("email") or claims.get("preferred_username") or "").strip().lower()
    if "@" not in email:
        raise SSOError("The identity provider did not return a valid email address.")
    return {"email": email, "name": claims.get("name") or email.split("@")[0]}


def domain_of(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower() if "@" in email else ""
