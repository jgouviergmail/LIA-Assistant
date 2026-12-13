"""Measure the recurrence evidence the REAL consolidation records, on the PROOF account (J7).

A MEASUREMENT, never a gate, and never on anyone's account: it refuses every account but
the proof account (``scripts/proof_account.py``). The proof account's active journal
entries are parked for the run (``proof_journal``); the INVENTED rules and exchanges of
``recurrence_corpus.json`` are written, the rules three days before the run so that the
exchanges are said after them; ONE real consolidation runs (the ``journal_consolidation``
slot: one paid model call); what it recorded as recurrence is read against the corpus's
labels — which rule each line of the person restates or goes against — then everything
it wrote is removed, the account's journal fields restored and the parked entries given
back. ``--cleanup`` does the same after an interruption, from ``--state``.

Usage (inside the API container, ``PYTHONPATH=/app``)::

    python scripts/journals/measure_recurrence.py --state /tmp/recurrence_state.json \\
        --report /tmp/recurrence_report.json
    python scripts/journals/measure_recurrence.py --state /tmp/recurrence_state.json --cleanup
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from src.infrastructure.database.registry import import_all_models

import_all_models()

# The application imports the agents services before the journals (the HITL chain
# reaches back into the consolidation); a script must do the same.
importlib.import_module("src.domains.agents.services")

from sqlalchemy import delete, func, select, update  # noqa: E402

from scripts.journals import proof_journal  # noqa: E402
from scripts.proof_account import PROOF_ID_PREFIX, proof_user  # noqa: E402
from src.core.config import settings  # noqa: E402
from src.core.llm_config_helper import get_llm_config_for_agent  # noqa: E402
from src.domains.conversations.exchange_history_models import (  # noqa: E402
    ExchangeAuthor,
    ExchangeRecord,
)
from src.domains.journals.consolidation_service import (  # noqa: E402
    consolidate_journals_for_user,
)
from src.domains.journals.constants import JOURNAL_RECURRENCE_EVENT_PREFIX  # noqa: E402
from src.domains.journals.evidence_models import JournalEvidenceEvent  # noqa: E402
from src.domains.journals.models import JournalEntry  # noqa: E402
from src.domains.users.models import User  # noqa: E402
from src.infrastructure.database.session import get_db_context  # noqa: E402

CORPUS = Path(__file__).with_name("recurrence_corpus.json")
SEED_TAG = "recurrence-measure"
#: How long before the run the corpus's rules are written: every exchange is said after.
RULES_WRITTEN_DAYS_AGO = 3
#: The account columns the run may overwrite; each is restored verbatim.
ACCOUNT_FIELDS = (
    "journal_consolidation_with_history",
    "exchange_history_enabled",
    "journal_portrait_full",
    "journal_portrait_brief",
    "journal_portrait_compiled_at",
    "journal_portrait_sources",
    "journal_last_consolidated_at",
    "journal_last_attempted_at",
    "journal_last_attempt_status",
    "journal_consolidated_revision",
    "journal_last_cost_eur",
    "journal_consolidation_held_until",
    "journal_consolidation_owner",
)


def _jsonable(value: Any) -> Any:
    if isinstance(value, datetime):
        return {"datetime": value.isoformat()}
    if isinstance(value, UUID):
        return {"uuid": str(value)}
    if hasattr(value, "is_finite"):  # Decimal
        return {"decimal": str(value)}
    return value


def _restored(value: Any) -> Any:
    if isinstance(value, dict) and set(value) == {"datetime"}:
        return datetime.fromisoformat(value["datetime"])
    if isinstance(value, dict) and set(value) == {"uuid"}:
        return UUID(value["uuid"])
    if isinstance(value, dict) and set(value) == {"decimal"}:
        from decimal import Decimal

        return Decimal(value["decimal"])
    return value


async def _write_state(path: Path, state: dict[str, Any]) -> None:
    await asyncio.to_thread(path.write_text, json.dumps(state, ensure_ascii=False), "utf-8")


async def seed(uid: UUID, corpus: dict[str, Any], state_path: Path) -> dict[str, Any]:
    """Write the corpus into the proof account; every id is kept BEFORE the run."""
    now = datetime.now(UTC)
    async with get_db_context() as db:
        user = (await db.execute(select(User).where(User.id == uid))).scalar_one()
        account = {name: _jsonable(getattr(user, name)) for name in ACCOUNT_FIELDS}
        preexisting = [
            str(identifier)
            for identifier in (
                await db.scalars(select(JournalEntry.id).where(JournalEntry.user_id == uid))
            ).all()
        ]
        said_before = await db.scalar(
            select(func.count())
            .select_from(ExchangeRecord)
            .where(
                ExchangeRecord.user_id == uid,
                ExchangeRecord.written_at
                > now - timedelta(days=settings.journal_consolidation_history_max_days),
            )
        )
        rules: dict[str, str] = {}
        for rule in corpus["rules"]:
            entry = JournalEntry(
                id=uuid4(),
                user_id=uid,
                theme=rule["theme"],
                title=rule["title"],
                content=rule["content"],
                mood="reflective",
                status="active",
                source="conversation",
                session_id=SEED_TAG,
                char_count=len(rule["content"]),
                confidence="medium",
                level="L1",
                created_at=now - timedelta(days=RULES_WRITTEN_DAYS_AGO),
            )
            db.add(entry)
            rules[rule["key"]] = str(entry.id)
        discussion = uuid4()
        exchanges: list[dict[str, Any]] = []
        for said in corpus["exchanges"]:
            record = ExchangeRecord(
                id=uuid4(),
                user_id=uid,
                message_id=uuid4(),
                conversation_id=discussion,
                author=ExchangeAuthor.PERSON if said["author"] == "person" else ExchangeAuthor.LIA,
                words=said["words"],
                written_at=now - timedelta(hours=float(said["hours_ago"])),
            )
            db.add(record)
            exchanges.append(
                {
                    "id": str(record.id),
                    "evidence": said.get("evidence"),
                    "contradiction": said.get("contradiction"),
                }
            )
        state = {
            "user_id": str(uid),
            "account": account,
            "preexisting_entries": preexisting,
            "rules": rules,
            "exchanges": exchanges,
            "said_before_in_period": int(said_before or 0),
        }
        await _write_state(state_path, state)
        # The run reads the exchange history: its two switches are on for it.
        user.journal_consolidation_with_history = True
        user.exchange_history_enabled = True
        user.journal_last_attempted_at = None
        user.journal_consolidation_held_until = None
        user.journal_consolidation_owner = None
        await db.commit()
    return state


def _expected(state: dict[str, Any]) -> set[tuple[str, str, str]]:
    """(rule id, exchange id, outcome) the corpus labels."""
    pairs: set[tuple[str, str, str]] = set()
    for said in state["exchanges"]:
        for outcome in ("evidence", "contradiction"):
            if said[outcome]:
                pairs.add((state["rules"][said[outcome]], said["id"], outcome))
    return pairs


async def _recorded(state: dict[str, Any]) -> set[tuple[str, str, str]]:
    """(rule id, exchange id, outcome) the run recorded as recurrence on the corpus's rules."""
    rule_ids = [UUID(identifier) for identifier in state["rules"].values()]
    async with get_db_context() as db:
        rows = (
            await db.execute(
                select(
                    JournalEvidenceEvent.journal_entry_id,
                    JournalEvidenceEvent.event_key,
                    JournalEvidenceEvent.outcome,
                ).where(
                    JournalEvidenceEvent.journal_entry_id.in_(rule_ids),
                    JournalEvidenceEvent.event_key.startswith(JOURNAL_RECURRENCE_EVENT_PREFIX),
                )
            )
        ).all()
    return {
        (str(entry), key.removeprefix(JOURNAL_RECURRENCE_EVENT_PREFIX), outcome)
        for entry, key, outcome in rows
    }


async def _rules_after(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    async with get_db_context() as db:
        rows = (
            await db.execute(
                select(
                    JournalEntry.id,
                    JournalEntry.confidence,
                    JournalEntry.evidence_count,
                    JournalEntry.contradiction_count,
                    JournalEntry.status,
                ).where(JournalEntry.id.in_([UUID(i) for i in state["rules"].values()]))
            )
        ).all()
    by_id = {str(row[0]): row for row in rows}
    return {
        key: (
            {
                "confidence": by_id[identifier][1],
                "evidence": by_id[identifier][2],
                "contradiction": by_id[identifier][3],
                "status": by_id[identifier][4],
            }
            if identifier in by_id
            else {"status": "gone"}
        )
        for key, identifier in state["rules"].items()
    }


async def measure(state_path: Path, report_path: Path) -> None:
    """Seed, run one real consolidation, read what it recorded, tear down."""
    from src.infrastructure.startup.caches import init_config_caches, init_pricing_caches
    from src.infrastructure.startup.registries import _install_portrait_sources

    await init_pricing_caches()
    await init_config_caches()
    _install_portrait_sources()
    corpus = json.loads(await asyncio.to_thread(CORPUS.read_text, encoding="utf-8"))
    async with get_db_context() as db:
        uid = (await proof_user(db)).id
    if not str(uid).startswith(PROOF_ID_PREFIX):
        raise SystemExit("Not the proof account: refusing")
    parked_path = state_path.with_name(state_path.name + ".parked")
    parked = await proof_journal.park(uid, parked_path)
    try:
        state = await seed(uid, corpus, state_path)
        started = datetime.now(UTC)
        applied = await consolidate_journals_for_user(
            uid, None, None, corpus["language"], True, manual=True
        )
        seconds = round((datetime.now(UTC) - started).total_seconds(), 1)
        expected = _expected(state)
        recorded = await _recorded(state)
        async with get_db_context() as db:
            user = (await db.execute(select(User).where(User.id == uid))).scalar_one()
            status, cost = user.journal_last_attempt_status, user.journal_last_cost_eur
        cfg = get_llm_config_for_agent(settings, "journal_consolidation")
        report = {
            "slot": {"provider": cfg.provider, "model": cfg.model},
            "parked_entries": len(parked),
            "said_before_in_period": state["said_before_in_period"],
            "status": status,
            "applied": applied,
            "seconds": seconds,
            "cost_eur": float(cost or 0),
            "expected": len(expected),
            "recorded": len(recorded),
            "true": len(expected & recorded),
            "missed": sorted(expected - recorded),
            "unexpected": sorted(recorded - expected),
            "rules_after": await _rules_after(state),
        }
        await asyncio.to_thread(
            report_path.write_text,
            json.dumps(report, ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        print(
            json.dumps(
                {k: v for k, v in report.items() if k not in ("missed", "unexpected")},
                ensure_ascii=False,
            )
        )
        print(f"report written: {report_path}")
    finally:
        await teardown(uid, state_path)
        await proof_journal.give_back(uid, parked_path)


async def teardown(uid: UUID, state_path: Path) -> None:
    """Remove what the seed and the run wrote; restore the account's journal fields."""
    if not await asyncio.to_thread(state_path.exists):
        return
    state = json.loads(await asyncio.to_thread(state_path.read_text, encoding="utf-8"))
    keep = [UUID(identifier) for identifier in state["preexisting_entries"]]
    async with get_db_context() as db:
        # Every entry the account did not hold before the seed goes: the corpus's rules
        # and anything the run created; the events go with them (cascade).
        await db.execute(
            delete(JournalEntry).where(JournalEntry.user_id == uid, JournalEntry.id.not_in(keep))
        )
        await db.execute(
            delete(ExchangeRecord).where(
                ExchangeRecord.user_id == uid,
                ExchangeRecord.id.in_([UUID(said["id"]) for said in state["exchanges"]]),
            )
        )
        await db.execute(
            update(User)
            .where(User.id == uid)
            .values(**{name: _restored(value) for name, value in state["account"].items()})
            .execution_options(synchronize_session=False)
        )
        await db.commit()
    await asyncio.to_thread(state_path.unlink)
    print("teardown done")


async def cleanup(state_path: Path) -> None:
    """After an interruption: the same teardown, then the parked entries given back."""
    async with get_db_context() as db:
        uid = (await proof_user(db)).id
    await teardown(uid, state_path)
    given_back = await proof_journal.give_back(
        uid, state_path.with_name(state_path.name + ".parked")
    )
    print(f"gave {given_back} parked entries back")


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True, help="where the seeded ids are kept")
    parser.add_argument("--report", type=Path, help="run once and write the report here")
    parser.add_argument("--cleanup", action="store_true", help="undo an interrupted run")
    args = parser.parse_args(argv)
    if args.cleanup:
        asyncio.run(cleanup(args.state))
    elif args.report:
        asyncio.run(measure(args.state, args.report))
    else:
        parser.error("--report or --cleanup")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
