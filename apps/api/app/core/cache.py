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


def cache_epoch(r: redis_lib.Redis, key: str) -> int | None:
    """Read the key's bust-epoch BEFORE querying the DB, and hand it back to
    cache_set. Guards the read-modify-write race: a list read that started
    before a concurrent write commits would otherwise re-populate the cache
    with pre-write rows AFTER that write busted it — serving a stale list
    (missing the row just created) until the next bust/TTL. Found live as the
    intermittently-failing grouped-inbox e2e."""
    try:
        return int(r.get(f"{key}:epoch") or 0)
    except Exception:
        return None


def cache_set(
    r: redis_lib.Redis,
    key: str,
    value: list,
    ttl: int = CACHE_TTL,
    epoch: int | None = None,
) -> None:
    try:
        if epoch is not None:
            current = int(r.get(f"{key}:epoch") or 0)
            if current != epoch:
                return  # a write busted the key while we were reading — stale
        r.setex(key, ttl, json.dumps(value))
    except Exception:
        pass


def cache_bust(r: redis_lib.Redis, *keys: str) -> None:
    try:
        if keys:
            r.delete(*keys)
            pipe = r.pipeline()
            for key in keys:
                pipe.incr(f"{key}:epoch")
                pipe.expire(f"{key}:epoch", 24 * 3600)
            pipe.execute()
    except Exception:
        pass
