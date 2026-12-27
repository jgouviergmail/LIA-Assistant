"""How a framed document is explored: every control pressed, until all is seen or time is up.

The browser presses and renders; what was seen is the caller's to say (``saw``). The
exploration stops as soon as the caller has all it looks for, tries each control as the
context of the others when it has not, and says when it had to stop before its end: what
it did not see is then unknown, never « missing ».
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from src.core.constants import INTERACTIVE_PAGE_RUN_MAX_CHARS, INTERACTIVE_PAGE_RUN_MAX_PRESSES
from src.infrastructure.browser.framed_run import (
    Exploration,
    PageLeft,
    PageStuck,
    Swept,
    explore,
)

pytestmark = pytest.mark.unit


class FakePage:
    """A page that answers each sweep and each press with what a script says."""

    def __init__(self, sweeps: list[Swept | Exception], presses: list[Swept | Exception]) -> None:
        self._sweeps: Iterator[Swept | Exception] = iter(sweeps)
        self._presses: Iterator[Swept | Exception] = iter(presses)
        self.calls: list[str] = []
        self.budgets: list[int] = []

    async def sweep(self, milliseconds: int) -> Swept:
        self.calls.append("sweep")
        self.budgets.append(milliseconds)
        answer = next(self._sweeps)
        if isinstance(answer, Exception):
            raise answer
        return answer

    async def press(self, index: int, milliseconds: int) -> Swept:
        self.calls.append(f"press {index}")
        self.budgets.append(milliseconds)
        answer = next(self._presses)
        if isinstance(answer, Exception):
            raise answer
        return answer


class Looked:
    """What a caller looks for: done once it has seen every text it wants."""

    def __init__(self, *wanted: str) -> None:
        self._wanted = set(wanted)
        self.seen: list[str] = []

    async def __call__(self, text: str) -> bool:
        self.seen.append(text)
        self._wanted.discard(text)
        return not self._wanted


def _swept(*texts: str, pressed: int = 2, controls: int = 2, cut: bool = False) -> Swept:
    return Swept(texts=texts, pressed=pressed, controls=controls, cut=cut)


class Clock:
    """A clock a test moves by hand."""

    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


async def test_every_control_is_pressed_once_even_when_nothing_is_looked_for() -> None:
    # A page built on no data is still held to work: its controls are pressed.
    page = FakePage([_swept("b")], [])
    looked = Looked()

    found = await explore(page, looked, done=True, deadline=110.0, clock=Clock())

    assert page.calls == ["sweep"]
    assert looked.seen == ["b"]
    assert found == Exploration(controls=2, pressed=2, settled=True)


async def test_it_stops_as_soon_as_all_is_seen() -> None:
    page = FakePage([_swept("b", "c")], [])
    looked = Looked("b", "c")

    found = await explore(page, looked, done=False, deadline=110.0, clock=Clock())

    assert page.calls == ["sweep"]
    assert found.settled is True


async def test_each_control_is_tried_as_the_context_of_the_others_until_all_is_seen() -> None:
    # A view two presses away: a tab, then a line of that tab.
    page = FakePage(
        [_swept("b"), _swept(), _swept("d"), _swept("never asked")],
        [_swept(pressed=1), _swept("c", pressed=1), _swept(pressed=1)],
    )
    looked = Looked("b", "c", "d")

    found = await explore(page, looked, done=False, deadline=110.0, clock=Clock())

    assert page.calls == ["sweep", "press 0", "sweep", "press 1", "sweep"]
    assert looked.seen == ["b", "c", "d"]
    assert found == Exploration(controls=2, pressed=8, settled=True)


async def test_what_no_control_reaches_is_settled_as_not_shown() -> None:
    page = FakePage([_swept("b"), _swept(), _swept()], [_swept(pressed=1), _swept(pressed=1)])

    found = await explore(page, Looked("b", "z"), done=False, deadline=110.0, clock=Clock())

    assert page.calls == ["sweep", "press 0", "sweep", "press 1", "sweep"]
    assert found.settled is True
    assert found.pressed == 8


async def test_a_sweep_that_ran_out_of_time_settles_nothing() -> None:
    page = FakePage([_swept("b", cut=True)], [])

    found = await explore(page, Looked("b", "z"), done=False, deadline=110.0, clock=Clock())

    assert page.calls == ["sweep"]
    assert found.settled is False


async def test_a_cut_sweep_that_saw_everything_is_settled_all_the_same() -> None:
    page = FakePage([_swept("b", cut=True)], [])

    found = await explore(page, Looked("b"), done=False, deadline=110.0, clock=Clock())

    assert found.settled is True


async def test_a_first_view_longer_than_the_run_reads_settles_nothing() -> None:
    # What the page loaded with was cut: whatever its controls show after, what was not
    # seen may be in the part nobody read.
    page = FakePage([_swept("b")], [])

    found = await explore(
        page, Looked("b", "z"), done=False, deadline=110.0, cut=True, clock=Clock()
    )

    assert page.calls == ["sweep"]
    assert found.settled is False


async def test_time_up_between_two_controls_stops_there() -> None:
    clock = Clock()

    class Slow(FakePage):
        async def sweep(self, milliseconds: int) -> Swept:
            answer = await super().sweep(milliseconds)
            clock.now += 6.0
            return answer

    page = Slow([_swept("b"), _swept(), _swept()], [_swept(pressed=1), _swept(pressed=1)])

    found = await explore(page, Looked("b", "z"), done=False, deadline=110.0, clock=clock)

    # The first sweep took 6 s, the second another 6: no time is left for a third. Every
    # call into the page is given what is left, a single press like a sweep.
    assert page.calls == ["sweep", "press 0", "sweep"]
    assert page.budgets == [10_000, 4_000, 4_000]
    assert found.settled is False


async def test_a_press_that_was_cut_short_settles_nothing() -> None:
    # A select of many values, its time up before its last: what it did not show is unknown.
    page = FakePage([_swept("b"), _swept()], [_swept("c", pressed=1, cut=True)])

    found = await explore(page, Looked("b", "c", "z"), done=False, deadline=110.0, clock=Clock())

    assert page.calls == ["sweep", "press 0"]
    assert found.settled is False


async def test_the_presses_of_a_whole_run_are_bounded() -> None:
    page = FakePage(
        [_swept("b", pressed=INTERACTIVE_PAGE_RUN_MAX_PRESSES), _swept()], [_swept(pressed=1)]
    )

    found = await explore(page, Looked("b", "z"), done=False, deadline=110.0, clock=Clock())

    assert page.calls == ["sweep"]
    assert found.settled is False


async def test_the_text_of_a_whole_run_is_bounded() -> None:
    huge = "x" * (INTERACTIVE_PAGE_RUN_MAX_CHARS + 1)
    page = FakePage([_swept(huge), _swept()], [_swept(pressed=1)])

    found = await explore(page, Looked(huge, "z"), done=False, deadline=110.0, clock=Clock())

    assert page.calls == ["sweep"]
    assert found.settled is False


@pytest.mark.parametrize(
    ("failure", "stuck", "left"), [(PageStuck(), True, False), (PageLeft(), False, True)]
)
async def test_a_control_that_freezes_the_page_or_leaves_it_ends_the_exploration(
    failure: Exception, stuck: bool, left: bool
) -> None:
    page = FakePage([_swept("b"), failure], [_swept("c", pressed=1)])
    looked = Looked("b", "c", "z")

    found = await explore(page, looked, done=False, deadline=110.0, clock=Clock())

    assert page.calls == ["sweep", "press 0", "sweep"]
    assert (found.stuck, found.left, found.settled) == (stuck, left, False)
    # What was seen before the failure stays seen.
    assert looked.seen == ["b", "c"]
    assert found.pressed == 3
