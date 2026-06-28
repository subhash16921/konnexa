from __future__ import annotations

from functools import lru_cache

import redis

from app.core.config import settings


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


@lru_cache(maxsize=1)
def _entra_provider(object_id: str) -> _EntraRedisCredentialProvider:
    # Cached so DefaultAzureCredential (and its token cache) is reused across calls.
    return _EntraRedisCredentialProvider(object_id)


def get_redis() -> redis.Redis:
    """Return a Redis client. decode_responses=True so all values are str.

    Prefer passwordless Entra/managed-identity auth (azure_redis_host); fall back
    to the redis_url connection string when MI auth is not configured (local/test).
    """
    if settings.azure_redis_host and settings.azure_redis_object_id:
        return redis.Redis(
            host=settings.azure_redis_host,
            port=settings.azure_redis_port,
            ssl=True,
            decode_responses=True,
            credential_provider=_entra_provider(settings.azure_redis_object_id),
        )
    return redis.from_url(settings.redis_url, decode_responses=True)


def get_async_redis() -> redis.asyncio.Redis:
    """Async Redis client (e.g. for SSE pub/sub), with the same Entra/MI preference
    as get_redis(). The credential provider's async path falls back to the sync one."""
    import redis.asyncio as aioredis

    if settings.azure_redis_host and settings.azure_redis_object_id:
        return aioredis.Redis(
            host=settings.azure_redis_host,
            port=settings.azure_redis_port,
            ssl=True,
            decode_responses=True,
            credential_provider=_entra_provider(settings.azure_redis_object_id),
        )
    return aioredis.from_url(settings.redis_url, decode_responses=True)
