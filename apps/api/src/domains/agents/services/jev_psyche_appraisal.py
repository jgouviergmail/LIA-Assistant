"""Whether the answering model's self-report agrees with an independent reading — observed.

After an answer, the answering model declares a hidden self-report (``psyche_eval``) that
moves the psyche engine: how the person feels, how much energy the exchange carries, who led
it and how well it went (ADR-253). Nothing checks that declaration. This observation asks the
decision provider the same four questions about the same exchange, as Scores over the levels
the self-report instruction itself describes, and files each answer beside the self-report's
own reading (``jev_fallback_agreement``; an observing usage, ADR-325 amendment 2026-12-15
(b)): the statistics then say, dimension by dimension, how often the two readings agree.
Nothing the engine does depends on it.

The self-report's values are read on the same levels by the cuts below, each taken from the
instruction's own words (``psyche_self_report_instruction``):

- valence and initiative are read by their sign: any friction « MUST be negative », only a
  purely informational request is « strictly neutral (0.0) », and an answer written after
  an order leaves D « negative ». So only a zero is neutral or balanced — within half the
  tenth the values are written in — and the five valence levels fold into those three
  bands, « slightly » joining « clearly », an answer read on the band holding the most
  probability (``answer_band``, which the held-out bench reads too);
- energy: calm up to 0.2, engaged from 0.3 to 0.6, heated from 0.7 — cut at 0.25 and 0.65;
- quality: failure up to 0.3, partial misunderstanding about 0.5, flawless at 1.0 — cut at
  0.3 and halfway to flawless, 0.75.

Best-effort end to end, after the answer has left: a switched-off usage, a withdrawn consent
or a failure leaves the turn and the psyche exactly as they were.
"""

from __future__ import annotations

from functools import cache
from time import perf_counter
from typing import Final
from uuid import UUID

import structlog
from pydantic import JsonValue, TypeAdapter

from src.core.context import current_tracker
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.llm_config.jev_fallback_agreement import UnappliedAnswer, compare_with_fallback
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_settings import JevSnapshot, load_jev_snapshot
from src.domains.llm_config.jev_statistics_sink import count_jev_outcome
from src.domains.psyche.engine import PsycheAppraisal
from src.domains.users.extraction_consent import ExtractionKind, snapshot_extraction_consent
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.jev_debug_store import record_action
from src.infrastructure.llm.jev_runtime import choose_many_with_jev
from src.infrastructure.llm.typesafe_client import ScoreAnswer, ScoreQuestion
from src.infrastructure.observability.metrics_jev import jev_decision_duration_seconds

logger = structlog.get_logger(__name__)

USAGE: Final = JevUsage.PSYCHE_APPRAISAL
#: A signed value is neutral only at zero: half the tenth the values are written in
#: absorbs a float's rounding, never a model's -0.1 (friction) or +0.1 (mild warmth).
SIGNED_NEUTRAL: Final = 0.05
#: Energy: calm below the first cut, heated from the second (the instruction's bands).
ENERGY_CUTS: Final = (0.25, 0.65)
#: Quality: a failure up to the first cut, flawless from the second.
QUALITY_CUTS: Final = (0.3, 0.75)
#: Where each of the five valence levels falls: « slightly » joins « clearly » on its side.
_VALENCE_BANDS: Final = (0, 0, 1, 2, 2)
#: How the diagnostic panel names each answer (ADR-325 §5: readable labels first).
_DECISION_LABELS: Final = {
    "valence": "How the person feels",
    "energy": "The energy of the exchange",
    "initiative": "Who led the exchange",
    "quality": "How the exchange went",
}

_QUESTIONS: Final = TypeAdapter(dict[str, ScoreQuestion])


@cache
def appraisal_questions() -> dict[str, ScoreQuestion]:
    """The four Scores, as their prompt file declares them; parsed once per worker."""
    return _QUESTIONS.validate_json(load_prompt("jev_psyche_appraisal_questions"))


def appraisal_state(person_message: str, assistant_answer: str) -> dict[str, JsonValue]:
    """What the decision provider is shown: the exchange, and nothing of the self-report."""
    return {"person_message": person_message, "assistant_answer": assistant_answer}


def signed_band(value: float) -> int:
    """A signed self-reported value as a band: 0 negative, 1 zero, 2 positive."""
    if abs(value) < SIGNED_NEUTRAL:
        return 1
    return 0 if value < 0 else 2


def cut_band(value: float, cuts: tuple[float, float]) -> int:
    """A value as the band its two cuts place it in (the lower cut is inclusive)."""
    low, high = cuts
    if value <= low:
        return 0
    return 2 if value >= high else 1


def answer_band(dimension: str, answer: ScoreAnswer) -> int:
    """The band an answer reads on the scale its dimension is compared in, 0 to 2.

    The band holding the most probability: the comparison is on bands, so a valence split
    between « slightly » and « clearly » on one side outweighs a neutral that holds more
    than either level alone. The other dimensions have one level per band. A tie keeps the
    lower band, as ``ScoreAnswer.level`` keeps the lower level.

    Args:
        dimension: The question key (``valence``, ``energy``, ``initiative``, ``quality``).
        answer: The provider's answer to it.

    Returns:
        0, 1 or 2, on the scale the self-report is read in.
    """
    if dimension != "valence":
        return answer.level
    masses = [0.0, 0.0, 0.0]
    for level, probability in answer.probabilities.items():
        masses[_VALENCE_BANDS[int(level)]] += probability
    return max(range(len(masses)), key=lambda band: (masses[band], -band))


async def _consented(user_id: UUID, extraction_revision: int) -> bool:
    """Whether the person still lets their exchanges feed the psyche, as when the turn ran."""
    async with get_db_context() as db:
        revision = await snapshot_extraction_consent(
            db, user_id, ExtractionKind.PSYCHE, expected_revision=extraction_revision
        )
    return revision is not None


async def _ask(
    user_id: UUID, run_id: str, state: dict[str, JsonValue], snapshot: JevSnapshot
) -> DecisionAttempt:
    """The provider's four answers, under the routing the observation read first."""
    # After the answer, the turn's tracker may be closed: the runtime owns its own ledger
    # scope, attributed to this run.
    token = current_tracker.set(None)
    try:
        return await choose_many_with_jev(
            usage=USAGE,
            user_id=user_id,
            run_id=run_id,
            state=state,
            questions=appraisal_questions(),
            snapshot=snapshot,
        )
    finally:
        current_tracker.reset(token)


def _compare(scores: dict[str, ScoreAnswer], appraisal: PsycheAppraisal) -> None:
    """File each answer beside the self-report's reading of the same dimension."""
    # The compared terms: a band, 0 to 2, on the scale each dimension shares.
    if (valence := scores.get("valence")) is not None:
        compare_with_fallback(
            UnappliedAnswer(USAGE, "valence", valence.confidence, answer_band("valence", valence)),
            signed_band(appraisal.valence),
        )
    if (energy := scores.get("energy")) is not None:
        compare_with_fallback(
            UnappliedAnswer(USAGE, "energy", energy.confidence, answer_band("energy", energy)),
            cut_band(appraisal.arousal, ENERGY_CUTS),
        )
    if (initiative := scores.get("initiative")) is not None:
        compare_with_fallback(
            UnappliedAnswer(
                USAGE, "initiative", initiative.confidence, answer_band("initiative", initiative)
            ),
            signed_band(appraisal.dominance),
        )
    if (quality := scores.get("quality")) is not None:
        compare_with_fallback(
            UnappliedAnswer(USAGE, "quality", quality.confidence, answer_band("quality", quality)),
            cut_band(appraisal.quality, QUALITY_CUTS),
        )


async def _record(
    user_id: UUID, attempt: DecisionAttempt, appraisal: PsycheAppraisal, started: float
) -> None:
    """File what was observed: the outcome, and each answer beside the self-report."""
    outcome = "observed" if attempt.outcome == "success" else attempt.outcome
    await record_action(
        user_id,
        attempt.diagnostic,
        action="observed",
        outcome=outcome,
        target="psyche_self_report_unchanged",
        decision_labels=_DECISION_LABELS,
    )
    count_jev_outcome(USAGE, outcome)
    jev_decision_duration_seconds.labels(usage=USAGE, outcome=outcome).observe(
        perf_counter() - started
    )
    if attempt.outcome == "success":
        _compare(attempt.scores, appraisal)


async def observe_psyche_appraisal(
    *,
    user_id: str,
    run_id: str,
    person_message: str,
    assistant_answer: str,
    appraisal: PsycheAppraisal,
    extraction_revision: int | None,
) -> None:
    """Observe how the self-report compares with an independent reading; never raises.

    A cancellation is not swallowed: whoever owns the task owns it.

    Args:
        user_id: The person the exchange was with.
        run_id: The turn's run, which the decision's cost is filed under.
        person_message: What the person wrote.
        assistant_answer: What was answered, without any declaration.
        appraisal: What the answering model declared about the exchange.
        extraction_revision: The psyche consent the turn ran under; None reads nothing.
    """
    if extraction_revision is None or not person_message.strip():
        return
    started = perf_counter()
    try:
        owner = UUID(user_id)
        # The switch first: off by default, an answer then costs this one read alone.
        snapshot = await load_jev_snapshot(USAGE)
        if not snapshot.requested or not await _consented(owner, extraction_revision):
            return
        state = appraisal_state(person_message, assistant_answer)
        await _record(owner, await _ask(owner, run_id, state, snapshot), appraisal, started)
    except Exception as error:  # noqa: BLE001 — an observation never touches the turn
        logger.info("psyche_appraisal_unobserved", error_type=type(error).__name__)


__all__ = [
    "USAGE",
    "answer_band",
    "appraisal_questions",
    "appraisal_state",
    "cut_band",
    "observe_psyche_appraisal",
    "signed_band",
]
