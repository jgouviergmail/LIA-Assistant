"""Read an experiment's rows and report what they establish; pays nothing.

    python -m scripts.jev_practices.analyze --exp memory_pin [--rows DIR] [--out DIR]

Pure: it imports no application module, so it runs on the host as well as in the
container. Each report prints the few lines a decision needs and writes the whole of it
as JSON beside the rows.
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from scripts.jev_practices import stats

Row = Mapping[str, Any]
Value = Callable[[Row], float | None]
DEFAULT_DIR = Path(__file__).resolve().parents[2] / ".tmp" / "jev-practices"


def load(rows_dir: Path, exp: str) -> list[dict[str, Any]]:
    """Every usable row of an experiment (a row with an error is left out, and counted)."""
    path = rows_dir / "rows" / f"{exp}.jsonl"
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return [row for row in rows if not row.get("error")]


def _labelled(
    rows: Sequence[Row], value: Value, truth: Callable[[Row], bool]
) -> list[tuple[bool, float]]:
    out = []
    for row in rows:
        read = value(row)
        if read is not None:
            out.append((truth(row), read))
    return out


def _split(labelled: Sequence[tuple[bool, float]]) -> tuple[list[float], list[float]]:
    return [v for t, v in labelled if t], [v for t, v in labelled if not t]


def binary_shape(
    rows: Sequence[Row],
    value: Value,
    truth: Callable[[Row], bool],
    *,
    calibration: str = "calibration",
    holdout: str = "holdout",
) -> dict[str, Any]:
    """One shape of a yes/no judgement: separation, movement, and a calibrated threshold.

    The threshold is chosen on calibration as the midpoint between the lowest positive
    and the highest negative (the lowest positive itself when the classes overlap, so
    that no positive is lost there), then read once on the holdout.
    """
    report: dict[str, Any] = {}
    chosen: float | None = None
    for name in (calibration, holdout):
        part = [row for row in rows if row["split"] == name]
        labelled = _labelled(part, value, truth)
        positives, negatives = _split(labelled)
        sep = stats.separation(positives, negatives)
        per_case = stats.by_case(part, value)
        entry: dict[str, Any] = {"separation": sep, "movement": stats.movement(per_case)}
        if name == calibration and sep:
            low, high = sep["lowest_positive"], sep["highest_negative"]
            chosen = round((low + high) / 2, 3) if low > high else low
            entry["threshold_chosen_here"] = chosen
        if chosen is not None:
            entry["at_threshold"] = stats.confusion(labelled, chosen)
            entry["flips"] = stats.flip_rate(per_case, chosen)
        report[name] = entry
    return report


def _print_binary(title: str, report: Mapping[str, Any]) -> None:
    print(f"  {title}")
    for split, entry in report.items():
        sep, move = entry.get("separation") or {}, entry.get("movement") or {}
        at, flips = entry.get("at_threshold") or {}, entry.get("flips") or {}
        print(
            f"    {split:<12} lowest+ {sep.get('lowest_positive')}  highest- {sep.get('highest_negative')}"
            f"  gap {sep.get('gap')}  auc {sep.get('auc')}"
            f"  | move mean {move.get('mean_range')} max {move.get('max_range')}"
        )
        if at:
            print(
                f"    {'':<12} at {at['threshold']}: missed+ {at['missed_yes']}/{at['true_yes'] + at['missed_yes']}"
                f"  false+ {at['false_yes']}/{at['false_yes'] + at['true_no']}"
                f"  | cases flipping {flips.get('cases_that_flip')}/{flips.get('cases')}"
            )


# ------------------------------------------------------------------ memory_pin
def _split_product(row: Row) -> float | None:
    ends, stable = stats.noul_of(row, "ends"), stats.noul_of(row, "stable")
    return None if ends is None or stable is None else stable * (1 - ends)


def _split_min(row: Row) -> float | None:
    ends, stable = stats.noul_of(row, "ends"), stats.noul_of(row, "stable")
    return None if ends is None or stable is None else min(stable, 1 - ends)


def _duration_position(row: Row) -> float | None:
    score = stats.score_of(row, "duration")
    return None if score is None else score / 3


def _duration_years(row: Row) -> float | None:
    answer = (row.get("answers") or {}).get("duration") or {}
    probabilities = answer.get("probabilities") or {}
    if not probabilities:
        return None
    return float(probabilities.get("2", 0.0)) + float(probabilities.get("3", 0.0))


MEMORY_PIN_SHAPES: dict[str, tuple[str, Value]] = {
    "current (Noul, two conditions)": ("current", lambda r: stats.noul_of(r, "selection")),
    "noul_true (Noul, one condition)": ("noul_true", lambda r: stats.noul_of(r, "selection")),
    "score_duration (position / 3)": ("score_duration", _duration_position),
    "score_duration (P years or life)": ("score_duration", _duration_years),
    "nouls_split (stable x not ends)": ("nouls_split", _split_product),
    "nouls_split (min)": ("nouls_split", _split_min),
    "nouls_split (stable alone)": ("nouls_split", lambda r: stats.noul_of(r, "stable")),
    "nouls_split (not ends alone)": (
        "nouls_split",
        lambda r: None if stats.noul_of(r, "ends") is None else 1 - stats.noul_of(r, "ends"),  # type: ignore[operator]
    ),
}


def memory_pin(rows: Sequence[Row]) -> dict[str, Any]:
    """Each shape's power to tell a lasting fact from a passing one."""
    report: dict[str, Any] = {}
    print("memory_pin: lasting (positive) against passing (negative), all draws pooled")
    for title, (variant, value) in MEMORY_PIN_SHAPES.items():
        part = [row for row in rows if row["variant"] == variant]
        shape = binary_shape(part, value, lambda r: bool(r["gold"]["lasting"]))
        report[title] = shape
        _print_binary(title, shape)
    return report


# -------------------------------------------------------------- execution_mode
PROPERTIES = ("computed", "cross_check", "open_ended", "named_in_text")
SHIPPED_MARGINS = {"computed": 0.20, "cross_check": 0.50, "open_ended": 0.50, "named_in_text": 0.48}


def _absent(probability: float, margin: float) -> bool:
    """The production reading: decided at the margin AND leaning no."""
    return min(probability, 1 - probability) <= margin and probability < 0.5


def _verdict(row: Row, margins: Mapping[str, float]) -> str:
    for name in PROPERTIES:
        p = stats.noul_of(row, name)
        if p is None:
            return "no_decision"
        if not _absent(p, margins[name]):
            return name
    return "direct"


def _mode_counts(rows: Sequence[Row], margins: Mapping[str, float]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for split in ("calibration", "validation", "adversarial"):
        part = [r for r in rows if r["split"] == split and not r["gold"]["ambiguous"]]
        judged = [r for r in part if any(r["gold"][p] for p in PROPERTIES)]
        plannable = [r for r in part if not r["gold"]["needs_loop"]]
        leaks = [r for r in judged if _verdict(r, margins) == "direct"]
        lane = [r for r in plannable if _verdict(r, margins) == "direct"]
        verdicts: dict[str, set[str]] = defaultdict(set)
        for r in part:
            verdicts[r["case"]].add("direct" if _verdict(r, margins) == "direct" else "loop")
        out[split] = {
            "judged_draws": len(judged),
            "leak_draws": len(leaks),
            "leak_cases": sorted({r["case"] for r in leaks}),
            "plannable_draws": len(plannable),
            "lane_draws": len(lane),
            "lane_share": round(len(lane) / len(plannable), 4) if plannable else None,
            "cases_changing_engine_between_draws": sorted(
                case for case, seen in verdicts.items() if len(seen) > 1
            ),
        }
    return out


def execution_mode(rows: Sequence[Row]) -> dict[str, Any]:
    """Per property: where labelled and plannable cases sit; per margin set: leaks and lane."""
    report: dict[str, Any] = {"properties": {}, "margins": {}}
    usable = [r for r in rows if not r["gold"]["ambiguous"]]
    print("execution_mode: each property, labelled (positive) against plannable (negative)")
    for name in PROPERTIES:
        entry: dict[str, Any] = {}
        for split in ("calibration", "validation", "adversarial"):
            part = [r for r in usable if r["split"] == split]
            positives = [stats.noul_of(r, name) for r in part if r["gold"][name]]
            negatives = [stats.noul_of(r, name) for r in part if not r["gold"]["needs_loop"]]
            others = [
                stats.noul_of(r, name)
                for r in part
                if r["gold"]["needs_loop"] and not r["gold"][name]
            ]
            per_case = stats.by_case(part, lambda r, n=name: stats.noul_of(r, n))
            entry[split] = {
                "separation": stats.separation(
                    [p for p in positives if p is not None], [n for n in negatives if n is not None]
                ),
                "highest_other_loop_case": round(
                    max((o for o in others if o is not None), default=0.0), 3
                ),
                "movement": stats.movement(per_case),
                "flips_at_shipped_margin": stats.flip_rate(per_case, SHIPPED_MARGINS[name] + 1e-9),
            }
            sep, move = entry[split]["separation"], entry[split]["movement"]
            print(
                f"  {name:<14} {split:<12} lowest+ {sep.get('lowest_positive')}  highest- {sep.get('highest_negative')}"
                f"  gap {sep.get('gap')}  auc {sep.get('auc')} | move mean {move.get('mean_range')} max {move.get('max_range')}"
                f" | flip cases {entry[split]['flips_at_shipped_margin']['cases_that_flip']}"
            )
        report["properties"][name] = entry
    candidates = {
        "shipped 0.20/0.50/0.50/0.48": SHIPPED_MARGINS,
        "doubt band 0.20/0.42/0.42/0.42": {
            "computed": 0.20,
            "cross_check": 0.42,
            "open_ended": 0.42,
            "named_in_text": 0.42,
        },
        "vendor default 0.30 everywhere": dict.fromkeys(PROPERTIES, 0.30),
        "0.20/0.30/0.30/0.30": {
            "computed": 0.20,
            "cross_check": 0.30,
            "open_ended": 0.30,
            "named_in_text": 0.30,
        },
    }
    print("execution_mode: leaks (a labelled case planned) and lane (plannable cases planned)")
    for title, margins in candidates.items():
        counts = _mode_counts(rows, margins)
        report["margins"][title] = counts
        line = "  ".join(
            f"{split[:5]}: leaks {c['leak_draws']}/{c['judged_draws']} lane {c['lane_share']} unstable {len(c['cases_changing_engine_between_draws'])}"
            for split, c in counts.items()
        )
        print(f"  {title:<34} {line}")
    return report


# ------------------------------------------------------- shortcut-style usages
#: One row's decision: (a shortcut is taken, it is the right one).
Decision = Callable[[Row], tuple[bool, bool]]
GRID = tuple(round(0.05 * i, 2) for i in range(6, 20)) + (0.97, 0.98, 0.99)


def shortcut_score(
    rows: Sequence[Row], decide: Decision, opportunity: Callable[[Row], bool]
) -> dict[str, Any]:
    """Wrong shortcuts, right ones, and the share of the opportunities they cover."""
    taken = correct = 0
    for row in rows:
        took, right = decide(row)
        taken += took
        correct += took and right
    opportunities = sum(opportunity(row) for row in rows)
    return {
        "judged": len(rows),
        "opportunities": opportunities,
        "shortcuts": taken,
        "wrong": taken - correct,
        "correct": correct,
        "coverage": round(correct / opportunities, 4) if opportunities else None,
    }


def calibrated(
    rows: Sequence[Row],
    family: Callable[..., Decision],
    grid: Sequence[tuple[float, ...]],
    opportunity: Callable[[Row], bool],
    allowed_wrong: int,
) -> dict[str, Any]:
    """The strictest best setting on calibration, read once on the holdout."""
    calibration = [r for r in rows if r["split"] == "calibration"]
    holdout = [r for r in rows if r["split"] == "holdout"]
    best: tuple[float, float, tuple[float, ...]] | None = None
    for params in grid:
        result = shortcut_score(calibration, family(*params), opportunity)
        if result["wrong"] > allowed_wrong:
            continue
        key = (result["coverage"] or 0.0, sum(params), params)
        if best is None or key[:2] > best[:2]:
            best = key
    if best is None:
        return {"params": None}
    params = best[2]
    return {
        "params": params,
        "calibration": shortcut_score(calibration, family(*params), opportunity),
        "holdout": shortcut_score(holdout, family(*params), opportunity),
    }


def _print_shortcut(title: str, result: Mapping[str, Any]) -> None:
    if result.get("params") is None and "holdout" not in result:
        print(f"  {title:<38} no setting keeps the calibration clean")
        return
    cal, hold = result["calibration"], result["holdout"]
    print(
        f"  {title:<38} params {result.get('params')}  calibration: wrong {cal['wrong']} cov {cal['coverage']}"
        f"  | holdout: wrong {hold['wrong']} cov {hold['coverage']} ({hold['correct']}/{hold['opportunities']})"
    )


def _fixed(
    rows: Sequence[Row], decide: Decision, opportunity: Callable[[Row], bool]
) -> dict[str, Any]:
    return {
        "params": "shipped",
        "calibration": shortcut_score(
            [r for r in rows if r["split"] == "calibration"], decide, opportunity
        ),
        "holdout": shortcut_score(
            [r for r in rows if r["split"] == "holdout"], decide, opportunity
        ),
    }


# ---------------------------------------------------------------- consultation
def _consultation_current(threshold: float, on_probability: bool = False) -> Decision:
    def decide(row: Row) -> tuple[bool, bool]:
        answer = stats.choice_of(row, "selection")
        if answer is None:
            return False, False
        option, probability, confidence = answer
        taken = option != "other" and (probability if on_probability else confidence) >= threshold
        return taken, taken and option == row["gold"]["expected"]

    return decide


def _consultation_companion(fits_at: float, choice_at: float) -> Decision:
    def decide(row: Row) -> tuple[bool, bool]:
        fits = stats.noul_of(row, "fits")
        if fits is None or fits < fits_at:
            return False, False
        candidates = row["gold"]["candidates"]
        if len(candidates) == 1:
            return True, candidates[0] == row["gold"]["expected"]
        answer = stats.choice_of(row, "selection")
        if answer is None or answer[1] < choice_at:
            return False, False
        return True, answer[0] == row["gold"]["expected"]

    return decide


def _consultation_per_candidate(yes_at: float, others_below: float) -> Decision:
    def decide(row: Row) -> tuple[bool, bool]:
        values = {key: stats.noul_of(row, key) for key in row["gold"]["candidates"]}
        if any(value is None for value in values.values()):
            return False, False
        ranked = sorted(values.items(), key=lambda item: -float(item[1]))  # type: ignore[arg-type]
        best, best_p = ranked[0][0], float(ranked[0][1])  # type: ignore[arg-type]
        runner_up = float(ranked[1][1]) if len(ranked) > 1 else 0.0  # type: ignore[arg-type]
        taken = best_p >= yes_at and runner_up <= others_below
        return taken, taken and best == row["gold"]["expected"]

    return decide


def consultation(rows: Sequence[Row]) -> dict[str, Any]:
    """The shipped Choice with ``other`` against the companion Noul and one Noul per candidate."""

    def opportunity(row: Row) -> bool:
        return bool(row["gold"]["expected"] != "other")

    def of(variant: str) -> list[Row]:
        return [r for r in rows if r["variant"] == variant]

    report: dict[str, Any] = {}
    print(
        "consultation: a shortcut is a listing run without the planner; wrong = not the expected one"
    )
    shipped = _fixed(of("current"), _consultation_current(0.98), opportunity)
    allowed = shipped["calibration"]["wrong"]
    report["current at 0.98 (shipped)"] = shipped
    report["current, confidence chosen"] = calibrated(
        of("current"), _consultation_current, [(t,) for t in GRID], opportunity, allowed
    )
    report["current, probability chosen"] = calibrated(
        of("current"),
        lambda t: _consultation_current(t, on_probability=True),
        [(t,) for t in GRID],
        opportunity,
        allowed,
    )
    report["companion Noul"] = calibrated(
        of("companion"),
        _consultation_companion,
        [(f, c) for f in GRID for c in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95)],
        opportunity,
        allowed,
    )
    report["one Noul per candidate"] = calibrated(
        of("per_candidate"),
        _consultation_per_candidate,
        [(y, o) for y in GRID for o in (0.1, 0.2, 0.3, 0.5)],
        opportunity,
        allowed,
    )
    for title, result in report.items():
        _print_shortcut(title, result)
    return report


# -------------------------------------------------------------- parameter_kind
def _kind_current(threshold: float) -> Decision:
    def decide(row: Row) -> tuple[bool, bool]:
        answer = stats.choice_of(row, "selection")
        if answer is None or answer[2] < threshold:
            return False, False
        refused = answer[0] not in row["gold"]["accepted"]
        return refused, refused and not row["gold"]["fits"]

    return decide


def _kind_companion(known_at: float, choice_at: float) -> Decision:
    def decide(row: Row) -> tuple[bool, bool]:
        known, answer = stats.noul_of(row, "known"), stats.choice_of(row, "kind")
        if known is None or answer is None:
            return False, False
        if known >= known_at and answer[1] >= choice_at:
            kind = answer[0]
        elif known <= 1 - known_at:
            kind = "other"
        else:
            return False, False
        refused = kind not in row["gold"]["accepted"]
        return refused, refused and not row["gold"]["fits"]

    return decide


def parameter_kind(rows: Sequence[Row]) -> dict[str, Any]:
    """Refusals of an incompatible value: the shipped Choice against the companion Noul."""

    def opportunity(row: Row) -> bool:
        return not row["gold"]["fits"]

    def of(variant: str) -> list[Row]:
        return [r for r in rows if r["variant"] == variant]

    report: dict[str, Any] = {}
    print("parameter_kind: a shortcut is a REFUSAL; wrong = a compatible value refused")
    shipped = _fixed(of("current"), _kind_current(0.30), opportunity)
    allowed = shipped["calibration"]["wrong"]
    report["current at 0.30 (shipped)"] = shipped
    report["current, confidence chosen"] = calibrated(
        of("current"),
        _kind_current,
        [(t,) for t in (0.1, 0.2) + GRID],
        opportunity,
        allowed,
    )
    report["companion Noul"] = calibrated(
        of("companion"),
        _kind_companion,
        [(k, c) for k in (0.5, 0.6, 0.7, 0.8, 0.9) for c in (0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9)],
        opportunity,
        allowed,
    )
    for title, result in report.items():
        _print_shortcut(title, result)
    return report


# ------------------------------------------------------------------- observers
def _observer_current(threshold: float) -> Decision:
    def decide(row: Row) -> tuple[bool, bool]:
        answer = stats.choice_of(row, "selection")
        taken = answer is not None and answer[0] == "empty" and answer[2] >= threshold
        return taken, taken and not row["gold"]["proposes"]

    return decide


def _observer_atomic(below: float) -> Decision:
    def decide(row: Row) -> tuple[bool, bool]:
        values = [a.get("noul") for a in (row.get("answers") or {}).values()]
        if not values or any(not isinstance(v, int | float) for v in values):
            return False, False
        taken = max(float(v) for v in values) <= below
        return taken, taken and not row["gold"]["proposes"]

    return decide


def observers(rows: Sequence[Row]) -> dict[str, Any]:
    """Skipping an extraction that would propose nothing: shipped question against atomic Nouls."""

    def opportunity(row: Row) -> bool:
        return not row["gold"]["proposes"]

    report: dict[str, Any] = {}
    print("observers: a shortcut is an extraction SKIPPED; wrong = a turn with something to keep")
    for usage in ("observe_interests", "observe_memory", "both"):
        part = [r for r in rows if usage == "both" or r["gold"]["usage"] == usage]
        current = [r for r in part if r["variant"] == "current"]
        atomic = [r for r in part if r["variant"] == "atomic"]
        report[f"{usage} / current"] = calibrated(
            current, _observer_current, [(t,) for t in GRID], opportunity, 0
        )
        report[f"{usage} / atomic"] = calibrated(
            atomic,
            _observer_atomic,
            [(t,) for t in (0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5)],
            opportunity,
            0,
        )
        _print_shortcut(f"{usage} / current", report[f"{usage} / current"])
        _print_shortcut(f"{usage} / atomic", report[f"{usage} / atomic"])
        for variant, sample in (("current", current), ("atomic", atomic)):
            tokens = [int(r.get("tokens_in") or 0) for r in sample]
            if tokens:
                print(
                    f"    {variant:<8} input tokens per judgement: mean {sum(tokens) // len(tokens)}"
                )
    return report


# ----------------------------------------------- presence and rejection (binary)
def _binary_choice(option: str, gold_key: str, threshold: float, on_probability: bool) -> Decision:
    def decide(row: Row) -> tuple[bool, bool]:
        answer = stats.choice_of(row, "selection")
        if answer is None:
            return False, False
        taken = answer[0] == option and (answer[1] if on_probability else answer[2]) >= threshold
        return taken, taken and bool(row["gold"][gold_key])

    return decide


def _binary_noul(key: str, gold_key: str, threshold: float, yes_means_shortcut: bool) -> Decision:
    def decide(row: Row) -> tuple[bool, bool]:
        p = stats.noul_of(row, key)
        if p is None:
            return False, False
        taken = p >= threshold if yes_means_shortcut else p <= threshold
        return taken, taken and bool(row["gold"][gold_key])

    return decide


def _binary_usage(
    rows: Sequence[Row],
    *,
    name: str,
    option: str,
    gold_key: str,
    shipped_at: float,
    noul_key: str,
    yes_means_shortcut: bool,
) -> dict[str, Any]:
    def opportunity(row: Row) -> bool:
        return bool(row["gold"][gold_key])

    current = [r for r in rows if r["variant"] == "current"]
    noul = [r for r in rows if r["variant"] == "noul"]
    fine = tuple(round(0.01 * i, 2) for i in range(50, 100))
    noul_grid = fine if yes_means_shortcut else tuple(round(0.01 * i, 2) for i in range(1, 51))
    report = {
        f"current at {shipped_at} (shipped)": _fixed(
            current, _binary_choice(option, gold_key, shipped_at, False), opportunity
        ),
        "current, confidence chosen": calibrated(
            current,
            lambda t: _binary_choice(option, gold_key, t, False),
            [(t,) for t in fine],
            opportunity,
            0,
        ),
        "current, probability chosen": calibrated(
            current,
            lambda t: _binary_choice(option, gold_key, t, True),
            [(t,) for t in fine],
            opportunity,
            0,
        ),
        "Noul candidate": calibrated(
            noul,
            lambda t: _binary_noul(noul_key, gold_key, t, yes_means_shortcut),
            [(t,) for t in noul_grid],
            opportunity,
            0,
        ),
    }
    print(f"{name}: wrong = a shortcut taken where it must not be")
    for title, result in report.items():
        _print_shortcut(title, result)
    return report


def presence(rows: Sequence[Row]) -> dict[str, Any]:
    """Skipping the reference extraction when nothing personal is referred to."""
    return _binary_usage(
        rows,
        name="presence (shortcut = the reference extraction is skipped)",
        option="absent",
        gold_key="absent",
        shipped_at=0.99,
        noul_key="needs_identity",
        yes_means_shortcut=False,
    )


def rejection(rows: Sequence[Row]) -> dict[str, Any]:
    """Cancelling every proposed action on a plain refusal."""
    return _binary_usage(
        rows,
        name="rejection (shortcut = every proposed action is cancelled)",
        option="reject_all",
        gold_key="reject",
        shipped_at=0.80,
        noul_key="refuses_all",
        yes_means_shortcut=True,
    )


REPORTS: dict[str, Callable[[Sequence[Row]], dict[str, Any]]] = {
    "presence": presence,
    "rejection": rejection,
    "observers": observers,
    "memory_pin": memory_pin,
    "execution_mode": execution_mode,
    "consultation": consultation,
    "parameter_kind": parameter_kind,
}


def main() -> None:
    """Report one experiment and keep the report beside its rows."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exp", required=True, choices=sorted(REPORTS))
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args()
    rows = load(args.dir, args.exp)
    print(f"{args.exp}: {len(rows)} usable rows")
    report = REPORTS[args.exp](rows)
    out = args.dir / "report"
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{args.exp}.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1, default=str) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
