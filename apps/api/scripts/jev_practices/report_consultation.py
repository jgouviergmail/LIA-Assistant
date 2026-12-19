"""What the SHIPPED consultation decides on its three corpora, through the product's own code.

Each kept answer of the ``shipped`` variant (the request captured from the consumer: the
listing chosen and its second key) is handed back to ``jev_consultation._accepted_path``
with the declared gates: the verdict printed is the one a turn would get, not a rule
rewritten for the report. Runs in the API container (it imports the application)::

    python -m scripts.jev_practices.report_consultation
"""

from __future__ import annotations

from collections import Counter, defaultdict
from decimal import Decimal

from scripts.jev_practices import analyze
from scripts.jev_practices.run import say
from src.domains.agents.services.planner import jev_consultation
from src.domains.agents.services.planner.consultation_paths import ReadPath
from src.domains.llm_config.jev_registry import JevUsage
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.typesafe_client import ChoiceAnswer, NoulAnswer


def _attempt(row: analyze.Row, thresholds: dict[str, Decimal]) -> DecisionAttempt:
    answers = row["answers"]
    selection = answers["selection"]
    choice = ChoiceAnswer(
        type="choice",
        choice=selection["choice"],
        confidence=float(selection["confidence"]),
        probabilities={key: float(value) for key, value in selection["probabilities"].items()},
    )
    nouls = (
        {"steering": NoulAnswer(type="noul", noul=float(answers["steering"]["noul"]))}
        if "steering" in answers
        else {}
    )
    return DecisionAttempt(
        outcome="success",
        answer=choice,
        answers={"selection": choice},
        nouls=nouls,
        thresholds=thresholds,
    )


def served(row: analyze.Row, thresholds: dict[str, Decimal]) -> str | None:
    """The listing the product would serve for this answer, or None."""
    usage = JevUsage.CONSULTATION_BOUNDED if row["gold"]["bounded"] else JevUsage.CONSULTATION_PATH
    paths = {key: ReadPath("domain", key) for key in row["gold"]["candidates"]}
    selected = jev_consultation._accepted_path(_attempt(row, thresholds), paths, usage)
    return None if selected is None else selected.tool


def main() -> None:
    """Print, per corpus, wrong listings, served listings and what each key refused."""
    rows = [
        row
        for row in analyze.load(analyze.DEFAULT_DIR, "consultation")
        if row["variant"] == "shipped"
    ]
    say(f"shipped request: {len(rows)} kept answers, {len({row['case'] for row in rows})} requests")
    for label, thresholds in (
        ("declared gates", {}),
        ("confidence 0.95", {"path": Decimal("0.95")}),
        ("confidence 0.88", {"path": Decimal("0.88")}),
        ("margin 0.10", {"steering": Decimal("0.10")}),
        ("margin 0.50", {"steering": Decimal("0.50")}),
    ):
        cells = []
        for split in ("calibration", "holdout", "fresh"):
            part = [row for row in rows if row["split"] == split]
            wrong = right = to_serve = 0
            for row in part:
                expected = row["gold"]["expected"]
                to_serve += expected != "other"
                got = served(row, thresholds)
                if got is None:
                    continue
                if got == expected:
                    right += 1
                else:
                    wrong += 1
            share = f"{right / to_serve:.0%}" if to_serve else "-"
            cells.append(f"{split}: wrong {wrong}, served {right}/{to_serve} ({share})")
        say(f"  {label:<16} " + " | ".join(cells))
    steering = defaultdict(list)
    for row in rows:
        steering[row["gold"]["expected"] != "other"].append(row["answers"]["steering"]["noul"])
    say(
        f"steering score: listings to serve max {max(steering[True]):.2f} "
        f"({len(steering[True])} answers); other requests max {max(steering[False]):.2f}"
    )
    refused = Counter()
    for row in rows:
        selection, noul = row["answers"]["selection"], row["answers"]["steering"]["noul"]
        if selection["choice"] != "other" and selection["confidence"] >= 0.92 and noul > 0.30:
            refused[(row["split"], row["case"].rsplit(":", 1)[-1], row["gold"]["expected"])] += 1
    say(f"confident listings the second key refused: {dict(refused) or 'none'}")


if __name__ == "__main__":
    main()
