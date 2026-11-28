"""Unit tests for the telephony connector types: two vendors, one category (P1.2, ADR-393)."""

import pytest

from src.domains.connectors.models import (
    ConnectorType,
    get_conflicting_connector_types,
    get_connector_display_name,
    get_functional_category,
)


@pytest.mark.unit
def test_telephony_connector_type_exists():
    assert ConnectorType.ELEVENLABS_TELEPHONY.value == "elevenlabs_telephony"


@pytest.mark.unit
def test_telephony_is_its_own_category_and_has_display_name():
    assert get_functional_category(ConnectorType.ELEVENLABS_TELEPHONY) == "telephony"
    assert get_connector_display_name(ConnectorType.ELEVENLABS_TELEPHONY) == "ElevenLabs Telephony"


@pytest.mark.unit
def test_the_second_vendor_is_a_telephony_connector_with_its_own_name():
    assert ConnectorType.FISHAUDIO_TELEPHONY.value == "fishaudio_telephony"
    assert get_functional_category(ConnectorType.FISHAUDIO_TELEPHONY) == "telephony"
    assert get_connector_display_name(ConnectorType.FISHAUDIO_TELEPHONY) == "Fish Audio Telephony"


@pytest.mark.unit
def test_the_two_telephony_vendors_exclude_each_other():
    # One provider phones for an account: activating one switches the other off
    # (enforced on real rows by the telephony activation integration tests).
    assert get_conflicting_connector_types(ConnectorType.ELEVENLABS_TELEPHONY) == frozenset(
        {ConnectorType.FISHAUDIO_TELEPHONY}
    )
    assert get_conflicting_connector_types(ConnectorType.FISHAUDIO_TELEPHONY) == frozenset(
        {ConnectorType.ELEVENLABS_TELEPHONY}
    )
