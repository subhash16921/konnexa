from __future__ import annotations

from collections.abc import Generator, Iterator
from contextlib import contextmanager
from contextvars import ContextVar, Token
from uuid import UUID

from sqlalchemy import URL, create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.orm import Session as _SASession

from app.core.config import settings

# Microsoft Entra token scope for Azure Database for PostgreSQL.
_PG_TOKEN_SCOPE = "https://ossrdbms-aad.database.windows.net/.default"

# Holds the current request's organization UUID (as a string) for RLS.
# Empty string = no tenant context → every RLS policy evaluates to FALSE (no rows visible).
# Set via set_rls_org_id() before any DB session is used in a request or worker task.
_rls_org_id: ContextVar[str] = ContextVar("rls_org_id", default="")


def set_rls_org_id(org_id: str | None) -> Token[str]:
    return _rls_org_id.set(org_id or "")


def reset_rls_org_id(token: Token[str]) -> None:
    _rls_org_id.reset(token)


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


@event.listens_for(_SASession, "after_begin")
def _set_rls_context(session, transaction, connection) -> None:  # noqa: ANN001, ARG001
    # set_config(param, value, is_local=TRUE) is the parameterizable equivalent of
    # SET LOCAL — scopes the variable to the current transaction so it resets on
    # commit/rollback, keeping connection-pool connections clean between requests.
    # NULLIF(…, '')::uuid in the RLS policy returns NULL for an empty string, which
    # makes the USING clause evaluate to FALSE → no rows visible (safe default).
    connection.execute(
        text("SELECT set_config('app.organization_id', :oid, TRUE)"),
        {"oid": _rls_org_id.get()},
    )


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


@contextmanager
def system_db_session(org_id: UUID | str | None = None) -> Iterator[Session]:
    """Open a DB session with an explicit org RLS context.

    For use in background workers, Twilio webhooks, and other system-level code
    that has no request user. Sets the ContextVar before the session opens so the
    after_begin event picks up the correct org_id when the first transaction starts.

    org_id=None means no tenant context — all RLS-protected rows are hidden, which
    is the safe default for operations before the org is resolved.
    """
    token = set_rls_org_id(str(org_id) if org_id else None)
    try:
        with SessionLocal() as db:
            yield db
    finally:
        reset_rls_org_id(token)


def set_org_context(db: Session, org_id: UUID | str) -> None:
    """Set the RLS org context mid-transaction.

    Use when a single session first resolves the org (via an unrestricted lookup)
    and then needs to write to RLS-protected tables. Executes set_config within
    the current transaction — scoped by TRUE (LOCAL equivalent).
    """
    db.execute(
        text("SELECT set_config('app.organization_id', :oid, TRUE)"),
        {"oid": str(org_id)},
    )
