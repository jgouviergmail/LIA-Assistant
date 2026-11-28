"""Which scopes an MCP authorization asks for: ONE rule, the MCP authorization spec's.

The rungs, first that answers wins:

1. the scopes the person typed, verbatim (``requested_scopes`` of the server's form);
2. the ``scope`` the server's ``WWW-Authenticate`` challenge named (RFC 6750 §3);
3. the scopes the PROTECTED RESOURCE declares (RFC 9728 ``scopes_supported``);
4. the scopes its AUTHORIZATION SERVER publishes (RFC 8414 — the reference SDK's fallback);
5. none: the request carries no ``scope``.

Until 2026-11-25 LIA read rung 4 alone, so it asked Dropbox for the 39 scopes the
authorization server publishes (``files.permanent_delete`` and team administration among
them) where the resource declares 9. A rung that answers stops the descent even when its
answer is empty: a resource declaring no scope asks for none, never for its server's whole
list. A DISCOVERED selection (rungs 2-4) also asks for ``offline_access`` when the authorization
server publishes it (SEP-2207), so a refresh token can be issued — LIA registers every client
with the ``refresh_token`` grant; the person's own scopes are never added to. Rungs 2-4 match
``mcp.client.auth.utils.get_client_metadata_scopes`` (held by ``test_oauth_scopes.py``).

Every value here comes from a server's document, its cache or its challenge: it is reduced to
RFC 6749 §3.3 scope tokens, so nothing else can ride into an authorization request.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Literal

from src.core.constants import MCP_OAUTH_OFFLINE_ACCESS_SCOPE

#: Where a selection came from, said in the authorization's log.
ScopeSource = Literal["person", "challenge", "resource", "server", "none"]

#: The protected resource's own scopes, kept with a cached discovery. Its PRESENCE marks a
#: discovery made since 2026-11-25: an older cache is refreshed, never read as "no scope".
RESOURCE_SCOPES_KEY: Final[str] = "resource_scopes_supported"
#: The scope a ``WWW-Authenticate`` challenge named during the discovery, if any.
CHALLENGED_SCOPE_KEY: Final[str] = "challenged_scope"

# RFC 6749 §3.3: scope-token = 1*( %x21 / %x23-5B / %x5D-7E ).
_SCOPE_TOKEN = re.compile(r"[\x21\x23-\x5B\x5D-\x7E]+")


@dataclass(frozen=True, slots=True)
class ScopeSelection:
    """The scope an authorization asks for, and the rung it came from.

    Attributes:
        scope: The space-separated scope, or ``None`` when the request carries none.
        source: The rung that answered.
    """

    scope: str | None
    source: ScopeSource

    @property
    def tokens(self) -> tuple[str, ...]:
        """The selected scope tokens, in order."""
        return tuple(self.scope.split()) if self.scope else ()

    @property
    def asks_offline_access(self) -> bool:
        """Whether the selection asks for a refresh token (``offline_access``)."""
        return MCP_OAUTH_OFFLINE_ACCESS_SCOPE in self.tokens


def _tokens_of_text(text: str) -> tuple[str, ...]:
    return tuple(token for token in text.split() if _SCOPE_TOKEN.fullmatch(token))


def declared_scopes(value: object) -> list[str] | None:
    """The scope tokens a document's ``scopes_supported`` declares.

    Args:
        value: The document's (or its cache's) value, as read: a list when the field is honest.

    Returns:
        The valid tokens in order, possibly none; ``None`` when the value is no list (nothing
        declared).
    """
    if not isinstance(value, list):
        return None
    return [item for item in value if isinstance(item, str) and _SCOPE_TOKEN.fullmatch(item)]


def _discovered(
    challenged: str | None, resource_scopes: object, server_tokens: list[str] | None
) -> tuple[tuple[str, ...], ScopeSource] | None:
    if challenged is not None:
        return _tokens_of_text(challenged), "challenge"
    resource_tokens = declared_scopes(resource_scopes)
    if resource_tokens is not None:
        return tuple(resource_tokens), "resource"
    if server_tokens is not None:
        return tuple(server_tokens), "server"
    return None


def select_authorization_scope(
    *,
    requested: str | None,
    challenged: str | None,
    resource_scopes: object,
    server_scopes: object,
) -> ScopeSelection:
    """The scope an MCP authorization asks for (module docstring: the rungs).

    Args:
        requested: The scopes the person typed, if any (blank is no choice).
        challenged: The ``scope`` of the server's ``WWW-Authenticate`` challenge, if one was seen.
        resource_scopes: The protected resource's ``scopes_supported``, as read.
        server_scopes: The authorization server's ``scopes_supported``, as read.

    Returns:
        The selection and the rung it came from.
    """
    if requested and requested.strip():
        return ScopeSelection(scope=" ".join(requested.split()), source="person")
    server_tokens = declared_scopes(server_scopes)
    discovered = _discovered(challenged, resource_scopes, server_tokens)
    if discovered is None:
        return ScopeSelection(scope=None, source="none")
    tokens, source = discovered
    if (
        server_tokens is not None
        and MCP_OAUTH_OFFLINE_ACCESS_SCOPE in server_tokens
        and MCP_OAUTH_OFFLINE_ACCESS_SCOPE not in tokens
    ):
        tokens = (*tokens, MCP_OAUTH_OFFLINE_ACCESS_SCOPE)
    return ScopeSelection(scope=" ".join(tokens) or None, source=source)
