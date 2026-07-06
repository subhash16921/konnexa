# Konnexa

Konnexa is a multi-channel communications platform (CPaaS) for SMB sales teams — voice calling (PSTN + in-browser WebRTC), SMS, and WhatsApp on a single multi-tenant platform.

V1 covers the daily sales workflow: inbound message and call routing to available agents, outbound calling with a browser softphone and power dialler, contact management, follow-up tasks, reusable templates, and bulk campaigns. Each client organisation gets its own Twilio subaccount.

## Repository layout

```text
apps/
  api/      FastAPI, SQLAlchemy, Alembic, Pydantic
  web/      Next.js, TypeScript, Tailwind, shadcn-style UI
docs/       Architecture and domain notes
infra/      Azure deployment notes
scripts/    Local utility scripts
```

## Product shape

The platform core is generic communications-CRM infrastructure:

- Organizations, users, memberships (multi-tenant, one Twilio subaccount per org)
- Contacts, contact channels, conversations, messages
- Calls (inbound routing, browser softphone, power dialler, after-call work)
- Notes, tasks, tags, assignments
- Templates, campaigns, campaign recipients
- Channel accounts, webhook events, audit logs

Internal staff manage tenants through a separate platform-admin console
(org approval, provisioning, staff management, audit log).

## Local development

Recommended path: use the dev container in `.devcontainer/` through VS Code Dev Containers or GitHub Codespaces. It provides Python 3.12, Node 20, PostgreSQL, and Redis in a Linux environment.

Copy `.env.example` to `.env` and fill in local values.

API:

```powershell
cd apps/api
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload
```

Web:

```powershell
cd apps/web
npm install
npm run dev
```

The frontend expects the API at `NEXT_PUBLIC_API_URL`, defaulting to `http://localhost:8000`.
