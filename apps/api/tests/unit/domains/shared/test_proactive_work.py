"""The work is offered once, and a deployment that switched it on has someone to do it."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from src.domains.shared import proactive_work
from src.domains.shared.proactive_work import (
    WorkOutcome,
    WorkReading,
    WorkRequest,
    assert_proactive_worker,
    install_proactive_worker,
    proactive_worker,
)

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _nobody_installed() -> Iterator[None]:
    saved = list(proactive_work._installed)
    proactive_work._installed.clear()
    yield
    proactive_work._installed[:] = saved


async def _worker(request: WorkRequest) -> WorkReading:
    return WorkReading(WorkOutcome.NOTHING)


async def _other(request: WorkRequest) -> WorkReading:
    return WorkReading(WorkOutcome.FAILED, failure="other")


def test_nothing_is_offered_before_the_boot() -> None:
    assert proactive_worker() is None


def test_the_installed_work_is_the_one_offered_and_installing_it_again_is_harmless() -> None:
    install_proactive_worker(_worker)
    install_proactive_worker(_worker)

    assert proactive_worker() is _worker


def test_a_second_worker_is_refused() -> None:
    install_proactive_worker(_worker)

    with pytest.raises(RuntimeError, match="already_installed"):
        install_proactive_worker(_other)


def test_a_deployment_with_the_work_on_and_nobody_to_do_it_refuses_to_boot() -> None:
    with pytest.raises(RuntimeError, match="not_installed"):
        assert_proactive_worker(True)


def test_the_work_off_needs_nobody() -> None:
    assert_proactive_worker(False)

    install_proactive_worker(_worker)
    assert_proactive_worker(True)
