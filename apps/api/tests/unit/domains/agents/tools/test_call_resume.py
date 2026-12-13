"""A call that asked the person goes on once they answered (ADR-059 amendment (k)).

The record of such a call lives in the graph's state between its rounds: it must come back
from a checkpoint whole. The tool recognises its own record by its arguments, so two calls
resumed in one pass never read each other's. What became of each act is read from the
decision and from what its execution returned: only an act that was DONE lets the journey
it belongs to go on.
"""

from __future__ import annotations

from typing import Any

import pytest

from src.core.external_content import EXTERNAL_CONTENT_CLOSE_TAG
from src.domains.agents.tools.call_resume import (
    CALL_REPORT_KEY,
    CallResume,
    Round,
    SettledAct,
    asking,
    call_report_of,
    records_by_draft,
    resume_for,
    resumed_calls,
    settled_acts,
    stopped_notice,
)
from src.domains.agents.tools.output import UnifiedToolOutput

pytestmark = pytest.mark.unit

_ARGUMENTS = {"task": "Order the book and tell me when it ships"}
_DRAFT = {"site": "shop.example", "label": "Commander", "reasons": ["contact"]}
_DONE = SettledAct("browser_commitment", _DRAFT, "done", {"url": "https://shop.example/pay"})
_REFUSED = SettledAct("browser_commitment", {"label": "Payer"}, "refused", {})


def _confirmed(draft_id: str = "draft_1", **data: Any) -> dict[str, Any]:
    return {
        "status": "success",
        "action": "confirm",
        "draft_id": draft_id,
        "draft_type": "browser_commitment",
        "data": {"url": "https://shop.example/merci", "_draft_content": _DRAFT, **data},
    }


def _decision(action: str, draft_id: str = "draft_1") -> dict[str, Any]:
    return {
        "action": action,
        "draft_id": draft_id,
        "draft_type": "browser_commitment",
        "draft_content": _DRAFT,
    }


def test_the_record_comes_back_from_a_checkpoint_whole() -> None:
    record = CallResume(
        _ARGUMENTS,
        (Round("Cart filled: one book.", (_DONE,)), Round("Order placed.", (_REFUSED,))),
    )

    assert CallResume.from_state(record.to_state()) == record
    assert isinstance(record.to_state()["rounds"][0]["acts"][0], dict)  # plain data: msgpack


def test_a_call_recognises_its_own_record_by_its_arguments() -> None:
    mine = CallResume(_ARGUMENTS, (Round("Cart filled.", (_DONE,)),))
    other = CallResume({"task": "Read the news"}, (Round("Front page read.", (_DONE,)),))

    with resumed_calls([other, mine]):
        assert resume_for(dict(_ARGUMENTS)) == mine
        assert resume_for({"task": "Something else"}) is None

    assert resume_for(_ARGUMENTS) is None  # the reach ends with the invocation


def test_a_call_resumes_only_once_every_act_it_asked_was_done() -> None:
    """The engine decides; the tool is never handed a call the person stopped."""
    refused = CallResume(_ARGUMENTS, (Round("Cart filled.", (_REFUSED,)),))
    waiting = CallResume(_ARGUMENTS, (Round("Cart filled."),))

    for record in (refused, waiting):
        with pytest.raises(ValueError, match="every act"), resumed_calls([record]):
            pass
    assert resume_for(_ARGUMENTS) is None


def test_a_call_the_person_stopped_says_what_they_decided_after_what_it_had_found() -> None:
    """Measured on a real turn: a refusal stated BEFORE a report saying « awaits the
    person » was answered « still awaiting your confirmation ». The verdict comes last."""
    refused = stopped_notice(
        CallResume(_ARGUMENTS, (Round("Cart filled; the order awaits.", (_REFUSED,)),))
    )
    failed_act = SettledAct("browser_commitment", _DRAFT, "failed", {})
    failed = stopped_notice(CallResume(_ARGUMENTS, (Round("Cart filled.", (failed_act,)),)))

    report, verdict = refused.rsplit(EXTERNAL_CONTENT_CLOSE_TAG, 1)
    assert "Cart filled; the order awaits." in report, "a page's words stay data"
    assert "REFUSED" in verdict and "nothing is pending any more" in verdict
    assert "could NOT be performed" in failed.rsplit(EXTERNAL_CONTENT_CLOSE_TAG, 1)[1]
    assert "REFUSED" not in failed


def test_a_stopped_call_never_denies_what_was_done_in_the_persons_name() -> None:
    """An earlier act that ran stands, and a round answered in part is counted exactly."""
    paid_then_refused = CallResume(
        _ARGUMENTS, (Round("Cart filled.", (_DONE,)), Round("Payment page.", (_REFUSED,)))
    )
    in_part = CallResume(_ARGUMENTS, (Round("Two forms ready.", (_DONE, _REFUSED)),))

    earlier = stopped_notice(paid_then_refused)
    counted = stopped_notice(in_part).rsplit(EXTERNAL_CONTENT_CLOSE_TAG, 1)[1]

    block = earlier.rsplit(EXTERNAL_CONTENT_CLOSE_TAG, 1)[0]
    assert block.index("Cart filled.") < block.index("was performed") < block.index("Payment page.")
    assert "1 performed, 1 refused, 0 that could not be performed" in counted
    assert "nothing was sent" not in counted, "one of them WAS sent"


def test_settling_a_record_that_never_asked_changes_nothing() -> None:
    empty = CallResume(_ARGUMENTS, ())

    assert empty.settled((_DONE,)) == empty and not empty.waiting and not empty.went_through


def test_a_tool_that_asks_states_its_round_beside_its_drafts() -> None:
    stated = asking(_ARGUMENTS, "Cart filled: one book.")
    output = UnifiedToolOutput.data_success(
        message="Cart filled; the order awaits you.", metadata={CALL_REPORT_KEY: stated}
    )

    assert CallResume.from_state(stated) == CallResume(
        _ARGUMENTS, (Round("Cart filled: one book."),)
    )
    assert call_report_of(output) == stated
    assert call_report_of(UnifiedToolOutput.data_success(message="Read.")) is None
    assert call_report_of({"anything": "else"}) is None


def test_a_resumed_call_that_asks_again_keeps_its_earlier_rounds() -> None:
    earlier = CallResume(_ARGUMENTS, (Round("Cart filled.", (_DONE,)),))

    with resumed_calls([earlier]):
        stated = asking(_ARGUMENTS, "Payment page reached.")

    assert CallResume.from_state(stated) == CallResume(
        _ARGUMENTS, (Round("Cart filled.", (_DONE,)), Round("Payment page reached."))
    )


def test_settling_gives_the_waiting_round_its_acts_and_says_whether_the_call_goes_on() -> None:
    waiting = CallResume(_ARGUMENTS, (Round("Cart filled."),))

    assert waiting.settled((_DONE,)) == CallResume(_ARGUMENTS, (Round("Cart filled.", (_DONE,)),))
    assert waiting.settled((_DONE,)).went_through
    assert not waiting.settled((_DONE, _REFUSED)).went_through
    assert not waiting.went_through  # nothing was settled: nothing went through
    assert waiting.waiting and not waiting.settled((_REFUSED,)).waiting
    assert waiting.rounds == (Round("Cart filled."),)  # a record is a value


def test_a_record_reads_its_parts_in_order() -> None:
    record = CallResume(_ARGUMENTS, (Round("Cart filled.", (_DONE,)), Round("Paid.", (_REFUSED,))))

    assert record.reports == ("Cart filled.", "Paid.")
    assert record.part == 3  # the part the call runs next: one per round, and this one
    assert record.last_acts == (_REFUSED,)


def test_a_confirmed_act_that_ran_is_done_with_what_it_returned() -> None:
    (act,) = settled_acts(_decision("confirm"), _confirmed(title="Merci"))

    assert act == SettledAct(
        "browser_commitment",
        _DRAFT,
        "done",
        {"url": "https://shop.example/merci", "title": "Merci"},
    )


def test_a_refusal_and_a_failure_are_told_apart() -> None:
    refused = {**_confirmed(), "status": "cancelled", "action": "cancel", "data": {}}
    failed = {**_confirmed(), "status": "error", "data": {}}

    assert [act.outcome for act in settled_acts(_decision("cancel"), refused)] == ["refused"]
    assert [act.outcome for act in settled_acts(_decision("confirm"), failed)] == ["failed"]
    assert settled_acts(_decision("cancel"), refused)[0].content == _DRAFT  # from the decision


def test_a_batch_gives_each_act_its_own_outcome_in_the_order_decided() -> None:
    decision = {
        "action": "confirm_batch",
        "batch": [_decision("confirm", "draft_1"), _decision("cancel", "draft_2")],
    }
    shown = {
        "status": "partial_error",
        "action": "confirm_batch",
        "data": {
            "batch_results": [
                _confirmed("draft_1"),
                {**_confirmed("draft_2"), "status": "cancelled", "data": {}},
            ]
        },
    }

    assert set(records_by_draft(decision, shown)) == {"draft_1", "draft_2"}
    assert [act.outcome for act in settled_acts(decision, shown)] == ["done", "refused"]
    # A plan's round may settle several calls' acts at once: each call reads its own.
    assert [act.outcome for act in settled_acts(decision, shown, only={"draft_2"})] == ["refused"]
    assert settled_acts(decision, shown, only={"draft_9"}) == ()


def test_a_decision_that_executed_nothing_settles_nothing_done() -> None:
    assert records_by_draft(_decision("confirm"), None) == {}
    assert [act.outcome for act in settled_acts(_decision("confirm"), None)] == ["failed"]
    assert [act.outcome for act in settled_acts(_decision("cancel"), None)] == ["refused"]
