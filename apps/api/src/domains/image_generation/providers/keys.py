"""The key an image client calls its vendor with (ADR-305).

One resolution for every image vendor, the chat factory's: the key entered in
Settings > Administration > LLM Configuration, else the environment's
(``_require_api_key``). Resolved BEFORE a client opens any transport, so a missing
key leaves nothing open behind it.
"""

from __future__ import annotations

from src.domains.image_generation.providers.base import ImageProviderNotConfiguredError
from src.infrastructure.llm.providers.adapter import API_KEY_NOT_CONFIGURED, _require_api_key


def require_provider_key(provider: str) -> str:
    """The provider's API key, resolved as the chat factory resolves it.

    Args:
        provider: The provider identifier.

    Returns:
        The key (Admin UI first, then the environment).

    Raises:
        ImageProviderNotConfiguredError: When neither holds a key — a clear
            failure beats a 401.
    """
    key = _require_api_key(provider)
    if key == API_KEY_NOT_CONFIGURED:
        raise ImageProviderNotConfiguredError(
            f"{provider} API key not configured. "
            "Set it via Settings > Administration > LLM Configuration."
        )
    return key


__all__ = ["require_provider_key"]
