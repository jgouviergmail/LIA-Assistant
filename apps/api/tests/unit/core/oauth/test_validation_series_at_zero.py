"""The OAuth validation series exist before the first callback (ADR-119).

``OAuthCallbacksRefused`` reads ``increase()``: a labelled counter has no series
until its first event, and the event that creates it is never counted. The flow
handler exports every provider's success and failure series at import, so the
first refused callback after a restart is the first one the alert sees.
"""

from __future__ import annotations

from itertools import product
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.core.oauth.exceptions import OAuthStateValidationError
from src.core.oauth.flow_handler import OAuthFlowHandler, export_validation_series
from src.core.oauth.providers import (
    GoogleOAuthProvider,
    HueOAuthProvider,
    MicrosoftOAuthProvider,
)
from src.infrastructure.observability.metrics_oauth import (
    oauth_pkce_validation_total,
    oauth_state_validation_total,
)

pytestmark = [pytest.mark.unit]

_PROVIDERS = ("google", "hue", "microsoft")


def _series(counter: object, name: str) -> set[tuple[str, str]]:
    return {
        (sample.labels["provider"], sample.labels["result"])
        for family in counter.collect()  # type: ignore[attr-defined]
        for sample in family.samples
        if sample.name == name
    }


def test_the_vocabulary_is_every_provider_class() -> None:
    """A provider added to the package is exported without a list to edit."""
    assert {
        provider.provider_name
        for provider in (GoogleOAuthProvider, HueOAuthProvider, MicrosoftOAuthProvider)
    } == set(_PROVIDERS)


@pytest.mark.parametrize(
    ("counter", "name"),
    [
        (oauth_state_validation_total, "oauth_state_validation_total"),
        (oauth_pkce_validation_total, "oauth_pkce_validation_total"),
    ],
)
def test_every_provider_series_exists_before_its_first_callback(counter: object, name: str) -> None:
    """The export the module runs at import holds every provider and result.

    Called here rather than read from the import: other tests clear the shared
    registry. The boot-time call is held by the zero-export guard.
    """
    export_validation_series()

    assert set(product(_PROVIDERS, ("success", "failed"))) <= _series(counter, name)


@pytest.mark.asyncio
async def test_a_refused_state_counts_under_its_provider() -> None:
    """The failure the alert reads is the one the refusal writes."""
    provider = MagicMock()
    provider.provider_name = "microsoft"
    session_service = MagicMock()
    session_service.get_oauth_state = AsyncMock(return_value=None)
    handler = OAuthFlowHandler(provider=provider, session_service=session_service)
    failed = oauth_state_validation_total.labels(provider="microsoft", result="failed")
    before = failed._value.get()

    with pytest.raises(OAuthStateValidationError):
        await handler._validate_state_and_get_verifier("a-state-nobody-stored")

    assert failed._value.get() == before + 1
