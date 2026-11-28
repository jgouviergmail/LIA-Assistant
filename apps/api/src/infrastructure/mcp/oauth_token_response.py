"""What an MCP authorization server's token endpoint answered: JSON, or a form (GitHub).

Some providers (GitHub) answer ``application/x-www-form-urlencoded`` despite the
``Accept: application/json`` the exchange sends. JSON is read first, the form second; a body
that is neither is refused, logged by its size alone (SEC-030: it is third-party text).
Extracted from ``oauth_flow.py`` (2026-11-25), which exchanges the code.
"""

from __future__ import annotations

import json
from contextlib import suppress
from typing import Any
from urllib.parse import parse_qs

import httpx
import structlog

logger = structlog.get_logger(__name__)


def parse_token_response(resp: httpx.Response) -> dict[str, Any]:
    """Parse a token endpoint's answer (JSON or form-urlencoded).

    Args:
        resp: The token endpoint's response.

    Returns:
        The token payload.

    Raises:
        ValueError: The body is neither JSON nor a form carrying an ``access_token``.
    """
    content_type = resp.headers.get("content-type", "")

    # Try JSON first (standard OAuth 2.0/2.1)
    if "json" in content_type:
        result: dict[str, Any] = resp.json()
        return result

    # Try JSON anyway (some servers don't set Content-Type correctly)
    with suppress(json.JSONDecodeError, ValueError):
        result = resp.json()
        return result

    # Fallback: application/x-www-form-urlencoded (GitHub convention)
    parsed = parse_qs(resp.text, keep_blank_values=True)
    if "access_token" in parsed:
        return {k: v[0] for k, v in parsed.items()}

    logger.error(
        "mcp_oauth_token_unparseable_response",
        content_type=content_type,
        # SEC-030: the body is unparseable *and* provider-controlled — the
        # worst case to echo. Size alone is enough to triage.
        body_bytes=len(resp.content),
    )
    raise ValueError(
        f"Token endpoint returned unparseable response "
        f"(Content-Type: {content_type}). Check server logs for details."
    )
