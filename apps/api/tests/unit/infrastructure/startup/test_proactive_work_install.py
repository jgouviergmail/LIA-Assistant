"""The boot offers the heartbeat's work, and refuses it switched on with nobody to do it."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from src.core.config import settings
from src.domains.shared import proactive_work as port
from src.infrastructure.startup.errors import StartupCompletenessError
from src.infrastructure.startup.proactive_work import install_proactive_work

pytestmark = pytest.mark.unit


@pytest.fixture
def _restored() -> Iterator[None]:
    saved = list(port._installed)
    yield
    port._installed[:] = saved


def test_the_boot_installs_the_agents_work(_restored: None) -> None:
    from src.domains.agents.services.proactive_work import run_proactive_work

    install_proactive_work()

    assert port.proactive_worker() is run_proactive_work


def test_the_work_switched_on_without_a_worker_stops_the_boot(
    _restored: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_proactive_work()
    port._installed.clear()  # the install line gone: the module is already imported
    monkeypatch.setattr(settings, "heartbeat_work_enabled", True)

    with pytest.raises(StartupCompletenessError):
        install_proactive_work()


def test_the_work_off_needs_no_worker(_restored: None, monkeypatch: pytest.MonkeyPatch) -> None:
    install_proactive_work()
    port._installed.clear()
    monkeypatch.setattr(settings, "heartbeat_work_enabled", False)

    install_proactive_work()
