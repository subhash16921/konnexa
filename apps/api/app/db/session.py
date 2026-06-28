from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import URL, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

# Microsoft Entra token scope for Azure Database for PostgreSQL.
_PG_TOKEN_SCOPE = "https://ossrdbms-aad.database.windows.net/.default"


def make_engine() -> Engine:
    """Build the SQLAlchemy engine.

    Prefer passwordless Microsoft Entra / managed-identity auth when
    azure_postgres_host is configured: connect as the identity (username) and
    inject a fresh Entra token as the password on each new connection. Fall back
    to the database_url connection string (local/test, and as a transition safety
    net) otherwise.
    """
    if settings.azure_postgres_host and settings.azure_postgres_user:
        from azure.identity import DefaultAzureCredential

        url = URL.create(
            "postgresql+psycopg",
            username=settings.azure_postgres_user,
            host=settings.azure_postgres_host,
            port=settings.azure_postgres_port,
            database=settings.azure_postgres_db,
            query={"sslmode": "require"},
        )
        # Recycle connections periodically so reconnects re-run the token event
        # (fresh Entra token) and no connection lives indefinitely on one login.
        engine = create_engine(url, pool_pre_ping=True, pool_recycle=1800)
        credential = DefaultAzureCredential()

        @event.listens_for(engine, "do_connect")
        def _provide_entra_token(dialect, conn_rec, cargs, cparams):  # noqa: ANN001, ARG001
            # Called on every new (re)connection; azure-identity caches and
            # refreshes the token, so this is cheap while the token is still valid.
            cparams["password"] = credential.get_token(_PG_TOKEN_SCOPE).token

        return engine

    return create_engine(settings.database_url, pool_pre_ping=True)


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
