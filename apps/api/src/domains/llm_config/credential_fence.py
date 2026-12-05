"""Bind an account-dependent result to the credential actually used to obtain it."""

import hashlib
import hmac

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import OLLAMA_PROVIDER_NAME
from src.core.security.utils import decrypt_data
from src.domains.llm_config.models import ProviderApiKey
from src.infrastructure.llm.providers.ollama_urls import environment_ollama_url


def credential_fingerprint(api_key: str) -> str:
    """An internal comparison value, never a public identifier or log field."""
    return hashlib.sha256(api_key.encode()).hexdigest()


async def credential_is_current(db: AsyncSession, provider: str, fingerprint: str | None) -> bool:
    """Compare fresh SQL and hold a shared row lock through the caller's write.

    UPDATE/DELETE of that credential waits until this transaction completes.
    No vendor operation belongs inside this transaction. A worker's cache is
    not an authority here, and absent or unreadable credentials fail closed.

    One credential may be named OUTSIDE the table: the address of the instance's
    Ollama server, which the environment gives when no administrator set one
    (the same order as every reader of that address). It cannot change under a
    running worker, so there is no row to lock for it.
    """
    if fingerprint is None:
        return False
    encrypted = await db.scalar(
        select(ProviderApiKey.encrypted_key)
        .where(ProviderApiKey.provider == provider)
        .with_for_update(read=True)
    )
    key = ""
    if encrypted is not None:
        try:
            key = decrypt_data(encrypted)
        except ValueError:
            return False
    if not key.strip() and provider == OLLAMA_PROVIDER_NAME:
        key = environment_ollama_url() or ""
    return bool(key) and hmac.compare_digest(credential_fingerprint(key), fingerprint)
