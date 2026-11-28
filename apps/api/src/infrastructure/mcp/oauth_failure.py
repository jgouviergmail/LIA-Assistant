"""Why an MCP OAuth authorization could not start.

The flow used to raise a bare ``ValueError`` from seven different places, and the one
reader of that failure logged its type: on 2026-11-18 a production failure could only be
told apart by replaying the discovery inside the container. Each reason now has a name the
flow raises and the authorization door reads (``domains/user_mcp/authorization_errors``),
so the log says which one happened and the screen states it in the person's language.
"""

from __future__ import annotations

from enum import StrEnum


class MCPOAuthFailure(StrEnum):
    """Why an authorization could not start."""

    #: Nothing the server publishes names an authorization server.
    AUTHORIZATION_SERVER_NOT_FOUND = "authorization_server_not_found"
    #: The authorization server is named, and its metadata could not be read.
    METADATA_UNAVAILABLE = "metadata_unavailable"
    #: The authorization server does not offer PKCE S256, which MCP requires.
    PKCE_UNSUPPORTED = "pkce_unsupported"
    #: No OAuth client is stored and the authorization server registers none.
    CLIENT_REQUIRED = "client_required"
    #: The authorization server changed and the stored client cannot be re-registered.
    ISSUER_CHANGED = "issuer_changed"
    #: This instance has no OAuth callback address (MCP_USER_OAUTH_CALLBACK_BASE_URL).
    CALLBACK_NOT_CONFIGURED = "callback_not_configured"
    #: The authorization endpoint is not an HTTPS address on a public host.
    AUTHORIZATION_ENDPOINT_REFUSED = "authorization_endpoint_refused"


class MCPOAuthFlowError(ValueError):
    """An authorization that could not start, with the reason it names.

    A ``ValueError`` on purpose: the flow's other callers catch that type.
    """

    def __init__(self, failure: MCPOAuthFailure, message: str) -> None:
        """Name the failure.

        Args:
            failure: Why the authorization could not start.
            message: The technical sentence, for an exception chain only: it may quote an
                address the server published and never reaches a log or an answer.
        """
        super().__init__(message)
        self.failure = failure
