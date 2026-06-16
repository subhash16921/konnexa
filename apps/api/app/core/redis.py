from __future__ import annotations

import redis

from app.core.config import settings


def get_redis() -> redis.Redis:
    """Return a Redis client. decode_responses=True so all values are str."""
    return redis.from_url(settings.redis_url, decode_responses=True)
