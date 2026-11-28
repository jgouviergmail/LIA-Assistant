"""When a token answer omits ``scope``, a connector stores the scopes it ASKED for.

RFC 6749 §5.1: the authorization server may omit ``scope`` from its answer only when
the grant is identical to the request. The callback's fallback is therefore what the
provider requested, never a second list: the Google Contacts callback fell back on a
copy of its own (``connectors/schemas.py``) that lacked ``contacts.readonly`` and
claimed ``userinfo.email`` and ``userinfo.profile``, two grants nobody requested; the
stored scopes are what the tools' scope verdict reads. Gmail fell back on nothing.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.core.config import settings
from src.domains.connectors.service import ConnectorService

pytestmark = pytest.mark.unit

_CALLBACKS = [
    "handle_gmail_callback_stateless",
    "handle_google_contacts_callback_stateless",
    "handle_google_calendar_callback_stateless",
    "handle_google_drive_callback_stateless",
    "handle_google_tasks_callback_stateless",
    "handle_microsoft_outlook_callback_stateless",
    "handle_microsoft_calendar_callback_stateless",
    "handle_microsoft_contacts_callback_stateless",
    "handle_microsoft_tasks_callback_stateless",
    "handle_microsoft_onedrive_callback_stateless",
]


async def _delegated_kwargs(callback: str) -> dict[str, Any]:
    service = ConnectorService(MagicMock())
    generic = AsyncMock(return_value=MagicMock())
    with patch.object(service, "_handle_oauth_connector_callback_stateless", generic):
        await getattr(service, callback)(code="code", state="state")
    generic.assert_awaited_once()
    call = generic.await_args
    assert call is not None
    return dict(call.kwargs)


@pytest.mark.parametrize("callback", _CALLBACKS)
async def test_the_scope_fallback_is_the_scope_request(callback: str) -> None:
    kwargs = await _delegated_kwargs(callback)
    provider_factory: Callable[[Any], Any] = kwargs["provider_factory_method"]

    requested = list(provider_factory(settings).scopes)

    assert kwargs["default_scopes"] == requested
