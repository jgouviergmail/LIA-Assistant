"""Measure the memory-pin judgement on its corpus (ADR-415).

A MEASUREMENT, never a gate: it asks the instance's decision provider and spends
money, on the PROOF account alone (``scripts/proof_account.py``). Every case of
``scripts/memories/pin_judge_corpus.py`` is asked through the production door
(``choose_many_with_jev``, usage ``memory_pin``, the question's own prompt file, the
state ``fact_state`` builds) and read by the production verdict (``read_lasting``, at
the threshold the operation froze): a threshold moved in the administration is
measured exactly as it decides. No real memory is read; the corpus is synthetic.

The two errors are not worth the same. A LASTING fact judged passing would fade: it
is the grave error, listed first, and the held-out split tolerates none. A PASSING
fact judged lasting only costs room, and is bounded as a share. The separation
(lowest lasting probability, highest passing one) is what a threshold is chosen from,
on calibration alone.

Through the production door, its judgements also count in the usage's durable
statistics (ADR-374) like any turn's. Run inside the API container, which holds the
configuration and the tariffs::

    python -m scripts.memories.measure_pin_judge --dry-run
    python -m scripts.memories.measure_pin_judge --draws 2 --budget-eur 0.05
    python -m scripts.memories.measure_pin_judge --split holdout --rows-out /tmp/rows.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from time import perf_counter
from typing import Final, TextIO

from src.infrastructure.database.registry import import_all_models

import_all_models()

from scripts.memories.pin_judge_corpus import (  # noqa: E402
    CASES,
    MAX_HOLDOUT_LASTING_LOST,
    MAX_HOLDOUT_PASSING_KEPT_SHARE,
    Case,
)
from scripts.proof_account import proof_user  # noqa: E402
from src.domains.agents.services.memory_pin_judgement import (  # noqa: E402
    USAGE,
    fact_state,
    pin_question,
    read_lasting,
)
from src.domains.llm_config.jev_settings import (  # noqa: E402
    JevSnapshot,
    read_configuration,
    read_routing,
    resolve_thresholds,
)
from src.infrastructure.database.session import get_db_context  # noqa: E402
from src.infrastructure.llm.decision_types import DecisionAttempt  # noqa: E402
from src.infrastructure.llm.jev_runtime import choose_many_with_jev  # noqa: E402

DEFAULT_DRAWS: Final = 2
DEFAULT_BUDGET_EUR: Final = 0.05

Ask = Callable[[Case], Awaitable[DecisionAttempt]]


@dataclass(frozen=True, slots=True)
class Judgement:
    """What one draw of one case was judged — facts only, never the fact's words."""

    case_id: str
    draw: int
    outcome: str
    probability: float | None
    lasting: bool | None
    cost_eur: float
    duration_ms: float


@dataclass
class SplitReport:
    """One split, as the corpus's acceptance reads it.

    Attributes:
        lasting_lost: Draws of a lasting case judged passing: (case, draw). The grave error.
        passing_kept: Draws of a passing case judged lasting: (case, draw). Costs room.
        lasting_draws: Decided draws of lasting cases.
        passing_draws: Decided draws of passing cases.
        undecided: Draws with no usable judgement (the fact would be born pinned).
        unstable: Cases whose verdict differs between draws.
        lowest_lasting: Lowest probability read on a lasting case; None with no answer.
        highest_passing: Highest probability read on a passing case; None with no answer.
    """

    lasting_lost: list[tuple[str, int]] = field(default_factory=list)
    passing_kept: list[tuple[str, int]] = field(default_factory=list)
    lasting_draws: int = 0
    passing_draws: int = 0
    undecided: int = 0
    unstable: list[str] = field(default_factory=list)
    lowest_lasting: float | None = None
    highest_passing: float | None = None


def _lower(current: float | None, value: float) -> float:
    return value if current is None else min(current, value)


def _higher(current: float | None, value: float) -> float:
    return value if current is None else max(current, value)


def summarize(rows: Sequence[Judgement], cases: Sequence[Case]) -> dict[str, SplitReport]:
    """Read the judgements split by split, against each case's expected lifetime.

    Args:
        rows: The judgements, as the run made them.
        cases: The cases they belong to.

    Returns:
        One report per split that was judged.
    """
    by_id = {case.case_id: case for case in cases}
    reports: dict[str, SplitReport] = defaultdict(SplitReport)
    verdicts: dict[str, set[bool | None]] = defaultdict(set)
    for row in rows:
        case = by_id[row.case_id]
        report = reports[case.split]
        verdicts[case.case_id].add(row.lasting)
        if row.lasting is None or row.probability is None:
            report.undecided += 1
            continue
        if case.lifetime == "lasting":
            report.lasting_draws += 1
            report.lowest_lasting = _lower(report.lowest_lasting, row.probability)
            if not row.lasting:
                report.lasting_lost.append((case.case_id, row.draw))
        else:
            report.passing_draws += 1
            report.highest_passing = _higher(report.highest_passing, row.probability)
            if row.lasting:
                report.passing_kept.append((case.case_id, row.draw))
    for case_id, seen in sorted(verdicts.items()):
        if len(seen) > 1:
            reports[by_id[case_id].split].unstable.append(case_id)
    return dict(reports)


def failed_criteria(reports: Mapping[str, SplitReport]) -> list[str]:
    """The corpus's declared acceptance criteria this measurement fails, in words.

    Args:
        reports: The reports of ``summarize``.

    Returns:
        One sentence per failed criterion; empty when the held-out split passes or was
        not measured.
    """
    holdout = reports.get("holdout")
    if holdout is None:
        return []
    failures: list[str] = []
    if len(holdout.lasting_lost) > MAX_HOLDOUT_LASTING_LOST:
        failures.append(
            f"holdout: {len(holdout.lasting_lost)} lasting facts judged passing "
            f"(at most {MAX_HOLDOUT_LASTING_LOST})"
        )
    kept, passing = len(holdout.passing_kept), holdout.passing_draws
    if passing and kept > MAX_HOLDOUT_PASSING_KEPT_SHARE * passing:
        failures.append(
            f"holdout: {kept}/{passing} passing facts judged lasting "
            f"(at most {MAX_HOLDOUT_PASSING_KEPT_SHARE:.0%})"
        )
    return failures


def row_fact(row: Judgement) -> dict[str, object]:
    """One judgement as a JSON line of facts — never the fact's words."""
    return {
        "case_id": row.case_id,
        "draw": row.draw,
        "outcome": row.outcome,
        "probability": row.probability,
        "lasting": row.lasting,
        "cost_eur": row.cost_eur,
        "duration_ms": row.duration_ms,
    }


async def run(
    cases: Sequence[Case],
    *,
    draws: int,
    ask: Ask,
    budget_eur: float,
    rows_out: TextIO | None = None,
) -> list[Judgement]:
    """Ask every case ``draws`` times, stopping before the budget is passed.

    Each judgement is written as it lands: a run killed with its container keeps what
    it paid for.

    Args:
        cases: The cases to judge.
        draws: How many times each is asked.
        ask: The door a case is asked through.
        budget_eur: The spend at which the run stops.
        rows_out: Where each judgement is written as one JSON line, when given.

    Returns:
        The judgements made.
    """
    rows: list[Judgement] = []
    spent = 0.0
    for case in cases:
        for draw in range(draws):
            if spent >= budget_eur:
                return rows
            started = perf_counter()
            attempt = await ask(case)
            answer = attempt.nouls.get("selection")
            cost = attempt.charge.cost_eur if attempt.charge is not None else 0.0
            spent += cost
            row = Judgement(
                case_id=case.case_id,
                draw=draw,
                outcome=attempt.outcome,
                probability=answer.noul if answer is not None else None,
                lasting=read_lasting(attempt),
                cost_eur=cost,
                duration_ms=(perf_counter() - started) * 1000,
            )
            rows.append(row)
            if rows_out is not None:
                rows_out.write(json.dumps(row_fact(row)) + "\n")
                rows_out.flush()
    return rows


async def qualification_snapshot() -> tuple[JevSnapshot, bool]:
    """The usage's routing as an extraction reads it, whether its switch is on or not.

    A qualification precedes activation: the switch decides whether extractions ask,
    never whether the threshold can be measured.

    Returns:
        The snapshot to ask through, and whether the usage is switched on.
    """
    async with get_db_context() as db:
        routing = await read_routing(db)
        thresholds = resolve_thresholds(USAGE, routing.thresholds.get(USAGE.value))
        readiness, configuration = await read_configuration(db, USAGE)
    switched_on = routing.flags["global"] and routing.flags[USAGE.value]
    return JevSnapshot(True, readiness, configuration, thresholds), switched_on


def _score(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"


def _print_report(rows: Sequence[Judgement], reports: Mapping[str, SplitReport]) -> None:
    """The report a person reads: the grave errors first, then the room, then the rest."""
    for split, report in sorted(reports.items()):
        print(f"== {split}")
        print(f"  lasting judged passing (would fade): {report.lasting_lost or 'none'}")
        print(
            f"  passing judged lasting (costs room): {len(report.passing_kept)}"
            f"/{report.passing_draws} {report.passing_kept or ''}"
        )
        print(
            f"  separation: lasting >= {_score(report.lowest_lasting)}, "
            f"passing <= {_score(report.highest_passing)}"
        )
        print(f"  unstable between draws: {report.unstable or 'none'}")
        print(f"  undecided draws (born pinned): {report.undecided}")
    outcomes: dict[str, int] = defaultdict(int)
    for row in rows:
        outcomes[row.outcome] += 1
    print(f"outcomes: {dict(outcomes)}")
    print(f"spend: €{sum(row.cost_eur for row in rows):.4f} over {len(rows)} calls")
    failures = failed_criteria(reports)
    print("acceptance: " + ("passed" if not failures else "FAILED — " + "; ".join(failures)))


async def _measure(args: argparse.Namespace, rows_out: TextIO | None) -> int:
    snapshot, switched_on = await qualification_snapshot()
    cases = [case for case in CASES if args.split in ("all", case.split)]
    thresholds = {key: str(value) for key, value in snapshot.thresholds.items()}
    print(
        f"slot readiness: {snapshot.readiness}; usage switched "
        f"{'on' if switched_on else 'off (measured anyway)'}; thresholds: {thresholds}"
    )
    print(f"{len(cases)} cases × {args.draws} draws, budget €{args.budget_eur:.2f}")
    if args.dry_run:
        for case in cases:
            print(f"  {case.case_id} {case.split} {case.lang} {case.lifetime} {case.category}")
        return 0
    if snapshot.configuration is None:
        print(f"the slot is not usable ({snapshot.readiness}): nothing to measure")
        return 1
    async with get_db_context() as db:
        user_id = (await proof_user(db)).id
    run_id = f"memory-pin-bench-{uuid.uuid4()}"

    async def ask(case: Case) -> DecisionAttempt:
        return await choose_many_with_jev(
            usage=USAGE,
            user_id=user_id,
            run_id=run_id,
            state=fact_state(case.memory, case.category),
            questions={"selection": pin_question()},
            snapshot=snapshot,
        )

    rows = await run(
        cases, draws=args.draws, ask=ask, budget_eur=args.budget_eur, rows_out=rows_out
    )
    reports = summarize(rows, cases)
    _print_report(rows, reports)
    return 1 if failed_criteria(reports) else 0


def main(argv: list[str] | None = None) -> int:
    """Parse the arguments and run the measurement."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--draws", type=int, default=DEFAULT_DRAWS)
    parser.add_argument("--budget-eur", type=float, default=DEFAULT_BUDGET_EUR)
    parser.add_argument("--split", choices=("all", "calibration", "holdout"), default="all")
    parser.add_argument("--dry-run", action="store_true", help="list the cases, ask nothing")
    parser.add_argument(
        "--rows-out", help="also write every judgement as one JSON line of facts, as it lands"
    )
    args = parser.parse_args(argv)
    if not args.rows_out:
        return asyncio.run(_measure(args, None))
    # Opened here, outside the event loop: each judgement is then written as it lands.
    with Path(args.rows_out).open("w", encoding="utf-8") as out:
        return asyncio.run(_measure(args, out))


if __name__ == "__main__":
    raise SystemExit(main())
