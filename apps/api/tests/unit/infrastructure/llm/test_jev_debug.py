"""Native diagnostics are bounded, interpretable and independent of the paid path."""

import importlib
import json
from datetime import UTC, datetime
from fnmatch import fnmatch
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from pydantic import ValidationError

from src.infrastructure.llm.typesafe_client import ChoiceAnswer, ChoiceQuestion, NoulQuestion
from tests.helpers.debug_observation import observing

pytestmark = pytest.mark.unit


async def test_a_batch_keeps_its_exact_question_count_before_any_preview_cut() -> None:
    from src.domains.llm_config.jev_registry import JevUsage
    from src.infrastructure.llm.jev_debug_models import TRACE_BATCH_LIMIT, JevCallTrace
    from src.infrastructure.llm.jev_debug_store import begin_trace

    count = TRACE_BATCH_LIMIT + 5
    question = ChoiceQuestion(instructions="Select", criteria={"a": "A", "b": "B"})
    with observing() as probe:
        await begin_trace(
            user_id=uuid4(),
            usage=JevUsage.EVENT_CLASSIFICATION,
            run_id="run",
            model="synthetic",
            state={},
            question={str(i): question for i in range(count)},
        )
    restored = JevCallTrace.model_validate_json(probe.bodies[-1])
    assert restored.question_count == count


async def test_batch_preview_survives_its_storage_contract_and_states_its_cut() -> None:
    from src.infrastructure.llm.jev_debug_models import JevCallTrace, context_preview
    from src.infrastructure.llm.jev_debug_store import finish_trace

    question = ChoiceQuestion(instructions="Select", criteria={"a": "A", "b": "B"})
    answer = ChoiceAnswer(type="choice", choice="a", confidence=1, probabilities={"a": 1, "b": 0})
    trace = JevCallTrace(
        id=uuid4(),
        run_id="run",
        caller="synthetic",
        usage="synthetic",
        started_at=datetime.now(UTC),
        requested_model="synthetic",
        context=context_preview("synthetic"),
    )
    with observing() as probe:
        await finish_trace(
            uuid4(),
            trace,
            answer={str(i): answer for i in range(30)},
            question={str(i): question for i in range(30)},
            reported_model="synthetic",
            duration_ms=1,
            outcome="success",
            action="observed",
            status_code=None,
            counters=None,
            cost_eur=None,
        )
    restored = JevCallTrace.model_validate_json(probe.bodies[-1])
    assert len(restored.responses) + restored.omitted_responses == 30
    assert restored.omitted_responses > 0


def test_account_diagnostics_survive_a_targeted_discussion_reset() -> None:
    from src.infrastructure.cache.key_families import (
        is_reset_purgeable,
        is_user_scoped,
        scan_patterns_for,
    )
    from src.infrastructure.llm.jev_debug_store import trace_keys

    owner = uuid4()
    for key in trace_keys(owner):
        assert is_user_scoped(key)
        assert not is_reset_purgeable(key)
        assert any(fnmatch(key, pattern) for pattern in scan_patterns_for(str(owner)))


def test_context_is_bounded_and_reports_omitted_characters() -> None:
    module = importlib.import_module("src.infrastructure.llm.jev_debug_models")
    # Within the projection's budget the whole source is read: only the display is cut.
    preview = module.context_preview({"transcript": "界" * 20_000})
    assert len(preview.text) <= 6000
    assert not preview.source_limited
    assert preview.omitted_characters == preview.original_characters - len(preview.text)
    assert "界" in preview.text
    # Beyond it the projection itself cuts, and says so.
    limited = module.context_preview({"transcript": "界" * 200_000})
    assert limited.source_limited  # Length describes the bounded projection, not the unread source.
    assert limited.omitted_characters == limited.original_characters - len(limited.text)

    raw = module.context_preview("x" * 20_000)
    assert raw.original_characters == 20_000
    assert raw.omitted_characters == 14_000
    assert not raw.source_limited


def test_response_explains_opaque_candidates_and_states_the_cut() -> None:
    module = importlib.import_module("src.infrastructure.llm.jev_debug_models")
    question = ChoiceQuestion(
        instructions="Select.", criteria={f"c{i}": f"Format {i}" for i in range(20)}
    )
    answer = ChoiceAnswer(
        type="choice",
        choice="c19",
        confidence=0.99,
        probabilities={**{f"c{i}": 0.01 for i in range(19)}, "c19": 0.81},
    )
    response = module.choice_preview(answer, question)
    assert response.choice_label == "Format 19"
    assert response.probabilities[0].key == "c19"
    assert response.probabilities[0].probability == 0.81
    assert len(response.probabilities) == 10
    assert response.omitted_candidates == 10


def test_historical_trace_remains_readable_and_failure_reason_is_a_closed_code() -> None:
    module = importlib.import_module("src.infrastructure.llm.jev_debug_models")
    historical = {
        "id": str(uuid4()),
        "run_id": "synthetic-run",
        "caller": "memory_extraction",
        "usage": "observe_memory",
        "started_at": datetime.now(UTC).isoformat(),
        "requested_model": "jev-1.13.0",
        "context": {"text": "synthetic", "original_characters": 9, "omitted_characters": 0},
        "outcome": "invalid_response",
    }
    restored = module.JevCallTrace.model_validate(historical)
    assert restored.invalid_response_reason is None
    reasoned = module.JevCallTrace.model_validate(
        {**historical, "invalid_response_reason": "probability_sum"}
    )
    round_trip = module.JevCallTrace.model_validate_json(reasoned.model_dump_json())
    assert round_trip.invalid_response_reason == "probability_sum"
    with pytest.raises(ValidationError):
        module.JevCallTrace.model_validate(
            {**historical, "invalid_response_reason": "arbitrary response text"}
        )


async def test_a_trace_an_earlier_version_wrote_is_skipped_not_a_failed_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A deployment retires a trace field; the hour of traces before it stays readable."""
    store = importlib.import_module("src.infrastructure.llm.jev_debug_store")
    models = importlib.import_module("src.infrastructure.llm.jev_debug_models")
    from src.core.security.utils import encrypt_data

    current = models.JevCallTrace(
        id=uuid4(),
        run_id="synthetic-run",
        caller="jev_email_classification",
        usage="email_classification",
        started_at=datetime.now(UTC),
        requested_model="jev-1.14.0",
        context=models.context_preview("synthetic"),
    )
    # Written before ADR-374 retired the collection previews' coverage field.
    earlier = {**json.loads(current.model_dump_json()), "id": str(uuid4())}
    earlier["collection_coverage"] = None

    class _Redis:
        async def eval(self, *_args: object) -> list[str]:
            return [encrypt_data(json.dumps(earlier)), encrypt_data(current.model_dump_json())]

    async def _redis() -> _Redis:
        return _Redis()

    client = _Redis()
    client.aclose = AsyncMock()
    monkeypatch.setattr(store, "new_store", lambda: SimpleNamespace(client=client))
    page = await store.read_traces(uuid4())
    assert [call.id for call in page.calls] == [current.id]


@pytest.mark.parametrize("action", ["fallback", "preview"])
def test_trace_round_trip_keeps_caller_response_and_action(action: str) -> None:
    module = importlib.import_module("src.infrastructure.llm.jev_debug_models")
    trace = module.JevCallTrace(
        id=uuid4(),
        run_id="meeting-run",
        caller="meeting_template_selection",
        usage="meeting_template",
        started_at=datetime.now(UTC),
        requested_model="jev-1.13.0",
        context=module.context_preview({"state": "synthetic"}),
        outcome="low_confidence",
        action=action,
        action_target="meeting_synthesis",
        decision_labels={"q0": "Source title"},
    )
    restored = module.JevCallTrace.model_validate_json(trace.model_dump_json())
    assert restored.caller == "meeting_template_selection"
    assert restored.action == action
    assert restored.decision_labels == {"q0": "Source title"}
    assert restored.run_id == "meeting-run"
    assert restored.context.text == '{\n  "state": "synthetic"\n}'


async def test_batch_debug_keeps_every_answer_under_its_own_question() -> None:
    from src.infrastructure.llm.jev_debug_models import JevCallTrace, context_preview
    from src.infrastructure.llm.jev_debug_store import finish_trace
    from src.infrastructure.llm.typesafe_client import DecisionUsage

    trace = JevCallTrace(
        id=uuid4(),
        run_id="filter-run",
        caller="filter",
        usage="filter",
        started_at=datetime.now(UTC),
        requested_model="jev-1.13.0",
        context=context_preview("synthetic"),
    )
    question = ChoiceQuestion(
        instructions="Classify.", criteria={"match": "Match", "unknown": "Missing evidence"}
    )
    answers = {
        "q0": ChoiceAnswer(
            type="choice",
            choice="match",
            confidence=0.99,
            probabilities={"match": 0.999, "unknown": 0.001},
        ),
        "q1": ChoiceAnswer(
            type="choice",
            choice="unknown",
            confidence=0.99,
            probabilities={"match": 0.001, "unknown": 0.999},
        ),
    }
    with observing():
        result = await finish_trace(
            uuid4(),
            trace,
            answer=answers,
            question={"q0": question, "q1": question},
            reported_model="jev-1.13.0",
            duration_ms=200,
            outcome="success",
            action="pending",
            status_code=None,
            counters=DecisionUsage(input_tokens=700, output_tokens=30),
            cost_eur=0.0001,
        )
    assert result is not None
    restored = JevCallTrace.model_validate_json(result.model_dump_json())
    assert restored.responses["q0"].choice == "match"
    assert restored.responses["q1"].choice_label == "Missing evidence"
    assert restored.input_tokens == 700
    assert restored.response is None


def test_a_noul_is_drawn_as_its_two_outcomes() -> None:
    from src.infrastructure.llm.typesafe_client import NoulAnswer, NoulCriteria, NoulQuestion

    module = importlib.import_module("src.infrastructure.llm.jev_debug_models")
    question = NoulQuestion(
        instructions="`script.line1` is unsupported.",
        criteria=NoulCriteria(
            true={"what": "A claim exceeds its facts."}, false="Every claim holds."
        ),
    )
    preview = module.decision_preview(NoulAnswer(type="noul", noul=0.1), question)
    assert preview is not None
    assert preview.choice == "false" and preview.choice_label == "Every claim holds."
    assert preview.confidence == pytest.approx(0.8)
    assert [(p.key, p.label) for p in preview.probabilities] == [
        ("false", "Every claim holds."),
        ("true", "A claim exceeds its facts."),
    ]
    assert preview.probabilities[1].probability == pytest.approx(0.1)


def test_a_structured_choice_criterion_is_labelled_by_its_what() -> None:
    module = importlib.import_module("src.infrastructure.llm.jev_debug_models")
    question = ChoiceQuestion(
        instructions={"question": "Which listing?"},
        criteria={"other": {"what": "Nothing fits.", "examples": ["x"]}, "a": "A"},
    )
    answer = ChoiceAnswer(
        type="choice", choice="other", confidence=0.9, probabilities={"other": 0.95, "a": 0.05}
    )
    preview = module.decision_preview(answer, question)
    assert preview is not None and preview.choice_label == "Nothing fits."
    assert (
        module.decision_preview(
            answer,
            NoulQuestion.model_validate(
                {"instructions": "x", "criteria": {"true": "y", "false": "n"}}
            ),
        )
        is None
    )
