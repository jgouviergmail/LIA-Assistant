"""Free step: the question-passage couples a reranker judges, as production would propose them.

For each frozen question of a corpus: its ``DEPTH`` nearest passages by exact cosine (the
spaces read an approximate index: a stated difference), then the best
``RAG_LEXICAL_CANDIDATES`` passages of the product's lexical road that the semantic pool
(``rag_spaces_retrieval_limit × RAG_SEMANTIC_POOL_FACTOR``) does not already hold. The
lexical road is the product's own arithmetic (``rag_spaces/lexical``: the question's
terms, the rare cut, the weights), the whole corpus being one scope. The gold is the
frozen one, first held to the questions' quoted evidence: a corpus rebuilt otherwise is
refused, never measured. A public guide exists in six languages, so its twins in another
language than the question's are set aside, as on 2026-12-18.

Since 2026-12-24 (plan ``2026-12-24-veille-hindsight-plan.md``, lot 1) the step also writes
what the product offers a reranking for a whole search of five and of ten passages: the
admitted pool in the shipped order, the lexical candidates beside it and the nearest
passages of its first documents (``search_of``).

Reads the searched corpora's ``corpus_<name>.jsonl`` and ``emb_<name>.npy`` (the fresh
questions search the documentation AND the guides, ``SEARCHED``), and the questions'
``qvec_<corpus>.npy`` and ``qids_<corpus>.json`` (``scripts.rag_bench.corpus`` and
``.embed`` write them); writes ``jev_pairs_<corpus>.jsonl`` and
``jev_searches_<corpus>.jsonl``, read by ``scripts/jev_practices/experiments/rerank.py``.

    python -m scripts.rag_bench.pairs main|fresh
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import numpy as np
import numpy.typing as npt
import structlog

from scripts.rag_bench.common import (
    CORPORA,
    DATA,
    DOCUMENT_RANK_BASE,
    LEXICAL_RANK_BASE,
    gold_of,
    questions_of,
    read_jsonl,
    write_jsonl,
)
from src.core.config import settings
from src.core.constants import (
    RAG_DOCUMENT_CANDIDATE_DOCUMENTS,
    RAG_DOCUMENT_CANDIDATES_PER_DOCUMENT,
    RAG_LEXICAL_CANDIDATES,
    RAG_SEMANTIC_POOL_FACTOR,
)
from src.domains.rag_spaces.document_candidates import best_documents
from src.domains.rag_spaces.lexical import rare_cap, rare_weight
from src.domains.rag_spaces.lexical_terms import lexical_terms, query_terms

logger = structlog.get_logger(__name__)

#: The nearest passages of each question a reranker may judge: the pool and the next ones
#: (the 18/12 experiment's ``pair_deep`` variant reads ranks past the pool).
DEPTH: Final = 30
#: The searches a reranking is asked of: the context a message is given, and the most
#: passages a turn may ask for (``documents_tools``).
SEARCH_LIMITS: Final = (5, 10)
#: The passages each corpus's questions are asked of: the fresh questions meet the whole
#: documentation beside the guides (the 2026-12-18 « all » bench), so their distractors
#: are a real space's, not the guides' alone.
SEARCHED: Final = {"main": ("main",), "fresh": ("main", "fresh")}
_GUIDES: Final = "/data/guides/"
_EVIDENCE_KINDS: Final = frozenset({"content", "anchored"})

Floats = npt.NDArray[np.float64]
Mask = npt.NDArray[np.bool_]


class BenchError(Exception):
    """The bench's inputs disagree with one another: nothing is written."""


def _squash(text: str) -> str:
    return " ".join(text.split())


def check_gold(
    corpus: Sequence[Mapping[str, Any]],
    questions: Sequence[Mapping[str, Any]],
    gold: Mapping[str, Sequence[str]],
) -> None:
    """Hold the frozen gold to this corpus: every passage present, every evidence inside one.

    Args:
        corpus: The rebuilt passages.
        questions: The corpus's frozen questions.
        gold: Each question's right passages.

    Raises:
        BenchError: A gold passage the corpus lacks, or a question whose gold no longer
            holds the evidence its writer quoted (the identifier, for an identifier one).
    """
    texts = {str(row["id"]): _squash(str(row["text"])) for row in corpus}
    absent = sum(1 for ids in gold.values() for pid in ids if pid not in texts)
    if absent:
        raise BenchError(f"{absent} gold passage(s) absent from the corpus: rebuild it")
    lost = 0
    for question in questions:
        kind = question["kind"]
        needle = (
            question.get("evidence")
            if kind in _EVIDENCE_KINDS
            else question.get("token") if kind == "exact" else None
        )
        if needle is None:
            continue
        held = _squash(str(needle))
        if not any(held in texts[pid] for pid in gold[str(question["qid"])]):
            lost += 1
    if lost:
        raise BenchError(f"{lost} question(s) whose gold no longer holds its evidence")


class LexicalIndex:
    """The product's lexical road over a corpus held in memory, the corpus being one scope."""

    def __init__(self, texts: Sequence[str]) -> None:
        """Index each passage's terms as the write door stores them (``lexical_terms``)."""
        self._size = len(texts)
        postings: defaultdict[str, list[int]] = defaultdict(list)
        for index, text in enumerate(texts):
            for term in lexical_terms(text):
                postings[term].append(index)
        self._postings = dict(postings)

    def scores(self, question: str, *, masked: Mask | None = None) -> Floats:
        """Each passage's score: the weights of the question's rare words it holds.

        Args:
            question: The question.
            masked: Passages set aside (scored 0).

        Returns:
            One score per passage, 0 for a passage holding no rare word of the question.
        """
        scores = np.zeros(self._size, dtype=np.float64)
        cap = rare_cap(self._size)
        for term in query_terms(question):
            holders = self._postings.get(term, [])
            if 1 <= len(holders) <= cap:
                scores[holders] += rare_weight(self._size, len(holders))
        if masked is not None:
            scores[masked] = 0.0
        return scores


def hidden_twins(corpus: Sequence[Mapping[str, Any]], language: str) -> Mask:
    """The public guides written in another language than the question's (set aside)."""
    return np.array(
        [_GUIDES in str(row["doc"]) and row["lang"] != language for row in corpus], dtype=bool
    )


def _best(scores: Floats, keep: int) -> list[int]:
    """The ``keep`` best indices, best first, ties in corpus order."""
    return [int(index) for index in np.argsort(-scores, kind="stable")[:keep]]


def _unit(matrix: npt.NDArray[np.float32]) -> npt.NDArray[np.float32]:
    """Rows scaled to length one, in single precision as on 2026-12-18 (the same neighbours)."""
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    unit: npt.NDArray[np.float32] = (matrix / norms).astype(np.float32)
    return unit


@dataclass(frozen=True, slots=True)
class Reading:
    """One question over a corpus: its right passages, and what each road scores.

    Attributes:
        question: The frozen question.
        right: The passages holding its answer, by identifier.
        similarity: Each passage's cosine with the question; -1 for one set aside.
        words: Each passage's lexical score; 0 for one set aside.
    """

    question: Mapping[str, Any]
    right: set[str]
    similarity: Floats
    words: Floats


def readings(
    corpus: Sequence[Mapping[str, Any]],
    vectors: npt.NDArray[np.float32],
    questions: Sequence[Mapping[str, Any]],
    question_vectors: npt.NDArray[np.float32],
    gold: Mapping[str, Sequence[str]],
) -> Iterator[Reading]:
    """Each question read over the corpus by both roads, one at a time.

    Args:
        corpus: The passages, in the order of ``vectors``.
        vectors: One vector per passage.
        questions: The questions, in the order of ``question_vectors``.
        question_vectors: One vector per question.
        gold: Each question's right passages.

    Yields:
        One reading per question, in their order.
    """
    similarities = _unit(question_vectors) @ _unit(vectors).T
    index = LexicalIndex([str(row["text"]) for row in corpus])
    for position, question in enumerate(questions):
        masked = hidden_twins(corpus, str(question["lang"]))
        similarity = similarities[position].astype(np.float64)
        similarity[masked] = -1.0
        words = index.scores(str(question["question"]), masked=masked)
        yield Reading(question, set(gold[str(question["qid"])]), similarity, words)


def pairs_of(
    corpus: Sequence[Mapping[str, Any]], reading: Reading, *, depth: int, pool: int, lexical: int
) -> list[dict[str, Any]]:
    """The couples a reranker judges for one question: its nearest, then its lexical additions.

    Args:
        corpus: The passages.
        reading: The question read over them.
        depth: How many nearest passages.
        pool: How many of them the semantic search proposes (a lexical candidate among
            them is not proposed twice).
        lexical: How many lexical best are looked at.

    Returns:
        The couples, the nearest by rank, then the lexical additions.
    """
    question, right = reading.question, reading.right
    similarity, words = reading.similarity, reading.words
    nearest = _best(similarity, depth)
    rows = [
        _couple(question, corpus[found], rank, similarity[found], right)
        for rank, found in enumerate(nearest, start=1)
    ]
    proposed = set(nearest[:pool])
    for place, found in enumerate(_best(words, lexical), start=1):
        if words[found] <= 0 or found in proposed:
            continue
        couple = _couple(
            question, corpus[found], LEXICAL_RANK_BASE + place, similarity[found], right
        )
        rows.append({**couple, "src": "lex"})
    return rows


def members_of(corpus: Sequence[Mapping[str, Any]]) -> dict[str, list[int]]:
    """Each document's passages, by index, in corpus order."""
    members: defaultdict[str, list[int]] = defaultdict(list)
    for index, row in enumerate(corpus):
        members[str(row["doc"])].append(index)
    return dict(members)


def search_of(
    corpus: Sequence[Mapping[str, Any]],
    members: Mapping[str, Sequence[int]],
    reading: Reading,
    limit: int,
    *,
    min_score: float,
    bonus_weight: float,
) -> dict[str, Any]:
    """What the product offers a reranking for one search of ``limit`` passages.

    The three roads of ``rag_spaces/retrieval``: the pool at or above the admission score
    in the shipped order (similarity plus the bounded lexical bonus), the lexical best it
    does not hold, and the nearest passages of its first documents that neither holds.
    How ONE request places them is the product's to say (``jev_rerank.rerank_request``).

    Args:
        corpus: The passages.
        members: Each document's passages (``members_of``).
        reading: The question read over them.
        limit: How many passages the search serves.
        min_score: The admission score.
        bonus_weight: The lexical bonus's weight.

    Returns:
        The question's fields, ``limit``, and ``offered``: each passage once, its road
        said by its rank (``common.road_of``).
    """
    similarity, words = reading.similarity, reading.words
    nearest = [
        index
        for index in _best(similarity, limit * RAG_SEMANTIC_POOL_FACTOR)
        if similarity[index] >= min_score
    ]
    spoken = [index for index in _best(words, RAG_LEXICAL_CANDIDATES) if words[index] > 0]
    top = words[spoken[0]] if spoken else 1.0
    shipped = sorted(
        nearest, key=lambda index: -(similarity[index] + bonus_weight * words[index] / top)
    )
    held = set(shipped)
    lexical = [index for index in spoken if index not in held]
    held.update(lexical)
    pages: list[int] = []
    for document in best_documents(
        (str(corpus[index]["doc"]) for index in nearest), RAG_DOCUMENT_CANDIDATE_DOCUMENTS
    ):
        ranked = sorted(members[document], key=lambda index: -similarity[index])
        fresh = [index for index in ranked if index not in held]
        pages += fresh[:RAG_DOCUMENT_CANDIDATES_PER_DOCUMENT]
    roads = ((0, shipped), (LEXICAL_RANK_BASE, lexical), (DOCUMENT_RANK_BASE, pages))
    question = reading.question
    return {
        **{key: question[key] for key in ("qid", "kind", "lang", "split", "question")},
        "limit": limit,
        "offered": [
            {
                "pid": corpus[index]["id"],
                "rank": base + place,
                "cos": round(float(similarity[index]), 4),
                "gold": str(corpus[index]["id"]) in reading.right,
                "text": corpus[index]["text"],
            }
            for base, road in roads
            for place, index in enumerate(road, start=1)
        ],
    }


def _couple(
    question: Mapping[str, Any],
    passage: Mapping[str, Any],
    rank: int,
    cosine: float,
    right: set[str],
) -> dict[str, Any]:
    return {
        "qid": question["qid"],
        "kind": question["kind"],
        "lang": question["lang"],
        "split": question["split"],
        "question": question["question"],
        "pid": passage["id"],
        "rank": rank,
        "cos": round(float(cosine), 4),
        "gold": str(passage["id"]) in right,
        "title": passage["title"],
        "text": passage["text"],
    }


def main(argv: list[str] | None = None) -> int:
    """Build a corpus's couples from the files the earlier steps wrote.

    Args:
        argv: The arguments (the corpus), the process's own when None.

    Returns:
        The exit status: 1 when the inputs disagree.
    """
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("corpus", choices=CORPORA)
    args = parser.parse_args(argv)
    searched = SEARCHED[args.corpus]
    corpus = [row for name in searched for row in read_jsonl(DATA / f"corpus_{name}.jsonl")]
    vectors = np.vstack([np.load(DATA / f"emb_{name}.npy") for name in searched]).astype(np.float32)
    question_vectors = np.load(DATA / f"qvec_{args.corpus}.npy").astype(np.float32)
    order: list[str] = json.loads((DATA / f"qids_{args.corpus}.json").read_text(encoding="utf-8"))
    by_qid = {str(row["qid"]): row for row in questions_of(args.corpus)}
    gold = gold_of(args.corpus)
    try:
        if vectors.shape[0] != len(corpus) or question_vectors.shape[0] != len(order):
            raise BenchError("vectors and texts disagree: run the embedding step again")
        if set(order) != set(by_qid):
            raise BenchError("the embedded questions are not the frozen ones")
        questions = [by_qid[qid] for qid in order]
        check_gold(corpus, questions, gold)
    except BenchError as error:
        logger.error("rag_bench_pairs_refused", corpus=args.corpus, reason=str(error))
        return 1
    pool = settings.rag_spaces_retrieval_limit * RAG_SEMANTIC_POOL_FACTOR
    members = members_of(corpus)
    rows: list[dict[str, Any]] = []
    searches: list[dict[str, Any]] = []
    for reading in readings(corpus, vectors, questions, question_vectors, gold):
        rows += pairs_of(corpus, reading, depth=DEPTH, pool=pool, lexical=RAG_LEXICAL_CANDIDATES)
        searches += [
            search_of(
                corpus,
                members,
                reading,
                limit,
                min_score=settings.rag_spaces_retrieval_min_score,
                bonus_weight=settings.rag_spaces_bm25_bonus_weight,
            )
            for limit in SEARCH_LIMITS
        ]
    write_jsonl(DATA / f"jev_pairs_{args.corpus}.jsonl", rows)
    write_jsonl(DATA / f"jev_searches_{args.corpus}.jsonl", searches)
    sources = Counter(str(row.get("src", "near")) for row in rows)
    logger.info(
        "rag_bench_pairs_built",
        corpus=args.corpus,
        questions=len(questions),
        couples=len(rows),
        nearest=sources["near"],
        lexical=sources["lex"],
        lexical_gold=sum(1 for row in rows if row.get("src") == "lex" and row["gold"]),
        searches=len(searches),
        searches_offered_gold={
            limit: sum(
                any(passage["gold"] for passage in search["offered"])
                for search in searches
                if search["limit"] == limit
            )
            for limit in SEARCH_LIMITS
        },
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
