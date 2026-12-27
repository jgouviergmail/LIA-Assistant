"""A search's passages reranked by the decision provider — observed first, applied once decided.

Plan 2026-12-18, lot 3 (ADR-325 and ADR-242 amendments 2026-12-21). The spaces order the
passages they admit by embedding similarity and a small lexical bonus. Measured on
2026-12-18 (bench of 37,852 passages, held-out half, jev-1.16.0; analysis §5): asking, in
ONE request, whether each candidate contains the answer (``answers``) and serves it
(``useful``), then ordering by the sum, moves the right passage first from 48.0 % to
69.6 % of the questions, and into the five from 70.4 % to 84.8 % when the ten best lexical
passages join the fifteen nearest; a ``useful`` floor keeps an off-topic message from
receiving five passages.

Two usages carry it, each with its own switch (owner decision 2026-12-18, option B):

- ``passage_rerank_observation`` asks in the background, on a run of its own, and serves
  the shipped order without waiting; each answer is compared with the shipped five
  (``jev_fallback_agreement``), and its screen counts towards « OK » (a provisional
  observation, retired once the owner decides);
- ``passage_rerank`` asks inline, on the turn's run, and serves JEV's order. Of the
  context a message is given unasked, the floor leaves a passage out — the one case where
  a JEV verdict removes a result, the owner's decision. A search asked for loses none of
  the passages it admitted: a mistake of the floor has no second chance there (owner
  decision 2026-12-23; measured that day in production, 2 of the 17 searches the turns
  asked for served none).

What ONE request asks (plan 2026-12-24, lot 1; ADR-325 and ADR-242 amendments
2026-12-24). A candidate comes by one of three roads, which it declares
(``CandidateRoad``): the semantic search admitted it, the lexical road alone found it, or
it is one of the nearest passages of the first documents the search admitted. The request
gives its places in a fixed order — the nearest admitted passages and the lexical
candidates beside them (the shape measured on 2026-12-18), then the document candidates,
then the rest of the admitted pool — to as many distinct texts as it holds: a bounded
number, within the two contexts the provider documents. What does not fit leaves from the
end: first what a larger search adds to the shape of a search of five. Measured on the 323
held-out questions with an answer (2026-12-24, jev-1.16.0, each asked before and after):
the right passage is among the ten a search serves for 301 against 287, none lost, and
among the five for 291 against 282.

A passage's fate at the floor follows what admitted it. The semantic gate admitted an
ADMITTED passage: a search asked for never loses it. No gate admitted a lexical or a
document candidate: the floor is its only door, asked for or not.

Whatever fails — a timeout, a refused spend, an incomplete answer — the shipped order is
served, and the cause is counted. A cancellation is never swallowed. The system spaces
(the FAQ) are never reranked: the caller does not ask.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from time import perf_counter
from typing import Final
from uuid import UUID, uuid4

import structlog
from pydantic import JsonValue

from src.core.constants import (
    JEV_PASSAGE_RERANK_MAX_PASSAGES,
    JEV_PASSAGE_RERANK_NEAREST,
    RAG_DOCUMENT_CANDIDATES,
    RAG_LEXICAL_CANDIDATES,
)
from src.core.context import current_tracker
from src.core.exceptions import UsageLimitExceededError
from src.core.prompt_store import read_prompt_file
from src.domains.llm_config.jev_fallback_agreement import UnappliedAnswer, compare_with_fallback
from src.domains.llm_config.jev_gates import gate_passes
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_settings import JevSnapshot, load_jev_snapshot
from src.domains.llm_config.jev_statistics_sink import count_jev_outcome
from src.infrastructure.async_utils import safe_fire_and_forget
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.jev_debug_models import JevAction
from src.infrastructure.llm.jev_debug_store import record_action
from src.infrastructure.llm.jev_items import FITTING_SHARE
from src.infrastructure.llm.jev_runtime import choose_many_with_jev
from src.infrastructure.llm.typesafe_client import NoulQuestion, fits_both_contexts, json_tokens
from src.infrastructure.observability.metrics_jev import jev_decision_duration_seconds

logger = structlog.get_logger(__name__)

APPLICATION: Final = JevUsage.PASSAGE_RERANK
OBSERVATION: Final = JevUsage.PASSAGE_RERANK_OBSERVATION
#: The gate a passage's ``useful`` probability is read through.
GATE: Final = "useful"
#: A passage's key in the state (``passages.p01``) and in its two questions.
_KEY: Final = "p{number:02d}"


class CandidateRoad(StrEnum):
    """The road a passage reached the reranking by, declared in the shipped order.

    An admitted passage stands before a lexical candidate, which stands before a document
    candidate: the order a tie in JEV's judgement falls back on.
    """

    #: The semantic search admitted it: a passage of the shipped order.
    ADMITTED = "admitted"
    #: One of the lexical best of the scope that the semantic search did not admit.
    LEXICAL = "lexical"
    #: One of the nearest passages of the first documents the search admitted.
    DOCUMENT = "document"


#: Each road's turn in the shipped order: complete by construction.
_ROAD_TURN: Final = {road: turn for turn, road in enumerate(CandidateRoad)}


@dataclass(frozen=True, slots=True)
class RerankCandidate:
    """One passage offered to the reranking.

    Attributes:
        chunk_id: The passage.
        text: Its words, as the search read them.
        rank: Its place on its road, from one: in the shipped order for an admitted
            passage, among the lexical best for a lexical candidate, among its documents'
            nearest for a document candidate.
        road: The road it came by, which the caller declares: nothing here infers it.
    """

    chunk_id: UUID
    text: str
    rank: int
    road: CandidateRoad

    @property
    def admitted(self) -> bool:
        """Whether the semantic search admitted it: what a search asked for never loses."""
        return self.road is CandidateRoad.ADMITTED


def _shipped_place(candidate: RerankCandidate) -> tuple[int, int]:
    """Where a candidate stands in the shipped order: its road's turn, then its rank."""
    return _ROAD_TURN[candidate.road], candidate.rank


@dataclass(frozen=True, slots=True)
class RerankRequest:
    """ONE request for a search's candidates: what it asks, whom each answer is read for.

    Built once a search (``rerank_request``); the state, the questions and the reading all
    come from it, so an answer is never read onto another passage than the one asked.

    Attributes:
        question: The person's question, as the search read it.
        asked: The distinct texts given a place, by key (``p01``…) in the order of the
            places, each with the passages holding it, the best placed first.
        unread: The candidates whose text has no place, in the shipped order: nobody
            judges them.
    """

    question: str
    asked: tuple[tuple[str, tuple[RerankCandidate, ...]], ...]
    unread: tuple[RerankCandidate, ...]

    @property
    def offered(self) -> int:
        """How many passages the search offered, read or not."""
        return sum(len(holders) for _key, holders in self.asked) + len(self.unread)


@dataclass(frozen=True, slots=True)
class RerankReading:
    """What an answer orders.

    Attributes:
        order: The passages to serve, best first: the ones Jev read, in its order, then — of
            a search asked for alone — the admitted ones it had no room to read, in the
            shipped order.
        floored: The passages the floor leaves out, in the shipped order: any passage of a
            context added unasked, the candidates no gate admitted alone of a search asked
            for.
    """

    order: tuple[UUID, ...]
    floored: tuple[UUID, ...]


def _one_road_each(candidates: Sequence[RerankCandidate]) -> list[RerankCandidate]:
    """Each passage once, by the best road that found it.

    A passage two roads found is asked once, and keeps what the better road gives it: an
    admitted passage stays admitted whatever else also found it.
    """
    best: dict[UUID, RerankCandidate] = {}
    for candidate in candidates:
        held = best.get(candidate.chunk_id)
        if held is None or _shipped_place(candidate) < _shipped_place(held):
            best[candidate.chunk_id] = candidate
    return list(best.values())


def _places(candidates: Sequence[RerankCandidate]) -> list[RerankCandidate]:
    """The candidates in the order ONE request gives them a place.

    The nearest admitted passages and the lexical candidates beside them come first: the
    shape measured on 2026-12-18, which nothing that follows can take a place from. Then
    the document candidates, then the rest of the admitted pool. The two agree while one
    request holds every text; where it does not (a dense script: about 35 passages of
    1,000 Japanese characters), this order kept the right passage among the texts asked
    for 533 of 589 bench questions at forty texts, against 525 with the pool before the
    documents (2026-12-24), and over the whole set it was behind at no size.

    The candidates no gate admitted keep to their room however many a caller hands over,
    so they never starve the pool.
    """
    by_road: dict[CandidateRoad, list[RerankCandidate]] = {road: [] for road in CandidateRoad}
    for candidate in sorted(candidates, key=lambda candidate: candidate.rank):
        by_road[candidate.road].append(candidate)
    admitted = by_road[CandidateRoad.ADMITTED]
    return [
        *admitted[:JEV_PASSAGE_RERANK_NEAREST],
        *by_road[CandidateRoad.LEXICAL][:RAG_LEXICAL_CANDIDATES],
        *by_road[CandidateRoad.DOCUMENT][:RAG_DOCUMENT_CANDIDATES],
        *admitted[JEV_PASSAGE_RERANK_NEAREST:],
    ]


@lru_cache(maxsize=JEV_PASSAGE_RERANK_MAX_PASSAGES)
def _passage_questions(key: str) -> tuple[NoulQuestion, NoulQuestion]:
    """The two conditions asked of the passage held under ``key``: answers, useful.

    Frozen, and the same for every search of a process: a prompt file never changes
    under one.
    """
    # Read by path from the one prompt store (``core.prompt_store``, as the meetings domain
    # does): importing the agents package would close a runtime cycle, agents reading the
    # spaces (F009 ratchet).
    answers = NoulQuestion.model_validate_json(read_prompt_file("jev_passage_answers_question"))
    useful = NoulQuestion.model_validate_json(read_prompt_file("jev_passage_useful_question"))
    return answers.filled(passage_key=key), useful.filled(passage_key=key)


@lru_cache(maxsize=JEV_PASSAGE_RERANK_MAX_PASSAGES)
def _question_tokens(key: str) -> tuple[int, int]:
    """The local tokens of a key's two questions."""
    answers, useful = _passage_questions(key)
    return json_tokens(answers.model_dump()), json_tokens(useful.model_dump())


@dataclass(slots=True)
class _Room:
    """How much of ONE request is taken, against its number of texts and both contexts.

    Counted part by part with the transport's own counter and predicate, under the margin
    every consumer sizing its own request keeps (``jev_items.FITTING_SHARE``): the encoder
    then refuses nothing this let in.
    """

    state: int
    questions: int = 0
    largest: int = 0
    texts: int = 0

    def take(self, text: str) -> bool:
        """Give the next place to ``text`` if the request still holds it."""
        number = self.texts + 1
        if number > JEV_PASSAGE_RERANK_MAX_PASSAGES:
            return False
        key = _KEY.format(number=number)
        asked = _question_tokens(key)
        state = self.state + json_tokens({key: text})
        questions = self.questions + sum(asked)
        largest = max(self.largest, *asked)
        if not fits_both_contexts(
            state=state,
            questions=questions,
            largest=largest,
            count=2 * number,
            share=FITTING_SHARE,
        ):
            return False
        self.state, self.questions, self.largest, self.texts = state, questions, largest, number
        return True


def rerank_request(question: str, candidates: Sequence[RerankCandidate]) -> RerankRequest:
    """What ONE request asks of a search's candidates.

    A space holds exact duplicates (1,735 of 45,308 passages in production on 2026-12-18):
    a text is asked once and its answer read for each of its passages. The places go to the
    distinct texts in the order of ``_places``, while one request holds them; a text that
    does not fit leaves its place to the next that does. Passages being cut to one size,
    what leaves is the end of that order: the admitted passages past the nearest, from the
    last, then the document candidates. A candidate given no place is never read: what
    becomes of it is the reader's to say (``read_rerank``).

    Counting is the cost here (one tokenization a text; measured 2026-12-24 on the
    workstation: 7 ms for fifty passages as the spaces cut them, 16 ms in Japanese): the
    callers build the request off the event loop.

    Args:
        question: The person's question, as the search read it.
        candidates: The passages offered, each declaring its road.

    Returns:
        The request: the texts asked, by key, and the candidates nobody will judge.
    """
    offered = _one_road_each(candidates)
    room = _Room(state=json_tokens({"question": question, "passages": {}}))
    by_text: dict[str, list[RerankCandidate]] = {}
    for candidate in _places(offered):
        holders = by_text.get(candidate.text)
        if holders is not None:
            holders.append(candidate)
        elif room.take(candidate.text):
            by_text[candidate.text] = [candidate]
    asked = tuple(
        (_KEY.format(number=number), tuple(sorted(holders, key=_shipped_place)))
        for number, holders in enumerate(by_text.values(), start=1)
    )
    placed = {candidate.chunk_id for _key, holders in asked for candidate in holders}
    unread = [candidate for candidate in offered if candidate.chunk_id not in placed]
    return RerankRequest(
        question=question, asked=asked, unread=tuple(sorted(unread, key=_shipped_place))
    )


def rerank_state(request: RerankRequest) -> dict[str, JsonValue]:
    """What the decision provider is shown: the question, and each distinct passage by key.

    Args:
        request: The search's request.

    Returns:
        The state the questions name (``question``, ``passages.p01``…).
    """
    passages: dict[str, JsonValue] = {key: holders[0].text for key, holders in request.asked}
    return {"question": request.question, "passages": passages}


def rerank_questions(count: int) -> dict[str, NoulQuestion]:
    """The two conditions asked of each of ``count`` passages, in one request.

    Args:
        count: How many passages the state holds.

    Returns:
        ``answers_p01``, ``useful_p01``…, the wording measured on 2026-12-18.
    """
    questions: dict[str, NoulQuestion] = {}
    for number in range(1, count + 1):
        key = _KEY.format(number=number)
        questions[f"answers_{key}"], questions[f"useful_{key}"] = _passage_questions(key)
    return questions


@dataclass(frozen=True, slots=True)
class _Judged:
    """One distinct text's answers: its passages, its two probabilities, the floor's verdict."""

    holders: tuple[RerankCandidate, ...]
    total: float
    useful: float
    kept: bool


def _judged(
    attempt: DecisionAttempt, request: RerankRequest, usage: JevUsage
) -> list[_Judged] | None:
    """Every asked text's answers, or None unless the attempt succeeded with every answer."""
    if attempt.outcome != "success":
        return None
    judged: list[_Judged] = []
    for key, holders in request.asked:
        answers = attempt.nouls.get(f"answers_{key}")
        useful = attempt.nouls.get(f"useful_{key}")
        if answers is None or useful is None:
            return None
        kept = gate_passes(attempt.thresholds, usage, GATE, useful.noul)
        judged.append(_Judged(holders, answers.noul + useful.noul, useful.noul, kept))
    return judged


def _unread_admitted(request: RerankRequest) -> list[UUID]:
    """The admitted passages the request had no room to ask about, in the shipped order.

    Nobody judged them. They are still what the search admitted: a search asked for serves
    them after the ones read, so the reranking never makes it serve fewer passages than it
    was asked for, whatever that number.
    """
    return [candidate.chunk_id for candidate in request.unread if candidate.admitted]


def read_rerank(
    attempt: DecisionAttempt,
    request: RerankRequest | None,
    usage: JevUsage,
    *,
    unasked: bool,
) -> RerankReading | None:
    """What an answer orders, at the thresholds the operation froze.

    Passages are ordered by ``answers + useful``, highest first, then by their place in
    the shipped order. A passage whose ``useful`` does not reach the floor is left out of
    a context added unasked. A search asked for keeps every passage it admitted, whatever
    its ``useful``; a candidate no semantic gate admitted — lexical, or of a document —
    still enters by the floor alone (ADR-242 amendments 2026-12-21 (b) and 2026-12-24).

    An admitted passage the request had no room to ask about follows the ones read, in the
    shipped order, in a search asked for: it serves as many passages as it was asked for,
    whatever that number. It is left out of a context added unasked, where a passage earns
    its place; a candidate no gate admitted and nobody read is served by neither.

    Args:
        attempt: The decision provider's attempt.
        request: The request the attempt answers; None when none was sent.
        usage: The usage whose gate reads the floor.
        unasked: Whether the passages are added to a message that asked for nothing,
            rather than searched because a turn or a person asked.

    Returns:
        The reading, or None unless the attempt succeeded with every answer.
    """
    if request is None:
        return None
    judged = _judged(attempt, request, usage)
    if judged is None:
        return None
    return RerankReading(
        order=tuple(_served(judged, request, unasked=unasked)),
        floored=tuple(_left_out(judged, unasked=unasked)),
    )


def _stays(entry: _Judged, holder: RerankCandidate, *, unasked: bool) -> bool:
    """Whether a reading serves this holder of a text Jev read.

    The floor keeps it; or the search was asked for and admitted it. A candidate no
    semantic gate admitted has the floor alone.
    """
    return entry.kept or (not unasked and holder.admitted)


def _served(judged: Sequence[_Judged], request: RerankRequest, *, unasked: bool) -> list[UUID]:
    """The passages to serve, best first: Jev's order, then what a search asked for keeps."""
    ranked = sorted(judged, key=lambda entry: (-entry.total, _shipped_place(entry.holders[0])))
    order = [
        holder.chunk_id
        for entry in ranked
        for holder in entry.holders
        if _stays(entry, holder, unasked=unasked)
    ]
    if not unasked:
        order += _unread_admitted(request)
    return order


def _left_out(judged: Sequence[_Judged], *, unasked: bool) -> list[UUID]:
    """The passages Jev read that the floor leaves out, in the shipped order."""
    left = [
        holder
        for entry in judged
        for holder in entry.holders
        if not _stays(entry, holder, unasked=unasked)
    ]
    return [holder.chunk_id for holder in sorted(left, key=_shipped_place)]


@dataclass(frozen=True, slots=True)
class RerankPlan:
    """The two usages' snapshots for one search, read before any candidate is.

    Attributes:
        application: The applying usage's snapshot.
        observation: The observing usage's snapshot.
    """

    application: JevSnapshot
    observation: JevSnapshot

    @property
    def wanted(self) -> bool:
        """Whether either usage asks: only then are the candidates beside the pool read."""
        return self.application.requested or self.observation.requested


async def rerank_plan() -> RerankPlan:
    """Both usages' switches and thresholds as they stand for this search."""
    return RerankPlan(await load_jev_snapshot(APPLICATION), await load_jev_snapshot(OBSERVATION))


async def rerank_or_observe(
    plan: RerankPlan,
    *,
    user_id: UUID,
    run_id: str | None,
    question: str,
    candidates: Sequence[RerankCandidate],
    shipped: Sequence[UUID],
    limit: int,
    unasked: bool,
) -> Sequence[UUID]:
    """The order to serve: JEV's when the application answers, the shipped one otherwise.

    The application wins when both usages are on (one request); the observation is asked
    in the background and never delays the search. Never raises; a cancellation passes.

    Args:
        plan: The usages' snapshots (``rerank_plan``).
        user_id: The person searching (whose usage is accounted).
        run_id: The turn's run, which the application's spend joins. A caller naming none
            (a search a tool asks for) joins the accounting it runs in; out of any, the
            application files on a run of its own.
        question: The person's question.
        candidates: The passages offered, each declaring its road.
        shipped: The shipped order, best first.
        limit: How many passages a search serves (what the observation compares).
        unasked: Whether the passages are added to a message that asked for nothing: the
            caller's to say, since only it knows whether anyone asked for this search
            (``read_rerank`` says what follows from it).

    Returns:
        The passages to serve, best first — passages, not texts: each holder of a served
        text on its own. A candidate past the texts the request could ask about is among
        them only when the search was asked for and admitted it: after the ones Jev read.
    """
    if not candidates:
        return shipped
    if plan.application.requested:
        return await _apply(
            plan.application, user_id, run_id, question, candidates, shipped, limit, unasked=unasked
        )
    if plan.observation.requested:
        observation = _observe(
            plan.observation, user_id, question, candidates, shipped, limit, unasked=unasked
        )
        safe_fire_and_forget(
            observation, name="passage_rerank_observation", independent_of_graph=True
        )
    return shipped


async def _ask(
    usage: JevUsage,
    snapshot: JevSnapshot,
    user_id: UUID,
    run_id: str,
    question: str,
    candidates: Sequence[RerankCandidate],
) -> tuple[DecisionAttempt, RerankRequest | None]:
    """One request for the candidates it holds; a refused spend or a failure is an attempt
    that failed, and no request is then read."""
    try:
        # Counting a request's tokens is CPU work: off the loop, the search's turn waits
        # alone (measured 2026-12-24; ``rerank_request``).
        request = await asyncio.to_thread(rerank_request, question, candidates)
        if not request.asked:
            # Not one text fits beside the question: nothing to send, as a request the
            # transport would refuse for its size.
            return DecisionAttempt(outcome="unavailable"), None
        attempt = await choose_many_with_jev(
            usage=usage,
            user_id=user_id,
            run_id=run_id,
            state=rerank_state(request),
            questions=rerank_questions(len(request.asked)),
            snapshot=snapshot,
        )
        return attempt, request
    except UsageLimitExceededError:
        return DecisionAttempt(outcome="skipped"), None
    except Exception as error:  # the shipped order serves whatever the provider did
        logger.info("rag_rerank_unavailable", usage=usage.value, error_type=type(error).__name__)
        return DecisionAttempt(outcome="unavailable"), None


def _outcome(attempt: DecisionAttempt, reading: RerankReading | None, concluded: str) -> str:
    """The bounded outcome code of one request: the concluded word, or why not."""
    if reading is not None:
        return concluded
    return "unread" if attempt.outcome == "success" else attempt.outcome


async def _file(
    usage: JevUsage,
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
        count_jev_outcome(usage, outcome)
        jev_decision_duration_seconds.labels(usage=usage, outcome=outcome).observe(
            perf_counter() - started
        )
    except Exception as error:
        logger.warning(
            "rag_rerank_record_failed", usage=usage.value, error_type=type(error).__name__
        )


def _accounting_run(run_id: str | None, user_id: UUID) -> str:
    """The run an applied reranking files under.

    The caller's when it names one. A search asked through a tool names none: it then
    files under the accounting it runs in, when that accounting is the searching person's
    own — exactly what the decision door joins (same run, same account), so no second
    accounting opens on someone else's run. Out of any, a run of its own. Measured
    2026-12-23 in production: 17 of 22 applied decisions were filed apart from their turn.
    """
    if run_id:
        return run_id
    tracker = current_tracker.get()
    if tracker is not None and tracker.user_id == user_id:
        return tracker.run_id
    return f"passage_rerank_{uuid4()}"


def _log_completed(
    mode: str,
    request: RerankRequest,
    shipped: Sequence[UUID],
    reading: RerankReading,
    limit: int,
    *,
    unasked: bool,
) -> None:
    """The decision report's material, in counts only (never a word of a passage).

    ``unasked`` says which rule read the answer: asked for, ``floored`` counts the
    candidates no gate admitted that the floor did not let in, and never an admitted
    passage, which a reader must not take for a search whose every passage JEV found
    useful. ``no_room`` counts the candidates nobody judged, the request being full.
    ``lexical_kept`` is what the order holds within the limit; what the search returns
    once its text budget has cut is said on its own line (``rag_retrieval_complete``).
    """
    served = set(reading.order[:limit])
    lexical = {
        holder.chunk_id
        for _key, holders in request.asked
        for holder in holders
        if holder.road is CandidateRoad.LEXICAL
    }
    logger.info(
        "rag_rerank_completed",
        mode=mode,
        unasked=unasked,
        candidates=request.offered,
        no_room=len(request.unread),
        floored=len(reading.floored),
        first_changed=reading.order[:1] != tuple(shipped[:1]),
        lexical_kept=len(lexical & served),
    )


async def _apply(
    snapshot: JevSnapshot,
    user_id: UUID,
    run_id: str | None,
    question: str,
    candidates: Sequence[RerankCandidate],
    shipped: Sequence[UUID],
    limit: int,
    *,
    unasked: bool,
) -> Sequence[UUID]:
    """Ask inline on the turn's run and serve JEV's order, the shipped one on any failure."""
    started = perf_counter()
    attempt, request = await _ask(
        APPLICATION,
        snapshot,
        user_id,
        _accounting_run(run_id, user_id),
        question,
        candidates,
    )
    reading = read_rerank(attempt, request, APPLICATION, unasked=unasked)
    outcome = _outcome(attempt, reading, "reranked")
    await _file(
        APPLICATION,
        user_id,
        attempt,
        outcome,
        action="selected" if reading is not None else "fallback",
        target="rag_order_reranked" if reading is not None else "rag_order_unchanged",
        started=started,
    )
    if reading is None or request is None:
        return shipped
    _log_completed("applied", request, shipped, reading, limit, unasked=unasked)
    return list(reading.order)


async def _observe(
    snapshot: JevSnapshot,
    user_id: UUID,
    question: str,
    candidates: Sequence[RerankCandidate],
    shipped: Sequence[UUID],
    limit: int,
    *,
    unasked: bool,
) -> None:
    """Ask on a run of its own, compare every answer with the shipped five; never raises.

    What is compared is what the application would have served for THIS search, so under
    the same rule: ``unasked`` as the search declared it.
    """
    started = perf_counter()
    # The observation outlives the search that started it: it owns its accounting.
    token = current_tracker.set(None)
    try:
        attempt, request = await _ask(
            OBSERVATION,
            snapshot,
            user_id,
            f"passage_rerank_observation_{uuid4()}",
            question,
            candidates,
        )
        reading = read_rerank(attempt, request, OBSERVATION, unasked=unasked)
        outcome = _outcome(attempt, reading, "observed")
        await _file(
            OBSERVATION,
            user_id,
            attempt,
            outcome,
            action="observed",
            target="rag_order_unchanged",
            started=started,
        )
        if reading is None or request is None:
            return
        judged = _judged(attempt, request, OBSERVATION)
        if judged is None:
            return
        _log_completed("observed", request, shipped, reading, limit, unasked=unasked)
        kept, served = set(reading.order[:limit]), set(shipped[:limit])
        for entry in judged:
            for holder in entry.holders:
                # The compared term: whether the passage is among the five served.
                compare_with_fallback(
                    UnappliedAnswer(OBSERVATION, "useful", entry.useful, holder.chunk_id in kept),
                    holder.chunk_id in served,
                )
    except Exception as error:  # an observation never reaches the search
        logger.info("rag_rerank_unobserved", error_type=type(error).__name__)
    finally:
        current_tracker.reset(token)
