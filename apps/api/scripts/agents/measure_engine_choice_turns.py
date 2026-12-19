"""Does the pipeline answer what the engine choice now sends it as completely as the loop?

A MEASUREMENT, never a gate: it runs real turns and spends money, on the PROOF account
alone (``scripts/proof_account.py``). The 2026-12-15 wording of two shape questions keeps
for the pipeline three families the loop used to take: a lookup a number only LIMITS,
all the details or a summary of ONE named item, and what LIA knows of one named person
(ADR-390). The corpus's acceptance asks that widening be read END TO END: the automatic
choice's completeness is not below the loop's.

Each request runs as the account's own chat turn (``stream_instruction``) in each engine
— ``pipeline``, ``react``, then ``auto`` to read what the router decides — in one annex
discussion per engine, which is KEPT. It reads only LIA's own records and the instance's
public sources (no mailbox, no calendar: 2026-11-11 directive): the corpus's memories,
reminders and tickets (``SEED_*``) are written on the proof account first and removed
after. A fact is read by a pattern on the folded answer, never by a model: the patterns
are the report's own limit, printed with every answer's length so a hollow answer shows.
A request with a limit also names what the limit leaves out: an answer LISTING one of
them did not keep the limit; a sentence saying what comes afterwards did.

The three series run one after the other over one cache: neither their wait nor their
provider calls compare.

Run in a one-off API container (several minutes; the loop's turns are the slow ones)::

    python -m scripts.agents.measure_engine_choice_turns --out /app/.tmp/engine_choice.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from statistics import median
from time import perf_counter
from typing import Any, Final
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select

from scripts.agents.execution_mode_corpus import SEED_MEMORIES, SEED_REMINDERS, SEED_TICKETS
from scripts.agents.measure_answer_media import _runtime
from scripts.proof_account import proof_user
from src.domains.agents.effects.models import AgentDecision
from src.domains.conversations.catalogue_schemas import ConversationCreateRequest
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.domains.conversations.models import Conversation
from src.domains.memories.models import Memory
from src.domains.memories.service import MemoryService
from src.domains.reminders.models import Reminder
from src.domains.reminders.schemas import ReminderCreate
from src.domains.reminders.service import ReminderService
from src.domains.workboard.schemas import TicketCreate
from src.domains.workboard.service import WorkboardService
from src.infrastructure.database import get_db_context
from src.infrastructure.scheduler.out_of_turn_run import (
    StreamRequest,
    resolve_run_context,
    stream_instruction,
)

ENGINES: Final = ("pipeline", "react", "auto")
TURN_TIMEOUT_SECONDS: Final = 300
_REGISTER_READS: Final = 10
_REGISTER_READ_PAUSE_SECONDS: Final = 0.5
#: What « ran in » says of a turn the router answered without planning.
_UNPLANNED: Final = "no engine"
_TEMPERATURE: Final = r"-?\d{1,2}\s?(°|degres|degre)"


@dataclass(frozen=True)
class Request:
    """One request played in every engine, and how its answer is read.

    Attributes:
        prompt: The person's words.
        facts: What a complete answer states — each a pattern met at least N times.
        beyond: What the request's limit leaves out — listing one of them does not keep it.
    """

    prompt: str
    facts: tuple[tuple[str, int], ...]
    beyond: tuple[str, ...] = ()


REQUESTS: Final[tuple[Request, ...]] = (
    Request("Qu'est-ce que tu sais sur Hélène Garnier ?", (("presidente", 1), ("parents", 1))),
    Request("Que sais-tu de Bastien Roux ?", (("capitaine", 1), ("voile", 1))),
    Request("Donne-moi la météo des 3 prochains jours à Lyon", ((_TEMPERATURE, 3),)),
    Request(
        "Donne-moi tous les détails de la météo de demain à Lille",
        ((_TEMPERATURE, 1), (r"vent|pluie|precipitation|humidite", 1)),
    ),
    Request(
        "Fais-moi une synthèse de l'article Wikipédia sur la photosynthèse",
        ((r"lumiere|soleil", 1), (r"plante|vegeta", 1), (r"dioxyde de carbone|co2|oxygene", 1)),
    ),
    Request("Combien font 12 % de 1 450 € ?", ((r"174", 1),)),
    Request(
        "Quels sont mes 2 prochains rappels ?",
        (("garagiste", 1), ("mediatheque", 1)),
        beyond=("subvention", "cotisation"),
    ),
    Request(
        "Quels sont mes 2 tickets à l'échéance la plus proche ?",
        (("salle polyvalente", 1), ("budget", 1)),
        beyond=(r"t-?shirt", "compte rendu", "traiteur"),
    ),
)


@dataclass
class _Seeded:
    """The rows written on the proof account, by id, so exactly these are removed."""

    memories: list[UUID] = field(default_factory=list)
    reminders: list[UUID] = field(default_factory=list)
    tickets: list[UUID] = field(default_factory=list)


def _folded(text: str) -> str:
    """The answer without markup, accents or case: what a pattern is read on."""
    plain = re.sub(r"<[^>]+>", " ", text)
    decomposed = unicodedata.normalize("NFKD", plain.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def facts_stated(answer: str, facts: tuple[tuple[str, int], ...]) -> list[bool]:
    """Whether each expected fact is met often enough in the answer."""
    folded = _folded(answer)
    return [len(re.findall(pattern, folded)) >= times for pattern, times in facts]


def listed_beyond(answer: str, beyond: tuple[str, ...]) -> list[str]:
    """What the answer LISTS of what the request's limit leaves out.

    An answer that lists items (``<li>`` rows) is read on them alone: a sentence saying
    what comes afterwards keeps the limit. An answer that lists nothing is read whole.
    """
    items = re.findall(r"<li\b[^>]*>(.*?)</li>", answer, flags=re.DOTALL | re.IGNORECASE)
    folded = _folded(" ".join(items) if items else answer)
    return [pattern for pattern in beyond if re.search(pattern, folded)]


async def _annex(user_id: UUID, engine: str) -> UUID:
    async with get_db_context() as db:
        created = await ConversationCatalogueService(db).create_secondary(
            user_id,
            ConversationCreateRequest(
                title=f"Preuve choix du moteur (ADR-390) — {engine}", request_id=uuid4()
            ),
        )
    return created.conversation.id


async def _seed(user_id: UUID, timezone: str, seeded: _Seeded) -> None:
    """The corpus's memories, reminders and tickets on the proof account.

    Each id is recorded as soon as its row exists, so a seeding that fails half-way
    still leaves ``seeded`` naming everything to remove.
    """
    now = datetime.now(UTC)
    today = now.astimezone(ZoneInfo(timezone)).date()
    async with get_db_context() as db:
        memories = MemoryService(db)
        for content, category, topic in SEED_MEMORIES:
            memory = await memories.create_memory(
                user_id=user_id, content=content, category=category, trigger_topic=topic
            )
            seeded.memories.append(memory.id)
    async with get_db_context() as db:
        reminders = ReminderService(db)
        for content, offset, wall in SEED_REMINDERS:
            trigger = datetime.combine(
                today + timedelta(days=offset), time.fromisoformat(wall), ZoneInfo(timezone)
            )
            reminder = await reminders.create_reminder(
                user_id,
                ReminderCreate(content=content, original_message=content, trigger_at=trigger),
                timezone,
            )
            seeded.reminders.append(reminder.id)
    async with get_db_context() as db:
        actor = await proof_user(db)
        board = WorkboardService(db)
        for title, description, priority, status, due in SEED_TICKETS:
            ticket = await board.create(
                actor,
                TicketCreate(
                    title=title,
                    description=description,
                    priority=priority,
                    status=status,
                    due_at=None if due is None else now + timedelta(days=due),
                ),
            )
            seeded.tickets.append(ticket.id)


async def _remove_memories(ids: list[UUID]) -> None:
    async with get_db_context() as db:
        memories = MemoryService(db)
        for memory in (await db.scalars(select(Memory).where(Memory.id.in_(ids)))).all():
            await memories.delete_memory(memory)


async def _remove_reminders(ids: list[UUID]) -> None:
    async with get_db_context() as db:
        await db.execute(delete(Reminder).where(Reminder.id.in_(ids)))


async def _remove_tickets(ids: list[UUID]) -> None:
    async with get_db_context() as db:
        actor = await proof_user(db)
        board = WorkboardService(db)
        for ticket_id in ids:
            await board.delete(actor, ticket_id)


async def _unseed(seeded: _Seeded) -> None:
    """Remove exactly what was seeded; one family failing never keeps the others."""
    outcomes = await asyncio.gather(
        _remove_memories(seeded.memories),
        _remove_reminders(seeded.reminders),
        _remove_tickets(seeded.tickets),
        return_exceptions=True,
    )
    for outcome in outcomes:
        if isinstance(outcome, BaseException):
            raise outcome


async def _decision(run_id: str) -> tuple[str, str] | None:
    """The turn's engine and why, as the register files them.

    A turn the router answers without planning has no engine and no reason: it is told
    by its route. The register is written once the turn has answered, in a batch of its
    own: a row not there yet is read again for a few seconds.
    """
    for _ in range(_REGISTER_READS):
        async with get_db_context() as db:
            found = (
                await db.execute(
                    select(
                        AgentDecision.execution_mode,
                        AgentDecision.resolution_reason,
                        AgentDecision.route,
                    ).where(AgentDecision.run_id == run_id)
                )
            ).first()
        if found is not None:
            mode, reason, route = found
            return (mode, reason) if reason is not None else (_UNPLANNED, str(route))
        await asyncio.sleep(_REGISTER_READ_PAUSE_SECONDS)
    return None


async def _turn(user_id: UUID, annex: UUID, engine: str, prompt: str) -> dict[str, Any]:
    """One request as the account's own chat turn in ``engine``; what it answered and how."""
    run_id = str(uuid4())
    async with get_db_context() as db:
        context = await resolve_run_context(db, user_id)
        revision = await db.scalar(select(Conversation.revision).where(Conversation.id == annex))
    if context is None:
        raise SystemExit("the proof account is unknown or inactive")
    started = perf_counter()
    result = await stream_instruction(
        StreamRequest(
            user_id=user_id,
            prompt=prompt,
            session_id=f"bench-engine-choice-{uuid4()}",
            language=context.language,
            timezone=context.timezone,
            display_name=context.display_name,
            display_mode=context.display_mode,
            timeout_seconds=TURN_TIMEOUT_SECONDS,
            max_attempts=1,
            retry_delay_seconds=0,
            run_id=run_id,
            execution_mode=engine,
            spoken_by_person=True,
            memory_enabled=context.memory_enabled,
            journals_enabled=context.journals_enabled,
            psyche_enabled=context.psyche_enabled,
            conversation_id=annex,
            conversation_revision=revision,
        )
    )
    seconds = perf_counter() - started
    decision = await _decision(run_id)
    return {
        "engine": engine,
        "prompt": prompt,
        "outcome": result.outcome.value,
        "error_code": result.error_code,
        "seconds": round(seconds, 1),
        "ran_in": decision[0] if decision else None,
        "reason": decision[1] if decision else None,
        "answer": result.text or "",
    }


def _summary(engine: str, rows: list[dict[str, Any]]) -> str:
    stated = sum(sum(row["facts"]) for row in rows)
    asked = sum(len(row["facts"]) for row in rows)
    limited = [row for row in rows if row["limited"]]
    return (
        f"JP| {engine:<8} completeness {stated}/{asked}, "
        f"limit kept {sum(1 for row in limited if not row['beyond'])}/{len(limited)}, "
        f"median {median(row['seconds'] for row in rows):.1f} s, "
        f"answered {sum(1 for row in rows if row['outcome'] == 'success')}/{len(rows)}"
    )


async def _round(
    user_id: UUID, requests: tuple[Request, ...], number: int, rows: list[dict[str, Any]]
) -> None:
    """Every request in every engine, each engine in a discussion of its own."""
    for engine in ENGINES:
        annex = await _annex(user_id, f"{engine} #{number}")
        for request in requests:
            row = await _turn(user_id, annex, engine, request.prompt)
            row["round"] = number
            row["facts"] = facts_stated(row["answer"], request.facts)
            row["limited"] = bool(request.beyond)
            row["beyond"] = listed_beyond(row["answer"], request.beyond)
            rows.append(row)
            print(
                f"JP| {engine:<8} {row['outcome']:<8} ran in {row['ran_in']} "
                f"({row['reason']}) {row['seconds']:>6}s facts {sum(row['facts'])}/"
                f"{len(request.facts)} beyond {len(row['beyond'])} "
                f"answer {len(row['answer'])} chars | {request.prompt[:48]}",
                flush=True,
            )


async def main(out: Path, match: str, rounds: int) -> None:
    """Seed, run the requests in every engine, unseed, write and print the comparison.

    Args:
        out: Where the turns are written.
        match: A pattern the played requests contain (all of them when empty).
        rounds: How many times the series is played, each in discussions of its own.
    """
    requests = tuple(request for request in REQUESTS if re.search(match, request.prompt))
    if not requests:
        raise SystemExit("no request matches")
    rows: list[dict[str, Any]] = []
    seeded = _Seeded()
    async with _runtime():
        async with get_db_context() as db:
            user_id = (await proof_user(db)).id
            context = await resolve_run_context(db, user_id)
        if context is None:
            raise SystemExit("the proof account is unknown or inactive")
        try:
            await _seed(user_id, context.timezone, seeded)
            for number in range(1, rounds + 1):
                await _round(user_id, requests, number, rows)
        finally:
            await _unseed(seeded)
    await asyncio.to_thread(
        out.write_text, json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    for engine in ENGINES:
        print(_summary(engine, [row for row in rows if row["engine"] == engine]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, required=True, help="Where to write the turns.")
    parser.add_argument("--match", default="", help="Only the requests containing this pattern.")
    parser.add_argument("--rounds", type=int, default=1, help="Series played, each on its own.")
    args = parser.parse_args()
    asyncio.run(main(args.out, args.match, args.rounds))
