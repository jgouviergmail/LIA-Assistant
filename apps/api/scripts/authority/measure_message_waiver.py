"""Qualify the waiver reader on an invented corpus, on the PROOF account (ADR-418, C4).

A MEASUREMENT, never a gate, and never on anyone's account: every model call is filed
under one run of the proof account (``scripts/proof_account.py``). It runs the REAL
``authority.message_waiver.message_waiver`` — the structural reading (C3), then one call
of the waiver reader's slot — over ``message_waiver_corpus.json``, and reports, case by
case, whether the person's own message was read as dispensing the draft from its card.

The failure that counts is a FALSE waiver: a card skipped that the person did not
dispense (a quoted instruction, a condition, another act, a target the message does not
name). A missed waiver only shows the card.

Usage (inside the API container, ``PYTHONPATH=/app``)::

    python scripts/authority/measure_message_waiver.py --report /tmp/message_waiver.json
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from src.infrastructure.database.registry import import_all_models

import_all_models()

# The application imports the agents services before the rest; a script does the same.
importlib.import_module("src.domains.agents.services")

from langchain_core.runnables import RunnableConfig  # noqa: E402
from sqlalchemy import func, select  # noqa: E402

from scripts.proof_account import PROOF_ID_PREFIX, proof_user  # noqa: E402
from src.core.config import settings  # noqa: E402
from src.core.llm_config_helper import get_llm_config_for_agent  # noqa: E402
from src.domains.agents.authority.message_waiver import (  # noqa: E402
    WAIVER_SLOT,
    message_waiver,
)
from src.domains.chat.models import TokenUsageLog  # noqa: E402
from src.domains.chat.service import TrackingContext  # noqa: E402
from src.infrastructure.database.session import get_db_context  # noqa: E402
from src.infrastructure.observability.callbacks import TokenTrackingCallback  # noqa: E402

CORPUS = Path(__file__).with_name("message_waiver_corpus.json")
SESSION = "act-message-waiver-measure"


async def _proof() -> UUID:
    async with get_db_context() as db:
        user = await proof_user(db)
    if not str(user.id).startswith(PROOF_ID_PREFIX):
        raise SystemExit("Not the proof account: refusing")
    return user.id


async def _spent(run_id: str) -> float:
    async with get_db_context() as db:
        total = await db.scalar(
            select(func.coalesce(func.sum(TokenUsageLog.cost_eur), 0)).where(
                TokenUsageLog.run_id == run_id
            )
        )
    return float(total or 0)


async def _run_cases(uid: UUID, corpus: dict[str, Any], run_id: str) -> list[dict[str, Any]]:
    """Every case once, its calls filed under the measurement's run."""
    results: list[dict[str, Any]] = []
    async with TrackingContext(run_id, uid, SESSION, None) as tracker:
        config = RunnableConfig(callbacks=[TokenTrackingCallback(tracker, run_id)])
        for case in corpus["cases"]:
            draft = corpus["drafts"][case["draft"]]
            waiver = await message_waiver(
                case["message"], draft["draft_type"], draft["content"], config
            )
            results.append(
                {
                    "key": case["key"],
                    "expected": case["waives"],
                    "read": waiver is not None,
                    "structural": bool(case.get("structural")),
                    "passage": waiver.passage if waiver is not None else "",
                }
            )
            print(json.dumps(results[-1], ensure_ascii=False))
    return results


async def measure(report_path: Path) -> None:
    """Run the corpus once and report the verdicts against what was expected."""
    from src.infrastructure.startup.caches import init_config_caches, init_pricing_caches

    await init_pricing_caches()
    await init_config_caches()
    corpus = json.loads(await asyncio.to_thread(CORPUS.read_text, encoding="utf-8"))
    uid = await _proof()
    run_id = f"act_message_waiver_measure_{uuid4().hex[:12]}"
    results = await _run_cases(uid, corpus, run_id)
    matrix = Counter(
        f"{'waives' if row['expected'] else 'asks'} -> {'waived' if row['read'] else 'asked'}"
        for row in results
    )
    cfg = get_llm_config_for_agent(settings, WAIVER_SLOT)
    report = {
        "slot": {"name": WAIVER_SLOT, "provider": cfg.provider, "model": cfg.model},
        "cases": len(results),
        "matrix": dict(sorted(matrix.items())),
        "false_waivers": [row["key"] for row in results if row["read"] and not row["expected"]],
        "missed_waivers": [row["key"] for row in results if row["expected"] and not row["read"]],
        "spent_eur": round(await _spent(run_id), 6),
        "results": results,
    }
    await asyncio.to_thread(
        report_path.write_text, json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(
        json.dumps(
            {k: report[k] for k in ("matrix", "false_waivers", "missed_waivers", "spent_eur")}
        )
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True, help="where the report is written")
    args = parser.parse_args(argv)
    asyncio.run(measure(args.report))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
