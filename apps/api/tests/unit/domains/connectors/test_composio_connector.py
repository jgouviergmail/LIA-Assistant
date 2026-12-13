"""The « MCP Composio » connector: the person's own Composio key, and what it is bound by.

A personal API-key connector (never keyless, never OAuth), verified by a free
authenticated read, billed by the vendor to the person's own account (cost family
``composio``, no platform quota), and switched as one platform capability whose
deployment ceiling is off by default.
"""

from __future__ import annotations

import pytest

from src.core.config import settings
from src.domains.connectors.api_key_verifiers import API_KEY_FUNCTIONAL_VERIFIERS
from src.domains.connectors.models import ConnectorType, get_connector_display_name
from src.domains.connectors.schemas import APIKeyActivationRequest
from src.domains.feature_switches.registry import CAPABILITY_SPECS, PlatformCapability
from src.domains.usage_limits.cost_bearers import COST_FAMILIES, QUOTA_COLUMN_OF, CostBearer

pytestmark = pytest.mark.unit


def test_it_is_a_personal_api_key_connector() -> None:
    composio = ConnectorType.COMPOSIO

    assert composio.value == "composio"
    assert get_connector_display_name(composio) == "MCP Composio"
    assert not composio.is_oauth and not composio.is_keyless
    request = APIKeyActivationRequest(api_key="ak_" + "k" * 20, connector_type=composio)
    assert request.connector_type is composio


def test_a_key_is_verified_before_the_connector_goes_active() -> None:
    assert ConnectorType.COMPOSIO in API_KEY_FUNCTIONAL_VERIFIERS


def test_the_vendor_bills_the_person_s_own_account() -> None:
    family = COST_FAMILIES["composio"]

    assert family.bearer is CostBearer.USER
    assert family.credential == "ConnectorType.COMPOSIO"
    assert QUOTA_COLUMN_OF["composio"] is None


def test_one_capability_switches_it_off_by_default_at_the_deployment() -> None:
    spec = CAPABILITY_SPECS[PlatformCapability.COMPOSIO]

    assert spec.env_flag == "composio_enabled"
    assert spec.family == "reach"
    assert spec.route_enforced and spec.service_enforced
    assert type(settings).model_fields["composio_enabled"].default is False


class TestSettingItUpNeedsTheCapability:
    """Off, the connector cannot be set up — nor its key sent to the vendor to be checked —
    while a key already stored stays recorded (ADR-280; Live does the same, ADR-299)."""

    @pytest.fixture
    def refused(self, monkeypatch: pytest.MonkeyPatch) -> list[object]:
        from src.core.exceptions import AuthorizationError
        from src.domains.connectors import capability_gates

        asked: list[object] = []

        async def off(db: object, capability: object) -> None:
            asked.append(capability)
            raise AuthorizationError(detail={"error_code": "CAPABILITY_DISABLED"})

        monkeypatch.setattr(capability_gates, "require_capability_fresh", off)
        return asked

    async def test_activation_is_refused_while_composio_is_off(self, refused: list[object]) -> None:
        from unittest.mock import MagicMock

        from src.core.exceptions import AuthorizationError
        from src.domains.connectors.service import ConnectorService

        service = ConnectorService(MagicMock())
        with pytest.raises(AuthorizationError):
            await service.activate_api_key_connector(
                user_id=__import__("uuid").uuid4(),
                connector_type=ConnectorType.COMPOSIO,
                api_key="ak_" + "k" * 20,
            )
        assert refused == [PlatformCapability.COMPOSIO]

    async def test_the_key_is_not_sent_to_the_vendor_while_composio_is_off(
        self, refused: list[object]
    ) -> None:
        from unittest.mock import MagicMock

        from src.core.exceptions import AuthorizationError
        from src.domains.connectors.service import ConnectorService

        with pytest.raises(AuthorizationError):
            await ConnectorService(MagicMock()).validate_api_key(
                ConnectorType.COMPOSIO, "ak_" + "k" * 20
            )
        assert refused == [PlatformCapability.COMPOSIO]

    async def test_a_connector_with_no_capability_is_not_asked(self, refused: list[object]) -> None:
        from unittest.mock import MagicMock

        from sqlalchemy.ext.asyncio import AsyncSession

        from src.domains.connectors.capability_gates import require_connector_capability

        await require_connector_capability(MagicMock(spec=AsyncSession), ConnectorType.BRAVE_SEARCH)

        assert refused == []
