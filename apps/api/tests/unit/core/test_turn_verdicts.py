"""Corrections are observed when visible, without a second per-turn collector."""

import asyncio

import pytest

from src.core.turn_verdicts import VERDICT_KINDS, note_verdict
from tests.helpers.debug_observation import observing

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("kind", sorted(VERDICT_KINDS))
def test_each_declared_correction_is_observed_only_while_visible(kind: str) -> None:
    with observing() as observer:
        observer.visible = False
        note_verdict(kind, "before")
        observer.visible = True
        note_verdict(kind, "during")
        observer.visible = False
        note_verdict(kind, "after")
        assert [(event.phase, event.data) for event in observer.events] == [
            (kind, {"detail": "during"})
        ]


def test_no_turn_and_unknown_vocabulary_are_silent() -> None:
    note_verdict("quota_refused")
    with observing() as observer:
        note_verdict("undeclared")
        assert observer.events == []


async def test_children_keep_the_invocation_and_close_stops_late_corrections() -> None:
    ready = asyncio.Event()
    with observing("original") as observer:

        async def child() -> None:
            await ready.wait()
            note_verdict("history_repaired", "calls")

        task = asyncio.create_task(child())
        observer.visible = False
        ready.set()
        await task
        assert observer.events == []
