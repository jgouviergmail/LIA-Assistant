"""Whether a fact the extraction learns is lasting or passing (ADR-415).

A memory has two lifetimes and its pin says which: pinned it lasts, unpinned it fades
once nothing recalls it. The extraction decides WHAT is worth remembering; this
judgement decides HOW LONG, on the fact itself and never on how often it will serve.

One native decision per distinct fact, asked BEFORE the extraction's write transaction
opens: no session is held across the provider's call (ADR-304). The judgement can only
LOWER a pin, and only on a decided answer:

- a directive is never asked about (``protection.pin_at_birth`` pins it whatever);
- a switched-off usage, an unready slot, a failure, a refused spend or an answer with
  no probability leaves the fact pinned, as every memory was before this judgement.

The usage is ``JevUsage.MEMORY_PIN``; its one gate, ``lasting``, is a probability the
administrator moves from 0 (every fact pinned) to 1 (only a fact judged certain).
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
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
from src.domains.memories.protection import is_directive, pin_at_birth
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


def pin_question() -> NoulQuestion:
    """The one condition asked of a fact: is it lasting.

    Returns:
        The question, as its prompt file declares it.
    """
    return NoulQuestion.model_validate_json(load_prompt("jev_memory_pin_question", version="v1"))


@dataclass(frozen=True)
class BirthPins:
    """What the judgement read of each fact an extraction is about to create.

    Attributes:
        lasting: ``(content, category)`` → True lasting, False passing. A fact absent
            from it was not judged, and is born pinned.
    """

    lasting: Mapping[tuple[str, str], bool] = field(default_factory=dict)

    def pin_of(self, content: str | None, category: str | None) -> bool:
        """The pin of the memory one creation is about to write.

        Args:
            content: The memory's content.
            category: The memory's category.

        Returns:
            False only for a fact the judgement read as passing.
        """
        return pin_at_birth(category, self.lasting.get((content or "", category or "")))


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
        # A refused spend lands here too: the fact keeps the pin it had before this usage.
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
            target="memory_born_unpinned" if lasting is False else "memory_born_pinned",
        )
        count_jev_outcome(USAGE, outcome)
        jev_decision_duration_seconds.labels(usage=USAGE, outcome=outcome).observe(
            perf_counter() - started
        )
    except Exception as exc:
        logger.warning("memory_pin_judgement_record_failed", error_type=type(exc).__name__)
    return lasting


def _facts_to_judge(actions: Sequence[ExtractedMemory]) -> list[tuple[str, str]]:
    """The distinct facts an extraction is about to create, directives left out.

    Only creations are judged: a correction keeps its predecessor's pin and a
    retirement writes none.

    Args:
        actions: What the extraction proposed.

    Returns:
        ``(content, category)`` pairs, each once, in a stable order.
    """
    facts: set[tuple[str, str]] = set()
    for action in actions:
        if action.action != "create" or not action.content or not action.category:
            continue
        if not is_directive(action.category):
            facts.add((action.content, action.category))
    return sorted(facts)


async def judge_births(
    owner: UUID,
    run_id: str | None,
    actions: Sequence[ExtractedMemory],
    *,
    extraction_revision: int,
) -> BirthPins:
    """Judge every fact an extraction is about to create, each distinct fact once.

    The calls run together, bounded by what one extraction creates, and none is
    started once the person withdrew their consent.

    Args:
        owner: The account the memories belong to.
        run_id: The turn's run, or None for a run named here.
        actions: What the extraction proposed.
        extraction_revision: The consent revision this extraction runs under.

    Returns:
        The reading of each judged fact; empty when nothing was, or could be, judged.
    """
    facts = _facts_to_judge(actions)
    if not facts:
        return BirthPins()
    async with get_db_context() as db:
        revision = await snapshot_extraction_consent(
            db, owner, ExtractionKind.MEMORY, expected_revision=extraction_revision
        )
    if revision is None:
        # The late write fence refuses this lease too: no paid work starts for it.
        return BirthPins()
    run = run_id or f"jev_memory_pin_{uuid4().hex}"
    read = await asyncio.gather(
        *(_judge(owner, run, content, category) for content, category in facts)
    )
    return BirthPins(
        {fact: lasting for fact, lasting in zip(facts, read, strict=True) if lasting is not None}
    )
