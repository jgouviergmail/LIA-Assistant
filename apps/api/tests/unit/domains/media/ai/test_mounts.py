"""Turning production off at boot must not erase the authenticated receipt door."""

import importlib

import pytest

from src.core.config import settings
from tests._routes import served_routes

pytestmark = pytest.mark.unit


def test_receipts_and_personal_records_mount_with_both_static_flags_off(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import src.api.v1.routes as routes

    with monkeypatch.context() as context:
        context.setattr(settings, "media_enabled", False)
        context.setattr(settings, "media_ai_enabled", False)
        try:
            importlib.reload(routes)
            paths = {route.path for route in served_routes(routes.api_router)}
            assert "/media/ai/requests/{request_id}" in paths
            assert "/media/preferences" in paths
            assert "/media/watchlist/works" in paths
        finally:
            context.undo()
            importlib.reload(routes)
