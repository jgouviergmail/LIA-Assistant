"""Which of a person's facts a turn's answer should have in mind, judged by JEV.

Plan 2026-12-22 (ADR-313, ADR-325 and ADR-415 amendments). The similarity search serves a
turn the facts close to the message; measured on real turns on 2026-12-22, it reaches a
fact the message needs for 19 to 31 % of the messages that need one. One request to the
decision provider reads the message and the person's facts nearest to it, one condition
per fact; the facts it keeps are ADDED to what the search serves.

The owner's rules (2026-12-22):

- the judge adds and never removes: what the search serves stays served;
- it reads every fact of the account it is given, the painful ones like the others — the
  profile's rendering is what handles a painful memory at the answer, never the selection;
- a fact it adds was recalled (ADR-415): its count of days starts again;
- missing a needed fact is the grave error, an unrelated fact served the lesser one: the
  gate's level was set in that order (``jev_gates``).

One usage carries it, with its own switch, off as shipped (owner decision 2026-12-23: an
application to switch on, no observing twin). The request holds every fact read, the ones
the search serves too — the request the qualification measured. Whatever fails — a
timeout, a refused spend, an incomplete answer, an unexpected error — the turn gets
today's profile.

A turn builds its profile up to three times (router-entry prefetch, ReAct setup, the
response's completion): the switch is read once and the judge asked once, both kept on
the turn's carrier (``agents/context/memory_judgement``). Builds reaching the judge
together wait for one request; a later build reads the kept answer; a judgement that
failed is not asked again, so a provider that is down costs its timeout once a turn.
Out of a turn, each call asks.

The request lives in the task of the build that asks, never in a task of its own: a
turn that is cancelled cancels it, and the decision door then settles what was billed
before the turn closes its books. A request left running past its turn would file its
spend on a tracker nobody writes any more.

No session is held while the provider answers (ADR-304): the candidates are read
through the memory door (``memories.search.nearest_facts``), in a short session of its
own, closed before the request leaves. Logs carry counts and codes, never a word of a
message or of a memory (ADR-317). What the judge did is also counted durably, a day at a
time (the usage's tallies, ``jev_registry``): the analysis made after the fact reads it
on the administration screen, long after the logs are gone. Counted once a turn, by the
build that asked, on what that build's profile really gained.

Known and stated (qualification record,
``docs/superpowers/qualification/jev-memory-selection-2026-12/README.md``): the judge reads
each fact alone, so a message about a namesake of someone the memory knows keeps that
person's facts.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from time import perf_counter
from typing import Final
from uuid import UUID, uuid4

import structlog
from pydantic import JsonValue

from src.core.config import settings
from src.core.constants import (
    JEV_MEMORY_SELECTION_FACT_MAX_CHARS,
    JEV_MEMORY_SELECTION_MESSAGE_MAX_CHARS,
)
from src.domains.agents.context.memory_judgement import JudgedFact, TurnMemoryJudgement
from src.domains.agents.context.runtime_context import runtime_context_if_running
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.llm_config.jev_gates import gate_passes
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_settings import JevSnapshot, load_jev_snapshot
from src.domains.llm_config.jev_statistics_sink import count_jev_outcome, count_jev_tally
from src.domains.memories.emotional_state import EmotionalState, compute_emotional_state
from src.domains.memories.models import Memory
from src.domains.memories.protection import is_directive
from src.domains.memories.search import nearest_facts
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.jev_debug_models import JevAction
from src.infrastructure.llm.jev_debug_store import record_action
from src.infrastructure.llm.jev_items import (
    JudgedItem,
    ask_items,
    fitting_items,
    items_questions,
    items_state,
    read_items,
)
from src.infrastructure.llm.typesafe_client import NoulQuestion
from src.infrastructure.observability.metrics_jev import jev_decision_duration_seconds
from src.infrastructure.proactive.tracking import ambient_run_id

logger = structlog.get_logger(__name__)

USAGE: Final = JevUsage.MEMORY_SELECTION
#: The gate a fact's probability is read through.
GATE: Final = "in_mind"
#: The state members the question names (``message``, ``memories.m01``…).
_MESSAGE: Final = "message"
_MEMORIES: Final = "memories"
#: The outcome an operation whose answer was read is filed under.
_JUDGED: Final = "judged"
#: What the debug trace says a judgement led to.
_COMPLETED: Final = "memory_profile_completed"
_UNCHANGED: Final = "memory_profile_unchanged"
#: What a run opened for a request alone is named after.
_RUN: Final = "memory_selection"
#: The usage off: what a turn falls back to when its switch cannot be read.
_NOT_ASKED: Final = JevSnapshot(requested=False, readiness="unavailable")
#: What the judge did, counted a day at a time (``jev_registry``: the usage's tallies).
ADDED_FACTS: Final = "added_facts"
PASSING_FACTS_RECALLED: Final = "passing_facts_recalled"
SAFETY_ALERTS: Final = "safety_alerts"


@dataclass(frozen=True, slots=True)
class SelectionReading:
    """What an answer says of the facts asked.

    Attributes:
        kept: The facts at the gate's level or above, most probable first, by ``ref``.
        probabilities: Every fact asked, ``ref`` → probability.
    """

    kept: tuple[str, ...]
    probabilities: Mapping[str, float]


@dataclass(frozen=True, slots=True)
class _Asked:
    """What one request read, in counts: what the turn's log line says of the judge.

    Attributes:
        read: The facts the request asked about.
        kept: The facts the judge kept.
        served_not_kept: The facts asked that the profile serves and the judge did not
            keep (they stay served: the judge never removes).
        at_cap: Whether the account holds at least as many facts as one request reads.
        left_out: The facts read that the request had no room for.
    """

    read: int
    kept: int
    served_not_kept: int
    at_cap: bool
    left_out: int


def in_mind_question() -> NoulQuestion:
    """The one condition asked of each fact, as its prompt file declares it.

    Returns:
        The question, its ``{memory_key}`` still to fill.
    """
    return NoulQuestion.model_validate_json(
        load_prompt("jev_memory_in_mind_question", version="v1")
    )


def _question_maker() -> Callable[[str], NoulQuestion]:
    """The question about the fact held under a key, from one reading of its file."""
    question = in_mind_question()
    return lambda key: question.filled(memory_key=key)


def _subject(message: str) -> str:
    """The message as the judge reads it: cut at the measured length."""
    return message[:JEV_MEMORY_SELECTION_MESSAGE_MAX_CHARS]


def fact_items(facts: Sequence[Memory]) -> list[JudgedItem]:
    """The facts as the judge is offered them, in their order.

    Args:
        facts: The person's facts, the ones to keep first.

    Returns:
        One item a fact holding words: its id as ``ref``, its words cut at the measured
        length as ``text``.
    """
    return [
        JudgedItem(ref=str(fact.id), text=fact.content[:JEV_MEMORY_SELECTION_FACT_MAX_CHARS])
        for fact in facts
        if fact.content and fact.content.strip()
    ]


def selection_state(message: str, items: Sequence[JudgedItem]) -> dict[str, JsonValue]:
    """What the decision provider is shown: the message, and each fact by key.

    Args:
        message: The person's message, cut at the measured length.
        items: The facts offered (``fact_items``).

    Returns:
        The state the question names (``message``, ``memories.m01``…).
    """
    return items_state(_subject(message), items, subject_key=_MESSAGE, holder_key=_MEMORIES)


def read_selection(
    attempt: DecisionAttempt, items: Sequence[JudgedItem]
) -> SelectionReading | None:
    """What an answer keeps, at the thresholds the operation froze.

    Args:
        attempt: The decision provider's attempt.
        items: The facts asked, as the state was built from them.

    Returns:
        The reading, or None unless the attempt succeeded with every answer.
    """
    probabilities = read_items(attempt, items)
    if probabilities is None:
        return None
    kept = [
        ref
        for ref, probability in probabilities.items()
        if gate_passes(attempt.thresholds, USAGE, GATE, probability)
    ]
    # A stable sort: equal probabilities keep the order the facts came in (nearest first).
    kept.sort(key=lambda ref: -probabilities[ref])
    return SelectionReading(tuple(kept), probabilities)


# =============================================================================
# One turn: its switch, its one request
# =============================================================================


def _turn_judgement() -> TurnMemoryJudgement:
    """The running turn's holder; a fresh one out of a turn, where each call asks."""
    context = runtime_context_if_running()
    return context.memory_judgement if context is not None else TurnMemoryJudgement()


async def turn_snapshot() -> JevSnapshot:
    """The usage's switch and thresholds, as the turn first read them.

    One short read of the database a turn, kept on the turn's carrier: a switch moved
    meanwhile reaches the next turn. Never raises: a read that cannot be made leaves the
    usage off.

    Returns:
        The snapshot every build of the turn decides with.
    """
    try:
        judgement = _turn_judgement()
        if judgement.snapshot is None:
            snapshot = await load_jev_snapshot(USAGE)
            # Another build of the turn may have read meanwhile: the first read stands.
            if judgement.snapshot is None:
                judgement.snapshot = snapshot
        return judgement.snapshot
    except Exception as error:
        logger.warning("memory_selection_switch_unavailable", error_type=type(error).__name__)
        return _NOT_ASKED


def _fitting(message: str, facts: Sequence[tuple[Memory, float]]) -> tuple[list[JudgedItem], int]:
    """The facts one request asks about, and how many holding words it leaves out.

    The transport's own estimate decides how many, from the first (``fitting_items``):
    the farthest facts are the ones left out, and the request is never refused for its size.
    """
    items = fact_items([memory for memory, _similarity in facts])
    count = fitting_items(
        _subject(message), items, _question_maker(), subject_key=_MESSAGE, holder_key=_MEMORIES
    )
    return items[:count], len(items) - count


async def _ask(
    snapshot: JevSnapshot,
    user_id: UUID,
    run_id: str,
    message: str,
    items: Sequence[JudgedItem],
) -> DecisionAttempt:
    """One request for every fact offered."""
    return await ask_items(
        USAGE,
        snapshot,
        user_id=user_id,
        run_id=run_id,
        state=selection_state(message, items),
        questions=items_questions(len(items), _question_maker()),
    )


def _outcome(attempt: DecisionAttempt, reading: SelectionReading | None) -> str:
    """The bounded outcome code of one request: judged, or why not."""
    if reading is not None:
        return _JUDGED
    return "unread" if attempt.outcome == "success" else attempt.outcome


async def _file(
    user_id: UUID,
    attempt: DecisionAttempt,
    outcome: str,
    *,
    action: JevAction,
    target: str,
    started: float,
) -> None:
    """Record the act, count its outcome and its duration; a bookkeeping failure is logged."""
    try:
        await record_action(
            user_id, attempt.diagnostic, action=action, outcome=outcome, target=target
        )
        count_jev_outcome(USAGE, outcome)
        jev_decision_duration_seconds.labels(usage=USAGE, outcome=outcome).observe(
            perf_counter() - started
        )
    except Exception as error:
        logger.warning("memory_selection_record_failed", error_type=type(error).__name__)


def _account_for(
    asked: _Asked, served: Sequence[tuple[Memory, float]], added: Sequence[JudgedFact]
) -> None:
    """Say what one judgement did, in counts only: a log line, and the day's tallies.

    Counted on what the asking build's profile really gained — after the cut to the room
    it had — and weighed as the profile weighs itself: facts alone, a directive among
    what is served apart (``memory_injection``). The log line is a turn's (kept as long
    as logs are); the tallies are what the analysis made after the fact reads. Never a
    word of a memory, and never a raise: the additions stand whatever the count does.
    """
    try:
        # A passing fact only the judge recalls: its fading is put off (ADR-415).
        passing = sum(1 for fact in added if not fact.memory.pinned)
        weighed = [pair for pair in served if not is_directive(pair[0].category)]
        gained = [(fact.memory, fact.similarity) for fact in added]
        # The additions alone bring the profile into the sensitive zone.
        danger = EmotionalState.DANGER
        alert = (
            compute_emotional_state([*weighed, *gained]) is danger
            and compute_emotional_state(weighed) is not danger
        )
        logger.info(
            "memory_selection_completed",
            read=asked.read,
            kept=asked.kept,
            served=len(served),
            # What the profile gained: kept, not served already, within its room.
            additions=len(added),
            served_not_kept=asked.served_not_kept,
            passing_recalled=passing,
            danger_from_additions=alert,
            at_cap=asked.at_cap,
            left_out=asked.left_out,
        )
        count_jev_tally(USAGE, ADDED_FACTS, len(added))
        count_jev_tally(USAGE, PASSING_FACTS_RECALLED, passing)
        count_jev_tally(USAGE, SAFETY_ALERTS, int(alert))
    except Exception as error:
        logger.warning("memory_selection_tally_failed", error_type=type(error).__name__)


async def _judge(
    judgement: TurnMemoryJudgement,
    snapshot: JevSnapshot,
    user_id: UUID,
    message: str,
    embedding: list[float],
    served_ids: Collection[UUID],
) -> _Asked | None:
    """Ask the judge once for the turn and keep what it keeps; never raises.

    Every fact read is asked, the ones the profile serves too: the request is the one
    that was qualified, and its answer does not depend on which build of the turn asked.
    No request leaves when no fact read could be added. A cancellation passes; anything
    else leaves ``kept`` unset, and the turn's profile is today's.

    Returns:
        What the request read, once its answer was read; None when no request left, or
        when its answer concluded nothing.
    """
    started = perf_counter()
    cap = settings.jev_memory_selection_max_facts
    try:
        found = await nearest_facts(user_id, embedding, limit=cap)
        items, left_out = _fitting(message, found)
        if all(UUID(item.ref) in served_ids for item in items):
            # Nothing the judge could add, an empty memory included.
            judgement.kept = ()
            return None
        attempt = await _ask(
            snapshot,
            user_id,
            # The door joins the turn's accounting only under the turn's own run id.
            ambient_run_id() or f"{_RUN}_{uuid4()}",
            message,
            items,
        )
        reading = read_selection(attempt, items)
        await _file(
            user_id,
            attempt,
            _outcome(attempt, reading),
            action="selected" if reading is not None else "fallback",
            target=_COMPLETED if reading is not None else _UNCHANGED,
            started=started,
        )
        if reading is None:
            return None
        by_ref = {str(memory.id): (memory, similarity) for memory, similarity in found}
        judgement.kept = tuple(
            JudgedFact(*by_ref[ref], reading.probabilities[ref]) for ref in reading.kept
        )
        kept = set(reading.kept)
        return _Asked(
            read=len(items),
            kept=len(kept),
            served_not_kept=sum(
                1 for item in items if UUID(item.ref) in served_ids and item.ref not in kept
            ),
            at_cap=len(found) >= cap,
            left_out=left_out,
        )
    except Exception as error:  # the turn's profile is today's
        logger.warning("memory_selection_failed", error_type=type(error).__name__)
        return None
    finally:
        # Whatever its end, a cancellation included: the turn asks no more.
        judgement.asked = True


async def _judged_once(
    judgement: TurnMemoryJudgement,
    snapshot: JevSnapshot,
    user_id: UUID,
    message: str,
    embedding: list[float],
    served_ids: Collection[UUID],
) -> _Asked | None:
    """Have the turn's judge asked once: by this build, or by the one already asking.

    The request runs in the asking build's own task, so that build's cancellation is
    the request's. A build arriving meanwhile waits for it — shielded: its own
    cancellation never reaches the future the other builds wait on.

    Returns:
        What the request read when THIS build asked and an answer was read; None for a
        build that waited or came later, so a turn's judgement is counted once.
    """
    if judgement.asked:
        return None
    if judgement.pending is not None:
        await asyncio.shield(judgement.pending)
        return None
    done: asyncio.Future[None] = asyncio.get_running_loop().create_future()
    judgement.pending = done
    try:
        return await _judge(judgement, snapshot, user_id, message, embedding, served_ids)
    finally:
        judgement.pending = None
        if not done.done():
            done.set_result(None)


async def judged_additions(
    snapshot: JevSnapshot,
    *,
    user_id: UUID,
    message: str,
    embedding: list[float],
    served: Sequence[tuple[Memory, float]],
    room: int,
) -> list[JudgedFact]:
    """The facts the judge adds to what a profile serves.

    Asked once a turn, whatever builds the profile (the module's docstring); each build
    adds what the judge kept that it does not serve itself, the most probable first,
    within the room it has left. The build that asked counts what it gained, once for
    the turn. Never raises: on any failure it adds nothing, and the profile is today's.
    A cancellation passes.

    Args:
        snapshot: The usage's snapshot (``turn_snapshot``).
        user_id: The person whose facts are read and whose usage is accounted.
        message: The person's message.
        embedding: Its vector: the facts nearest to it are the ones read.
        served: What the profile serves already, as ``(fact, score)`` pairs.
        room: How many facts the profile can still take.

    Returns:
        The facts to add, each with its similarity to the message — its score in the
        profile, above zero, so it counts as recalled (ADR-415) — and the judge's
        probability.
    """
    if not snapshot.requested or room <= 0:
        return []
    try:
        judgement = _turn_judgement()
        served_ids = frozenset(memory.id for memory, _score in served)
        asked = await _judged_once(judgement, snapshot, user_id, message, embedding, served_ids)
        fresh = [fact for fact in judgement.kept or () if fact.memory.id not in served_ids]
        if len(fresh) > room:
            logger.info("memory_selection_cut", kept=len(fresh), room=room)
        added = fresh[:room]
        if asked is not None:
            _account_for(asked, served, added)
        return added
    except Exception as error:  # a raise here would empty the profile the search built
        logger.warning("memory_selection_failed", error_type=type(error).__name__)
        return []


async def judged_for_profile(
    *,
    user_id: str,
    message: str,
    embedding: list[float],
    served: Sequence[tuple[Memory, float]],
    limit: int,
) -> list[JudgedFact]:
    """What a turn's profile gains from its judge: the profile builder's one call.

    Reads the turn's switch (once a turn) and adds when the usage is on. Search and
    judge together stay within the search's own maximum: the room left is what the
    profile does not hold yet, the memories of the people the turn designates included.

    Args:
        user_id: The person, as the builder knows them.
        message: The person's message.
        embedding: Its vector.
        served: What the profile serves already, as ``(fact, score)`` pairs.
        limit: The most memories one search serves (``MEMORY_MAX_RESULTS``).

    Returns:
        The facts to add; none while the usage is off.
    """
    snapshot = await turn_snapshot()
    if not snapshot.requested:
        return []
    return await judged_additions(
        snapshot,
        user_id=UUID(user_id),
        message=message,
        embedding=embedding,
        served=served,
        room=limit - len(served),
    )
