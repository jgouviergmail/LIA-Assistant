"""Measure how a real model places and lays out a turn's media (ADR-421).

A MEASUREMENT, never a gate: it calls the real providers and the account's own MCP servers, and
spends money. Each prompt runs as the account's own chat turn — its display mode, its execution
mode, its preferences (``resolve_run_context``) — through the server's own runner
(``stream_instruction``), in ONE annex discussion of its own, which it KEEPS: the owner opens it
in the application to judge the layout by eye. Its Main discussion is never written.

For each prompt it writes the answer as stored (the media blocks included) and prints the
layout of every block the model placed: its words, as classes the page draws. When LIA stops
on a question, ``--answer`` is the account's reply, given once, resuming the same run. The
account is the one owning the personal MCP server named by ``--server``; no address is read or
printed.

Run inside lia-api-dev (the account's own budget)::

    python -m scripts.agents.measure_answer_media --server AllTrails \\
        --prompt "recherche le détail de 3 randonnées proches de chez moi" \\
        --out /tmp/answer_media.json
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import UUID, uuid4

from sqlalchemy import func, select

from src.domains.conversations.catalogue_schemas import ConversationCreateRequest
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.domains.conversations.models import Conversation
from src.domains.user_mcp.models import UserMCPServer
from src.infrastructure.database import get_db_context
from src.infrastructure.scheduler.out_of_turn_run import (
    RunOutcome,
    RunResult,
    StreamRequest,
    resolve_run_context,
    stream_instruction,
)

TITLE = "Preuve médias (ADR-421)"
TURN_TIMEOUT_SECONDS = 600
_BLOCK = re.compile(r'<div class="(lia-media [^"]*)" data-media-set=')


class _NoScheduler:
    """The bench never schedules: the dev API's own process holds the scheduler (a bench that
    booted the full lifespan was once elected leader and ran the instance's jobs)."""

    def pause_jobs(self) -> None:
        """Nothing runs here."""

    async def shutdown(self) -> None:
        """Nothing to stop."""


async def _no_scheduler(_scheduler: object) -> _NoScheduler:
    return _NoScheduler()


@contextlib.asynccontextmanager
async def _runtime() -> AsyncIterator[None]:
    """The application's runtime in this process (checkpointer, registries, caches, MCP
    pools), without its scheduler."""
    from src.infrastructure.startup import schedulers
    from src.main import app, lifespan

    with patch.object(schedulers, "init_scheduler", _no_scheduler):
        async with lifespan(app):
            yield


async def _owner_of(server: str) -> UUID:
    """The one account owning a personal MCP server of that name (any case)."""
    async with get_db_context() as db:
        owners = (
            await db.scalars(
                select(UserMCPServer.user_id)
                .where(func.lower(UserMCPServer.name) == server.lower())
                .distinct()
            )
        ).all()
    if len(owners) != 1:
        raise SystemExit(f"{len(owners)} accounts own a server named so: name exactly one")
    return owners[0]


async def _annex(user_id: UUID) -> UUID:
    """A new annex discussion for the bench's turns, kept for the owner to open."""
    async with get_db_context() as db:
        created = await ConversationCatalogueService(db).create_secondary(
            user_id, ConversationCreateRequest(title=TITLE, request_id=uuid4())
        )
    return created.conversation.id


async def _run(
    user_id: UUID, annex: UUID, prompt: str, run_id: str, *, resuming: bool
) -> RunResult:
    """One message of the account in the annex: a prompt, or its answer to LIA's question."""
    async with get_db_context() as db:
        context = await resolve_run_context(db, user_id)
        revision = await db.scalar(select(Conversation.revision).where(Conversation.id == annex))
    if context is None:
        raise SystemExit("the account is unknown or inactive")
    return await stream_instruction(
        StreamRequest(
            user_id=user_id,
            prompt=prompt,
            session_id=f"bench-answer-media-{uuid4()}",
            language=context.language,
            timezone=context.timezone,
            display_name=context.display_name,
            display_mode=context.display_mode,
            timeout_seconds=TURN_TIMEOUT_SECONDS,
            max_attempts=1,
            retry_delay_seconds=0,
            run_id=run_id,
            original_run_id=run_id if resuming else None,
            resume_pending=resuming,
            execution_mode=context.execution_mode,
            spoken_by_person=True,
            memory_enabled=context.memory_enabled,
            journals_enabled=context.journals_enabled,
            psyche_enabled=context.psyche_enabled,
            conversation_id=annex,
            conversation_revision=revision,
        )
    )


async def _turn(user_id: UUID, annex: UUID, prompt: str, answer: str | None) -> dict[str, Any]:
    """One prompt as the account's own chat turn; a question LIA asks is answered once."""
    run_id = str(uuid4())
    result = await _run(user_id, annex, prompt, run_id, resuming=False)
    asked = result.outcome is RunOutcome.WAITING
    if asked and answer:
        result = await _run(user_id, annex, answer, run_id, resuming=True)
    return {
        "prompt": prompt,
        "asked": asked,
        "outcome": result.outcome.value,
        "error_code": result.error_code,
        "error": result.error,
        "blocks": _BLOCK.findall(result.text or ""),
        "answer": result.text,
    }


async def main(
    server: str, prompts: list[str], out: Path, annex: UUID | None, answer: str | None
) -> None:
    """Boot the runtime, run each prompt in one kept annex, write the answers."""
    async with _runtime():
        user_id = await _owner_of(server)
        annex = annex or await _annex(user_id)
        results = [await _turn(user_id, annex, prompt, answer) for prompt in prompts]
    report = {"annex": str(annex), "results": results}
    await asyncio.to_thread(
        out.write_text, json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"annex discussion kept: {annex}")
    for index, row in enumerate(results, start=1):
        print(
            f"turn {index}: {row['outcome']} ({row['error_code']}), asked: {row['asked']}, "
            f"{len(row['blocks'])} media blocks: {row['blocks']}"
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--server", required=True, help="A personal MCP server the account owns.")
    parser.add_argument("--prompt", action="append", required=True, help="A turn to run.")
    parser.add_argument("--out", type=Path, required=True, help="Where to write the answers.")
    parser.add_argument(
        "--annex", type=UUID, default=None, help="Run in this annex (default: a new one)."
    )
    parser.add_argument(
        "--answer", default=None, help="What the account answers when LIA asks a question."
    )
    arguments = parser.parse_args()
    asyncio.run(
        main(arguments.server, arguments.prompt, arguments.out, arguments.annex, arguments.answer)
    )
