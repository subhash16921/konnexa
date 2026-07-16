#!/usr/bin/env bash
# Boots the FastAPI backend against an isolated e2e database for Playwright.
# Invoked by playwright.config.ts webServer — not meant to be run by hand.
set -euo pipefail

PGHOST="${E2E_PG_HOST:-postgres}"

export DATABASE_URL="postgresql+psycopg://postgres:postgres@${PGHOST}:5432/konnexa_e2e"
export INTERNAL_ADMIN_KEY="${INTERNAL_ADMIN_KEY:-e2e-internal-key}"
export WEB_BASE_URL="http://127.0.0.1:3000"
export ENVIRONMENT="local"
# The suite registers 6+ orgs from one IP in <1 min — production limits
# (5/min on register) would 429 late specs (bit CI repeatedly).
export RATE_LIMIT_ENABLED="false"
# Explicitly blank Twilio creds: a developer's apps/api/.env may hold real ones,
# and an e2e org approval would otherwise provision a REAL Twilio subaccount.
export TWILIO_ACCOUNT_SID=""
export TWILIO_AUTH_TOKEN=""
export AZURE_SERVICE_BUS_NAMESPACE=""
export AZURE_SERVICE_BUS_CONNECTION_STRING=""

cd "$(dirname "$0")/../../api"

# Create the e2e database if it doesn't exist (psql client isn't guaranteed,
# psycopg from the API's own deps is).
E2E_PG_HOST_RESOLVED="$PGHOST" python - <<'PY'
import os
import psycopg

host = os.environ["E2E_PG_HOST_RESOLVED"]
with psycopg.connect(
    f"host={host} user=postgres password=postgres dbname=postgres", autocommit=True
) as conn:
    exists = conn.execute(
        "SELECT 1 FROM pg_database WHERE datname='konnexa_e2e'"
    ).fetchone()
    if not exists:
        conn.execute("CREATE DATABASE konnexa_e2e")
PY

alembic upgrade head
exec uvicorn app.main:app --host 127.0.0.1 --port 8000
