"""ConnectorTool: the RESOLVED connector type decides the credentials path.

A functional category resolves to a per-account provider (credentials) or to
the instance's keyless one (ADR-307: no credentials, the instance's answer).
A keyless service the instance withholds is said as the instance's, never as a
setting of the person's; a refusal the service side produced is said by its
HTTP status (ADR-303), never as « Internal error ».
"""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4

import pytest
from langchain.tools import ToolRuntime

from src.core.exceptions import ConnectorAPIError
from src.core.i18n import language_scope
from src.domains.agents.tools.base import ConnectorTool
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.weather_tools import _get_current_weather_tool_impl
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit


class _FakeKeylessClient:
    """Platform-key client shape: single-arg constructor."""

    def __init__(self, user_id: UUID) -> None:
        self.user_id = user_id


class _FakeAccountClient:
    """Per-account client shape: (user_id, credentials, connector_service)."""

    def __init__(self, user_id: UUID, credentials: Any, connector_service: Any) -> None:
        self.user_id = user_id
        self.credentials = credentials


class _CategoryProbeTool(ConnectorTool[Any]):
    connector_type = ConnectorType.GOOGLE_DRIVE
    client_class = _FakeAccountClient
    functional_category = "files"

    def __init__(self) -> None:
        super().__init__(tool_name="category_probe_tool", operation="read")

    async def execute_api_call(self, client: Any, user_id: UUID, **kwargs: Any) -> dict[str, Any]:
        return {"client": type(client).__name__}

    def format_response(self, result: dict[str, Any]) -> str:
        return json.dumps(result)


def _runtime(user_id: str) -> ToolRuntime:
    store = MagicMock()
    store.aget = AsyncMock(return_value=None)
    store.aput = AsyncMock()
    return make_tool_runtime(
        user_id=UUID(user_id) if isinstance(user_id, str) else user_id,
        thread_id="t",
        conversation_id="t",
        state={},
        store=store,
        tool_call_id="test_call_id",
    )


def _deps(service: MagicMock) -> MagicMock:
    deps = MagicMock()
    deps.get_connector_service = AsyncMock(return_value=service)

    async def _run_factory(cls: Any, cache_key: Any, factory: Any) -> Any:
        return await factory()

    deps.get_or_create_client = AsyncMock(side_effect=_run_factory)
    deps.db = MagicMock()
    return deps


class TestGlobalKeyMix:
    async def test_a_keyless_resolution_needs_no_user_credentials(self) -> None:
        service = MagicMock()
        service.is_connector_active = AsyncMock(return_value=True)
        service.get_connector_credentials = AsyncMock()

        with (
            patch(
                "src.domains.connectors.provider_resolver.resolve_active_connector",
                new=AsyncMock(return_value=ConnectorType.GOOGLE_WEATHER),
            ),
            patch(
                "src.domains.connectors.clients.registry.ClientRegistry.get_client_class",
                return_value=_FakeKeylessClient,
            ),
            patch("src.domains.agents.tools.base.get_dependencies", return_value=_deps(service)),
        ):
            result = await _CategoryProbeTool().execute(_runtime(str(uuid4())))

        assert "_FakeKeylessClient" in str(result)
        service.get_connector_credentials.assert_not_awaited()

    async def test_a_per_account_resolution_keeps_the_credentials_path(self) -> None:
        service = MagicMock()
        service.is_connector_active = AsyncMock(return_value=True)
        service.get_connector_credentials = AsyncMock(
            return_value=ConnectorCredentials(
                access_token="k", refresh_token=None, expires_at=9999999999
            )
        )

        with (
            patch(
                "src.domains.connectors.provider_resolver.resolve_active_connector",
                new=AsyncMock(return_value=ConnectorType.MICROSOFT_ONEDRIVE),
            ),
            patch(
                "src.domains.connectors.clients.registry.ClientRegistry.get_client_class",
                return_value=_FakeAccountClient,
            ),
            patch("src.domains.agents.tools.base.get_dependencies", return_value=_deps(service)),
        ):
            result = await _CategoryProbeTool().execute(_runtime(str(uuid4())))

        assert "_FakeAccountClient" in str(result)
        service.get_connector_credentials.assert_awaited_once()


class _PlacesProbeTool(ConnectorTool[Any]):
    """A keyless platform-key tool (the Places shape)."""

    connector_type = ConnectorType.GOOGLE_PLACES
    client_class = _FakeKeylessClient
    uses_global_api_key = True

    def __init__(self) -> None:
        super().__init__(tool_name="places_probe_tool", operation="read")

    async def execute_api_call(self, client: Any, user_id: UUID, **kwargs: Any) -> dict[str, Any]:
        return {"client": type(client).__name__}

    def format_response(self, result: dict[str, Any]) -> str:
        return json.dumps(result)


class TestKeylessServiceWithheldByTheInstance:
    """ADR-307: a keyless service has no switch in the settings, so the error
    must not send the person there — the instance withholds it."""

    def _assert_instance_error(self, result: Any) -> None:
        assert result.success is False
        assert result.error_code == ToolErrorCode.CONFIGURATION_ERROR
        assert "instance" in result.message
        assert "Settings" not in result.message

    async def test_a_keyless_connector_tool_reports_the_instance(self) -> None:
        service = MagicMock()
        service.is_connector_active = AsyncMock(return_value=False)

        # The assertions read the English wording of a message written in the
        # declared language.
        with (
            language_scope("en"),
            patch("src.domains.agents.tools.base.get_dependencies", return_value=_deps(service)),
        ):
            result = await _PlacesProbeTool().execute(_runtime(str(uuid4())))

        self._assert_instance_error(result)

    async def test_the_weather_withheld_reports_the_instance(self) -> None:
        service = MagicMock()
        service.is_connector_active = AsyncMock(return_value=False)

        with (
            language_scope("en"),
            patch("src.domains.agents.tools.base.get_dependencies", return_value=_deps(service)),
        ):
            result = await _get_current_weather_tool_impl.execute(
                _runtime(str(uuid4())), location="Paris"
            )

        self._assert_instance_error(result)
        service.is_connector_active.assert_awaited_once()
        assert service.is_connector_active.await_args.args[1] == ConnectorType.GOOGLE_WEATHER


class _RefusedTool(ConnectorTool[Any]):
    """A keyless tool whose provider answers 429."""

    connector_type = ConnectorType.GOOGLE_WEATHER
    client_class = _FakeKeylessClient
    uses_global_api_key = True
    registry_enabled = True

    def __init__(self) -> None:
        super().__init__(tool_name="refused_probe_tool", operation="read")

    async def execute_api_call(self, client: Any, user_id: UUID, **kwargs: Any) -> dict[str, Any]:
        raise ConnectorAPIError(
            connector_type="google_weather", status_code=429, detail="Google Weather API error"
        )


class TestAServiceRefusalIsSaidByItsStatus:
    """ADR-303: a provider asking to slow down is no defect of ours."""

    async def test_a_429_is_a_rate_limit_failure_naming_the_status(self) -> None:
        service = MagicMock()
        service.is_connector_active = AsyncMock(return_value=True)

        with patch("src.domains.agents.tools.base.get_dependencies", return_value=_deps(service)):
            result = await _RefusedTool().execute(_runtime(str(uuid4())))

        assert result.success is False
        assert result.error_code == ToolErrorCode.RATE_LIMIT_EXCEEDED
        assert "HTTP 429" in result.message
        assert "Internal error" not in result.message
