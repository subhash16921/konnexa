from __future__ import annotations

import logging

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.core.redis import get_redis
from app.db.session import SessionLocal

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz(ready: bool = Query(False, alias="ready")) -> JSONResponse:
    """Liveness probe (default) or readiness probe (?ready=1).

    Liveness: always 200 — keeps the container running.
    Readiness: verifies DB + Redis are reachable before accepting traffic.
    Container Apps readiness probe uses the plain path; external monitors
    can use ?ready=1 to gate on dependency health.
    """
    if not ready:
        return JSONResponse({"status": "ok"})

    checks: dict[str, str] = {}
    ok = True

    # Report only ok/error to the caller — the exception detail (which can carry
    # DB/Redis hostnames and connection strings) is logged server-side, never
    # returned on this unauthenticated probe.
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        checks["db"] = "ok"
    except Exception:
        logging.getLogger(__name__).exception("Readiness check failed: database unreachable")
        checks["db"] = "error"
        ok = False

    try:
        r = get_redis()
        r.ping()
        checks["redis"] = "ok"
    except Exception:
        logging.getLogger(__name__).exception("Readiness check failed: redis unreachable")
        checks["redis"] = "error"
        ok = False

    return JSONResponse(
        {"status": "ok" if ok else "degraded", "checks": checks},
        status_code=200 if ok else 503,
    )
