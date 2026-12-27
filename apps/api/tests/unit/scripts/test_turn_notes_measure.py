"""The turn-note bench (ADR-385) stops where the loop does: on a reply it does not keep."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from langchain_core.messages import AIMessage

from scripts.react import measure_turn_notes as bench
from tests.helpers.model_answers import cut, declined
from tests.helpers.scripted_model import ScriptedChatModel

pytestmark = pytest.mark.unit

SUNDAY = next(scenario for scenario in bench.SCENARIOS if scenario.key == "sunday")
FOLLOWS = "Le Train Bleu et Le Square Trousseau, ouverts le dimanche."

ENDINGS = pytest.mark.parametrize(
    ("ending", "why"),
    [(declined, "declined: cyber"), (cut, "cut at the output budget")],
    ids=["declined", "cut"],
)


def _calls(reply: AIMessage) -> AIMessage:
    """The same reply, asking for the scenario's tool as well."""
    reply.tool_calls = [{"name": "search_places", "args": {"query": "gare de Lyon"}, "id": "1"}]
    return reply


async def _played(*replies: AIMessage) -> tuple[bench.Run, ScriptedChatModel]:
    llm = ScriptedChatModel(messages=iter(replies))
    run = await bench._run(SUNDAY, "scripted", llm, with_note=True, written_reasoning=False)
    return run, llm


async def test_a_run_reads_the_answer_given_after_the_note() -> None:
    run, llm = await _played(_calls(AIMessage(content="")), AIMessage(content=FOLLOWS))

    assert (run.error, run.iterations, run.calls) == (None, 2, ["search_places"])
    assert run.note_shown and run.accepted and run.followed
    assert SUNDAY.note in str(llm.sent[1])


@ENDINGS
async def test_a_reply_the_loop_does_not_keep_runs_no_call(
    ending: Callable[[str], AIMessage], why: str
) -> None:
    """Its calls went into the thread and ran, and the run read the next answer as this turn's."""
    run, llm = await _played(_calls(ending("Je cherche.")), AIMessage(content=FOLLOWS))

    assert (run.error, run.iterations, run.calls) == (why, 1, [])
    assert (run.followed, run.final_excerpt, len(llm.sent)) == (False, "", 1)


@ENDINGS
async def test_a_call_after_the_note_left_without_an_answer_says_so(
    ending: Callable[[str], AIMessage], why: str
) -> None:
    """Judged as an answer, the words a provider stopped passed for the note being followed."""
    run, _llm = await _played(_calls(AIMessage(content="")), ending(FOLLOWS))

    assert run.note_shown
    assert (run.error, run.accepted, run.followed) == (why, False, False)


def test_the_summary_counts_the_runs_no_answer_came_out_of() -> None:
    """Read as « not followed » alone, a refusal passes for the model's own failure."""
    runs = [
        bench.Run("m", "sunday", True, followed=True),
        bench.Run("m", "sunday", True, error="declined: cyber"),
    ]

    names, _rule, row = (
        [cell.strip() for cell in line.strip("|").split("|")]
        for line in bench._summary(runs).splitlines()
    )

    assert row[names.index("followed")] == "1/2"
    assert row[names.index("no answer")] == "1/2"
