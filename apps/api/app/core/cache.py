from __future__ import annotations

import json

import redis as redis_lib

CACHE_TTL = 60  # seconds — safety net; writes actively bust the key

# Org contacts list (default first page) — bust from every write path that
# creates or mutates contacts, including campaign CSV uploads.
CONTACTS_LIST_CACHE_KEY = "cache:contacts:{}"


def cache_get(r: redis_lib.Redis, key: str) -> list | None:
    try:
        raw = r.get(key)
        return json.loads(raw) if raw is not None else None
    except Exception:
        return None


def cache_set(r: redis_lib.Redis, key: str, value: list, ttl: int = CACHE_TTL) -> None:
    try:
        r.setex(key, ttl, json.dumps(value))
    except Exception:
        pass


def cache_bust(r: redis_lib.Redis, *keys: str) -> None:
    try:
        if keys:
            r.delete(*keys)
    except Exception:
        pass
