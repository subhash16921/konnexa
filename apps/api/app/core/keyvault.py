"""Key Vault secret access.

Thin wrapper over azure-keyvault-secrets used to store per-tenant secrets that
must never live in the database — notably Twilio subaccount auth tokens.

Auth is passwordless via DefaultAzureCredential (the Container App's managed
identity in Azure; az-cli / env credentials locally). When ``azure_key_vault_url``
is unset (local dev, unit tests) we fall back to a process-local in-memory store
so the rest of the app works without an Azure dependency.

Key Vault secret names may only contain alphanumerics and dashes; callers should
pass names that already satisfy that (e.g. ``twilio-subaccount-AC...``).
"""

from __future__ import annotations

import logging
from functools import lru_cache

from app.core.config import settings

log = logging.getLogger(__name__)

# Process-local fallback used only when no Key Vault URL is configured.
_memory_store: dict[str, str] = {}


def _using_real_vault() -> bool:
    return bool(settings.azure_key_vault_url)


@lru_cache
def _client():
    """Return a cached SecretClient. Only called when a vault URL is configured."""
    from azure.identity import DefaultAzureCredential
    from azure.keyvault.secrets import SecretClient

    credential = DefaultAzureCredential()
    return SecretClient(vault_url=settings.azure_key_vault_url, credential=credential)


def set_secret(name: str, value: str) -> None:
    """Create or update a secret."""
    if not _using_real_vault():
        log.warning("Key Vault not configured; storing secret %r in memory (dev only).", name)
        _memory_store[name] = value
        return
    _client().set_secret(name, value)


def get_secret(name: str) -> str | None:
    """Return a secret value, or None if it does not exist."""
    if not _using_real_vault():
        return _memory_store.get(name)
    from azure.core.exceptions import ResourceNotFoundError

    try:
        return _client().get_secret(name).value
    except ResourceNotFoundError:
        return None


def delete_secret(name: str) -> None:
    """Delete a secret. No-op if it does not exist."""
    if not _using_real_vault():
        _memory_store.pop(name, None)
        return
    from azure.core.exceptions import ResourceNotFoundError

    try:
        _client().begin_delete_secret(name)
    except ResourceNotFoundError:
        pass
