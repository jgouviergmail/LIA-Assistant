"""Whether what an MCP authorization server says comes from the issuer LIA asked.

Two checks of one identity, the issuer:

- a metadata document reached on ANOTHER host through a redirect is used only if it names
  the issuer whose address was asked (RFC 8414 §3.3): the host that was asked sent LIA there,
  the document must still be about it;
- a callback's ``iss`` is validated against the issuer recorded when the authorization
  started, BEFORE the authorization code goes anywhere (RFC 9207, spec 2026-07-28).

Extracted from ``oauth_flow.py`` (2026-11-18), which reads both.
"""

from __future__ import annotations

from typing import Any

import structlog

from src.infrastructure.observability.log_facts import url_host

logger = structlog.get_logger(__name__)


def names_issuer(document: dict[str, Any], issuer: str) -> bool:
    """Whether a metadata document names the issuer it was asked for (RFC 8414 §3.3).

    Args:
        document: The authorization server metadata that was read.
        issuer: The issuer whose well-known address was asked.

    Returns:
        True when both are the same identifier, a trailing slash apart.
    """
    named = document.get("issuer")
    return isinstance(named, str) and named.rstrip("/") == issuer.rstrip("/")


def refuse_another_issuer(iss: str | None, recorded_issuer: str | None) -> None:
    """Refuse a callback whose ``iss`` is not the issuer recorded at initiation (RFC 9207).

    Absent on either side, validation is skipped (many providers do not emit ``iss``). Both
    values are attacker-influenced URLs — log hosts only (SEC-030).

    Args:
        iss: The ``iss`` the authorization response carried, if any.
        recorded_issuer: The issuer recorded in the consumed state, if any.

    Raises:
        ValueError: When both are present and differ.
    """
    if iss is None or not recorded_issuer or iss == recorded_issuer:
        return
    logger.error(
        "mcp_oauth_iss_mismatch",
        expected_host=url_host(recorded_issuer) or "unparseable",
        received_host=url_host(iss) or "unparseable",
    )
    raise ValueError(
        "OAuth callback issuer mismatch: the authorization response "
        "did not come from the recorded authorization server. "
        "Refusing to redeem the authorization code."
    )
