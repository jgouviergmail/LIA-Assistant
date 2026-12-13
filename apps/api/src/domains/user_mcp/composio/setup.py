"""A toolkit's project auth config, created from LIA (ADR-413 amendment 2026-12-09).

A toolkit that no Composio-managed app, no self-service scheme and no « no account » serves
connects only through an auth config of the person's own Composio project: their OAuth
application, registered at the provider. LIA asks for the values the toolkit's own
description names — its redirect address is SHOWN, to be registered at the provider, never
asked — and creates the config in one request. The values travel in that request alone:
LIA stores, caches and logs none of them, and the assistant never asks for them (a chat
thread is no place for a secret). The toolkit's sessions then name the config.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from uuid import UUID

from pydantic import SecretStr

from src.domains.connectors.clients.composio_client import ComposioClient
from src.domains.connectors.clients.composio_models import (
    ComposioAuthField,
    ComposioAuthScheme,
    ComposioError,
    ComposioToolkit,
)
from src.domains.user_mcp.composio.catalogue import read_toolkits
from src.domains.user_mcp.composio.errors import ComposioRefusal, refuse, refuse_vendor
from src.domains.user_mcp.composio.identity import client_for
from src.domains.user_mcp.composio.schemas import (
    ComposioSetupField,
    ComposioSetupForm,
    ComposioSetupScheme,
)
from src.domains.user_mcp.platform_credentials import PlatformUnavailableError
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

#: The field holding the address the person registers at the provider: shown, never asked.
REDIRECT_FIELD = "oauth_redirect_uri"
#: The fields known to hold no secret. The vendor flags none, and a name does not say it
#: (X's « generic_id » is a bearer token), so every other value is typed hidden. Measured
#: 2026-12-09 over the 149 toolkits that ask a project auth config.
_CLEAR_NAMES = frozenset(
    {"client_id", "app_id", "company_id", "issuer", "region", "scopes", "full"}
)
#: A name ending in one of these words designates an address (tokenUrl, hostUrl).
_ADDRESS_WORDS = frozenset({"url", "uri", "host"})


def _last_word(name: str) -> str:
    """The last word of a field name, whether it is spelled snake_case or camelCase."""
    words = re.split(r"[^a-z0-9]+", re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower())
    return next((word for word in reversed(words) if word), "")


def _is_secret(field: ComposioAuthField) -> bool:
    """Whether a value is typed hidden.

    It is typed in clear only when the vendor gave it a default (never a secret), when it
    designates an address, or when it is an identifier known to be none.
    """
    if field.default is not None:
        return False
    return field.name not in _CLEAR_NAMES and _last_word(field.name) not in _ADDRESS_WORDS


async def _client(user_id: UUID) -> ComposioClient:
    try:
        return await client_for(user_id)
    except PlatformUnavailableError:
        refuse(ComposioRefusal.PLATFORM_UNAVAILABLE, 409)


async def _setup_toolkit(user_id: UUID, slug: str) -> ComposioToolkit:
    """The toolkit as the catalogue lists it, refused unless it needs a project config."""
    try:
        toolkits = await read_toolkits(user_id)
    except PlatformUnavailableError:
        refuse(ComposioRefusal.PLATFORM_UNAVAILABLE, 409)
    except ComposioError as error:
        refuse_vendor(error)
    toolkit = next((kit for kit in toolkits if kit.slug == slug), None)
    if toolkit is None:
        refuse(ComposioRefusal.NOT_FOUND, 404)
    if not toolkit.needs_project_auth_config:
        refuse(ComposioRefusal.SETUP_NOT_NEEDED, 409)
    return toolkit


def _asked(scheme: ComposioAuthScheme) -> list[ComposioAuthField]:
    return [field for field in scheme.fields if field.name != REDIRECT_FIELD]


def _scheme_view(scheme: ComposioAuthScheme) -> ComposioSetupScheme:
    redirect = next((f.default for f in scheme.fields if f.name == REDIRECT_FIELD), None)
    return ComposioSetupScheme(
        mode=scheme.mode,
        redirect_uri=redirect,
        fields=[
            ComposioSetupField(
                name=field.name,
                label=field.label,
                description=field.description,
                required=field.required,
                secret=_is_secret(field),
                default=field.default,
            )
            for field in sorted(_asked(scheme), key=lambda field: not field.required)
        ],
    )


async def setup_form(user_id: UUID, slug: str) -> ComposioSetupForm:
    """What creating the toolkit's project auth config asks, and whether one exists.

    Raises:
        BaseAPIException: ``COMPOSIO_SETUP_NOT_NEEDED``, or another ``COMPOSIO_*`` refusal.
    """
    toolkit = await _setup_toolkit(user_id, slug)
    client = await _client(user_id)
    try:
        configured = await client.project_auth_config(slug) is not None
        schemes = await client.auth_schemes(slug)
    except ComposioError as error:
        refuse_vendor(error)
    finally:
        await client.close()
    return ComposioSetupForm(
        slug=slug,
        name=toolkit.name,
        configured=configured,
        # A scheme that asks nothing is no form to fill.
        schemes=[_scheme_view(scheme) for scheme in schemes if _asked(scheme)],
    )


def _credentials(scheme: ComposioAuthScheme, values: Mapping[str, SecretStr]) -> dict[str, str]:
    """The values the scheme asks, trimmed; an optional one left empty is the vendor's.

    Raises:
        BaseAPIException: ``COMPOSIO_SETUP_INVALID`` for a value the scheme does not ask,
            or a required one missing.
    """
    asked = {field.name: field for field in _asked(scheme)}
    if set(values) - set(asked):
        refuse(ComposioRefusal.SETUP_INVALID, 422)
    given = {
        name: value.get_secret_value().strip()
        for name, value in values.items()
        if value.get_secret_value().strip()
    }
    if any(field.required and name not in given for name, field in asked.items()):
        refuse(ComposioRefusal.SETUP_INVALID, 422)
    return given


async def create_setup(
    user_id: UUID, slug: str, mode: str, values: Mapping[str, SecretStr]
) -> None:
    """Create the toolkit's project auth config from the person's values, once.

    Raises:
        BaseAPIException: ``COMPOSIO_SETUP_NOT_NEEDED``, ``COMPOSIO_SETUP_INVALID``,
            ``COMPOSIO_SETUP_EXISTS``, or another ``COMPOSIO_*`` refusal.
    """
    toolkit = await _setup_toolkit(user_id, slug)
    client = await _client(user_id)
    try:
        scheme = next((s for s in await client.auth_schemes(slug) if s.mode == mode), None)
        if scheme is None:
            refuse(ComposioRefusal.SETUP_INVALID, 422)
        credentials = _credentials(scheme, values)
        if await client.project_auth_config(slug) is not None:
            refuse(ComposioRefusal.SETUP_EXISTS, 409)
        await client.create_auth_config(slug, mode, f"{toolkit.name} (LIA)", credentials)
    except ComposioError as error:
        refuse_vendor(error)
    finally:
        await client.close()
    # Facts only: the toolkit, the scheme, how many values — never one of them.
    logger.info("composio_setup_created", toolkit=slug, mode=mode, values=len(credentials))


__all__ = ["REDIRECT_FIELD", "create_setup", "setup_form"]
