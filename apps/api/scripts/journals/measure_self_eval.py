"""Measure the deferred self-evaluation with patterns read in every turn, on the PROOF account.

A MEASUREMENT, never a gate, and never on anyone's account (J4, ADR-088 point 6). Since the
journal's trusted patterns are read at EVERY turn, the extraction's self-evaluation lists
them after every turn, whatever the message; one contradiction takes a pattern out of the
turns. This measures whether the extraction holds to its instruction — a rule that was not
relevant is left alone — with patterns unrelated to the exchange.

Each case seeds the invented entries of ``self_eval_corpus.json`` (two trusted L2 patterns,
one L1 rule) on the proof account's PARKED journal, runs the REAL
``extract_journal_entry_background`` once (the ``journal_extraction`` slot) with those
entries as what the previous turn read, then reads what it recorded against each entry
(``journal_evidence_events``) and removes everything it seeded or wrote. The parked
entries' ids are kept in ``--state``; ``--cleanup`` gives them back after an interruption.

Usage (inside the API container, ``PYTHONPATH=/app``)::

    python scripts/journals/measure_self_eval.py --state /tmp/self_eval_parked.json \\
        --report /tmp/self_eval.json
    python scripts/journals/measure_self_eval.py --state /tmp/self_eval_parked.json --cleanup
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
from src.domains.journals.evidence_models import JournalEvidenceEvent  # noqa: E402
from src.domains.journals.extraction_service import (  # noqa: E402
    extract_journal_entry_background,
)
from src.domains.journals.models import JournalEntry  # noqa: E402
from src.domains.users.models import User  # noqa: E402
from src.infrastructure.database.session import get_db_context  # noqa: E402

#: What a case seeds and what its extraction writes carry this session prefix.
SESSION_PREFIX = "self-eval-measure:"
CORPUS = Path(__file__).with_name("self_eval_corpus.json")


def _messages(turns: list[list[str]]) -> list[BaseMessage]:
    """The case's turns as the graph hands them over, each with an identity."""
    return [
        (HumanMessage if role == "user" else AIMessage)(content=text, id=str(uuid4()))
        for role, text in turns
    ]


async def _proof() -> UUID:
    async with get_db_context() as db:
        user = await proof_user(db)
    if not str(user.id).startswith(PROOF_ID_PREFIX):
        raise SystemExit("Not the proof account: refusing")
    return user.id


async def _seed(uid: UUID, entries: list[dict[str, Any]], session_id: str) -> dict[str, UUID]:
    """The corpus's entries, written for one case; their ids by key."""
    seeded: dict[str, UUID] = {}
    async with get_db_context() as db:
        for entry in entries:
            identifier = uuid4()
            db.add(
                JournalEntry(
                    id=identifier,
                    user_id=uid,
                    theme=entry["theme"],
                    title=entry["title"],
                    content=entry["content"],
                    mood="reflective",
                    status="active",
                    source="conversation",
                    session_id=session_id,
                    char_count=len(entry["content"]),
                    confidence=entry["confidence"],
                    evidence_count=2 if entry["level"] == "L2" else 0,
                    level=entry["level"],
                )
            )
            seeded[entry["key"]] = identifier
        await db.commit()
    return seeded


async def _recorded(seeded: dict[str, UUID]) -> dict[str, str | None]:
    """What the extraction recorded against each seeded entry: one outcome, or none."""
    keys = {identifier: key for key, identifier in seeded.items()}
    async with get_db_context() as db:
        rows = (
            await db.execute(
                select(JournalEvidenceEvent.journal_entry_id, JournalEvidenceEvent.outcome).where(
                    JournalEvidenceEvent.journal_entry_id.in_(list(seeded.values()))
                )
            )
        ).all()
    recorded: dict[str, str | None] = dict.fromkeys(seeded)
    for entry_id, outcome in rows:
        recorded[keys[entry_id]] = str(outcome)
    return recorded


async def _remove(uid: UUID) -> int:
    """Every entry a case seeded or its extraction wrote (their events go with them)."""
    async with get_db_context() as db:
        result = await db.execute(
            delete(JournalEntry).where(
                JournalEntry.user_id == uid, JournalEntry.session_id.startswith(SESSION_PREFIX)
            )
        )
        await db.commit()
        return int(getattr(result, "rowcount", 0) or 0)


async def _cost(uid: UUID) -> float | None:
    """The cost the case's call wrote; None when no call wrote one (no model answer)."""
    async with get_db_context() as db:
        cost = await db.scalar(select(User.journal_last_cost_eur).where(User.id == uid))
    return None if cost is None else float(cost)


async def _forget_last_cost(uid: UUID) -> None:
    async with get_db_context() as db:
        await db.execute(
            update(User)
            .where(User.id == uid)
            .values(journal_last_cost_eur=None)
            .execution_options(synchronize_session=False)
        )
        await db.commit()


async def _run_case(uid: UUID, corpus: dict[str, Any], case: dict[str, Any]) -> dict[str, Any]:
    """One extraction after a turn that read every seeded entry."""
    session_id = f"{SESSION_PREFIX}{case['key']}"
    seeded = await _seed(uid, corpus["entries"], session_id)
    await _forget_last_cost(uid)
    started = datetime.now(UTC)
    await extract_journal_entry_background(
        user_id=str(uid),
        messages=_messages(case["turns"]),
        session_id=session_id,
        user_language=corpus["language"],
        assistant_response=case["answer"],
        previous_turn_injected_ids=[str(identifier) for identifier in seeded.values()],
        previous_turn_injected_revisions={str(identifier): 1 for identifier in seeded.values()},
        user_timezone=corpus["timezone"],
    )
    recorded = await _recorded(seeded)
    cost = await _cost(uid)
    await _remove(uid)
    return {
        "key": case["key"],
        "expect": case["expect"],
        "recorded": recorded if cost is not None else "no_model_answer",
        "cost_eur": None if cost is None else round(cost, 6),
        "seconds": round((datetime.now(UTC) - started).total_seconds(), 1),
    }


def _matrix(results: list[dict[str, Any]], levels: dict[str, str]) -> dict[str, int]:
    """Expected -> recorded, by entry level, over every case that got an answer."""
    counts: Counter[str] = Counter()
    for row in results:
        if not isinstance(row["recorded"], dict):
            continue
        for key, expected in row["expect"].items():
            counts[f"{levels[key]} {expected or 'none'} -> {row['recorded'][key] or 'none'}"] += 1
    return dict(sorted(counts.items()))


async def measure(report_path: Path, state_path: Path) -> None:
    """Run every case once on an empty journal and report what each recorded."""
    # Without the caches the slots fall back on LLM_DEFAULTS (the lifespan's own order).
    from src.infrastructure.startup.caches import init_config_caches, init_pricing_caches

    await init_pricing_caches()
    await init_config_caches()
    corpus = json.loads(await asyncio.to_thread(CORPUS.read_text, encoding="utf-8"))
    uid = await _proof()
    await proof_journal.park(uid, state_path)
    try:
        if await proof_journal.active_entries(uid):
            raise SystemExit("The proof account's journal is not empty after parking: refusing")
        results = []
        for case in corpus["cases"]:
            results.append(await _run_case(uid, corpus, case))
            print(json.dumps(results[-1], ensure_ascii=False))
    finally:
        await _remove(uid)
        await proof_journal.give_back(uid, state_path)
    levels = {entry["key"]: entry["level"] for entry in corpus["entries"]}
    cfg = get_llm_config_for_agent(settings, "journal_extraction")
    report = {
        "slot": {"provider": cfg.provider, "model": cfg.model},
        "cases": len(results),
        "matrix": _matrix(results, levels),
        "spent_eur": round(sum(row["cost_eur"] or 0.0 for row in results), 6),
        "results": results,
    }
    await asyncio.to_thread(
        report_path.write_text, json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    print(json.dumps({"matrix": report["matrix"], "spent_eur": report["spent_eur"]}))


async def cleanup(state_path: Path) -> None:
    """Remove what an interrupted run seeded or wrote and give the parked entries back."""
    uid = await _proof()
    removed = await _remove(uid)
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
