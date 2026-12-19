"""Check the psyche-appraisal observation on its held-out corpus (ADR-325).

A MEASUREMENT on the PROOF account, through the production door: every invented exchange
of ``scripts/psyche/appraisal_corpus.py`` is asked the four Scores the observation asks,
with the state it builds, and each answer is folded into the band the observation compares
(``domains/agents/services/jev_psyche_appraisal.py``). What the report says, per dimension:
the labelled draws read on the right band, those read on a NEIGHBOURING band, those read on
the opposite one (the grave miss), and the confidence the right and the wrong ones had::

    python -m scripts.psyche.measure_appraisal --dry-run
    python -m scripts.psyche.measure_appraisal --draws 5
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import uuid
from collections import defaultdict
from pathlib import Path

from src.infrastructure.database.registry import import_all_models

import_all_models()

from scripts.jev_qualification import qualification_snapshot  # noqa: E402
from scripts.proof_account import proof_user  # noqa: E402
from scripts.psyche.appraisal_corpus import EXCHANGES  # noqa: E402
from src.domains.agents.services.jev_psyche_appraisal import (  # noqa: E402
    USAGE,
    answer_band,
    appraisal_questions,
    appraisal_state,
)
from src.infrastructure.database.session import get_db_context  # noqa: E402
from src.infrastructure.llm.jev_runtime import choose_many_with_jev  # noqa: E402


async def measure(draws: int, rows_out: Path | None) -> int:
    """Ask every exchange ``draws`` times and say what each dimension read."""
    snapshot, switched_on = await qualification_snapshot(USAGE)
    print(f"{USAGE.value}: slot {snapshot.readiness}, switch {'on' if switched_on else 'off'}")
    if snapshot.configuration is None:
        return 1
    async with get_db_context() as db:
        user_id = (await proof_user(db)).id
    run_id = f"{USAGE.value}-bench-{uuid.uuid4()}"
    tally: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    spent = 0.0
    rows = rows_out.open("a", encoding="utf-8") if rows_out else None
    try:
        for exchange in EXCHANGES:
            for draw in range(draws):
                attempt = await choose_many_with_jev(
                    usage=USAGE,
                    user_id=user_id,
                    run_id=run_id,
                    state=appraisal_state(exchange.person_message, exchange.assistant_answer),
                    questions=appraisal_questions(),
                    snapshot=snapshot,
                )
                spent += attempt.charge.cost_eur if attempt.charge else 0.0
                for dimension, answer in attempt.scores.items():
                    expected = exchange.bands.get(dimension)
                    read = answer_band(dimension, answer)
                    if rows is not None:
                        # The whole distribution is kept: a reading is compared on it later.
                        rows.write(
                            json.dumps(
                                {
                                    "case_id": exchange.case_id,
                                    "draw": draw,
                                    "dimension": dimension,
                                    "expected": expected,
                                    "read": read,
                                    "confidence": answer.confidence,
                                    "score": answer.score,
                                    "probabilities": answer.probabilities,
                                }
                            )
                            + "\n"
                        )
                    if expected is None:
                        continue
                    distance = abs(read - expected)
                    verdict = ("right", "neighbouring", "opposite")[distance]
                    tally[dimension][verdict].append(answer.confidence)
    finally:
        if rows is not None:
            rows.close()
    for dimension, verdicts in tally.items():
        counts = {verdict: len(values) for verdict, values in verdicts.items()}
        medians = {
            verdict: round(statistics.median(values), 2) for verdict, values in verdicts.items()
        }
        print(f"== {dimension}: {counts} median confidence {medians}")
    print(f"spend: €{spent:.4f}")
    opposite = sum(len(verdicts.get("opposite", [])) for verdicts in tally.values())
    return 1 if opposite else 0


def main() -> int:
    """Parse the arguments and run the measurement."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--draws", type=int, default=3)
    parser.add_argument("--rows-out", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.dry_run:
        print(
            f"{len(EXCHANGES)} exchanges × {args.draws} draws × {len(appraisal_questions())} Scores"
        )
        return 0
    return asyncio.run(measure(args.draws, args.rows_out))


if __name__ == "__main__":
    raise SystemExit(main())
