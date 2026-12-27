"""The retrieval bench's pure parts: the cut, the gold, the lexical road, the couples.

The bench (``scripts/rag_bench``) replays the knowledge spaces' retrieval on the public
documentation frozen on 2026-12-18. What it measures is only worth what these parts are:
the corpus cut as the spaces cut, the gold held to the questions' quoted evidence, the
lexical candidates scored by the product's own rare-word formula, and the couples a
reranker judges built from all three. Fake data only; nothing paid, nothing on disk.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from scripts.rag_bench.common import (
    DOCUMENT_RANK_BASE,
    LEXICAL_RANK_BASE,
    gold_of,
    questions_of,
    road_of,
)
from scripts.rag_bench.corpus import language_of, passages_of
from scripts.rag_bench.pairs import (
    BenchError,
    LexicalIndex,
    Reading,
    check_gold,
    hidden_twins,
    members_of,
    pairs_of,
    readings,
    search_of,
)
from src.core.constants import (
    RAG_DOCUMENT_CANDIDATES_PER_DOCUMENT,
    RAG_LEXICAL_RARE_FLOOR,
    RAG_SEMANTIC_POOL_FACTOR,
)
from src.domains.rag_spaces.lexical import rare_weight
from src.domains.rag_spaces.processing import split_into_passages

pytestmark = pytest.mark.unit

FRENCH = "Le document décrit la règle pour les espaces, avec une note qui est dans la page. " * 4
ENGLISH = "The rule of the spaces is written for the reader and the page that is kept. " * 4


def _document() -> str:
    first = "# Spaces guide\n\n" + "Opening words about the guide and the spaces. " * 12
    second = "\n\n## Reading documents\n\n" + "How a document is read, page by page, whole. " * 30
    return first + second


class TestCorpus:
    def test_a_document_is_cut_as_the_spaces_cut(self) -> None:
        text = _document()
        rows = passages_of(text, "docs/guide.md", None, max_passages=500)
        assert [row["text"] for row in rows] == split_into_passages(text)
        assert [row["id"] for row in rows] == [f"docs/guide.md#{i}" for i in range(len(rows))]
        assert all(row["total"] == len(rows) and row["title"] == "Spaces guide" for row in rows)

    def test_each_passage_names_the_heading_it_starts_under(self) -> None:
        rows = passages_of(_document(), "docs/guide.md", None, max_passages=500)
        assert rows[0]["section"] == "Spaces guide"
        assert rows[-1]["section"] == "Reading documents"

    def test_a_document_past_the_spaces_limit_is_left_out(self) -> None:
        """As the spaces refuse it: a measure of what a person could have indexed."""
        text = _document()
        assert passages_of(text, "docs/guide.md", None, max_passages=1) == []

    @pytest.mark.parametrize(
        ("text", "hint", "language"),
        [
            (FRENCH, None, "fr"),
            (ENGLISH, None, "en"),
            ("1 2 3", None, "other"),
            (ENGLISH, "zh", "zh"),
        ],
    )
    def test_the_language_is_the_file_name_s_or_the_text_s(
        self, text: str, hint: str | None, language: str
    ) -> None:
        assert language_of(text, hint) == language


class TestFrozenData:
    @pytest.mark.parametrize("corpus", ["main", "fresh"])
    def test_every_question_has_its_gold(self, corpus: str) -> None:
        questions = questions_of(corpus)
        gold = gold_of(corpus)
        assert [question["qid"] for question in questions] == list(gold)
        assert all(question["corpus"] == corpus for question in questions)

    def test_the_frozen_bench_holds_the_measured_questions(self) -> None:
        """434 on the documentation (237 content, 77 anchored, 60 identifiers, 60 off topic), 125 fresh."""
        kinds = [question["kind"] for question in questions_of("main")]
        assert (kinds.count("content"), kinds.count("anchored")) == (237, 77)
        assert (kinds.count("exact"), kinds.count("offtopic")) == (60, 60)
        assert len(questions_of("fresh")) == 125


def _corpus() -> list[dict[str, object]]:
    texts = [
        "alpha beta gamma",
        "delta epsilon zeta, the answer to the alpha question",
        "eta theta iota",
        "kappa lambda mu",
        "alpha nu xi",
        "omicron pi rho",
    ]
    return [
        {
            "id": f"doc{i // 2}.md#{i % 2}",
            "doc": f"doc{i // 2}.md",
            "lang": "en",
            "title": "T",
            "text": t,
        }
        for i, t in enumerate(texts)
    ]


class TestGold:
    def test_gold_that_holds_its_evidence_passes(self) -> None:
        questions = [
            {"qid": "q1", "kind": "content", "evidence": "the answer  to the\nalpha question"}
        ]
        check_gold(_corpus(), questions, {"q1": ["doc0.md#1"]})

    def test_a_gold_passage_the_corpus_lacks_is_refused(self) -> None:
        questions = [{"qid": "q1", "kind": "content", "evidence": "the answer"}]
        with pytest.raises(BenchError, match="1 gold passage"):
            check_gold(_corpus(), questions, {"q1": ["doc9.md#0"]})

    def test_gold_that_lost_its_evidence_is_refused(self) -> None:
        """A corpus rebuilt from another commit, or cut otherwise, is not the 18/12 bench."""
        questions = [{"qid": "q1", "kind": "content", "evidence": "a sentence nobody wrote"}]
        with pytest.raises(BenchError, match="1 question"):
            check_gold(_corpus(), questions, {"q1": ["doc0.md#1"]})

    def test_an_identifier_question_holds_its_identifier(self) -> None:
        questions = [{"qid": "x1", "kind": "exact", "token": "omicron"}]
        check_gold(_corpus(), questions, {"x1": ["doc2.md#1"]})
        with pytest.raises(BenchError):
            check_gold(_corpus(), questions, {"x1": ["doc0.md#0"]})

    def test_an_off_topic_message_has_no_gold(self) -> None:
        check_gold(_corpus(), [{"qid": "o1", "kind": "offtopic"}], {"o1": []})


class TestLexicalIndex:
    def test_a_passage_scores_the_weights_of_the_rare_words_it_holds(self) -> None:
        index = LexicalIndex([str(row["text"]) for row in _corpus()])
        scores = index.scores("Which alpha answer?")
        n = len(_corpus())
        assert scores[1] == pytest.approx(rare_weight(n, 3) + rare_weight(n, 1))
        assert scores[0] == scores[4] == pytest.approx(rare_weight(n, 3))
        assert scores[2] == 0.0

    def test_a_word_past_the_rare_cut_weighs_nothing(self) -> None:
        """The product's cut: past max(5 %, floor) of the scope, a word is ordinary."""
        size = RAG_LEXICAL_RARE_FLOOR + 10
        texts = [f"common filler{i}" for i in range(size)]
        texts[3] += " scarce"
        index = LexicalIndex(texts)
        scores = index.scores("common scarce")
        assert scores[3] == pytest.approx(rare_weight(size, 1))
        assert scores[4] == 0.0
        assert math.isclose(sum(scores), rare_weight(size, 1))

    def test_a_masked_passage_is_never_a_candidate(self) -> None:
        index = LexicalIndex([str(row["text"]) for row in _corpus()])
        masked = np.array([False, True, False, False, False, False])
        assert index.scores("alpha answer", masked=masked)[1] == 0.0


class TestHiddenTwins:
    def test_a_guide_in_another_language_is_set_aside(self) -> None:
        corpus = [
            {"doc": "apps/web/src/data/guides/how.fr.md", "lang": "fr"},
            {"doc": "apps/web/src/data/guides/how.en.md", "lang": "en"},
            {"doc": "docs/guide.md", "lang": "en"},
        ]
        assert hidden_twins(corpus, "fr").tolist() == [False, True, False]

    def test_a_corpus_without_guides_hides_nothing(self) -> None:
        corpus = [{"doc": "docs/a.md", "lang": "en"}, {"doc": "docs/b.md", "lang": "fr"}]
        assert hidden_twins(corpus, "fr").tolist() == [False, False]


class TestPairs:
    def test_the_couples_are_the_nearest_then_the_lexical_ones_the_semantic_road_missed(
        self,
    ) -> None:
        corpus = _corpus()
        vectors = np.eye(6, dtype=np.float32)
        question = {"qid": "q1", "kind": "content", "lang": "en", "split": "holdout",
                    "question": "the alpha answer"}  # fmt: skip
        nearest_to_zero = np.array([[1.0, 0.0, 0.2, 0.1, 0.0, 0.0]], dtype=np.float32)
        (reading,) = readings(
            corpus, vectors, [question], nearest_to_zero, {"q1": ["doc0.md#1"]}
        )  # fmt: skip
        rows = pairs_of(corpus, reading, depth=3, pool=2, lexical=3)
        nearest = [row for row in rows if row.get("src") != "lex"]
        assert [row["pid"] for row in nearest] == ["doc0.md#0", "doc1.md#0", "doc1.md#1"]
        assert [row["rank"] for row in nearest] == [1, 2, 3]
        lexical = [row for row in rows if row.get("src") == "lex"]
        # The lexical best are #0#1 (three rare words), then #0#0 and #2#0 (one, a tie kept in
        # corpus order): #0#0 is already among the two nearest, so it is not proposed twice.
        assert [(row["pid"], row["rank"]) for row in lexical] == [
            ("doc0.md#1", 101),
            ("doc2.md#0", 103),
        ]
        assert [row["gold"] for row in lexical] == [True, False]
        assert all(row["question"] == "the alpha answer" for row in rows)

    def test_an_off_topic_message_gets_its_nearest_and_no_gold(self) -> None:
        corpus = _corpus()
        (reading,) = readings(
            corpus, np.eye(6, dtype=np.float32),
            [{"qid": "o1", "kind": "offtopic", "lang": "en", "split": "holdout", "question": "Hello!"}],
            np.ones((1, 6), dtype=np.float32), {"o1": []},
        )  # fmt: skip
        rows = pairs_of(corpus, reading, depth=2, pool=2, lexical=2)
        assert len(rows) == 2 and not any(row["gold"] for row in rows)


class TestSearches:
    """What the product offers a reranking for one search: three roads, each passage once."""

    @staticmethod
    def _reading(similarity: list[float], words: list[float]) -> Reading:
        question = {"qid": "q1", "kind": "anchored", "lang": "en", "split": "holdout",
                    "question": "What does the first report say?"}  # fmt: skip
        return Reading(question, {"a.md#6"}, np.array(similarity), np.array(words))

    @staticmethod
    def _papers(*sizes: int) -> list[dict[str, object]]:
        return [
            {"id": f"{name}.md#{index}", "doc": f"{name}.md", "text": f"{name} {index}"}
            for name, size in zip("abcd", sizes, strict=False)
            for index in range(size)
        ]

    def test_the_three_roads_are_the_product_s(self) -> None:
        """Document a holds eight passages, b two, c two. The pool of a search of one is
        the three nearest at or above the admission score, in the shipped order: c#0's rare
        word lifts it past b#0. The lexical best the pool does not hold follows; then the
        nearest passages of the FIRST two documents, a and b, that neither road holds — the
        answer, a#6, among them."""
        corpus = self._papers(8, 2, 2)
        reading = self._reading(
            [0.90, 0.10, 0.20, 0.30, 0.40, 0.45, 0.50, 0.05, 0.70, 0.35, 0.69, 0.15],
            [0.0, 0.0, 0.0, 0.0, 2.0, 0.0, 0.0, 0.0, 0.0, 0.0, 4.0, 0.0],
        )
        search = search_of(
            corpus, members_of(corpus), reading, 1, min_score=0.62, bonus_weight=0.05
        )
        assert RAG_SEMANTIC_POOL_FACTOR == 3 and RAG_DOCUMENT_CANDIDATES_PER_DOCUMENT == 5
        assert [(passage["pid"], *road_of(passage["rank"])) for passage in search["offered"]] == [
            ("a.md#0", "admitted", 1),
            ("c.md#0", "admitted", 2),
            ("b.md#0", "admitted", 3),
            ("a.md#4", "lexical", 1),
            ("a.md#6", "document", 1),
            ("a.md#5", "document", 2),
            ("a.md#3", "document", 3),
            ("a.md#2", "document", 4),
            ("a.md#1", "document", 5),
            ("b.md#1", "document", 6),
        ]
        assert [passage["pid"] for passage in search["offered"] if passage["gold"]] == ["a.md#6"]
        assert (search["qid"], search["limit"]) == ("q1", 1)

    def test_no_admitted_passage_offers_the_lexical_ones_alone(self) -> None:
        corpus = self._papers(3)
        reading = self._reading([0.5, 0.4, 0.3], [0.0, 1.0, 0.0])
        search = search_of(
            corpus, members_of(corpus), reading, 5, min_score=0.62, bonus_weight=0.05
        )
        assert [(p["pid"], p["rank"]) for p in search["offered"]] == [
            ("a.md#1", LEXICAL_RANK_BASE + 1)
        ]

    def test_a_rank_says_its_road(self) -> None:
        assert road_of(7) == ("admitted", 7)
        assert road_of(LEXICAL_RANK_BASE + 1) == ("lexical", 1)
        assert road_of(DOCUMENT_RANK_BASE + 10) == ("document", 10)
