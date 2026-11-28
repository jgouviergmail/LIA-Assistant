"""Where an MCP server's OAuth discovery documents live, and what makes one usable.

The addresses follow the standards that place them (RFC 9728 for a protected resource,
RFC 8414 and OpenID Connect Discovery 1.0 for an authorization server). A document is used
only when it holds what the flow reads: a protected-resource document naming an
authorization server, or an authorization server's metadata with its authorization
endpoint. Anything else is passed over, so discovery moves on to its next strategy.

What a discovery keeps of them is here too: the authorization server's metadata
(``MCPAuthServerMetadata``, with what the resource declared and the challenge named) and a
``WWW-Authenticate`` parameter. Extracted from ``oauth_flow.py`` (2026-11-18 and 2026-11-25),
which reads them all.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlparse

from src.infrastructure.mcp.oauth_scopes import (
    CHALLENGED_SCOPE_KEY,
    RESOURCE_SCOPES_KEY,
    declared_scopes,
)

#: The names the discovery documents take under ``/.well-known/`` (RFC 8414, OpenID Connect
#: Discovery 1.0, RFC 9728).
_AUTHORIZATION_SERVER_DOCUMENT = "oauth-authorization-server"
_OPENID_DOCUMENT = "openid-configuration"
_PROTECTED_RESOURCE_DOCUMENT = "oauth-protected-resource"


def _origin_and_path(url: str) -> tuple[str, str]:
    """A URL's scheme and host, and its path without a trailing slash (``""`` for none)."""
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}", parsed.path.rstrip("/")


def authorization_metadata_urls(issuer: str) -> list[str]:
    """Where an authorization server's metadata may live, in the order they are read (2026-11-14).

    An issuer with a path: RFC 8414 §3.1 inserts the well-known name between the host and the
    path, then OpenID Connect's insertion and its appending, as the MCP authorization
    specification reads them; the host's root documents come last, for a server publishing there
    despite its path. An issuer without a path: the host's documents. Measured: Stripe's MCP
    authorization server (issuer ``…/mcp``) publishes at the inserted address alone.

    Args:
        issuer: The authorization server's issuer identifier.

    Returns:
        The candidate addresses, the most specific first.
    """
    origin, path = _origin_and_path(issuer)
    root = [
        f"{origin}/.well-known/{_AUTHORIZATION_SERVER_DOCUMENT}",
        f"{origin}/.well-known/{_OPENID_DOCUMENT}",
    ]
    if not path:
        return root
    return [
        f"{origin}/.well-known/{_AUTHORIZATION_SERVER_DOCUMENT}{path}",
        f"{origin}/.well-known/{_OPENID_DOCUMENT}{path}",
        f"{origin}{path}/.well-known/{_OPENID_DOCUMENT}",
        *root,
    ]


def resource_metadata_urls(resource: str) -> list[str]:
    """Where a protected resource describes itself: the host's root document, then its path
    inserted as RFC 9728 §3.1 places it.

    The host's document keeps its precedence on purpose (measured 2026-11-14): Asana publishes
    both for ``…/v2/mcp``, naming two authorization servers, and the host's — the one with
    dynamic registration — is the one every sign-in was made against. The path's document only
    serves a resource that publishes no other.

    Args:
        resource: The MCP server's address.

    Returns:
        The candidate addresses, in the order they are read.
    """
    origin, path = _origin_and_path(resource)
    root = f"{origin}/.well-known/{_PROTECTED_RESOURCE_DOCUMENT}"
    return [root, f"{origin}/.well-known/{_PROTECTED_RESOURCE_DOCUMENT}{path}"] if path else [root]


def named_authorization_server(document: dict[str, Any]) -> str | None:
    """The authorization server a protected-resource document names first (RFC 9728).

    Until 2026-11-18 an empty ``authorization_servers`` list raised ``IndexError``, which the
    authorization read as an unknown failure instead of trying the next strategy.

    Args:
        document: A protected-resource document.

    Returns:
        The first authorization server's identifier, or ``None`` when it names no usable one.
    """
    servers = document.get("authorization_servers")
    first = servers[0] if isinstance(servers, list) and servers else None
    return first if isinstance(first, str) and first else None


def is_server_metadata(document: dict[str, Any]) -> bool:
    """Whether a document is authorization server metadata a flow can run with.

    Args:
        document: A document read at an authorization server's metadata address.

    Returns:
        True when it names an authorization endpoint.
    """
    return "authorization_endpoint" in document


# RFC 7235 §2.1 auth-param: token BWS "=" BWS ( token / quoted-string ). Read left to right,
# each match consumes its quoted value whole, so a "name=" written INSIDE another parameter's
# value (an ``error_description`` quoting a scope) is never taken for a parameter.
_AUTH_PARAM = re.compile(
    r'([!#$%&\'*+.^_`|~0-9A-Za-z-]+)[ \t]*=[ \t]*(?:"((?:[^"\\]|\\.)*)"|([^\s,"]*))'
)


def www_authenticate_parameter(header: str, name: str) -> str | None:
    """One auth-param of a ``WWW-Authenticate`` header (RFC 7235 §2.1), quoted or bare.

    Args:
        header: The header's value.
        name: The parameter's name, compared without case as the RFC says.

    Returns:
        The value with its quoting undone, or ``None`` when the header carries no such parameter.
    """
    for match in _AUTH_PARAM.finditer(header):
        found, quoted, bare = match.groups()
        if found.lower() == name.lower():
            return re.sub(r"\\(.)", r"\1", quoted) if quoted is not None else bare
    return None


class MCPAuthServerMetadata:
    """Parsed OAuth authorization server metadata, with what the discovery learnt beside it.

    ``resource_scopes_supported`` and ``challenged_scope`` are what the protected resource
    declared and what its ``WWW-Authenticate`` challenge named (``oauth_scopes``). The discovery
    sets them from THOSE documents, and only our own cache gives them back (``from_cache``): an
    authorization server's document never speaks for the resource, whatever keys it carries. A
    scope list is reduced to scope tokens, ``None`` when nothing was declared.
    """

    def __init__(
        self,
        data: dict[str, Any],
        *,
        resource_scopes: object = None,
        challenged_scope: object = None,
    ) -> None:
        self.issuer = data.get("issuer", "")
        self.authorization_endpoint = data.get("authorization_endpoint", "")
        self.token_endpoint = data.get("token_endpoint", "")
        self.registration_endpoint = data.get("registration_endpoint")
        self.scopes_supported = declared_scopes(data.get("scopes_supported"))
        self.code_challenge_methods_supported = data.get("code_challenge_methods_supported", [])
        self.resource_scopes_supported = declared_scopes(resource_scopes)
        self.challenged_scope: str | None = (
            challenged_scope if isinstance(challenged_scope, str) else None
        )
        self.raw = data

    @classmethod
    def from_cache(cls, cached: dict[str, Any]) -> MCPAuthServerMetadata:
        """A discovery read back from the server record's cache (``_metadata_cache``).

        Args:
            cached: The cached discovery.

        Returns:
            The metadata, with what the resource declared and the challenge named.
        """
        return cls(
            cached,
            resource_scopes=cached.get(RESOURCE_SCOPES_KEY),
            challenged_scope=cached.get(CHALLENGED_SCOPE_KEY),
        )

    @property
    def supports_pkce_s256(self) -> bool:
        """Whether the server publishes PKCE ``S256`` (the MCP authorization spec requires it)."""
        return "S256" in self.code_challenge_methods_supported
