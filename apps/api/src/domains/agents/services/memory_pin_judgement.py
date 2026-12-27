"""How long each fact an extraction writes lasts: lasting or passing (ADR-415).

A memory has two lifetimes and its pin says which: pinned it lasts, unpinned it fades
once nothing recalls it. The extraction decides WHAT is worth remembering; this module
reads HOW LONG, on the fact itself and never on how often it will serve:

1. one native decision per distinct fact, the usage ``JevUsage.MEMORY_PIN``, whose one
   gate, ``lasting``, is a probability the administrator moves from 0 (every fact lasts)
   to 1 (only a fact judged certain does);
2. where it decided nothing (the usage is off, its slot unready, the call failed or was
   refused, the answer holds no probability), what the extraction stated of the fact;
3. where nobody said anything, nothing: the fact is born pinned (``protection``).

Read for every creation, and for the correction of a PASSING memory: « I passed my
driving test » is written over « I am taking it in December », and it lasts. Nothing is
paid for a directive, nor for the correction of a pinned memory: both keep their pin.

Every decision is asked BEFORE the extraction's write transaction opens: no session is
held across the provider's call (ADR-304).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from time import perf_counter
from typing import Final
from uuid import UUID, uuid4

import structlog
from pydantic import JsonValue

from src.core.context import current_tracker
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.llm_config.jev_gates import gate_passes
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_statistics_sink import count_jev_outcome
from src.domains.memories.models import Memory
from src.domains.memories.protection import is_directive, stated_lasting
from src.domains.memories.schemas import ExtractedMemory
from src.domains.users.extraction_consent import ExtractionKind, snapshot_extraction_consent
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.jev_debug_store import record_action
from src.infrastructure.llm.jev_runtime import choose_with_jev
from src.infrastructure.llm.typesafe_client import NoulQuestion
from src.infrastructure.observability.metrics_jev import jev_decision_duration_seconds

logger = structlog.get_logger(__name__)

USAGE: Final = JevUsage.MEMORY_PIN
#: The gate a fact's probability of being lasting is read through.
GATE: Final = "lasting"
#: The question key of a single native question (``choose_with_jev``).
_ANSWER: Final = "selection"
#: What the debug trace says a judgement led to. One that decided nothing claims no pin.
_LED_TO: Final[Mapping[bool | None, str]] = {
    True: "memory_born_pinned",
    False: "memory_born_unpinned",
    None: "extraction_lifetime_unchanged",
}

#: One fact asked about: its words, and the category it will be written in.
type _Fact = tuple[str, str]


def pin_question() -> NoulQuestion:
    """The one condition asked of a fact: is it lasting.

    Returns:
        The question, as its prompt file declares it.
    """
    return NoulQuestion.model_validate_json(load_prompt("jev_memory_pin_question", version="v1"))


def passing_facts(held: Sequence[tuple[Memory, float]]) -> dict[str, str]:
    """The passing memories among those an extraction is offered.

    Args:
        held: The memories offered, with their search score, still attached.

    Returns:
        The category of each unpinned one, by id.
    """
    return {str(memory.id): memory.category for memory, _score in held if not memory.pinned}


def fact_state(content: str, category: str) -> dict[str, JsonValue]:
    """What the decision provider is shown of one fact: its words and its category.

    Args:
        content: The fact, as the extraction wrote it.
        category: Its category.

    Returns:
        The state the question judges (``memory`` is the member it names).
    """
    return {"memory": content, "category": category}


def read_lasting(attempt: DecisionAttempt) -> bool | None:
    """What an attempt decided: True lasting, False passing, None when nothing.

    Args:
        attempt: The decision provider's attempt for one fact.

    Returns:
        The reading at the thresholds the operation froze, or None.
    """
    answer = attempt.nouls.get(_ANSWER) if attempt.outcome == "success" else None
    if answer is None:
        return None
    return gate_passes(attempt.thresholds, USAGE, GATE, answer.noul)


def _outcome(attempt: DecisionAttempt, lasting: bool | None) -> str:
    """The bounded outcome code of one judgement."""
    if lasting is not None:
        return "lasting" if lasting else "passing"
    return "uncertain" if attempt.outcome == "success" else attempt.outcome


async def _ask(owner: UUID, run_id: str, content: str, category: str) -> DecisionAttempt:
    """Ask the decision provider about one fact; a failure is an undecided attempt."""
    # A post-response task may outlive the turn's ambient tracker: the native runtime
    # then owns and commits a ledger scope of its own, attributed to this run.
    token = current_tracker.set(None)
    try:
        return await choose_with_jev(
            usage=USAGE,
            user_id=owner,
            run_id=run_id,
            state=fact_state(content, category),
            question=pin_question(),
        )
    except Exception as exc:
        # A refused spend lands here too: what the extraction stated then stands.
        logger.info("memory_pin_judgement_fallback", error_type=type(exc).__name__)
        return DecisionAttempt(outcome="unavailable")
    finally:
        current_tracker.reset(token)


async def _judge(owner: UUID, run_id: str, content: str, category: str) -> bool | None:
    """Judge one fact and file what was decided; never raises."""
    started = perf_counter()
    attempt = await _ask(owner, run_id, content, category)
    lasting = read_lasting(attempt)
    outcome = _outcome(attempt, lasting)
    try:
        await record_action(
            owner,
            attempt.diagnostic,
            action="fallback" if lasting is None else "selected",
            outcome=outcome,
            target=_LED_TO[lasting],
        )
        count_jev_outcome(USAGE, outcome)
        jev_decision_duration_seconds.labels(usage=USAGE, outcome=outcome).observe(
            perf_counter() - started
        )
    except Exception as exc:
        logger.warning("memory_pin_judgement_record_failed", error_type=type(exc).__name__)
    return lasting


def _fact_of(action: ExtractedMemory, passing: Mapping[str, str]) -> _Fact | None:
    """The fact whose lifetime one action decides.

    Args:
        action: What the extraction proposed.
        passing: The category of each passing memory it was offered, by id.

    Returns:
        Its words and the category it will be written in; None when the action decides
        no lifetime: a retirement, a directive, the correction of a memory that lasts
        already, or one that brings no new words.
    """
    held = passing.get(action.memory_id or "") if action.action == "update" else None
    category = (action.category or held) if held or action.action == "create" else None
    if not action.content or not category or is_directive(category):
        return None
    return action.content, category


async def _decide(
    owner: UUID, run_id: str | None, facts: Sequence[_Fact], extraction_revision: int
) -> dict[_Fact, bool | None]:
    """Ask about each distinct fact, together; nothing once consent was withdrawn."""
    async with get_db_context() as db:
        revision = await snapshot_extraction_consent(
            db, owner, ExtractionKind.MEMORY, expected_revision=extraction_revision
        )
    if revision is None:
        # The late write fence refuses this lease too: no paid work starts for it.
        return {}
    run = run_id or f"jev_memory_pin_{uuid4().hex}"
    read = await asyncio.gather(
        *(_judge(owner, run, content, category) for content, category in facts)
    )
    return dict(zip(facts, read, strict=True))


async def judge_lifetimes(
    owner: UUID,
    run_id: str | None,
    actions: Sequence[ExtractedMemory],
    *,
    passing: Mapping[str, str],
    extraction_revision: int,
) -> list[bool | None]:
    """Read how long each fact an extraction is about to write lasts.

    The calls run together, bounded by what one extraction writes, and none is started
    once the person withdrew their consent.

    Args:
        owner: The account the memories belong to.
        run_id: The turn's run, or None for a run named here.
        actions: What the extraction proposed.
        passing: The passing memories it was offered (:func:`passing_facts`).
        extraction_revision: The consent revision this extraction runs under.

    Returns:
        One reading per action, in their order: True lasting, False passing, None when
        the action decides no lifetime or nobody said.
    """
    facts = [_fact_of(action, passing) for action in actions]
    distinct = sorted({fact for fact in facts if fact is not None})
    decided = await _decide(owner, run_id, distinct, extraction_revision) if distinct else {}
    readings: list[bool | None] = []
    for action, fact in zip(actions, facts, strict=True):
        judged = decided.get(fact) if fact else None
        stated = stated_lasting(action.lifetime) if fact else None
        readings.append(stated if judged is None else judged)
    return readings
