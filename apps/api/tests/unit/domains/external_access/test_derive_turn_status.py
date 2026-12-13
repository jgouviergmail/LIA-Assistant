"""Where a request stands, from recorded facts and from a settled run — the same status both ways."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import pytest

from src.core.constants import (
    INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE,
    USAGE_LIMIT_EXCEEDED_ERROR_CODE,
)
from src.core.conversation_execution import ExecutionKind, ExecutionPhase, RunBusy, RunEnd
from src.core.conversation_target import ConversationKind, ConversationRef
from src.core.i18n_external_access import external_access_sentence
from src.core.stream_codes import RUN_STOPPED_ERROR_CODE
from src.domains.external_access import observation
from src.domains.external_access.handles import RequestHandle
from src.domains.external_access.observation import (
    RowFacts,
    TurnFacts,
    confirm_url,
    derive_turn_status,
    view_from_result,
)
from src.domains.external_access.views import DiscussionView, TurnStatus
from src.infrastructure.scheduler.out_of_turn_run import RunOutcome, RunResult, TurnInterrupt

pytestmark = pytest.mark.unit

RUN = "run-1"
DISCUSSION = DiscussionView(id=uuid4(), kind=ConversationKind.MAIN, title=None)
HANDLE = RequestHandle(
    user_id=uuid4(),
    grant_id=uuid4(),
    conversation_id=DISCUSSION.id,
    revision=2,
    run_id=RUN,
    issued_at=datetime(2026, 12, 11, 8, 0, tzinfo=UTC),
)


def _busy(run_id: str, phase: ExecutionPhase) -> RunBusy:
    target = ConversationRef(HANDLE.user_id, DISCUSSION.id, ConversationKind.MAIN, 2, uuid4())
    return RunBusy(target, ExecutionKind.GRAPH, phase, run_id, "stream-1", cancellable=True)


def _pending(kind: str) -> dict[str, Any]:
    return {"run_id": RUN, "action_requests": [{"type": kind}]}


def _facts(**overrides: Any) -> TurnFacts:
    base = TurnFacts(
        discussion=DISCUSSION,
        revision_now=2,
        active=None,
        latest_closed=False,
        latest_end=None,
        pending=None,
        row=None,
    )
    return replace(base, **overrides)


def _row(content: str = "Il fera **12 °C**.", **flags: bool) -> RowFacts:
    return RowFacts(
        content=content,
        is_question=flags.get("question", False),
        interrupted=flags.get("interrupted", False),
    )


@pytest.mark.parametrize(
    ("facts", "status", "code"),
    [
        (_facts(revision_now=3), TurnStatus.UNKNOWN, "discussion_reset"),
        (_facts(revision_now=None), TurnStatus.UNKNOWN, "discussion_reset"),
        (_facts(active=_busy(RUN, ExecutionPhase.RUNNING)), TurnStatus.RUNNING, None),
        (_facts(active=_busy(RUN, ExecutionPhase.DRAINING)), TurnStatus.RUNNING, None),
        (_facts(active=_busy(RUN, ExecutionPhase.RECOVERING)), TurnStatus.UNKNOWN, "recovering"),
        (_facts(pending=_pending("clarification")), TurnStatus.QUESTION, None),
        (_facts(pending=_pending("draft_critique")), TurnStatus.QUESTION, None),
        (_facts(row=_row()), TurnStatus.ANSWERED, None),
        (_facts(row=_row(interrupted=True)), TurnStatus.FAILED, "interrupted"),
        (
            _facts(latest_closed=True, latest_end=RunEnd.INTERRUPTED),
            TurnStatus.FAILED,
            "interrupted",
        ),
        (_facts(latest_closed=True, latest_end=RunEnd.UNSTARTED), TurnStatus.FAILED, "not_started"),
        (
            _facts(latest_closed=True, latest_end=RunEnd.NORMAL),
            TurnStatus.UNKNOWN,
            "no_answer_recorded",
        ),
        (_facts(latest_closed=True, latest_end=None), TurnStatus.UNKNOWN, "end_not_declared"),
        (
            _facts(row=_row(question=True), latest_closed=True, latest_end=RunEnd.NORMAL),
            TurnStatus.UNKNOWN,
            "no_answer_recorded",
        ),
        (_facts(), TurnStatus.UNKNOWN, "not_found"),
    ],
)
def test_the_status_table(facts: TurnFacts, status: TurnStatus, code: str | None) -> None:
    view = derive_turn_status(facts, HANDLE, request="h", language="fr")

    assert (view.status, view.error_code) == (status, code)
    assert view.request == "h" and view.discussion == DISCUSSION


def test_another_runs_activity_says_nothing_of_this_request() -> None:
    # The collector keeps the active run only when it is the handle's: none here.
    view = derive_turn_status(_facts(), HANDLE, request="h", language="fr")

    assert view.status is TurnStatus.UNKNOWN and view.error_code == "not_found"


def test_an_answer_reads_as_plain_text() -> None:
    view = derive_turn_status(
        _facts(row=_row("**Oui**, à [9 h](https://x.example)")), HANDLE, request="h", language="fr"
    )

    assert view.text == "Oui, à 9 h (https://x.example)"


def test_a_confirmation_carries_the_apps_link_and_a_clarification_does_not() -> None:
    confirming = derive_turn_status(
        _facts(pending=_pending("draft_critique"), row=_row("Envoyer ce mail ?", question=True)),
        HANDLE,
        request="h",
        language="fr",
    )
    clarifying = derive_turn_status(
        _facts(pending=_pending("clarification"), row=_row("Quel Paul ?", question=True)),
        HANDLE,
        request="h",
        language="fr",
    )

    assert confirming.confirm_url == confirm_url(DISCUSSION, "fr")
    assert (
        confirming.text.startswith("Envoyer ce mail ?")
        and confirming.confirm_url in confirming.text
    )
    assert (clarifying.text, clarifying.confirm_url) == ("Quel Paul ?", None)


def test_an_unknown_question_kind_waits_in_the_app() -> None:
    view = derive_turn_status(
        _facts(pending=_pending("brand_new_kind")), HANDLE, request="h", language="en"
    )

    assert view.status is TurnStatus.QUESTION and view.confirm_url is not None


def test_the_link_opens_the_discussion_in_the_persons_language(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(observation.settings, "frontend_url", "https://lia.example/")

    assert confirm_url(DISCUSSION, "zh-CN") == (
        f"https://lia.example/zh/dashboard/chat?conversation={DISCUSSION.id}"
    )


def _result(outcome: RunOutcome, **fields: Any) -> RunResult:
    return RunResult(outcome=outcome, text=fields.pop("text", ""), attempts=1, **fields)


@pytest.mark.parametrize(
    ("result", "facts", "status"),
    [
        (
            _result(RunOutcome.SUCCESS, text="Il fera 12 °C."),
            _facts(row=_row("Il fera 12 °C.")),
            TurnStatus.ANSWERED,
        ),
        (
            _result(
                RunOutcome.WAITING,
                interrupt=TurnInterrupt(kind="clarification", question="Quel Paul ?"),
            ),
            _facts(pending=_pending("clarification"), row=_row("Quel Paul ?", question=True)),
            TurnStatus.QUESTION,
        ),
        (
            _result(RunOutcome.FAILED, error_code=RUN_STOPPED_ERROR_CODE),
            _facts(latest_closed=True, latest_end=RunEnd.INTERRUPTED),
            TurnStatus.FAILED,
        ),
    ],
)
def test_a_settled_run_and_its_records_say_the_same(
    result: RunResult, facts: TurnFacts, status: TurnStatus
) -> None:
    settled = view_from_result(result, request="h", discussion=DISCUSSION, language="fr")
    recorded = derive_turn_status(facts, HANDLE, request="h", language="fr")

    assert settled.status is recorded.status is status
    assert settled.error_code == recorded.error_code


def test_a_ceiling_is_refused_a_busy_account_is_busy_and_nothing_ran() -> None:
    refused = view_from_result(
        _result(RunOutcome.QUOTA_BLOCKED), request="h", discussion=DISCUSSION, language="fr"
    )
    busy = view_from_result(
        _result(RunOutcome.BUSY), request=None, discussion=DISCUSSION, language="fr"
    )

    assert refused.status is TurnStatus.REFUSED
    assert (busy.status, busy.request, busy.retry_after_seconds) == (TurnStatus.BUSY, None, 15)


@pytest.mark.parametrize(
    ("engine_code", "said"),
    [
        ("TimeoutError", "failed"),
        ("stream_error", "failed"),
        (None, "failed"),
        (RUN_STOPPED_ERROR_CODE, "interrupted"),
        (USAGE_LIMIT_EXCEEDED_ERROR_CODE, USAGE_LIMIT_EXCEEDED_ERROR_CODE),
        (INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE, INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE),
    ],
)
def test_a_failed_run_is_said_in_the_doors_closed_vocabulary(
    engine_code: str | None, said: str
) -> None:
    view = view_from_result(
        _result(RunOutcome.FAILED, error_code=engine_code),
        request="h",
        discussion=DISCUSSION,
        language="fr",
    )

    assert (view.status, view.error_code) == (TurnStatus.FAILED, said)


@pytest.mark.parametrize(
    ("engine_code", "said"),
    [
        (None, USAGE_LIMIT_EXCEEDED_ERROR_CODE),
        (USAGE_LIMIT_EXCEEDED_ERROR_CODE, USAGE_LIMIT_EXCEEDED_ERROR_CODE),
        (INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE, INSTANCE_BUDGET_EXHAUSTED_ERROR_CODE),
    ],
)
def test_a_ceiling_that_refused_the_run_is_said_under_a_ceiling_code(
    engine_code: str | None, said: str
) -> None:
    view = view_from_result(
        _result(RunOutcome.QUOTA_BLOCKED, error_code=engine_code),
        request="h",
        discussion=DISCUSSION,
        language="fr",
    )

    assert (view.status, view.error_code) == (TurnStatus.REFUSED, said)


def test_a_limit_that_stopped_a_started_run_is_said_as_such() -> None:
    view = view_from_result(
        _result(RunOutcome.FAILED, error_code=USAGE_LIMIT_EXCEEDED_ERROR_CODE, text="Demain, 12"),
        request="h",
        discussion=DISCUSSION,
        language="fr",
    )

    assert view.text == f"Demain, 12\n\n{external_access_sentence('failed_ceiling', 'fr')}"
