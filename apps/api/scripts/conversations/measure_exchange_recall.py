"""Measure the similarity that tells an exchange worth recalling from the others (ADR-417).

A MEASUREMENT, never a gate. A turn recalls the earlier exchanges whose vector is close
to the vector of what the person now says — two vectors the same door computes the same
way (``get_or_compute_embedding``). Two bounds decide what comes back, and both are a
property of that door on real sentences, in every language of the application: they are
measured here, never deduced.

- The FLOOR (``EXCHANGE_RECALL_MIN_SCORE``) separates « the person speaks of it again »
  from « nothing to do with it » — and, as far as a similarity can, from « another
  subject said in the same form ».
- The CEILING (``EXCHANGE_RECALL_SAME_REQUEST_SCORE``) separates it from « the same
  request, issued again »: a routine asked once more wants a fresh answer, and the one
  it got last time, read beside the new data, is the stalest thing a turn could recall.

Two readings:

- the corpus (default): ``exchange_recall_corpus.json`` beside this script is INVENTED.
  Each sentence goes ONCE through the production door, as a turn's message does, billed
  to the PROOF account and to no other: under a hundred short sentences, a fraction of
  a cent. It prints where the scores of each kind of pair fall, what a turn would
  recall floor by floor under the shipped ceiling, and the pairs a bound has to choose
  between, with their words.
- ``--stored``: no provider call and no word read. Over the vectors an account's turns
  already kept, how close each message is to its closest OTHER message — how often a
  turn would recall something at each floor. The proof account, unless ``--owner``
  names another one of this instance.

Usage (inside the API container, ``PYTHONPATH=/app``)::

    python -m scripts.conversations.measure_exchange_recall
    python -m scripts.conversations.measure_exchange_recall --stored
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

from src.infrastructure.database.registry import import_all_models

import_all_models()

from sqlalchemy import text  # noqa: E402

from scripts.proof_account import proof_user  # noqa: E402
from src.core.config import settings  # noqa: E402
from src.infrastructure.database.session import get_db_context  # noqa: E402
from src.infrastructure.llm.embedding_context import (  # noqa: E402
    clear_embedding_context,
    set_embedding_context,
)
from src.infrastructure.llm.user_message_embedding import get_or_compute_embedding  # noqa: E402

_CORPUS = Path(__file__).with_name("exchange_recall_corpus.json")
_SESSION = "exchange-recall-measure"
#: What an earlier message is to a probe. « again »: the person speaks of it again;
#: « repeat »: the same request issued again; « adverse »: another subject in the same
#: form; « other »: nothing to do with it.
_KINDS = ("again", "repeat", "adverse", "other")
#: The floors a reading is printed for.
_FLOORS = tuple(round(0.60 + step * 0.02, 2) for step in range(18))
#: The band the floor is chosen in: the pairs on its wrong side are printed with their words.
_BOUNDARY_LOW, _BOUNDARY_HIGH = 0.68, 0.78

#: How close each embedded message of an account is to its closest OTHER message: scores
#: only, bucketed — no word leaves the database.
_STORED = text("""
    WITH closest AS (
        SELECT (
            SELECT max(1 - (said.embedding <=> other.embedding))
            FROM exchange_history AS other
            WHERE other.user_id = said.user_id
              AND other.id <> said.id
              AND other.author = 'person'
              AND other.automated IS FALSE
              AND other.embedding IS NOT NULL
              AND lower(btrim(other.words)) <> lower(btrim(said.words))
        ) AS score
        FROM exchange_history AS said
        WHERE said.user_id = :owner
          AND said.author = 'person'
          AND said.automated IS FALSE
          AND said.embedding IS NOT NULL
    )
    SELECT floor(score * 50) / 50 AS bucket, count(*) AS messages
    FROM closest
    GROUP BY bucket
    ORDER BY bucket DESC NULLS LAST
    """)


@dataclass(frozen=True, slots=True)
class _Pair:
    """A probe beside one earlier message: how close, and what it is to the probe."""

    probe: int
    earlier: int
    kind: str
    score: float


def _cosine(left: list[float], right: list[float]) -> float:
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    norm = math.sqrt(sum(a * a for a in left)) * math.sqrt(sum(b * b for b in right))
    return dot / norm if norm else 0.0


def _quantile(values: list[float], share: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(share * (len(ordered) - 1))))]


async def _embed(sentences: list[str], owner: str) -> list[list[float]]:
    """Each sentence through the production door, billed to the proof account."""
    vectors: list[list[float]] = []
    set_embedding_context(user_id=owner, session_id=_SESSION)
    try:
        for sentence in sentences:
            vector = await get_or_compute_embedding(
                message=sentence, user_id=owner, session_id=_SESSION, is_conversational=True
            )
            if vector is None:
                raise SystemExit(
                    "A sentence got no vector (judged trivial, or the provider failed): "
                    f"{len(sentence)} characters — nothing can be concluded, stopping."
                )
            vectors.append(vector)
    finally:
        clear_embedding_context()
    return vectors


def _kind(earlier_id: str, probe: dict[str, Any]) -> str:
    for kind, declared in (("again", "recalls"), ("repeat", "repeats"), ("adverse", "adverse")):
        if earlier_id in probe.get(declared, ()):
            return kind
    return "other"


def _pairs(corpus: dict[str, Any], vectors: list[list[float]]) -> list[_Pair]:
    earlier = corpus["earlier"]
    said, asked = vectors[: len(earlier)], vectors[len(earlier) :]
    return [
        _Pair(
            probe=index,
            earlier=position,
            kind=_kind(message["id"], probe),
            score=_cosine(asked[index], said[position]),
        )
        for index, probe in enumerate(corpus["probes"])
        for position, message in enumerate(earlier)
    ]


def _print_spread(pairs: list[_Pair]) -> None:
    print("\nWhere the scores fall, by what the earlier message is to the probe")
    print(f"{'pair':<10}{'pairs':>7}{'min':>8}{'p10':>8}{'median':>8}{'p90':>8}{'max':>8}")
    for kind in _KINDS:
        scores = [pair.score for pair in pairs if pair.kind == kind]
        if scores:
            print(
                f"{kind:<10}{len(scores):>7}{min(scores):>8.3f}{_quantile(scores, 0.1):>8.3f}"
                f"{_quantile(scores, 0.5):>8.3f}{_quantile(scores, 0.9):>8.3f}{max(scores):>8.3f}"
            )


def _print_floors(pairs: list[_Pair], probes: int, limit: int, ceiling: float) -> None:
    totals = {kind: sum(pair.kind == kind for pair in pairs) for kind in _KINDS}
    print(
        f"\nWhat a turn would recall, floor by floor (under the ceiling {ceiling:.2f}, "
        f"at most {limit} exchanges a turn)"
    )
    print(
        f"{'floor':>6}{'again':>10}{'repeat':>10}{'adverse':>10}{'other':>8}"
        f"{'turns with an other':>22}"
    )
    for floor in _FLOORS:
        kept: dict[int, list[_Pair]] = {}
        for pair in pairs:
            if floor <= pair.score < ceiling:
                kept.setdefault(pair.probe, []).append(pair)
        # A turn reads its closest exchanges only: the shipped limit applies.
        read = [
            sorted(found, key=lambda pair: pair.score, reverse=True)[:limit]
            for found in kept.values()
        ]
        counted = {
            kind: sum(pair.kind == kind for turn in read for pair in turn) for kind in _KINDS
        }
        strangers = sum(any(pair.kind == "other" for pair in turn) for turn in read)
        print(
            f"{floor:>6.2f}"
            f"{counted['again']:>6}/{totals['again']:<3}"
            f"{counted['repeat']:>6}/{totals['repeat']:<3}"
            f"{counted['adverse']:>6}/{totals['adverse']:<3}"
            f"{counted['other']:>8}{strangers:>17}/{probes:<4}"
        )


def _print_boundary(pairs: list[_Pair], corpus: dict[str, Any]) -> None:
    """The pairs a bound has to choose between, with their sentences (the corpus is invented)."""

    def line(pair: _Pair) -> str:
        probe = corpus["probes"][pair.probe]["text"]
        earlier = corpus["earlier"][pair.earlier]["text"]
        return f"{pair.score:>6.3f}  {pair.kind:<8} {probe}  <->  {earlier}"

    def listed(title: str, chosen: list[_Pair], *, closest_first: bool) -> None:
        print(f"\n{title}")
        for pair in sorted(chosen, key=lambda pair: pair.score, reverse=closest_first):
            print(line(pair))

    listed(
        f"Spoken of again, yet under {_BOUNDARY_HIGH:.2f} (the weakest first)",
        [pair for pair in pairs if pair.kind == "again" and pair.score < _BOUNDARY_HIGH],
        closest_first=False,
    )
    listed(
        f"Neither spoken of again nor repeated, yet at {_BOUNDARY_LOW:.2f} or above "
        "(the closest first)",
        [
            pair
            for pair in pairs
            if pair.kind in ("adverse", "other") and pair.score >= _BOUNDARY_LOW
        ],
        closest_first=True,
    )
    listed(
        "The same request issued again (the weakest first): what the ceiling must cut",
        [pair for pair in pairs if pair.kind == "repeat"],
        closest_first=False,
    )
    listed(
        "Spoken of again, the closest five: what the ceiling must keep",
        sorted(
            (pair for pair in pairs if pair.kind == "again"),
            key=lambda pair: pair.score,
            reverse=True,
        )[:5],
        closest_first=True,
    )


async def _measure_corpus() -> None:
    corpus = json.loads(_CORPUS.read_text(encoding="utf-8"))
    sentences = [entry["text"] for entry in corpus["earlier"]] + [
        probe["text"] for probe in corpus["probes"]
    ]
    async with get_db_context() as db:
        owner = str((await proof_user(db)).id)
    vectors = await _embed(sentences, owner)
    pairs = _pairs(corpus, vectors)
    print(
        f"{len(corpus['earlier'])} earlier messages, {len(corpus['probes'])} probes, "
        f"{len(sentences)} sentences embedded once each "
        f"({sum(len(sentence) for sentence in sentences)} characters), on the proof account."
    )
    print(
        f"Shipped bounds: floor {settings.exchange_recall_min_score:.2f}, "
        f"ceiling {settings.exchange_recall_same_request_score:.2f}"
    )
    _print_spread(pairs)
    _print_floors(
        pairs,
        len(corpus["probes"]),
        settings.exchange_recall_max_exchanges,
        settings.exchange_recall_same_request_score,
    )
    _print_boundary(pairs, corpus)


async def _measure_stored(owner: UUID | None) -> None:
    async with get_db_context() as db:
        account = owner or (await proof_user(db)).id
        rows = (await db.execute(_STORED, {"owner": account})).all()
    total = sum(row.messages for row in rows)
    print(f"{total} embedded message(s) of the account; closest other message of each:")
    print(f"{'score from':>11}{'messages':>10}{'at or above':>13}")
    above = 0
    for row in rows:
        above += row.messages
        label = "(none)" if row.bucket is None else f"{float(row.bucket):.2f}"
        print(f"{label:>11}{row.messages:>10}{above:>13}")


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--stored",
        action="store_true",
        help="read the vectors an account already kept (no provider call, no word read)",
    )
    parser.add_argument(
        "--owner",
        type=UUID,
        default=None,
        help="with --stored: another account of this instance than the proof account",
    )
    asked = parser.parse_args()
    if asked.owner is not None and not asked.stored:
        parser.error("--owner is read with --stored only: the corpus runs on the proof account")
    asyncio.run(_measure_stored(asked.owner) if asked.stored else _measure_corpus())


if __name__ == "__main__":
    main()
