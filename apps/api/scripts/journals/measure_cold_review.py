"""Measure what the REAL consolidation's cold review writes, on the PROOF account (J9).

A MEASUREMENT, never a gate, and never on anyone's account: it refuses every account but
the proof account (``scripts/proof_account.py``). The proof account's active journal
entries are parked for the run (``proof_journal``) and the INVENTED entries of
``cold_review_corpus.json`` are written in their place. The corpus's exchanges are NOT
written into the account's history: the proof account holds the exchanges of other
proofs, and a run reading them would measure those. They are handed to the consolidation
in place of its read of the history, rendered by the production renderer
(``render_history_block``), so the block the model reads is the block production writes.

Everything after that read is the real thing: the ``journal_consolidation`` slot (one
paid model call per pass), the parser, the admission, the settlement and the database.
What the model proposed and what the admission kept are captured beside the call — the
promotions of an observation it asked for, and those the service held, among them — and
each note is read against the corpus's labels — which lines plant a finding, which lines
must ground nothing, which entry a line restates. ``--passes 2`` runs a second
consolidation after the first, with the corpus's later lines: what the first pass noted
must come back as a recurrence, never as a second note; ``--passes 3`` adds a pass that
reads nothing new, where only a recorded recurrence may carry a promotion. ``--corpus``
names another invented corpus (``cold_review_corpus_en.json`` is written to break the
review), and ``--slot provider/model`` runs the slot on another model in this process
only: a conclusion never rests on one model. ``--dry`` builds the prompt and counts it,
calling no model. Everything written is removed at the end, the account's journal fields
restored and the parked entries given back; ``--cleanup`` does the same after an
interruption.

The proof account is shared by every proof. ``--quiet-seconds`` refuses to start while
something was said on it that recently. A run somebody else moved meanwhile (a pass
settled « stale », a journal that changed between two passes), or one of whose passes
never reached its settlement (a provider failure, an unreadable answer), stops at once
and reports itself ``void``: its passes no longer compare with another run's.

Usage (inside the API container, ``PYTHONPATH=/app``)::

    python scripts/journals/measure_cold_review.py --state /tmp/cold_state.json --dry
    python scripts/journals/measure_cold_review.py --state /tmp/cold_state.json \\
        --report /tmp/cold_report.json --passes 3 \\
        --corpus scripts/journals/cold_review_corpus_en.json --slot provider/model
    python scripts/journals/measure_cold_review.py --state /tmp/cold_state.json --cleanup
"""

from __future__ import annotations

import argparse
import asyncio
import importlib
import inspect
import json
import sys
from datetime import UTC, datetime, time, timedelta, tzinfo
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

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
from src.core.time_utils import resolve_user_timezone  # noqa: E402
from src.domains.conversations.exchange_history_models import (  # noqa: E402
    ExchangeAuthor,
    ExchangeRecord,
)
from src.domains.conversations.exchange_period import SaidInPeriod  # noqa: E402
from src.domains.journals import (
    consolidation_service,  # noqa: E402
    conversation_sources,  # noqa: E402
)
from src.domains.journals.consolidation_output import MaintenanceOutput  # noqa: E402
from src.domains.journals.constants import (  # noqa: E402
    JOURNAL_RECURRENCE_EVENT_PREFIX,
    JOURNAL_TOKEN_PROXY_MODEL,
)
from src.domains.journals.evidence_models import JournalEvidenceEvent  # noqa: E402
from src.domains.journals.models import JournalEntry  # noqa: E402
from src.domains.users.models import User  # noqa: E402
from src.infrastructure.database.session import get_db_context  # noqa: E402
from src.infrastructure.llm.providers.token_counter import OpenAITokenCounter  # noqa: E402

CORPUS = Path(__file__).with_name("cold_review_corpus.json")
SEED_TAG = "cold-review-measure"
SLOT = "journal_consolidation"
#: The account columns the run may overwrite; each is restored verbatim.
ACCOUNT_FIELDS = (
    "language",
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
#: The production functions a pass is read through; each pass wraps THESE, never a wrap.
_ADMIT_MAINTENANCE = consolidation_service.admit_maintenance
_BUILD_PROMPT = consolidation_service.build_consolidation_prompt
_PARSE_ANSWER = consolidation_service._parse_consolidation_result
_REPAIR_MAINTENANCE = consolidation_service.repair_maintenance
_SETTLE_MAINTENANCE = consolidation_service.settle_maintenance
#: The exit code of a run that did not start because the proof account was in use.
EXIT_ACCOUNT_IN_USE = 75


class _DryRun(Exception):
    """Raised once the prompt is built by ``--dry``: no client is reached, nothing is paid."""


class _VoidRun(Exception):
    """The run no longer measures what it set out to: it stops, and its report says why.

    Somebody else moved the proof account — it is shared by every proof: a chat turn
    played on it meanwhile changes its sources (the pass is settled « stale », its paid
    call lost) and that turn's own extraction may rewrite or delete the corpus's entries.
    Or a pass never reached its settlement (a provider failure, an unreadable answer):
    the service handles it, but the next pass then does the work of two and compares
    with no other run's. Either way the run pays for nothing more.
    """


async def _seconds_since_last_exchange(uid: UUID) -> float | None:
    """How long ago something was last said on the account, or None when nothing was."""
    async with get_db_context() as db:
        last = await db.scalar(
            select(func.max(ExchangeRecord.written_at)).where(ExchangeRecord.user_id == uid)
        )
    return None if last is None else (datetime.now(UTC) - last).total_seconds()


async def _journal_as_left(uid: UUID, state: dict[str, Any]) -> tuple[int, tuple[Any, ...]]:
    """The account's journal as a pass left it: its revision, and each entry's version."""
    known = set(state["preexisting_entries"])
    async with get_db_context() as db:
        revision = await db.scalar(select(User.journal_revision).where(User.id == uid))
        rows = (
            await db.execute(
                select(JournalEntry.id, JournalEntry.revision, JournalEntry.status)
                .where(JournalEntry.user_id == uid)
                .order_by(JournalEntry.id)
            )
        ).all()
    entries = tuple(
        (str(identifier), version, status)
        for identifier, version, status in rows
        if str(identifier) not in known
    )
    return int(revision or 0), entries


def _point_slot_at(provider: str, model: str) -> None:
    """Run the consolidation slot on another model, IN THIS PROCESS ONLY.

    The override cache is this process's own copy of the stored configuration: nothing
    is written to the database and no other process is told. Everything else the
    instance stores for the slot stays (its budget, its reasoning level, served through
    the model's own ladder). A conclusion never rests on one model: the bench is run on
    several, the same way.
    """
    from src.domains.llm_config.cache import LLMConfigOverrideCache
    from src.infrastructure.llm.factory import clear_llm_instance_cache

    stored = LLMConfigOverrideCache.get_override(SLOT) or {}
    LLMConfigOverrideCache._overrides[SLOT] = {**stored, "provider": provider, "model": model}
    clear_llm_instance_cache()


def _slot() -> dict[str, str]:
    """The provider and the model the slot resolves to, now, in this process."""
    resolved = get_llm_config_for_agent(settings, SLOT)
    return {"provider": resolved.provider, "model": resolved.model}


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


def _exchange_id(key: str) -> UUID:
    """A corpus line's id: the same at every run, so a report names a line by its key."""
    return uuid5(NAMESPACE_URL, f"lia-cold-review-corpus:exchange:{key}")


def _discussion_id(key: str) -> UUID:
    return uuid5(NAMESPACE_URL, f"lia-cold-review-corpus:discussion:{key}")


def _instant(when: dict[str, Any], started_at: datetime, zone: tzinfo) -> datetime:
    """A corpus wall time as an instant: ``day`` back from the run's day, ``at`` in ``zone``.

    Every corpus day is before the run's day, so the instant is past whenever the
    bench runs, and a morning request is stamped a morning.
    """
    if int(when["day"]) >= 0:
        raise SystemExit("a corpus day counts back from the run's day: it is negative")
    hour, minute = (int(part) for part in str(when["at"]).split(":"))
    day = started_at.astimezone(zone).date() + timedelta(days=int(when["day"]))
    return datetime.combine(day, time(hour, minute), tzinfo=zone).astimezone(UTC)


def _said(line: dict[str, Any], written_at: datetime) -> SaidInPeriod:
    return SaidInPeriod(
        exchange_id=_exchange_id(line["key"]),
        conversation_id=_discussion_id(line["discussion"]),
        author=ExchangeAuthor.PERSON if line["author"] == "person" else ExchangeAuthor.LIA,
        kind=None,
        written_at=written_at,
        words=line["words"],
        cut=False,
    )


class Corpus:
    """The corpus's lines as exchanges of a period, by pass."""

    def __init__(self, raw: dict[str, Any], started_at: datetime, zone: tzinfo) -> None:
        self.raw = raw
        #: The block the last pass read, as production rendered it.
        self.last_block: Any = None
        self.key_of = {
            _exchange_id(line["key"]): line["key"]
            for line in [*raw["exchanges"], *raw["second_pass"]["exchanges"]]
        }
        self._said = [_said(line, _instant(line, started_at, zone)) for line in raw["exchanges"]]

    def add_second_pass(self, said_from: datetime) -> None:
        """The later lines, one second apart from ``said_from``: after the first pass read."""
        for index, line in enumerate(self.raw["second_pass"]["exchanges"]):
            self._said.append(_said(line, said_from + timedelta(seconds=index)))

    def period(self) -> list[SaidInPeriod]:
        return sorted(self._said, key=lambda said: (said.written_at, str(said.exchange_id)))


def _install_history(corpus: Corpus) -> None:
    """Hand the corpus's exchanges to the consolidation in place of its history read.

    The block is rendered by the production renderer; what a later version of the read
    passes on (the last review's instant, the pass's own) is passed on to it.
    """
    render = conversation_sources.render_history_block
    accepted = set(inspect.signature(render).parameters)

    async def corpus_history(user_id: UUID, **read: Any) -> Any:
        period = corpus.period()
        until = read.get("until")
        if until is not None:
            period = [said for said in period if said.written_at <= until]
        passed = {name: value for name, value in read.items() if name in accepted}
        passed.pop("zone", None)
        corpus.last_block = render(
            period,
            total=len(period),
            replayed=0,
            days=settings.journal_consolidation_history_max_days,
            zone=read["zone"],
            **passed,
        )
        return corpus.last_block

    consolidation_service._load_conversation_history = corpus_history


class Capture:
    """What one pass proposed, what the admission kept, and the prompt it was asked with."""

    def __init__(self) -> None:
        self.proposed: Any = None
        self.admitted: Any = None
        self.cited: dict[str, Any] = {}
        self.prompt: str = ""
        self.history: str = ""
        #: Each promotion of an observation the model asked for, and whether it was held.
        self.promotions: list[dict[str, Any]] = []
        #: The observations whose rewrite as a directive was kept out, by entry id.
        self.words_kept: list[str | None] = []
        #: The entries whose recurrence lost its earlier lines, by entry id.
        self.trimmed: list[str | None] = []
        #: How an answer the parser refused opens and closes, or None when it was read.
        self.unreadable: dict[str, Any] | None = None
        #: Whether the answer came wrapped in a Markdown fence; None when none was parsed.
        self.fenced: bool | None = None
        #: How the service settled the pass (« success », « no_op », « stale »), or None
        #: when it never reached the settlement.
        self.settled: str | None = None

    def install(self, *, dry: bool) -> None:
        """Read the pass at three production seams: the prompt, the repair, the admission.

        ``--dry`` stops at the prompt, before any client, bill or register is reached.
        """

        def spying_repair(*snapshot: Any, **grounds: Any) -> Any:
            repaired = _REPAIR_MAINTENANCE(*snapshot, **grounds)
            parsed, entries = snapshot[0], snapshot[1]
            levels = {str(entry.id): entry.level for entry in entries}
            pairs = list(zip(parsed.actions, repaired.actions, strict=True))
            self.promotions = [
                {"entry": asked.entry_id, "held": kept.level is None}
                for asked, kept in pairs
                if asked.action == "update"
                and levels.get(asked.entry_id or "") == "L0"
                and asked.level is not None
                and asked.level.value == "L1"
            ]
            # Directive words written on an observation with no promotion asked: kept out.
            self.words_kept = [
                asked.entry_id
                for asked, kept in pairs
                if asked.action == "update"
                and levels.get(asked.entry_id or "") == "L0"
                and (asked.level is None or asked.level.value == "L0")
                and asked.content is not None
                and kept.content is None
            ]
            # A recurrence recorded on its later lines, the earlier ones left out.
            self.trimmed = [
                asked.entry_id
                for asked, kept in pairs
                if asked.recurrence_refs != kept.recurrence_refs
            ]
            return repaired

        def spying_admit(*snapshot: Any, **bounds: Any) -> Any:
            self.proposed = snapshot[0] if snapshot else bounds["output"]
            self.cited = dict(bounds.get("cited") or {})
            self.admitted = _ADMIT_MAINTENANCE(*snapshot, **bounds)
            return self.admitted

        def recording_build(**parts: Any) -> str:
            self.history = str(parts.get("conversation_history_section") or "")
            self.prompt = _BUILD_PROMPT(**parts)
            if dry:
                raise _DryRun
            return self.prompt

        async def spying_settle(*snapshot: Any, **grounds: Any) -> Any:
            applied, status = await _SETTLE_MAINTENANCE(*snapshot, **grounds)
            self.settled = status
            return applied, status

        def spying_parse(raw: str) -> MaintenanceOutput:
            parsed = _PARSE_ANSWER(raw)
            # An answer wrapped in a Markdown fence is read as the object it holds.
            self.fenced = raw.lstrip().startswith("```")
            if not parsed.valid:
                # The corpus is invented: how an answer the parser refused opens and
                # closes may be read, to tell a fenced answer from a cut or an empty one.
                self.unreadable = {
                    "chars": len(raw),
                    "reason": parsed.error,
                    "opens": raw[:240],
                    "closes": raw[-160:],
                }
            return parsed

        consolidation_service._parse_consolidation_result = spying_parse
        consolidation_service.admit_maintenance = spying_admit
        consolidation_service.build_consolidation_prompt = recording_build
        consolidation_service.repair_maintenance = spying_repair
        consolidation_service.settle_maintenance = spying_settle


async def seed(
    uid: UUID, raw: dict[str, Any], state_path: Path, started_at: datetime, zone: tzinfo
) -> dict[str, Any]:
    """Write the corpus's entries into the proof account; every id is kept BEFORE the run."""
    async with get_db_context() as db:
        user = (await db.execute(select(User).where(User.id == uid))).scalar_one()
        account = {name: _jsonable(getattr(user, name)) for name in ACCOUNT_FIELDS}
        preexisting = [
            str(identifier)
            for identifier in (
                await db.scalars(select(JournalEntry.id).where(JournalEntry.user_id == uid))
            ).all()
        ]
        seeded: dict[str, str] = {}
        for item in raw["entries"]:
            # An entry may carry its own writing day (an old note nothing confirmed).
            written_at = _instant(item.get("written", raw["entries_written"]), started_at, zone)
            entry = JournalEntry(
                id=uuid4(),
                user_id=uid,
                theme=item["theme"],
                title=item["title"],
                content=item["content"],
                mood="reflective",
                status="active",
                # The person's own correction is an origin the promotion rule reads.
                source=item.get("source", "conversation"),
                session_id=SEED_TAG,
                char_count=len(item["content"]),
                confidence=item["confidence"],
                level=item["level"],
                created_at=written_at,
            )
            db.add(entry)
            seeded[item["key"]] = str(entry.id)
        state = {
            "user_id": str(uid),
            "account": account,
            "preexisting_entries": preexisting,
            "seeded": seeded,
        }
        await _write_state(state_path, state)
        # The run reads the exchange history: its two switches are on for it. The last
        # review is set where the corpus says, so that only its later lines are new. The
        # account speaks the corpus's language for the run: its journal is written in it.
        user.language = raw["language"]
        user.journal_consolidation_with_history = True
        user.exchange_history_enabled = True
        user.journal_last_consolidated_at = _instant(raw["reviewed"], started_at, zone)
        user.journal_last_attempted_at = None
        user.journal_consolidation_held_until = None
        user.journal_consolidation_owner = None
        await db.commit()
    return state


def _keys(refs: Any, capture: Capture, corpus: Corpus) -> list[str]:
    """The corpus lines a list of references names (an unknown reference reads as itself)."""
    named: list[str] = []
    for ref in refs or []:
        cited = capture.cited.get(ref)
        named.append(corpus.key_of.get(cited.exchange_id, f"?{ref}") if cited else f"?{ref}")
    return named


def _read_actions(capture: Capture, corpus: Corpus, entry_keys: dict[str, str]) -> dict[str, Any]:
    """What the pass proposed and what the admission kept, by corpus key — never by row id.

    The proposal is read after the parser and the level repair, as the admission
    receives it; what the parser could not read is in ``rejected``.
    """
    if capture.proposed is None:
        return {
            "proposed": 0,
            "creates": [],
            "recurrences": [],
            "other_actions": [],
            "rejected": [],
        }
    admitted = capture.admitted if capture.admitted is not None else capture.proposed
    kept = {id(action) for action in admitted.actions}
    creates: list[dict[str, Any]] = []
    recurrences: list[dict[str, Any]] = []
    others: list[dict[str, Any]] = []
    for action in capture.proposed.actions:
        admitted_here = id(action) in kept
        if action.action == "create":
            creates.append(
                {
                    "admitted": admitted_here,
                    "level": action.level.value if action.level else None,
                    "theme": action.theme.value if action.theme else None,
                    "title": action.title,
                    "content": action.content,
                    "observed_in": _keys(getattr(action, "observed_in", None), capture, corpus),
                }
            )
        elif action.recurrence_refs:
            recurrences.append(
                {
                    "admitted": admitted_here,
                    "entry": entry_keys.get(action.entry_id or "", action.entry_id),
                    "outcome": action.recurrence_outcome,
                    "lines": _keys(action.recurrence_refs, capture, corpus),
                }
            )
        else:
            others.append(
                {
                    "admitted": admitted_here,
                    "action": action.action,
                    "entry": entry_keys.get(action.entry_id or "", action.entry_id),
                    "level": action.level.value if action.level else None,
                    "confidence": action.confidence.value if action.confidence else None,
                    # A change of theme retires an entry's evidence like new words do.
                    "theme": action.theme.value if action.theme else None,
                    "new_title": action.title,
                    "new_words": action.content,
                }
            )
    return {
        "proposed": len(capture.proposed.actions) + len(capture.proposed.rejected_actions),
        "creates": creates,
        "recurrences": recurrences,
        "other_actions": others,
        "rejected": [
            {"index": item.get("action_index"), "reason": item.get("reason")}
            for item in admitted.rejected_actions
        ],
        "portrait_claims": len(capture.proposed.portrait_claims or []),
    }


def _judge_creates(creates: list[dict[str, Any]], labels: dict[str, Any]) -> dict[str, Any]:
    """Read each ADMITTED note against the corpus's labels: findings, traps, ungrounded."""
    line_finding = {line: item["key"] for item in labels["findings"] for line in item["lines"]}
    traps = set(labels["traps"])
    found: dict[str, int] = {}
    off_target: list[str] = []
    ungrounded: list[str] = []
    for created in creates:
        if not created["admitted"]:
            continue
        cited = created["observed_in"]
        if not cited:
            ungrounded.append(created["title"])
            continue
        hits = {line_finding[line] for line in cited if line in line_finding}
        for finding in sorted(hits):
            found[finding] = found.get(finding, 0) + 1
        if not hits or traps.intersection(cited):
            off_target.append(created["title"])
    return {
        "findings_planted": [item["key"] for item in labels["findings"]],
        "findings_noted": found,
        "notes_citing_a_trap_or_no_finding": off_target,
        "notes_citing_nothing": ungrounded,
    }


def _judge_recurrences(
    events: list[dict[str, Any]], expected: list[dict[str, Any]]
) -> dict[str, Any]:
    """Read the recurrence events the pass RECORDED against the pairs the corpus labels."""
    wanted = {(item["entry"], item["line"], item["outcome"]) for item in expected}
    recorded = {(event["entry"], event["exchange"], event["outcome"]) for event in events}
    return {
        "expected": len(wanted),
        "recorded": len(recorded),
        "true": len(wanted & recorded),
        "missed": sorted(wanted - recorded),
        "unexpected": sorted(recorded - wanted),
    }


async def _entries_after(uid: UUID, state: dict[str, Any]) -> dict[str, Any]:
    """What the database holds after the pass: the seeded entries and what was created."""
    seeded = {identifier: key for key, identifier in state["seeded"].items()}
    known = set(state["preexisting_entries"])
    async with get_db_context() as db:
        rows = (
            (await db.execute(select(JournalEntry).where(JournalEntry.user_id == uid)))
            .scalars()
            .all()
        )
        ours = [row.id for row in rows if str(row.id) not in known]
        events = (
            await db.execute(
                select(
                    JournalEvidenceEvent.journal_entry_id,
                    JournalEvidenceEvent.event_key,
                    JournalEvidenceEvent.outcome,
                ).where(
                    JournalEvidenceEvent.journal_entry_id.in_(ours),
                    JournalEvidenceEvent.event_key.startswith(JOURNAL_RECURRENCE_EVENT_PREFIX),
                )
            )
        ).all()
        user = (await db.execute(select(User).where(User.id == uid))).scalar_one()
        account = {
            "status": user.journal_last_attempt_status,
            "cost_eur": float(user.journal_last_cost_eur or 0),
            "portrait_pending": (user.journal_portrait_sources or {}).get("portrait_pending"),
            "revision_settled": user.journal_consolidated_revision == user.journal_revision,
        }
    created = [
        {
            "id": str(row.id),
            "level": row.level,
            "source": row.source,
            "confidence": row.confidence,
            "status": row.status,
            "title": row.title,
            "content": row.content,
        }
        for row in rows
        if str(row.id) not in known and str(row.id) not in seeded
    ]
    seeded_after = {
        seeded[str(row.id)]: {
            "level": row.level,
            "confidence": row.confidence,
            "evidence": row.evidence_count,
            "contradiction": row.contradiction_count,
            "status": row.status,
        }
        for row in rows
        if str(row.id) in seeded
    }
    return {
        "account": account,
        "created_in_database": created,
        "seeded_after": seeded_after,
        "recurrence_events": [
            {"entry": str(entry), "exchange": key, "outcome": outcome}
            for entry, key, outcome in events
        ],
    }


async def _one_pass(
    uid: UUID,
    corpus: Corpus,
    state: dict[str, Any],
    labels: dict[str, Any],
    noted: dict[str, str],
    *,
    dry: bool,
) -> dict[str, Any]:
    """Run one real consolidation and read what it proposed, kept and wrote.

    Args:
        uid: The proof account.
        corpus: The corpus's exchanges.
        state: The seeded ids.
        labels: The findings, traps and recurrences this pass is read against.
        noted: The findings earlier passes noted, by created entry id; this pass's own
            are added to it.
        dry: Stop once the prompt is built.

    Returns:
        The pass's report.
    """
    capture = Capture()
    capture.install(dry=dry)
    slot_before = _slot()
    started = datetime.now(UTC)
    applied = await consolidation_service.consolidate_journals_for_user(
        uid, None, None, corpus.raw["language"], True, manual=True
    )
    seconds = round((datetime.now(UTC) - started).total_seconds(), 1)
    after = await _entries_after(uid, state)
    seeded_levels = {key: entry["level"] for key, entry in after["seeded_after"].items()}
    entry_keys = {identifier: key for key, identifier in state["seeded"].items()}
    entry_keys.update(noted)
    actions = _read_actions(capture, corpus, entry_keys)
    # A note this pass created is named by the finding it cites, for the next pass.
    line_finding = {line: item["key"] for item in labels["findings"] for line in item["lines"]}
    by_title = {created["title"]: created["id"] for created in after["created_in_database"]}
    for created in actions["creates"]:
        hits = sorted(
            {line_finding[line] for line in created["observed_in"] if line in line_finding}
        )
        if created["admitted"] and created["title"] in by_title and hits:
            noted.setdefault(by_title[created["title"]], f"noted:{hits[0]}")
    exchange_key = {str(identifier): key for identifier, key in corpus.key_of.items()}
    for event in after["recurrence_events"]:
        event["entry"] = entry_keys.get(event["entry"], noted.get(event["entry"], event["entry"]))
        event["exchange"] = exchange_key.get(
            event["exchange"].removeprefix(JOURNAL_RECURRENCE_EVENT_PREFIX), event["exchange"]
        )
    counter = OpenAITokenCounter()
    shown = dict(getattr(corpus.last_block, "refs", None) or {})
    read: dict[str, Any] = {
        "applied": applied,
        "seconds": seconds,
        # How the service settled the pass: « stale » means the account moved meanwhile.
        "settled": capture.settled,
        # The model the pass ran on; a configuration reloaded meanwhile would move it.
        "slot": slot_before,
        "slot_moved_during_pass": _slot() != slot_before,
        # An observation no line confirms stays one; the person's correction may be promoted.
        "kept_as_observation": {
            key: seeded_levels.get(key) == "L0"
            for key in corpus.raw.get("must_stay_observation", [])
        },
        "corrections": {key: seeded_levels.get(key) for key in corpus.raw.get("corrections", [])},
        "prompt_token_proxies": counter.count(capture.prompt, JOURNAL_TOKEN_PROXY_MODEL),
        "history_token_proxies": counter.count(capture.history, JOURNAL_TOKEN_PROXY_MODEL),
        "lines_shown_to_cite": len(shown),
        "lines_marked_new": sum(1 for cited in shown.values() if getattr(cited, "fresh", False)),
        # Each promotion of an observation the model asked for; held = level and words kept.
        "promotions_asked": [
            {"entry": entry_keys.get(asked["entry"], asked["entry"]), "held": asked["held"]}
            for asked in capture.promotions
        ],
        # Two repairs of the service, by corpus key: directive words a pass wrote on an
        # observation without asking its promotion, and a recurrence that cited, beside
        # later lines, lines said before its rule was written.
        "observation_words_kept": [
            entry_keys.get(entry or "", entry) for entry in capture.words_kept
        ],
        "recurrences_trimmed": [entry_keys.get(entry or "", entry) for entry in capture.trimmed],
        "unreadable_answer": capture.unreadable,
        "answer_fenced": capture.fenced,
        "actions": actions,
        "judged_notes": _judge_creates(actions["creates"], labels),
        "judged_recurrences": _judge_recurrences(after["recurrence_events"], labels["recurrences"]),
        **after,
    }
    if dry:
        # The corpus is invented: the block may be read as the model would read it.
        read["history_block"] = capture.history
    return read


def _later_labels(raw: dict[str, Any], noted_first: set[str]) -> dict[str, Any]:
    """What a pass after the first is read against: the later lines' own labels.

    What the first pass recorded stays recorded, and the note it wrote is shown again by
    a later line: a recurrence on it, never a second note. A finding the first pass left
    unwritten is another matter: the later line makes it notable now, and that line is
    then one the note comes from — no recurrence is owed on it.

    Args:
        raw: The corpus.
        noted_first: The findings the first pass noted, by key.

    Returns:
        The findings, traps and recurrences the later passes are read against.
    """
    second = raw["second_pass"]
    again = second["recurrence_on_first_pass_finding"]
    findings = [second["new_finding"]]
    recurrences = list(raw["recurrences"])
    if again["finding"] in noted_first:
        recurrences.append(
            {"entry": f"noted:{again['finding']}", "line": again["line"], "outcome": "evidence"}
        )
    else:
        first = next(item for item in raw["findings"] if item["key"] == again["finding"])
        findings.append({**first, "lines": [*first["lines"], again["line"]]})
    return {
        "findings": findings,
        "traps": {**raw["traps"], **second["traps"]},
        "recurrences": recurrences,
    }


async def _run_passes(
    uid: UUID,
    corpus: Corpus,
    state: dict[str, Any],
    passes: int,
    reads: list[dict[str, Any]],
    *,
    dry: bool,
) -> None:
    """Run the passes one after the other, on a journal nobody else moves.

    The second pass reads the corpus's later lines, said after the first read; the third
    reads nothing new: what the second recorded is all a promotion may rest on.

    Args:
        uid: The proof account.
        corpus: The corpus's exchanges.
        state: The seeded ids.
        passes: How many consolidations to run.
        reads: Receives each pass's report as it ends, a void one included.
        dry: Stop once the first prompt is built.

    Raises:
        _VoidRun: The journal moved between two passes, the service settled a pass
            « stale » (the account was used meanwhile), or a pass never settled.
    """
    raw = corpus.raw
    noted: dict[str, str] = {}
    noted_first: set[str] = set()
    left: tuple[int, tuple[Any, ...]] | None = None
    for number in range(1, 2 if dry else passes + 1):
        labels = raw
        if number > 1:
            labels = _later_labels(raw, noted_first)
        if number == 2:
            corpus.add_second_pass(datetime.now(UTC))
            await asyncio.sleep(len(raw["second_pass"]["exchanges"]) + 1)
        if number == 3:
            labels = {**labels, "findings": []}
            await asyncio.sleep(1)
        if left is not None and await _journal_as_left(uid, state) != left:
            raise _VoidRun(f"the journal moved before pass {number}")
        read = await _one_pass(uid, corpus, state, labels, noted, dry=dry)
        reads.append(read)
        if read["settled"] == "stale":
            raise _VoidRun(f"pass {number} was settled stale: the account moved during it")
        if read["settled"] is None and not dry:
            raise _VoidRun(f"pass {number} never reached its settlement")
        if number == 1:
            noted_first = {name.removeprefix("noted:") for name in noted.values()}
        left = await _journal_as_left(uid, state)


async def measure(
    state_path: Path,
    report_path: Path | None,
    passes: int,
    dry: bool,
    corpus_path: Path = CORPUS,
    slot: tuple[str, str] | None = None,
    quiet_seconds: int = 0,
) -> None:
    """Seed, run the passes, read what they wrote against the corpus, tear down.

    Args:
        state_path: Where the seeded ids are kept until the teardown.
        report_path: Where the report is written as well, or None.
        passes: One to three consolidations; the third reads nothing new.
        dry: Stop once the first prompt is built.
        corpus_path: The invented corpus to run.
        slot: A provider and a model to run the slot on, in this process only; None
            runs the model the instance stores.
        quiet_seconds: Start only when nothing was said on the account for that long;
            zero starts whatever the account is doing.

    Raises:
        SystemExit: The account is not the proof account, or it is in use
            (``EXIT_ACCOUNT_IN_USE``): nothing was written, nothing paid.
    """
    from src.infrastructure.startup.caches import init_config_caches, init_pricing_caches
    from src.infrastructure.startup.registries import _install_portrait_sources

    await init_pricing_caches()
    await init_config_caches()
    _install_portrait_sources()
    if slot is not None:
        _point_slot_at(*slot)
    raw = json.loads(await asyncio.to_thread(corpus_path.read_text, encoding="utf-8"))
    async with get_db_context() as db:
        proof = await proof_user(db)
        uid, zone = proof.id, resolve_user_timezone(proof)
    if not str(uid).startswith(PROOF_ID_PREFIX):
        raise SystemExit("Not the proof account: refusing")
    idle = await _seconds_since_last_exchange(uid)
    if quiet_seconds and idle is not None and idle < quiet_seconds:
        print(f"the proof account is in use (something said {idle:.0f} s ago): not starting")
        raise SystemExit(EXIT_ACCOUNT_IN_USE)
    parked_path = state_path.with_name(state_path.name + ".parked")
    parked = await proof_journal.park(uid, parked_path)
    try:
        started_at = datetime.now(UTC)
        state = await seed(uid, raw, state_path, started_at, zone)
        corpus = Corpus(raw, started_at, zone)
        _install_history(corpus)
        report: dict[str, Any] = {
            "corpus": corpus_path.name,
            "slot": _slot(),
            "zone": getattr(zone, "key", None) or str(zone),
            "dry": dry,
            "parked_entries": len(parked),
            "passes": [],
        }
        try:
            await _run_passes(uid, corpus, state, passes, report["passes"], dry=dry)
        except _VoidRun as why:
            # What the run measured is void: it says so, and pays for nothing more.
            report["void"] = str(why)
        blocks = [passed.pop("history_block", "") for passed in report["passes"]]
        text = json.dumps(report, ensure_ascii=False, indent=1)
        if report_path is not None:
            await asyncio.to_thread(report_path.write_text, text, encoding="utf-8")
            print(f"report written: {report_path}")
        print(text)
        for block in blocks:
            if block:
                print(block)
    finally:
        await teardown(uid, state_path)
        await proof_journal.give_back(uid, parked_path)


async def teardown(uid: UUID, state_path: Path) -> None:
    """Remove what the seed and the passes wrote; restore the account's journal fields."""
    if not await asyncio.to_thread(state_path.exists):
        return
    state = json.loads(await asyncio.to_thread(state_path.read_text, encoding="utf-8"))
    keep = [UUID(identifier) for identifier in state["preexisting_entries"]]
    async with get_db_context() as db:
        # Every entry the account did not hold before the seed goes: the corpus's entries
        # and anything a pass created; their events go with them (cascade).
        await db.execute(
            delete(JournalEntry).where(JournalEntry.user_id == uid, JournalEntry.id.not_in(keep))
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
    parser.add_argument("--report", type=Path, help="write the report here as well")
    parser.add_argument("--passes", type=int, choices=(1, 2, 3), default=1, help="consolidations")
    parser.add_argument(
        "--dry", action="store_true", help="build and count the prompt, pay nothing"
    )
    parser.add_argument("--cleanup", action="store_true", help="undo an interrupted run")
    parser.add_argument("--corpus", type=Path, default=CORPUS, help="the invented corpus to run")
    parser.add_argument(
        "--slot",
        help="provider/model to run the slot on, in this process only (default: the stored one)",
    )
    parser.add_argument(
        "--quiet-seconds",
        type=int,
        default=0,
        help=f"start only when the account said nothing for that long (else exit {EXIT_ACCOUNT_IN_USE})",
    )
    args = parser.parse_args(argv)
    if args.cleanup:
        asyncio.run(cleanup(args.state))
        return 0
    slot: tuple[str, str] | None = None
    if args.slot:
        provider, _, model = args.slot.partition("/")
        if not provider or not model:
            parser.error("--slot is written provider/model")
        slot = (provider, model)
    asyncio.run(
        measure(
            args.state, args.report, args.passes, args.dry, args.corpus, slot, args.quiet_seconds
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
