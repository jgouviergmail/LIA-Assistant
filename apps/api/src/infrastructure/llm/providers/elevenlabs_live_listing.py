"""What an ElevenLabs key can open as a LIVE conversation: its agents (ADR-300 wave 4).

The same seam as ``gemini_live_listing`` and ``openai_live_listing``, for the
same reason: the live provider (``domains/live/providers/elevenlabs_live.py``)
offers the listing in the connector form and the API-key verifier
(``domains/connectors``) accepts a key on it, so ``connectors`` never imports
``live`` nor ``telephony``.

One page of the agents listing, the largest the endpoint serves: a workspace
holding more agents than that is not a personal account. The HTTP client is
built per call on the PERSON's key and never kept (the singleton rule);
``http_client`` is the seam the tests replace with a ``MockTransport``.
"""

from __future__ import annotations

from typing import Any

import httpx

from src.core.constants import (
    DEFAULT_ELEVENLABS_BASE_URL,
    ELEVENLABS_LIVE_AGENTS_PAGE_SIZE,
    OPENAI_LIVE_HTTP_TIMEOUT_SECONDS,
)
from src.infrastructure.utils.tls_context import shared_http1_tls_context

#: ElevenLabs authenticates with this header, never a bearer token.
AUTH_HEADER = "xi-api-key"


def http_client(*, timeout: float = OPENAI_LIVE_HTTP_TIMEOUT_SECONDS) -> httpx.AsyncClient:
    """A per-call HTTP client on the provider's base URL (a seam the tests replace)."""
    return httpx.AsyncClient(
        base_url=DEFAULT_ELEVENLABS_BASE_URL, timeout=timeout, verify=shared_http1_tls_context()
    )


async def list_agents(api_key: str) -> list[tuple[str, str]]:
    """The agents of the workspace as ``(agent_id, name)``, in the listing's order.

    Args:
        api_key: The person's ElevenLabs key.

    Returns:
        One page of agents; a row without an id is skipped.

    Raises:
        httpx.HTTPStatusError: The provider refused the key or the listing.
    """
    async with http_client() as client:
        response = await client.get(
            "/convai/agents",
            headers={AUTH_HEADER: api_key},
            params={"page_size": ELEVENLABS_LIVE_AGENTS_PAGE_SIZE},
        )
        response.raise_for_status()
        payload = response.json()
    rows = payload.get("agents", []) if isinstance(payload, dict) else []
    return [
        (str(row["agent_id"]), str(row.get("name") or row["agent_id"]))
        for row in rows
        if isinstance(row, dict) and row.get("agent_id")
    ]


async def list_voices(api_key: str) -> list[dict[str, Any]]:
    """The voices of the person's own library, as the vendor serves them.

    One answer holds them all (measured 2026-11-25: 52 voices, no cursor), each
    with what the vendor declares of it: the language it was made in
    (``labels.language``), who made it (``category``), and the languages it was
    verified in with their locale (``verified_languages``).

    Args:
        api_key: The person's ElevenLabs key.

    Returns:
        The voice rows; an answer without a list holds none.

    Raises:
        httpx.HTTPStatusError: The provider refused the key or the listing.
    """
    async with http_client() as client:
        response = await client.get("/voices", headers={AUTH_HEADER: api_key})
        response.raise_for_status()
        payload = response.json()
    rows = payload.get("voices") if isinstance(payload, dict) else None
    return [row for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []


__all__ = ["AUTH_HEADER", "http_client", "list_agents", "list_voices"]
