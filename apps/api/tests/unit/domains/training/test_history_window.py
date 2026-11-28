"""How much of a conversation a training call reads: all of it, or its latest turns as far as fits.

One mechanism for the voice and the written calls (2026-11-25): the call is rendered with its
``n`` earliest turns left out, the fewest that fit are left out, the latest ``keep`` turns never.
"""

import math
from collections.abc import Callable

import pytest
from langchain_core.messages import HumanMessage, SystemMessage

from src.core.constants import TRAINING_PROMPT_OVERHEAD_TOKENS, TRAINING_TOKEN_ESTIMATE_MARGIN
from src.core.token_budget import count_external_tokens
from src.domains.training.history_window import Fitted, fit_history, omitted_note, prompt_tokens

pytestmark = pytest.mark.unit


def _conversation(turns: int, *, size: int = 10) -> list[str]:
    return [f"turn {index} " + "x" * size for index in range(turns)]


def _render(conversation: list[str], calls: list[int]) -> Callable[[int], str]:
    def render(omitted: int) -> str:
        calls.append(omitted)
        return "scene|" + omitted_note(omitted) + "|".join(conversation[omitted:])

    return render


def _within(limit: int) -> Callable[[str], bool]:
    return lambda text: len(text) <= limit


def test_a_call_that_fits_reads_every_turn_and_says_nothing_left_out() -> None:
    calls: list[int] = []
    conversation = _conversation(5)
    found = fit_history(_render(conversation, calls), 5, _within(10_000), keep=1)
    assert found == Fitted("scene|" + "|".join(conversation), 0)
    assert calls == [0]


@pytest.mark.parametrize("turns", [2, 3, 17, 64, 129])
@pytest.mark.parametrize("limit", [400, 900, 2_000])
def test_the_fewest_earliest_turns_leave_and_the_call_is_told_how_many(
    turns: int, limit: int
) -> None:
    calls: list[int] = []
    conversation = _conversation(turns, size=40)
    found = fit_history(_render(conversation, calls), turns, _within(limit), keep=1)
    probe = _render(conversation, [])
    if len(probe(0)) <= limit:
        assert found is not None and found.omitted == 0
        return
    if len(probe(turns - 1)) > limit:
        assert found is None
        return
    assert found is not None and 0 < found.omitted <= turns - 1
    assert len(found.rendered) <= limit
    assert omitted_note(found.omitted) in found.rendered
    # One turn fewer left out would not fit: the fewest were left out.
    assert len(probe(found.omitted - 1)) > limit
    # Bounded work: a binary search, each rendering made once.
    assert len(calls) == len(set(calls)) <= math.ceil(math.log2(turns)) + 2


def test_the_latest_turns_are_never_left_out() -> None:
    conversation = _conversation(6, size=200)
    found = fit_history(_render(conversation, []), 6, _within(600), keep=2)
    assert found is not None
    assert found.omitted <= 4
    assert conversation[-1] in found.rendered and conversation[-2] in found.rendered


def test_a_scene_that_does_not_fit_with_its_kept_turns_is_refused() -> None:
    conversation = _conversation(4, size=500)
    assert fit_history(_render(conversation, []), 4, _within(700), keep=2) is None
    # Nothing to leave out, nothing that fits: refused as well.
    assert fit_history(_render([], []), 0, _within(3), keep=0) is None


def test_a_voice_may_leave_every_turn_out_and_start_from_the_scene() -> None:
    conversation = _conversation(3, size=500)
    found = fit_history(_render(conversation, []), 3, _within(200), keep=0)
    assert found is not None and found.omitted == 3
    assert "turn" not in found.rendered.split("|", 1)[1].replace(omitted_note(3), "")


def test_the_note_is_said_only_when_turns_are_left_out() -> None:
    assert omitted_note(0) == ""
    assert "3 earliest turns" in omitted_note(3)
    assert omitted_note(3, debrief=True) != omitted_note(3)
    assert "debrief" in omitted_note(3, debrief=True)


def test_a_written_prompt_is_counted_with_room_for_another_tokenizer() -> None:
    # A text pasted at length must not be refused on a window it fits several times over:
    # bytes x 2 read four to six times the tokens a model counts.
    text = "Una parola che il partner leggera. " * 3000
    messages = [SystemMessage("Play the partner."), HumanMessage(text)]
    counted = count_external_tokens("Play the partner.") + count_external_tokens(text)
    estimate = prompt_tokens(messages)
    assert estimate == math.ceil(counted * TRAINING_TOKEN_ESTIMATE_MARGIN) + (
        TRAINING_PROMPT_OVERHEAD_TOKENS
    )
    assert estimate < len(text.encode("utf-8")) // 2
    # Measured 24 Nov 2026: one vendor's tokenizer counted 6 070 tokens where the reference
    # counted 3 880 (a Spanish and French scene in JSON); the margin must cover that ratio.
    assert TRAINING_TOKEN_ESTIMATE_MARGIN * 3880 >= 6070
