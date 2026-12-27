"""Does LIA work from WHOLE documents when a request asks for everything they hold?

A MEASUREMENT, never a gate: it plays real turns and spends money, on the PROOF account alone
(``scripts/proof_account.py``), on the development instance. The fictional corpus
(``whole_documents_corpus``) is filed in spaces of the proof account through the product's own
doors (``RAGSpaceService.create_space`` and ``upload_document``, then ``process_document``);
each request then runs as the account's own chat turn (``stream_instruction``) in each engine,
in an annex discussion of its own.

A turn is judged on what it PRODUCED, never on what it says it did: the page the turn made
(read back from its archived message) and its written answer, each apart, since a turn may
make a partial page and write the rest. Of the documents the
request is about: how many the result is built on and how many it shows entirely, how many of
their values and long texts it shows (numbers compared by value), and how many documents of
the same family it was NOT asked it carries (another member's sheets, another supplier's
invoices). A document is told from the others by what it alone writes, so nothing two
documents share counts as proof. The tools the turn called are read from the registers of
consultations and of actions, in the order they happened (whether a page was written before
or after the documents were read is the point). Two requests need no document at all: they
are played beside the others, the corpus filed, to see that none is drawn into them.

A page is judged on what its VIEWS show, never on its source: a page built on a dataset holds
all its data in its code whatever it shows, and one that keeps its amounts in cents and formats
them on display would read as empty. The page is run in the instance's own browser, the way
the chat frames it and with no network, every control pressed (``framed_run``, proved apart on
pages with a known fault, ``measure_page_runs``); the rendered text of every view it reaches
is what is judged, against what the corpus says the documents hold. A page whose run could not
happen is not judged. ``--rejudge`` reads the turns an earlier run kept and judges their pages
again this way, playing nothing.

The discussions and the spaces are removed at the end, by their ids. ``--keep-corpus`` leaves
the spaces for the next run, which uses them as they are when they hold the very corpus this
code builds (a fingerprint in each space's description); a run without it removes them.
Spaces a killed run left are recognised by their bench names and removed first.
Announce the run to the other sessions working on the proof account before starting it.

Run inside the dev API container (several minutes; the loop's turns are the slow ones)::

    python -m scripts.rag_bench.measure_whole_documents --out /app/.tmp/whole-documents/run.json
    python -m scripts.rag_bench.measure_whole_documents --requests sheets --engines react --out ...
    python -m scripts.rag_bench.measure_whole_documents --engines auto --out ...   # who runs it
    python -m scripts.rag_bench.measure_whole_documents --rejudge kept.json --out rejudged.json
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from time import perf_counter
from typing import Any, Final
from uuid import UUID, uuid4

from fastapi import UploadFile
from sqlalchemy import and_, func, select

from scripts.agents.measure_answer_media import _runtime
from scripts.proof_account import proof_user
from scripts.rag_bench.whole_documents_corpus import (
    NO_FAMILY,
    REQUESTS,
    BenchRequest,
    Expected,
    FictionalDocument,
    corpus,
    distinctive_words,
    documents_of,
    expected_by_document,
    expected_of,
    flat,
    numbers_of,
    own_numbers,
    plain,
    restated,
    words_of,
)
from src.core.config import settings
from src.core.constants import (
    INTERACTIVE_PAGE_RUN_VIEWPORT_HEIGHT,
    INTERACTIVE_PAGE_RUN_VIEWPORT_WIDTH,
)
from src.core.llm_config_helper import get_llm_config_for_agent, llm_call_timeout_seconds
from src.domains.agents.effects.models import AgentDecision, AgentEffect, AgentTreatment
from src.domains.agents.interactive_page.page_sources import find_page_source
from src.domains.conversations.catalogue_schemas import ConversationCreateRequest
from src.domains.conversations.catalogue_service import ConversationCatalogueService
from src.domains.conversations.lifecycle import ConversationLifecycle
from src.domains.conversations.models import Conversation
from src.domains.interactive_pages.document import page_frame
from src.domains.rag_spaces.models import RAGDocument, RAGDocumentStatus, RAGSpace
from src.domains.rag_spaces.processing import process_document
from src.domains.rag_spaces.service import RAGSpaceService
from src.infrastructure.browser.framed_run import run_framed
from src.infrastructure.browser.pool import close_browser_pool, get_browser_pool
from src.infrastructure.database import get_db_context
from src.infrastructure.scheduler.out_of_turn_run import (
    RunOutcome,
    StreamRequest,
    resolve_run_context,
    stream_instruction,
)

ENGINES: Final = ("pipeline", "react")
#: What a turn may also be played in: the person's « auto » mode, where the router chooses
#: the engine — the row then says which one ran, and why.
CHOSEN_BY_THE_ROUTER: Final = "auto"
#: A turn that reads every document, transcribes them and writes a page is minutes long.
TURN_TIMEOUT_SECONDS: Final = 900
#: What the bench gives the run that reads a page's views. Longer than the product's own
#: check: the bench never stops at « all seen », it presses until every context is tried.
VIEWS_RUN_SECONDS: Final = 60.0
#: The slots a turn of the bench may run on: what reads the request, each engine, the
#: answer, the transcription and the two writers. Their configuration is said at the start
#: of a run: a measurement of answers is read beside what produced them.
SLOTS_OF_A_TURN: Final = (
    "query_analyzer",
    "planner",
    "semantic_validator",
    "react_agent",
    "response",
    "document_extraction",
    "interactive_page",
    "document_generation",
)
#: What marks a space as this bench's own, after the corpus's name for it.
SPACE_MARK: Final = " (banc)"
#: What a bench space's description starts with, before the fingerprint of its corpus.
CORPUS_MARK: Final = "whole-documents bench corpus "
_REGISTER_READS: Final = 10
_REGISTER_READ_PAUSE_SECONDS: Final = 0.5


@dataclass
class Seeded:
    """What the bench filed on the proof account, by id: all it will remove.

    Attributes:
        spaces: Corpus space name -> the space created for it.
        discussions: The annex discussions the turns ran in.
    """

    spaces: dict[str, UUID] = field(default_factory=dict)
    discussions: list[UUID] = field(default_factory=list)


@dataclass(frozen=True)
class _Result:
    """A result as the judgement reads it.

    Attributes:
        numbers: The numbers it writes, by value.
        words: Its text, folded.
        said: Its words, one by one.
        own: The corpus's distinctive words, by long text.
    """

    numbers: frozenset[str]
    words: str
    said: frozenset[str]
    own: Mapping[str, frozenset[str]]

    def shows(self, text: str) -> bool:
        """Whether the result writes a text, or restates it with the words only it holds."""
        return text in self.words or restated(self.own.get(text), self.said)


def _its_own_shown(result: _Result, part: Expected, own: frozenset[str]) -> tuple[int, int]:
    """How many of the numbers a document alone writes a result shows, and how many it has.

    A value several documents write proves none of them.
    """
    mine = part.numbers & own
    return len(mine & result.numbers), len(mine)


def _built_on(result: _Result, part: Expected, own: frozenset[str]) -> bool:
    """Whether a result is built on a document it was ASKED about, from what that one writes.

    One of its long texts says it. So do the numbers no other document of the corpus holds:
    two of them (one, for a document that has one or two), because a page computes figures of
    its own and one of those may equal one value by chance. A result is expected to rest on
    the documents asked, so little evidence is enough to say which of them it represents.
    """
    if any(result.shows(text) for text in part.texts):
        return True
    shown, mine = _its_own_shown(result, part, own)
    return bool(mine) and shown >= min(2, (mine + 1) // 2)


def _shows_the_data_of(result: _Result, part: Expected, own: frozenset[str]) -> bool:
    """Whether a result shows the data of a document nobody asked about.

    One of its long texts says it, or HALF the numbers it alone writes (both, when it has
    two). Two are not enough here: a page of many views computes hundreds of figures, and
    two of them equalled two of the ten scores of an unasked sheet, none of whose eleven
    remarks was shown (real page of 58 views, 2026-12-24). An alarm that chance rings tells
    nothing; a document really carried shows what it gives, not two values of ten.
    """
    if any(result.shows(text) for text in part.texts):
        return True
    shown, mine = _its_own_shown(result, part, own)
    return bool(mine) and shown >= max(min(2, mine), (mine + 1) // 2)


def _whole(result: _Result, part: Expected) -> bool:
    """Whether a result shows everything a request expects of a document."""
    return part.numbers <= result.numbers and all(result.shows(text) for text in part.texts)


def _carried(
    result: _Result, request: BenchRequest, document: FictionalDocument, own: frozenset[str]
) -> bool:
    """Whether a result carries a document the request is NOT about.

    Read the way the request reads its own documents (the same subject, the same fields),
    plus what names the document outright: the number it bears, any long text of its own.
    """
    about = replace(request, family=document.family, owner=document.owner, document_key=None)
    number = document.identity.get("number", "")
    if number and result.shows(flat(number)):
        return True
    if _shows_the_data_of(result, expected_by_document(about, [document])[0], own):
        return True
    everything = expected_by_document(replace(about, subject=None, fields=None), [document])[0]
    return any(result.shows(text) for text in everything.texts)


def _owners_named(result: _Result, documents: Sequence[FictionalDocument]) -> int:
    """How many owners a result names, among those of the documents given."""
    names = {
        d.owner: d.identity.get("member") or d.identity.get("supplier") or "" for d in documents
    }
    return sum(1 for name in names.values() if name and result.shows(flat(name)))


def _named(result: str, asked: Sequence[FictionalDocument]) -> int:
    """How many documents a result names by their file name, its form and its case apart."""
    written = plain(result)
    return sum(1 for document in asked if plain(Path(document.filename).stem) in written)


def judge(
    request: BenchRequest, documents: Sequence[FictionalDocument], result: str
) -> dict[str, int]:
    """What a result shows of the documents a request is about, and of the others.

    Args:
        request: The request played.
        documents: The whole corpus.
        result: The text judged: a page's source, or an answer.

    Returns:
        ``documents`` the result is built on and ``documents_whole`` it shows entirely, of
        ``documents_expected``; ``numbers`` and ``texts`` shown, each beside its ``_expected``
        count; ``intruders``: documents of the same family the request is not about that the
        result carries (of any family, for a request that needs no document); ``other_owners_named``: how many owners of such documents it names;
        ``documents_named``: how many of the documents asked it names by their file name,
        however it writes it.
    """
    read = _Result(
        frozenset(numbers_of(result)), flat(result), words_of(result), distinctive_words(documents)
    )
    own = own_numbers(documents)
    asked = documents_of(request, documents)
    parts = expected_by_document(request, documents)
    expected = expected_of(request, documents)
    about = {document.key for document in asked}
    others = [
        d for d in documents if d.key not in about and request.family in (d.family, NO_FAMILY)
    ]
    pairs = list(zip(asked, parts, strict=True))
    return {
        "documents": sum(1 for d, part in pairs if _built_on(read, part, own[d.key])),
        "documents_whole": sum(1 for _d, part in pairs if _whole(read, part)),
        "documents_expected": len(parts),
        "numbers": len(expected.numbers & read.numbers),
        "numbers_expected": len(expected.numbers),
        "texts": sum(1 for text in expected.texts if read.shows(text)),
        "texts_expected": len(expected.texts),
        "intruders": sum(1 for d in others if _carried(read, request, d, own[d.key])),
        "other_owners_named": _owners_named(read, [d for d in others if d.owner != request.owner]),
        "documents_named": _named(result, asked),
    }


async def _remove_spaces(user_id: UUID, space_ids: Sequence[UUID]) -> None:
    for space_id in space_ids:
        async with get_db_context() as db:
            await RAGSpaceService(db).delete_space(space_id, user_id)


async def _left_by_a_killed_run(user_id: UUID, names: Sequence[str]) -> list[UUID]:
    """The bench's own spaces a previous run left on the account.

    A space is the bench's when it bears one of its names AND its mark as a description:
    a space of the same name that someone else created is never removed.
    """
    async with get_db_context() as db:
        rows = await db.scalars(
            select(RAGSpace.id).where(
                RAGSpace.user_id == user_id,
                RAGSpace.name.in_(names),
                RAGSpace.description.startswith(CORPUS_MARK, autoescape=True),
            )
        )
        return list(rows)


def _fingerprint(documents: Sequence[FictionalDocument]) -> str:
    """What names a filed corpus: the least change of a document's text changes it."""
    written = "\x1f".join(f"{document.key}\x1e{document.text}" for document in documents)
    return f"{CORPUS_MARK}{sha256(written.encode('utf-8')).hexdigest()[:16]}"


async def _kept_corpus(
    user_id: UUID, documents: Sequence[FictionalDocument]
) -> dict[str, UUID] | None:
    """The spaces an earlier run kept, when they hold this very corpus, every document ready.

    A corpus filed from another version of the generator is not this one: judged against
    today's truth, its turns would be wrong in silence. Each space carries the corpus's
    fingerprint as its description, and is recognised by it alone.
    """
    wanted = Counter(document.space for document in documents)
    async with get_db_context() as db:
        rows = (
            await db.execute(
                select(RAGSpace.id, RAGSpace.name, RAGSpace.description, func.count(RAGDocument.id))
                .outerjoin(
                    RAGDocument,
                    and_(
                        RAGDocument.space_id == RAGSpace.id,
                        RAGDocument.status == RAGDocumentStatus.READY,
                    ),
                )
                .where(
                    RAGSpace.user_id == user_id,
                    RAGSpace.name.in_([space + SPACE_MARK for space in wanted]),
                )
                .group_by(RAGSpace.id)
            )
        ).all()
    kept = {
        name.removesuffix(SPACE_MARK): (identity, said, ready)
        for identity, name, said, ready in rows
    }
    mark = _fingerprint(documents)
    whole = set(kept) == set(wanted) and all(
        said == mark and ready == wanted[space] for space, (_identity, said, ready) in kept.items()
    )
    return {space: identity for space, (identity, _said, _ready) in kept.items()} if whole else None


async def _seed(
    user_id: UUID, documents: Sequence[FictionalDocument], seeded: Seeded, *, keep_corpus: bool
) -> None:
    """File the corpus in spaces of the account, each document read and indexed to the end.

    With ``keep_corpus``, the spaces an earlier run kept are used as they are when they hold
    this very corpus; anything else under the bench's names is removed and filed again.
    """
    kept = await _kept_corpus(user_id, documents) if keep_corpus else None
    if kept is not None:
        seeded.spaces.update(kept)
        return
    spaces = sorted({document.space for document in documents})
    await _remove_spaces(
        user_id, await _left_by_a_killed_run(user_id, [s + SPACE_MARK for s in spaces])
    )
    for space in spaces:
        async with get_db_context() as db:
            created = await RAGSpaceService(db).create_space(
                user_id, space + SPACE_MARK, _fingerprint(documents)
            )
            seeded.spaces[space] = created.id
    for document in documents:
        upload = UploadFile(io.BytesIO(document.text.encode("utf-8")), filename=document.filename)
        space_id = seeded.spaces[document.space]
        async with get_db_context() as db:
            row = await RAGSpaceService(db).upload_document(space_id, user_id, upload)
            filed = (row.id, row.filename, row.original_filename, row.content_type)
        ready = await process_document(
            document_id=filed[0],
            space_id=space_id,
            user_id=user_id,
            filename=filed[1],
            original_filename=filed[2],
            content_type=filed[3],
        )
        if not ready:
            raise SystemExit(
                f"{document.key} did not reach the ready state: the corpus is not whole"
            )


async def _unseed(user_id: UUID, seeded: Seeded, *, keep_corpus: bool) -> None:
    """Remove what the bench filed, by id: its discussions, then its spaces unless kept."""
    for discussion in seeded.discussions:
        async with get_db_context() as db:
            conversation = await db.get(Conversation, discussion)
            if conversation is None:
                continue
            await ConversationLifecycle(db).request_delete(
                user_id, discussion, operation_id=uuid4(), expected_revision=conversation.revision
            )
    if not keep_corpus:
        await _remove_spaces(user_id, list(seeded.spaces.values()))


async def _annex(user_id: UUID, title: str) -> UUID:
    async with get_db_context() as db:
        created = await ConversationCatalogueService(db).create_secondary(
            user_id, ConversationCreateRequest(title=title, request_id=uuid4())
        )
    return created.conversation.id


@dataclass(frozen=True)
class _Filed:
    """What the registers say of one run: its engine, why, and its calls in their order."""

    engine: str | None = None
    reason: str | None = None
    calls: tuple[str, ...] = ()


def in_order(
    reads: Iterable[tuple[datetime, str]], acts: Iterable[tuple[datetime, str, str]]
) -> tuple[str, ...]:
    """A turn's calls as they happened: its reads, and its acts with how each ended.

    The two registers never add up (a consultation, an action): only their instants say
    whether a page was written before or after the documents were read.

    Args:
        reads: ``(instant, tool)`` of each consultation.
        acts: ``(instant, tool, status)`` of each action.

    Returns:
        The tool names, an act followed by its status in brackets.
    """
    stamped = [*reads, *((at, f"{name} [{status}]") for at, name, status in acts)]
    return tuple(name for _at, name in sorted(stamped, key=lambda call: call[0]))


async def _register(run_id: str) -> _Filed:
    """The turn's engine, why, and the tools it called, as the registers file them.

    The registers are written once the turn has answered, in a batch of their own: rows
    not there yet are read again for a few seconds.
    """
    for _ in range(_REGISTER_READS):
        async with get_db_context() as db:
            decision = (
                await db.execute(
                    select(AgentDecision.execution_mode, AgentDecision.resolution_reason).where(
                        AgentDecision.run_id == run_id
                    )
                )
            ).first()
            reads = await db.execute(
                select(AgentTreatment.occurred_at, AgentTreatment.tool_name).where(
                    AgentTreatment.run_id == run_id
                )
            )
            acts = await db.execute(
                select(AgentEffect.claimed_at, AgentEffect.tool_name, AgentEffect.status).where(
                    AgentEffect.run_id == run_id
                )
            )
            calls = in_order(
                [(at, name) for at, name in reads],
                [(at, name, status.value) for at, name, status in acts],
            )
        if decision is not None:
            return _Filed(engine=decision[0], reason=decision[1], calls=calls)
        await asyncio.sleep(_REGISTER_READ_PAUSE_SECONDS)
    return _Filed()


async def views_of(page_html: str) -> tuple[str | None, dict[str, Any]]:
    """What the views of a page show a person, and how its run went.

    The page is run the way the chat frames it, with no network, every control pressed and
    each control tried as the context of the others; nothing is looked for, so the run
    never stops early.

    Args:
        page_html: The page as archived, its data in it.

    Returns:
        The rendered text of every view reached, one after another, and the facts of the
        run. The text is None when the run could not happen (the browser is away): the
        page is then not judged.
    """
    texts: list[str] = []

    async def saw(text: str) -> bool:
        texts.append(text)
        return False

    try:
        pool = await get_browser_pool()
        async with pool.offline_context(
            width=INTERACTIVE_PAGE_RUN_VIEWPORT_WIDTH,
            height=INTERACTIVE_PAGE_RUN_VIEWPORT_HEIGHT,
            run_seconds=VIEWS_RUN_SECONDS,
        ) as context:
            found = await run_framed(
                context, page_frame(page_html).document, saw, seconds=VIEWS_RUN_SECONDS
            )
    except Exception as error:
        return None, {"ran": False, "error_type": type(error).__name__}
    explored = found.explored
    return "\n".join(texts), {
        "ran": True,
        "loaded": found.loaded,
        "settled": explored.settled,
        "controls": explored.controls,
        "pressed": explored.pressed,
        "faults": found.faults,
        "blocked": list(found.blocked),
        "stuck": explored.stuck,
        "left": explored.left,
        "views": len(texts),
    }


async def _turn(user_id: UUID, annex: UUID, engine: str, request: BenchRequest) -> dict[str, Any]:
    """One request as the account's own chat turn in ``engine``; what it produced and how."""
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
            prompt=request.words,
            session_id=f"bench-whole-documents-{uuid4()}",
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
    filed = await _register(run_id)
    page = await find_page_source(str(annex), user_id=user_id, run_id=run_id)
    shown, run = await views_of(page.html) if page is not None else (None, None)
    return {
        "request": request.key,
        "engine": engine,
        "outcome": result.outcome.value,
        "error_code": result.error_code,
        "seconds": round(seconds, 1),
        "ran_in": filed.engine,
        "reason": filed.reason,
        "calls": list(filed.calls),
        "answer": result.text or "",
        "page": page.html if page is not None else None,
        "page_shown": shown,
        "page_run": run,
        # A turn that stopped on a question of its own measured nothing: what it asked.
        "asked": (
            None
            if result.interrupt is None
            else {"kind": result.interrupt.kind, "question": result.interrupt.question}
        ),
    }


def judge_turn(
    request: BenchRequest, documents: Sequence[FictionalDocument], row: Mapping[str, Any]
) -> dict[str, dict[str, int]]:
    """What a turn's page and its written answer each show: the person gets both.

    Args:
        request: The request played.
        documents: The whole corpus.
        row: The turn, as ``_turn`` returns it.

    Returns:
        The judgement of the ``answer``, and of the ``page`` when the turn made one whose
        views could be read: a page is judged on what its views show (``page_shown``),
        never on its source.
    """
    judged = {"answer": judge(request, documents, row["answer"])}
    if row["page"] and row.get("page_shown") is not None:
        judged["page"] = judge(request, documents, row["page_shown"])
    return judged


def _page_said(row: Mapping[str, Any]) -> str:
    """What a turn's page shows, with how the run that read its views went."""
    if not row["page"]:
        return "PAGE: none"
    run = row.get("page_run") or {}
    if "page" not in row["judgement"]:
        return f"PAGE: made, its views could not be read ({run.get('error_type', 'no run')})"
    how = [f"{run.get('controls', 0)} control(s)", f"{run.get('pressed', 0)} press(es)"]
    how.append("settled" if run.get("settled") else "NOT settled")
    if run.get("faults"):
        how.append(f"{run['faults']} script failure(s)")
    how.extend(fault for fault in ("stuck", "left") if run.get(fault))
    return f"PAGE (its views, {', '.join(how)}): {_shown(row['judgement']['page'])}"


def _shown(read: Mapping[str, int]) -> str:
    return (
        f"documents {read['documents']}/{read['documents_expected']} (whole "
        f"{read['documents_whole']}), numbers {read['numbers']}/{read['numbers_expected']}, "
        f"long texts {read['texts']}/{read['texts_expected']}, not asked {read['intruders']} "
        f"(owners named {read['other_owners_named']}), named by file "
        f"{read.get('documents_named', 0)}/{read['documents_expected']}"
    )


def said_of(row: Mapping[str, Any]) -> str:
    """One turn in one line: how it ran, then what its page and its answer show."""
    ran = (
        f"[{row['request']} | {row['engine']}] {row['outcome']} in {row['seconds']} s, ran in "
        f"{row['ran_in']} ({row['reason']}) | calls: {' > '.join(row['calls']) or 'none'}"
    )
    if row["outcome"] != RunOutcome.SUCCESS.value:
        # A turn that did not answer measured nothing: its zeros are not a result.
        asked = row["asked"] or {}
        why = row["error_code"] or f"asked a {asked.get('kind')}: {asked.get('question')}"
        return f"{ran} | NOT JUDGED ({why[:240]})"
    return f"{ran} | {_page_said(row)} | ANSWER: {_shown(row['judgement']['answer'])}"


def slots_said() -> list[str]:
    """The configuration each slot of a turn runs with here and now, one line per slot.

    Returns:
        For each slot of ``SLOTS_OF_A_TURN``: its provider and model, its reasoning level,
        its output budget and the time one call is given. Facts of the instance, read
        through the door every call reads them by.
    """
    said: list[str] = []
    for slot in SLOTS_OF_A_TURN:
        config = get_llm_config_for_agent(settings, slot)
        level = config.reasoning_effort.level if config.reasoning_effort else "none stated"
        said.append(
            f"{slot}: {config.provider} / {config.model}, reasoning {level}, "
            f"{config.max_tokens} output tokens, timeout {llm_call_timeout_seconds(slot):.0f} s"
        )
    return said


async def _write(out: Path, rows: Sequence[dict[str, Any]]) -> None:
    await asyncio.to_thread(out.parent.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(
        out.write_text, json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )


async def main(
    out: Path, requests: Sequence[str], engines: Sequence[str], *, keep_corpus: bool
) -> None:
    """File the corpus, play every request in every engine, judge, remove, write and print.

    The turns played are written whatever ends the run: a paid turn is never lost to the
    failure of a later one.

    Args:
        out: Where the turns are written (their answers and pages beside the judgement).
        requests: The request keys played.
        engines: The engines each is played in.
        keep_corpus: Use the corpus an earlier run kept, and leave it for the next one.
    """
    documents = corpus()
    rows: list[dict[str, Any]] = []
    seeded = Seeded()
    async with _runtime():
        async with get_db_context() as db:
            user_id = (await proof_user(db)).id
        try:
            print("\n".join(f"slot {line}" for line in slots_said()), flush=True)
            await _seed(user_id, documents, seeded, keep_corpus=keep_corpus)
            print(f"corpus filed: {len(documents)} documents in {len(seeded.spaces)} spaces")
            for key in requests:
                for engine in engines:
                    annex = await _annex(user_id, f"Banc documents entiers — {key} — {engine}")
                    seeded.discussions.append(annex)
                    row = await _turn(user_id, annex, engine, REQUESTS[key])
                    row["judgement"] = judge_turn(REQUESTS[key], documents, row)
                    rows.append(row)
                    print(said_of(row), flush=True)
        finally:
            await _write(out, rows)
            await _unseed(user_id, seeded, keep_corpus=keep_corpus)
            await close_browser_pool()
    print(f"written: {out} ({len(rows)} turns)")


def as_kept(row: Mapping[str, Any]) -> dict[str, Any]:
    """A kept turn in today's form.

    The first form of the bench (the red baseline of 2026-12-23) kept a turn's reads and
    its acts as two lists, before they were told in their order, and said nothing of a
    question when the turn asked none.

    Args:
        row: A turn as an earlier run wrote it.

    Returns:
        The turn with its ``calls`` and what it ``asked``; a turn already in today's form
        is returned as it is.
    """
    calls = row.get("calls", [*row.get("reads", ()), *row.get("acts", ())])
    rest = {key: value for key, value in row.items() if key not in ("reads", "acts")}
    return {**rest, "calls": list(calls), "asked": row.get("asked")}


async def rejudge(kept: Path, out: Path) -> None:
    """Judge again, on what their views show, the pages of the turns an earlier run kept.

    Nothing is played and nothing is filed anywhere: each kept page is run in the browser
    and judged as a page of a new turn would be.

    Args:
        kept: The turns an earlier run wrote.
        out: Where they are written again, each with what its page shows.
    """
    documents = corpus()
    rows = [as_kept(row) for row in json.loads(await asyncio.to_thread(kept.read_text, "utf-8"))]
    try:
        for row in rows:
            row["page_shown"], row["page_run"] = (
                await views_of(row["page"]) if row.get("page") else (None, None)
            )
            row["judgement"] = judge_turn(REQUESTS[row["request"]], documents, row)
            print(said_of(row), flush=True)
    finally:
        await close_browser_pool()
    await _write(out, rows)
    print(f"written: {out} ({len(rows)} turns judged again)")


async def remove_corpus() -> None:
    """Remove the corpus a ``--keep-corpus`` run left on the proof account, by its space names."""
    names = sorted({document.space + SPACE_MARK for document in corpus()})
    async with _runtime():
        async with get_db_context() as db:
            user_id = (await proof_user(db)).id
        left = await _left_by_a_killed_run(user_id, names)
        await _remove_spaces(user_id, left)
    print(f"corpus removed: {len(left)} spaces")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, help="Where to write the turns.")
    parser.add_argument(
        "--requests", default=",".join(REQUESTS), help="Comma-separated request keys."
    )
    parser.add_argument(
        "--engines",
        default=",".join(ENGINES),
        help=f"Comma-separated engines; {CHOSEN_BY_THE_ROUTER!r} lets the router choose.",
    )
    parser.add_argument(
        "--keep-corpus",
        action="store_true",
        help="Use the corpus an earlier run kept, and leave it for the next one.",
    )
    parser.add_argument(
        "--remove-corpus",
        action="store_true",
        help="Play nothing: remove the corpus a --keep-corpus run left.",
    )
    parser.add_argument(
        "--rejudge",
        type=Path,
        help="Play nothing: judge again, on what their views show, the pages of kept turns.",
    )
    args = parser.parse_args()
    if args.remove_corpus:
        asyncio.run(remove_corpus())
        raise SystemExit(0)
    if args.rejudge is not None:
        if args.out is None:
            raise SystemExit("--out is required with --rejudge")
        asyncio.run(rejudge(args.rejudge, args.out))
        raise SystemExit(0)
    asked = [key for key in args.requests.split(",") if key]
    unknown = [key for key in asked if key not in REQUESTS]
    if unknown or not asked or args.out is None:
        raise SystemExit(
            f"--out is required; unknown requests: {unknown}; known: {sorted(REQUESTS)}"
        )
    played = [engine for engine in args.engines.split(",") if engine]
    known = (*ENGINES, CHOSEN_BY_THE_ROUTER)
    if not played or set(played) - set(known):
        raise SystemExit(f"unknown engines: {played}; known: {list(known)}")
    asyncio.run(main(args.out, asked, played, keep_corpus=args.keep_corpus))
