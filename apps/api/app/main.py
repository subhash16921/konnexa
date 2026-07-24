from __future__ import annotations

import json
import logging
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

import app.db.base  # noqa: F401 — registers all SQLAlchemy models so FK metadata is complete
from app.api.routes import (
    ai_notes,
    api_keys,
    audit_logs,
    auth,
    calls,
    campaigns,
    contacts,
    conversations,
    custom_fields,
    dashboard,
    dialler,
    health,
    invites,
    leads,
    members,
    numbers,
    organizations,
    platform_admin,
    privacy,
    public_api,
    reports,
    search,
    sla,
    sso,
    tags,
    tasks,
    teams,
    templates,
    voice,
    webhook_endpoints,
    webhooks,
)
from app.core.config import settings
from app.core.errors import http_exception_handler, validation_exception_handler
from app.core.limiter import limiter
from app.core.security import decode_access_token
from app.db.session import reset_rls_org_id, set_rls_org_id

logger = logging.getLogger(__name__)


def _cors_origins() -> list[str]:
    raw = settings.api_cors_origins.strip()
    if not raw:
        return ["http://localhost:3000"]
    if raw.startswith("["):
        return json.loads(raw)
    return [o.strip() for o in raw.split(",") if o.strip()]


# Initialize Azure Monitor (App Insights) BEFORE the app is created so FastAPI,
# outbound requests, psycopg and redis are auto-instrumented. Guarded — telemetry
# must never block startup, and is skipped when no connection string is set (local).
if settings.applicationinsights_connection_string:
    try:
        from azure.monitor.opentelemetry import configure_azure_monitor

        # logger_name="app" exports our application loggers (app.*) without the
        # chatty azure-* SDK INFO noise a root-logger handler would forward. The
        # explicit INFO level matters: the app logger otherwise inherits the
        # root default (WARNING), so lines like email.py's "Email sent" — the
        # positive delivery confirmation — never reach App Insights, leaving
        # production email issues undiagnosable (found debugging Customer Zero).
        configure_azure_monitor(
            connection_string=settings.applicationinsights_connection_string,
            logger_name="app",
        )
        logging.getLogger("app").setLevel(logging.INFO)
        logger.info("Azure Monitor (App Insights) telemetry enabled.")
    except Exception:  # noqa: BLE001 — never fail startup on telemetry
        logger.exception("Failed to initialize Azure Monitor telemetry")

# Interactive docs and the OpenAPI schema are development tools — the deployed
# API surface (including /internal/platform routes) must not be browsable.
_docs_enabled = settings.environment in {"local", "test"}
app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    openapi_url="/openapi.json" if _docs_enabled else None,
)

# Explicitly instrument this app for request/dependency telemetry — configure_azure_monitor
# exports metrics but doesn't reliably auto-instrument the web framework on its own.
if settings.applicationinsights_connection_string:
    try:
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        FastAPIInstrumentor.instrument_app(app)
        logger.info("FastAPI request telemetry instrumented.")
    except Exception:  # noqa: BLE001 — never fail startup on telemetry
        logger.exception("Failed to instrument FastAPI for telemetry")

limiter.enabled = settings.rate_limit_enabled
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)


@app.middleware("http")
async def rls_context_middleware(request: Request, call_next) -> Response:
    """Set the PostgreSQL RLS organization context for the duration of this request.

    Extracts org_id from the Bearer JWT (or from X-Organization-Id in local/test mode).
    The ContextVar is read by the after_begin event in session.py and written to
    SET LOCAL app.organization_id before every transaction.
    """
    org_id_str = ""
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        try:
            payload = decode_access_token(auth[7:])
            org_id_str = str(payload.get("org_id", ""))
        except Exception:  # noqa: BLE001 — invalid JWT handled later by route deps
            pass
    elif settings.environment in {"local", "test"}:
        x_org = request.headers.get("X-Organization-Id", "")
        if x_org:
            try:
                uuid.UUID(x_org)
                org_id_str = x_org
            except ValueError:
                pass

    token = set_rls_org_id(org_id_str)
    try:
        return await call_next(request)
    finally:
        reset_rls_org_id(token)


@app.middleware("http")
async def correlation_id_middleware(request: Request, call_next) -> Response:
    rid = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    response = await call_next(request)
    response.headers["X-Request-ID"] = rid
    logger.debug(
        "%s %s rid=%s status=%s", request.method, request.url.path, rid, response.status_code
    )
    return response


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next) -> Response:
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = "default-src 'none'"
    # Prevent browsers and proxies from caching API responses that may contain tenant data.
    response.headers["Cache-Control"] = "no-store"
    if settings.environment not in {"local", "test"}:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router, prefix="/v1")
app.include_router(sso.router, prefix="/v1")
app.include_router(invites.router, prefix="/v1")
app.include_router(members.router, prefix="/v1")
app.include_router(numbers.router, prefix="/v1")
app.include_router(contacts.router, prefix="/v1")
app.include_router(custom_fields.router, prefix="/v1")
app.include_router(teams.router, prefix="/v1")
app.include_router(sla.router, prefix="/v1")
app.include_router(search.router, prefix="/v1")
app.include_router(conversations.router, prefix="/v1")
app.include_router(tasks.router, prefix="/v1")
app.include_router(templates.router, prefix="/v1")
app.include_router(campaigns.router, prefix="/v1")
app.include_router(dialler.router, prefix="/v1")
app.include_router(calls.router, prefix="/v1")
app.include_router(ai_notes.router, prefix="/v1")
app.include_router(leads.router, prefix="/v1")
app.include_router(voice.router, prefix="/v1")
app.include_router(webhooks.router, prefix="/v1")
app.include_router(organizations.router, prefix="/v1")
app.include_router(tags.router, prefix="/v1")
app.include_router(dashboard.router, prefix="/v1")
app.include_router(reports.router, prefix="/v1")
app.include_router(audit_logs.router, prefix="/v1")
app.include_router(privacy.router, prefix="/v1")
app.include_router(api_keys.router, prefix="/v1")
app.include_router(public_api.router, prefix="/v1")
app.include_router(webhook_endpoints.router, prefix="/v1")
app.include_router(platform_admin.router)  # no /v1 prefix — internal routes
