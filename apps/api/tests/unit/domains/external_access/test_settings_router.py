"""The settings routes: which acts the operator's switch closes, and what stays open (ADR-280)."""

from __future__ import annotations

import pytest
from fastapi.routing import RouteContext

from src.domains.external_access.preferences import ExternalAccessPreferences
from src.domains.external_access.settings_router import router
from tests._routes import capabilities_closing, served_routes

pytestmark = pytest.mark.unit


def _operations() -> dict[tuple[str, str], RouteContext]:
    return {
        (method, str(route.path)): route
        for route in served_routes(router)
        for method in (route.methods or ())
    }


def test_the_switch_closes_the_acts_that_add_or_widen_a_door_and_nothing_else() -> None:
    closed = {
        operation
        for operation, route in _operations().items()
        if "external_access" in capabilities_closing(route)
    }
    assert closed == {
        ("POST", "/external-access/keys"),
        ("POST", "/external-access/keys/{key_id}/rotate"),
        ("PATCH", "/external-access/keys/{key_id}/level"),
    }


def test_reading_turning_off_the_option_and_revoking_stay_open() -> None:
    assert set(_operations()) >= {
        ("GET", "/external-access"),
        ("PATCH", "/external-access/preferences"),
        ("PATCH", "/external-access/keys/{key_id}"),
        ("DELETE", "/external-access/keys/{key_id}"),
    }


@pytest.mark.parametrize(
    "stored",
    [None, "on", 1, [], {"enabled": "true"}, {"enabled": 1}, {"enabled": None}],
)
def test_an_unreadable_switch_reads_off(stored: object) -> None:
    assert ExternalAccessPreferences.from_stored(stored).enabled is False


def test_a_stored_switch_reads_as_stored() -> None:
    assert ExternalAccessPreferences.from_stored({"enabled": True}).enabled is True
    assert ExternalAccessPreferences.from_stored({"enabled": True, "later": 1}).enabled is True
