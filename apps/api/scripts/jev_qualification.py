"""Qualify one yes/no condition of a JEV usage on a labelled corpus, through the production door.

A MEASUREMENT, never a gate: it asks the instance's decision provider and spends money,
on the PROOF account alone (``scripts/proof_account.py``). A usage's bench declares its
corpus — states and questions built by the usage's OWN functions, so what is measured is
what ships — and calls :func:`main_for`. Every answer is read by the production verdict,
at the threshold the operation froze: one moved in the administration is measured as it
decides.

What the report says, in this order: the WRONG verdicts (a condition settled on the
wrong side), the cases left undecided, the separation between the two classes — what a
margin is chosen from, on calibration alone — and the cases whose verdict moved between
draws. Two splits: ``calibration`` chooses a wording and a margin; ``holdout`` is written
AFTER that choice and chooses nothing.

Through the production door, the judgements also count in the usage's durable statistics
(ADR-374) like any other.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import uuid
from collections import defaultdict
from collections.abc import Mapping, Sequence
from contextlib import nullcontext
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Final, Literal, TextIO

from pydantic import JsonValue

from scripts.proof_account import proof_user
from src.domains.llm_config.jev_gates import gate_passes, leans_present
from src.domains.llm_config.jev_registry import JevUsage
from src.domains.llm_config.jev_settings import (
    JevSnapshot,
    read_configuration,
    read_routing,
    resolve_thresholds,
)
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.jev_runtime import choose_many_with_jev
from src.infrastructure.llm.typesafe_client import NoulQuestion

Split = Literal["calibration", "holdout"]

DEFAULT_DRAWS: Final = 3
DEFAULT_BUDGET_EUR: Final = 0.05


@dataclass(frozen=True, slots=True)
class NoulCase:
    """One state whose condition is known to hold or not.

    Attributes:
        case_id: The case's name in the report.
        split: The set it belongs to.
        lang: The language it is written in (the report's only fact about its words).
        present: Whether the condition holds.
        state: What the usage would send, built by the usage's own function.
        question_key: The question judged.
        question: That question, built by the usage's own function.
    """

    case_id: str
    split: Split
    lang: str
    present: bool
    state: Mapping[str, JsonValue]
    question_key: str
    question: NoulQuestion


@dataclass(frozen=True, slots=True)
class Draw:
    """One answer to one case — facts only, never the case's words."""

    case_id: str
    draw: int
    outcome: str
    probability: float | None
    verdict: bool | None
    cost_eur: float


@dataclass
class SplitReport:
    """What one split's answers say.

    Attributes:
        wrong: Draws settled on the wrong side, as (case, probability).
        undecided: Draws whose probability the margin left undecided, or with no answer.
        draws: Every draw of the split.
        lowest_present: Lowest probability read where the condition holds.
        highest_absent: Highest probability read where it does not.
        unstable: Cases whose verdict differs between draws.
    """

    wrong: list[tuple[str, float]] = field(default_factory=list)
    undecided: int = 0
    draws: int = 0
    lowest_present: float | None = None
    highest_absent: float | None = None
    unstable: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class Acceptance:
    """What the held-out split must show for the usage's margin to be called qualified.

    Attributes:
        max_wrong: The most draws settled on the wrong side.
        max_undecided_share: The largest share of draws left undecided.
    """

    max_wrong: int
    max_undecided_share: float


def read_verdict(
    snapshot: JevSnapshot, usage: JevUsage, gate_key: str, attempt: DecisionAttempt, key: str
) -> tuple[float | None, bool | None]:
    """The probability an attempt gave, and the side the usage's margin settles it on.

    Args:
        snapshot: The routing the attempt was asked under (its thresholds).
        usage: The usage measured.
        gate_key: The margin gate that judges the condition.
        attempt: The provider's attempt.
        key: The question judged.

    Returns:
        ``(probability, verdict)``: the verdict is None when the margin leaves it
        undecided, both are None without an answer.
    """
    answer = attempt.nouls.get(key) if attempt.outcome == "success" else None
    if answer is None:
        return None, None
    if not gate_passes(snapshot.thresholds, usage, gate_key, answer.noul):
        return answer.noul, None
    return answer.noul, leans_present(answer.noul)


def summarize(draws: Sequence[Draw], cases: Sequence[NoulCase]) -> dict[Split, SplitReport]:
    """Read the answers split by split, against what each case is labelled.

    Args:
        draws: The answers, as the run made them.
        cases: The cases they answer.

    Returns:
        One report per split that was asked.
    """
    by_id = {case.case_id: case for case in cases}
    reports: dict[Split, SplitReport] = defaultdict(SplitReport)
    verdicts: dict[str, set[bool | None]] = defaultdict(set)
    for draw in draws:
        case = by_id[draw.case_id]
        report = reports[case.split]
        report.draws += 1
        verdicts[case.case_id].add(draw.verdict)
        if draw.probability is not None:
            if case.present:
                report.lowest_present = min(draw.probability, report.lowest_present or 1.0)
            else:
                report.highest_absent = max(draw.probability, report.highest_absent or 0.0)
        if draw.verdict is None:
            report.undecided += 1
        elif draw.verdict is not case.present:
            report.wrong.append((case.case_id, draw.probability or 0.0))
    for case_id, seen in sorted(verdicts.items()):
        if len(seen) > 1:
            reports[by_id[case_id].split].unstable.append(case_id)
    return dict(reports)


def failed_criteria(reports: Mapping[Split, SplitReport], acceptance: Acceptance) -> list[str]:
    """The criteria the held-out split fails, in words; empty when it passes or was not asked."""
    holdout = reports.get("holdout")
    if holdout is None:
        return []
    failures: list[str] = []
    if len(holdout.wrong) > acceptance.max_wrong:
        failures.append(
            f"holdout: {len(holdout.wrong)} wrong verdicts (at most {acceptance.max_wrong})"
        )
    if holdout.undecided > acceptance.max_undecided_share * holdout.draws:
        failures.append(
            f"holdout: {holdout.undecided}/{holdout.draws} undecided "
            f"(at most {acceptance.max_undecided_share:.0%})"
        )
    return failures


async def qualification_snapshot(usage: JevUsage) -> tuple[JevSnapshot, bool]:
    """The usage's routing as an operation reads it, whether its switch is on or not.

    A qualification precedes activation: the switch decides whether operations ask,
    never whether the margin can be measured.

    Args:
        usage: The usage measured.

    Returns:
        The snapshot to ask through, and whether the usage is switched on.
    """
    async with get_db_context() as db:
        routing = await read_routing(db)
        thresholds = resolve_thresholds(usage, routing.thresholds.get(usage.value))
        readiness, configuration = await read_configuration(db, usage)
    switched_on = routing.flags["global"] and routing.flags[usage.value]
    return JevSnapshot(True, readiness, configuration, thresholds), switched_on


def _say(text: str) -> None:
    print(text)  # noqa: T201 - a measurement script's own output


def _score(value: float | None) -> str:
    return "—" if value is None else f"{value:.2f}"


def print_report(
    draws: Sequence[Draw], reports: Mapping[Split, SplitReport], acceptance: Acceptance
) -> None:
    """Say the report a person reads: the wrong verdicts first, then what is undecided."""
    for split, report in sorted(reports.items()):
        _say(f"== {split}: {report.draws} draws")
        _say(f"  wrong verdicts: {report.wrong or 'none'}")
        _say(f"  undecided: {report.undecided}")
        _say(
            f"  separation: holds >= {_score(report.lowest_present)}, "
            f"does not <= {_score(report.highest_absent)}"
        )
        _say(f"  unstable between draws: {report.unstable or 'none'}")
    outcomes: dict[str, int] = defaultdict(int)
    for draw in draws:
        outcomes[draw.outcome] += 1
    _say(f"outcomes: {dict(outcomes)}")
    _say(f"spend: €{sum(draw.cost_eur for draw in draws):.4f} over {len(draws)} calls")
    failures = failed_criteria(reports, acceptance)
    _say("acceptance: " + ("passed" if not failures else "FAILED — " + "; ".join(failures)))


async def measure(
    usage: JevUsage,
    gate_key: str,
    cases: Sequence[NoulCase],
    acceptance: Acceptance,
    args: argparse.Namespace,
    rows: TextIO | None,
) -> int:
    """Ask the selected cases, keep each answer as a line of facts, and say the report."""
    selected = [case for case in cases if args.split in ("all", case.split)]
    snapshot, switched_on = await qualification_snapshot(usage)
    thresholds = {key: str(value) for key, value in snapshot.thresholds.items()}
    _say(
        f"{usage.value}: slot {snapshot.readiness}, switch "
        f"{'on' if switched_on else 'off (measured anyway)'}, thresholds {thresholds}"
    )
    _say(f"{len(selected)} cases × {args.draws} draws, budget €{args.budget_eur:.2f}")
    if args.dry_run or snapshot.configuration is None:
        return 0 if args.dry_run else 1
    async with get_db_context() as db:
        user_id = (await proof_user(db)).id
    run_id = f"{usage.value}-bench-{uuid.uuid4()}"
    draws: list[Draw] = []
    for case, number in [(case, n) for case in selected for n in range(args.draws)]:
        if sum(draw.cost_eur for draw in draws) >= args.budget_eur:
            _say("budget reached: the rest was not asked")
            break
        attempt = await choose_many_with_jev(
            usage=usage,
            user_id=user_id,
            run_id=run_id,
            state=dict(case.state),
            questions={case.question_key: case.question},
            snapshot=snapshot,
        )
        probability, verdict = read_verdict(snapshot, usage, gate_key, attempt, case.question_key)
        cost = attempt.charge.cost_eur if attempt.charge is not None else 0.0
        draws.append(Draw(case.case_id, number, attempt.outcome, probability, verdict, cost))
        if rows is not None:
            # Each answer is written as it lands: a run killed with its container keeps it.
            rows.write(json.dumps(asdict(draws[-1])) + "\n")
            rows.flush()
    reports = summarize(draws, selected)
    print_report(draws, reports, acceptance)
    return 1 if failed_criteria(reports, acceptance) else 0


def main_for(
    usage: JevUsage,
    gate_key: str,
    cases: Sequence[NoulCase],
    acceptance: Acceptance,
    *,
    description: str,
    argv: Sequence[str] | None = None,
) -> int:
    """Parse a bench's arguments and run it.

    Args:
        usage: The usage measured.
        gate_key: The margin gate that judges the condition.
        cases: The corpus.
        acceptance: What the held-out split must show.
        description: The bench's one-line description.
        argv: The arguments (the process's own by default).

    Returns:
        The process's exit code: 1 when the held-out split fails a criterion, or when
        the slot cannot be asked.
    """
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--draws", type=int, default=DEFAULT_DRAWS, help="asks per case")
    parser.add_argument("--split", choices=("calibration", "holdout", "all"), default="all")
    parser.add_argument("--budget-eur", type=float, default=DEFAULT_BUDGET_EUR)
    parser.add_argument("--rows-out", type=Path, help="one JSON line of facts per answer")
    parser.add_argument("--dry-run", action="store_true", help="say what would be asked")
    args = parser.parse_args(argv)
    kept = args.rows_out.open("a", encoding="utf-8") if args.rows_out else nullcontext()
    with kept as rows:
        return asyncio.run(measure(usage, gate_key, cases, acceptance, args, rows))
