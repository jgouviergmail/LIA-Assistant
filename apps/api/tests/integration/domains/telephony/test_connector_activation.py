"""Integration tests for telephony connector activation (P2.2).

Verifies the encrypted-storage invariant against a real DB: the ElevenLabs key
and webhook secret round-trip via credentials, while the webhook secret NEVER
lands in the JSONB metadata.
"""

from collections.abc import Sequence
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.connectors.models import ConnectorStatus, ConnectorType
from src.domains.connectors.service import ConnectorService
from src.domains.telephony.agent_prompt import AgentConfig
from src.domains.telephony.connector import TelephonyConnectorService
from src.domains.telephony.elevenlabs_vendor import ELEVENLABS_TOOLBOX
from src.domains.telephony.vendors import active_telephony_connector
from tests.helpers.telephony_vendors import elevenlabs_vendor_of

ELEVENLABS = ConnectorType.ELEVENLABS_TELEPHONY
FISHAUDIO = ConnectorType.FISHAUDIO_TELEPHONY


class _FakeClient:
    def __init__(self) -> None:
        self.deleted: list[str] = []

    async def create_agent(self, **kwargs) -> str:
        return "ag_created"

    async def delete_agent(self, agent_id: str) -> None:
        self.deleted.append(agent_id)


def _service(async_session, fake) -> TelephonyConnectorService:
    return TelephonyConnectorService(
        async_session, vendor_of=elevenlabs_vendor_of(lambda _key: fake)
    )


@pytest.mark.integration
async def test_activate_persists_encrypted_creds_and_ids_only_metadata(async_session, test_user):
    fake = _FakeClient()
    connector = await _service(async_session, fake).activate(
        user_id=test_user.id,
        connector_type=ConnectorType.ELEVENLABS_TELEPHONY,
        api_key="sk-elevenlabs",
        agent_phone_number_id="pn_1",
        webhook_secret="whsec_supersecret",
        user_language="fr",
        user_name="Jean",
        caller_number_display="+33600000000",
    )

    md = connector.connector_metadata or {}
    assert md["agent_id"] == "ag_created"
    assert md["agent_phone_number_id"] == "pn_1"
    # Secrets NEVER in JSONB metadata.
    assert "whsec_supersecret" not in str(md)
    assert "sk-elevenlabs" not in str(md)

    # Both secrets round-trip via the encrypted credentials blob.
    creds = await ConnectorService(async_session).get_api_key_credentials(
        test_user.id, ConnectorType.ELEVENLABS_TELEPHONY
    )
    assert creds is not None
    assert creds.api_key == "sk-elevenlabs"
    assert creds.api_secret == "whsec_supersecret"


@pytest.mark.integration
async def test_deactivate_deletes_agent_and_removes_connector(async_session, test_user):
    fake = _FakeClient()
    svc = _service(async_session, fake)
    await svc.activate(
        user_id=test_user.id,
        connector_type=ConnectorType.ELEVENLABS_TELEPHONY,
        api_key="sk-elevenlabs",
        agent_phone_number_id="pn_1",
        webhook_secret="whsec_x",
        user_language="en",
        user_name="Jean",
    )

    await svc.deactivate(test_user.id)

    assert fake.deleted == ["ag_created"]
    creds = await ConnectorService(async_session).get_api_key_credentials(
        test_user.id, ConnectorType.ELEVENLABS_TELEPHONY
    )
    assert creds is None


class _RecordingVendor:
    """What activation and unlinking ask of a vendor — its agents and releases recorded.

    Which wire the vendor speaks is not under test here: what is, is the
    account's ROWS (one vendor active at a time) and whose key a release is
    made with, both of which only the real connector service decides.
    """

    webhook_secret_from_person = True
    agent_toolbox = ELEVENLABS_TOOLBOX

    def __init__(
        self, connector_type: ConnectorType, released: list[tuple[ConnectorType, str, str | None]]
    ) -> None:
        self.connector_type = connector_type
        self.service_name = connector_type.value
        self.display_name = connector_type.value
        self._released = released

    async def provision_agent(
        self, api_key: str, config: AgentConfig, *, webhook_secret: str
    ) -> str:
        return f"agent-of-{self.connector_type.value}"

    def agent_fingerprint(self, config: AgentConfig, *, webhook_secret: str) -> str:
        return "fingerprint"

    async def release(self, api_key: str, *, agent_id: str | None, tool_ids: Sequence[str]) -> None:
        self._released.append((self.connector_type, api_key, agent_id))


def _two_vendors(
    async_session: AsyncSession,
) -> tuple[TelephonyConnectorService, list[tuple[ConnectorType, str, str | None]]]:
    released: list[tuple[ConnectorType, str, str | None]] = []
    vendors = {kind: _RecordingVendor(kind, released) for kind in (ELEVENLABS, FISHAUDIO)}
    service = TelephonyConnectorService(
        async_session,
        vendor_of=lambda kind: vendors[kind],  # type: ignore[arg-type, return-value]
    )
    return service, released


async def _activate(service: TelephonyConnectorService, user_id: UUID, kind: ConnectorType) -> None:
    await service.activate(
        user_id=user_id,
        connector_type=kind,
        api_key=f"key-of-{kind.value}",
        agent_phone_number_id="pn_1",
        webhook_secret="whsec_x",
        user_language="en",
        user_name="Jean",
    )


async def _status_of(
    async_session: AsyncSession, user_id: UUID, kind: ConnectorType
) -> ConnectorStatus | None:
    row = await ConnectorService(async_session).repository.get_by_user_and_type(user_id, kind)
    return None if row is None else ConnectorStatus(row.status)


@pytest.mark.integration
async def test_activating_a_vendor_switches_the_other_vendor_off(async_session, test_user):
    """One provider phones for an account (ADR-393). Two ACTIVE rows would leave
    « which one dials » to the category's order: the person would choose a
    vendor in the wizard and keep calling through the other."""
    service, _released = _two_vendors(async_session)

    await _activate(service, test_user.id, ELEVENLABS)
    await _activate(service, test_user.id, FISHAUDIO)

    assert await _status_of(async_session, test_user.id, ELEVENLABS) is ConnectorStatus.INACTIVE
    assert await _status_of(async_session, test_user.id, FISHAUDIO) is ConnectorStatus.ACTIVE
    active = await active_telephony_connector(ConnectorService(async_session), test_user.id)
    assert active is not None and active.connector_type == FISHAUDIO

    # And back: the choice is the LAST activation, whatever the category's order.
    await _activate(service, test_user.id, ELEVENLABS)

    assert await _status_of(async_session, test_user.id, ELEVENLABS) is ConnectorStatus.ACTIVE
    assert await _status_of(async_session, test_user.id, FISHAUDIO) is ConnectorStatus.INACTIVE
    active = await active_telephony_connector(ConnectorService(async_session), test_user.id)
    assert active is not None and active.connector_type == ELEVENLABS


@pytest.mark.integration
async def test_unlinking_takes_back_the_switched_off_vendors_agent_with_its_own_key(
    async_session, test_user
):
    """The vendor switched off still holds the person's key and an agent in
    their workspace. Unlinking telephony removes both rows — and asks EACH
    vendor to release its agent with the key stored for it, the inactive one
    included: a credential read that answers only for an active connector would
    drop that row and leave its agent behind."""
    service, released = _two_vendors(async_session)
    await _activate(service, test_user.id, ELEVENLABS)
    await _activate(service, test_user.id, FISHAUDIO)

    await service.deactivate(test_user.id)

    assert sorted(released, key=lambda row: row[0].value) == [
        (ELEVENLABS, f"key-of-{ELEVENLABS.value}", f"agent-of-{ELEVENLABS.value}"),
        (FISHAUDIO, f"key-of-{FISHAUDIO.value}", f"agent-of-{FISHAUDIO.value}"),
    ]
    assert await _status_of(async_session, test_user.id, ELEVENLABS) is None
    assert await _status_of(async_session, test_user.id, FISHAUDIO) is None
