# Konnexa

Konnexa is a WhatsApp-first communication CRM for dental clinics.

V1 is a clinic communication system for inquiries, appointment reminders, no-show follow-up, treatment follow-up, recall reminders, staff assignment, and campaigns. It is intentionally not a chatbot, not a full EMR, and not a generic CPaaS.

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

The platform core is generic CRM infrastructure:

- Organizations, users, memberships
- Contacts, contact channels, conversations, messages
- Notes, tasks, tags, assignments
- Templates, campaigns, campaign recipients
- Channel accounts, webhook events, audit logs

The dental module layers on top:

- Appointments and appointment events
- Recall rules and recall instances
- Treatment follow-ups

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
