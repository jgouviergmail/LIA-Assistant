"""Unit tests for TelephonyConnectorService validate/list (P2.2, mocked client)."""

from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import httpx
import pytest

from src.core.exceptions import ExternalServiceError
from src.core.security import encrypt_data
from src.domains.connectors.models import ConnectorStatus, ConnectorType
from src.domains.connectors.schemas import APIKeyCredentials
from src.domains.telephony.client import ElevenLabsAgentsError
from src.domains.telephony.connector import TelephonyConnectorService
from src.domains.telephony.elevenlabs_vendor import ELEVENLABS_TOOLBOX
from src.domains.telephony.schemas import PhoneNumberInfo
from tests.helpers.telephony_vendors import elevenlabs_vendor_of

ELEVENLABS = ConnectorType.ELEVENLABS_TELEPHONY


def _stored_row(
    connector_type: ConnectorType,
    metadata: dict[str, Any],
    *,
    api_key: str = "sk",
    status: ConnectorStatus = ConnectorStatus.ACTIVE,
) -> SimpleNamespace:
    """A connector row holding REALLY encrypted credentials.

    Unlinking reads the key the row stores, whatever its status: the doubles
    below offer no credential door at all, so a service asking the active-only
    one fails on a missing attribute rather than passing on a fake answer.
    """
    return SimpleNamespace(
        id=uuid4(),
        connector_type=connector_type,
        status=status,
        connector_metadata=metadata,
        credentials_encrypted=encrypt_data(APIKeyCredentials(api_key=api_key).model_dump_json()),
    )


class _FakeClient:
    def __init__(
        self,
        *,
        valid: bool = True,
        raise_validate: bool = False,
        numbers=None,
        raise_create: ElevenLabsAgentsError | None = None,
    ):
        self._valid = valid
        self._raise = raise_validate
        self._numbers = numbers or []
        self._raise_create = raise_create
        self.create_agent_kwargs: dict | None = None

    async def validate_key(self) -> bool:
        if self._raise:
            raise RuntimeError("network down")
        return self._valid

    async def list_phone_numbers(self):
        return self._numbers

    async def create_agent(self, **kwargs) -> str:
        self.create_agent_kwargs = kwargs
        if self._raise_create is not None:
            raise self._raise_create
        return "ag_test"


def _service(client) -> TelephonyConnectorService:
    # db is unused by validate/list — safe to pass None for these unit tests.
    return TelephonyConnectorService(
        db=None,  # type: ignore[arg-type]
        vendor_of=elevenlabs_vendor_of(lambda _key: client),
    )


@pytest.mark.unit
async def test_validate_key_ok():
    res = await _service(_FakeClient(valid=True)).validate_key("sk", connector_type=ELEVENLABS)
    assert res.is_valid is True


@pytest.mark.unit
async def test_validate_key_false_on_error():
    res = await _service(_FakeClient(raise_validate=True)).validate_key(
        "sk", connector_type=ELEVENLABS
    )
    assert res.is_valid is False


@pytest.mark.unit
async def test_list_numbers_delegates_to_client():
    nums = [PhoneNumberInfo(phone_number_id="pn_1", phone_number="+33600000000", provider="twilio")]
    out = await _service(_FakeClient(numbers=nums)).list_numbers("sk", connector_type=ELEVENLABS)
    assert len(out) == 1 and out[0].phone_number_id == "pn_1"


@pytest.mark.unit
async def test_deactivate_deletes_via_connector_service(monkeypatch: pytest.MonkeyPatch) -> None:
    """Deactivation must go through ConnectorService.delete_connector — the
    generic path that invalidates the Redis user-connectors cache. A direct row
    delete left the cached list serving the connector as connected (2026-07-17
    regression: disconnect looked like a no-op until the cache TTL expired)."""
    from types import SimpleNamespace
    from uuid import uuid4

    import src.domains.telephony.connector as cmod

    user_id = uuid4()
    connector = _stored_row(ELEVENLABS, {"agent_id": "ag_1"})
    deleted_agents: list[str] = []
    delete_calls: list[tuple] = []

    class _FakeConnectorService:
        def __init__(self, _db):
            self.repository = SimpleNamespace(
                get_by_user_and_type=self._get_by_user_and_type,
            )

        async def _get_by_user_and_type(self, _uid, ctype):
            return connector if ctype is connector.connector_type else None

        async def delete_connector(self, uid, cid):
            delete_calls.append((uid, cid))

    class _FakeVendorClient:
        async def delete_agent(self, agent_id: str) -> None:
            deleted_agents.append(agent_id)

    monkeypatch.setattr(cmod, "ConnectorService", _FakeConnectorService)
    service = TelephonyConnectorService(
        db=None,  # type: ignore[arg-type]
        vendor_of=elevenlabs_vendor_of(lambda _k: _FakeVendorClient()),
    )
    await service.deactivate(user_id)

    assert deleted_agents == ["ag_1"]  # best-effort vendor cleanup ran
    assert delete_calls == [(user_id, connector.id)]  # cache-invalidating path used


@pytest.mark.unit
async def test_activate_sends_only_lias_config_and_maps_vendor_error():
    """activate() sends the prompt, the greeting and the data contract — the
    model, language, voice, audio format and duration cap are the portal's
    (owner decision 2026-09-16) — and translates a vendor 400 into the domain
    ExternalServiceError (503) instead of leaking an unhandled 500."""
    from uuid import uuid4

    err = ElevenLabsAgentsError(400, "Non-english Agents must use turbo or flash v2_5.")
    client = _FakeClient(raise_create=err)
    with pytest.raises(ExternalServiceError):
        await _service(client).activate(
            user_id=uuid4(),
            connector_type=ELEVENLABS,
            api_key="sk",
            agent_phone_number_id="pn_1",
            webhook_secret="whsec",
            user_language="fr",
            user_name="Jean",
        )
    assert client.create_agent_kwargs is not None
    assert set(client.create_agent_kwargs) == {
        "name",
        "system_prompt",
        "first_message",
        "data_collection",
    }


@pytest.mark.unit
async def test_deactivate_deletes_the_live_tools_after_the_agent(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Lot 7: the webhook tools provisioned for owner calls live in the
    person's workspace like the agent; deactivation removes them, forced,
    AFTER the agent that referenced them."""
    from types import SimpleNamespace
    from uuid import uuid4

    import src.domains.telephony.connector as cmod

    connector = _stored_row(
        ELEVENLABS,
        {
            "agent_id": "ag_1",
            "live_tool_ids": {"get_events_tool": "tool_a"},
            # The Live mode's own tool is LIA's too: it goes with the lookups.
            "delegation_tool_id": "tool_delegation",
        },
    )
    order: list[str] = []

    class _FakeConnectorService:
        def __init__(self, _db):
            self.repository = SimpleNamespace(get_by_user_and_type=self._get)

        async def _get(self, _uid, ctype):
            return connector if ctype is connector.connector_type else None

        async def delete_connector(self, uid, cid):
            order.append("row")

    class _FakeVendorClient:
        async def delete_agent(self, agent_id: str) -> None:
            order.append(f"agent:{agent_id}")

        async def delete_tool(self, tool_id: str) -> None:
            order.append(f"tool:{tool_id}")

    monkeypatch.setattr(cmod, "ConnectorService", _FakeConnectorService)
    service = TelephonyConnectorService(
        db=None,  # type: ignore[arg-type]
        vendor_of=elevenlabs_vendor_of(lambda _k: _FakeVendorClient()),
    )
    await service.deactivate(uuid4())
    assert order == ["agent:ag_1", "tool:tool_a", "tool:tool_delegation", "row"]


@pytest.mark.unit
@pytest.mark.parametrize(
    "failure",
    [
        ElevenLabsAgentsError(500, "Provider request refused"),
        httpx.ConnectError("no route", request=httpx.Request("DELETE", "https://vendor.test")),
    ],
    ids=["refused", "unanswered"],
)
async def test_a_vendor_that_cannot_be_reached_never_keeps_a_key_from_being_taken_back(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    """The cleanup is best effort, the removal is not: the stored key is the
    person's own record (ADR-280), and a vendor that is down — a lost connection
    used to escape and abort the disconnect — must not hold it."""
    from types import SimpleNamespace
    from uuid import uuid4

    import src.domains.telephony.connector as cmod

    user_id = uuid4()
    connector = _stored_row(ELEVENLABS, {"agent_id": "ag_1"})
    deleted: list[tuple] = []

    class _FakeConnectorService:
        def __init__(self, _db):
            self.repository = SimpleNamespace(get_by_user_and_type=self._get)

        async def _get(self, _uid, ctype):
            return connector if ctype is connector.connector_type else None

        async def delete_connector(self, uid, cid):
            deleted.append((uid, cid))

    class _Failing:
        connector_type = ELEVENLABS
        service_name = "stub"

        async def release(self, api_key, *, agent_id, tool_ids):  # noqa: ANN001, ANN201
            raise failure

    monkeypatch.setattr(cmod, "ConnectorService", _FakeConnectorService)
    service = TelephonyConnectorService(db=None, vendor_of=lambda _type: _Failing())  # type: ignore[arg-type]

    await service.deactivate(user_id)

    assert deleted == [(user_id, connector.id)]


# ---------------------------------------------------------------------------
# The post-call signing secret: the person's, or drawn by LIA (ADR-393)
# ---------------------------------------------------------------------------


class _StubVendor:
    """A vendor as the wizard reads it: who provides the secret, and what it provisions with."""

    connector_type = ELEVENLABS
    service_name = "stub"
    display_name = "Stub"
    agent_toolbox = ELEVENLABS_TOOLBOX

    def __init__(self, *, secret_from_person: bool, refusal: Exception | None = None) -> None:
        self.webhook_secret_from_person = secret_from_person
        self.refusal = refusal
        self.provisioned_with: list[str] = []
        self.fingerprinted_with: list[str] = []

    async def provision_agent(self, api_key, config, *, webhook_secret):  # noqa: ANN001, ANN201
        self.provisioned_with.append(webhook_secret)
        if self.refusal is not None:
            raise self.refusal
        return "ag_stub"

    def agent_fingerprint(self, config, *, webhook_secret):  # noqa: ANN001, ANN201
        self.fingerprinted_with.append(webhook_secret)
        return "fingerprint"


def _activation(monkeypatch: pytest.MonkeyPatch, vendor: _StubVendor):
    """Wire an activation on a stub vendor; returns the service and what was stored."""
    from types import SimpleNamespace

    import src.domains.telephony.connector as cmod

    stored: dict = {}

    class _FakeConnectorService:
        def __init__(self, _db):
            self.repository = SimpleNamespace(get_by_user_and_type=self._get)

        async def _get(self, _uid, ctype):
            return SimpleNamespace(connector_type=ctype, connector_metadata=stored["metadata"])

        async def activate_api_key_connector(self, **kwargs):
            stored.update(kwargs)

    monkeypatch.setattr(cmod, "ConnectorService", _FakeConnectorService)
    service = TelephonyConnectorService(db=None, vendor_of=lambda _type: vendor)  # type: ignore[arg-type]
    return service, stored


async def _activate(service: TelephonyConnectorService, **overrides):
    from uuid import uuid4

    arguments = {
        "user_id": uuid4(),
        "connector_type": ELEVENLABS,
        "api_key": "sk-person",
        "agent_phone_number_id": "pn_1",
        "webhook_secret": "whsec-person",
        "user_language": "fr",
        "user_name": "Jean",
    }
    arguments.update(overrides)
    return await service.activate(**arguments)


@pytest.mark.unit
async def test_a_webhook_set_by_hand_on_the_portal_is_signed_with_the_persons_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    vendor = _StubVendor(secret_from_person=True)
    service, stored = _activation(monkeypatch, vendor)

    await _activate(service)

    assert stored["api_secret"] == "whsec-person"
    assert vendor.provisioned_with == ["whsec-person"]
    assert stored["connector_type"] is ELEVENLABS
    assert stored["key_name"] == "Stub Telephony"
    assert stored["metadata"]["agent_id"] == "ag_stub"
    assert stored["metadata"]["agent_config_hash"] == "fingerprint"


@pytest.mark.unit
async def test_a_vendor_whose_webhook_the_person_sets_refuses_an_activation_without_its_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.exceptions import BaseAPIException

    vendor = _StubVendor(secret_from_person=True)
    service, stored = _activation(monkeypatch, vendor)

    with pytest.raises(BaseAPIException) as refusal:
        await _activate(service, webhook_secret=None)

    assert refusal.value.status_code == 400
    # Refused before anything is created in the person's workspace, or stored.
    assert vendor.provisioned_with == []
    assert stored == {}


@pytest.mark.unit
async def test_a_webhook_lia_writes_on_the_agent_is_signed_with_a_secret_lia_draws(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.core.config import settings

    monkeypatch.setattr(settings, "api_url", "https://lia-back.example.org")
    monkeypatch.setattr(settings, "telephony_callback_base_url", "", raising=False)
    vendor = _StubVendor(secret_from_person=False)
    service, stored = _activation(monkeypatch, vendor)

    await _activate(service, webhook_secret=None)
    first = stored["api_secret"]
    await _activate(service, webhook_secret="whsec-person")
    second = stored["api_secret"]

    # Drawn, long, and never the same twice — and never what a client sent:
    # the agent is written with THAT secret, the connector stores it, and the
    # sync's fingerprint is taken on it, so the three cannot disagree.
    assert len(first) >= 32 and len(second) >= 32
    assert first != second
    assert "whsec-person" not in (first, second)
    assert vendor.provisioned_with == [first, second]
    assert vendor.fingerprinted_with == [first, second]


@pytest.mark.unit
@pytest.mark.parametrize(
    "base",
    ["https://192.168.0.29.nip.io:8000", "http://localhost:8000", "https://api:8000"],
)
async def test_a_webhook_lia_writes_is_refused_where_the_vendor_could_never_reach_it(
    monkeypatch: pytest.MonkeyPatch, base: str
) -> None:
    """The vendor reports a call's end to this API: on an address only this
    machine resolves, no call would ever be closed. Said before anything is
    created in the person's workspace — the vendor would refuse the address
    anyway, in words nobody could act on."""
    from src.core.config import settings
    from src.core.exceptions import BaseAPIException

    monkeypatch.setattr(settings, "api_url", base)
    monkeypatch.setattr(settings, "telephony_callback_base_url", "", raising=False)
    vendor = _StubVendor(secret_from_person=False)
    service, stored = _activation(monkeypatch, vendor)

    with pytest.raises(BaseAPIException) as refusal:
        await _activate(service, webhook_secret=None)

    assert refusal.value.status_code == 400
    assert "public address" in str(refusal.value.detail)
    assert vendor.provisioned_with == [] and stored == {}


@pytest.mark.unit
async def test_a_webhook_the_person_sets_by_hand_is_never_held_to_this_apis_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Where the person pastes the address on the vendor's portal, LIA writes none.
    from src.core.config import settings

    monkeypatch.setattr(settings, "api_url", "http://localhost:8000")
    vendor = _StubVendor(secret_from_person=True)
    service, stored = _activation(monkeypatch, vendor)

    await _activate(service)

    assert stored["api_secret"] == "whsec-person"


@pytest.mark.unit
async def test_unlinking_telephony_takes_back_every_vendors_connector(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Activating a vendor switches the other one OFF, never away: its key is
    still stored and its agent still sits in the person's workspace. Unlinking
    telephony removes them all, each through its own vendor and with the key
    stored for it — the switched-off one included (proven on the real rows by
    ``tests/integration/domains/telephony/test_connector_activation.py``)."""
    from types import SimpleNamespace
    from uuid import uuid4

    import src.domains.telephony.connector as cmod

    user_id = uuid4()
    rows = {
        ConnectorType.FISHAUDIO_TELEPHONY: _stored_row(
            ConnectorType.FISHAUDIO_TELEPHONY,
            {"agent_id": "fish_agent"},
            api_key=f"key-of-{ConnectorType.FISHAUDIO_TELEPHONY.value}",
        ),
        # The vendor the exclusive category switched off: still released.
        ELEVENLABS: _stored_row(
            ELEVENLABS,
            {"agent_id": "eleven_agent", "delegation_tool_id": "tool_d"},
            api_key=f"key-of-{ELEVENLABS.value}",
            status=ConnectorStatus.INACTIVE,
        ),
    }
    released: list[tuple[ConnectorType, str | None, list[str]]] = []
    deleted: list = []

    class _FakeConnectorService:
        def __init__(self, _db):
            self.repository = SimpleNamespace(get_by_user_and_type=self._get)

        async def _get(self, _uid, ctype):
            return rows.get(ctype)

        async def delete_connector(self, uid, cid):
            deleted.append(cid)

    class _Recording:
        service_name = "stub"

        def __init__(self, connector_type: ConnectorType) -> None:
            self.connector_type = connector_type

        async def release(self, api_key, *, agent_id, tool_ids):  # noqa: ANN001, ANN201
            assert api_key == f"key-of-{self.connector_type.value}"
            released.append((self.connector_type, agent_id, list(tool_ids)))

    monkeypatch.setattr(cmod, "ConnectorService", _FakeConnectorService)
    service = TelephonyConnectorService(db=None, vendor_of=_Recording)  # type: ignore[arg-type]

    await service.deactivate(user_id)

    assert sorted(released, key=lambda row: row[0].value) == [
        (ELEVENLABS, "eleven_agent", ["tool_d"]),
        (ConnectorType.FISHAUDIO_TELEPHONY, "fish_agent", []),
    ]
    assert sorted(map(str, deleted)) == sorted(str(row.id) for row in rows.values())


@pytest.mark.unit
async def test_a_vendor_refusal_at_activation_never_quotes_the_vendors_words(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The vendor's prose may quote configuration or content (ADR-317).
    refusal = ElevenLabsAgentsError(400, "Non-english Agents must use turbo or flash v2_5.")
    vendor = _StubVendor(secret_from_person=True, refusal=refusal)
    service, stored = _activation(monkeypatch, vendor)

    with pytest.raises(ExternalServiceError) as raised:
        await _activate(service)

    assert raised.value.detail == "Stub agent provisioning failed: Provider request refused"
    assert stored == {}
