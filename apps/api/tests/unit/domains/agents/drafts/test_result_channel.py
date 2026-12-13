"""Every draft type declares where the result of its execution is read.

Measured on a production instance: a confirmed operations task ran, returned
its report under ``output``, and the result card listed the server and the
task — nothing read the report, and the next turn's model stated that not a
byte had come back. A draft's card « says its act whole » only when the act IS
the result; what an execution RETURNS to be read is a declaration, checked at
boot, never a habit of the renderer.
"""

from __future__ import annotations

import pytest

from src.domains.agents.drafts.models import DraftType
from src.domains.agents.drafts.result_channel import (
    RESULT_READINGS,
    ResultChannel,
    ResultReading,
    assert_result_reading_completeness,
    assert_result_readings,
    reported_by_its_step,
    result_body,
    resumes_its_call,
)

pytestmark = pytest.mark.unit


class TestTheDeclarationIsComplete:
    """A draft type cannot ship without saying where its result is read."""

    def test_every_draft_type_declares_its_reading(self) -> None:
        assert set(RESULT_READINGS) == set(DraftType)
        assert_result_reading_completeness()

    def test_a_type_nobody_declared_refuses_the_boot(self) -> None:
        """Proven on a failing table: a guard that runs for no case guards nothing."""
        partial = dict(RESULT_READINGS)
        del partial[DraftType.EMAIL]

        with pytest.raises(AssertionError, match="email"):
            assert_result_readings(partial)

    def test_a_body_names_the_key_it_is_read_from(self) -> None:
        broken = {**RESULT_READINGS, DraftType.EMAIL: ResultReading(ResultChannel.BODY)}

        with pytest.raises(AssertionError, match="email"):
            assert_result_readings(broken)

    def test_only_a_body_names_a_key(self) -> None:
        """A key on a card or a step report is a declaration nothing reads."""
        broken = {
            **RESULT_READINGS,
            DraftType.EMAIL: ResultReading(ResultChannel.CARD, body_key="output"),
        }

        with pytest.raises(AssertionError, match="email"):
            assert_result_readings(broken)


class TestWhatAnExecutionReturnsToBeRead:
    """The body of a result: the declared key, read as text, or nothing."""

    def test_an_operations_task_returns_its_report(self) -> None:
        assert RESULT_READINGS[DraftType.DEVOPS_TASK].channel is ResultChannel.BODY
        assert result_body("devops_task", {"output": "3 containers healthy"}) == (
            "3 containers healthy"
        )

    def test_a_replayed_tool_call_is_reported_by_its_step(self) -> None:
        """ADR-368 §10: the plan's resume reports what a confirmed tool call returned."""
        assert RESULT_READINGS[DraftType.TOOL_CALL].channel is ResultChannel.STEP_REPORT

    @pytest.mark.parametrize("empty", [None, "", "   \n  ", 0, [], {"text": "x"}])
    def test_nothing_readable_is_no_body(self, empty: object) -> None:
        assert result_body("devops_task", {"output": empty}) is None

    def test_a_card_type_has_no_body_whatever_its_data_holds(self) -> None:
        """An e-mail's execution data naming ``output`` is bookkeeping, not an answer."""
        assert result_body("email", {"output": "x"}) is None

    def test_an_unknown_type_has_no_body(self) -> None:
        assert result_body("no_such_type", {"output": "x"}) is None
        assert result_body("batch", {"output": "x"}) is None


class TestAnActThatIsOneStepOfACall:
    """ADR-059 (k): once the act ran, the call that asked it is invoked again and reports."""

    #: What a call can ask and go on from: an act of LIA's, or the person's own hands.
    _RESUMING = (
        DraftType.BROWSER_COMMITMENT,
        DraftType.BROWSER_TAKEOVER,
        DraftType.BROWSER_SIGN_IN,
    )

    def test_a_browser_act_resumes_the_call_that_asked_it(self) -> None:
        assert RESULT_READINGS[DraftType.BROWSER_COMMITMENT].channel is ResultChannel.CALL_RESUMED
        assert resumes_its_call("browser_commitment")

    def test_a_page_the_person_gave_back_resumes_the_call_that_handed_it(self) -> None:
        """ADR-403: a takeover is a pause of its task, never the end of the turn."""
        assert RESULT_READINGS[DraftType.BROWSER_TAKEOVER].channel is ResultChannel.CALL_RESUMED
        assert resumes_its_call("browser_takeover")

    def test_a_sign_in_with_a_kept_login_resumes_the_call_that_asked_it(self) -> None:
        """ADR-419: once LIA signed in, the browsing task goes on from the page reached."""
        assert RESULT_READINGS[DraftType.BROWSER_SIGN_IN].channel is ResultChannel.CALL_RESUMED
        assert resumes_its_call("browser_sign_in")

    def test_no_other_act_does(self) -> None:
        others = [kind.value for kind in DraftType if kind not in self._RESUMING]
        assert not any(resumes_its_call(kind) for kind in others)
        assert not resumes_its_call("batch")  # a mixed batch names no single type
        assert not resumes_its_call("no_such_type")

    def test_a_step_reports_what_its_replayed_call_and_its_resumed_call_returned(self) -> None:
        assert reported_by_its_step("tool_call")
        assert reported_by_its_step("browser_commitment")
        assert not reported_by_its_step("email")  # its card says its act whole
        assert not reported_by_its_step("devops_task")  # its body follows its card
        assert not reported_by_its_step("no_such_type")
