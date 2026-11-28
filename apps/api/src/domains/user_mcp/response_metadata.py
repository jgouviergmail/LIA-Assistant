"""Non-secret MCP authentication requirements, including offline installations."""

from collections.abc import Mapping

from src.domains.user_mcp.models import UserMCPAuthType, UserMCPServer
from src.infrastructure.mcp.oauth_transport import (
    redirections_from_metadata,
    redirections_to_metadata,
)


def build_response_metadata(
    server: UserMCPServer, credentials: Mapping[str, object] | None
) -> dict[str, object]:
    """What a server's answer says about how it authenticates, without any secret.

    Args:
        server: The stored server row.
        credentials: Its decrypted credentials, when it stores readable ones.

    Returns:
        The header name, whether credentials and an OAuth client are stored, the scopes the
        person asked for, and the hosts the OAuth authorization was redirected to.
    """
    header = (
        credentials.get("header_name", server.required_header_name)
        if credentials
        else server.required_header_name
    )
    scopes = (server.oauth_metadata or {}).get("requested_scopes")
    # A server switched to another type may keep the discovery of its OAuth past.
    uses_oauth = server.auth_type == UserMCPAuthType.OAUTH2.value
    return {
        "header_name": header if isinstance(header, str) else None,
        "has_credentials": bool(server.credentials_encrypted),
        "has_oauth_credentials": bool(credentials and credentials.get("client_id")),
        "oauth_scopes": scopes if isinstance(scopes, str) else None,
        "oauth_redirections": redirections_to_metadata(
            redirections_from_metadata(server.oauth_metadata) if uses_oauth else ()
        ),
    }
