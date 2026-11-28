"""The Fish Audio live key is verified by a FREE probe: the agents listing (ADR-393).

The agents ARE the models of this provider, and a session runs an agent's
PUBLISHED version: a key whose agents were never published has nothing to open
a session on, and says so at activation rather than at the first session. The
real client runs on ``httpx.MockTransport`` against the stateful fake of the
Agents API.
"""

from __future__ import annotations

import httpx
import pytest

from src.domains.connectors.api_key_verifiers import API_KEY_FUNCTIONAL_VERIFIERS
from src.domains.connectors.models import (
    CONNECTOR_FUNCTIONAL_CATEGORIES,
    ConnectorType,
    get_conflicting_connector_types,
    get_connector_display_name,
    get_functional_category,
)
from src.infrastructure.llm.providers import fishaudio_agents
from src.infrastructure.llm.providers.fishaudio_agents import FishAudioAgentsClient
from tests.helpers.fishaudio_agents_vendor import FishAudioVendor

pytestmark = pytest.mark.unit

KEY = "sk-fish-test"


@pytest.fixture
def vendor(monkeypatch: pytest.MonkeyPatch) -> FishAudioVendor:
    """A workspace the verifier reaches through the real client."""
    workspace = FishAudioVendor(api_key=KEY)
    monkeypatch.setattr(
        fishaudio_agents,
        "FishAudioAgentsClient",
        lambda api_key: FishAudioAgentsClient(api_key, transport=httpx.MockTransport(workspace)),
    )
    return workspace


def test_the_fourth_live_type_mirrors_the_others() -> None:
    # The same category, its own display name, the person's own key, no
    # conflict (the category is additive: a second live key deactivates none).
    assert ConnectorType.FISHAUDIO_LIVE.value == "fishaudio_live"
    assert get_functional_category(ConnectorType.FISHAUDIO_LIVE) == "live"
    assert ConnectorType.FISHAUDIO_LIVE in CONNECTOR_FUNCTIONAL_CATEGORIES["live"]
    assert get_connector_display_name(ConnectorType.FISHAUDIO_LIVE) == "Live (Fish Audio)"
    assert get_conflicting_connector_types(ConnectorType.FISHAUDIO_LIVE) == frozenset()
    assert not ConnectorType.FISHAUDIO_LIVE.is_keyless
    assert not ConnectorType.FISHAUDIO_LIVE.uses_global_api_key
    assert not ConnectorType.FISHAUDIO_LIVE.is_oauth


async def test_a_key_that_lists_a_published_agent_is_verified(vendor: FishAudioVendor) -> None:
    vendor.add_agent("a" * 32)
    vendor.add_agent("b" * 32, published=False)

    ok, message = await API_KEY_FUNCTIONAL_VERIFIERS[ConnectorType.FISHAUDIO_LIVE](KEY, None)

    assert ok is True
    assert "1 agent" in message


async def test_a_key_whose_agents_were_never_published_is_refused_in_words(
    vendor: FishAudioVendor,
) -> None:
    vendor.add_agent("b" * 32, published=False)

    ok, message = await API_KEY_FUNCTIONAL_VERIFIERS[ConnectorType.FISHAUDIO_LIVE](KEY, None)

    assert ok is False
    assert "published" in message


async def test_a_key_the_vendor_refuses_is_refused_and_never_named(
    vendor: FishAudioVendor,
) -> None:
    ok, message = await API_KEY_FUNCTIONAL_VERIFIERS[ConnectorType.FISHAUDIO_LIVE](
        "sk-fish-wrong-key", None
    )

    assert ok is False
    assert "401" in message and "sk-fish-wrong-key" not in message


async def test_a_vendor_that_does_not_answer_verifies_nothing(vendor: FishAudioVendor) -> None:
    vendor.transport_failures[("GET", "/agents")] = httpx.ConnectTimeout

    ok, message = await API_KEY_FUNCTIONAL_VERIFIERS[ConnectorType.FISHAUDIO_LIVE](KEY, None)

    assert ok is False
    assert "ConnectTimeout" in message
