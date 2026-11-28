"""How starting an MCP OAuth authorization can be refused.

Every refusal names itself with a stable code (``detail.code``) the web app translates in
the reader's language: the reason the flow raised (``MCPOAuthFailure``), under the prefix of
this door. It used to answer one English sentence for seven different causes.

No refusal answers 502 or 504. Those two statuses belong to the proxies between the API and
the browser, which replace an origin answer that carries one: measured 2026-11-18, a 502
this door answered — counted by the tunnel as it left — reached the page as a 503 the
browser could not read, and the person saw « Failed to fetch » where a reason was written.
A dependency that failed is a 424; what the person or the operator must change is a 4xx or a
503 of its own.

Kept in the domain because ``core/exceptions.py`` is size-frozen, like the skill library's
and the e-mail share's raisers.
"""

from __future__ import annotations

from typing import Final, NoReturn

from fastapi import status

from src.core.exceptions import BaseAPIException
from src.infrastructure.mcp.oauth_failure import MCPOAuthFailure
from src.infrastructure.startup.errors import StartupCompletenessError

_CODE_PREFIX: Final = "mcp_oauth_"
#: An authorization that failed for a reason the flow did not name (a defect of ours).
UNEXPECTED_CODE: Final = f"{_CODE_PREFIX}failed"
UNEXPECTED_STATUS: Final = status.HTTP_500_INTERNAL_SERVER_ERROR

#: What each refusal answers.
STATUSES: Final[dict[MCPOAuthFailure, int]] = {
    # The server the person added does not offer what the flow needs.
    MCPOAuthFailure.AUTHORIZATION_SERVER_NOT_FOUND: status.HTTP_424_FAILED_DEPENDENCY,
    MCPOAuthFailure.METADATA_UNAVAILABLE: status.HTTP_424_FAILED_DEPENDENCY,
    MCPOAuthFailure.PKCE_UNSUPPORTED: status.HTTP_424_FAILED_DEPENDENCY,
    MCPOAuthFailure.AUTHORIZATION_ENDPOINT_REFUSED: status.HTTP_424_FAILED_DEPENDENCY,
    # The person completes the server's settings (their own OAuth application).
    MCPOAuthFailure.CLIENT_REQUIRED: status.HTTP_422_UNPROCESSABLE_CONTENT,
    # The stored client belongs to an authorization server the server left.
    MCPOAuthFailure.ISSUER_CHANGED: status.HTTP_409_CONFLICT,
    # The operator configures the instance's callback address.
    MCPOAuthFailure.CALLBACK_NOT_CONFIGURED: status.HTTP_503_SERVICE_UNAVAILABLE,
}
if STATUSES.keys() != set(MCPOAuthFailure):
    raise StartupCompletenessError("MCP OAuth authorization refusals are incomplete")


def refusal_code(failure: MCPOAuthFailure) -> str:
    """The stable code a refusal answers with.

    Args:
        failure: Why the authorization could not start.

    Returns:
        The code the web app translates.
    """
    return f"{_CODE_PREFIX}{failure.value}"


def refuse_authorization(failure: MCPOAuthFailure | None, *, server_id: str) -> NoReturn:
    """Answer an authorization that could not start with its stable code.

    Args:
        failure: Why it could not start, or ``None`` for a failure the flow did not name.
        server_id: The server the authorization was for, for the log.

    Raises:
        BaseAPIException: With ``detail = {"code": code}``.
    """
    status_code = UNEXPECTED_STATUS if failure is None else STATUSES[failure]
    raise BaseAPIException(
        status_code=status_code,
        detail={"code": UNEXPECTED_CODE if failure is None else refusal_code(failure)},
        log_level="info" if status_code < 500 else "warning",
        log_event="user_mcp_oauth_refused",
        server_id=server_id,
    )
