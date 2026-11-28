"""Shared doubles of the peers domain's unit tests."""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from src.domains.shared import focus_lifecycle as focus_port


@pytest.fixture(autouse=True)
def focus_pair_withdrawal() -> Iterator[AsyncMock]:
    """Severing a pair withdraws both sides from their common Focus rhythms: recorded here.

    The port is installed by the Focus domain at import and runs real SQL; a unit session is a
    mock, so a recorded fake stands in for it and the previous adapter comes back after.

    Yields:
        The fake's ``pair`` — ``await pair(db, first, second)`` once per severance.
    """
    pair = AsyncMock()
    previous = focus_port._lifecycle
    focus_port.install_focus_lifecycle(
        SimpleNamespace(account=AsyncMock(), pair=pair, source=AsyncMock())
    )
    yield pair
    focus_port._lifecycle = previous
