"""The Live door's keys are offered only where the deployment holds all three of their parts."""

import importlib
import itertools
from contextlib import ExitStack
from unittest.mock import patch

import pytest

from src.core.config import settings
from src.domains.external_access.audio_availability import audio_direct_deployed
from tests._routes import served_routes

pytestmark = pytest.mark.unit

_PARTS = ("external_access_audio_direct_enabled", "live_enabled", "external_access_enabled")


def test_all_three_parts_offer_the_section(monkeypatch: pytest.MonkeyPatch) -> None:
    for part in _PARTS:
        monkeypatch.setattr(settings, part, True)

    assert audio_direct_deployed() is True


@pytest.mark.parametrize("missing", _PARTS)
def test_any_missing_part_offers_nothing(monkeypatch: pytest.MonkeyPatch, missing: str) -> None:
    for part in _PARTS:
        monkeypatch.setattr(settings, part, part != missing)

    assert audio_direct_deployed() is False


def test_the_live_door_is_mounted_exactly_where_the_predicate_offers_it() -> None:
    # The routes module writes the door's mount as the three flags the capability route table
    # guard reads; the keys' settings live with the API keys' ones (their acts ask the
    # predicate). Held on every combination of the three parts.
    from src.api.v1 import routes as routes_module

    try:
        for values in itertools.product((True, False), repeat=len(_PARTS)):
            with ExitStack() as stack:
                for part, value in zip(_PARTS, values, strict=True):
                    stack.enter_context(patch.object(settings, part, value))
                offered = audio_direct_deployed()
                deployed = settings.external_access_enabled
                mounted = {
                    route.path
                    for route in served_routes(importlib.reload(routes_module).api_router)
                }
            assert ("/assistant/live/sessions" in mounted) is offered, values
            assert ("/assistant/live/sessions/{session_id}/end" in mounted) is offered, values
            assert ("/external-access/audio" in mounted) is deployed, values
            assert ("/external-access/audio/keys" in mounted) is deployed, values
    finally:
        importlib.reload(routes_module)
