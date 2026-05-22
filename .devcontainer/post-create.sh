#!/usr/bin/env bash
set -euo pipefail

cd /workspaces/konnexa

python -m pip install --upgrade pip
python -m pip install -e "apps/api[dev]"

npm --prefix apps/web ci

cat <<'MSG'

Konnexa dev container is ready.

API:
  cd apps/api
  alembic upgrade head
  uvicorn app.main:app --reload --host 0.0.0.0

Web:
  npm --prefix apps/web run dev -- --hostname 0.0.0.0

MSG

