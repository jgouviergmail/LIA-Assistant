"""Measure what the journal's extraction writes after a turn, on the PROOF account (J7).

A MEASUREMENT, never a gate, and never on anyone's account: it refuses every account
but the proof account (``scripts/proof_account.py``). The proof account's active entries
are PARKED (archived) for the run and given back at its end — a case must not update or
delete a note it did not write, and every case reads the same empty journal; their ids
are kept in ``--state`` so ``--cleanup`` gives them back after an interruption. It runs
the REAL ``extract_journal_entry_background`` — one model call of the
``journal_extraction`` slot per case — over the invented turns of
``observations_corpus.json``, reads what each case wrote (level, theme, confidence),
removes it, and reports what was written against what a well-calibrated extraction
should do: nothing, an observation (L0) or a rule (L1).

Run it once BEFORE a change of the extraction prompt and once after, on the same corpus:
the two reports are the before and the after. ``--cleanup`` removes what an interrupted
run left.

Usage (inside the API container, ``PYTHONPATH=/app``)::

    python scripts/journals/measure_observations.py --state /tmp/observations_parked.json \\
        --report /tmp/observations_before.json
    python scripts/journals/measure_observations.py --state /tmp/observations_parked.json \\
        --cleanup
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from src.infrastructure.database.registry import import_all_models

import_all_models()

# The application imports the agents services before the journals (the HITL chain
# reaches back into the consolidation); a script must do the same.
importlib.import_module("src.domains.agents.services")

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage  # noqa: E402
from sqlalchemy import delete, select, update  # noqa: E402

from scripts.journals import proof_journal  # noqa: E402
from scripts.proof_account import PROOF_ID_PREFIX, proof_user  # noqa: E402
from src.core.config import settings  # noqa: E402
from src.core.llm_config_helper import get_llm_config_for_agent  # noqa: E402
from src.domains.journals.extraction_service import (  # noqa: E402
    extract_journal_entry_background,
)
from src.domains.journals.models import JournalEntry  # noqa: E402
from src.domains.users.models import User  # noqa: E402
from src.infrastructure.database.session import get_db_context  # noqa: E402

#: Every case writes under its own session id, so what it wrote is found and removed.
SESSION_PREFIX = "observations-measure:"
CORPUS = Path(__file__).with_name("observations_corpus.json")


def _messages(turns: list[list[str]]) -> list[BaseMessage]:
    """The case's turns as the graph hands them over, each with an identity."""
    built: list[BaseMessage] = []
    for role, text in turns:
        kind = HumanMessage if role == "user" else AIMessage
        built.append(kind(content=text, id=str(uuid4())))
    return built


def _verdict(written: list[dict[str, Any]]) -> str:
    """What a case wrote, in the corpus's vocabulary."""
    levels = {row["level"] for row in written}
    if not levels:
        return "nothing"
    if "L1" in levels and "L0" in levels:
        return "observation+rule"
    if "L1" in levels:
        return "rule"
    return "observation"


async def _proof() -> UUID:
    async with get_db_context() as db:
        user = await proof_user(db)
    if not str(user.id).startswith(PROOF_ID_PREFIX):
        raise SystemExit("Not the proof account: refusing")
    return user.id


async def _written(uid: UUID, session_id: str) -> list[dict[str, Any]]:
    async with get_db_context() as db:
        rows = (
            await db.execute(
                select(
                    JournalEntry.level,
                    JournalEntry.theme,
                    JournalEntry.confidence,
                    JournalEntry.content,
                ).where(JournalEntry.user_id == uid, JournalEntry.session_id == session_id)
            )
        ).all()
    return [
        {"level": level, "theme": theme, "confidence": confidence, "content": content}
        for level, theme, confidence, content in rows
    ]


async def _remove(uid: UUID, session_prefix: str) -> int:
    async with get_db_context() as db:
        result = await db.execute(
            delete(JournalEntry).where(
                JournalEntry.user_id == uid,
                JournalEntry.session_id.startswith(session_prefix),
            )
        )
        await db.commit()
        return int(getattr(result, "rowcount", 0) or 0)


async def _forget_last_cost(uid: UUID) -> None:
    """A case reads the cost ITS call wrote: an earlier case's figure must not stay."""
    async with get_db_context() as db:
        await db.execute(
            update(User)
            .where(User.id == uid)
            .values(journal_last_cost_eur=None)
            .execution_options(synchronize_session=False)
        )
        await db.commit()


async def _cost(uid: UUID) -> float | None:
    """The cost the case's call wrote; None when no call wrote one (no model answer)."""
    async with get_db_context() as db:
        cost = await db.scalar(select(User.journal_last_cost_eur).where(User.id == uid))
    return None if cost is None else float(cost)


async def measure(report_path: Path, state_path: Path) -> None:
    """Run every case once on an empty journal and report what each wrote."""
    # Without the caches the slots fall back on LLM_DEFAULTS (the lifespan's own order).
    from src.infrastructure.startup.caches import init_config_caches, init_pricing_caches

    await init_pricing_caches()
    await init_config_caches()
    corpus = json.loads(await asyncio.to_thread(CORPUS.read_text, encoding="utf-8"))
    uid = await _proof()
    parked = await proof_journal.park(uid, state_path)
    try:
        if await proof_journal.active_entries(uid):
            raise SystemExit("The proof account's journal is not empty after parking: refusing")
        await _run_cases(uid, corpus, report_path, parked=len(parked))
    finally:
        await _remove(uid, SESSION_PREFIX)
        await proof_journal.give_back(uid, state_path)


async def _run_cases(uid: UUID, corpus: dict[str, Any], report_path: Path, *, parked: int) -> None:
    """One extraction per case; what it wrote is read, then removed."""
    results: list[dict[str, Any]] = []
    spent = 0.0
    for case in corpus["cases"]:
        session_id = f"{SESSION_PREFIX}{case['key']}"
        await _forget_last_cost(uid)
        started = datetime.now(UTC)
        applied = await extract_journal_entry_background(
            user_id=str(uid),
            messages=_messages(case["turns"]),
            session_id=session_id,
            user_language=corpus["language"],
            assistant_response=case["answer"],
            user_timezone=corpus["timezone"],
        )
        written = await _written(uid, session_id)
        cost = await _cost(uid)
        spent += cost or 0.0
        results.append(
            {
                "key": case["key"],
                "expect": case["expect"],
                # No cost written: the model never answered, which is no verdict at all.
                "verdict": _verdict(written) if cost is not None else "no_model_answer",
                "applied": applied,
                "written": written,
                "cost_eur": None if cost is None else round(cost, 6),
                "seconds": round((datetime.now(UTC) - started).total_seconds(), 1),
            }
        )
        print(json.dumps({k: v for k, v in results[-1].items() if k != "written"}))
        await _remove(uid, session_id)
    matrix = Counter(f"{row['expect']} -> {row['verdict']}" for row in results)
    cfg = get_llm_config_for_agent(settings, "journal_extraction")
    report = {
        "slot": {"provider": cfg.provider, "model": cfg.model},
        "parked_entries": parked,
        "cases": len(results),
        "matrix": dict(sorted(matrix.items())),
        "spent_eur": round(spent, 6),
        "results": results,
    }
    await asyncio.to_thread(
        report_path.write_text, json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(json.dumps({"matrix": report["matrix"], "spent_eur": report["spent_eur"]}))
    print(f"report written: {report_path}")


async def cleanup(state_path: Path) -> None:
    """Remove what an interrupted run wrote and give the parked entries back."""
    uid = await _proof()
    removed = await _remove(uid, SESSION_PREFIX)
    given_back = await proof_journal.give_back(uid, state_path)
    print(f"removed {removed} entries, gave {given_back} parked entries back")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="run every case and write the report here")
    parser.add_argument("--cleanup", action="store_true", help="remove what a run left")
    parser.add_argument(
        "--state", type=Path, required=True, help="where the parked entries' ids are kept"
    )
    args = parser.parse_args(argv)
    if args.cleanup:
        asyncio.run(cleanup(args.state))
    elif args.report:
        asyncio.run(measure(args.report, args.state))
    else:
        parser.error("--report or --cleanup")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
