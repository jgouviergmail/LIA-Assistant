"""Measure the News categories and the advertising judgement on their two corpora (ADR-402).

A MEASUREMENT, never a gate: it asks the instance's decision provider and spends money, on
the PROOF account alone (``scripts/proof_account.py``). Every article of
``scripts/news/labels_corpus/`` is asked through the production door
(``choose_many_with_jev``, usage ``news_categories``, the versioned conditions, one article
per request) and read by the production verdict (``read_verdict``, at the thresholds the
operation froze): a margin moved in the administration is measured exactly as it decides.

Two corpora, written for the purpose in the six languages: ``calibration`` is where a
condition or a margin is chosen, ``holdout`` is read once the conditions are frozen. Each
article declares the categories it MUST be filed under (``cats``), the ones a reader would
also accept (``also``: filing there is no error, missing it is none either) and whether it
is advertising (``ad``). The editorial articles ABOUT prices, sales and sponsorship are the
ones that tell an advertising condition from a keyword.

Read first the advertising lines (an editorial article set aside is the costly error), then
the categories' precision, then their recall, then the disagreements one by one. A condition
changes only after both corpora are measured again; ``--rows-out`` keeps every probability.

Through the production door, its judgements also count in the usage's durable statistics
(ADR-374) like any pass's, and its spend is the proof account's: run it on dev. A
qualification precedes activation: the usage's switch decides whether accounts are judged,
never whether the margins can be measured. Inside the API container, which holds the
configuration and the tariff::

    python -m scripts.news.measure_labels --dry-run
    python -m scripts.news.measure_labels --split holdout --budget-eur 0.05
    python -m scripts.news.measure_labels --rows-out /tmp/labels-rows.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Final

from src.infrastructure.database.registry import import_all_models

import_all_models()

from scripts.proof_account import proof_user  # noqa: E402
from src.domains.llm_config.jev_settings import (  # noqa: E402
    JevSnapshot,
    read_configuration,
    read_routing,
    resolve_thresholds,
)
from src.domains.news.categories import JUDGED_CATEGORIES, NewsCategory  # noqa: E402
from src.domains.news.consultations import news_labels_run_id  # noqa: E402
from src.domains.news.labels.conditions import (  # noqa: E402
    COMMERCIAL_CONDITION,
    NEWS_CONDITIONS,
    article_state,
)
from src.domains.news.labels.verdict import USAGE, read_verdict  # noqa: E402
from src.infrastructure.database.session import get_db_context  # noqa: E402
from src.infrastructure.llm.jev_runtime import choose_many_with_jev  # noqa: E402
from src.infrastructure.scheduler.news_decisions import file_label_run  # noqa: E402

CORPUS_DIR: Final = Path(__file__).parent / "labels_corpus"
SPLITS: Final = ("calibration", "holdout")
DEFAULT_BUDGET_EUR: Final = 0.05


@dataclass(frozen=True, slots=True)
class Article:
    """One corpus article and what a reader says it is."""

    split: str
    id: str
    language: str
    title: str
    lead: str
    expected: frozenset[str]
    accepted: frozenset[str]
    advertising: bool


@dataclass(frozen=True, slots=True)
class Row:
    """One article's judgement: the verdict as production reads it, and every probability."""

    article: Article
    outcome: str
    categories: frozenset[str]
    commercial: bool
    scores: dict[str, float]
    cost_eur: float
    seconds: float


def load(split: str) -> list[Article]:
    """The articles of one corpus file, in its order."""
    items = json.loads((CORPUS_DIR / f"{split}.json").read_text(encoding="utf-8"))["items"]
    return [
        Article(
            split=split,
            id=item["id"],
            language=item["lang"],
            title=item["title"],
            lead=item["preview"],
            expected=frozenset(item["cats"]),
            accepted=frozenset(item["cats"]) | frozenset(item["also"]),
            advertising=bool(item["ad"]),
        )
        for item in items
    ]


async def qualification_snapshot() -> tuple[JevSnapshot, bool]:
    """The usage's routing as a pass reads it, whether its switch is on or not.

    Returns:
        The snapshot to ask through, and whether the usage is switched on.
    """
    async with get_db_context() as db:
        routing = await read_routing(db)
        thresholds = resolve_thresholds(USAGE, routing.thresholds.get(USAGE.value))
        readiness, configuration = await read_configuration(db, USAGE)
    switched_on = routing.flags["global"] and routing.flags[USAGE.value]
    return JevSnapshot(True, readiness, configuration, thresholds), switched_on


async def judge(article: Article, owner: uuid.UUID, run_id: str, snapshot: JevSnapshot) -> Row:
    """Ask the production door about one article and read the production verdict."""
    started = perf_counter()
    attempt = await choose_many_with_jev(
        usage=USAGE,
        user_id=owner,
        run_id=run_id,
        state=article_state(article.title, article.lead, article.language),
        questions=NEWS_CONDITIONS,
        snapshot=snapshot,
    )
    verdict = read_verdict(attempt)
    return Row(
        article=article,
        outcome="labelled" if verdict is not None else attempt.outcome,
        categories=frozenset(
            category.value
            for category in (verdict.categories if verdict else ())
            if category is not NewsCategory.MISC
        ),
        commercial=bool(verdict and verdict.commercial),
        scores={key: answer.noul for key, answer in attempt.nouls.items()},
        cost_eur=attempt.charge.cost_eur if attempt.charge else 0.0,
        seconds=perf_counter() - started,
    )


def _advertising_lines(adverts: list[Row], editorial: list[Row]) -> list[str]:
    """What was found and what was wrongly set aside, with the two scores that bound a margin."""
    lines = [
        f"advertising: {sum(row.commercial for row in adverts)}/{len(adverts)} found, "
        f"{sum(row.commercial for row in editorial)}/{len(editorial)} editorial set aside"
    ]
    found = sorted(row.scores.get(COMMERCIAL_CONDITION, 0.0) for row in adverts)
    kept = sorted(row.scores.get(COMMERCIAL_CONDITION, 0.0) for row in editorial)
    if found:
        lines.append(f"  lowest advertisement score: {found[0]:.2f}")
    if kept:
        lines.append(f"  highest editorial score: {kept[-1]:.2f}")
    return lines


def _per_category_lines(editorial: list[Row]) -> list[str]:
    """Each category some article must be filed under: how often found, how often wrong."""
    lines: list[str] = []
    for category in JUDGED_CATEGORIES:
        name = category.value
        owed = [row for row in editorial if name in row.article.expected]
        if owed:
            hits = sum(name in row.categories for row in owed)
            strays = sum(name in row.categories - row.article.accepted for row in editorial)
            lines.append(f"  {name:<14} found {hits}/{len(owed)}  wrong {strays}")
    return lines


def _disagreement_lines(editorial: list[Row]) -> list[str]:
    """Each article whose judgement differs from its reader's, with the probabilities read."""
    lines: list[str] = []
    for row in editorial:
        missed = sorted(row.article.expected - row.categories)
        added = sorted(row.categories - row.article.accepted)
        if missed or added:
            read = {key: round(row.scores.get(key, 0.0), 2) for key in (*missed, *added)}
            lines.append(f"  {row.article.id}: missed {missed} wrong {added} {read}")
    return lines


def _category_lines(editorial: list[Row]) -> list[str]:
    """Recall and precision over the editorial articles, per category, then each disagreement."""
    expected = sum(len(row.article.expected) for row in editorial)
    found = sum(len(row.categories & row.article.expected) for row in editorial)
    filed = sum(len(row.categories) for row in editorial)
    wrong = sum(len(row.categories - row.article.accepted) for row in editorial)
    unfiled = sum(not row.categories for row in editorial)
    return [
        f"categories: {found}/{expected} expected found, {wrong} of {filed} filed are wrong, "
        f"{unfiled} left to « misc »",
        *_per_category_lines(editorial),
        *_disagreement_lines(editorial),
    ]


def report(rows: list[Row]) -> list[str]:
    """What the judgements say, as lines: advertising first, then the categories."""
    judged = [row for row in rows if row.outcome == "labelled"]
    lines = [f"{len(judged)} of {len(rows)} articles judged"]
    for outcome in sorted({row.outcome for row in rows} - {"labelled"}):
        lines.append(f"  not judged ({outcome}): {sum(row.outcome == outcome for row in rows)}")
    editorial = [row for row in judged if not row.article.advertising]
    lines += _advertising_lines([row for row in judged if row.article.advertising], editorial)
    lines += _category_lines(editorial)
    if judged:
        lines.append(
            f"cost €{sum(row.cost_eur for row in rows):.4f}, "
            f"median {statistics.median(row.seconds for row in judged) * 1000:.0f} ms"
        )
    return lines


def write_rows(path: Path, rows: list[Row]) -> None:
    """Every judgement as one JSON line of facts: what a margin is chosen from."""
    with path.open("w", encoding="utf-8") as out:
        for row in rows:
            facts = {
                "split": row.article.split,
                "id": row.article.id,
                "outcome": row.outcome,
                "categories": sorted(row.categories),
                "commercial": row.commercial,
                "scores": row.scores,
            }
            out.write(json.dumps(facts, ensure_ascii=False) + "\n")


async def ask_all(
    articles: Sequence[Article], ask: Callable[[Article], Awaitable[Row]], *, budget_eur: float
) -> list[Row]:
    """Ask the articles in order, and stop before the one that would follow a spent budget.

    Args:
        articles: The articles to ask, in order.
        ask: Judges one article (the production door in a run, a stand-in in a test).
        budget_eur: The spend after which no further request leaves.

    Returns:
        One row per article asked.
    """
    rows: list[Row] = []
    spent = 0.0
    for article in articles:
        if spent >= budget_eur:
            break
        row = await ask(article)
        rows.append(row)
        spent += row.cost_eur
    return rows


async def _judge_all(
    articles: Sequence[Article], snapshot: JevSnapshot, *, budget_eur: float
) -> list[Row]:
    """Judge the articles on the proof account, under one run, and file that run.

    Args:
        articles: The articles to ask, in order.
        snapshot: The usage's routing, as frozen for this measurement.
        budget_eur: The spend after which no further request leaves.

    Returns:
        One row per article asked.
    """
    async with get_db_context() as db:
        owner = (await proof_user(db)).id
    run_id = news_labels_run_id(uuid.uuid4())
    started_at = datetime.now(UTC)

    async def ask(article: Article) -> Row:
        return await judge(article, owner, run_id, snapshot)

    rows = await ask_all(articles, ask, budget_eur=budget_eur)
    if len(rows) < len(articles):
        print(f"budget reached after {len(rows)} articles: the rest was not asked")
    # The run answers for its spend in the decision register, as a pass's does (ADR-263).
    if any(row.cost_eur > 0 for row in rows):
        await file_label_run(
            owner, run_id, started_at, any(row.outcome == "labelled" for row in rows)
        )
    return rows


def _print_reports(rows: list[Row], splits: Sequence[str]) -> None:
    """Print each corpus's report under its name."""
    for split in splits:
        print(f"\n== {split}")
        for line in report([row for row in rows if row.article.split == split]):
            print(line)


async def _measure(args: argparse.Namespace) -> int:
    splits = SPLITS if args.split == "all" else (args.split,)
    articles = [article for split in splits for article in load(split)]
    print(f"{len(articles)} articles ({', '.join(splits)}), budget €{args.budget_eur:.2f}")
    if args.dry_run:
        for article in articles:
            print(f"  {article.split} {article.id} [{article.language}] {article.title[:70]}")
        return 0
    snapshot, switched_on = await qualification_snapshot()
    margins = {key: str(value) for key, value in snapshot.thresholds.items()}
    print(
        f"slot readiness: {snapshot.readiness}; usage switched "
        f"{'on' if switched_on else 'off'}; margins {margins}"
    )
    if snapshot.configuration is None:
        print(f"the slot is not usable ({snapshot.readiness}): nothing to measure")
        return 2
    rows = await _judge_all(articles, snapshot, budget_eur=args.budget_eur)
    _print_reports(rows, splits)
    if args.rows_out:
        await asyncio.to_thread(write_rows, Path(args.rows_out), rows)
        print(f"\nwrote {len(rows)} rows to {args.rows_out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Parse the arguments and run the measurement."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--split", choices=("all", *SPLITS), default="all")
    parser.add_argument("--budget-eur", type=float, default=DEFAULT_BUDGET_EUR)
    parser.add_argument("--dry-run", action="store_true", help="list the articles, ask nothing")
    parser.add_argument("--rows-out", help="also write every judgement as one JSON line")
    return asyncio.run(_measure(parser.parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
