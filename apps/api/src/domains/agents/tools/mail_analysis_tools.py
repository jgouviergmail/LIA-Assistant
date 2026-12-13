"""Inbox analysis tool — what the person's inbox analysis shows, read for the assistant (L10b).

« What is urgent in my mail? », « what do my e-mails ask me to do? », « which bills came in? »
— where the person's inbox analysis runs (« Tools › Mail », 2026-11-24), every mail of the inbox
it covers is already sorted into one category, judged at each reading. The tool reads THAT,
through the panel's own reading (``mail_analysis.panel.read_panel``): the same rows in the same
order, with the same categories and counts — never a second judgement of the same mails, and no
model call.

What the model reads (ADR-286, ADR-185, ADR-292):

- one page of rows, the most pressing first, their times on the person's wall. The mail's words
  — who wrote, the subject, what it says — travel in the data block alone, which carries no
  registry item and is therefore wrapped as external content (the trust module fails closed),
  never in the message: the message states facts (counts, the cut) in technical English;
- every count exact beside a shortened list, the cut said (``truncated``);
- why there is nothing: ``disabled`` (the person's switch is off), ``not_read_yet`` (no read of
  the mailbox succeeded yet), ``empty``. A mailbox it cannot open is the connectors' typed
  failure; an instance that stopped offering the analysis, a configuration refusal.

Read-only, no HITL, no OAuth scope of its own: the mailbox is read through the panel's door,
which asks the reply state of the page's mails (ADR-379) and holds no session meanwhile
(ADR-304). The logs carry counts only (ADR-317).
"""

from __future__ import annotations

from datetime import date, datetime, time, tzinfo
from typing import Annotated, Any
from uuid import UUID

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg

from src.core.config import settings
from src.core.i18n import resolve_language
from src.core.i18n_api_messages import APIMessages
from src.core.time_utils import resolve_user_timezone
from src.domains.agents.constants import AGENT_EMAIL
from src.domains.agents.context.runtime_context import LiaRuntimeContext, tool_runtime_context
from src.domains.agents.emails.inbox_analysis_manifest import (
    INBOX_ANALYSIS_CATEGORY_DESCRIPTION,
    INBOX_ANALYSIS_MAX_RESULTS_DESCRIPTION,
    InboxAnalysisCategory,
)
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.decorators import read_tool
from src.domains.agents.tools.lookup_parameters import bounded_count
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.connectors.models import CATEGORY_DISPLAY_NAMES
from src.domains.mail_analysis.panel import read_panel
from src.domains.mail_analysis.schemas import (
    MailAnalysisCounts,
    MailAnalysisPanel,
    MailAnalysisRowOut,
    MailBillOut,
    MailItemOut,
)
from src.domains.mail_analysis.vocabulary import MailAnalysisStatus, MailCategory

logger = structlog.get_logger(__name__)

#: Why a row has no category yet, as the counts say it (``MailAnalysisCounts``).
_WITHOUT_CATEGORY = {
    MailAnalysisStatus.PENDING: "being_analysed",
    MailAnalysisStatus.SORTED: "being_analysed",
    MailAnalysisStatus.FAILED: "failed",
    MailAnalysisStatus.READY: "nothing_to_judge",
}


def _local(moment: datetime, zone: tzinfo) -> str:
    return moment.astimezone(zone).isoformat(timespec="minutes")


def _day(day: date | None) -> str | None:
    return day.isoformat() if day is not None else None


def _hour(at: time | None) -> str | None:
    return at.isoformat(timespec="minutes") if at is not None else None


def _says_something(value: object) -> bool:
    if value is None or value is False:
        return False
    return not isinstance(value, str | list | dict) or bool(value)


def _kept(values: dict[str, Any]) -> dict[str, Any]:
    """The fields that say something: an empty one costs tokens and says nothing."""
    return {key: value for key, value in values.items() if _says_something(value)}


def _moment(at: datetime | None, on: date | None, zone: tzinfo) -> tuple[str | None, str | None]:
    """An instant on the person's wall, or else a whole day: never both, never one as the other."""
    return (_local(at, zone), None) if at is not None else (None, _day(on))


def _appointment(row: MailAnalysisRowOut, zone: tzinfo) -> dict[str, Any] | None:
    """The appointment the mail sets or moves, when it states one.

    A said time is an instant (``start``, ``moved_from``); a day alone is a whole day
    (``day``, ``moved_from_day``), so a day is never read as its midnight.
    """
    start, day = _moment(row.event_start, row.event_on, zone)
    was, was_day = _moment(row.event_was_at, row.event_was_on, zone)
    said = _kept({"start": start, "day": day, "moved_from": was, "moved_from_day": was_day})
    return said or None


def _item(item: MailItemOut) -> dict[str, Any]:
    return _kept(
        {
            "kind": item.kind.value,
            "title": item.title,
            "day": _day(item.day),
            "at": _hour(item.at),
            "place": item.place,
            "person": item.person,
        }
    )


def _bill(bill: MailBillOut | None) -> dict[str, Any] | None:
    if bill is None:
        return None
    return _kept(
        {
            "merchant": bill.merchant,
            "subject": bill.subject,
            "direction": bill.direction.value if bill.direction else None,
            "amount": bill.amount,
            "currency": bill.currency,
            "recurrence": bill.recurrence.value if bill.recurrence else None,
            "payment": bill.payment.value if bill.payment else None,
        }
    )


def _row(row: MailAnalysisRowOut, zone: tzinfo) -> dict[str, Any]:
    """One mail as the model reads it: what the panel's row says, on the person's wall."""
    return _kept(
        {
            "message_id": row.message_id,
            "thread_id": row.thread_id,
            "received": _local(row.received_at, zone),
            "sender": row.sender_name,
            "sender_address": row.sender_address,
            "sender_known_as": row.sender_contact_name,
            "subject": row.subject,
            "category": row.category.value if row.category else None,
            "category_by_person": row.corrected,
            "analysis": None if row.category else _WITHOUT_CATEGORY.get(row.status),
            "summary": row.summary,
            "deadline": _day(row.deadline_on),
            "appointment": _appointment(row, zone),
            "needs": [need.value for need in row.needs],
            "items": [_item(item) for item in row.items],
            "bill": _bill(row.bill),
            "answered": _local(row.answered_at, zone) if row.answered_at else None,
            # The person's own label the analysis proposes filing it under (2026-12-12).
            "proposed_label": row.label.name if row.label is not None else None,
        }
    )


def _counts(counts: MailAnalysisCounts) -> dict[str, int]:
    """Every visible mail counted once, where it is shown: the parts add up to the total."""
    return {
        **{category.value: counts.by_category.get(category, 0) for category in MailCategory},
        "being_analysed": counts.pending,
        "failed": counts.failed,
        "nothing_to_judge": counts.unjudged,
        "total": counts.total,
    }


def _shown(panel: MailAnalysisPanel, *, listed: int, category: MailCategory | None) -> str:
    """What the reading shows, every figure exact, and what of it is listed."""
    counts = panel.counts
    if not counts.total:
        return "The inbox analysis shows no mail of the open mailbox now."
    shown = ", ".join(f"{n} {c.value}" for c, n in counts.by_category.items() if n)
    text = f"The inbox analysis shows {counts.total} mail(s) of the open mailbox"
    text += f" ({shown})" if shown else ""
    if counts.pending:
        text += f"; {counts.pending} still being analysed"
    if counts.failed:
        text += f"; {counts.failed} whose analysis failed"
    if counts.unjudged:
        text += f"; {counts.unjudged} analysed with nothing to judge"
    text += "."
    if category is not None:
        text += f" {panel.matching} {category.value} mail(s) out of {counts.total}."
    if not listed:
        return text + " None is listed."
    rest = panel.matching - listed
    text += f" {listed} listed, the most pressing first"
    return text + (f"; the {rest} others are counted, not listed." if rest > 0 else ".")


def _summary(panel: MailAnalysisPanel, *, listed: int, category: MailCategory | None) -> str:
    """One technical English paragraph stating every figure, and what was left out."""
    text = _shown(panel, listed=listed, category=category)
    if panel.paused:
        text += " A spending ceiling pauses the analysis: new mails wait to be analysed."
    if panel.stopped:
        text += " The person stopped the analysis: mails not analysed yet wait until it resumes."
    if panel.read.failures:
        text += (
            f" The last {panel.read.failures} read(s) of the mailbox failed "
            f"({panel.read.error_code or 'no code'}): the rows may be out of date."
        )
    return text


def _state(panel: MailAnalysisPanel) -> str:
    """Why the rows hold what they hold (ADR-292): used, empty or not read yet."""
    if panel.counts.total:
        return "used"
    return "empty" if panel.read.synced_at is not None else "not_read_yet"


def _nothing(state: str, message: str, **facts: Any) -> UnifiedToolOutput:
    """An answer with no row, saying why."""
    return UnifiedToolOutput.data_success(
        message=message,
        structured_data={
            "state": state,
            "rows": [],
            "matching": 0,
            "listed": 0,
            "truncated": False,
            "count": 0,
            **facts,
        },
    )


def _not_read_yet(panel: MailAnalysisPanel) -> UnifiedToolOutput:
    """No read of the mailbox succeeded yet: nothing was looked at, which is not « nothing »."""
    failures, code = panel.read.failures, panel.read.error_code
    message = "The inbox analysis is on but has not read the mailbox yet: no mail is sorted."
    if failures:
        message += f" Its last {failures} read(s) failed ({code or 'no code'})."
    return _nothing(
        "not_read_yet", message, last_read=None, read_failures=failures, read_error_code=code
    )


def _answer(
    panel: MailAnalysisPanel, zone: tzinfo, category: MailCategory | None
) -> UnifiedToolOutput:
    """The reading as the model reads it: the rows, every exact figure, the cut."""
    state = _state(panel)
    if state == "not_read_yet":
        return _not_read_yet(panel)
    rows = [_row(row, zone) for row in panel.rows]
    return UnifiedToolOutput.data_success(
        message=_summary(panel, listed=len(rows), category=category),
        structured_data={
            "state": state,
            "timezone": str(zone),
            "category": category.value if category else None,
            "counts": _counts(panel.counts),
            "matching": panel.matching,
            "listed": len(rows),
            "truncated": panel.matching > len(rows),
            "rows": rows,
            "covers_newest": panel.tracked_max,
            "covers_since": _day(panel.since_on),
            "paused": panel.paused,
            "stopped": panel.stopped,
            "last_read": _local(panel.read.synced_at, zone) if panel.read.synced_at else None,
            "read_failures": panel.read.failures,
            "read_error_code": panel.read.error_code,
            "count": len(rows),
        },
    )


def _refusal(panel: MailAnalysisPanel, language: str) -> UnifiedToolOutput | None:
    """Why the reading cannot be told at all: the analysis withdrawn, or no mailbox open."""
    if not panel.available:
        return UnifiedToolOutput.failure(
            message="The inbox analysis is not offered on this instance now.",
            error_code=ToolErrorCode.CONFIGURATION_ERROR.value,
        )
    if panel.mailbox != "connected":
        return UnifiedToolOutput.failure(
            message=APIMessages.category_not_activated(CATEGORY_DISPLAY_NAMES["email"], language),
            error_code=ToolErrorCode.CONNECTOR_NOT_ACTIVATED.value,
        )
    return None


def _category(asked: str | None) -> MailCategory | None | UnifiedToolOutput:
    """The category asked for, or the typed refusal."""
    if asked is None:
        return None
    try:
        return MailCategory(asked)
    except ValueError:
        return UnifiedToolOutput.failure(
            message=(
                "Unknown category: category is "
                f"{', '.join(category.value for category in MailCategory)}."
            ),
            error_code=ToolErrorCode.INVALID_PARAM_VALUE.value,
        )


@read_tool(name="get_inbox_analysis", agent_name=AGENT_EMAIL)
async def get_inbox_analysis_tool(
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg],
    category: Annotated[InboxAnalysisCategory | None, INBOX_ANALYSIS_CATEGORY_DESCRIPTION] = None,
    max_results: Annotated[int | None, INBOX_ANALYSIS_MAX_RESULTS_DESCRIPTION] = None,
) -> UnifiedToolOutput:
    """What the user's inbox analysis shows: their mails sorted by category, most pressing first.

    Every mail of the inbox the analysis covers is shown in ONE category (urgent, action,
    important, information, billing, noise), each with its sender, subject, what it says, its
    deadline or appointment, what it calls for and the money it states; every count is exact,
    even when the list is shortened. It is the analysis' own judgement: answer from it rather
    than judging the mails again. An appointment's ``start`` is an instant, its ``day`` a whole
    day; an amount has a currency only when the mail states one; no ``answered`` is not
    « unanswered ».

    Args:
        runtime: LangChain tool runtime (injected).
        category: Only the mails of this category (every category when omitted).
        max_results: How many mails to list, clamped to the setting.

    Returns:
        UnifiedToolOutput with the rows, the exact counts and why there is nothing when there
        is nothing; a typed refusal when no mailbox is open or the category is unknown.
    """
    config = validate_runtime_config(runtime, "get_inbox_analysis_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    asked = _category(category)
    if isinstance(asked, UnifiedToolOutput):
        return asked
    context = tool_runtime_context(runtime)
    zone = resolve_user_timezone(context)
    owner = UUID(str(config.user_id))
    panel = await read_panel(
        owner,
        zone,
        category=asked,
        limit=bounded_count(max_results, settings.mail_analysis_tool_max_rows),
        offset=0,
    )
    language = resolve_language(context.language if context is not None else None)
    refused = _refusal(panel, language)
    if refused is not None:
        return refused
    if not panel.enabled:
        answer = _nothing(
            "disabled",
            "The inbox analysis is off for this account: it sorts no mail. The person turns it "
            "on in Tools > Mail.",
        )
    else:
        answer = _answer(panel, zone, asked)
    told = answer.structured_data or {}
    logger.info(
        "inbox_analysis_tool_completed",
        user_id=str(owner),
        state=told.get("state"),
        total=panel.counts.total,
        matching=told.get("matching"),
        listed=told.get("listed"),
    )
    return answer


__all__ = ["get_inbox_analysis_tool"]
