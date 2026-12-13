"""S5: does an answer read back as plain text by a device keep every fact asked for? (plan, Lot 9)

Runs the corpus ``tests/fixtures/external_access/plain_surface_corpus.json`` through the real
external-access path (``ExternalTurnService.submit``: discussion, admission skipped, the turn,
the archive) as ONE account of the dev stack, in five variants of the answer's surface:

- ``cards_stripped``: the chat's answer with its cards, stripped to text (the design not taken);
- ``no_surface``: plain text asked of the renderer, no ``AnswerSurface`` section;
- ``surface_before_query``: the section placed before ``user_query``;
- ``surface_after_query``: the section where it ships (after ``user_query``);
- ``concise``: as shipped, with the key's « concise answers » option.

Per variant it reports the share of expected facts the device's text states, and the response
node's output tokens. It seeds the reminders the corpus reads, then removes them and every
discussion it made, whatever happens. Real model calls: run it on dev, with the owner's budget.

Usage (inside lia-api-dev):
    python -m scripts.external_access.measure_plain_surface --email <proof account> --out /tmp/s5.json
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import dataclasses
import json
import re
import unicodedata
from collections.abc import Iterator
from contextvars import ContextVar
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from src.core.access_levels import AccessLevel
from src.core.constants import RESPONSE_DISPLAY_MODE_CARDS
from src.core.i18n import normalize_language
from src.domains.chat.models import TokenUsageLog
from src.domains.conversations.lifecycle import ConversationLifecycle
from src.domains.conversations.models import Conversation
from src.domains.external_access import turns as turns_module
from src.domains.external_access.handles import open_handle
from src.domains.external_access.principal import ExternalPrincipal
from src.domains.external_access.turns import ExternalTurnService, SubmitCommand
from src.domains.external_access.views import TurnStatus, TurnView
from src.domains.external_access.vocabulary import CredentialKind
from src.domains.reminders.models import Reminder
from src.domains.reminders.schemas import ReminderCreate
from src.domains.reminders.service import ReminderService
from src.domains.users.models import User
from src.infrastructure.database import get_db_context
from src.infrastructure.scheduler import external_turn_run

CORPUS = (
    Path(__file__).resolve().parents[2] / "tests/fixtures/external_access/plain_surface_corpus.json"
)
VARIANTS = (
    "cards_stripped",
    "no_surface",
    "surface_before_query",
    "surface_after_query",
    "concise",
)
WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MONTHS = (
    "janvier",
    "fevrier",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "aout",
    "septembre",
    "octobre",
    "novembre",
    "decembre",
)
NUMBER_WORDS = ("zero", "un", "deux", "trois", "quatre", "cinq", "six", "sept", "huit", "neuf")
WAIT_SECONDS = 90


def fold(text: str) -> str:
    """Lower case, accents and non-breaking spaces removed, spaces collapsed."""
    text = text.replace(" ", " ").replace(" ", " ")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(char for char in text if not unicodedata.combining(char))
    return re.sub(r"\s+", " ", text.lower())


@contextlib.contextmanager
def variant_patches(variant: str) -> Iterator[None]:
    """Shape the answer's surface as the variant says; ``concise`` is the principal's."""
    from src.domains.agents import prompts

    with contextlib.ExitStack() as stack:
        # The bench measures answers, not the door's rate windows or the account's ceilings.
        stack.enter_context(
            patch.object(turns_module, "require_external_admission", AsyncMock(return_value=None))
        )
        if variant == "cards_stripped":
            original = external_turn_run.build_stream_request
            stack.enter_context(
                patch.object(
                    external_turn_run,
                    "build_stream_request",
                    lambda request: dataclasses.replace(
                        original(request), display_mode=RESPONSE_DISPLAY_MODE_CARDS
                    ),
                )
            )
            # The real surface stays unset: the turn renders its cards as in the chat.
            stack.enter_context(
                patch.object(external_turn_run, "answer_surface_ctx", ContextVar("bench_surface"))
            )
        elif variant == "no_surface":
            stack.enter_context(patch.object(prompts, "answer_surface_line", lambda: ""))
        elif variant == "surface_before_query":
            loader = prompts.load_prompt

            def before_query(name: Any, *args: Any, **kwargs: Any) -> str:
                text = loader(name, *args, **kwargs)
                if name != "response_context_sections":
                    return text
                lines = text.split("\n")
                surface = next(line for line in lines if line.startswith("answer_surface|"))
                lines.remove(surface)
                query = next(i for i, line in enumerate(lines) if line.startswith("user_query|"))
                lines.insert(query, surface)
                return "\n".join(lines)

            stack.enter_context(patch.object(prompts, "load_prompt", before_query))
        yield


async def seed(user: User, corpus: dict[str, Any]) -> tuple[list[UUID], dict[str, str]]:
    """Plant the corpus's reminders and compute the placeholders of its facts."""
    zone = ZoneInfo(user.timezone)
    today = datetime.now(zone).date()
    planted: list[UUID] = []
    async with get_db_context() as db:
        service = ReminderService(db)
        for entry in corpus["seed"]["reminders"]:
            day = today + timedelta(days=entry["day_offset"])
            hour, minute = (int(part) for part in entry["time"].split(":"))
            reminder = await service.create_reminder(
                user.id,
                ReminderCreate(
                    content=entry["content"],
                    original_message=entry["content"],
                    trigger_at=datetime(day.year, day.month, day.day, hour, minute),
                ),
                user.timezone,
            )
            planted.append(reminder.id)
        pending = await db.scalar(
            select(func.count())
            .select_from(Reminder)
            .where(Reminder.user_id == user.id, Reminder.status == "pending")
        )
    after = today + timedelta(days=2)
    count = int(pending or 0)
    values = {
        "after_tomorrow_weekday": WEEKDAYS[after.weekday()],
        "after_tomorrow_day": str(after.day),
        "after_tomorrow_month": MONTHS[after.month - 1],
        "pending_count": str(count),
        "pending_count_word": NUMBER_WORDS[count] if count < len(NUMBER_WORDS) else str(count),
        "today_weekday": WEEKDAYS[today.weekday()],
        "today_day": str(today.day),
    }
    return planted, values


async def output_tokens(user_id: UUID, run_id: str) -> tuple[int, int]:
    """The response node's output tokens, and the run's."""
    async with get_db_context() as db:
        rows = (
            await db.execute(
                select(TokenUsageLog.node_name, TokenUsageLog.completion_tokens).where(
                    TokenUsageLog.user_id == user_id, TokenUsageLog.run_id == run_id
                )
            )
        ).all()
    response = sum(tokens for node, tokens in rows if node == "response")
    return response, sum(tokens for _node, tokens in rows)


async def ask(principal: ExternalPrincipal, text: str, discussion: str) -> TurnView:
    """One request as a device sends it, followed until it settles."""
    service = ExternalTurnService()
    view = await service.submit(
        principal,
        SubmitCommand(
            text=text,
            discussion=discussion,
            create_discussion_if_missing=True,
            wait_seconds=WAIT_SECONDS,
        ),
    )
    if view.status is TurnStatus.RUNNING and view.request:
        view = await service.observe(principal, view.request, wait_seconds=WAIT_SECONDS)
    return view


def facts_stated(text: str, facts: list[dict[str, Any]], values: dict[str, str]) -> list[bool]:
    folded = fold(text)
    found = []
    for fact in facts:
        patterns = [
            pattern.format(**values) if "{" in pattern else pattern for pattern in fact["any_of"]
        ]
        found.append(any(re.search(fold(pattern), folded) for pattern in patterns))
    return found


async def remove(user: User, planted: list[UUID], discussions: list[UUID]) -> None:
    """Take back what the bench made: its reminders and its discussions."""
    async with get_db_context() as db:
        for reminder_id in planted:
            reminder = await db.get(Reminder, reminder_id)
            if reminder is not None:
                await db.delete(reminder)
    for conversation_id in discussions:
        async with get_db_context() as db:
            conversation = await db.get(Conversation, conversation_id)
            if conversation is None:
                continue
            await ConversationLifecycle(db).request_delete(
                user.id,
                conversation_id,
                operation_id=uuid4(),
                expected_revision=conversation.revision,
            )


class _NoScheduler:
    """The bench never schedules: the dev API's own process holds the scheduler (2026-12-11, a
    bench that booted the full lifespan was elected leader and ran the instance's jobs)."""

    def pause_jobs(self) -> None:
        """Nothing runs here."""

    async def shutdown(self) -> None:
        """Nothing to stop."""


async def _no_scheduler(_scheduler: object) -> _NoScheduler:
    return _NoScheduler()


async def main(
    email: str, out: Path, only: int | None, variants: tuple[str, ...], ids: tuple[str, ...]
) -> None:
    """Boot the application's runtime in this process (the turn needs its checkpointer, its
    registry and its caches), without its scheduler, then measure."""
    from src.infrastructure.startup import schedulers
    from src.main import app, lifespan

    with patch.object(schedulers, "init_scheduler", _no_scheduler):
        async with lifespan(app):
            await measure(email, out, only, variants, ids)


async def measure(
    email: str, out: Path, only: int | None, variants: tuple[str, ...], ids: tuple[str, ...]
) -> None:
    corpus = json.loads(await asyncio.to_thread(CORPUS.read_text, encoding="utf-8"))
    requests = corpus["requests"][:only] if only else corpus["requests"]
    if ids:
        requests = [request for request in requests if request["id"] in ids]
    async with get_db_context() as db:
        user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        raise SystemExit("no such account")
    planted, values = await seed(user, corpus)
    discussions: list[UUID] = []
    results: list[dict[str, Any]] = []
    try:
        for variant in variants:
            principal = ExternalPrincipal(
                user_id=user.id,
                grant_id=uuid4(),
                kind=CredentialKind.PERSONAL_KEY,
                level=AccessLevel.STANDARD,
                concise_answers=variant == "concise",
                language=normalize_language(user.language),
                timezone=user.timezone,
            )
            for request in requests:
                with variant_patches(variant):
                    view = await ask(principal, request["text"], f"S5 {variant} {request['id']}")
                if view.discussion.id not in discussions:
                    discussions.append(view.discussion.id)
                run_id = open_handle(view.request, principal).run_id if view.request else ""
                response_tokens, run_tokens = (
                    await output_tokens(user.id, run_id) if run_id else (0, 0)
                )
                found = facts_stated(view.text, request["facts"], values)
                results.append(
                    {
                        "variant": variant,
                        "request": request["id"],
                        "status": view.status.value,
                        "facts": len(found),
                        "stated": sum(found),
                        "missing": [
                            f["name"]
                            for f, ok in zip(request["facts"], found, strict=True)
                            if not ok
                        ],
                        "response_tokens": response_tokens,
                        "run_tokens": run_tokens,
                        "characters": len(view.text),
                        "text": view.text,
                    }
                )
                print(
                    variant,
                    request["id"],
                    view.status.value,
                    f"{sum(found)}/{len(found)}",
                    response_tokens,
                )
    finally:
        await remove(user, planted, discussions)
    summary = {}
    for variant in variants:
        rows = [row for row in results if row["variant"] == variant]
        facts = sum(row["facts"] for row in rows)
        summary[variant] = {
            "requests": len(rows),
            "answered": sum(row["status"] == TurnStatus.ANSWERED.value for row in rows),
            "facts_stated": f"{sum(row['stated'] for row in rows)}/{facts}",
            "completeness": round(sum(row["stated"] for row in rows) / facts, 3) if facts else None,
            "response_tokens": sum(row["response_tokens"] for row in rows),
            "characters": sum(row["characters"] for row in rows),
        }
    report = json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=2)
    await asyncio.to_thread(out.write_text, report, encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--email", required=True, help="The dev account the bench runs as.")
    parser.add_argument("--out", type=Path, required=True, help="Where to write the results.")
    parser.add_argument("--only", type=int, default=None, help="Run the first N requests only.")
    parser.add_argument(
        "--variant", action="append", choices=VARIANTS, help="Run these variants (default: all)."
    )
    parser.add_argument("--request", action="append", help="Run these request ids (default: all).")
    arguments = parser.parse_args()
    asyncio.run(
        main(
            arguments.email,
            arguments.out,
            arguments.only,
            tuple(arguments.variant or VARIANTS),
            tuple(arguments.request or ()),
        )
    )
