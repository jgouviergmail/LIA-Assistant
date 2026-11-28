"""The registry of the telephony seam: which vendor phones for an account (ADR-393).

One table keyed by connector type, held complete against the connector
category at boot; the account's telephony connector is ONE row whichever
vendor it names, and its line is read by one reader.
"""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest

import src.domains.telephony.vendors as mod
from src.core.vendor_refusal import VOICE_VENDOR_FAILURES, VoiceVendorRefusal
from src.domains.connectors.models import (
    CONNECTOR_FUNCTIONAL_CATEGORIES,
    ConnectorStatus,
    ConnectorType,
)
from src.domains.telephony.client import ElevenLabsAgentsError
from src.domains.telephony.elevenlabs_vendor import ElevenLabsTelephony
from src.domains.telephony.vendor import phone_line_of
from src.domains.telephony.vendors import (
    TELEPHONY_VENDORS,
    active_telephony_connector,
    assert_telephony_vendor_completeness,
    telephony_connector_types,
    telephony_connectors,
    telephony_vendor,
)
from src.infrastructure.llm.providers.fishaudio_agents import FishAudioAgentsError

pytestmark = pytest.mark.unit


# -- the table --------------------------------------------------------------------------


def test_every_telephony_connector_type_has_its_vendor_and_no_vendor_sits_outside() -> None:
    assert_telephony_vendor_completeness()
    assert set(TELEPHONY_VENDORS) == CONNECTOR_FUNCTIONAL_CATEGORIES["telephony"]
    # A vendor is filed under the connector it declares, never another.
    for connector_type, vendor in TELEPHONY_VENDORS.items():
        assert vendor.connector_type is connector_type
        assert telephony_vendor(connector_type) is vendor


def test_elevenlabs_answers_for_its_connector() -> None:
    assert isinstance(telephony_vendor(ConnectorType.ELEVENLABS_TELEPHONY), ElevenLabsTelephony)


def test_a_connector_type_without_a_vendor_refuses_the_boot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(mod, "TELEPHONY_VENDORS", {})

    with pytest.raises(RuntimeError) as refusal:
        assert_telephony_vendor_completeness()

    assert ConnectorType.ELEVENLABS_TELEPHONY.value in str(refusal.value)


def test_a_vendor_filed_outside_the_category_refuses_the_boot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stray = {**TELEPHONY_VENDORS, ConnectorType.ELEVENLABS_LIVE: ElevenLabsTelephony()}
    monkeypatch.setattr(mod, "TELEPHONY_VENDORS", stray)

    with pytest.raises(RuntimeError) as refusal:
        assert_telephony_vendor_completeness()

    assert ConnectorType.ELEVENLABS_LIVE.value in str(refusal.value)


def test_the_category_reads_in_one_stable_order() -> None:
    types = telephony_connector_types()

    assert list(types) == sorted(types, key=lambda kind: kind.value)
    assert set(types) == CONNECTOR_FUNCTIONAL_CATEGORIES["telephony"]


# -- the account's connector ---------------------------------------------------------------


class _Connectors:
    """The account's connector rows, by type."""

    def __init__(self, *rows: SimpleNamespace) -> None:
        self._rows = {row.connector_type: row for row in rows}
        self.repository = SimpleNamespace(get_by_user_and_type=self._row)

    async def _row(self, _user_id, connector_type):  # noqa: ANN001, ANN202
        return self._rows.get(connector_type)


def _row(status: ConnectorStatus) -> SimpleNamespace:
    return SimpleNamespace(
        connector_type=ConnectorType.ELEVENLABS_TELEPHONY, status=status, connector_metadata={}
    )


async def test_the_active_telephony_connector_is_the_one_whose_status_is_active() -> None:
    active = _row(ConnectorStatus.ACTIVE)

    assert await active_telephony_connector(_Connectors(active), uuid4()) is active  # type: ignore[arg-type]


@pytest.mark.parametrize("status", [ConnectorStatus.INACTIVE, ConnectorStatus.ERROR])
async def test_a_connector_switched_off_is_no_active_connector_yet_still_the_persons_row(
    status: ConnectorStatus,
) -> None:
    held = _row(status)
    connectors = _Connectors(held)

    assert await active_telephony_connector(connectors, uuid4()) is None  # type: ignore[arg-type]
    # What a disconnect takes back: every row, active or not.
    assert await telephony_connectors(connectors, uuid4()) == [held]  # type: ignore[arg-type]


async def test_an_account_without_telephony_holds_nothing() -> None:
    connectors = _Connectors()

    assert await active_telephony_connector(connectors, uuid4()) is None  # type: ignore[arg-type]
    assert await telephony_connectors(connectors, uuid4()) == []  # type: ignore[arg-type]


# -- the line -------------------------------------------------------------------------------


def test_a_line_is_read_from_the_connectors_metadata() -> None:
    connector = SimpleNamespace(
        connector_metadata={"agent_id": "ag_1", "agent_phone_number_id": "pn_1"}
    )

    line = phone_line_of(connector, api_key="sk", webhook_secret="whsec")  # type: ignore[arg-type]

    assert line is not None
    assert (line.agent_id, line.phone_number_id, line.api_key, line.webhook_secret) == (
        "ag_1",
        "pn_1",
        "sk",
        "whsec",
    )
    assert line.connector is connector


@pytest.mark.parametrize(
    "metadata",
    [
        None,
        {},
        {"agent_id": "ag_1"},
        {"agent_phone_number_id": "pn_1"},
        {"agent_id": "", "agent_phone_number_id": "pn_1"},
    ],
)
def test_a_connector_missing_its_agent_or_its_number_has_no_line(
    metadata: dict[str, str] | None,
) -> None:
    connector = SimpleNamespace(connector_metadata=metadata)

    assert phone_line_of(connector, api_key="sk", webhook_secret=None) is None  # type: ignore[arg-type]


def test_a_line_without_a_signing_secret_carries_an_empty_one() -> None:
    connector = SimpleNamespace(
        connector_metadata={"agent_id": "ag_1", "agent_phone_number_id": "pn_1"}
    )

    line = phone_line_of(connector, api_key="sk", webhook_secret=None)  # type: ignore[arg-type]

    assert line is not None and line.webhook_secret == ""


# -- a refusal, whichever vendor answered ----------------------------------------------------


def test_every_voice_vendors_refusal_is_read_by_the_same_two_facts() -> None:
    elevenlabs = ElevenLabsAgentsError(401, "Provider request refused")
    fish = FishAudioAgentsError(409, reason="draft_changed")

    for refusal, status, auth in ((elevenlabs, 401, True), (fish, 409, False)):
        assert isinstance(refusal, VoiceVendorRefusal)
        assert isinstance(refusal, VOICE_VENDOR_FAILURES)
        assert (refusal.status_code, refusal.is_auth_error) == (status, auth)


def test_a_structured_authentication_refusal_is_one_whatever_its_status() -> None:
    # ElevenLabs answers 400 with its own taxonomy for a key it no longer accepts.
    assert ElevenLabsAgentsError(400, "refused", auth_error=True).is_auth_error is True
    assert FishAudioAgentsError(401).is_auth_error is True
    assert FishAudioAgentsError(403).is_auth_error is False


# -- the second vendor ----------------------------------------------------------------------


def test_fish_audio_answers_for_its_connector_and_shares_nothing_with_the_first() -> None:
    from src.domains.telephony.fishaudio_vendor import FishAudioTelephony

    fish = telephony_vendor(ConnectorType.FISHAUDIO_TELEPHONY)
    eleven = telephony_vendor(ConnectorType.ELEVENLABS_TELEPHONY)

    assert isinstance(fish, FishAudioTelephony)
    # Two vendors, two of everything a mix-up would read as the other's.
    assert fish.signature_header != eleven.signature_header
    assert fish.agent_toolbox != eleven.agent_toolbox
    assert fish.webhook_secret_from_person is not eleven.webhook_secret_from_person
    assert {fish.service_name, eleven.service_name} == {"fishaudio", "elevenlabs"}


async def test_the_active_connector_is_found_whichever_vendor_it_names() -> None:
    fish = SimpleNamespace(
        connector_type=ConnectorType.FISHAUDIO_TELEPHONY,
        status=ConnectorStatus.ACTIVE,
        connector_metadata={},
    )
    # Activating one vendor switched the other off: the row stays, inactive.
    eleven = _row(ConnectorStatus.INACTIVE)
    connectors = _Connectors(eleven, fish)

    assert await active_telephony_connector(connectors, uuid4()) is fish  # type: ignore[arg-type]
    assert await telephony_connectors(connectors, uuid4()) == [eleven, fish]  # type: ignore[arg-type]
