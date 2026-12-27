"""Reranking a search's passages by JEV: the question, the reading, and the wiring.

Plan 2026-12-18, lot 3. One request holds a search's candidates; two conditions per
passage (``answers``, ``useful``), the wording measured on 2026-12-18. JEV's order sorts
by their sum, then by the shipped order; the ``useful`` floor of the operation's snapshot
leaves an admitted passage out of the context a message is given unasked alone: a search
asked for keeps every passage it admitted (owner decision 2026-12-23). Whatever fails, the
shipped order is served.

Plan 2026-12-24, lot 1. A candidate declares the road it came by — admitted, lexical, or
one of the nearest passages of the first documents admitted. The request gives its places
in a fixed order to the head of them that fits one request; a candidate no semantic gate
admitted enters by the floor alone, asked for or not.
"""

from __future__ import annotations

import asyncio
import random
import threading
from collections.abc import Coroutine, Sequence
from decimal import Decimal
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

import pytest
from pydantic import JsonValue
from structlog.testing import capture_logs

from src.core.constants import (
    JEV_PASSAGE_RERANK_MAX_PASSAGES,
    JEV_PASSAGE_RERANK_NEAREST,
    RAG_DOCUMENT_CANDIDATE_DOCUMENTS,
    RAG_DOCUMENT_CANDIDATES,
    RAG_DOCUMENT_CANDIDATES_PER_DOCUMENT,
    RAG_LEXICAL_CANDIDATES,
)
from src.core.context import current_tracker
from src.core.exceptions_domains import UsageLimitExceededError
from src.domains.chat.service import TrackingContext
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_settings import JevSnapshot
from src.domains.rag_spaces import jev_rerank, rerank_offer, retrieval
from src.domains.rag_spaces.generations import EmbeddingGeneration
from src.domains.rag_spaces.jev_rerank import (
    CandidateRoad,
    RerankCandidate,
    RerankPlan,
    RerankReading,
    RerankRequest,
    read_rerank,
    rerank_or_observe,
    rerank_questions,
    rerank_request,
    rerank_state,
)
from src.domains.rag_spaces.lexical import LexicalScope, LexicalScores
from src.domains.rag_spaces.retrieval import retrieve_rag_context
from src.infrastructure.llm import typesafe_client
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import (
    NoulAnswer,
    TypeSafeError,
    encode_decision_request,
)
from tests.unit.domains.rag_spaces.retrieval_harness import (
    FakeChunk,
    retrieval_settings,
    retrieval_stack,
)

pytestmark = pytest.mark.unit

APPLY = JevUsage.PASSAGE_RERANK
ADMITTED, LEXICAL, DOCUMENT = CandidateRoad.ADMITTED, CandidateRoad.LEXICAL, CandidateRoad.DOCUMENT
MAX = JEV_PASSAGE_RERANK_MAX_PASSAGES
NEAREST = JEV_PASSAGE_RERANK_NEAREST
DOCUMENT_ROOM = RAG_DOCUMENT_CANDIDATES


def _on(road: CandidateRoad, *texts: str) -> list[RerankCandidate]:
    """Candidates of one road, in the order given: their rank is their place on it."""
    return [
        RerankCandidate(chunk_id=uuid4(), text=text, rank=rank, road=road)
        for rank, text in enumerate(texts, start=1)
    ]


def _candidates(*texts: str) -> list[RerankCandidate]:
    """Admitted passages, in the shipped order."""
    return _on(ADMITTED, *texts)


def _numbered(road: CandidateRoad, word: str, count: int) -> list[RerankCandidate]:
    return _on(road, *(f"{word} {number}" for number in range(1, count + 1)))


def _ids(candidates: Sequence[RerankCandidate]) -> tuple[UUID, ...]:
    return tuple(candidate.chunk_id for candidate in candidates)


def _attempt(
    answers: dict[str, tuple[float, float]], thresholds: dict[str, Decimal] | None = None
) -> DecisionAttempt:
    """A successful attempt: key → (answers, useful)."""
    nouls: dict[str, NoulAnswer] = {}
    for key, (answers_p, useful_p) in answers.items():
        nouls[f"answers_{key}"] = NoulAnswer(type="noul", noul=answers_p)
        nouls[f"useful_{key}"] = NoulAnswer(type="noul", noul=useful_p)
    return DecisionAttempt(outcome="success", nouls=nouls, thresholds=thresholds or {})


def _request(candidates: Sequence[RerankCandidate]) -> RerankRequest:
    return rerank_request("Q?", candidates)


def _read(
    answers: dict[str, tuple[float, float]],
    candidates: Sequence[RerankCandidate],
    *,
    unasked: bool,
    thresholds: dict[str, Decimal] | None = None,
) -> RerankReading:
    reading = read_rerank(
        _attempt(answers, thresholds), _request(candidates), APPLY, unasked=unasked
    )
    assert reading is not None
    return reading


def _passages(candidates: Sequence[RerankCandidate], question: str = "Q?") -> list[str]:
    """The texts one request asks about, in the order of their keys."""
    passages = rerank_state(rerank_request(question, candidates))["passages"]
    assert isinstance(passages, dict)
    assert list(passages) == [f"p{number:02d}" for number in range(1, len(passages) + 1)]
    return [str(text) for text in passages.values()]


class TestQuestion:
    def test_the_state_names_each_passage_by_its_key(self) -> None:
        candidates = _candidates("first text", "second text")
        state = rerank_state(rerank_request("Which one?", candidates))
        assert state == {
            "question": "Which one?",
            "passages": {"p01": "first text", "p02": "second text"},
        }

    def test_two_conditions_are_asked_of_every_passage(self) -> None:
        questions = rerank_questions(2)
        assert set(questions) == {"answers_p01", "useful_p01", "answers_p02", "useful_p02"}
        instructions = questions["useful_p02"].instructions
        assert isinstance(instructions, dict)
        assert instructions["question"] == (
            "`passages.p02` holds information that serves the answer to `question`."
        )

    def test_identical_texts_are_asked_once(self) -> None:
        """A space holds exact duplicates (1,735 of 45,308 passages in production)."""
        assert _passages(_candidates("same words", "other words", "same words")) == [
            "same words",
            "other words",
        ]

    def test_no_more_texts_than_one_request_holds(self) -> None:
        assert len(_passages(_numbered(ADMITTED, "text", MAX + 5))) == MAX

    def test_the_shipped_wording_is_the_measured_one(self) -> None:
        """Word for word the experiment's batch form (``experiments/rerank._batch_trial``)."""
        from scripts.jev_practices.experiments.rerank import _batch_trial

        couple = {"qid": "q", "question": "Q?", "text": "t", "gold": True, "kind": "content",
                  "lang": "en", "pid": "d#0", "rank": 1, "cos": 0.7}  # fmt: skip
        measured = _batch_trial([couple], "batch25", "holdout").specs
        shipped = rerank_questions(1)
        for key in ("answers_p01", "useful_p01"):
            assert shipped[key].model_dump(exclude={"type"}) == {
                "instructions": measured[key]["instructions"],
                "criteria": measured[key]["criteria"],
            }

    def test_a_candidate_declares_its_road(self) -> None:
        """No default: an undeclared candidate would pass for an admitted passage, which a
        search asked for never loses."""
        with pytest.raises(TypeError):
            RerankCandidate(uuid4(), "words", 1)  # type: ignore[call-arg]


class TestPlaces:
    """Which candidates ONE request asks about, and in what order (plan 2026-12-24, lot 1)."""

    def test_the_places_follow_the_rule(self) -> None:
        """The nearest admitted passages, the lexical candidates beside them, the document
        candidates, then the rest of the admitted pool."""
        admitted = _numbered(ADMITTED, "near", NEAREST + 5)
        lexical = _numbered(LEXICAL, "word", 4)
        documents = _numbered(DOCUMENT, "page", 6)
        asked = _passages([*documents, *lexical, *admitted])
        assert asked == [
            *(candidate.text for candidate in admitted[:NEAREST]),
            *(candidate.text for candidate in lexical),
            *(candidate.text for candidate in documents),
            *(candidate.text for candidate in admitted[NEAREST:]),
        ]

    @pytest.mark.parametrize("lexical_count", [0, 3, RAG_LEXICAL_CANDIDATES])
    def test_what_a_request_asked_before_the_lot_is_still_asked(self, lexical_count: int) -> None:
        """Before the lot, 25 texts: the lexical candidates, and the nearest admitted
        passages for the rest. A larger pool and the document candidates join them; none
        of them leaves, and all of them are within the first 25 places and the document
        candidates' own."""
        before = NEAREST + RAG_LEXICAL_CANDIDATES
        admitted = _numbered(ADMITTED, "near", 30)
        lexical = _numbered(LEXICAL, "word", lexical_count)
        documents = _numbered(DOCUMENT, "page", DOCUMENT_ROOM)
        asked = _passages([*admitted, *lexical, *documents])
        former = {candidate.text for candidate in [*admitted[: before - lexical_count], *lexical]}
        assert len(former) == before
        assert former <= set(asked[: before + DOCUMENT_ROOM])

    def test_the_lexical_candidates_keep_their_room_past_a_large_pool(self) -> None:
        """A pool larger than one request: every lexical candidate is still asked, right
        after the nearest passages, and the pool fills what is left."""
        admitted = _numbered(ADMITTED, "near", MAX + 5)
        lexical = _numbered(LEXICAL, "word", RAG_LEXICAL_CANDIDATES)
        asked = _passages([*admitted, *lexical])
        assert asked == [
            *(candidate.text for candidate in admitted[:NEAREST]),
            *(candidate.text for candidate in lexical),
            *(candidate.text for candidate in admitted[NEAREST : MAX - len(lexical)]),
        ]

    def test_lexical_candidates_past_their_room_never_starve_the_nearest(self) -> None:
        """Whatever a caller hands over (three generations' lexical best here), the lexical
        road keeps to its room: unasked, the nearest passages would never be served."""
        admitted = _numbered(ADMITTED, "near", MAX)
        lexical = _numbered(LEXICAL, "word", 3 * RAG_LEXICAL_CANDIDATES)
        asked = _passages([*admitted, *lexical])
        assert asked == [
            *(candidate.text for candidate in admitted[:NEAREST]),
            *(candidate.text for candidate in lexical[:RAG_LEXICAL_CANDIDATES]),
            *(candidate.text for candidate in admitted[NEAREST : MAX - RAG_LEXICAL_CANDIDATES]),
        ]

    def test_document_candidates_past_their_room_never_starve_the_pool(self) -> None:
        """They stand before the rest of the pool, so they keep to what one search reads
        however many a caller hands over."""
        admitted = _numbered(ADMITTED, "near", NEAREST + 8)
        documents = _numbered(DOCUMENT, "page", 4 * DOCUMENT_ROOM)
        asked = _passages([*admitted, *documents])
        assert asked == [
            *(candidate.text for candidate in admitted[:NEAREST]),
            *(candidate.text for candidate in documents[:DOCUMENT_ROOM]),
            *(candidate.text for candidate in admitted[NEAREST:]),
        ]

    def test_what_one_request_cannot_hold_leaves_from_the_end(self) -> None:
        """Past the number of texts: the admitted passages past the nearest leave, from the
        last; the nearest, the lexical and the document candidates never."""
        admitted = _numbered(ADMITTED, "near", MAX - 5)
        lexical = _numbered(LEXICAL, "word", RAG_LEXICAL_CANDIDATES)
        documents = _numbered(DOCUMENT, "page", DOCUMENT_ROOM)
        request = _request([*admitted, *lexical, *documents])
        kept = admitted[: MAX - len(lexical) - len(documents)]
        assert {holder.chunk_id for _key, holders in request.asked for holder in holders} == set(
            _ids([*kept, *lexical, *documents])
        )
        assert _ids(request.unread) == _ids(admitted[len(kept) :])

    def test_a_passage_two_roads_found_is_asked_once_and_stays_admitted(self) -> None:
        """One passage, one place, one status: offered as admitted, as lexical and as a
        document candidate, it is asked once and a search asked for never loses it."""
        passage = uuid4()
        offered = [
            RerankCandidate(passage, "same passage", 1, DOCUMENT),
            RerankCandidate(passage, "same passage", 1, LEXICAL),
            RerankCandidate(passage, "same passage", 3, ADMITTED),
        ]
        request = _request(offered)
        assert [(key, _ids(holders)) for key, holders in request.asked] == [("p01", (passage,))]
        assert request.offered == 1
        under_the_floor = {"p01": (0.1, 0.1)}
        asked = read_rerank(_attempt(under_the_floor), request, APPLY, unasked=False)
        unasked = read_rerank(_attempt(under_the_floor), request, APPLY, unasked=True)
        assert asked is not None and (asked.order, asked.floored) == ((passage,), ())
        assert unasked is not None and (unasked.order, unasked.floored) == ((), (passage,))

    def test_a_text_two_roads_hold_takes_the_better_place(self) -> None:
        """Two passages of one text, an admitted one past the nearest and a lexical one:
        the text is asked in the lexical candidate's place, and read for both."""
        admitted = _numbered(ADMITTED, "near", NEAREST + 2)
        twin = RerankCandidate(uuid4(), admitted[-1].text, 1, LEXICAL)
        request = _request([*admitted, twin])
        key, holders = request.asked[NEAREST]
        assert key == f"p{NEAREST + 1:02d}"
        assert _ids(holders) == (admitted[-1].chunk_id, twin.chunk_id)  # the admitted one first

    def test_random_pools_keep_the_invariants(self) -> None:
        """Drawn pools, duplicates included: every offered passage is either asked or said
        unread, never both; the measured shape is always asked; and offering more — a
        longer admitted pool, document candidates — never asks less of what a smaller
        search asked, as long as one request holds it all."""
        draw = random.Random(2412)
        for _ in range(300):
            admitted = _on(
                ADMITTED, *(f"near {draw.randrange(40)}" for _ in range(draw.randrange(31)))
            )
            lexical = _on(
                LEXICAL, *(f"word {draw.randrange(14)}" for _ in range(draw.randrange(13)))
            )
            documents = _on(
                DOCUMENT, *(f"page {draw.randrange(14)}" for _ in range(draw.randrange(11)))
            )
            smaller = [*admitted[: draw.randrange(len(admitted) + 1)], *lexical]
            larger = [*admitted, *lexical, *documents]
            small, large = _request(smaller), _request(larger)

            for request, offered in ((small, smaller), (large, larger)):
                asked = [holder.chunk_id for _key, holders in request.asked for holder in holders]
                assert len(asked) == len(set(asked))
                assert set(asked).isdisjoint(_ids(request.unread))
                assert set(asked) | set(_ids(request.unread)) == set(_ids(offered))
                assert [key for key, _holders in request.asked] == [
                    f"p{number:02d}" for number in range(1, len(request.asked) + 1)
                ]
                texts = [holders[0].text for _key, holders in request.asked]
                assert len(texts) == len(set(texts))
            measured = [*admitted[:NEAREST], *lexical[:RAG_LEXICAL_CANDIDATES]]
            asked_texts = {holders[0].text for _key, holders in large.asked}
            assert {candidate.text for candidate in measured} <= asked_texts
            # Everything fits here (at most 30 + 10 + 10 texts): nothing asked is lost.
            assert {holders[0].text for _key, holders in small.asked} <= asked_texts


def _dense(count: int, word: str) -> list[str]:
    """Distinct passages of 1,000 Japanese characters: the densest a space cuts."""
    filler = "これは日本語の文章で、検索の候補として読まれる一節です。" * 40
    return [f"{word}{number:03d}{filler}"[:1000] for number in range(count)]


class TestFit:
    """The request holds what both of the provider's contexts take (plan 2026-12-24, T1.5)."""

    def test_a_dense_request_loses_its_last_places_and_keeps_the_measured_shape(self) -> None:
        """Fifty passages of 1,000 Japanese characters pass the context one question is
        read in. The request asks the head that fits: the nearest passages, the lexical and
        the document candidates, then the pool as far as it goes."""
        admitted = _on(ADMITTED, *_dense(30, "近"))
        lexical = _on(LEXICAL, *_dense(RAG_LEXICAL_CANDIDATES, "語"))
        documents = _on(DOCUMENT, *_dense(DOCUMENT_ROOM, "頁"))
        request = _request([*admitted, *lexical, *documents])
        asked = [holders[0] for _key, holders in request.asked]
        places = [*admitted[:NEAREST], *lexical, *documents, *admitted[NEAREST:]]
        assert NEAREST + len(lexical) <= len(asked) < len(places)
        assert _ids(asked) == _ids(places[: len(asked)])  # a head of the places, nothing skipped
        left = places[len(asked) :]
        assert _ids(request.unread) == _ids(  # said in the shipped order: the admitted first
            [*(c for c in left if c.admitted), *(c for c in left if not c.admitted)]
        )

    @pytest.mark.parametrize(
        "texts",
        [
            _dense(60, "近"),
            ["ordinary words of a document, " * 40 + str(number) for number in range(60)],
            ["x" * 30_000 + str(number) for number in range(8)],
            [f"{number} " + "界" * 4_000 for number in range(20)],
        ],
        ids=["japanese", "latin", "very long latin", "very long cjk"],
    )
    def test_the_transport_accepts_every_request_the_fit_lets_in(self, texts: list[str]) -> None:
        """What the fit lets in, the encoder never refuses: a refused request would serve
        the shipped order for the whole search."""
        request = _request(_on(ADMITTED, *texts))
        assert request.asked
        encode_decision_request(
            "a-model", rerank_state(request), rerank_questions(len(request.asked))
        )

    @pytest.mark.parametrize(
        ("bound", "tokens"),
        [("MAX_REQUEST_TOKENS", 12_000), ("MAX_QUESTION_TOKENS", 1_100)],
        ids=["the whole request binds", "one question binds"],
    )
    def test_each_context_is_held_on_its_own(
        self, monkeypatch: pytest.MonkeyPatch, bound: str, tokens: int
    ) -> None:
        """Tight enough for a request's questions to weigh: what the fit lets in is still
        what the encoder accepts, and three texts more would not be."""
        monkeypatch.setattr(typesafe_client, bound, tokens)
        texts = [f"{number} " + "ordinary words of a document " * 8 for number in range(60)]
        request = _request(_on(ADMITTED, *texts))
        count = len(request.asked)
        assert 5 < count < len(texts)
        encode_decision_request("a-model", rerank_state(request), rerank_questions(count))
        wider: dict[str, JsonValue] = {
            f"p{number:02d}": text for number, text in enumerate(texts[: count + 3], start=1)
        }
        with pytest.raises(TypeSafeError, match="request_too_large"):
            encode_decision_request(
                "a-model", {"question": "Q?", "passages": wider}, rerank_questions(count + 3)
            )

    def test_a_text_too_long_for_the_request_leaves_its_place_to_the_next(self) -> None:
        """One passage nothing holds costs the others nothing: it alone is left unread."""
        endless = "界" * 60_000
        request = _request(_on(ADMITTED, "first", endless, "third", "fourth"))
        assert [holders[0].text for _key, holders in request.asked] == ["first", "third", "fourth"]
        assert [candidate.text for candidate in request.unread] == [endless]

    def test_a_long_question_takes_its_share_of_the_request(self) -> None:
        """The question is in the state every question is read against: a longer one
        leaves room for fewer passages."""
        texts = _dense(40, "近")
        short = _request(_on(ADMITTED, *texts))
        long = rerank_request("問" * 6_000, _on(ADMITTED, *texts))
        assert 0 < len(long.asked) < len(short.asked)

    def test_a_question_no_passage_fits_beside_asks_nothing(self) -> None:
        candidates = _candidates("a", "b")
        request = rerank_request("問" * 40_000, candidates)
        assert request.asked == () and _ids(request.unread) == _ids(candidates)


class TestReading:
    def test_the_reading_orders_by_the_sum_then_by_the_shipped_order(self) -> None:
        candidates = _candidates("a", "b", "c")
        reading = _read(
            {"p01": (0.5, 0.5), "p02": (0.9, 0.9), "p03": (0.5, 0.5)}, candidates, unasked=True
        )
        a, b, c = _ids(candidates)
        assert reading.order == (b, a, c)  # a and c tie at 1.0: the nearer one first
        assert reading.floored == ()

    def test_a_tie_across_roads_falls_back_on_the_shipped_order(self) -> None:
        """Equal sums: the admitted passage, then the lexical candidate, then the document
        one — whatever order the request asked them in."""
        admitted = _numbered(ADMITTED, "near", NEAREST + 1)
        (lexical,) = _on(LEXICAL, "word")
        (document,) = _on(DOCUMENT, "page")
        answers = {f"p{number:02d}": (0.5, 0.5) for number in range(1, NEAREST + 4)}
        reading = _read(answers, [document, lexical, *admitted], unasked=True)
        assert reading.order == (*_ids(admitted), lexical.chunk_id, document.chunk_id)

    def test_the_floor_leaves_out_a_passage_below_it(self) -> None:
        """The threshold is the operation's snapshot (an administrator may have moved it)."""
        candidates = _candidates("a", "b")
        a, b = _ids(candidates)
        answers = {"p01": (0.1, 0.25), "p02": (0.8, 0.9)}
        shipped = _read(answers, candidates, unasked=True)
        moved = _read(answers, candidates, unasked=True, thresholds={"useful": Decimal("0.20")})
        assert (shipped.order, shipped.floored) == ((b,), (a,))
        assert moved.order == (b, a)

    def test_a_search_asked_for_keeps_every_passage_it_admitted_in_jev_s_order(self) -> None:
        """The floor leaves nothing out of what a search asked for admitted: the order of
        the sum alone.

        Measured 2026-12-23 in production: 2 of the 17 searches the turns asked for through
        the documents tool served no passage, every judged text under the floor — and a
        search asked for has no second chance.
        """
        candidates = _candidates("a", "b", "c")
        a, b, c = _ids(candidates)
        answers = {"p01": (0.1, 0.25), "p02": (0.8, 0.9), "p03": (0.9, 0.05)}
        unasked = _read(answers, candidates, unasked=True)
        asked = _read(answers, candidates, unasked=False)
        assert (unasked.order, unasked.floored) == ((b,), (a, c))
        assert (asked.order, asked.floored) == ((b, c, a), ())

    def test_asked_for_a_search_whose_every_text_is_under_the_floor_serves_what_it_admitted(
        self,
    ) -> None:
        """The case read in production: every judged text under the floor. The search asked
        for still serves its admitted passages, in Jev's order; added unasked, the same
        answer serves nothing; the candidates no gate admitted enter in neither."""
        nearest = _numbered(ADMITTED, "near", NEAREST)
        lexical = _numbered(LEXICAL, "word", RAG_LEXICAL_CANDIDATES)
        documents = _numbered(DOCUMENT, "page", 3)
        candidates = [*nearest, *lexical, *documents]
        # Each a little more useful than the one before it, all far under the floor.
        answers = {f"p{n:02d}": (0.0, n / 1000) for n in range(1, len(candidates) + 1)}
        asked = _read(answers, candidates, unasked=False)
        unasked = _read(answers, candidates, unasked=True)
        assert asked.order == tuple(reversed(_ids(nearest)))
        assert asked.floored == _ids([*lexical, *documents])
        assert unasked.order == ()
        assert set(unasked.floored) == set(_ids(candidates))

    def test_asked_for_the_admitted_passages_read_as_under_a_floor_at_zero(self) -> None:
        """What moving the threshold to 0.00 gives the passages every search admitted, for
        this search alone: a probability of zero and a duplicate included."""
        candidates = _candidates("a", "b", "c", "a")
        answers = {"p01": (0.1, 0.0), "p02": (0.8, 0.9), "p03": (0.9, 0.05)}
        at_zero = _read(answers, candidates, unasked=True, thresholds={"useful": Decimal("0.00")})
        assert at_zero.floored == ()
        assert _read(answers, candidates, unasked=False) == at_zero

    @pytest.mark.parametrize("road", [LEXICAL, DOCUMENT])
    def test_asked_for_or_not_a_candidate_no_gate_admitted_enters_by_the_floor_alone(
        self, road: CandidateRoad
    ) -> None:
        """No semantic gate admitted it (ADR-242 amendments 2026-12-21 (b) and 2026-12-24):
        where an admitted passage is never left out of a search asked for, a lexical or a
        document candidate still needs the floor — or a search short of admitted passages
        would serve whatever shares a rare word, or a document, with it."""
        nearest = _candidates("a", "b")
        weak, strong = _on(road, "x", "y")
        a, b = _ids(nearest)
        answers = {"p01": (0.1, 0.1), "p02": (0.8, 0.9), "p03": (0.2, 0.2), "p04": (0.6, 0.6)}
        asked = _read(answers, [*nearest, weak, strong], unasked=False)
        unasked = _read(answers, [*nearest, weak, strong], unasked=True)
        assert asked.order == (b, strong.chunk_id, a)  # sums 1.7, 1.2, 0.2: a stays, admitted
        assert asked.floored == (weak.chunk_id,)
        assert unasked.order == (b, strong.chunk_id)
        assert unasked.floored == (a, weak.chunk_id)

    def test_asked_for_a_text_held_twice_keeps_its_admitted_passage_alone(self) -> None:
        """One text, an admitted passage and a lexical candidate: under the floor, the search
        asked for keeps the passage it admitted and lets the other one in by no gate."""
        admitted = RerankCandidate(uuid4(), "same words", 1, ADMITTED)
        lexical = RerankCandidate(uuid4(), "same words", 1, LEXICAL)
        asked = _read({"p01": (0.1, 0.1)}, [admitted, lexical], unasked=False)
        assert (asked.order, asked.floored) == ((admitted.chunk_id,), (lexical.chunk_id,))

    def test_a_duplicate_takes_its_twin_s_answer(self) -> None:
        candidates = _candidates("same", "other", "same")
        reading = _read({"p01": (0.9, 0.95), "p02": (0.1, 0.1)}, candidates, unasked=True)
        first, other, twin = _ids(candidates)
        assert reading.order == (first, twin) and reading.floored == (other,)

    def test_the_passages_left_out_are_said_in_the_shipped_order(self) -> None:
        """A text held twice sits between its twin's ranks: what the floor leaves out is
        listed by rank, not text by text."""
        candidates = _candidates("same", "other", "same")
        reading = _read({"p01": (0.1, 0.1), "p02": (0.1, 0.1)}, candidates, unasked=True)
        assert reading.floored == _ids(candidates)
        assert reading.order == ()

    @pytest.mark.parametrize("unasked", [True, False])
    def test_a_partial_answer_reads_as_none(self, unasked: bool) -> None:
        """An answer that misses one passage orders nothing, asked for or not: the shipped
        order is served, never a guess about the passage nobody judged."""
        candidates = _candidates("a", "b")
        attempt = _attempt({"p01": (0.5, 0.5), "p02": (0.5, 0.5)})
        del attempt.nouls["useful_p02"]
        assert read_rerank(attempt, _request(candidates), APPLY, unasked=unasked) is None

    @pytest.mark.parametrize("outcome", ["disabled", "timeout", "invalid_response"])
    def test_an_attempt_that_did_not_succeed_reads_as_none(self, outcome: str) -> None:
        attempt = DecisionAttempt(outcome=outcome)
        assert read_rerank(attempt, _request(_candidates("a")), APPLY, unasked=True) is None

    def test_an_answer_to_no_request_reads_as_none(self) -> None:
        """A request that could not be built was never sent: nothing is read onto passages."""
        assert read_rerank(_attempt({"p01": (0.9, 0.9)}), None, APPLY, unasked=False) is None

    def test_added_unasked_a_passage_past_the_request_is_never_served(self) -> None:
        """Nobody judged it, and what a message is given unasked has to earn its place."""
        candidates = _numbered(ADMITTED, "text", MAX + 1)
        answers = {f"p{n:02d}": (0.5, 0.5) for n in range(1, MAX + 1)}
        reading = _read(answers, candidates, unasked=True)
        assert candidates[-1].chunk_id not in reading.order + reading.floored

    def test_asked_for_a_passage_past_the_request_follows_the_ones_read(self) -> None:
        """The search admitted it and the request had no room to ask about it. A search asked
        for loses nothing it admitted, however many passages it is asked for: the ones Jev
        read come first, in its order — here every one of them under the floor —, the
        others follow in the shipped order."""
        candidates = _numbered(ADMITTED, "text", MAX + 3)
        # The later a read passage, the more useful Jev finds it; none reaches the floor.
        answers = {f"p{n:02d}": (0.0, n / 1000) for n in range(1, MAX + 1)}
        reading = _read(answers, candidates, unasked=False)
        read, unread = candidates[:MAX], candidates[MAX:]
        assert reading.order == (*reversed(_ids(read)), *_ids(unread))
        assert reading.floored == ()

    def test_asked_for_the_passages_nobody_read_follow_by_their_shipped_rank(self) -> None:
        """Whatever order the candidates are offered in, the reading is the same: the ones
        read by Jev's order then their rank, the rest by their rank."""
        candidates = _numbered(ADMITTED, "text", MAX + 3)
        answers = {f"p{n:02d}": (0.5, 0.5) for n in range(1, MAX + 1)}
        reading = _read(answers, [*reversed(candidates)], unasked=False)
        assert reading.order == _ids(candidates)

    @pytest.mark.parametrize("road", [LEXICAL, DOCUMENT])
    def test_asked_for_a_candidate_no_gate_admitted_and_nobody_read_is_served_by_nothing(
        self, road: CandidateRoad
    ) -> None:
        """No semantic gate admitted it and Jev did not read it: nothing lets it in, where
        an admitted passage Jev did not read is still the search's own result."""
        nearest = _numbered(ADMITTED, "near", MAX)
        beside = _numbered(road, "word", RAG_LEXICAL_CANDIDATES + 2)
        request = _request([*nearest, *beside])
        answers = {key: (0.9, 0.9) for key, _holders in request.asked}
        reading = read_rerank(_attempt(answers), request, APPLY, unasked=False)
        assert reading is not None
        unread = {candidate.chunk_id for candidate in request.unread if not candidate.admitted}
        assert unread and not unread & set(reading.order + reading.floored)
        assert set(_ids(nearest)) <= set(reading.order)


ON = JevSnapshot(requested=True, readiness="ready")
OFF = JevSnapshot(requested=False, readiness="ready")


class _Door:
    """The JEV door, faked: it records what was asked and answers as told."""

    def __init__(self, answer: DecisionAttempt | BaseException) -> None:
        self.answer = answer
        self.asked: list[dict[str, Any]] = []

    async def __call__(self, **kwargs: Any) -> DecisionAttempt:
        self.asked.append(kwargs)
        if isinstance(self.answer, BaseException):
            raise self.answer
        return self.answer


class _Books:
    """What the consumer files: actions, outcomes, comparisons."""

    def __init__(self) -> None:
        self.actions: list[dict[str, Any]] = []
        self.outcomes: list[tuple[JevUsage, str]] = []
        self.compared: list[tuple[Any, Any]] = []
        self.background: list[Coroutine[Any, Any, None]] = []

    async def record_action(self, user_id: UUID, diagnostic: Any, **kwargs: Any) -> None:
        self.actions.append(kwargs)

    def count(self, usage: JevUsage, outcome: str) -> None:
        self.outcomes.append((usage, outcome))

    def compare(self, unapplied: Any, decided: Any) -> None:
        self.compared.append((unapplied, decided))

    def fire(self, coro: Coroutine[Any, Any, None], **kwargs: Any) -> None:
        self.background.append(coro)

    async def drain(self) -> None:
        """The test owns each background coroutine: it awaits it (repository rule)."""
        for coro in self.background:
            await coro
        self.background.clear()


@pytest.fixture
def books(monkeypatch: pytest.MonkeyPatch) -> _Books:
    filed = _Books()
    monkeypatch.setattr(jev_rerank, "record_action", filed.record_action)
    monkeypatch.setattr(jev_rerank, "count_jev_outcome", filed.count)
    monkeypatch.setattr(jev_rerank, "compare_with_fallback", filed.compare)
    monkeypatch.setattr(jev_rerank, "safe_fire_and_forget", filed.fire)
    return filed


def _door(monkeypatch: pytest.MonkeyPatch, answer: DecisionAttempt | BaseException) -> _Door:
    door = _Door(answer)
    monkeypatch.setattr(jev_rerank, "choose_many_with_jev", door)
    return door


async def _serve(
    plan: RerankPlan,
    candidates: list[RerankCandidate],
    *,
    limit: int = 2,
    unasked: bool = True,
    question: str = "Which one?",
) -> list[UUID]:
    """One search served: the context a message is given unasked, unless told it was asked."""
    shipped = [candidate.chunk_id for candidate in candidates if candidate.admitted]
    return list(
        await rerank_or_observe(
            plan,
            user_id=uuid4(),
            run_id="turn-run",
            question=question,
            candidates=candidates,
            shipped=shipped,
            limit=limit,
            unasked=unasked,
        )
    )


def _three() -> tuple[list[RerankCandidate], DecisionAttempt]:
    candidates = _candidates("a", "b", "c")
    return candidates, _attempt({"p01": (0.5, 0.5), "p02": (0.9, 0.9), "p03": (0.1, 0.1)})


class TestServing:
    async def test_both_switched_off_asks_nothing(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        candidates, answer = _three()
        door = _door(monkeypatch, answer)
        served = await _serve(RerankPlan(OFF, OFF), candidates)
        assert served == list(_ids(candidates))
        assert door.asked == [] and books.background == [] and books.outcomes == []

    async def test_application_serves_the_jev_order_with_its_floor(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        candidates, answer = _three()
        door = _door(monkeypatch, answer)
        served = await _serve(RerankPlan(ON, OFF), candidates)
        a, b, _c = _ids(candidates)
        assert served == [b, a]
        assert door.asked[0]["usage"] is JevUsage.PASSAGE_RERANK
        assert door.asked[0]["run_id"] == "turn-run"  # the spend joins the turn
        assert door.asked[0]["state"] == {
            "question": "Which one?",
            "passages": {"p01": "a", "p02": "b", "p03": "c"},
        }
        assert set(door.asked[0]["questions"]) == {
            f"{condition}_p{number:02d}"
            for condition in ("answers", "useful")
            for number in (1, 2, 3)
        }
        assert books.outcomes == [(JevUsage.PASSAGE_RERANK, "reranked")]

    async def test_a_text_held_twice_is_asked_once_and_served_for_both_passages(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """No question names a passage the state does not hold."""
        candidates = _candidates("a", "said twice", "said twice")
        door = _door(monkeypatch, _attempt({"p01": (0.5, 0.5), "p02": (0.9, 0.9)}))
        served = await _serve(RerankPlan(ON, OFF), candidates)
        a, first, twin = _ids(candidates)
        assert served == [first, twin, a]
        assert list(door.asked[0]["state"]["passages"]) == ["p01", "p02"]
        assert {key.split("_")[1] for key in door.asked[0]["questions"]} == {"p01", "p02"}

    async def test_a_search_asked_for_is_served_jev_s_order_whole(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """A search a turn asks for loses none of its passages: the one under the floor is
        served, last."""
        candidates, answer = _three()
        _door(monkeypatch, answer)
        served = await _serve(RerankPlan(ON, OFF), candidates, unasked=False)
        a, b, c = _ids(candidates)
        assert served == [b, a, c]
        assert books.outcomes == [(JevUsage.PASSAGE_RERANK, "reranked")]

    @pytest.mark.parametrize("unasked", [False, True], ids=["asked for", "added unasked"])
    async def test_a_document_candidate_is_served_when_the_floor_lets_it_in(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books, unasked: bool
    ) -> None:
        """The lot's case: the answer is in a passage of the admitted document that the
        search did not hold. Jev finds it first; its neighbour under the floor is served
        in neither reading."""
        nearest = _candidates("the document's opening", "another opening")
        found, neighbour = _on(DOCUMENT, "the passage that answers", "a passage beside it")
        _door(
            monkeypatch,
            _attempt({"p01": (0.3, 0.6), "p02": (0.2, 0.4), "p03": (0.9, 0.9), "p04": (0.1, 0.1)}),
        )
        served = await _serve(
            RerankPlan(ON, OFF), [*nearest, found, neighbour], limit=5, unasked=unasked
        )
        assert served == [found.chunk_id, *_ids(nearest)]

    @pytest.mark.parametrize("unasked", [False, True], ids=["asked for", "added unasked"])
    async def test_past_what_jev_reads_only_a_search_asked_for_serves_the_rest(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books, unasked: bool
    ) -> None:
        """More passages admitted than one request reads: the search asked for serves every
        one of them, the context added unasked the ones that were read and kept."""
        candidates = _numbered(ADMITTED, "text", MAX + 4)
        _door(monkeypatch, _attempt({f"p{n:02d}": (0.5, 0.5) for n in range(1, MAX + 1)}))
        served = await _serve(
            RerankPlan(ON, OFF), candidates, limit=len(candidates), unasked=unasked
        )
        everything = list(_ids(candidates))
        assert served == (everything[:MAX] if unasked else everything)

    @pytest.mark.parametrize(("unasked", "left_out"), [(True, 1), (False, 0)])
    async def test_the_completed_line_says_whether_anyone_asked(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books, unasked: bool, left_out: int
    ) -> None:
        """A reader of the logs tells a search asked for (no admitted passage left out, by
        rule) from a context added unasked where JEV found every passage useful."""
        candidates, answer = _three()
        _door(monkeypatch, answer)
        with capture_logs() as logs:
            await _serve(RerankPlan(ON, OFF), candidates, unasked=unasked)
        completed = [entry for entry in logs if entry["event"] == "rag_rerank_completed"]
        assert [(entry["unasked"], entry["floored"]) for entry in completed] == [
            (unasked, left_out)
        ]

    async def test_application_asked_without_a_run_joins_the_turn_it_runs_in(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """A search a tool asks for names no run: its spend still joins the turn's accounting.

        Measured 2026-12-23 in production: the 17 searches the turns asked for through the
        documents tool were each filed on a run of their own, apart from their turn.
        """
        candidates, answer = _three()
        door = _door(monkeypatch, answer)
        person = uuid4()
        token = current_tracker.set(TrackingContext("turn-run", person, "session", None))
        try:
            await rerank_or_observe(
                RerankPlan(ON, OFF),
                user_id=person,
                run_id=None,
                question="Which one?",
                candidates=candidates,
                shipped=list(_ids(candidates)),
                limit=2,
                unasked=False,
            )
        finally:
            current_tracker.reset(token)
        assert door.asked[0]["run_id"] == "turn-run"

    async def test_application_never_joins_the_accounting_of_another_person(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """The ambient accounting is joined only when it is the searching person's own.

        The decision door joins a tracker of the same run AND the same account; handed
        another person's run, it would open a second accounting on that run.
        """
        candidates, answer = _three()
        door = _door(monkeypatch, answer)
        token = current_tracker.set(TrackingContext("turn-run", uuid4(), "session", None))
        try:
            await rerank_or_observe(
                RerankPlan(ON, OFF),
                user_id=uuid4(),
                run_id=None,
                question="Which one?",
                candidates=candidates,
                shipped=list(_ids(candidates)),
                limit=2,
                unasked=False,
            )
        finally:
            current_tracker.reset(token)
        assert str(door.asked[0]["run_id"]).startswith("passage_rerank_")

    async def test_application_asked_out_of_any_accounting_files_on_a_run_of_its_own(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        candidates, answer = _three()
        door = _door(monkeypatch, answer)
        await rerank_or_observe(
            RerankPlan(ON, OFF),
            user_id=uuid4(),
            run_id=None,
            question="Which one?",
            candidates=candidates,
            shipped=list(_ids(candidates)),
            limit=2,
            unasked=False,
        )
        assert str(door.asked[0]["run_id"]).startswith("passage_rerank_")

    @pytest.mark.parametrize(
        ("answer", "outcome"),
        [
            (DecisionAttempt(outcome="failure"), "failure"),
            (DecisionAttempt(outcome="timeout"), "timeout"),
            (UsageLimitExceededError(limit_name="jev_decision", reason="ceiling"), "skipped"),
        ],
        ids=["failure", "timeout", "ceiling"],
    )
    async def test_application_falls_back_on_failure_timeout_and_ceiling(
        self,
        monkeypatch: pytest.MonkeyPatch,
        books: _Books,
        answer: DecisionAttempt | BaseException,
        outcome: str,
    ) -> None:
        candidates, _ = _three()
        _door(monkeypatch, answer)
        served = await _serve(RerankPlan(ON, OFF), candidates)
        assert served == list(_ids(candidates))
        assert books.outcomes == [(JevUsage.PASSAGE_RERANK, outcome)]

    async def test_an_incomplete_answer_serves_the_shipped_order(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        candidates, answer = _three()
        del answer.nouls["answers_p03"]
        _door(monkeypatch, answer)
        served = await _serve(RerankPlan(ON, OFF), candidates)
        assert served == list(_ids(candidates))
        assert books.outcomes == [(JevUsage.PASSAGE_RERANK, "unread")]

    async def test_a_request_that_cannot_be_built_serves_the_shipped_order(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """Building the request is inside the same net as asking: nothing is sent, the
        shipped order is served and the cause counted."""
        candidates, answer = _three()
        door = _door(monkeypatch, answer)

        def refuse(question: str, offered: Sequence[RerankCandidate]) -> RerankRequest:
            raise RuntimeError("no prompt file")

        monkeypatch.setattr(jev_rerank, "rerank_request", refuse)
        served = await _serve(RerankPlan(ON, OFF), candidates)
        assert served == list(_ids(candidates)) and door.asked == []
        assert books.outcomes == [(JevUsage.PASSAGE_RERANK, "unavailable")]

    async def test_a_question_no_passage_fits_beside_sends_nothing(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        candidates, answer = _three()
        door = _door(monkeypatch, answer)
        served = await _serve(RerankPlan(ON, OFF), candidates, question="問" * 40_000)
        assert served == list(_ids(candidates)) and door.asked == []
        assert books.outcomes == [(JevUsage.PASSAGE_RERANK, "unavailable")]

    async def test_the_request_is_built_off_the_event_loop(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """Counting a request's tokens is CPU work (16 ms for fifty dense passages, measured
        2026-12-24): it must not hold the loop every other turn streams on."""
        candidates, answer = _three()
        _door(monkeypatch, answer)
        built_on: list[threading.Thread] = []
        build = jev_rerank.rerank_request

        def recorded(question: str, offered: Sequence[RerankCandidate]) -> RerankRequest:
            built_on.append(threading.current_thread())
            return build(question, offered)

        monkeypatch.setattr(jev_rerank, "rerank_request", recorded)
        await _serve(RerankPlan(ON, OFF), candidates)
        assert len(built_on) == 1 and built_on[0] is not threading.main_thread()

    async def test_the_completed_line_counts_the_lexical_passages_the_search_serves(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """The lexical candidate is JEV's third: a search serving one passage serves none;
        serving four, it serves one. A document candidate is no lexical one. Every passage
        offered is counted, a text held twice for each."""
        nearest = _candidates("a", "b", "a")
        (lexical,) = _on(LEXICAL, "x")
        (document,) = _on(DOCUMENT, "y")
        _door(
            monkeypatch,
            _attempt({"p01": (0.9, 0.9), "p02": (0.1, 0.4), "p03": (0.6, 0.6), "p04": (0.7, 0.8)}),
        )
        kept: dict[int, list[int]] = {}
        for limit in (1, 4):
            with capture_logs() as logs:
                await _serve(RerankPlan(ON, OFF), [*nearest, lexical, document], limit=limit)
            completed = [entry for entry in logs if entry["event"] == "rag_rerank_completed"]
            kept[limit] = [entry["lexical_kept"] for entry in completed]
            assert [entry["candidates"] for entry in completed] == [5]
        assert kept == {1: [0], 4: [1]}

    async def test_the_completed_line_counts_the_candidates_its_request_had_no_room_for(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """Passages, as ``candidates`` counts them: a text held twice is asked once and both
        its passages have their place; the two that hold the last text have none when the
        request takes two texts, and all have one when it takes three."""
        counted: dict[int, list[tuple[int, int]]] = {}
        for room in (2, 3):
            monkeypatch.setattr(jev_rerank, "JEV_PASSAGE_RERANK_MAX_PASSAGES", room)
            _door(monkeypatch, _attempt({f"p{n:02d}": (0.9, 0.9) for n in range(1, room + 1)}))
            with capture_logs() as logs:
                await _serve(RerankPlan(ON, OFF), _candidates("a", "b", "a", "c", "c"))
            completed = [entry for entry in logs if entry["event"] == "rag_rerank_completed"]
            counted[room] = [(entry["candidates"], entry["no_room"]) for entry in completed]
        assert counted == {2: [(5, 2)], 3: [(5, 0)]}

    async def test_application_wins_when_both_are_on(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        candidates, answer = _three()
        door = _door(monkeypatch, answer)
        await _serve(RerankPlan(ON, ON), candidates)
        assert len(door.asked) == 1 and books.background == []

    async def test_observation_answers_before_its_call_ends(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        candidates, answer = _three()
        door = _door(monkeypatch, answer)
        served = await _serve(RerankPlan(OFF, ON), candidates)
        assert served == list(_ids(candidates))
        assert door.asked == [] and len(books.background) == 1  # not asked yet: in the background
        await books.drain()
        assert door.asked[0]["usage"] is JevUsage.PASSAGE_RERANK_OBSERVATION
        assert door.asked[0]["run_id"] != "turn-run"  # a run of its own, out of the turn
        assert books.outcomes == [(JevUsage.PASSAGE_RERANK_OBSERVATION, "observed")]
        assert books.actions[0]["target"] == "rag_order_unchanged"

    async def test_each_observed_answer_is_compared_with_the_shipped_five(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """Shipped two: a, b. JEV's two: b, a — the same set, c left out by both."""
        candidates, answer = _three()
        _door(monkeypatch, answer)
        await _serve(RerankPlan(OFF, ON), candidates, limit=2)
        await books.drain()
        by_score = {
            unapplied.score: (unapplied.answer, decided) for unapplied, decided in books.compared
        }
        assert by_score == {0.5: (True, True), 0.9: (True, True), 0.1: (False, False)}
        assert {unapplied.gate_key for unapplied, _ in books.compared} == {"useful"}

    async def test_the_comparison_reads_the_served_few_alone(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """Every passage kept, JEV's two are b and c where the shipped two are a and b."""
        candidates = _candidates("a", "b", "c")
        answer = _attempt({"p01": (0.4, 0.4), "p02": (0.9, 0.9), "p03": (0.6, 0.6)})
        _door(monkeypatch, answer)
        await _serve(RerankPlan(OFF, ON), candidates, limit=2)
        await books.drain()
        by_score = {
            unapplied.score: (unapplied.answer, decided) for unapplied, decided in books.compared
        }
        assert by_score == {0.4: (False, True), 0.9: (True, True), 0.6: (True, False)}

    async def test_the_observation_compares_the_request_the_application_would_send(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """The same candidates, the same places: a document candidate JEV would serve is
        compared as kept by JEV and absent from the shipped order."""
        nearest = _candidates("a", "b")
        (document,) = _on(DOCUMENT, "the passage that answers")
        door = _door(
            monkeypatch, _attempt({"p01": (0.4, 0.5), "p02": (0.2, 0.4), "p03": (0.9, 0.9)})
        )
        await _serve(RerankPlan(OFF, ON), [*nearest, document], limit=2)
        await books.drain()
        assert list(door.asked[0]["state"]["passages"].values()) == [
            "a",
            "b",
            "the passage that answers",
        ]
        by_score = {
            unapplied.score: (unapplied.answer, decided) for unapplied, decided in books.compared
        }
        # JEV's two are the document candidate and a; the shipped two are a and b.
        assert by_score == {0.5: (True, True), 0.4: (False, True), 0.9: (True, False)}

    async def test_an_observed_search_asked_for_is_compared_without_the_floor(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """What the application would serve for THIS search: c is under the floor and still
        JEV's second, where a context added unasked would have left it out for a."""
        candidates = _candidates("a", "b", "c")
        answer = _attempt({"p01": (0.2, 0.4), "p02": (0.9, 0.9), "p03": (0.9, 0.1)})
        _door(monkeypatch, answer)
        await _serve(RerankPlan(OFF, ON), candidates, limit=2, unasked=False)
        await books.drain()
        by_score = {
            unapplied.score: (unapplied.answer, decided) for unapplied, decided in books.compared
        }
        assert by_score == {0.4: (False, True), 0.9: (True, True), 0.1: (True, False)}

    async def test_a_person_at_the_ceiling_is_not_asked(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """The door refuses the spend before any call: nothing observed, counted « skipped »."""
        candidates, _ = _three()
        _door(monkeypatch, UsageLimitExceededError(limit_name="jev_decision", reason="ceiling"))
        await _serve(RerankPlan(OFF, ON), candidates)
        await books.drain()
        assert books.outcomes == [(JevUsage.PASSAGE_RERANK_OBSERVATION, "skipped")]
        assert books.compared == []

    async def test_an_observation_failure_never_reaches_the_search(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        candidates, _ = _three()
        _door(monkeypatch, RuntimeError("provider down"))
        served = await _serve(RerankPlan(OFF, ON), candidates)
        await books.drain()  # raises nothing
        assert served == list(_ids(candidates))
        assert books.outcomes == [(JevUsage.PASSAGE_RERANK_OBSERVATION, "unavailable")]

    async def test_a_cancellation_is_not_swallowed(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        candidates, _ = _three()
        _door(monkeypatch, asyncio.CancelledError())
        with pytest.raises(asyncio.CancelledError):
            await _serve(RerankPlan(ON, OFF), candidates)

    async def test_no_candidate_asks_nothing(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        door = _door(monkeypatch, DecisionAttempt(outcome="success"))
        assert await _serve(RerankPlan(ON, ON), []) == []
        assert door.asked == [] and books.background == []


def _stored(
    identity: UUID, content: str, space_id: UUID, *, document: UUID | None = None
) -> MagicMock:
    """A stored passage as the repository returns it."""
    chunk = MagicMock()
    chunk.id = identity
    chunk.content = content
    chunk.space_id = space_id
    chunk.chunk_index = 0
    chunk.document_id = document or uuid4()
    chunk.metadata_ = {"original_filename": "notes.md"}
    return chunk


def _capture(monkeypatch: pytest.MonkeyPatch, serve: Any = None) -> dict[str, Any]:
    """Replace the reranking door of the search: what it was offered, and what it serves."""
    offered: dict[str, Any] = {}

    async def rerank(plan: RerankPlan, **kwargs: Any) -> list[UUID]:
        offered.update(kwargs)
        return list(serve(kwargs)) if serve is not None else list(kwargs["shipped"])

    monkeypatch.setattr(rerank_offer, "rerank_or_observe", rerank)
    return offered


def _offered(offered: dict[str, Any]) -> list[tuple[str, int, CandidateRoad]]:
    return [(c.text, c.rank, c.road) for c in offered["candidates"]]


class TestRetrievalWiring:
    """Where the search meets the reranking: what it reads, what it offers, what it serves."""

    async def test_system_retrieval_is_never_reranked_nor_observed(self) -> None:
        chunks = [FakeChunk("A shipped FAQ answer", 0.9)]
        with (
            retrieval_settings(min_score=0.5),
            retrieval_stack(
                chunks, space_id=uuid4(), system=True, rerank=RerankPlan(ON, ON)
            ) as stack,
        ):
            context = await retrieve_rag_context(None, "question", system_only=True)
        stack["rerank_plan"].assert_not_awaited()
        stack["chunk_repo"].similarity_of.assert_not_awaited()
        stack["documents"].assert_not_awaited()
        assert context is not None and [c.content for c in context.chunks] == [
            "A shipped FAQ answer"
        ]

    async def test_the_system_spaces_are_not_reranked_for_an_account_either(self) -> None:
        """A turn names its person when it searches the application's own knowledge: the
        spaces are still nobody's, and no usage is read for them."""
        with (
            retrieval_settings(min_score=0.5),
            retrieval_stack(
                [FakeChunk("A shipped FAQ answer", 0.9)],
                space_id=uuid4(),
                system=True,
                rerank=RerankPlan(ON, ON),
            ) as stack,
        ):
            await retrieve_rag_context(uuid4(), "question", system_only=True)
        stack["rerank_plan"].assert_not_awaited()
        stack["documents"].assert_not_awaited()

    async def test_candidates_beside_the_pool_are_read_only_when_a_usage_asks(self) -> None:
        """Both usages off: the lexical bonus reads one best passage, as before, and
        neither road of candidates costs a read."""
        chunks = [FakeChunk("near words", 0.9, lexical=1.0)]
        with retrieval_settings(min_score=0.5), retrieval_stack(chunks, space_id=uuid4()) as stack:
            await retrieve_rag_context(uuid4(), "question")
        assert stack["lexical"].await_args.kwargs["keep"] == 1
        stack["chunk_repo"].similarity_of.assert_not_awaited()
        stack["documents"].assert_not_awaited()

    async def test_a_reranked_search_offers_its_lexical_candidates_and_serves_the_order(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        space = uuid4()
        semantic = [FakeChunk("near one", 0.9), FakeChunk("near two", 0.8)]
        lexical_only = uuid4()
        offered = _capture(monkeypatch, lambda kwargs: [lexical_only, kwargs["shipped"][1]])
        with (
            retrieval_settings(min_score=0.5),
            retrieval_stack(
                semantic,
                space_id=space,
                rerank=RerankPlan(ON, OFF),
                lexical_best=(semantic[0].chunk_id, lexical_only),
            ) as stack,
        ):
            stack["chunk_repo"].similarity_of.return_value = [
                (_stored(lexical_only, "rare words", space), 0.41)
            ]
            context = await retrieve_rag_context(uuid4(), "question", run_id="turn-run")
        assert stack["lexical"].await_args.kwargs["keep"] == RAG_LEXICAL_CANDIDATES
        assert _offered(offered) == [
            ("near one", 1, ADMITTED),
            ("near two", 2, ADMITTED),
            ("rare words", 1, LEXICAL),
        ]
        assert offered["run_id"] == "turn-run" and offered["limit"] == 5
        assert context is not None
        assert [(c.content, c.score) for c in context.chunks] == [
            ("rare words", 0.41),
            ("near two", 0.8),
        ]
        assert context.total_results == 2  # what the order holds, before the limit

    async def test_a_reranked_search_reads_the_first_documents_of_its_admitted_passages(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The first two documents, in the order of similarity; the passages the search
        already holds — admitted, or lexical candidates — are named so none comes back.
        What is read is offered after the two other roads, and served when JEV keeps it."""
        space, owner = uuid4(), uuid4()
        first, second, third = uuid4(), uuid4(), uuid4()
        semantic = [
            FakeChunk("first opening", 0.9, document_id=first),
            FakeChunk("second opening", 0.85, document_id=second),
            FakeChunk("first again", 0.8, document_id=first),
            FakeChunk("third opening", 0.7, document_id=third),
        ]
        lexical_only, in_document = uuid4(), uuid4()
        offered = _capture(monkeypatch, lambda kwargs: [in_document, *kwargs["shipped"]])
        with (
            retrieval_settings(min_score=0.5),
            retrieval_stack(
                semantic, space_id=space, rerank=RerankPlan(ON, OFF), lexical_best=(lexical_only,)
            ) as stack,
        ):
            stack["chunk_repo"].similarity_of.return_value = [
                (_stored(lexical_only, "rare words", space), 0.41)
            ]
            stack["documents"].return_value = [
                (_stored(in_document, "the passage that answers", space, document=first), 0.55)
            ]
            context = await retrieve_rag_context(owner, "question")
        read = stack["documents"].await_args.kwargs
        assert read["documents"] == [first, second]
        assert len(read["documents"]) == RAG_DOCUMENT_CANDIDATE_DOCUMENTS
        assert read["held"] == {*(chunk.chunk_id for chunk in semantic), lexical_only}
        assert read["per_document"] == RAG_DOCUMENT_CANDIDATES_PER_DOCUMENT
        assert (read["user_id"], read["space_ids"]) == (owner, [space])
        assert read["model"] == "stored-embedding-model" and read["vector"] == [0.1] * 8
        assert _offered(offered)[-2:] == [
            ("rare words", 1, LEXICAL),
            ("the passage that answers", 1, DOCUMENT),
        ]
        assert context is not None
        assert [(c.content, c.score, c.document_id) for c in context.chunks][:1] == [
            ("the passage that answers", 0.55, str(first))
        ]

    @pytest.mark.parametrize(
        ("order", "limit", "budget", "returned"),
        [
            pytest.param(("rare", "near", "far", "admitted"), 5, 100_000, 2, id="both returned"),
            pytest.param(("rare", "near", "far", "admitted"), 5, 2_000, 1, id="past the budget"),
            pytest.param(("rare", "near", "far", "admitted"), 2, 100_000, 1, id="past the limit"),
            pytest.param(("admitted", "rare"), 5, 100_000, 0, id="none kept"),
        ],
    )
    async def test_the_search_line_counts_the_document_candidates_it_returns(
        self,
        monkeypatch: pytest.MonkeyPatch,
        order: tuple[str, ...],
        limit: int,
        budget: int,
        returned: int,
    ) -> None:
        """What reached the answer, not what the reranking placed: one it placed past the
        limit, or past the text budget, was never shown. A lexical candidate is no document
        one, nor is an admitted passage."""
        space, document = uuid4(), uuid4()
        admitted = FakeChunk("the admitted passage", 0.9, document_id=document)
        ids = {"admitted": admitted.chunk_id, "rare": uuid4(), "near": uuid4(), "far": uuid4()}
        _capture(monkeypatch, lambda kwargs: [ids[name] for name in order])
        with (
            retrieval_settings(min_score=0.5, limit=limit, max_context_tokens=budget),
            retrieval_stack(
                [admitted], space_id=space, rerank=RerankPlan(ON, OFF), lexical_best=(ids["rare"],)
            ) as stack,
            capture_logs() as logs,
        ):
            stack["chunk_repo"].similarity_of.return_value = [
                (_stored(ids["rare"], "rare words", space), 0.41)
            ]
            stack["documents"].return_value = [
                (_stored(ids["near"], "a near passage", space, document=document), 0.55),
                (_stored(ids["far"], "a long passage " * 1_500, space, document=document), 0.5),
            ]
            await retrieve_rag_context(uuid4(), "question")
        (complete,) = [entry for entry in logs if entry["event"] == "rag_retrieval_complete"]
        assert complete["document_candidates_returned"] == returned

    async def test_no_admitted_passage_reads_no_document(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _capture(monkeypatch)
        with (
            retrieval_settings(min_score=0.95),
            retrieval_stack(
                [FakeChunk("under the gate", 0.4)], space_id=uuid4(), rerank=RerankPlan(ON, OFF)
            ) as stack,
        ):
            await retrieve_rag_context(uuid4(), "question")
        stack["documents"].assert_not_awaited()

    @pytest.mark.parametrize("step", ["passages", "messages"])
    @pytest.mark.parametrize("road", [LEXICAL, DOCUMENT])
    async def test_a_road_whose_read_fails_costs_the_search_that_road_alone(
        self, monkeypatch: pytest.MonkeyPatch, road: CandidateRoad, step: str
    ) -> None:
        """An enrichment, whichever of its reads fails (the passages, or the message each
        mail passage comes from): the search is served, the other road is still offered,
        and the log says the road and the error's type alone (an SQL error's text quotes
        the question's vector)."""
        space, lexical_only = uuid4(), uuid4()
        offered = _capture(monkeypatch)
        refused = RuntimeError("vector [0.1, 0.1] refused")
        with (
            retrieval_settings(min_score=0.5),
            retrieval_stack(
                [FakeChunk("near one", 0.9)],
                space_id=space,
                rerank=RerankPlan(ON, OFF),
                lexical_best=(lexical_only,),
            ) as stack,
            capture_logs() as logs,
        ):
            reads = {LEXICAL: stack["chunk_repo"].similarity_of, DOCUMENT: stack["documents"]}
            reads[LEXICAL].return_value = [(_stored(lexical_only, "rare words", space), 0.41)]
            reads[DOCUMENT].return_value = [(_stored(uuid4(), "a later passage", space), 0.55)]
            if step == "passages":
                reads[road].side_effect = refused
            else:  # asked of the admitted passages, then of each road's
                answers: dict[CandidateRoad, Any] = {LEXICAL: set(), DOCUMENT: set(), road: refused}
                stack["chunk_repo"].mail_document_ids.side_effect = [set(), *answers.values()]
            context = await retrieve_rag_context(uuid4(), "question")
        assert context is not None and [c.content for c in context.chunks] == ["near one"]
        kept = {LEXICAL: ("a later passage", 1, DOCUMENT), DOCUMENT: ("rare words", 1, LEXICAL)}
        assert _offered(offered) == [("near one", 1, ADMITTED), kept[road]]
        failed = [entry for entry in logs if entry["event"] == "rag_rerank_candidates_failed"]
        assert [(e["log_level"], e["road"], e["error_type"]) for e in failed] == [
            ("warning", road.value, "RuntimeError")
        ]
        assert "refused" not in str(logs)

    async def test_the_document_candidates_are_labelled_and_counted_as_the_others_are(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A candidate of a followed mail thread names its message like any passage, and
        the sizes the coverage reads know its document."""
        space, document, in_document = uuid4(), uuid4(), uuid4()
        _capture(monkeypatch)
        with (
            retrieval_settings(min_score=0.5),
            retrieval_stack(
                [FakeChunk("thread opening", 0.9, document_id=document)],
                space_id=space,
                rerank=RerankPlan(ON, OFF),
            ) as stack,
        ):
            stack["documents"].return_value = [
                (_stored(in_document, "a later message", space, document=document), 0.5)
            ]
            await retrieve_rag_context(uuid4(), "question")
        labelled = [call.args[0] for call in stack["chunk_repo"].mail_document_ids.await_args_list]
        assert labelled == [{document}, {document}]  # the admitted passages, then the candidates
        counted = [passage.content for passage in stack["sizes"].await_args.args[2]]
        assert counted == ["thread opening", "a later message"]

    @pytest.mark.parametrize(
        ("declared", "told"),
        [(None, False), (False, False), (True, True)],
        ids=["says nothing", "asked for", "added unasked"],
    )
    async def test_only_a_context_added_unasked_may_lose_a_passage(
        self, monkeypatch: pytest.MonkeyPatch, declared: bool | None, told: bool
    ) -> None:
        """A search says nothing and loses no passage; the documents a message is given on
        its own declare themselves, and the reranking may leave out what does not serve it."""
        offered = _capture(monkeypatch)
        with (
            retrieval_settings(min_score=0.5),
            retrieval_stack(
                [FakeChunk("near one", 0.9)], space_id=uuid4(), rerank=RerankPlan(ON, OFF)
            ),
        ):
            if declared is None:
                await retrieve_rag_context(uuid4(), "question")
            else:
                await retrieve_rag_context(uuid4(), "question", unasked=declared)
        assert offered["unasked"] is told

    async def test_a_search_asked_for_serves_the_passages_under_the_floor(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """From the search to the passages served, the real reader between: asked for, the
        search serves both passages; added unasked, the floor leaves the second out."""
        semantic = [FakeChunk("serves the answer", 0.9), FakeChunk("beside the point", 0.8)]
        _door(monkeypatch, _attempt({"p01": (0.9, 0.9), "p02": (0.1, 0.1)}))
        served: dict[bool, list[str]] = {}
        for unasked in (False, True):
            with (
                retrieval_settings(min_score=0.5),
                retrieval_stack(semantic, space_id=uuid4(), rerank=RerankPlan(ON, OFF)),
            ):
                context = await retrieve_rag_context(uuid4(), "question", unasked=unasked)
            served[unasked] = [chunk.content for chunk in context.chunks] if context else []
        assert served == {
            False: ["serves the answer", "beside the point"],
            True: ["serves the answer"],
        }

    @pytest.mark.parametrize(
        ("judged", "limit", "unasked", "shown", "matched"),
        [
            pytest.param((0.9, 0.9), 5, False, 5, 7, id="let in"),
            pytest.param((0.9, 0.9), 5, True, 5, 7, id="let in, unasked"),
            pytest.param((0.1, 0.4), 4, False, 4, 7, id="let in under the ones shown"),
            pytest.param((0.9, 0.1), 5, False, 5, 5, id="under the floor"),
            pytest.param((0.9, 0.1), 5, True, 4, 5, id="under the floor, unasked"),
        ],
    )
    async def test_a_result_counts_as_matched_the_candidates_the_floor_let_in(
        self,
        monkeypatch: pytest.MonkeyPatch,
        books: _Books,
        judged: tuple[float, float],
        limit: int,
        unasked: bool,
        shown: int,
        matched: int,
    ) -> None:
        """Five passages admitted, the last of little use, and a candidate on each other
        road. The ones the floor lets in matched too, served or not: a result that leaves
        passages out says so, never that it shows all that matched."""
        space, lexical_only = uuid4(), uuid4()
        asked = {f"p{number:02d}": (0.5, 0.5) for number in range(1, 5)}
        asked |= {"p05": (0.1, 0.1), "p06": judged, "p07": judged}
        _door(monkeypatch, _attempt(asked))
        with (
            retrieval_settings(min_score=0.5, limit=limit),
            retrieval_stack(
                [FakeChunk(f"admitted {n}", 0.95 - n / 100) for n in range(5)],
                space_id=space,
                rerank=RerankPlan(ON, OFF),
                lexical_best=(lexical_only,),
            ) as stack,
        ):
            stack["chunk_repo"].similarity_of.return_value = [
                (_stored(lexical_only, "rare words", space), 0.41)
            ]
            stack["documents"].return_value = [(_stored(uuid4(), "a later passage", space), 0.55)]
            context = await retrieve_rag_context(uuid4(), "question", unasked=unasked)
        assert context is not None and context.coverage is not None
        assert (context.coverage.shown, context.coverage.matched) == (shown, matched)
        assert context.coverage.partial is (shown < matched)

    async def test_a_search_asked_for_more_than_jev_reads_serves_what_it_was_asked_for(
        self, monkeypatch: pytest.MonkeyPatch, books: _Books
    ) -> None:
        """More passages admitted than one request reads, and more asked for. Asked for, the
        search serves what it was asked for — the ones read, then the next in the shipped
        order — and says how many it holds; added unasked, it serves the ones that earned
        their place."""
        count, limit = MAX + 15, MAX + 5
        semantic = [FakeChunk(f"passage {n:02d}", 0.95 - n / 1000) for n in range(count)]
        _door(monkeypatch, _attempt({f"p{n:02d}": (0.9, 0.9) for n in range(1, MAX + 1)}))
        served: dict[bool, tuple[list[str], int]] = {}
        for unasked in (False, True):
            with (
                retrieval_settings(min_score=0.5),
                retrieval_stack(semantic, space_id=uuid4(), rerank=RerankPlan(ON, OFF)),
            ):
                context = await retrieve_rag_context(
                    uuid4(), "question", limit=limit, unasked=unasked
                )
            assert context is not None
            served[unasked] = ([chunk.content for chunk in context.chunks], context.total_results)
        shipped = [chunk.content for chunk in semantic]
        assert served == {False: (shipped[:limit], count), True: (shipped[:MAX], MAX)}

    async def test_every_passage_declares_the_road_it_came_by(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """However many passages a search admits (several generations, a large limit), each
        is declared admitted with its place in the shipped order; the candidates read
        beside them are counted on their own road."""
        space, lexical_only, in_document = uuid4(), uuid4(), uuid4()
        semantic = [FakeChunk(f"passage {n:03d}", 0.95 - n / 1000) for n in range(120)]
        offered = _capture(monkeypatch)
        with (
            retrieval_settings(min_score=0.5),
            retrieval_stack(
                semantic, space_id=space, rerank=RerankPlan(ON, OFF), lexical_best=(lexical_only,)
            ) as stack,
        ):
            stack["chunk_repo"].similarity_of.return_value = [
                (_stored(lexical_only, "rare words", space), 0.41)
            ]
            stack["documents"].return_value = [(_stored(in_document, "a page", space), 0.5)]
            await retrieve_rag_context(uuid4(), "question")
        assert _offered(offered) == [
            *((chunk.content, rank, ADMITTED) for rank, chunk in enumerate(semantic, start=1)),
            ("rare words", 1, LEXICAL),
            ("a page", 1, DOCUMENT),
        ]

    async def test_two_generations_share_the_candidates_of_each_road_in_turn(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A space serving two embedding generations: each generation's candidates in turn,
        ``RAG_LEXICAL_CANDIDATES`` lexical ones and two documents' worth of the others in
        all — more would take the nearest's places."""
        space = uuid4()
        per_road = RAG_DOCUMENT_CANDIDATES
        first = [uuid4() for _ in range(RAG_LEXICAL_CANDIDATES)]
        second = [uuid4() for _ in range(RAG_LEXICAL_CANDIDATES)]
        names = {identity: f"a{place}" for place, identity in enumerate(first)}
        names |= {identity: f"b{place}" for place, identity in enumerate(second)}
        bests = iter([first, second])
        pages = iter(["c", "d"])

        async def road(
            db: object, scope: LexicalScope, query: str, candidate_ids: object, *, keep: int
        ) -> LexicalScores:
            return LexicalScores(bonuses={}, best=tuple(next(bests)[:keep]))

        async def similarity(
            chunk_ids: list[UUID], vector: list[float], model: str
        ) -> list[tuple[MagicMock, float]]:
            return [(_stored(identity, names[identity], space), 0.3) for identity in chunk_ids]

        async def nearest(db: object, **kwargs: Any) -> list[tuple[MagicMock, float]]:
            page = next(pages)
            return [(_stored(uuid4(), f"{page}{place}", space), 0.3) for place in range(per_road)]

        offered = _capture(monkeypatch)
        with (
            retrieval_settings(min_score=0.5),
            retrieval_stack(
                [FakeChunk("near one", 0.9)], space_id=space, rerank=RerankPlan(ON, OFF)
            ) as stack,
        ):
            stack["generation_repo"].stored_generations.return_value = {
                space: [
                    EmbeddingGeneration(model="model-a", dimensions=8),
                    EmbeddingGeneration(model="model-b", dimensions=8),
                ]
            }
            found = stack["chunk_repo"].search_by_similarity.return_value
            stack["chunk_repo"].search_by_similarity.side_effect = [found, found]
            stack["chunk_repo"].similarity_of.side_effect = similarity
            stack["documents"].side_effect = nearest
            monkeypatch.setattr(retrieval, "score_lexical", road)
            await retrieve_rag_context(uuid4(), "question")
        on_road = {
            road_: [c.text for c in offered["candidates"] if c.road is road_]
            for road_ in (LEXICAL, DOCUMENT)
        }
        assert on_road[LEXICAL] == ["a0", "b0", "a1", "b1", "a2", "b2", "a3", "b3", "a4", "b4"]
        assert on_road[DOCUMENT] == ["c0", "d0", "c1", "d1", "c2", "d2", "c3", "d3", "c4", "d4"]
