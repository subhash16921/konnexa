from __future__ import annotations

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

    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        checks["db"] = "ok"
    except Exception as exc:
        checks["db"] = f"error: {exc}"
        ok = False

    try:
        r = get_redis()
        r.ping()
        checks["redis"] = "ok"
    except Exception as exc:
        checks["redis"] = f"error: {exc}"
        ok = False

    return JSONResponse(
        {"status": "ok" if ok else "degraded", "checks": checks},
        status_code=200 if ok else 503,
    )
