"""Workboard tools — the person's board of tickets, from the chat (ADR-276).

Seven capabilities: create a ticket, change one, comment on one, list them,
read one in full, delete one — and list the CATEGORIES the board is split into.

**No business rule lives here.** ``WorkboardService`` owns the rights, the
bounds, the transitions and the peer resolution; every tool below turns words
into a call and a refusal into a stable CODE. A tool that decided any of it
again would be a second authority on the same question, and the two would
eventually disagree — the failure the ADR-185 folding rule and the ADR-184
bound rule both describe.

Four consequences of that choice, each visible in the code:

- **a refusal travels as its code**, never as a French sentence. The frontend
  resolves the code from its own locales and the model rephrases it in the
  person's language (ADR-256); composing prose here would be right in one
  language and wrong in five. True of every tool here: the creation and the
  readers answer it themselves, and the update, the comment and the deletion
  — which ask through the native tools' shared preparation, whose own answer
  names no cause — let it out through ``workboard_refusal``.
- **dates are normalised ONCE**, through ``normalize_user_datetime``: the model
  writes the person's LOCAL intent, sometimes with the wrong offset, and a
  hand-rolled parse here would be a second interpretation of the same instant.
- **a ticket is named by id OR by its exact title**, resolved by
  ``resolve_reference``, which REFUSES an ambiguous title rather than guessing:
  acting on the wrong ticket is worse than asking which one.
- **a category is read, filtered on and filed under — never administered.** A
  tool names a ticket's category, narrows the board to one and files a ticket
  under one, always by the NAME the person uses. Creating, renaming, reordering
  and deleting a category happen on the board (owner arbitration, 2026-11-11):
  no tool here does it, and the manifests say so.
- **a built-in lane is a WORD, never a name.** « Ideas » and « Bugs » are on
  every board and are named by translation, so a tool takes and says the
  board's own value (``lane``: ``ideas`` | ``bugs``) and the answer words it in
  the person's language. A ticket filed there is held by the administration;
  who holds it then, and who may take it out, are the service's rules.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Annotated, Any, Final
from uuid import UUID

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg
from pydantic import Field, StrictBool
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.exceptions import (
    AuthorizationError,
    ResourceNotFoundError,
    ValidationError,
    raise_not_found_or_unauthorized,
)
from src.domains.agents.application.availability import application_access_error_code
from src.domains.agents.application.workboard_create import creation_access
from src.domains.agents.application.workboard_create_schemas import WorkboardCreateInput
from src.domains.agents.application.workboard_update_schemas import WorkboardUpdateInput
from src.domains.agents.constants import AGENT_TICKET, CONTEXT_DOMAIN_TICKETS
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.context.schemas import ContextSaveMode
from src.domains.agents.data_registry.models import RegistryItem
from src.domains.agents.tools.decorators import read_tool, write_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import (
    validate_runtime_config,
)
from src.domains.agents.tools.workboard_comment_tool import propose_workboard_comment
from src.domains.agents.tools.workboard_creation_tool import propose_workboard_creation
from src.domains.agents.tools.workboard_delete_tool import propose_workboard_delete
from src.domains.agents.tools.workboard_update_tool import propose_workboard_update
from src.domains.agents.workboard.category_manifest import categories_managed_from
from src.domains.agents.workboard.context import ticket_registry_items
from src.domains.users.models import User
from src.domains.workboard.board_queries import AssigneeFilter, BoardFilters, search_words
from src.domains.workboard.constants import (
    CLOSED_STATUSES,
    STATUS_ORDER,
    FeedbackLane,
    ticket_columns_line,
)
from src.domains.workboard.contract import ContractVerdict
from src.domains.workboard.lane_authors import lane_authors
from src.domains.workboard.link_queries import open_predecessor_counts
from src.domains.workboard.link_service import read_ticket_links
from src.domains.workboard.schemas import FeedbackLaneRef, TicketLinks
from src.domains.workboard.service import WorkboardService
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


def _refusal(error: Exception) -> UnifiedToolOutput:
    """Turn a service refusal into a typed tool failure.

    The service raises with a STABLE code (``workboard_*``); it travels
    untouched so the frontend can translate it and the model can rephrase it.
    Composing a sentence here would freeze one language into a payload.

    Args:
        error: What the service raised.

    Returns:
        The typed failure.
    """
    code = str(getattr(error, "detail", "") or error) or "WORKBOARD_ERROR"
    return UnifiedToolOutput.failure(
        message=code,
        error_code="INVALID_INPUT" if isinstance(error, ValidationError) else "NOT_FOUND",
        metadata={"workboard_error": code},
    )


def _ticket_summary(ticket: Any, names: dict[UUID, str]) -> dict[str, Any]:
    """The bounded view of a ticket a tool hands back.

    Deliberately narrow: an agent answering « where is this ticket at » needs the
    column, the priority, the category and the dates — not the whole row, whose
    description can run to thousands of characters the model would pay for twice.

    Args:
        ticket: The row.
        names: Name of each category the page's tickets are filed under.

    Returns:
        The summary. ``category`` is the NAME — never an id, which says nothing
        to a model or a person — or None for a ticket filed under no category
        of the reader's board: nothing at all, or, for the step of a ticket
        held for somebody else, a lane of its owner's the reader does not see.
        ``lane`` is the built-in lane it is filed in, by the board's own value,
        or None: such a ticket has no category and ``assignee_kind`` says the
        administration holds it.
    """
    return {
        "id": str(ticket.id),
        "title": ticket.title,
        "status": ticket.status,
        "priority": ticket.priority,
        "assignee_kind": ticket.assignee_kind,
        "category": names.get(ticket.category_id) if ticket.category_id else None,
        "lane": ticket.feedback_lane,
        "start_at": ticket.start_at.isoformat() if ticket.start_at else None,
        "due_at": ticket.due_at.isoformat() if ticket.due_at else None,
    }


def _listed_page(
    rows: Sequence[Any],
    names: dict[UUID, str],
    waits: dict[UUID, int],
    authors: dict[UUID, str],
) -> tuple[list[dict[str, Any]], dict[str, RegistryItem]]:
    """A page of the board as the tool hands it back and as its cards show it.

    ``waits_on`` is a fact of the MOMENT: it is told to the model and shown on
    the card, and left out of the registry payload — what a later turn re-reads
    of the ticket would otherwise carry a count that went stale. ``filed_by``
    is left out for another reason: a name is read from the accounts each time,
    for the reader the read was made for, and is copied nowhere.

    Args:
        rows: The page's tickets.
        names: Name of each category the page's tickets are filed under.
        waits: Open tickets each ticket comes after; absent means none.
        authors: Name of each account an administrator reads a ticket of.

    Returns:
        The tickets with their exact wait and whose they are, and the
        registry items of the page.
    """
    summaries = [_ticket_summary(row, names) for row in rows]
    tickets = [
        {
            **summary,
            "waits_on": waits.get(row.id, 0),
            "filed_by": authors.get(row.owner_user_id),
        }
        for summary, row in zip(summaries, rows, strict=True)
    ]
    shown: dict[str, dict[str, Any]] = {}
    for row in rows:
        facts = {"waits_on": waits.get(row.id), "filed_by": authors.get(row.owner_user_id)}
        # Only what there is to show: a ticket waiting on nothing shows no wait.
        shown[str(row.id)] = {key: value for key, value in facts.items() if value}
    return tickets, ticket_registry_items(
        summaries, tool_name="list_tickets_tool", display_by_id=shown
    )


def _contract_view(ticket: Any) -> dict[str, Any] | None:
    """What the last check of a ticket's contract decided, or None.

    Args:
        ticket: The row.

    Returns:
        The verdict as the ticket keeps it — each point, what was found, the
        question on a blocker, why nothing was judged — without the run it
        judged; None for a ticket never checked, or a verdict nobody can read.
    """
    verdict = ContractVerdict.from_payload(ticket.contract_verdict)
    if verdict is None:
        return None
    return {key: value for key, value in verdict.to_payload().items() if key != "run_id"}


def _order_view(links: TicketLinks) -> dict[str, Any]:
    """The tickets around one ticket, as its reader sees them.

    Args:
        links: The order, in the API's shape.

    Returns:
        The tickets it comes after and those that come after it, by id, title
        and column, each with the EXACT number out of the reader's sight; past
        its list, how many more come after it (``followed_by_more``).
    """
    return {
        "comes_after": [row.model_dump(mode="json") for row in links.after],
        "comes_after_hidden": links.after_hidden,
        "followed_by": [row.model_dump(mode="json") for row in links.then],
        "followed_by_more": links.then_more,
        "followed_by_hidden": links.then_hidden,
    }


async def _actor(db: AsyncSession, user_id: UUID) -> User | UnifiedToolOutput:
    """Historical readers use the same fresh application/Workboard/account authority."""
    try:
        return await creation_access(db, user_id)
    except AuthorizationError as refused:
        return UnifiedToolOutput.failure(
            message="Workboard reading refused.", error_code=application_access_error_code(refused)
        )
    except SQLAlchemyError:
        return UnifiedToolOutput.failure(
            message="Workboard reading unavailable.", error_code="DEPENDENCY_ERROR"
        )


def _board_side(assignee: str | None) -> AssigneeFilter:
    """Which side of the board the reader asked for.

    An unknown word reads as « all » rather than refusing: a filter the model
    mis-spelled must not turn « what is on my board » into an error message.

    Args:
        assignee: What the model wrote, or None.

    Returns:
        A declared filter value.
    """
    if assignee in ("me", "lia", "peer", "all"):
        return assignee
    return "all"


#: The built-in lanes, in board order: the values a tool takes and says.
_LANES: Final[tuple[str, ...]] = tuple(lane.value for lane in FeedbackLane)


def _unknown_lane(lane: str) -> UnifiedToolOutput:
    """Refuse a lane that is none of the board's, saying which ones are.

    Refused rather than read as « every lane »: an empty page, or the whole
    board, would answer another question than the one asked.

    Args:
        lane: What the model wrote.

    Returns:
        The typed failure, naming the closed list.
    """
    return UnifiedToolOutput.failure(
        message=f"lane must be one of: {', '.join(_LANES)}.",
        error_code="INVALID_INPUT",
        metadata={"lanes": list(_LANES)},
    )


#: The board's own « open » set, in board order: every column but the closed ones.
_OPEN_COLUMNS: Final[tuple[str, ...]] = tuple(
    status for status in STATUS_ORDER if status not in CLOSED_STATUSES
)


def _columns(status: str | None, open_only: bool | None) -> tuple[str, ...] | None:
    """The columns a listing keeps.

    « Open tickets » is the board's own set, never its first column: a plan
    that read ``todo`` for it left out what is in progress, waiting and still
    an idea (ADR-390 qualification, E02). A named column is the narrower ask.

    Args:
        status: One column the model named, or None.
        open_only: Whether only the tickets still open are asked for.

    Returns:
        The columns, or None for every column.
    """
    if status:
        return (status,)
    if open_only:
        return _OPEN_COLUMNS
    return None


def _asked_filters(
    *,
    status: str | None,
    open_only: bool | None,
    assignee: str | None,
    priority: str | None,
    overdue: bool | None,
    query: str | None,
    categories: tuple[UUID, ...] | None,
    uncategorized: bool | None,
    lane: str | None,
) -> BoardFilters:
    """What a listing narrows the board to, from the words of the call.

    Args:
        status: One column the model named, or None.
        open_only: Whether only the tickets still open are asked for.
        assignee: The side asked for, as the model wrote it.
        priority: One priority, or None.
        overdue: Only what is late.
        query: Words a ticket must all mention.
        categories: The lanes a category NAME resolved to, or None.
        uncategorized: Also what is filed nowhere.
        lane: A built-in lane, already held to the board's list, or None.

    Returns:
        The board's own filter: the three lane filters widen each other.
    """
    return BoardFilters(
        statuses=_columns(status, open_only),
        assignee=_board_side(assignee),
        priorities=(priority,) if priority else None,
        overdue=bool(overdue),
        words=search_words(query) if query else None,
        categories=categories,
        uncategorized=bool(uncategorized),
        feedback_lanes=(lane,) if lane else None,
    )


@write_tool(name="create_ticket", agent_name=AGENT_TICKET)
async def create_ticket_tool(
    title: Annotated[str | None, "Legacy title; use request for the full current UI schema"] = None,
    description: Annotated[
        str | None,
        "What it is about. When assignee='lia' this IS the brief LIA will run.",
    ] = None,
    priority: Annotated[str | None, "low | medium | high | urgent"] = None,
    status: Annotated[
        str | None,
        "The column: " + ticket_columns_line(),
    ] = None,
    start_at: Annotated[str | None, "When work may start, the user's LOCAL time (ISO 8601)"] = None,
    due_at: Annotated[str | None, "When it is due, the user's LOCAL time (ISO 8601)"] = None,
    assignee: Annotated[
        str | None, "'me' (default), 'lia', or the exact NAME of a connected user"
    ] = None,
    parent_ticket: Annotated[
        str | None, "The ticket this is a step of, by id or exact title (ONE level)"
    ] = None,
    follow: Annotated[
        StrictBool | None, "Be told in the chat about this ticket (off by default)"
    ] = None,
    category: Annotated[
        str | None, "File it under this category: the exact NAME of one of the user's own"
    ] = None,
    lane: Annotated[
        FeedbackLaneRef | None,
        "File it in a built-in lane instead of a category, for the people who run this LIA "
        "to read: 'ideas' (a suggestion about LIA) or 'bugs' (something of LIA that went "
        "wrong). Not for a personal idea or note: that is the 'idea' column",
    ] = None,
    done_when: Annotated[
        str | None, "What must be TRUE for it to be done: one checkable point per line"
    ] = None,
    close_when_met: Annotated[
        StrictBool | None,
        "Close it by itself once every point is met (off: it waits for the user's validation)",
    ] = None,
    after: Annotated[
        list[str] | None,
        "Tickets to finish FIRST, each by id or exact title: LIA takes this one once they are done",
    ] = None,
    request: WorkboardCreateInput | None = None,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, object] | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Prepare mandatory confirmation for an exact ticket creation.

    Args:
        title: What the ticket is.
        description: What it is about; the brief when LIA holds it.
        priority: How urgent it is.
        status: Which column to create it in.
        start_at: When work may start, in the user's local time.
        due_at: When it is due, in the user's local time.
        assignee: Who holds it.
        parent_ticket: The ticket this one is a step of.
        follow: Whether to be told about it in the chat.
        category: The name of the user's own category to file it under.
        lane: The built-in lane to file it in, held by the administration.
        done_when: The contract « Terminé quand… », one point per line.
        close_when_met: Whether a kept contract closes the ticket by itself.
        after: The tickets it comes after, each by id or exact title.
        request: Full current source UI configuration; exclusive with legacy fields.
        runtime: LangChain tool runtime (injected).

    Returns:
        A pending native confirmation, with no ticket creation.
    """
    return await propose_workboard_creation(
        runtime,
        request,
        {
            "title": title,
            "description": description,
            "priority": priority,
            "status": status,
            "start_at": start_at,
            "due_at": due_at,
            "assignee": assignee,
            "parent_ticket": parent_ticket,
            "follow": follow,
            "category": category,
            "lane": lane,
            "done_when": done_when,
            "close_when_met": close_when_met,
            "after": after,
        },
    )


@write_tool(name="update_ticket", agent_name=AGENT_TICKET)
async def update_ticket_tool(
    ticket: Annotated[
        str | None, "Legacy ticket id or exact title; use request for the full UI schema"
    ] = None,
    status: Annotated[str | None, "Move it to this column"] = None,
    priority: Annotated[str | None, "low | medium | high | urgent"] = None,
    title: Annotated[str | None, "A new title (owner only)"] = None,
    description: Annotated[str | None, "A new description (owner only)"] = None,
    start_at: Annotated[str | None, "A new start date, the user's LOCAL time (ISO 8601)"] = None,
    due_at: Annotated[str | None, "A new due date, the user's LOCAL time (ISO 8601)"] = None,
    assignee: Annotated[str | None, "'me', 'lia', or the exact NAME of a connected user"] = None,
    follow: Annotated[StrictBool | None, "Whether to be told about this ticket in the chat"] = None,
    run_now: Annotated[StrictBool | None, "Ask LIA to run it at the next sweep"] = None,
    category: Annotated[
        str | None, "File it under this category: the exact NAME of one of the user's own"
    ] = None,
    clear_category: Annotated[
        StrictBool | None, "Take it out of its category (owner only); never with category"
    ] = None,
    lane: Annotated[
        FeedbackLaneRef | None,
        "Move it to a built-in lane (owner only): 'ideas' or 'bugs'; the administration "
        "then holds it. Never with category or clear_category, which take it out of one",
    ] = None,
    done_when: Annotated[
        str | None,
        "Rewrite what must be TRUE for it to be done, one point per line; empty removes it",
    ] = None,
    close_when_met: Annotated[
        StrictBool | None, "Whether a kept contract closes the ticket by itself (owner only)"
    ] = None,
    after: Annotated[
        list[str] | None,
        "The WHOLE list of tickets to finish first, by id or exact title; empty clears it",
    ] = None,
    request: WorkboardUpdateInput | None = None,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, object] | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Prepare mandatory confirmation for a source ticket update, move or run request.

    Args:
        ticket: Which ticket.
        status: A new column.
        priority: A new priority.
        title: A new title.
        description: A new description.
        start_at: A new start date, in the user's local time.
        due_at: A new due date, in the user's local time.
        assignee: Who holds it now.
        follow: Whether to be told about it.
        run_now: Ask LIA to run it at the next sweep.
        category: The name of the user's own category to file it under.
        clear_category: Take it out of its category.
        lane: The built-in lane to move it to, held by the administration.
        done_when: The contract « Terminé quand… », rewritten; empty removes it.
        close_when_met: Whether a kept contract closes the ticket by itself.
        after: The whole list of tickets it comes after; empty clears it.
        request: Full current UI schema; exclusive with legacy fields.
        runtime: LangChain tool runtime (injected).

    Returns:
        A native confirmation; no changes or notifications before approval.
    """
    return await propose_workboard_update(
        ticket,
        runtime,
        request,
        {
            "status": status,
            "priority": priority,
            "title": title,
            "description": description,
            "start_at": start_at,
            "due_at": due_at,
            "assignee": assignee,
            "follow": follow,
            "run_now": run_now,
            "category": category,
            "clear_category": clear_category,
            "lane": lane,
            "done_when": done_when,
            "close_when_met": close_when_met,
            "after": after,
        },
    )


@write_tool(name="comment_ticket", agent_name=AGENT_TICKET)
async def comment_ticket_tool(
    ticket: Annotated[str, "The ticket: its id, or its exact title"],
    body: Annotated[
        str,
        Field(
            description="The literal comment, in the user's own language",
            min_length=1,
            max_length=settings.workboard_comment_max_chars,
        ),
    ],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, object] | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Prepare mandatory confirmation for a literal comment and any pending-answer consequence.

    Args:
        ticket: Which ticket.
        body: What to write.
        runtime: LangChain tool runtime (injected).

    Returns:
        A native confirmation; nothing is posted or approved here.
    """
    return await propose_workboard_comment(ticket, body, runtime)


@read_tool(name="list_tickets", agent_name=AGENT_TICKET, context_domain=CONTEXT_DOMAIN_TICKETS)
async def list_tickets_tool(
    status: Annotated[str | None, "Only this ONE column"] = None,
    open_only: Annotated[bool | None, "Only tickets still open: every column but done"] = None,
    assignee: Annotated[str | None, "'me' | 'lia' | 'peer' | 'all' (default)"] = None,
    priority: Annotated[str | None, "Only this priority"] = None,
    overdue: Annotated[bool | None, "Only tickets past their due date and still open"] = None,
    query: Annotated[
        str | None, "Only tickets mentioning EVERY word of this, in the title or the description"
    ] = None,
    category: Annotated[str | None, "Only tickets filed under the category of this NAME"] = None,
    uncategorized: Annotated[bool | None, "Only tickets filed under no category"] = None,
    lane: Annotated[
        FeedbackLaneRef | None, "Only tickets filed in this built-in lane: 'ideas' or 'bugs'"
    ] = None,
    limit: Annotated[int | None, "How many to return (the EXACT total comes too)"] = None,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """List what is on the board, with the EXACT total beside the page.

    The total is an aggregate over the same filter, never the length of the
    page (ADR-185): a count shown to somebody is exact or it does not exist.

    Args:
        status: Narrow to one column.
        open_only: Narrow to the columns still open.
        assignee: Narrow to one side.
        priority: Narrow to one priority.
        overdue: Only what is late.
        query: Words a ticket must all mention, in its title or its description.
        category: Narrow to the lanes of this name on the user's board.
        uncategorized: Narrow to what is filed under nothing; with ``category``
            the two widen each other, as on the board.
        lane: Narrow to a built-in lane; it widens the two above the same way.
        limit: Page size.
        runtime: LangChain tool runtime (injected).

    Returns:
        The page, the exact total and the per-column counts.
    """
    validated = validate_runtime_config(runtime, "list_tickets_tool")
    if isinstance(validated, UnifiedToolOutput):
        return validated
    if lane is not None and lane not in _LANES:
        return _unknown_lane(lane)
    user_id = UUID(str(validated.user_id))
    page = max(1, min(int(limit or 20), 100))

    async with get_db_context() as db:
        actor = await _actor(db, user_id)
        if isinstance(actor, UnifiedToolOutput):
            return actor
        try:
            service = WorkboardService(db)
            # A name not on the board is REFUSED, before anything is read: an
            # empty page would say « no ticket in it », which is another fact.
            lanes = await service.categories.visible_named(user_id, category) if category else None
            filters = _asked_filters(
                status=status,
                open_only=open_only,
                assignee=assignee,
                priority=priority,
                overdue=overdue,
                query=query,
                categories=lanes,
                uncategorized=uncategorized,
                lane=lane,
            )
            rows, total, counts = await service.board(actor, filters, limit=page, offset=0)
            if await service.repo.count_visible([row.id for row in rows], user_id) != len(rows):
                raise_not_found_or_unauthorized("workboard", user_id)
            names = await service.categories.names_for(user_id, rows)
        except (ValidationError, ResourceNotFoundError) as refused:
            return _refusal(refused)
        # How many OPEN tickets each one comes after: exact, read for the page.
        waits = await open_predecessor_counts(db, [row.id for row in rows])
        # Whose ticket each is, for an administrator reading a built-in lane.
        authors = await lane_authors(db, user_id, rows)
        checked = await _actor(db, user_id)
        if isinstance(checked, UnifiedToolOutput):
            return checked

    tickets, items = _listed_page(rows, names, waits, authors)
    return UnifiedToolOutput.data_success(
        message=f"{total} ticket(s) match; showing {len(tickets)}.",
        registry_updates=items,
        structured_data={"tickets": tickets, "total": total, "counts": counts},
    )


@read_tool(name="get_ticket", agent_name=AGENT_TICKET, context_domain=CONTEXT_DOMAIN_TICKETS)
async def get_ticket_tool(
    ticket: Annotated[str, "The ticket: its id, or its exact title"],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Read one ticket in full: steps, thread, last run, contract and order.

    Args:
        ticket: Which ticket.
        runtime: LangChain tool runtime (injected).

    Returns:
        The ticket, its children, its comments, what the last run produced,
        what the last check of its contract found, and the tickets around it.
    """
    validated = validate_runtime_config(runtime, "get_ticket_tool")
    if isinstance(validated, UnifiedToolOutput):
        return validated
    user_id = UUID(str(validated.user_id))

    async with get_db_context() as db:
        actor = await _actor(db, user_id)
        if isinstance(actor, UnifiedToolOutput):
            return actor
        service = WorkboardService(db)
        try:
            row = await service.resolve_reference(user_id, ticket)
            bundle = await service.get(actor, row.id)
            if await service.repo.get_visible(bundle.ticket.id, user_id) is None:
                raise_not_found_or_unauthorized("ticket", bundle.ticket.id)
            names = await service.categories.names_for(user_id, [bundle.ticket, *bundle.children])
        except (ValidationError, ResourceNotFoundError) as refused:
            return _refusal(refused)
        order = _order_view(await read_ticket_links(db, bundle.ticket.id, user_id))
        contract = _contract_view(bundle.ticket)
        terms = {
            "done_when": bundle.ticket.done_when,
            "close_when_met": bundle.ticket.close_when_met,
        }
        summary = _ticket_summary(bundle.ticket, names)
        authors = await lane_authors(db, user_id, [bundle.ticket])
        filed_by = authors.get(bundle.ticket.owner_user_id)
        last_run: dict[str, str | float | None] = {
            "outcome": bundle.ticket.last_run_outcome,
            "at": (bundle.ticket.last_run_at.isoformat() if bundle.ticket.last_run_at else None),
            "error": bundle.ticket.last_run_error,
            "cost_eur": (
                float(bundle.ticket.last_run_cost_eur)
                if bundle.ticket.last_run_cost_eur is not None
                else None
            ),
        }
        payload: dict[str, Any] = {
            "ticket": {
                **summary,
                "description": bundle.ticket.description,
                **terms,
                "filed_by": filed_by,
            },
            "children": [_ticket_summary(child, names) for child in bundle.children],
            "comments": [
                {"author": comment.author_kind, "body": comment.body} for comment in bundle.comments
            ],
            "last_run": last_run,
            "contract": contract,
            "order": order,
        }
        checked = await _actor(db, user_id)
        if isinstance(checked, UnifiedToolOutput):
            return checked

    # The ticket read becomes the CURRENT one (« that one ») and the list from
    # the last listing is left alone: a read is not a listing, and « the second
    # one » must keep pointing at the board the person was shown.
    output = UnifiedToolOutput.data_success(
        message=f"{payload['ticket']['title']} — {payload['ticket']['status']}.",
        registry_updates=ticket_registry_items(
            [summary],
            tool_name="get_ticket_tool",
            display_by_id={
                str(bundle.ticket.id): {
                    "description": payload["ticket"]["description"],
                    **terms,
                    "filed_by": filed_by,
                    "contract": contract,
                    "order": order,
                    "children": payload["children"],
                    "comments": payload["comments"],
                    "last_run": {
                        **last_run,
                        "tokens_in": getattr(bundle.ticket, "last_run_tokens_in", None),
                        "tokens_out": getattr(bundle.ticket, "last_run_tokens_out", None),
                    },
                }
            },
        ),
        structured_data=payload,
    )
    output.context_save_mode = ContextSaveMode.CURRENT
    return output


@read_tool(name="list_ticket_categories", agent_name=AGENT_TICKET)
async def list_ticket_categories_tool(
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """List the categories the board is split into, with the EXACT count of each.

    Read-only, and the only thing a tool does with the categories themselves:
    the user creates, renames, reorders and deletes them on the board.

    Every count is an aggregate over the WHOLE visible board (ADR-185), the
    one the board's own lanes show. « Unfiled » is what is filed NOWHERE: a
    ticket of a built-in lane (ideas, bugs) has no category and is not unfiled.

    The result also says WHERE the user administers categories, the page and
    the button named in the turn's language as the person's screen shows them.
    A request to create or rename one lands here, and the model that writes
    the pipeline's answer reads this data, never a tool's description.

    Args:
        runtime: LangChain tool runtime (injected).

    Returns:
        Each category with whether it is the user's own and how many tickets
        it holds, how many tickets are filed under none, how many each
        built-in lane holds, and where the user administers categories.
    """
    validated = validate_runtime_config(runtime, "list_ticket_categories_tool")
    if isinstance(validated, UnifiedToolOutput):
        return validated
    user_id = UUID(str(validated.user_id))

    async with get_db_context() as db:
        actor = await _actor(db, user_id)
        if isinstance(actor, UnifiedToolOutput):
            return actor
        lanes = await WorkboardService(db).categories.lanes(actor, BoardFilters())
        checked = await _actor(db, user_id)
        if isinstance(checked, UnifiedToolOutput):
            return checked

    categories = [
        {
            "name": lane.name,
            # Only the user's OWN categories can take one of their tickets;
            # another person's is the lane of a ticket the user holds for them.
            "mine": lane.owner_user_id == user_id,
            "tickets": sum(lane.counts_by_status.values()),
        }
        for lane in lanes
        if lane.category_id is not None
    ]
    data: dict[str, Any] = {
        "categories": categories,
        # The turn's own language: the one the answer is written in, so the two
        # labels it quotes are the ones the person's screen shows.
        "managed_from": categories_managed_from(runtime.context.language),
        # The lane of what is filed nowhere: no category, no built-in lane.
        "unfiled_tickets": sum(
            sum(lane.counts_by_status.values())
            for lane in lanes
            if lane.category_id is None and lane.feedback_lane is None
        ),
        # The two lanes every board has, by the board's own values: on it
        # whatever they hold, so each is said even when it holds nothing.
        "built_in_lanes": [
            {"lane": lane.feedback_lane, "tickets": sum(lane.counts_by_status.values())}
            for lane in lanes
            if lane.feedback_lane is not None
        ],
    }
    return UnifiedToolOutput.data_success(
        message=f"{len(categories)} categor{'y' if len(categories) == 1 else 'ies'} on the board.",
        structured_data=data,
    )


@write_tool(name="delete_ticket", agent_name=AGENT_TICKET)
async def delete_ticket_tool(
    ticket: Annotated[str, "The ticket: its id, or its exact title"],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, object] | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Ask to delete a ticket, with its steps, its comments and its history.

    Nothing is deleted here. The native application draft names the exact
    owned subtree and its counts. Confirmation rechecks that scope, current
    capability and actual persisted removal. Legacy TICKET_DELETE cards are
    refused as stale: their stored content cannot prove this exact scope.

    The rights are checked BEFORE asking: a holder who is not the owner may
    not delete, and a card they could only ever have refused would be a
    question with one answer. An unattended run deletes nothing either — the
    gate refuses a ``draft`` policy when nobody is there to answer (ADR-263,
    amended by ADR-276), and the ticket settles "waiting for you".

    Args:
        ticket: Which ticket.
        runtime: LangChain tool runtime (injected).

    Returns:
        The confirmation draft, or a typed refusal.
    """
    return await propose_workboard_delete(ticket, runtime)


async def execute_ticket_delete_draft(
    draft_content: dict[str, object], user_id: UUID, deps: object
) -> dict[str, object]:
    """Refuse persisted legacy cards; a new native proposal supplies exact consent.

    Legacy content carries only a title and child count, without a frozen
    subtree or command identity. It cannot be upgraded after confirmation
    without asking the person to approve the newly observed scope. Retain the
    registered reader so checkpoint resumes receive a finite refusal rather
    than resolving to a missing executor.
    """
    return {"success": False, "error": "STALE_STATE"}
