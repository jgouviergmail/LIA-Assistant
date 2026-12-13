"""Composio refusals: closed codes the browser translates, never the vendor's words.

Every refusal leaves through the application's central door (``raise_private_refusal``):
``detail.error_code`` is one of :class:`ComposioRefusal`, and nothing the person or the
vendor wrote is in the response or the log. A vendor failure is translated by ONE total
table (:data:`VENDOR_REFUSALS`), held complete against ``ComposioErrorCode`` by a test.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Final, NoReturn

from src.core.exceptions_domains import raise_private_refusal
from src.domains.connectors.clients.composio_models import ComposioError, ComposioErrorCode


class ComposioRefusal(StrEnum):
    """Why a Composio request of the person's was refused."""

    #: Composio is switched off on the instance, or the person's connector is not active.
    PLATFORM_UNAVAILABLE = "COMPOSIO_PLATFORM_UNAVAILABLE"
    #: The vendor refused the person's key.
    KEY_REJECTED = "COMPOSIO_KEY_REJECTED"
    #: The toolkit needs an auth configuration the person's Composio project lacks.
    SETUP_REQUIRED = "COMPOSIO_SETUP_REQUIRED"
    #: The Composio session behind a server is gone: the server needs repairing.
    SESSION_MISSING = "COMPOSIO_SESSION_MISSING"
    #: The vendor knows no such toolkit or account.
    NOT_FOUND = "COMPOSIO_NOT_FOUND"
    #: The vendor asked to slow down.
    RATE_LIMITED = "COMPOSIO_RATE_LIMITED"
    #: The vendor did not answer usably.
    UNAVAILABLE = "COMPOSIO_UNAVAILABLE"
    #: The vendor refused the request itself.
    INVALID_REQUEST = "COMPOSIO_INVALID_REQUEST"
    #: The account holds its maximum of MCP servers.
    SERVER_LIMIT = "COMPOSIO_SERVER_LIMIT"
    #: A choice of tools the toolkit or the per-server cap does not allow.
    TOOLS_INVALID = "COMPOSIO_TOOLS_INVALID"
    #: The server named is not one of the person's Composio servers.
    NOT_MANAGED = "COMPOSIO_NOT_MANAGED"
    #: The instance has no public address to bring the person back to
    #: (``MCP_USER_OAUTH_CALLBACK_BASE_URL`` unset): only toolkits needing no account work.
    RETURN_UNCONFIGURED = "COMPOSIO_RETURN_UNCONFIGURED"
    #: A project auth config was asked for a toolkit that needs none.
    SETUP_NOT_NEEDED = "COMPOSIO_SETUP_NOT_NEEDED"
    #: The values given are not what the toolkit's scheme asks (a scheme it has not, a
    #: value it does not ask, a required one missing).
    SETUP_INVALID = "COMPOSIO_SETUP_INVALID"
    #: The person's project already holds an auth config for the toolkit.
    SETUP_EXISTS = "COMPOSIO_SETUP_EXISTS"


#: A vendor failure → the refusal and its HTTP status.
VENDOR_REFUSALS: Final[Mapping[ComposioErrorCode, tuple[ComposioRefusal, int]]] = MappingProxyType(
    {
        ComposioErrorCode.KEY_REJECTED: (ComposioRefusal.KEY_REJECTED, 400),
        ComposioErrorCode.SETUP_REQUIRED: (ComposioRefusal.SETUP_REQUIRED, 409),
        ComposioErrorCode.SESSION_MISSING: (ComposioRefusal.SESSION_MISSING, 409),
        ComposioErrorCode.NOT_FOUND: (ComposioRefusal.NOT_FOUND, 404),
        ComposioErrorCode.RATE_LIMITED: (ComposioRefusal.RATE_LIMITED, 429),
        ComposioErrorCode.UNAVAILABLE: (ComposioRefusal.UNAVAILABLE, 503),
        ComposioErrorCode.INVALID_REQUEST: (ComposioRefusal.INVALID_REQUEST, 400),
    }
)


def refuse(code: ComposioRefusal, status: int) -> NoReturn:
    """Refuse a Composio request with its closed code.

    Args:
        code: Why.
        status: The HTTP status.

    Raises:
        BaseAPIException: Always.
    """
    raise_private_refusal(code.value, status, log_event="composio_request_refused")


def refuse_vendor(error: ComposioError) -> NoReturn:
    """Refuse a request the vendor failed, by the failure's code alone.

    Args:
        error: The vendor's failure (its message never kept).

    Raises:
        BaseAPIException: Always.
    """
    code, status = VENDOR_REFUSALS[error.code]
    refuse(code, status)
