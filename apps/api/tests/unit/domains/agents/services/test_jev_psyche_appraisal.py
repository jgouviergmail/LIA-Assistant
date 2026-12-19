"""The self-report beside an independent reading of the same exchange — observed, never applied.

What must hold: each self-reported value is read on the levels the instruction describes,
the cuts exactly where its words put them; nothing leaves without the psyche consent the
turn ran under, nor while the usage is switched off; every answer is filed beside the
self-report's own reading, at its confidence; and nothing the observation does can reach the
turn — a failure is swallowed, a cancellation is not.
"""

import asyncio
from collections.abc import Coroutine, Iterator
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4

import pytest
from langchain_core.messages import HumanMessage

from src.core.context import current_tracker
from src.core.time_utils import now_utc
from src.domains.agents.services import jev_psyche_appraisal as module
from src.domains.llm_config import jev_statistics_sink as sink_module
from src.domains.llm_config.jev_gates import JEV_GATES
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_settings import JevSnapshot
from src.domains.llm_config.jev_statistics_sink import JevStatisticsSink
from src.domains.psyche.engine import PsycheAppraisal
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import ScoreAnswer

pytestmark = pytest.mark.unit

USER = uuid4()
USAGE = JevUsage.PSYCHE_APPRAISAL.value
#: What the answering model declared: positive, heated, the person leading, a partial
#: success. Each value sits where a misread would land in another band: valence folded from
#: five levels, energy and quality each on their own cuts (0.7 is « heated » for the energy
#: but « partial » for the quality), the initiative's sign.
SELF_REPORT = PsycheAppraisal(valence=0.6, arousal=0.7, dominance=-0.5, quality=0.7)


def _score(level: int, levels: int, confidence: float) -> ScoreAnswer:
    probabilities = {str(n): (0.9 if n == level else 0.1 / (levels - 1)) for n in range(levels)}
    return ScoreAnswer(
        type="score", score=float(level), confidence=confidence, probabilities=probabilities
    )


@pytest.fixture
def sink() -> Iterator[JevStatisticsSink]:
    fresh = JevStatisticsSink()
    with patch.object(sink_module, "_SINK", fresh):
        yield fresh


@pytest.fixture
def world() -> Iterator[dict[str, AsyncMock]]:
    """Consent given, the usage on, four answers — one of them a disagreement."""
    seen_tracker: list[object | None] = []

    async def choose(**kwargs: Any) -> DecisionAttempt:
        seen_tracker.append(current_tracker.get())
        return DecisionAttempt(
            outcome="success",
            scores={
                "valence": _score(3, 5, 0.97),  # slightly positive: the positive band
                "energy": _score(2, 3, 0.81),  # heated
                "initiative": _score(0, 3, 0.62),  # the person led
                "quality": _score(2, 3, 0.88),  # flawless: the self-report says partial
            },
        )

    doubles = {
        "consent": AsyncMock(return_value=True),
        "snapshot": AsyncMock(return_value=JevSnapshot(True, "ready", None)),
        "choose": AsyncMock(side_effect=choose),
        "debug": AsyncMock(),
        "tracker_seen": seen_tracker,  # type: ignore[dict-item]
    }
    with (
        patch.object(module, "_consented", doubles["consent"]),
        patch.object(module, "load_jev_snapshot", doubles["snapshot"]),
        patch.object(module, "choose_many_with_jev", doubles["choose"]),
        patch.object(module, "record_action", doubles["debug"]),
    ):
        yield doubles


async def _observe(**over: Any) -> None:
    arguments: dict[str, Any] = {
        "user_id": str(USER),
        "run_id": "run-1",
        "person_message": "Thanks, that is exactly what I needed!",
        "assistant_answer": "Glad it helped.",
        "appraisal": SELF_REPORT,
        "extraction_revision": 3,
        **over,
    }
    await module.observe_psyche_appraisal(**arguments)


@pytest.mark.parametrize(
    ("value", "band"),
    [(-1.0, 0), (-0.1, 0), (-0.05, 0), (-0.04, 1), (0.0, 1), (0.04, 1), (0.05, 2), (0.1, 2)],
)
def test_a_signed_value_is_neutral_only_at_zero(value: float, band: int) -> None:
    """« strictly neutral (0.0) », any friction negative: a model's tenth is always a side.

    136 real self-reports (dev, 2026-12-15) held 23 valences at ±0.1: read as neutral, a
    +0.1 would disagree with an independent « slightly positive ».
    """
    assert module.signed_band(value) == band


@pytest.mark.parametrize(
    ("value", "cuts", "band"),
    [
        (0.2, module.ENERGY_CUTS, 0),
        (0.25, module.ENERGY_CUTS, 0),
        (0.3, module.ENERGY_CUTS, 1),
        (0.6, module.ENERGY_CUTS, 1),
        (0.65, module.ENERGY_CUTS, 2),
        (0.3, module.QUALITY_CUTS, 0),
        (0.5, module.QUALITY_CUTS, 1),
        (0.75, module.QUALITY_CUTS, 2),
    ],
)
def test_a_bounded_value_is_cut_where_the_instruction_puts_its_bands(
    value: float, cuts: tuple[float, float], band: int
) -> None:
    assert module.cut_band(value, cuts) == band


def test_the_five_valence_levels_fold_into_three_bands() -> None:
    certain = [_score(level, 5, 0.99) for level in range(5)]
    assert [module.answer_band("valence", answer) for answer in certain] == [0, 0, 1, 2, 2]


@pytest.mark.parametrize(
    ("probabilities", "band"),
    [
        # Split between « clearly » and « slightly » negative, the side outweighs a neutral
        # holding more than either level alone: the likeliest level would read neutral.
        ({"0": 0.25, "1": 0.35, "2": 0.4, "3": 0.0, "4": 0.0}, 0),
        ({"0": 0.0, "1": 0.0, "2": 0.4, "3": 0.3, "4": 0.3}, 2),
        # A tie keeps the lower band, as a Score's likeliest level keeps the lower level.
        ({"0": 0.0, "1": 0.5, "2": 0.0, "3": 0.5, "4": 0.0}, 0),
    ],
)
def test_valence_is_read_on_the_band_holding_the_most_probability(
    probabilities: dict[str, float], band: int
) -> None:
    """The comparison is on bands: the answer's band is the one its distribution favours."""
    expected = sum(int(level) * p for level, p in probabilities.items())
    answer = ScoreAnswer(type="score", score=expected, confidence=0.4, probabilities=probabilities)
    assert module.answer_band("valence", answer) == band


def test_a_three_level_dimension_reads_its_likeliest_level() -> None:
    """One level per band: energy, initiative and quality read the likeliest level."""
    answer = ScoreAnswer(
        type="score", score=1.3, confidence=0.5, probabilities={"0": 0.1, "1": 0.5, "2": 0.4}
    )
    assert [module.answer_band(d, answer) for d in ("energy", "initiative", "quality")] == [1, 1, 1]


def test_the_questions_are_the_gates_scores_over_the_described_levels() -> None:
    questions = module.appraisal_questions()
    assert list(questions) == [gate.key for gate in JEV_GATES[JevUsage.PSYCHE_APPRAISAL]]
    assert [len(question.criteria) for question in questions.values()] == [5, 3, 3, 3]
    assert "`person_message`" in str(questions["valence"].instructions)


async def test_each_answer_is_filed_beside_the_self_report_at_its_confidence(
    sink: JevStatisticsSink, world: dict[str, Any]
) -> None:
    turn_tracker = object()
    token = current_tracker.set(turn_tracker)  # type: ignore[arg-type]
    try:
        await _observe()
        assert current_tracker.get() is turn_tracker
    finally:
        current_tracker.reset(token)
    day = now_utc().date()
    batch = sink.take()
    assert batch.fallback == {
        (day, USAGE, "valence", 97, True): 1,
        (day, USAGE, "energy", 81, True): 1,
        (day, USAGE, "initiative", 62, True): 1,
        (day, USAGE, "quality", 88, False): 1,
    }
    assert batch.outcomes == {(day, USAGE, "observed"): 1}
    sent = world["choose"].await_args.kwargs
    # The exchange alone: nothing of the self-report reaches the provider.
    assert sent["state"] == {
        "person_message": "Thanks, that is exactly what I needed!",
        "assistant_answer": "Glad it helped.",
    }
    assert sent["run_id"] == "run-1" and sent["user_id"] == USER
    # After the answer the turn's tracker may be closed: the runtime owns its own scope.
    assert world["tracker_seen"] == [None]
    # The diagnostic panel names each answer, never by its bare key (ADR-325 §5).
    labels = world["debug"].await_args.kwargs["decision_labels"]
    assert set(labels) == set(module.appraisal_questions())
    assert all(label and label != key for key, label in labels.items())


async def test_nothing_leaves_without_the_consent_the_turn_ran_under(
    sink: JevStatisticsSink, world: dict[str, Any]
) -> None:
    world["consent"].return_value = False
    await _observe()
    world["choose"].assert_not_awaited()
    assert sink.pending_rows == 0


@pytest.mark.parametrize("over", [{"extraction_revision": None}, {"person_message": "  "}])
async def test_nothing_to_hold_reads_nothing(world: dict[str, Any], over: dict[str, Any]) -> None:
    await _observe(**over)
    world["consent"].assert_not_awaited()
    world["choose"].assert_not_awaited()


async def test_a_switched_off_usage_asks_nothing(
    sink: JevStatisticsSink, world: dict[str, Any]
) -> None:
    """Off by default: every answer with a self-report then costs its switch's read alone."""
    world["snapshot"].return_value = JevSnapshot(False, "ready", None)
    await _observe()
    world["consent"].assert_not_awaited()
    world["choose"].assert_not_awaited()
    assert sink.pending_rows == 0


async def test_a_provider_that_did_not_answer_is_counted_and_compares_nothing(
    sink: JevStatisticsSink, world: dict[str, Any]
) -> None:
    world["choose"].side_effect = None
    world["choose"].return_value = DecisionAttempt(outcome="timeout")
    await _observe()
    batch = sink.take()
    assert batch.outcomes == {(now_utc().date(), USAGE, "timeout"): 1}
    assert batch.fallback == {}


@pytest.mark.parametrize("broken", ["consent", "snapshot", "choose", "debug"])
async def test_an_observation_that_breaks_leaves_the_turn_alone(
    sink: JevStatisticsSink, world: dict[str, Any], broken: str
) -> None:
    world[broken].side_effect = RuntimeError("synthetic failure")
    await _observe()
    assert sink.take().fallback == {}


async def test_a_cancellation_is_never_swallowed(world: dict[str, Any]) -> None:
    world["choose"].side_effect = asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        await _observe()


def test_the_observation_is_scheduled_after_the_answer_only_with_a_self_report() -> None:
    """The psyche branch schedules it beside the engine's update; no self-report, nothing."""
    from types import SimpleNamespace

    from src.domains.agents.nodes import post_response_extractions as scheduler
    from tests.helpers.runtime_context import installed_runtime_context, make_runtime_context

    names: list[str] = []

    def fire(coro: Coroutine[object, object, object], *, name: str = "", **_: Any) -> None:
        coro.close()
        names.append(name)

    context = make_runtime_context(
        user_id=UUID(str(USER)), thread_id="t", conversation_id="t", psyche_enabled=True
    )
    flags = SimpleNamespace(
        open_loops_enabled=False, journals_enabled=False, psyche_enabled=True, habits_enabled=False
    )
    state = {"messages": [HumanMessage(content="Merci, c'est parfait !")]}
    for appraisal in (SELF_REPORT, None):
        with (
            installed_runtime_context(context),
            patch.object(scheduler, "safe_fire_and_forget", side_effect=fire),
            patch.object(scheduler, "settings", flags),
        ):
            scheduler._schedule_post_response_extractions(
                state,  # type: ignore[arg-type]
                {"configurable": {"thread_id": "t"}},
                "run-12345678",
                user_msg_is_trivial=False,
                personality_instruction=None,
                user_message_embedding=None,
                user_language="en",
                final_content="Glad it helped.",
                previous_journal_injected_ids=[],
                psyche_appraisal=appraisal,
            )
    observed = [name for name in names if name.startswith("psyche_appraisal_")]
    assert observed == [f"psyche_appraisal_{USER}_run-1234"]
