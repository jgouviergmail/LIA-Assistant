"""Observe the real runtime and selector without a paid provider or a live database."""

import asyncio
from contextlib import nullcontext
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from pydantic import SecretStr

from src.core.debug_observation import jev_observation_scope
from src.domains.chat.service import TrackingContext
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage
from src.domains.llm_config.jev_settings import DecisionConfiguration, JevSnapshot
from src.domains.meetings import jev_selection as selector
from src.infrastructure.llm import jev_debug_store as native
from src.infrastructure.llm import jev_runtime as runtime
from src.infrastructure.llm.jev_debug_models import JevCallTrace, context_preview
from src.infrastructure.llm.typesafe_client import (
    ChoiceAnswer,
    ChoiceBatchResult,
    ChoiceQuestion,
    ChoiceResult,
    DecisionQuestion,
    DecisionUsage,
    NoulAnswer,
    NoulCriteria,
    NoulQuestion,
    ScoreAnswer,
    ScoreQuestion,
    TypeSafeError,
)
from tests.helpers.billing_records import pending_calls
from tests.helpers.debug_observation import observing
from tests.unit.domains.meetings.test_template_resolution import DEFAULT, MEDICAL
from tests.unit.infrastructure.llm.test_jev_runtime import PRICE

pytestmark = pytest.mark.unit


async def test_hiding_panel_skips_capture_for_new_and_inflight_decisions() -> None:
    owner = uuid4()
    question = ChoiceQuestion(instructions="Select", criteria={"a": "A", "b": "B"})
    with observing(owner_id=owner) as probe:

        async def start() -> JevCallTrace | None:
            return await native.begin_trace(
                user_id=owner,
                usage=JevUsage.MEETING_TEMPLATE,
                run_id="run",
                model="jev",
                state="input",
                question=question,
            )

        trace = await start()
        assert trace is not None and len(probe.bodies) == 1
        probe.visible = False
        with patch.object(native, "_capture_trace", wraps=native._capture_trace) as capture:
            assert await start() is None
            await native.save_trace(owner, trace)
            await native.record_action(owner, trace, action="preview", outcome="success")
            capture.assert_not_called()
        assert len(probe.bodies) == 1


@pytest.mark.parametrize("usage", list(JevUsage))
@pytest.mark.parametrize("visible", [False, True])
@pytest.mark.parametrize("batch_size", [1, 5])
async def test_every_usage_keeps_each_call_and_every_answer_without_changing_its_bill(
    usage: JevUsage, visible: bool, batch_size: int
) -> None:
    """The registry drives the census, across the three primitives and repeated calls.

    A call is kept for the discussion whose work makes it, whatever its run.
    """
    owner = uuid4()
    run_id = "outside-the-observed-chat"
    tracker = TrackingContext(run_id, owner, "jev_decision", None, auto_commit=False)
    config = DecisionConfiguration("jev-1.13.0", 2, SecretStr("never-in-debug"), PRICE)
    choice = ChoiceQuestion(instructions="Select", criteria={"a": "A", "b": "B"})
    condition = NoulQuestion(
        instructions="Is it supported?", criteria=NoulCriteria(true="Supported", false="Unknown")
    )
    degree = ScoreQuestion(instructions="How warm?", criteria=["Cold", "Mild", "Hot"])
    primitives: tuple[DecisionQuestion, ...] = (choice, condition, degree)
    questions: dict[str, DecisionQuestion] = (
        {"selection": choice}
        if batch_size == 1
        else {f"q{index}": primitives[index % 3] for index in range(batch_size)}
    )
    answer = ChoiceAnswer(type="choice", choice="a", confidence=1, probabilities={"a": 1, "b": 0})
    counters = DecisionUsage(input_tokens=100, output_tokens=2)
    choices = {
        key: answer for key, question in questions.items() if isinstance(question, ChoiceQuestion)
    }
    nouls = {
        key: NoulAnswer(type="noul", noul=0.9)
        for key, question in questions.items()
        if isinstance(question, NoulQuestion)
    }
    scores = {
        key: ScoreAnswer(
            type="score", score=1.9, confidence=0.8, probabilities={"0": 0.0, "1": 0.1, "2": 0.9}
        )
        for key, question in questions.items()
        if isinstance(question, ScoreQuestion)
    }
    single_provider = AsyncMock(return_value=ChoiceResult(config.model, answer, counters))
    batch_provider = AsyncMock(
        return_value=ChoiceBatchResult(config.model, choices, counters, nouls, scores)
    )
    with (
        patch.object(runtime, "enforce_usage_limit", AsyncMock()) as guard,
        patch.object(runtime, "out_of_turn_spend", return_value=tracker),
        patch.object(runtime, "get_cached_usd_eur_rate", return_value=0.9),
        patch("src.infrastructure.llm.typesafe_client.TypeSafeClient.choose", single_provider),
        patch("src.infrastructure.llm.typesafe_client.TypeSafeClient.choose_many", batch_provider),
        patch.object(native, "_question_facts", wraps=native._question_facts) as projection,
        observing("unrelated-chat-run", owner_id=owner) as probe,
    ):
        probe.visible = visible
        attempts = [
            await runtime.choose_many_with_jev(
                usage=usage,
                user_id=owner,
                run_id=run_id,
                state={"input": f"input-{index}"},
                questions=questions,
                snapshot=JevSnapshot(True, "ready", config),
            )
            for index in range(2)
        ]
    assert single_provider.await_count == (2 if batch_size == 1 else 0)
    assert batch_provider.await_count == (2 if batch_size == 5 else 0)
    assert guard.await_count == len(attempts) == len(pending_calls(tracker)) == 2
    assert all(attempt.outcome == "success" for attempt in attempts)
    assert all(
        {*attempt.answers, *attempt.nouls, *attempt.scores} == set(questions)
        for attempt in attempts
    )
    assert projection.call_count == (2 * batch_size if visible else 0)
    saved = [JevCallTrace.model_validate_json(body) for body in probe.bodies]
    traces = {entry.id: entry for entry in saved}
    assert len(traces) == (2 if visible else 0)
    for index, entry in enumerate(traces.values()):
        assert entry.usage == usage.value and entry.caller == JEV_USAGES[usage].llm_type
        assert entry.run_id == run_id and entry.question_count == batch_size
        assert f"input-{index}" in entry.context.text
        assert (
            entry.response is not None
            if batch_size == 1
            else set(entry.responses) == set(questions)
        )
        assert entry.input_tokens == 100 and entry.output_tokens == 2
        charge = attempts[index].charge
        assert charge is not None and entry.cost_eur == charge.cost_eur
        assert "never-in-debug" not in entry.model_dump_json()


@pytest.mark.parametrize(
    "scenario,action,outcome",
    [
        ("success", "selected", "success"),
        ("uncertain", "fallback", "low_confidence"),
        ("abstain", "fallback", "no_match"),
        ("http_error", "fallback", "provider_error"),
        ("invalid", "fallback", "invalid_response"),
        ("wrong_model", "fallback", "unexpected_model"),
        ("accounting_error", "aborted", "selection_error"),
        ("tracker_error", "aborted", "processing_error"),
        ("cancel_call", "cancelled", "cancelled"),
        ("cancel_selection", "cancelled", "cancelled"),
    ],
)
async def test_one_native_call_exposes_its_actual_branch(
    scenario: str, action: str, outcome: str
) -> None:
    owner = uuid4()
    trace = JevCallTrace(
        id=uuid4(),
        run_id="meeting-run",
        caller="meeting_template_selection",
        usage="meeting_template",
        started_at=datetime.now(UTC),
        requested_model="jev-1.13.0",
        context=context_preview("synthetic transcript"),
        # As captured in the view of a discussion whose work ran the selection.
        scope=jev_observation_scope(UUID(int=2), 1),
    )
    tracker = TrackingContext("meeting-run", owner, "meeting", None, auto_commit=False)
    config = DecisionConfiguration("jev-1.13.0", 2, SecretStr("never-in-debug"), PRICE)
    answer = ChoiceAnswer(
        type="choice",
        choice="none" if scenario == "abstain" else "c1",
        confidence=0.7 if scenario == "uncertain" else 0.99,
        probabilities={"c1": 0.999, "none": 0.001},
    )
    provider = AsyncMock(
        return_value=ChoiceResult(
            "unexpected" if scenario == "wrong_model" else config.model,
            answer,
            DecisionUsage(input_tokens=100, output_tokens=2),
        )
    )
    if scenario == "http_error":
        provider.side_effect = TypeSafeError("provider_error", status_code=503)
    elif scenario == "invalid":
        provider.side_effect = TypeSafeError(
            "invalid_response",
            reason="probability_sum",
            usage=DecisionUsage(input_tokens=100, output_tokens=2),
            model=config.model,
        )
    elif scenario == "cancel_call":
        provider.side_effect = asyncio.CancelledError()
    ledger = AsyncMock()
    if scenario == "accounting_error":
        ledger.side_effect = RuntimeError("ledger failed")
    elif scenario == "cancel_selection":
        ledger.side_effect = asyncio.CancelledError()
    with (
        (
            patch.object(
                tracker, "record_node_tokens", AsyncMock(side_effect=RuntimeError("ledger failed"))
            )
            if scenario == "tracker_error"
            else nullcontext()
        ),
        patch.object(
            runtime, "load_jev_snapshot", AsyncMock(return_value=JevSnapshot(True, "ready", config))
        ),
        patch.object(runtime, "enforce_usage_limit", AsyncMock()),
        patch.object(runtime, "begin_trace", AsyncMock(return_value=trace), create=True),
        patch.object(runtime, "out_of_turn_spend", return_value=tracker),
        patch.object(runtime, "get_cached_usd_eur_rate", return_value=0.9),
        observing() as probe,
        patch.object(selector, "record_selection_charge", ledger),
        patch("src.infrastructure.llm.typesafe_client.TypeSafeClient.choose", provider),
    ):
        selection = selector.select_template_with_jev(
            meeting_id=uuid4(),
            user_id=owner,
            run_id="meeting-run",
            candidates=[DEFAULT, MEDICAL],
            excerpt="synthetic",
            calendar_title=None,
        )
        if scenario.startswith("cancel"):
            with pytest.raises(asyncio.CancelledError):
                await selection
        elif scenario in {"accounting_error", "tracker_error"}:
            with pytest.raises(RuntimeError, match="ledger"):
                await selection
        else:
            result = await selection
            assert (result.template is MEDICAL) == (scenario == "success")
    saved = [JevCallTrace.model_validate_json(body) for body in probe.bodies]
    provider.assert_awaited_once()
    assert saved, "Every actual call must leave a diagnostic when capture is enabled"
    assert all(entry.id == trace.id for entry in saved)
    last = saved[-1]
    assert (last.action, last.outcome) == (action, outcome)
    assert "never-in-debug" not in last.model_dump_json()
    assert (last.response is None) == (scenario in {"http_error", "invalid", "cancel_call"})
    assert (last.reported_model is None) == (scenario in {"http_error", "cancel_call"})
    if scenario == "invalid":
        assert last.invalid_response_reason == "probability_sum"
        assert last.input_tokens == 100 and last.output_tokens == 2
        assert last.cost_eur is not None and last.cost_eur > 0
        assert len(pending_calls(tracker)) == 1
    if action == "selected":
        assert last.action_target == f"{MEDICAL.ref}: {MEDICAL.name}"
    elif action == "fallback":
        assert last.action_target == "meeting_synthesis"
    if scenario == "http_error":
        assert last.status_code == 503
