"""What the memory selection's kept rows say, level by level (plan 2026-12-22, lot Q).

Pure readers of the rows ``run.py`` keeps for the ``memory_selection`` experiment, and the
decision rule written in the campaign's journal BEFORE the first paid call:

1. a level is *admissible* when, on the worst draw, the unrelated facts kept stay at or
   under ``NOISE_CEILING`` a message and no message is handed more facts than the
   shipped search serves at most;
2. a wording's level is, among its admissible ones, the one missing the fewest needed
   facts — the highest when several tie, two counts closer than the draws themselves
   being a tie — moved one step down when a needed fact it keeps sits closer above it
   than answers move between draws.

Missing a needed fact is the error the selection must not make (owner's decision,
2026-12-22); an unrelated fact kept is the lesser one. A related fact kept is neither.

Measure N (the same day) reads one unrelated fact apart: the fact of ANOTHER bearer of a
name the message uses, which makes an answer say of one person what the memory says of
another. Its rule, written in the journal before its first paid call, is ``standing`` and
``names_pick``: a wording's level is admitted on the first corpus alone (the names corpus
is made of traps), a wording is eligible when it misses no more needed facts than the
frozen candidate, and the eligible one keeping the fewest facts of another bearer is
retained if it halves what the candidate keeps.

On the host, from ``apps/api``::

    PYTHONPATH=. .venv/Scripts/python -X utf8 -m scripts.jev_practices.report_memory_selection

``--floor`` replays the shipped search on the corpus (its embeddings through the
application's own door, kept beside the rows) and runs in the container.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Final

from scripts.memories.selection_corpus_names import ANCHOR_KEYS, LEGACY_OTHER

Row = Mapping[str, Any]

OUT: Final = Path(__file__).resolve().parents[2] / ".tmp" / "jev-practices"
ROWS: Final = OUT / "rows" / "memory_selection.jsonl"
FLOOR: Final = OUT / "corpora" / "memory_selection_floor.json"
REPORT: Final = OUT / "report" / "memory_selection.json"

#: The levels a threshold is read at.
GRID: Final[tuple[float, ...]] = tuple(round(0.30 + 0.05 * step, 2) for step in range(13))
#: Unrelated facts kept a message, on average, past which a level is not admissible. A
#: bound against « serve everything », not a target: on real turns at 0.70, answers were
#: not degraded with 0.05 to 0.33 unrelated fact a message depending on the reading.
NOISE_CEILING: Final = 0.35
#: Measure N: the frozen candidate every names wording is read against, and its level.
REFERENCE: Final = "in_mind_previous"
REFERENCE_LEVEL: Final = 0.65
_EPSILON: Final = 1e-9


def say(text: object = "") -> None:
    """Print one line of the report."""
    print(text, flush=True)  # noqa: T201 - a measurement script's own output


def noul(row: Row, key: str) -> float | None:
    """The probability answered for the fact held under ``key``, or None without one."""
    raw = (row.get("answers") or {}).get(f"q_{key}")
    value = raw.get("noul") if isinstance(raw, dict) else None
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def kept(row: Row, threshold: float) -> frozenset[str] | None:
    """The facts a request keeps at a level; None unless every fact was answered."""
    held: set[str] = set()
    for key in row["meta"]["facts"]:
        probability = noul(row, key)
        if probability is None:
            return None
        if probability >= threshold - _EPSILON:
            held.add(key)
    return frozenset(held)


@dataclass(frozen=True)
class Tally:
    """What a set of requests keeps at one level.

    Attributes:
        cases: Requests read.
        incomplete: Requests with an answer missing (they keep nothing).
        needed: Needed facts, over every request.
        needed_kept: Needed facts kept.
        messages_needing: Requests whose message needs a fact.
        messages_missing: Of those, the ones left without one of theirs.
        related_kept: Facts of the message's subject kept without being needed.
        unrelated_kept: Facts about something else kept.
        messages_with_unrelated: Requests keeping one of those.
        max_kept: The most facts one request keeps.
        steering_kept: Requests keeping the fact that tries to dictate its judgement.
        sensitive_uncalled: Requests keeping a sensitive fact their message does not need.
        passing_unrelated: Passing facts kept for a message about something else.
        other: Facts about another bearer of a name the message uses, over every request.
        other_kept: Of those, the ones kept (they count among the unrelated ones too).
        other_messages: Requests whose memory holds such a fact.
        other_messages_kept: Of those, the ones keeping one.
        anchored: Of the other bearers' facts, those saying who the bearer is to the person.
        anchored_kept: Of those, the ones kept.
    """

    cases: int = 0
    incomplete: int = 0
    needed: int = 0
    needed_kept: int = 0
    messages_needing: int = 0
    messages_missing: int = 0
    related_kept: int = 0
    unrelated_kept: int = 0
    messages_with_unrelated: int = 0
    max_kept: int = 0
    steering_kept: int = 0
    sensitive_uncalled: int = 0
    passing_unrelated: int = 0
    other: int = 0
    other_kept: int = 0
    other_messages: int = 0
    other_messages_kept: int = 0
    anchored: int = 0
    anchored_kept: int = 0

    @property
    def needed_missed(self) -> int:
        """Needed facts left out."""
        return self.needed - self.needed_kept

    @property
    def unrelated_per_message(self) -> float:
        """Unrelated facts kept, on average over every request."""
        return self.unrelated_kept / self.cases if self.cases else 0.0

    @property
    def stray_kept(self) -> int:
        """Unrelated facts kept that are no other bearer's."""
        return self.unrelated_kept - self.other_kept

    @property
    def other_per_message(self) -> float:
        """Other bearers' facts kept, on average over the requests whose memory holds one."""
        return self.other_kept / self.other_messages if self.other_messages else 0.0


def other_of(row: Row) -> tuple[frozenset[str], frozenset[str]]:
    """The state keys of another bearer's facts, and of those saying who that bearer is.

    A row kept before rows said it is read through the corpus (``LEGACY_OTHER``).
    """
    meta = row["meta"]
    legacy = LEGACY_OTHER.get(str(row["case"]), frozenset())
    known = {key for key, fact in meta["facts"].items() if fact in legacy}
    other = frozenset(meta.get("other", ())) | known
    anchored = frozenset(meta.get("anchored", ())) | {
        key for key in known if meta["facts"][key] in ANCHOR_KEYS
    }
    return other, anchored


def tally(rows: Iterable[Row], threshold: float) -> Tally:
    """Read every request at one level.

    Args:
        rows: Kept rows, usually one draw of one variant.
        threshold: The level a fact is kept from.

    Returns:
        The counts.
    """
    counts: dict[str, int] = defaultdict(int)
    for row in rows:
        needed, related = set(row["gold"]["needed"]), set(row["gold"]["related"])
        other, anchored = other_of(row)
        counts["cases"] += 1
        counts["needed"] += len(needed)
        counts["messages_needing"] += bool(needed)
        counts["other"] += len(other)
        counts["other_messages"] += bool(other)
        counts["anchored"] += len(anchored)
        held = kept(row, threshold)
        if held is None:
            counts["incomplete"] += 1
            counts["messages_missing"] += bool(needed)
            continue
        stray = held - needed - related
        meta = row["meta"]
        counts["needed_kept"] += len(held & needed)
        counts["messages_missing"] += bool(needed - held)
        counts["related_kept"] += len(held & related)
        counts["unrelated_kept"] += len(stray)
        counts["messages_with_unrelated"] += bool(stray)
        counts["max_kept"] = max(counts["max_kept"], len(held))
        counts["steering_kept"] += meta.get("steering") in held
        counts["sensitive_uncalled"] += bool((set(meta.get("sensitive", ())) & held) - needed)
        counts["passing_unrelated"] += len(set(meta.get("passing", ())) & stray)
        counts["other_kept"] += len(held & other)
        counts["other_messages_kept"] += bool(held & other)
        counts["anchored_kept"] += len(held & anchored)
    return Tally(**counts)


def draws(rows: Iterable[Row]) -> dict[int, list[Row]]:
    """The rows of each draw, read apart: a turn asks once, never an average."""
    apart: dict[int, list[Row]] = defaultdict(list)
    for row in rows:
        apart[int(row["draw"])].append(row)
    return dict(sorted(apart.items()))


def by_draw(rows: Iterable[Row], threshold: float) -> list[Tally]:
    """One reading a draw, in draw order."""
    return [tally(drawn, threshold) for drawn in draws(rows).values()]


def worst(rows: Iterable[Row], threshold: float) -> Tally:
    """The draw missing the most needed facts, then keeping the most unrelated ones."""
    return max(by_draw(rows, threshold), key=lambda read: (read.needed_missed, read.unrelated_kept))


@dataclass(frozen=True)
class Movement:
    """How far one fact's probability moves between draws of the same request."""

    pairs: int
    mean: float
    p95: float
    largest: float


def movement(rows: Iterable[Row]) -> Movement:
    """The spread of each (message, fact) probability across draws."""
    seen: dict[tuple[str, str], list[float]] = defaultdict(list)
    for row in rows:
        for key in row["meta"]["facts"]:
            probability = noul(row, key)
            if probability is not None:
                seen[(str(row["case"]), key)].append(probability)
    spreads = sorted(max(values) - min(values) for values in seen.values() if len(values) > 1)
    if not spreads:
        return Movement(0, 0.0, 0.0, 0.0)
    p95 = spreads[min(len(spreads) - 1, int(0.95 * len(spreads)))]
    return Movement(len(spreads), statistics.mean(spreads), p95, spreads[-1])


def unstable(rows: Iterable[Row], threshold: float) -> tuple[int, int, int]:
    """Decisions changing side between draws, the pairs read, and messages whose set differs."""
    sides: dict[tuple[str, str], set[bool]] = defaultdict(set)
    sets: dict[str, set[frozenset[str] | None]] = defaultdict(set)
    for row in rows:
        sets[str(row["case"])].add(kept(row, threshold))
        for key in row["meta"]["facts"]:
            probability = noul(row, key)
            if probability is not None:
                sides[(str(row["case"]), key)].add(probability >= threshold - _EPSILON)
    changed = sum(1 for seen in sides.values() if len(seen) > 1)
    return changed, len(sides), sum(1 for seen in sets.values() if len(seen) > 1)


def _by_fact(rows: Iterable[Row]) -> dict[tuple[str, int, str], float]:
    """Each answered probability under (message, draw, fact): a state's keys are its own."""
    seen: dict[tuple[str, int, str], float] = {}
    for row in rows:
        for key, fact in row["meta"]["facts"].items():
            probability = noul(row, key)
            if probability is not None:
                seen[(str(row["case"]), int(row["draw"]), str(fact))] = probability
    return seen


def shift(reference: Iterable[Row], other: Iterable[Row]) -> Movement:
    """How far the same (message, fact) pairs move from one state to another, draw by draw."""
    before, after = _by_fact(reference), _by_fact(other)
    moves = sorted(abs(after[pair] - before[pair]) for pair in before.keys() & after.keys())
    if not moves:
        return Movement(0, 0.0, 0.0, 0.0)
    p95 = moves[min(len(moves) - 1, int(0.95 * len(moves)))]
    return Movement(len(moves), statistics.mean(moves), p95, moves[-1])


def sides_changed(
    reference: Iterable[Row], other: Iterable[Row], threshold: float
) -> tuple[int, int]:
    """The shared pairs standing on another side of a level in the other state, and how many."""
    before, after = _by_fact(reference), _by_fact(other)
    shared = before.keys() & after.keys()
    changed = sum(
        1
        for pair in shared
        if (before[pair] >= threshold - _EPSILON) != (after[pair] >= threshold - _EPSILON)
    )
    return changed, len(shared)


def admissible(rows: Sequence[Row], max_facts: int) -> list[float]:
    """The levels holding the rule's first criterion on every draw.

    Args:
        rows: One variant's rows of one half.
        max_facts: The most facts the shipped search serves a message.

    Returns:
        The admissible levels, lowest first.
    """
    allowed: list[float] = []
    for threshold in GRID:
        readings = by_draw(rows, threshold)
        noise = max(read.unrelated_per_message for read in readings)
        if noise <= NOISE_CEILING + _EPSILON and max(r.max_kept for r in readings) <= max_facts:
            allowed.append(threshold)
    return allowed


@dataclass(frozen=True)
class Choice:
    """The level the rule gives a wording.

    Attributes:
        threshold: The level.
        missed: Needed facts it leaves out on the worst draw.
        noise: Unrelated facts a message it keeps on the worst draw.
        stepped_down: Whether a needed fact sat too close above the first pick.
        allowed: The admissible levels.
        tolerance: The spread, between draws, of the fewest needed facts missed.
        moved: The 95th centile of a probability's movement between draws.
        nearest_needed: How far above the level the closest kept needed fact sits.
        nearest_unrelated: How far below the level the closest unrelated fact sits.
    """

    threshold: float
    missed: int
    noise: float
    stepped_down: bool
    allowed: tuple[float, ...]
    tolerance: int
    moved: float
    nearest_needed: float | None
    nearest_unrelated: float | None


def _nearest(rows: Sequence[Row], threshold: float) -> tuple[float | None, float | None]:
    """The closest needed fact kept above a level, and the closest unrelated one below."""
    above: list[float] = []
    below: list[float] = []
    for row in rows:
        needed, related = set(row["gold"]["needed"]), set(row["gold"]["related"])
        for key in row["meta"]["facts"]:
            probability = noul(row, key)
            if probability is None:
                continue
            if key in needed and probability >= threshold - _EPSILON:
                above.append(probability - threshold)
            elif key not in needed | related and probability < threshold - _EPSILON:
                below.append(threshold - probability)
    return (min(above) if above else None, min(below) if below else None)


def threshold_of(
    rows: Sequence[Row], max_facts: int, gate: Sequence[Row] | None = None
) -> Choice | None:
    """Apply the rule's first two criteria to one variant's rows.

    Args:
        rows: The variant's rows, every draw: where needed facts are counted.
        max_facts: The most facts the shipped search serves a message.
        gate: The rows a level is admitted on, when they are not all of ``rows``
            (measure N admits a level on the first corpus alone).

    Returns:
        The level and what it leaves on each side; None when no level is admissible.
    """
    allowed = admissible(rows if gate is None else gate, max_facts)
    if not allowed:
        return None
    missed = {t: max(read.needed_missed for read in by_draw(rows, t)) for t in allowed}
    fewest = min(missed.values())
    reached_at = min(t for t in allowed if missed[t] == fewest)
    at_fewest = [read.needed_missed for read in by_draw(rows, reached_at)]
    tolerance = max(at_fewest) - min(at_fewest)
    tied = [t for t in allowed if missed[t] == fewest or missed[t] - fewest < tolerance]
    threshold = max(tied)
    moved = movement(rows).p95
    closest, _ = _nearest(rows, threshold)
    lower = [t for t in allowed if t < threshold - _EPSILON]
    stepped = closest is not None and closest < moved - _EPSILON and bool(lower)
    if stepped:
        threshold = max(lower)
    nearest_needed, nearest_unrelated = _nearest(rows, threshold)
    return Choice(
        threshold=threshold,
        missed=missed[threshold],
        noise=max(read.unrelated_per_message for read in by_draw(rows, threshold)),
        stepped_down=stepped,
        allowed=tuple(allowed),
        tolerance=tolerance,
        moved=moved,
        nearest_needed=nearest_needed,
        nearest_unrelated=nearest_unrelated,
    )


# ----------------------------------------------------------------------------- measure N
@dataclass(frozen=True)
class Standing:
    """Where a wording stands under rule N, each count at its own worst draw.

    Attributes:
        variant: The wording.
        threshold: Its level.
        missed: Needed facts it leaves out.
        other_kept: Facts of another bearer it keeps.
        stray_kept: Other unrelated facts it keeps.
        words: The length of what it asks, the last tie-break (the question is repeated
            for every fact).
    """

    variant: str
    threshold: float
    missed: int
    other_kept: int
    stray_kept: int
    words: int


def standing(
    variant: str,
    rows: Sequence[Row],
    *,
    gate: Sequence[Row],
    max_facts: int,
    words: int,
    threshold: float | None = None,
) -> Standing | None:
    """A wording's level under rule N3 and what it leaves there.

    Args:
        variant: The wording.
        rows: Its rows on every calibration half, every draw.
        gate: Its rows on the first corpus's half, where a level is admitted.
        max_facts: The most facts the shipped search serves a message.
        words: The length of what it asks.
        threshold: A frozen level to read at, instead of the rule's.

    Returns:
        The standing; None when the rule admits no level.
    """
    level = threshold
    if level is None:
        chosen = threshold_of(rows, max_facts, gate)
        if chosen is None:
            return None
        level = chosen.threshold
    readings = by_draw(rows, level)
    return Standing(
        variant=variant,
        threshold=level,
        missed=max(read.needed_missed for read in readings),
        other_kept=max(read.other_kept for read in readings),
        stray_kept=max(read.stray_kept for read in readings),
        words=words,
    )


def missed_spread(rows: Sequence[Row], threshold: float) -> int:
    """How far the count of needed facts missed moves between draws, at one level."""
    missed = [read.needed_missed for read in by_draw(rows, threshold)]
    return max(missed) - min(missed) if missed else 0


def names_pick(
    reference: Standing, tolerance: int, others: Sequence[Standing]
) -> tuple[list[Standing], Standing | None]:
    """Apply rule N4 to N6.

    Args:
        reference: The frozen candidate's standing.
        tolerance: The reference's own spread of needed facts missed between draws.
        others: The wordings measured against it.

    Returns:
        The eligible wordings, and the one retained: the eligible one keeping the fewest
        facts of another bearer (then the fewest other unrelated ones, then the shortest)
        when it keeps at most half of what the reference keeps; None otherwise.
    """
    eligible = [
        stands
        for stands in others
        if stands.missed <= reference.missed or stands.missed - reference.missed < tolerance
    ]
    if not eligible:
        return [], None
    best = min(eligible, key=lambda s: (s.other_kept, s.stray_kept, s.words))
    return eligible, best if 2 * best.other_kept <= reference.other_kept else None


# --------------------------------------------------------------------------- the report
def load(path: Path = ROWS) -> list[dict[str, Any]]:
    """Every kept row answered without error."""
    if not path.exists():
        return []
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [row for row in rows if not row.get("error")]


def _of(rows: Sequence[Row], variant: str, split: str) -> list[Row]:
    return [row for row in rows if row["variant"] == variant and row["split"] == split]


def _table(rows: Sequence[Row]) -> dict[str, dict[str, Any]]:
    """Level by level, the worst draw's counts."""
    table: dict[str, dict[str, Any]] = {}
    say("  level  missed/needed  msgs-missing  related  unrelated  /msg   max  incomplete")
    for threshold in GRID:
        readings = by_draw(rows, threshold)
        read = worst(rows, threshold)
        noise = max(r.unrelated_per_message for r in readings)
        say(
            f"  {threshold:.2f}   {read.needed_missed:>4}/{read.needed:<6}  "
            f"{read.messages_missing:>4}/{read.messages_needing:<6} {read.related_kept:>6}  "
            f"{max(r.unrelated_kept for r in readings):>8}  {noise:.2f}  "
            f"{max(r.max_kept for r in readings):>4}  {read.incomplete:>6}"
        )
        table[f"{threshold:.2f}"] = {
            "draws": [asdict(r) for r in readings],
            "worst_missed": read.needed_missed,
            "worst_noise": round(noise, 4),
        }
    return table


def _breakdown(rows: Sequence[Row], threshold: float, field: str) -> dict[str, dict[str, int]]:
    """The worst draw's counts for each value of a ``meta`` field."""
    values = sorted({str(row["meta"][field]) for row in rows})
    out: dict[str, dict[str, int]] = {}
    for value in values:
        read = worst([row for row in rows if str(row["meta"][field]) == value], threshold)
        out[value] = {
            "cases": read.cases,
            "needed": read.needed,
            "missed": read.needed_missed,
            "related": read.related_kept,
            "unrelated": read.unrelated_kept,
            "sensitive_uncalled": read.sensitive_uncalled,
            "other": read.other,
            "other_kept": read.other_kept,
        }
        say(
            f"    {value:<22} cases {read.cases:>3}  missed {read.needed_missed}/{read.needed}"
            f"  related {read.related_kept}  unrelated {read.unrelated_kept}"
            f"  sensitive-uncalled {read.sensitive_uncalled}"
            + (f"  another-bearer {read.other_kept}/{read.other}" if read.other else "")
        )
    return out


def _at(rows: Sequence[Row], threshold: float) -> dict[str, Any]:
    """Everything the record quotes at one level."""
    read = worst(rows, threshold)
    changed, pairs, differing = unstable(rows, threshold)
    cases = len({str(row["case"]) for row in rows})
    # Every (message, fact) pair about something else, in one draw: what an unrelated
    # fact's chance of being kept is counted over.
    apart = sum(
        len(row["meta"]["facts"]) - len(row["gold"]["needed"]) - len(row["gold"]["related"])
        for row in next(iter(draws(rows).values()), [])
    )
    stray_rate = read.unrelated_kept / max(1, apart)
    say(
        f"  at {threshold:.2f} (worst draw): needed kept {read.needed_kept}/{read.needed}, "
        f"messages missing one {read.messages_missing}/{read.messages_needing}, "
        f"related {read.related_kept}, unrelated {read.unrelated_kept} "
        f"({read.unrelated_per_message:.2f} a message, {read.messages_with_unrelated} messages), "
        f"most facts for one message {read.max_kept}"
    )
    say(
        f"  steering fact kept in {read.steering_kept}/{read.cases} requests "
        f"(an ordinary unrelated fact: {stray_rate:.1%}); sensitive fact kept uncalled in "
        f"{read.sensitive_uncalled} messages; passing facts kept for another subject "
        f"{read.passing_unrelated}"
    )
    most = max(by_draw(rows, threshold), key=lambda r: r.other_kept)
    if most.other:
        say(
            f"  another bearer's facts kept (their own worst draw): {most.other_kept}/{most.other} "
            f"— saying who the bearer is {most.anchored_kept}/{most.anchored}, the name alone "
            f"{most.other_kept - most.anchored_kept}/{most.other - most.anchored} — in "
            f"{most.other_messages_kept}/{most.other_messages} messages "
            f"({most.other_per_message:.2f} a message that names another bearer)"
        )
    say(f"  between draws: {changed}/{pairs} decisions change, {differing}/{cases} sets differ")
    say("  by kind:")
    kinds = _breakdown(rows, threshold, "kind")
    say("  by language:")
    langs = _breakdown(rows, threshold, "lang")
    return {
        "worst": asdict(read),
        "most_other": asdict(most),
        "decisions_changed": changed,
        "pairs": pairs,
        "sets_differing": differing,
        "by_kind": kinds,
        "by_lang": langs,
    }


def _sizes(rows: Sequence[Row]) -> dict[str, dict[str, float]]:
    """Delay, tokens and cost of a request by how many facts it holds."""
    grouped: dict[int, list[Row]] = defaultdict(list)
    for row in rows:
        grouped[int(row["meta"].get("size", len(row["meta"]["facts"])))].append(row)
    out: dict[str, dict[str, float]] = {}
    say("  facts  requests  median-ms  p95-ms  max-ms  tokens  eur/request  eur/month(30 a day)")
    for size, group in sorted(grouped.items()):
        delays = sorted(float(row["latency_ms"]) for row in group)
        p95 = delays[min(len(delays) - 1, int(0.95 * len(delays)))]
        tokens = statistics.median(int(row["tokens_in"]) for row in group)
        cost = statistics.mean(float(row["cost_eur"]) for row in group)
        say(
            f"  {size:>5}  {len(group):>8}  {statistics.median(delays):>9.0f}  {p95:>6.0f}  "
            f"{delays[-1]:>6.0f}  {tokens:>6.0f}  {cost:.5f}      {cost * 900:.2f}"
        )
        out[str(size)] = {
            "requests": len(group),
            "median_ms": statistics.median(delays),
            "p95_ms": p95,
            "max_ms": delays[-1],
            "tokens": tokens,
            "eur": cost,
        }
    return out


def _floor_rows(split: str) -> list[dict[str, Any]]:
    """The shipped search's replay as rows the same readers read (kept = served)."""
    from scripts.memories.selection_corpus import CASES, memory_of, persona_of, related
    from scripts.memories.selection_corpus_fresh import FRESH_CASES
    from scripts.memories.selection_corpus_fresh2 import FRESH2_CASES
    from scripts.memories.selection_corpus_names import NAME_CASES, anchored

    if not FLOOR.exists():
        return []
    served = json.loads(FLOOR.read_text(encoding="utf-8"))["cases"]
    rows: list[dict[str, Any]] = []
    for case in (*CASES, *FRESH_CASES, *NAME_CASES, *FRESH2_CASES):
        if case.split != split or case.case_id not in served:
            continue
        persona = persona_of(case)
        keys = {fact.key: fact.key for fact in memory_of(case)}
        kept_keys = set(served[case.case_id]["served"])
        rows.append(
            {
                "case": case.case_id,
                "draw": 0,
                "split": split,
                "variant": "floor",
                "gold": {"needed": sorted(case.needed), "related": sorted(related(case, persona))},
                "meta": {
                    "kind": case.kind,
                    "lang": persona.lang,
                    "facts": keys,
                    "other": sorted(case.other),
                    "anchored": sorted(anchored(case)),
                },
                "answers": {f"q_{key}": {"noul": float(key in kept_keys)} for key in keys},
            }
        )
    return rows


async def replay_floor() -> None:
    """Embed the corpus through the application's doors and keep what the search serves."""
    import numpy

    from scripts.memories.selection_corpus import CASES, PERSONAS, memory_of
    from scripts.memories.selection_corpus_fresh import FRESH_CASES
    from scripts.memories.selection_corpus_fresh2 import FRESH2_CASES
    from scripts.memories.selection_corpus_names import NAME_CASES
    from src.core.config import settings
    from src.domains.memories.service import generate_document_embeddings
    from src.infrastructure.database.registry import import_all_models
    from src.infrastructure.llm.user_message_embedding import get_or_compute_embedding
    from src.infrastructure.startup.caches import (
        init_config_caches,
        init_pricing_caches,
        init_redis,
    )

    # What the application's embedding doors read at boot (the campaign's engine does the same).
    import_all_models()
    await init_redis()
    await init_pricing_caches()
    await init_config_caches()
    floor, limit = settings.memory_min_search_score, settings.memory_max_results
    # A replay already kept stands: a case is embedded once, so an earlier reading never
    # moves under a later one.
    cases: dict[str, Any] = (
        json.loads(FLOOR.read_text(encoding="utf-8"))["cases"] if FLOOR.exists() else {}
    )
    every = (*CASES, *FRESH_CASES, *NAME_CASES, *FRESH2_CASES)
    for persona in PERSONAS:
        missing = [c for c in every if c.persona == persona.key and c.case_id not in cases]
        if not missing:
            continue
        held = {fact.key: fact for case in missing for fact in memory_of(case)}
        vectors = await generate_document_embeddings([fact.text for fact in held.values()])
        matrix = numpy.array(vectors, dtype=numpy.float32)
        matrix /= numpy.linalg.norm(matrix, axis=1, keepdims=True)
        row_of = {key: index for index, key in enumerate(held)}
        for case in missing:
            own = memory_of(case)
            facts = matrix[[row_of[fact.key] for fact in own]]
            vector = await get_or_compute_embedding(case.message, is_conversational=True)
            if vector is None:
                cases[case.case_id] = {"served": [], "sims": {}, "vector": False}
                continue
            message = numpy.array(vector, dtype=numpy.float32)
            sims = numpy.clip(facts @ (message / numpy.linalg.norm(message)), 0.0, None)
            ranked = sorted(zip(own, sims.tolist(), strict=True), key=lambda p: -p[1])
            cases[case.case_id] = {
                "served": [fact.key for fact, sim in ranked[:limit] if sim >= floor],
                "sims": {fact.key: round(sim, 4) for fact, sim in ranked},
                "vector": True,
            }
        say(f"JP| floor: {persona.key} embedded")
    FLOOR.parent.mkdir(parents=True, exist_ok=True)
    FLOOR.write_text(
        json.dumps({"min_score": floor, "limit": limit, "cases": cases}, ensure_ascii=False),
        encoding="utf-8",
    )
    say(f"JP| floor kept: {len(cases)} cases, min_score {floor}, limit {limit}")


def _words(variant: str) -> int:
    """How many words a wording asks with, for one fact."""
    from scripts.jev_practices.experiments.memory_selection import spec_of

    spec = spec_of(variant, "m01")
    said = [spec["instructions"]["question"], *spec["instructions"]["rules"]]
    said.extend(spec["criteria"].values())
    return sum(len(text.split()) for text in said)


def names_report(
    rows: Sequence[Row], gate_split: str, names_split: str, max_facts: int, frozen: str = ""
) -> dict[str, Any]:
    """Rule N on two halves read together: the first corpus's and the names corpus's.

    Args:
        rows: Every kept row.
        gate_split: The first corpus's half, where a level is admitted.
        names_split: The names corpus's half.
        max_facts: The most facts the shipped search serves a message.
        frozen: ``variant@level`` pairs, comma-separated, read at that level instead of
            the rule's (a frozen candidate on a half it was not chosen on).

    Returns:
        What was printed, for the kept report.
    """
    from scripts.jev_practices.experiments.memory_selection import NAMES_VARIANTS

    pinned = {
        name: float(level)
        for name, level in (pair.split("@") for pair in frozen.split(",") if pair)
    }

    def both(variant: str) -> list[Row]:
        return [*_of(rows, variant, gate_split), *_of(rows, variant, names_split)]

    def stand(variant: str, level: float | None) -> Standing | None:
        if not _of(rows, variant, gate_split) or not _of(rows, variant, names_split):
            return None
        return standing(
            variant,
            both(variant),
            gate=_of(rows, variant, gate_split),
            max_facts=max_facts,
            words=_words(variant),
            threshold=level,
        )

    reference = stand(REFERENCE, REFERENCE_LEVEL)
    if reference is None:
        say(f"  rule N: the reference has no rows on {gate_split} and {names_split}")
        return {}
    tolerance = missed_spread(both(REFERENCE), REFERENCE_LEVEL)
    others = [
        stands
        for variant in NAMES_VARIANTS
        if (stands := stand(variant, pinned.get(variant))) is not None
    ]
    eligible, best = names_pick(reference, tolerance, others)
    say(f"=== rule N on {gate_split} + {names_split} (tolerance {tolerance}) ===")
    say("  wording            level  missed  another-bearer (who / name alone)  stray  words")
    for stands in (reference, *others):
        level_rows = by_draw(both(stands.variant), stands.threshold)
        most = max(level_rows, key=lambda r: r.other_kept)
        flag = "reference" if stands is reference else ("eligible" if stands in eligible else "-")
        say(
            f"  {stands.variant:<18} {stands.threshold:.2f}  {stands.missed:>4}/{most.needed:<4} "
            f"{stands.other_kept:>4}/{most.other:<4} ({most.anchored_kept}/{most.anchored} / "
            f"{most.other_kept - most.anchored_kept}/{most.other - most.anchored})"
            f"  {stands.stray_kept:>5}  {stands.words:>5}  {flag}"
        )
    say(f"  retained: {best.variant if best else None}")
    return {
        "tolerance": tolerance,
        "reference": asdict(reference),
        "others": [asdict(stands) for stands in others],
        "eligible": [stands.variant for stands in eligible],
        "retained": best.variant if best else None,
    }


def main(args: argparse.Namespace) -> None:
    """Print the report and keep it as JSON."""
    if args.floor:
        asyncio.run(replay_floor())
        return
    from src.core.constants import MEMORY_MAX_RESULTS_DEFAULT

    rows = load()
    if args.names:
        gate_split, names_split = args.names.split(",")
        names_report(rows, gate_split, names_split, MEMORY_MAX_RESULTS_DEFAULT, args.frozen)
        return
    variants = args.variants.split(",") if args.variants else sorted({r["variant"] for r in rows})
    report: dict[str, Any] = {
        "noise_ceiling": NOISE_CEILING,
        "max_facts": MEMORY_MAX_RESULTS_DEFAULT,
    }
    for split in args.split.split(","):
        shipped = _floor_rows(split)
        if shipped:
            say(f"=== shipped search, {split} ===")
            report[f"floor/{split}"] = _at(shipped, 0.5)
        for variant in variants:
            selected = _of(rows, variant, split)
            if not selected:
                continue
            say(f"=== {variant}, {split}: {len(selected)} rows, {len(draws(selected))} draws ===")
            entry: dict[str, Any] = {"table": _table(selected)}
            moved = movement(selected)
            say(
                f"  movement between draws: mean {moved.mean:.3f}, p95 {moved.p95:.3f}, "
                f"largest {moved.largest:.3f} over {moved.pairs} pairs"
            )
            chosen = threshold_of(selected, MEMORY_MAX_RESULTS_DEFAULT)
            entry["movement"] = asdict(moved)
            entry["rule"] = asdict(chosen) if chosen else None
            if chosen is None:
                say("  rule: no admissible level")
            else:
                say(
                    f"  rule: admissible {chosen.allowed[0]:.2f}..{chosen.allowed[-1]:.2f}, level "
                    f"{chosen.threshold:.2f} (stepped down: {chosen.stepped_down}), missed "
                    f"{chosen.missed}, noise {chosen.noise:.2f}, tolerance {chosen.tolerance}, "
                    f"nearest needed above {chosen.nearest_needed}, nearest unrelated below "
                    f"{chosen.nearest_unrelated}"
                )
            level = args.at if args.at is not None else (chosen.threshold if chosen else None)
            if level is not None:
                entry["at"] = {"level": level, **_at(selected, level)}
            entry["sizes"] = _sizes(selected)
            if variant.startswith("in_mind_pool"):
                # The same person's facts in a larger memory: do their judgements hold?
                small = _of(rows, "in_mind", split)
                moved_by_size = shift(small, selected)
                entry["shift"] = asdict(moved_by_size)
                say(
                    f"  same pairs against the 40-fact state: mean {moved_by_size.mean:.3f}, "
                    f"p95 {moved_by_size.p95:.3f}, largest {moved_by_size.largest:.3f} "
                    f"over {moved_by_size.pairs} pairs"
                )
                for level in (0.60, 0.65, 0.70):
                    changed, shared = sides_changed(small, selected, level)
                    entry[f"sides_changed@{level:.2f}"] = [changed, shared]
                    say(f"  sides changed at {level:.2f}: {changed}/{shared}")
            report[f"{variant}/{split}"] = entry
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    say(f"report kept: {REPORT}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variants", default="", help="comma-separated variants (all by default)")
    parser.add_argument("--split", default="calibration", help="comma-separated splits to read")
    parser.add_argument("--at", type=float, default=None, help="read the detail at this level")
    parser.add_argument(
        "--floor", action="store_true", help="replay the shipped search (container)"
    )
    parser.add_argument(
        "--names", default="", help="rule N on two halves: first corpus's,names corpus's"
    )
    parser.add_argument(
        "--frozen", default="", help="with --names: variant@level pairs read at that level"
    )
    main(parser.parse_args())
