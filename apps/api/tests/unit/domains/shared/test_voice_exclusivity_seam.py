"""The seam the phone reads Live through (one voice session at a time, owner rule 2026-12-16)."""

from __future__ import annotations

from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domains.shared import voice_exclusivity as seam

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def bare_seam(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts from a seam nobody installed."""
    monkeypatch.setattr(seam, "_reader", None)
    monkeypatch.setattr(seam, "_closer", None)


async def test_an_uninstalled_seam_sees_nothing_and_closes_nothing() -> None:
    assert await seam.live_session_awake(uuid4()) is False
    await seam.close_sleeping_live_session(uuid4())  # no-op, never raises


def test_the_boot_refuses_a_seam_missing_either_side() -> None:
    with pytest.raises(RuntimeError, match="reader"):
        seam.assert_live_seam_installed()
    seam.install_live_activity_reader(AsyncMock(return_value=False))
    with pytest.raises(RuntimeError, match="closer"):
        seam.assert_live_seam_installed()
    seam.install_sleeping_session_closer(AsyncMock())
    seam.assert_live_seam_installed()


async def test_the_installed_sides_answer() -> None:
    owner = uuid4()
    reader = AsyncMock(return_value=True)
    closer = AsyncMock()
    seam.install_live_activity_reader(reader)
    seam.install_sleeping_session_closer(closer)
    assert await seam.live_session_awake(owner) is True
    await seam.close_sleeping_live_session(owner)
    reader.assert_awaited_once_with(owner)
    closer.assert_awaited_once_with(owner)


def test_a_second_installer_is_refused() -> None:
    seam.install_sleeping_session_closer(AsyncMock())
    with pytest.raises(RuntimeError):
        seam.install_sleeping_session_closer(AsyncMock())
