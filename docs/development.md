# Development

## Recommended: Dev Containers

Use the included dev container for local VS Code or GitHub Codespaces development. It avoids Windows-specific Python, Node, native package, and lockfile issues by running the project in a Linux container.

The container includes:

- Python 3.12
- Node 20
- PostgreSQL 16
- Redis 7
- VS Code extensions for Python, Ruff, Tailwind, and Docker

Open the repo in VS Code and run `Dev Containers: Reopen in Container`, or create a GitHub Codespace from the repository.

After the container is ready:

```bash
cd apps/api
alembic upgrade head
uvicorn app.main:app --reload --host 0.0.0.0
```

In another terminal:

```bash
npm --prefix apps/web run dev -- --hostname 0.0.0.0
```

Forwarded ports:

- `3000`: Next.js web app
- `8000`: FastAPI
- `5432`: PostgreSQL
- `6379`: Redis

## Native Setup

Native setup still works, but use Node 20 or newer for the web app and Python 3.12 for the API. On Windows, the dev container is the safer default.

