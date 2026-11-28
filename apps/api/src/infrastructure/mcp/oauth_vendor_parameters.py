"""Authorization parameters a vendor's server requires beyond OAuth: DECLARED, never inferred.

Neither OAuth 2.1 nor the MCP authorization spec has a vendor parameter, yet a server may
withhold what a client needs unless one is sent. Each entry names the server by its ISSUER
(RFC 8414: the value its metadata carries, which the discovery checks), what it requires, why,
where the vendor says so and when it was measured. Keyed by the authorization server and not by
the MCP address, an entry serves a server added from the catalogue and one typed by hand alike,
and the flow branches on no vendor's name. A parameter never replaces one of the protocol's:
``oauth_flow.initiate_flow`` adds it only where the request has no such key.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from types import MappingProxyType
from typing import Final


@dataclass(frozen=True, slots=True)
class VendorAuthorizationParameters:
    """What one authorization server requires on its authorization request.

    Attributes:
        issuer: The server's issuer, exactly as its metadata publishes it.
        parameters: The query parameters to add, by name.
        reason: What goes wrong without them (technical English).
        source: Where the vendor documents them.
        measured: When the requirement was measured.
    """

    issuer: str
    parameters: Mapping[str, str]
    reason: str
    source: str
    measured: date


VENDOR_AUTHORIZATION_PARAMETERS: Final[tuple[VendorAuthorizationParameters, ...]] = (
    VendorAuthorizationParameters(
        issuer="https://www.dropbox.com",
        parameters=MappingProxyType({"token_access_type": "offline"}),
        reason=(
            "Dropbox issues a refresh token only when the authorization URL carries "
            "token_access_type=offline; without it the 4-hour access token cannot be renewed "
            "and the person has to sign in again."
        ),
        source="https://docs.dropboxapi.com/dropbox-api/docs/oauth",
        measured=date(2026, 11, 25),
    ),
)

_NONE: Final[Mapping[str, str]] = MappingProxyType({})
_BY_ISSUER: Final[Mapping[str, Mapping[str, str]]] = MappingProxyType(
    {entry.issuer: entry.parameters for entry in VENDOR_AUTHORIZATION_PARAMETERS}
)


def vendor_parameters_for(issuer: str | None) -> Mapping[str, str]:
    """The parameters the authorization server ``issuer`` requires, if it is declared.

    Args:
        issuer: The authorization server's issuer, as its metadata publishes it.

    Returns:
        The declared parameters (read-only), empty for an issuer the table does not name.
    """
    return _BY_ISSUER.get(issuer, _NONE) if issuer else _NONE
