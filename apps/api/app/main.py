from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    appointments,
    auth,
    campaigns,
    contacts,
    conversations,
    health,
    invites,
    members,
    tasks,
    templates,
    webhooks,
)
from app.core.config import settings

app = FastAPI(title=settings.app_name, version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router, prefix="/v1")
app.include_router(invites.router, prefix="/v1")
app.include_router(members.router, prefix="/v1")
app.include_router(contacts.router, prefix="/v1")
app.include_router(conversations.router, prefix="/v1")
app.include_router(tasks.router, prefix="/v1")
app.include_router(templates.router, prefix="/v1")
app.include_router(campaigns.router, prefix="/v1")
app.include_router(appointments.router, prefix="/v1")
app.include_router(webhooks.router, prefix="/v1")

