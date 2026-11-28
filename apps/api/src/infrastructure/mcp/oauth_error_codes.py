"""What of an MCP authorization server's error may reach a log (SEC-030).

An MCP authorization server is a third party: its response body is arbitrary text we do
not control, so it must never reach the logs — a provider can echo a code, a token, PII or
a CRLF-injected line, and no generic PII filter can reliably sanitise opaque vendor text.
Only a code matching this allowlist is logged; anything else (``error_description``
included) is dropped.

Extracted from ``oauth_flow.py`` (2026-11-18) when the flow gained its redirect door: one
concern, read by the flow, the token refresh and the callback route.
"""

from __future__ import annotations

import json

import httpx

# RFC 6749 §5.2, RFC 8628 §3.5, and the documented Microsoft
# interaction_required extension.
_OAUTH_ERROR_CODES: frozenset[str] = frozenset(
    {
        "invalid_request",
        "invalid_client",
        "invalid_grant",
        "interaction_required",
        "unauthorized_client",
        "unsupported_grant_type",
        "invalid_scope",
        "access_denied",
        "expired_token",
        "authorization_pending",
        "slow_down",
    }
)


def safe_oauth_error_code_value(code: str | None) -> str | None:
    """Return ``code`` only when it is an allowlisted OAuth error code.

    Shared allowlist gate (SEC-030): callback/redirect handlers must never
    log or reflect provider-controlled free text — only a known code survives.

    Args:
        code: Raw ``error`` value received from an authorization server.

    Returns:
        The code when allowlisted, ``None`` otherwise.
    """
    return code if isinstance(code, str) and code in _OAUTH_ERROR_CODES else None


def safe_oauth_error_code(response: httpx.Response) -> str | None:
    """Extract the OAuth ``error`` code from a response, if it is a known one.

    Args:
        response: Token/authorization endpoint response.

    Returns:
        The allowlisted error code when the body is JSON and carries one from
        the allowlist; ``None`` otherwise. Never returns provider-controlled free text.
    """
    try:
        payload = response.json()
    except json.JSONDecodeError, ValueError:
        return None
    if not isinstance(payload, dict):
        return None
    return safe_oauth_error_code_value(payload.get("error"))
