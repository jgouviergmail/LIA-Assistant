"""The few statistics the campaign's reports share; pure, no I/O.

A judgement is read on its probability. Three questions are asked of every shape:
does it SEPARATE the two classes (the gap between the lowest positive and the highest
negative, the area under the ROC curve), how much does an answer MOVE from one draw
to the next (the vendor's own self-consistency measure), and what does a threshold
chosen on calibration do on the split it never saw.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from statistics import mean, pstdev
from typing import Any

Row = Mapping[str, Any]


def noul_of(row: Row, key: str) -> float | None:
    """A Noul answer's probability, or None when the row has none."""
    answer = (row.get("answers") or {}).get(key)
    if isinstance(answer, dict) and isinstance(answer.get("noul"), int | float):
        return float(answer["noul"])
    return None


def score_of(row: Row, key: str) -> float | None:
    """A Score answer's position along its levels."""
    answer = (row.get("answers") or {}).get(key)
    if isinstance(answer, dict) and isinstance(answer.get("score"), int | float):
        return float(answer["score"])
    return None


def choice_of(row: Row, key: str) -> tuple[str, float, float] | None:
    """A Choice answer as (option, its probability, the provider's confidence)."""
    answer = (row.get("answers") or {}).get(key)
    if not isinstance(answer, dict) or not isinstance(answer.get("choice"), str):
        return None
    probabilities = answer.get("probabilities") or {}
    chosen = str(answer["choice"])
    return chosen, float(probabilities.get(chosen, 0.0)), float(answer.get("confidence") or 0.0)


def auc(positives: Sequence[float], negatives: Sequence[float]) -> float | None:
    """The probability that a positive scores above a negative (ties count half)."""
    if not positives or not negatives:
        return None
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in positives for n in negatives)
    return wins / (len(positives) * len(negatives))


def separation(positives: Sequence[float], negatives: Sequence[float]) -> dict[str, Any]:
    """Where the two classes sit: their nearest values and the gap between them."""
    if not positives or not negatives:
        return {}
    low, high = min(positives), max(negatives)
    return {
        "positives": len(positives),
        "negatives": len(negatives),
        "lowest_positive": round(low, 3),
        "highest_negative": round(high, 3),
        "gap": round(low - high, 3),
        "auc": round(auc(positives, negatives) or 0.0, 4),
        "positive_mean": round(mean(positives), 3),
        "negative_mean": round(mean(negatives), 3),
    }


def by_case(rows: Iterable[Row], value: Any) -> dict[str, list[float]]:
    """Every draw's value, grouped by case (rows without a value are left out)."""
    grouped: dict[str, list[float]] = defaultdict(list)
    for row in rows:
        read = value(row)
        if read is not None:
            grouped[str(row["case"])].append(float(read))
    return dict(grouped)


def movement(per_case: Mapping[str, Sequence[float]]) -> dict[str, Any]:
    """How much one case's answer moves between draws."""
    spreads = [max(values) - min(values) for values in per_case.values() if len(values) > 1]
    deviations = [pstdev(values) for values in per_case.values() if len(values) > 1]
    if not spreads:
        return {}
    ordered = sorted(spreads)
    return {
        "cases": len(spreads),
        "mean_range": round(mean(spreads), 4),
        "p95_range": round(ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))], 4),
        "max_range": round(ordered[-1], 4),
        "mean_std": round(mean(deviations), 4),
    }


def flip_rate(per_case: Mapping[str, Sequence[float]], threshold: float) -> dict[str, Any]:
    """How often two draws of the same case fall on opposite sides of a threshold."""
    pairs = flipped = unstable = 0
    for values in per_case.values():
        sides = [value >= threshold for value in values]
        case_pairs = len(sides) * (len(sides) - 1) // 2
        yes = sum(sides)
        case_flips = yes * (len(sides) - yes)
        pairs += case_pairs
        flipped += case_flips
        unstable += bool(case_flips)
    return {
        "threshold": threshold,
        "pair_flip_rate": round(flipped / pairs, 4) if pairs else None,
        "cases_that_flip": unstable,
        "cases": len(per_case),
    }


def confusion(
    labelled: Iterable[tuple[bool, float]], threshold: float
) -> dict[str, int | float | None]:
    """Counts at one threshold (a value at or above it reads as yes)."""
    tp = fp = tn = fn = 0
    for truth, value in labelled:
        said = value >= threshold
        tp += truth and said
        fn += truth and not said
        fp += (not truth) and said
        tn += (not truth) and not said
    return {
        "threshold": threshold,
        "true_yes": tp,
        "missed_yes": fn,
        "false_yes": fp,
        "true_no": tn,
        "recall": round(tp / (tp + fn), 4) if tp + fn else None,
        "precision": round(tp / (tp + fp), 4) if tp + fp else None,
    }
