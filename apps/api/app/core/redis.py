from __future__ import annotations

import redis
from redis.backoff import ExponentialBackoff
from redis.retry import Retry

from app.core.config import settings

_RETRY = Retry(ExponentialBackoff(cap=0.5, base=0.1), retries=3)
_SOCKET_TIMEOUT = 5  # seconds
_SOCKET_CONNECT_TIMEOUT = 5


class _EntraRedisCredentialProvider(redis.credentials.CredentialProvider):
    """Supplies a fresh Microsoft Entra token as the Redis password on each
    (re)connect. The managed identity's object id is the Entra username."""

    _SCOPE = "https://redis.azure.com/.default"

    def __init__(self, object_id: str) -> None:
        from azure.identity import DefaultAzureCredential

        self._object_id = object_id
        self._credential = DefaultAzureCredential()

    def get_credentials(self) -> tuple[str, str]:
        token = self._credential.get_token(self._SCOPE).token
        return (self._object_id, token)


def _make_sync_client() -> redis.Redis:
    if settings.azure_redis_host and settings.azure_redis_object_id:
        return redis.Redis(
            host=settings.azure_redis_host,
            port=settings.azure_redis_port,
            ssl=True,
            decode_responses=True,
            credential_provider=_EntraRedisCredentialProvider(settings.azure_redis_object_id),
            retry=_RETRY,
            retry_on_error=[redis.exceptions.ConnectionError, redis.exceptions.TimeoutError],
            socket_timeout=_SOCKET_TIMEOUT,
            socket_connect_timeout=_SOCKET_CONNECT_TIMEOUT,
        )
    return redis.from_url(
        settings.redis_url,
        decode_responses=True,
        retry=_RETRY,
        retry_on_error=[redis.exceptions.ConnectionError, redis.exceptions.TimeoutError],
        socket_timeout=_SOCKET_TIMEOUT,
        socket_connect_timeout=_SOCKET_CONNECT_TIMEOUT,
    )


def _make_async_client() -> redis.asyncio.Redis:
    import redis.asyncio as aioredis

    if settings.azure_redis_host and settings.azure_redis_object_id:
        return aioredis.Redis(
            host=settings.azure_redis_host,
            port=settings.azure_redis_port,
            ssl=True,
            decode_responses=True,
            credential_provider=_EntraRedisCredentialProvider(settings.azure_redis_object_id),
            socket_timeout=_SOCKET_TIMEOUT,
            socket_connect_timeout=_SOCKET_CONNECT_TIMEOUT,
        )
    return aioredis.from_url(
        settings.redis_url,
        decode_responses=True,
        socket_timeout=_SOCKET_TIMEOUT,
        socket_connect_timeout=_SOCKET_CONNECT_TIMEOUT,
    )


# Module-level singletons — one connection pool per process, shared across all
# callers. Previously get_redis() / get_async_redis() each created a new pool
# on every call; this collapses that to a single pool per client type.
_sync_client: redis.Redis | None = None
_async_client: redis.asyncio.Redis | None = None


def get_redis() -> redis.Redis:
    """Return the shared sync Redis client (connection-pooled, Entra/MI preferred)."""
    global _sync_client
    if _sync_client is None:
        _sync_client = _make_sync_client()
    return _sync_client


def get_async_redis() -> redis.asyncio.Redis:
    """Return the shared async Redis client (SSE pub/sub, Entra/MI preferred)."""
    global _async_client
    if _async_client is None:
        _async_client = _make_async_client()
    return _async_client
