from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import app.db.base  # noqa: F401 — registers all SQLAlchemy models so FK metadata is complete
from app.api.routes import (
    appointments,
    auth,
    calls,
    campaigns,
    contacts,
    conversations,
    dialler,
    health,
    invites,
    members,
    tasks,
    templates,
    voice,
    webhooks,
)
from app.core.config import settings


def _cors_origins() -> list[str]:
    raw = settings.api_cors_origins.strip()
    if not raw:
        return ["http://localhost:3000"]
    if raw.startswith("["):
        return json.loads(raw)
    return [o.strip() for o in raw.split(",") if o.strip()]


app = FastAPI(title=settings.app_name, version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router, prefix="/v1")
app.include_router(appointments.router, prefix="/v1")
app.include_router(invites.router, prefix="/v1")
app.include_router(members.router, prefix="/v1")
app.include_router(contacts.router, prefix="/v1")
app.include_router(conversations.router, prefix="/v1")
app.include_router(tasks.router, prefix="/v1")
app.include_router(templates.router, prefix="/v1")
app.include_router(campaigns.router, prefix="/v1")
app.include_router(dialler.router, prefix="/v1")
app.include_router(calls.router, prefix="/v1")
app.include_router(voice.router, prefix="/v1")
app.include_router(webhooks.router, prefix="/v1")
