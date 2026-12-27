"""Requalify every declared gate on a model version, from the rows ``run.py`` kept.

A threshold holds for the version it was read on: when the provider ships another one,
every gate of ``JEV_GATES`` is read again on its own corpora before a slot runs it. Ask
first, with the same states for both versions (``run.py --model``, once per version:
``--plan`` prints those paid commands), then read — in a one-off container of the API
image, since the readings are the application's own (the gates, the transport's
confidence, the classification policy)::

    python -m scripts.jev_practices.requalify --models jev-1.16.0 --plan
    python -m scripts.jev_practices.requalify --models jev-1.14.0,jev-1.16.0
    python -m scripts.jev_practices.requalify --models ... --usage consultation \\
        --curve consultation_path.path --at consultation_path.path=0.99

A row belongs to the model that ANSWERED it (its ``model`` field), under the variant it
was asked as, without the ``@model`` suffix ``run.py --model`` adds. Each usage is read
by its consumer's own rule (``requalify_readings.py``) at the DECLARED defaults; then each
gate is moved alone across its declared bounds, so the report says, per gate and per
version: what the default concludes, how many of those conclusions are wrong, from which
level none is, how near the nearest wrong case sits and how much that case moves between
draws. ``--at`` reads the same rows at candidate levels instead of the defaults.

Where every answer of a call must pass (a radio script, a list of exclusions), a call that
applied nothing can hide an answer standing on the wrong side of its gate: those answers
are read one by one as well (``hidden_answers``), and the level has to clear them.

The report starts from the registry: every usage is swept by a bench, read by another
reading that is declared, or named as read by nothing with its reason — which only a
usage that observes and declares no gate may be. A usage with none of the three refuses
the whole reading (``unaccounted_usages``).

It pays nothing and decides nothing: the rule that turns these figures into a kept, a
tightened or a candidate value is the requalification's own, written before the rows
were asked (``docs/technical/JEV_SEMANTIC_QUALIFICATION.md``).
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from scripts.jev_practices.requalify_readings import (
    PROPERTIES,
    SELECTION_SPLITS,
    Bench,
    Row,
    Source,
    Tally,
    Thresholds,
    benches,
    choice_of,
    noul_of,
    rerank_of,
    score_of,
    selection_of,
)
from scripts.jev_practices.run import say
from src.core.constants import RAG_SPACES_RETRIEVAL_LIMIT_DEFAULT
from src.domains.llm_config.jev_gates import (
    JEV_GATES,
    GateKind,
    JevGate,
    gate,
    gate_passes,
    threshold_refusal,
)
from src.domains.llm_config.jev_registry import JEV_USAGES, JevUsage
from src.infrastructure.llm.decision_types import DecisionAttempt

DEFAULT_DIR = Path(__file__).resolve().parents[2] / ".tmp" / "jev-practices"
_CENT = Decimal("0.01")
#: The usage read as an observation, and the experiment holding its rows.
_OBSERVATIONS = {"psyche_appraisal": "psyche"}
#: Usages read without a sweep of their own, and what reads them: the bench of the usage
#: whose gates they share, or an observation.
_READ_WITHOUT_A_SWEEP: Mapping[JevUsage, str] = {
    JevUsage.CONSULTATION_BOUNDED: "consultation",
    JevUsage.PSYCHE_APPRAISAL: "psyche_appraisal",
}
#: The splits a pass asks of an experiment that holds more than the report needs from it:
#: ``mode_limits`` also repeats the corpora ``execution_mode`` asks, which need no second
#: payment.
_ASKED_SPLITS = {
    "mode_limits": "shapes,fresh3,fresh4,fresh5,e2e",
    # The memory selection's experiment also holds the names corpora, read once for a
    # known weakness and not for the level.
    "memory_selection": ",".join(SELECTION_SPLITS),
}


# --------------------------------------------------------------------------- rows
def load(rows_dir: Path, exp: str) -> list[dict[str, Any]]:
    """Every usable row of an experiment."""
    path = rows_dir / "rows" / f"{exp}.jsonl"
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [row for row in rows if not row.get("error")]


def rows_for(rows: Sequence[dict[str, Any]], model: str, source: Source) -> list[dict[str, Any]]:
    """The rows ``model`` answered under ``source``'s variant, one per (split, case, draw).

    Rows asked with ``--model`` (variant ``name@model``) are the pass meant for a
    comparison: a split that holds any is read from them alone. A split with none is read
    from the rows the deployment's own model answered (no suffix).
    """
    mine = [row for row in rows if row.get("model") == model]
    if source.splits is not None:
        mine = [row for row in mine if row["split"] in source.splits]
    suffixed = [row for row in mine if str(row["variant"]) == f"{source.variant}@{model}"]
    compared = {str(row["split"]) for row in suffixed}
    kept = suffixed + [
        row
        for row in mine
        if str(row["variant"]) == source.variant and str(row["split"]) not in compared
    ]
    # A case identifier is unique within its split, not across the experiments' corpora.
    latest: dict[tuple[str, str, int], dict[str, Any]] = {}
    for row in kept:
        latest[(str(row["split"]), str(row["case"]), int(row["draw"]))] = row
    return list(latest.values())


def case_key(row: Row) -> str:
    """A case as the report names it: its identifier is unique within its split only."""
    return f"{row['split']}:{row['case']}"


# --------------------------------------------------------------------------- sweeps
def grid(declared: JevGate) -> list[Decimal]:
    """Every threshold the screen accepts for a gate, at the hundredth."""
    steps = int((declared.maximum - declared.minimum) / _CENT)
    return [declared.minimum + _CENT * step for step in range(steps + 1)]


def stricter_first(declared: JevGate, levels: Iterable[Decimal]) -> list[Decimal]:
    """Levels from the strictest to the loosest: a margin tightens downwards."""
    return sorted(levels, reverse=declared.kind is not GateKind.MARGIN)


def with_level(base: Thresholds, usage: JevUsage, key: str, level: Decimal) -> Thresholds:
    """``base`` with one gate of one usage moved to ``level``."""
    return {**base, usage.value: {**base.get(usage.value, {}), key: level}}


@dataclass
class GateSweep:
    """One gate moved alone across its bounds, the other gates at their base levels."""

    reference: Decimal
    #: decision -> split -> level -> tally
    tallies: dict[str, dict[str, dict[Decimal, Tally]]] = field(default_factory=dict)
    #: decision -> case -> per draw, the strictest level at which it is decided wrongly
    edges: dict[str, dict[str, list[Decimal | None]]] = field(default_factory=dict)


def sweep(
    bench: Bench, usage: JevUsage, declared: JevGate, rows: Sequence[Row], base: Thresholds
) -> GateSweep:
    """Read every row at every level of one gate.

    Args:
        bench: The usage's bench.
        usage: The usage whose gate moves.
        declared: That gate.
        rows: One version's rows.
        base: The levels of every other gate (the declared defaults where absent).

    Returns:
        The tallies level by level, and each draw's wrong edge.
    """
    reference = base.get(usage.value, {}).get(declared.key, declared.default)
    out = GateSweep(reference)
    levels = grid(declared)
    ordered = stricter_first(declared, levels)
    for row in rows:
        per_level = {
            level: bench.read(row, with_level(base, usage, declared.key, level)) for level in levels
        }
        for level, decisions in per_level.items():
            for name, tally in decisions.items():
                split = out.tallies.setdefault(name, {}).setdefault(str(row["split"]), {})
                split.setdefault(level, Tally()).add(tally)
        for name in {name for decisions in per_level.values() for name in decisions}:
            first_wrong = next(
                (level for level in ordered if per_level[level].get(name, Tally()).wrong), None
            )
            out.edges.setdefault(name, {}).setdefault(case_key(row), []).append(first_wrong)
    return out


def merge(splits: Mapping[str, Mapping[Decimal, Tally]]) -> dict[Decimal, Tally]:
    """One decision's tallies with its splits pooled."""
    merged: dict[Decimal, Tally] = {}
    for by_level in splits.values():
        for level, tally in by_level.items():
            merged.setdefault(level, Tally()).add(tally)
    return merged


def safe_level(declared: JevGate, by_level: Mapping[Decimal, Tally]) -> Decimal | None:
    """The loosest level from which every stricter one takes no wrong decision."""
    safe: Decimal | None = None
    for level in stricter_first(declared, by_level):
        if by_level[level].wrong:
            break
        safe = level
    return safe


def nearest_wrong(
    declared: JevGate, reference: Decimal, edges: Mapping[str, Sequence[Decimal | None]]
) -> dict[str, Any] | None:
    """The wrong-prone case nearest to the reference level, and its movement between draws.

    A draw's edge is the strictest level at which it is still decided wrongly. The
    distance is counted from the reference towards safety: zero or negative when the
    reference already takes the wrong decision.
    """
    margin = declared.kind is GateKind.MARGIN
    best: dict[str, Any] | None = None
    for case, per_draw in edges.items():
        seen = [edge for edge in per_draw if edge is not None]
        if not seen:
            continue
        nearest = min(seen) if margin else max(seen)
        entry = {
            "case": case,
            "edge": float(nearest),
            "distance": float((nearest - reference) if margin else (reference - nearest)),
            "draws_wrong_prone": f"{len(seen)}/{len(per_draw)}",
            "edge_range": float(max(seen) - min(seen)),
        }
        if best is None or entry["distance"] < best["distance"]:
            best = entry
    return best


def summarize(declared: JevGate, result: GateSweep) -> dict[str, Any]:
    """One gate's figures, decision by decision."""
    out: dict[str, Any] = {"reference": float(result.reference), "decisions": {}}
    for name, splits in result.tallies.items():
        merged = merge(splits)
        at_reference = merged[result.reference]
        safe = safe_level(declared, merged)
        out["decisions"][name] = {
            # A decision no level of this gate changes is another gate's to answer for.
            "moved_by_this_gate": any(
                (tally.wrong, tally.right) != (at_reference.wrong, at_reference.right)
                for tally in merged.values()
            ),
            "wrong_at_reference": at_reference.wrong,
            "coverage_at_reference": at_reference.coverage,
            "loosest_safe_level": None if safe is None else float(safe),
            "coverage_at_loosest_safe": None if safe is None else merged[safe].coverage,
            "nearest_wrong": nearest_wrong(declared, result.reference, result.edges.get(name, {})),
        }
    return out


# --------------------------------------------------------------------------- reports
def share(right: int, opened: int) -> str:
    """A count over its chances, with the share."""
    return "-" if not opened else f"{right}/{opened} ({right / opened:.0%})"


def split_cells(splits: Mapping[str, Tally]) -> str:
    """One decision's tallies, split by split, on one line."""
    return " | ".join(
        f"{split}: wrong {tally.wrong}, right {share(tally.right, tally.open)}"
        for split, tally in sorted(splits.items())
    )


def print_gate(model: str, name: str, summary: Mapping[str, Any]) -> None:
    """The few lines a decision needs, for the decisions this gate moves."""
    for decision, entry in summary["decisions"].items():
        if not entry["moved_by_this_gate"]:
            continue
        near = entry["nearest_wrong"]
        nearest = (
            "no wrong-prone case at any level"
            if near is None
            else (
                f"nearest wrong {near['case']} edge {near['edge']:.2f} "
                f"(distance {near['distance']:+.2f}, {near['draws_wrong_prone']} draws, "
                f"moves {near['edge_range']:.2f})"
            )
        )
        safe = entry["loosest_safe_level"]
        loosest = (
            "no safe level"
            if safe is None
            else f"loosest safe {safe:.2f} -> {entry['coverage_at_loosest_safe'] or 0:.0%}"
        )
        say(
            f"  {model:<11} {name} [{decision}] at {summary['reference']:.2f}: {loosest}; {nearest}"
        )


def print_curve(model: str, declared: JevGate, result: GateSweep) -> None:
    """Every level of a gate at which what it concludes changes, from the strictest down."""
    for name, splits in sorted(result.tallies.items()):
        previous: tuple[int, ...] | None = None
        for level in stricter_first(declared, merge(splits)):
            cells = {split: by_level[level] for split, by_level in sorted(splits.items())}
            shape = tuple(value for tally in cells.values() for value in (tally.wrong, tally.right))
            if shape != previous:
                previous = shape
                say(f"  {model:<11} curve {declared.key} [{name}] {level}: {split_cells(cells)}")


def concluded(bench: Bench, rows: Sequence[Row], base: Thresholds) -> dict[str, dict[str, Tally]]:
    """What the base levels conclude, as ``decision -> split -> tally``."""
    out: dict[str, dict[str, Tally]] = {}
    for row in rows:
        for name, tally in bench.read(row, base).items():
            out.setdefault(name, {}).setdefault(str(row["split"]), Tally()).add(tally)
    return out


def unstable(bench: Bench, rows: Sequence[Row], base: Thresholds) -> list[str]:
    """Cases whose decision at the base levels differs from one draw to the next."""
    seen: dict[str, set[tuple[tuple[str, int, int], ...]]] = defaultdict(set)
    for row in rows:
        read = bench.read(row, base)
        seen[case_key(row)].add(
            tuple(sorted((name, tally.wrong, tally.right) for name, tally in read.items()))
        )
    return sorted(case for case, verdicts in seen.items() if len(verdicts) > 1)


def separation(
    rows: Sequence[Row], value: Callable[[Row], float | None], truth: Callable[[Row], bool]
) -> dict[str, Any]:
    """Where the two classes of a yes/no judgement sit, split by split, and their movement."""
    out: dict[str, Any] = {}
    for split in sorted({str(row["split"]) for row in rows}):
        read = [(truth(row), value(row), case_key(row)) for row in rows if row["split"] == split]
        positives = [v for t, v, _ in read if t and v is not None]
        negatives = [v for t, v, _ in read if not t and v is not None]
        per_case: dict[str, list[float]] = defaultdict(list)
        for _, v, case in read:
            if v is not None:
                per_case[case].append(v)
        spreads = [max(values) - min(values) for values in per_case.values() if len(values) > 1]
        out[split] = {
            "lowest_positive": min(positives) if positives else None,
            "highest_negative": max(negatives) if negatives else None,
            "mean_move": round(statistics.mean(spreads), 4) if spreads else None,
            "max_move": round(max(spreads), 4) if spreads else None,
            "draws": len(read),
        }
    return out


#: The benches whose answers are read by the passage reranking's reader.
_RERANK_BENCHES = frozenset(
    usage.value for usage in (JevUsage.PASSAGE_RERANK, JevUsage.PASSAGE_RERANK_OBSERVATION)
)


def _floor_sides(rows: Sequence[Row]) -> dict[str, Any]:
    """The reranking floor's two classes, passage by passage.

    On one side, every passage holding the answer; on the other, the passages of a
    message no passage answers. An answered question's other passages belong to
    neither: they may serve the answer without holding it.
    """
    passages: list[dict[str, Any]] = []
    for row in rows:
        off_topic = row["meta"]["kind"] == "offtopic"
        for key, pid in row["meta"]["pids"].items():
            good = bool(row["gold"].get(key))
            if good or off_topic:
                passages.append(
                    {
                        "split": row["split"],
                        "case": f"{row['case']}#{pid}",
                        "useful": noul_of(row, f"useful_{key}"),
                        "good": good,
                    }
                )
    return separation(passages, lambda passage: passage["useful"], lambda passage: passage["good"])


#: The benches whose answers are read by the memory selection's reader.
_SELECTION_BENCHES = frozenset({JevUsage.MEMORY_SELECTION.value})


def _selection_sides(rows: Sequence[Row]) -> dict[str, Any]:
    """The memory selection level's two classes, fact by fact.

    On one side, every fact a message needs; on the other, the facts about something
    else. A fact of the message's subject the answer can do without belongs to
    neither: keeping it is no error, and leaving it aside is none either.
    """
    facts: list[dict[str, Any]] = []
    for row in rows:
        needed, related = set(row["gold"]["needed"]), set(row["gold"]["related"])
        for key in row["meta"]["facts"]:
            if key in related and key not in needed:
                continue
            facts.append(
                {
                    "split": row["split"],
                    "case": f"{row['case']}#{key}",
                    "in_mind": noul_of(row, f"q_{key}"),
                    "needed": key in needed,
                }
            )
    return separation(facts, lambda fact: fact["in_mind"], lambda fact: fact["needed"])


def two_sided(bench: Bench, rows: Sequence[Row]) -> dict[str, Any] | None:
    """The two classes of a usage whose answer is one probability, split by split."""
    if bench.name in _RERANK_BENCHES:
        return _floor_sides(rows)
    if bench.name in _SELECTION_BENCHES:
        return _selection_sides(rows)
    if bench.name == "memory_pin":
        return separation(
            rows, lambda row: noul_of(row, "selection"), lambda row: bool(row["gold"]["lasting"])
        )
    if bench.name == "story_repeat":
        return separation(
            rows,
            lambda row: noul_of(row, str(row["gold"]["key"])),
            lambda row: bool(row["gold"]["repeat"]),
        )
    return None


def pin_levels(rows: Sequence[Row]) -> dict[str, dict[str, int]]:
    """The memory pin's two errors, level by level: both sides of its threshold decide."""
    usage = JevUsage.MEMORY_PIN
    out: dict[str, dict[str, int]] = {}
    for hundredths in range(5, 55, 5):
        level = Decimal(hundredths) / 100
        faded = pinned = 0
        for row in rows:
            value = noul_of(row, "selection")
            if value is None:
                continue
            lasting = bool(row["gold"]["lasting"])
            # The gate's own comparison, exact at the hundredth.
            born_pinned = gate_passes({"lasting": level}, usage, "lasting", value)
            faded += lasting and not born_pinned
            pinned += (not lasting) and born_pinned
        out[f"{level:.2f}"] = {"lasting_left_to_fade": faded, "passing_pinned": pinned}
    return out


def engine_properties(rows: Sequence[Row], base: Thresholds) -> dict[str, Any]:
    """Each engine property: its labelled requests against the plannable ones."""
    from src.domains.agents.services.analysis.jev_execution_mode import property_absent

    usage = JevUsage.EXECUTION_MODE
    levels = base.get(usage.value, {})
    usable = [row for row in rows if not row["gold"].get("ambiguous")]
    out: dict[str, Any] = {}
    for name in PROPERTIES:
        positives = [
            v for row in usable if row["gold"].get(name) and (v := noul_of(row, name)) is not None
        ]
        negatives = [
            v
            for row in usable
            if not row["gold"]["needs_loop"] and (v := noul_of(row, name)) is not None
        ]
        per_case: dict[str, list[float]] = defaultdict(list)
        for row in usable:
            value = noul_of(row, name)
            if value is not None:
                per_case[case_key(row)].append(value)
        spreads = [max(values) - min(values) for values in per_case.values() if len(values) > 1]
        out[name] = {
            "lowest_labelled": min(positives) if positives else None,
            # The consumer's own reading: undecided is never absent.
            "labelled_judged_absent": sum(
                1 for value in positives if property_absent(levels, name, value)
            ),
            "labelled_draws": len(positives),
            "highest_plannable": max(negatives) if negatives else None,
            "plannable_judged_absent": sum(
                1 for value in negatives if property_absent(levels, name, value)
            ),
            "plannable_draws": len(negatives),
            "mean_move": round(statistics.mean(spreads), 4) if spreads else None,
            "max_move": round(max(spreads), 4) if spreads else None,
        }
    return out


def _radio_lines(rows: Sequence[Row], base: Thresholds) -> dict[str, Any]:
    """Every radio line alone: where the supported and the unsupported ones are read.

    Each line is judged by the checker's own two functions, at the margin read and then
    at every margin the gate offers: the widest one reported is a level the screen takes.
    """
    from src.domains.radio import jev_checker

    usage = JevUsage.RADIO_VERIFICATION
    declared = gate(usage, "line_margin")
    supported: dict[str, list[float]] = defaultdict(list)
    unsupported: list[float] = []
    for row in rows:
        flagged = set(row["gold"]["unsupported"])
        for name in row.get("answers") or {}:
            value = noul_of(row, name)
            if value is None:
                continue
            if name in flagged:
                unsupported.append(value)
            else:
                supported[f"{case_key(row)}:{name}"].append(value)
    if not supported:
        return {}

    def wrong_sides(margin: Decimal) -> tuple[int, int]:
        """Supported draws read as unsupported, unsupported draws read as supported."""
        attempt = DecisionAttempt(outcome="success", thresholds={"line_margin": margin})
        return (
            sum(
                1
                for values in supported.values()
                for value in values
                if jev_checker._flagged(attempt, value)
            ),
            sum(
                1
                for value in unsupported
                if jev_checker._decided(attempt, value) and not jev_checker._flagged(attempt, value)
            ),
        )

    line, draws = max(supported.items(), key=lambda item: max(item[1]))
    read_at = base.get(usage.value, {}).get("line_margin", declared.default)
    flagged_wrongly, cleared_wrongly = wrong_sides(read_at)
    widest: Decimal | None = None
    for level in stricter_first(declared, grid(declared)):
        if wrong_sides(level) != (0, 0):
            break
        widest = level
    return {
        "highest_supported_line": max(draws),
        "read_on": line,
        "its_draws": sorted(draws),
        "lowest_unsupported_line": min(unsupported) if unsupported else None,
        "supported_draws_on_the_flagged_side": flagged_wrongly,
        "unsupported_draws_on_the_supported_side": cleared_wrongly,
        "widest_margin_clear_of_every_line": None if widest is None else float(widest),
    }


def _exclusion_items(rows: Sequence[Row], base: Thresholds) -> dict[str, Any]:
    """Every item of a firm list alone: the ones answered on the wrong side, and how surely."""
    from src.domains.agents.services.hitl.jev_item_filter import _ITEM_VERDICTS

    usage = JevUsage.HITL_EXCLUSION
    levels = base.get(usage.value, {})
    wrong: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        keep = row["gold"]["keep"]
        if keep is None:
            continue
        for index in range(int(row["gold"]["count"])):
            answer = choice_of(row, f"item_{index}")
            # An answer outside the filter's two verdicts takes no side: it hands back.
            if answer is None or answer.choice not in _ITEM_VERDICTS:
                continue
            if answer.choice != ("keep" if index in keep else "exclude"):
                wrong[f"{case_key(row)}:item_{index}"].append(answer.confidence)
    return {
        "items_on_the_wrong_side": {name: sorted(values) for name, values in sorted(wrong.items())},
        # The gate's own comparison, as the filter applies it to each item.
        "of_them_at_the_level": sum(
            1
            for values in wrong.values()
            for value in values
            if gate_passes(levels, usage, "item", value)
        ),
    }


def floor_levels(rows: Sequence[Row], usage: JevUsage) -> dict[str, dict[str, float | int]]:
    """The reranking floor's two errors, level by level: both sides of it decide.

    ``good_removed`` counts the passages holding the answer that the floor leaves out —
    the error it must never make, the shipped order serving them; ``offtopic_served`` is
    what a message no passage answers receives within the shipped limit, on average — what
    the floor is for. Read through the product's reader, as the bench reads.
    """
    (floor,) = JEV_GATES[usage]
    out: dict[str, dict[str, float | int]] = {}
    for hundredths in range(10, 65, 5):
        level = Decimal(hundredths) / 100
        at_level = {usage.value: {floor.key: level}}
        removed = served = off_topic = 0
        for row in rows:
            reading, right = rerank_of(row, at_level, usage)
            if reading is None:
                continue
            removed += len(right & set(reading.floored))
            if row["meta"]["kind"] == "offtopic":
                off_topic += 1
                served += len(reading.order[:RAG_SPACES_RETRIEVAL_LIMIT_DEFAULT])
        out[f"{level:.2f}"] = {
            "good_removed": removed,
            "offtopic_served": round(served / off_topic, 2) if off_topic else 0.0,
        }
    return out


def selection_levels(rows: Sequence[Row], usage: JevUsage) -> dict[str, dict[str, float | int]]:
    """The memory selection's two errors, level by level: both sides of it decide.

    ``needed_left_aside`` counts the facts a message needs that the level does not keep
    — the grave error, since the judge is there to add what the search misses;
    ``unrelated_added`` counts the facts about something else it keeps, in all and a
    message — the lesser one. Read through the product's reader, as the bench reads.
    """
    (level_gate,) = JEV_GATES[usage]
    out: dict[str, dict[str, float | int]] = {}
    for hundredths in range(30, 95, 5):
        level = Decimal(hundredths) / 100
        at_level = {usage.value: {level_gate.key: level}}
        left = added = messages = 0
        for row in rows:
            reading = selection_of(row, at_level, usage)
            if reading is None:
                continue
            messages += 1
            kept = set(reading.kept)
            needed = set(row["gold"]["needed"])
            unrelated = set(reading.probabilities) - needed - set(row["gold"]["related"])
            left += len(needed - kept)
            added += len(kept & unrelated)
        out[f"{level:.2f}"] = {
            "needed_left_aside": left,
            "unrelated_added": added,
            "unrelated_a_message": round(added / messages, 2) if messages else 0.0,
        }
    return out


def hidden_answers(bench: Bench, rows: Sequence[Row], base: Thresholds) -> dict[str, Any] | None:
    """Each answer of an all-or-nothing gate alone, whatever its call concluded.

    One undecided answer hands the whole call back to the existing processing, so a call
    read as « nothing applied » can hide an answer standing on the WRONG side of its gate
    — a supported radio line read as unsupported, an item kept that should go. Another
    call holds that answer without the neighbour that saved this one: a level has to clear
    those answers too, not only the calls that were applied.
    """
    if bench.name == "radio_verification":
        return _radio_lines(rows, base)
    if bench.name == "hitl_exclusion":
        return _exclusion_items(rows, base)
    return None


def psyche_report(rows: Sequence[Row]) -> dict[str, Any]:
    """Each dimension's bands as the observation reads them, against the labelled ones."""
    from src.domains.agents.services.jev_psyche_appraisal import answer_band

    usage = JevUsage.PSYCHE_APPRAISAL

    def compared(dimension: str, confidence: float) -> bool:
        """Whether the gate's own comparison keeps an answer, at the declared default."""
        return gate_passes({}, usage, dimension, confidence)

    out: dict[str, Any] = {}
    for declared in JEV_GATES[usage]:
        dimension = declared.key
        per_split: dict[str, Any] = {}
        for split in sorted({str(row["split"]) for row in rows}):
            verdicts: dict[str, list[float]] = defaultdict(list)
            every: list[float] = []
            for row in rows:
                answer = score_of(row, dimension) if row["split"] == split else None
                if answer is None:
                    continue
                every.append(answer.confidence)
                expected = row["gold"]["bands"].get(dimension)
                if expected is not None:
                    distance = abs(answer_band(dimension, answer) - int(expected))
                    verdicts[("right", "neighbouring", "opposite")[distance]].append(
                        answer.confidence
                    )
            per_split[split] = {
                "labelled": {name: len(values) for name, values in sorted(verdicts.items())},
                "median_confidence": round(statistics.median(every), 2) if every else None,
                "compared_at_default": (
                    f"{sum(1 for v in every if compared(dimension, v))}/{len(every)}"
                ),
                "wrong_band_compared_at_default": sum(
                    1
                    for name in ("neighbouring", "opposite")
                    for v in verdicts[name]
                    if compared(dimension, v)
                ),
            }
        out[dimension] = per_split
    return out


def refused_answers(rows: Sequence[Row]) -> int:
    """Answers the production transport would refuse: a schema, a mass or a winner it rejects."""
    readers: dict[str, Callable[[Row, str], object | None]] = {
        "choice": choice_of,
        "noul": noul_of,
        "score": score_of,
    }
    return sum(
        1
        for row in rows
        for key, answer in (row.get("answers") or {}).items()
        if readers.get(str(answer.get("type")), lambda _row, _key: None)(row, key) is None
    )


def transport_facts(rows: Sequence[Row]) -> dict[str, Any]:
    """What a pass cost and how its answers arrived."""
    latencies = sorted(float(row["latency_ms"]) for row in rows if row.get("latency_ms"))
    return {
        "requests": len(rows),
        "answers": sum(len(row.get("answers") or {}) for row in rows),
        "refused_by_transport": refused_answers(rows),
        "input_tokens": sum(int(row.get("tokens_in") or 0) for row in rows),
        "retried": sum(1 for row in rows if int(row.get("attempts") or 1) > 1),
        "latency_ms_median": round(statistics.median(latencies)) if latencies else None,
        "latency_ms_p95": (
            round(latencies[min(len(latencies) - 1, int(0.95 * len(latencies)))])
            if latencies
            else None
        ),
    }


def billed_tokens(left: Sequence[Row], right: Sequence[Row]) -> dict[str, Any]:
    """Input tokens two versions billed for the SAME request (same digest of what was asked)."""
    index = {(case_key(row), row.get("asked")): int(row.get("tokens_in") or 0) for row in right}
    pairs = [
        (int(row.get("tokens_in") or 0), index[(case_key(row), row.get("asked"))])
        for row in left
        if row.get("asked") and (case_key(row), row.get("asked")) in index
    ]
    pairs = [(a, b) for a, b in pairs if a and b]
    if not pairs:
        return {"paired_requests": 0}
    ratios = [b / a for a, b in pairs]
    return {
        "paired_requests": len(pairs),
        "identical": sum(1 for a, b in pairs if a == b),
        "ratio_min": round(min(ratios), 4),
        "ratio_max": round(max(ratios), 4),
    }


def parse_at(text: str) -> dict[str, dict[str, Decimal]]:
    """``usage.gate=value,...`` as thresholds; what the screen would refuse is refused here.

    A candidate level is one an administrator could store: the gate is declared, and the
    value passes the product's own predicate (``threshold_refusal``: finite, at the
    hundredth, within the gate's bounds). Nothing is ignored or rounded.

    Args:
        text: The ``--at`` argument.

    Returns:
        The levels given, by usage then gate.

    Raises:
        SystemExit: When an item names no declared gate, or a level it cannot take.
    """
    out: dict[str, dict[str, Decimal]] = {}
    for item in filter(None, text.split(",")):
        name, _, value = item.partition("=")
        usage, _, key = name.partition(".")
        try:
            declared = gate(JevUsage(usage), key)
        except ValueError, StopIteration:
            raise SystemExit(f"no declared gate is named {name}") from None
        try:
            level = Decimal(value)
        except InvalidOperation:
            raise SystemExit(f"{name}: {value!r} is not a level") from None
        if (refusal := threshold_refusal(declared, level)) is not None:
            raise SystemExit(
                f"{name}={value} is refused ({refusal}): bounds "
                f"{declared.minimum} to {declared.maximum}, at the hundredth"
            )
        out.setdefault(usage, {})[key] = level
    return out


def report_bench(bench: Bench, models: Sequence[str], args: argparse.Namespace) -> dict[str, Any]:
    """Print one bench for every model asked, and return its figures."""
    base: Thresholds = parse_at(args.at)
    loaded = {source: load(args.dir, source.exp) for source in bench.sources}
    per_model = {
        model: [row for source, rows in loaded.items() for row in rows_for(rows, model, source)]
        for model in models
    }
    say(f"== {bench.name}  (wrong = {bench.wrong_means}; open = {bench.open_means})")
    entry: dict[str, Any] = {"transport": {}, "concluded": {}, "gates": {}, "unstable": {}}
    for model, rows in per_model.items():
        facts = transport_facts(rows)
        entry["transport"][model] = facts
        say(
            f"  {model:<11} {facts['requests']} requests, {facts['answers']} answers "
            f"({facts['refused_by_transport']} the transport would refuse), "
            f"{facts['input_tokens']} input tokens, median {facts['latency_ms_median']} ms, "
            f"p95 {facts['latency_ms_p95']} ms, retried {facts['retried']}"
        )
    if len(models) > 1:
        entry["billed_tokens"] = billed_tokens(per_model[models[0]], per_model[models[1]])
        say(f"  same request, billed tokens {models[1]} / {models[0]}: {entry['billed_tokens']}")
    levels = "the declared defaults" if not base else f"{args.at}"
    for model, rows in per_model.items():
        for name, splits in sorted(concluded(bench, rows, base).items()):
            entry["concluded"].setdefault(model, {})[name] = {
                split: vars(tally) for split, tally in sorted(splits.items())
            }
            say(f"  {model:<11} at {levels} [{name}] {split_cells(splits)}")
    for usage in bench.swept:
        for declared in JEV_GATES[usage]:
            name = f"{usage.value}.{declared.key}"
            for model, rows in per_model.items():
                if not rows:
                    continue
                swept = sweep(bench, usage, declared, rows, base)
                summary = summarize(declared, swept)
                entry["gates"].setdefault(name, {})[model] = summary
                print_gate(model, name, summary)
                if name in args.curve.split(","):
                    print_curve(model, declared, swept)
    for model, rows in per_model.items():
        if not rows:
            continue
        moving = unstable(bench, rows, base)
        entry["unstable"][model] = moving
        cases = len({case_key(row) for row in rows})
        say(f"  {model:<11} decision changing between draws: {len(moving)}/{cases} cases")
        sides = two_sided(bench, rows)
        for split, facts in (sides or {}).items():
            entry.setdefault("separation", {}).setdefault(model, {})[split] = facts
            say(f"  {model:<11} separation {split}: {json.dumps(facts)}")
        if bench.name == "memory_pin":
            entry.setdefault("pin_levels", {})[model] = pin_levels(rows)
            say(
                f"  {model:<11} level: lasting left to fade / passing pinned — "
                + ", ".join(
                    f"{level}: {facts['lasting_left_to_fade']}/{facts['passing_pinned']}"
                    for level, facts in entry["pin_levels"][model].items()
                )
            )
        if bench.name in _RERANK_BENCHES:
            floors = floor_levels(rows, bench.swept[0])
            entry.setdefault("floor_levels", {})[model] = floors
            say(
                f"  {model:<11} floor: good passages removed / off-topic passages served — "
                + ", ".join(
                    f"{level}: {facts['good_removed']}/{facts['offtopic_served']}"
                    for level, facts in floors.items()
                )
            )
        if bench.name in _SELECTION_BENCHES:
            selected = selection_levels(rows, bench.swept[0])
            entry.setdefault("selection_levels", {})[model] = selected
            say(
                f"  {model:<11} level: needed facts left aside / unrelated facts added "
                "(a message) — "
                + ", ".join(
                    f"{level}: {facts['needed_left_aside']}/{facts['unrelated_added']} "
                    f"({facts['unrelated_a_message']})"
                    for level, facts in selected.items()
                )
            )
        if bench.name == "execution_mode":
            entry.setdefault("properties", {})[model] = engine_properties(rows, base)
            for name, facts in entry["properties"][model].items():
                say(f"  {model:<11} {name}: {json.dumps(facts)}")
        alone = hidden_answers(bench, rows, base)
        if alone is not None:
            entry.setdefault("answers_alone", {})[model] = alone
            say(f"  {model:<11} each answer alone: {json.dumps(alone, ensure_ascii=False)}")
    return entry


def report_observation(
    name: str,
    exp: str,
    build: Callable[[Sequence[Row]], dict[str, Any]],
    models: Sequence[str],
    rows_dir: Path,
) -> dict[str, Any]:
    """Print a usage that applies nothing, for every model asked."""
    loaded = load(rows_dir, exp)
    say(f"== {name}  (observation: nothing is applied)")
    entry: dict[str, Any] = {}
    for model in models:
        rows = rows_for(loaded, model, Source(exp))
        if not rows:
            continue
        entry[model] = {"transport": transport_facts(rows), "reading": build(rows)}
        say(f"  {model:<11} {json.dumps(entry[model]['transport'])}")
        for key, value in entry[model]["reading"].items():
            say(f"  {model:<11} {key}: {json.dumps(value, ensure_ascii=False)}")
    return entry


def unaccounted_usages() -> list[str]:
    """Registry usages this report does not read.

    A usage added to the registry lands here until it has a bench (or a declared
    reading): a version is never said read « on every gate » while one is skipped in
    silence. So does a reading that names no bench and no observation. Every usage
    holds a gate, so none may be declared unread.

    Returns:
        The usages to give a bench, sorted; empty when the report is complete.
    """
    declared = benches()
    swept = {usage for bench in declared for usage in bench.swept}
    readers = {bench.name for bench in declared} | set(_OBSERVATIONS)
    missing = {usage for usage in JevUsage if usage not in swept | set(_READ_WITHOUT_A_SWEEP)}
    unreadable = {usage for usage, reader in _READ_WITHOUT_A_SWEEP.items() if reader not in readers}
    return sorted(usage.value for usage in missing | unreadable)


def plan(model: str, draws: int) -> list[str]:
    """The paid commands of a pass: one per experiment, its shipped request alone.

    Derived from what the report reads (each bench's sources, then the observations), so
    a usage that gains a bench is asked without a second list to keep: an experiment also
    holds the candidates it once compared, and the variant named is the shipped one.

    Args:
        model: The version to ask.
        draws: How many answers each request needs.

    Returns:
        The ``run.py`` command lines, in the order of the report.
    """
    sources = [source for bench in benches() for source in bench.sources]
    sources += [Source(exp) for exp in _OBSERVATIONS.values()]
    asked = dict.fromkeys((source.exp, source.variant) for source in sources)
    return [
        f"python -m scripts.jev_practices.run --exp {exp} --draws {draws} --model {model}"
        f" --variants {variant}"
        + (f" --split {_ASKED_SPLITS[exp]}" if exp in _ASKED_SPLITS else "")
        for exp, variant in asked
    ]


def main() -> None:
    """Report every bench for the models asked, and keep the whole of it as JSON."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", required=True, help="comma-separated, the reference first")
    parser.add_argument(
        "--plan",
        action="store_true",
        help="print the paid commands that ask the LAST model its pass, and read nothing",
    )
    parser.add_argument("--draws", type=int, default=5, help="draws a planned pass asks")
    parser.add_argument("--usage", default="", help="comma-separated benches (all by default)")
    parser.add_argument(
        "--curve", default="", help="comma-separated usage.gate whose every level is printed"
    )
    parser.add_argument(
        "--at", default="", help="usage.gate=value,...: read at these levels, not the defaults"
    )
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args()
    models = args.models.split(",")
    if missing := unaccounted_usages():
        raise SystemExit(
            f"no bench reads {', '.join(missing)}: give each one in requalify_readings.py "
            "before a version is read"
        )
    if args.plan:
        for line in plan(models[-1], args.draws):
            say(line)
        return
    wanted = {name for name in args.usage.split(",") if name}
    report: dict[str, Any] = {
        "models": models,
        "at": args.at,
        "benches": {},
    }
    for bench in benches():
        if not wanted or bench.name in wanted:
            report["benches"][bench.name] = report_bench(bench, models, args)
    builders: dict[str, Callable[[Sequence[Row]], dict[str, Any]]] = {
        "psyche_appraisal": psyche_report,
    }
    for name, build in builders.items():
        if not wanted or name in wanted:
            report["benches"][name] = report_observation(
                name, _OBSERVATIONS[name], build, models, args.dir
            )
    out = args.dir / "report"
    out.mkdir(parents=True, exist_ok=True)
    suffix = ("_" + "_".join(sorted(wanted)) if wanted else "") + ("_candidate" if args.at else "")
    (out / f"requalify{suffix}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
