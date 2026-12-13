"""The executor (``mail_analysis.executor``) on PostgreSQL, through the production sessions.

The mailbox, the two model calls and the reads around a mail are doubles; every claim, attempt
and record is real SQL. What must hold: a mail due is sorted, briefed when something known bears
on it, and written whole — its words encrypted, its tokens handed to the run's accounting and
committed after it; billing and noise are written from their sort alone, nothing read around
them; a sort that fails is tried again later, then said failed; a brief that fails keeps its
sort, is tried again alone — the sort never paid twice — then shows the sort alone; a ceiling
stops the run where it stands and what it did not finish is given back untouched; a ceiling
already reached claims nothing and a run with nothing due opens no mailbox; a mail gone is
marked left, a mailbox that refuses the account stops the run; two runs at once analyse each
mail once; a cancelled run gives its claims back; and a reply is sorted with what it answers,
its conversation read once for its sort and its brief.
"""

from __future__ import annotations

import asyncio
import itertools
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from langchain_core.callbacks import BaseCallbackHandler
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import MAIL_ANALYSIS_ATTEMPTS_MAX, MAIL_ANALYSIS_RETRY_MINUTES
from src.core.exceptions import (
    ConnectorAPIError,
    ConnectorTokenExpiredError,
    UsageLimitExceededError,
)
from src.domains.connectors.active_client import ActiveClient
from src.domains.connectors.clients.mail_conversation import Conversation
from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis import executor
from src.domains.mail_analysis.brief import BriefedMail
from src.domains.mail_analysis.context import MailContext
from src.domains.mail_analysis.items import MailItem
from src.domains.mail_analysis.models import MailAnalysisItem
from src.domains.mail_analysis.proposals import Proposal
from src.domains.mail_analysis.record import open_record, recorded, seal_record
from src.domains.mail_analysis.sender import MailSender, SenderContext
from src.domains.mail_analysis.sort import SortedMail
from src.domains.mail_analysis.sources import Section
from src.domains.mail_analysis.vocabulary import (
    MailAnalysisStatus,
    MailNature,
    MailNeed,
    MailPriority,
    MailProposal,
)
from src.infrastructure.llm.token_capture import TokenCaptureHandler
from tests.integration.domains.mail_analysis.rows import (
    GMAIL,
    NOW,
    analysis_owner,
    analysis_row,
    stored_row,
)

pytestmark = pytest.mark.integration

#: The run's accounting, as a handler: every model call must be handed THIS one.
TOKENS = TokenCaptureHandler()


def _sorted(nature: MailNature = MailNature.ACTION) -> SortedMail:
    silent = nature in (MailNature.BILLING, MailNature.NOISE)
    return SortedMail(
        nature=nature,
        priority=MailPriority.URGENT,
        summary="Confirme le rendez-vous de jeudi.",
        deadline=date(2026, 11, 26),
        needs=() if silent else (MailNeed.REPLY,),
        items=(),
        event_start=None if silent else datetime(2026, 11, 26, 14, 0),
        event_on=None if silent else date(2026, 11, 26),
        event_was=None,
        bill=None,
        amount_refused=False,
        copy_settled=False,
        pay_settled=False,
        start_refused=False,
    )


BRIEFED = BriefedMail(
    summary="Claire confirme jeudi 14 h ; ton agenda est libre.",
    proposals=(Proposal(MailProposal.REPLY),),
    refused=(),
    refs_repaired=0,
    collides=(),
    fallback=None,
)
KNOWN = MailContext(
    sender=SenderContext("used", MailSender("contact", "Claire Martin")),
    thread=Section("empty"),
    events=Section("empty"),
    tasks=Section("empty"),
    reminders=Section("empty"),
)
NOTHING_KNOWN = replace(KNOWN, sender=SenderContext("empty", MailSender("unknown")))


class _Mailbox:
    """The person's mailbox: each mail read whole, or the failure it was given; with a
    conversation, each mail answers it."""

    def __init__(
        self,
        failing: dict[str, Exception] | None = None,
        conversation: Conversation | None = None,
    ) -> None:
        self.failing = failing or {}
        self.conversation = conversation
        self.conversations_asked = 0

    async def get_message(
        self,
        message_id: str,
        format: str = "full",
        fields: list[str] | None = None,
        use_cache: bool = True,
    ) -> dict[str, Any]:
        if message_id in self.failing:
            raise self.failing[message_id]
        mail = {
            "id": message_id,
            "from": '"Claire Martin" <claire@example.com>',
            "to": "owner@example.test",
            "cc": "",
            "subject": f"Jeudi ({message_id})",
            "body": "Peux-tu confirmer jeudi 14 h ?",
        }
        return {**mail, "threadId": "th-1"} if self.conversation else mail

    async def get_own_address(self) -> str:
        return "owner@example.test"

    async def conversations_of(self, messages: Any, max_messages: int) -> dict[str, Any]:
        self.conversations_asked += 1
        return {"th-1": self.conversation} if self.conversation else {}

    async def download_attachment(self, message_id: str, **kwargs: Any) -> Any:
        raise AssertionError("no document is listed")


Answer = Callable[[str], Any]


@dataclass
class _Doubles:
    """What the doubles were asked, in order."""

    sorts: list[str] = field(default_factory=list)
    briefs: list[str] = field(default_factory=list)
    contexts: list[str] = field(default_factory=list)
    #: The conversation each sort was told, and the one each context read was handed.
    conversations: list[Section[str]] = field(default_factory=list)
    threads: list[Section[str]] = field(default_factory=list)
    handlers: list[BaseCallbackHandler] = field(default_factory=list)
    opened: int = 0
    #: The labels each sort was told, the references each mail wore, and the label reads.
    labels: list[Any] = field(default_factory=list)
    applied: list[frozenset[str]] = field(default_factory=list)
    label_reads: int = 0


def _install(
    monkeypatch: pytest.MonkeyPatch,
    mailbox: _Mailbox,
    *,
    sort: Answer = lambda _id: _sorted(),
    brief: Answer = lambda _id: BRIEFED,
    known: MailContext = KNOWN,
    blocked: bool = False,
    concurrency: int | None = None,
    labels: Any = None,
) -> _Doubles:
    doubles = _Doubles()

    async def sort_mail(mail: Any, context: Any, *, user_id: UUID, tokens: Any) -> SortedMail:
        doubles.sorts.append(mail.message_id)
        doubles.conversations.append(context.conversation)
        doubles.labels.append(context.labels)
        doubles.applied.append(context.applied)
        doubles.handlers.append(tokens)
        await asyncio.sleep(0)  # another run may claim meanwhile
        answer = sort(mail.message_id)
        if isinstance(answer, BaseException):
            raise answer
        return answer  # type: ignore[no-any-return]

    async def brief_mail(
        mail: Any, context: Any, sorted_mail: Any, known_: Any, *, user_id: UUID, tokens: Any
    ) -> BriefedMail:
        doubles.briefs.append(mail.message_id)
        doubles.handlers.append(tokens)
        answer = brief(mail.message_id)
        if isinstance(answer, BaseException):
            raise answer
        return answer  # type: ignore[no-any-return]

    async def read_context(
        reader: Any, mail: Any, sorted_mail: Any, *, thread: Section[str], own_address: str
    ) -> MailContext:
        doubles.contexts.append(str(mail["id"]))
        doubles.threads.append(thread)
        return known

    @asynccontextmanager
    async def opened(_category: str, _user_id: UUID) -> AsyncIterator[ActiveClient]:
        doubles.opened += 1
        yield ActiveClient(
            client=mailbox, connector_type=ConnectorType.GOOGLE_GMAIL, preferred_name=None
        )

    async def read_own_labels(_opened: ActiveClient, _user_id: UUID) -> Any:
        doubles.label_reads += 1
        return labels if labels is not None else executor.NO_LABELS

    monkeypatch.setattr(executor, "sort_mail", sort_mail)
    monkeypatch.setattr(executor, "brief_mail", brief_mail)
    monkeypatch.setattr(executor, "read_own_labels", read_own_labels)
    monkeypatch.setattr(executor, "read_context", read_context)
    monkeypatch.setattr(executor, "open_active_client", opened)
    monkeypatch.setattr(executor, "source_of", lambda _opened: GMAIL)
    monkeypatch.setattr(executor, "spend_blocked", AsyncMock(return_value=blocked))
    if concurrency is not None:
        monkeypatch.setattr(executor, "MAIL_ANALYSIS_ROWS_CONCURRENCY", concurrency)
    return doubles


async def _run(
    owner: UUID, *, at: datetime = NOW, spent: AsyncMock | None = None
) -> executor.Analysed:
    return await executor.analyse_due(
        owner, tokens=TOKENS, spent=spent or AsyncMock(), clock=lambda: at
    )


@pytest.mark.asyncio
async def test_a_grant_revoked_when_the_mailbox_is_opened_stops_the_run_its_mail_still_due(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    _install(monkeypatch, _Mailbox())

    @asynccontextmanager
    async def revoked(_category: str, _user_id: UUID) -> AsyncIterator[ActiveClient]:
        raise ConnectorTokenExpiredError("The refresh token was revoked.", "google_gmail")
        yield  # pragma: no cover - never reached

    monkeypatch.setattr(executor, "open_active_client", revoked)

    outcome = await _run(owner)

    assert (outcome.stopped, outcome.claimed, outcome.sorted) == ("mailbox", 0, 0)
    row = await stored_row(async_engine, row_id)
    assert (row.status, row.claim_token, row.attempts) == (MailAnalysisStatus.PENDING, None, 0)


@pytest.mark.asyncio
async def test_a_mail_due_is_sorted_briefed_and_written_whole(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    doubles = _install(monkeypatch, _Mailbox())
    spent = AsyncMock()

    outcome = await _run(owner, spent=spent)

    row = await stored_row(async_engine, row_id)
    assert (row.status, row.nature, row.priority, row.claim_token, row.attempts) == (
        MailAnalysisStatus.READY,
        MailNature.ACTION,
        MailPriority.URGENT,
        None,
        0,
    )
    assert (row.deadline_on, row.event_on) == (date(2026, 11, 26), date(2026, 11, 26))
    record = open_record(row.analysis_encrypted or "")
    assert record is not None and record.briefed and record.summary == BRIEFED.summary
    assert [proposal.kind for proposal in record.proposals] == [MailProposal.REPLY]
    assert (record.sender, record.sender_name) == ("contact", "Claire Martin")
    # Both calls were handed the run's own accounting; its spend was committed after the mail.
    assert doubles.handlers == [TOKENS, TOKENS] and spent.await_count == 1
    assert (outcome.claimed, outcome.sorted, outcome.briefed, outcome.stopped) == (1, 1, 1, None)
    assert "mail" in outcome.opened and not outcome.unread


@pytest.mark.asyncio
async def test_a_reply_is_sorted_with_what_it_answers_its_conversation_read_once(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Owner, 2026-11-25: « OK for Thursday » is read with the message it answers.
    owner = await analysis_owner(async_engine, committed_user_ids)
    await analysis_row(async_engine, owner, "m1")
    asked = {
        "id": "m0",
        "threadId": "th-1",
        "from": "Camille <owner@example.test>",
        "labelIds": ["SENT"],
        "internalDate": str(int((NOW - timedelta(days=3)).timestamp() * 1000)),
        "snippet": "On fait le point jeudi 10 h à l'agence ?",
    }
    mailbox = _Mailbox(conversation=Conversation(messages=(asked,)))
    doubles = _install(monkeypatch, mailbox)

    await _run(owner)

    told = doubles.conversations[0]
    assert told.status == "used" and len(told.items) == 1
    assert told.items[0].endswith("the reader: On fait le point jeudi 10 h à l'agence ?")
    # One read of the conversation for the sort AND the brief, never a second one.
    assert doubles.threads == [told] and mailbox.conversations_asked == 1


@pytest.mark.asyncio
async def test_a_sort_is_written_once_paid_for_before_anything_is_read_around_it(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    _install(monkeypatch, _Mailbox())
    seen: list[tuple[MailAnalysisStatus, MailNature | None, bool, datetime | None]] = []

    async def reading(
        reader: Any, mail: Any, sorted_mail: Any, *, thread: Section[str], own_address: str
    ) -> MailContext:
        row = await stored_row(async_engine, row_id)
        seen.append((row.status, row.nature, row.claim_token is not None, row.sorted_at))
        return KNOWN

    monkeypatch.setattr(executor, "read_context", reading)
    # A clock that moves on at every reading: the brief is written after the sort.
    ticks = (NOW + timedelta(seconds=second) for second in itertools.count())

    await executor.analyse_due(owner, tokens=TOKENS, spent=AsyncMock(), clock=lambda: next(ticks))

    # Shown sorted, still held by this run, while what is known around it is read.
    ((status, nature, held, sorted_at),) = seen
    assert (status, nature, held) == (MailAnalysisStatus.SORTED, MailNature.ACTION, True)
    assert sorted_at is not None, "the instant the mail was analysed, written with its sort"
    row = await stored_row(async_engine, row_id)
    assert (row.status, row.claim_token) == (MailAnalysisStatus.READY, None)
    # The brief writes the row again; the instant of its analysis stays the sort's.
    assert row.sorted_at == sorted_at and row.updated_at > sorted_at


@pytest.mark.asyncio
async def test_a_defect_after_the_sort_counts_an_attempt_and_never_pays_it_again(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    doubles = _install(monkeypatch, _Mailbox())

    async def broken(*_args: Any, **_kwargs: Any) -> MailContext:
        raise RuntimeError("a defect")

    monkeypatch.setattr(executor, "read_context", broken)
    outcome = await _run(owner)

    row = await stored_row(async_engine, row_id)
    assert outcome.defects == 1
    assert (row.status, row.attempts, row.error_code, row.claim_token) == (
        MailAnalysisStatus.SORTED,
        1,
        "unexpected",
        None,
    )
    assert row.next_attempt_at is not None
    monkeypatch.setattr(executor, "read_context", AsyncMock(return_value=KNOWN))

    await _run(owner, at=row.next_attempt_at)

    assert doubles.sorts == ["m1"], "the sort was paid once"
    assert (await stored_row(async_engine, row_id)).status is MailAnalysisStatus.READY


@pytest.mark.asyncio
@pytest.mark.parametrize("nature", [MailNature.BILLING, MailNature.NOISE])
async def test_billing_and_noise_are_written_from_their_sort_alone(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    nature: MailNature,
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    doubles = _install(monkeypatch, _Mailbox(), sort=lambda _id: _sorted(nature))

    await _run(owner)

    row = await stored_row(async_engine, row_id)
    record = open_record(row.analysis_encrypted or "")
    assert row.status is MailAnalysisStatus.READY and record is not None
    assert (record.briefed, record.sender, record.proposals) == (False, "unknown", [])
    assert doubles.contexts == [] and doubles.briefs == [], "nothing is read around it"


@pytest.mark.asyncio
async def test_a_mail_nothing_known_bears_on_keeps_its_sort_and_proposes_its_needs(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    doubles = _install(monkeypatch, _Mailbox(), known=NOTHING_KNOWN)

    await _run(owner)

    record = open_record((await stored_row(async_engine, row_id)).analysis_encrypted or "")
    assert record is not None and not record.briefed
    assert [proposal.kind for proposal in record.proposals] == [MailProposal.REPLY]
    assert doubles.contexts == ["m1"] and doubles.briefs == []


@pytest.mark.asyncio
async def test_an_appointment_of_a_day_is_written_on_its_day_its_creations_carrying_it(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Measured 2026-11-24: « they invite us on 05/12, remember to buy them flowers » gave no
    # time, lost its appointment, and offered nothing.
    dinner = MailItem(
        kind=MailNeed.EVENT,
        title="Dîner chez Paul Martin",
        day=date(2026, 12, 5),
        at=None,
        place="",
        person="Paul Martin",
    )
    flowers = MailItem(
        kind=MailNeed.TASK,
        title="Acheter des fleurs",
        day=date(2026, 12, 5),
        at=None,
        place="",
        person="",
    )
    invited = replace(
        _sorted(),
        needs=(MailNeed.EVENT, MailNeed.TASK),
        items=(dinner, flowers),
        event_start=None,
        event_on=date(2026, 12, 5),
    )
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    _install(monkeypatch, _Mailbox(), sort=lambda _id: invited, known=NOTHING_KNOWN)

    await _run(owner)

    row = await stored_row(async_engine, row_id)
    assert row.event_on == date(2026, 12, 5)
    record = open_record(row.analysis_encrypted or "")
    assert record is not None
    assert [
        (proposal.kind, proposal.item and proposal.item.item()) for proposal in record.proposals
    ] == [
        (MailProposal.EVENT_CREATE, dinner),
        (MailProposal.TASK_CREATE, flowers),
    ]


@pytest.mark.asyncio
async def test_a_sort_that_fails_is_tried_again_later_then_said_failed(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    doubles = _install(monkeypatch, _Mailbox(), sort=lambda _id: RuntimeError("no answer"))

    at = NOW
    for attempt in range(1, MAIL_ANALYSIS_ATTEMPTS_MAX + 1):
        outcome = await _run(owner, at=at)
        assert await _run(owner, at=at) == executor.Analysed(), "not before its next attempt"
        row = await stored_row(async_engine, row_id)
        assert (row.attempts, row.error_code, row.claim_token) == (attempt, "no_answer", None)
        assert outcome.sort_failed == 1
        if attempt < MAIL_ANALYSIS_ATTEMPTS_MAX:
            delay = timedelta(minutes=MAIL_ANALYSIS_RETRY_MINUTES[attempt - 1])
            assert (row.status, row.next_attempt_at) == (MailAnalysisStatus.PENDING, at + delay)
            assert row.next_attempt_at is not None
            at = row.next_attempt_at
    assert (row.status, row.next_attempt_at) == (MailAnalysisStatus.FAILED, None)
    assert len(doubles.sorts) == MAIL_ANALYSIS_ATTEMPTS_MAX


def _held(nature: MailNature) -> dict[str, Any]:
    """A row a complete re-analysis made due again, the analysis it had still on it."""
    earlier = _sorted(nature)
    return {
        "status": MailAnalysisStatus.PENDING,
        "nature": earlier.nature,
        "priority": earlier.priority,
        "analysis_encrypted": seal_record(recorded(earlier, None, MailSender("unknown"))),
        "sorted_at": NOW - timedelta(days=3),
    }


@pytest.mark.asyncio
async def test_a_reanalysis_replaces_the_analysis_and_dates_its_sort_now(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1", **_held(MailNature.INFORMATION))
    doubles = _install(monkeypatch, _Mailbox())

    await _run(owner)

    row = await stored_row(async_engine, row_id)
    record = open_record(row.analysis_encrypted or "")
    assert doubles.sorts == ["m1"], "sorted again, never read back from the old analysis"
    assert (row.status, row.nature) == (MailAnalysisStatus.READY, MailNature.ACTION)
    assert record is not None and record.briefed
    # The instant of the analysis shown: the new sort's, so today counts it.
    assert row.sorted_at == NOW


@pytest.mark.asyncio
async def test_a_reanalysis_that_cannot_be_done_leaves_the_analysis_there_was(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    held = _held(MailNature.INFORMATION)
    row_id = await analysis_row(
        async_engine, owner, "m1", **held, attempts=MAIL_ANALYSIS_ATTEMPTS_MAX - 1
    )
    _install(monkeypatch, _Mailbox(), sort=lambda _id: RuntimeError("no answer"))

    await _run(owner)

    row = await stored_row(async_engine, row_id)
    assert (row.status, row.error_code, row.attempts) == (
        MailAnalysisStatus.READY,
        "no_answer",
        MAIL_ANALYSIS_ATTEMPTS_MAX,
    )
    assert (row.nature, row.analysis_encrypted, row.sorted_at) == (
        MailNature.INFORMATION,
        held["analysis_encrypted"],
        held["sorted_at"],
    )


@pytest.mark.asyncio
async def test_a_brief_that_fails_keeps_the_sort_and_is_tried_again_alone(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    doubles = _install(monkeypatch, _Mailbox(), brief=lambda _id: RuntimeError("no answer"))

    at = NOW
    for attempt in range(1, MAIL_ANALYSIS_ATTEMPTS_MAX + 1):
        outcome = await _run(owner, at=at)
        row = await stored_row(async_engine, row_id)
        record = open_record(row.analysis_encrypted or "")
        assert record is not None and record.summary == _sorted().summary, "the sort is kept"
        assert (row.nature, row.attempts, row.error_code) == (
            MailNature.ACTION,
            attempt,
            "no_answer",
        )
        assert outcome.brief_failed == 1
        if attempt < MAIL_ANALYSIS_ATTEMPTS_MAX:
            assert row.status is MailAnalysisStatus.SORTED and row.next_attempt_at is not None
            at = row.next_attempt_at
    assert (row.status, row.next_attempt_at) == (MailAnalysisStatus.READY, None)
    # The sort was paid once; only the brief was asked again.
    assert doubles.sorts == ["m1"] and len(doubles.briefs) == MAIL_ANALYSIS_ATTEMPTS_MAX


@pytest.mark.asyncio
async def test_a_ceiling_on_a_sort_stops_the_run_and_gives_the_rest_back_untouched(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    first = await analysis_row(async_engine, owner, "m1", minutes_ago=1)
    second = await analysis_row(async_engine, owner, "m2", minutes_ago=2)
    third = await analysis_row(async_engine, owner, "m3", minutes_ago=3)
    answers = {"m1": _sorted(), "m2": UsageLimitExceededError("tokens")}
    doubles = _install(monkeypatch, _Mailbox(), sort=answers.__getitem__, concurrency=1)

    outcome = await _run(owner)

    assert outcome.stopped == "ceiling" and doubles.sorts == ["m1", "m2"]
    assert (await stored_row(async_engine, first)).status is MailAnalysisStatus.READY
    for row_id in (second, third):
        row = await stored_row(async_engine, row_id)
        assert (row.status, row.attempts, row.claim_token, row.error_code) == (
            MailAnalysisStatus.PENDING,
            0,
            None,
            None,
        ), "given back untouched, still due"


@pytest.mark.asyncio
async def test_a_ceiling_on_a_brief_keeps_the_sort_paid_for(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    first = await analysis_row(async_engine, owner, "m1", minutes_ago=1)
    second = await analysis_row(async_engine, owner, "m2", minutes_ago=2)
    _install(
        monkeypatch,
        _Mailbox(),
        brief=lambda _id: UsageLimitExceededError("tokens"),
        concurrency=1,
    )

    outcome = await _run(owner)

    row = await stored_row(async_engine, first)
    assert outcome.stopped == "ceiling"
    assert (row.status, row.attempts, row.next_attempt_at) == (MailAnalysisStatus.SORTED, 0, None)
    assert (await stored_row(async_engine, second)).claim_token is None


@pytest.mark.asyncio
async def test_a_ceiling_already_reached_claims_nothing_and_nothing_due_opens_nothing(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    idle = await analysis_owner(async_engine, committed_user_ids)
    gone = await analysis_row(async_engine, idle, "old", left_at=NOW - timedelta(days=30))
    blocked = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, blocked, "m1")
    doubles = _install(monkeypatch, _Mailbox(), blocked=True)

    assert (await _run(idle)).purged == 1, "a row left past the grace period is purged"
    async with AsyncSession(async_engine) as db:
        assert await db.get(MailAnalysisItem, gone) is None
    outcome = await _run(blocked)

    assert outcome.stopped == "ceiling" and doubles.opened == 0 and doubles.sorts == []
    assert (await stored_row(async_engine, row_id)).claim_token is None


@pytest.mark.asyncio
async def test_a_mail_gone_is_marked_left_and_a_refusing_mailbox_stops_the_run(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    gone = await analysis_row(async_engine, owner, "gone", minutes_ago=1)
    refused = await analysis_row(async_engine, owner, "refused", minutes_ago=2)
    waiting = await analysis_row(async_engine, owner, "waiting", minutes_ago=3)
    mailbox = _Mailbox(
        {
            "gone": ConnectorAPIError("google_gmail", 404, "not found"),
            "refused": ConnectorAPIError("google_gmail", 401, "unauthorized"),
        }
    )
    doubles = _install(monkeypatch, mailbox, concurrency=1)

    outcome = await _run(owner)

    assert (outcome.gone, outcome.stopped, doubles.sorts) == (1, "mailbox", [])
    row = await stored_row(async_engine, gone)
    assert (row.left_at, row.claim_token) == (NOW, None)
    for row_id in (refused, waiting):
        row = await stored_row(async_engine, row_id)
        assert (row.attempts, row.claim_token, row.left_at) == (0, None, None)


@pytest.mark.asyncio
async def test_a_mail_that_cannot_be_read_counts_an_attempt(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    mailbox = _Mailbox({"m1": ConnectorAPIError("google_gmail", 503, "unavailable")})
    _install(monkeypatch, mailbox)

    outcome = await _run(owner)

    row = await stored_row(async_engine, row_id)
    assert (row.attempts, row.error_code, row.status) == (
        1,
        "provider_unavailable",
        MailAnalysisStatus.PENDING,
    )
    assert (outcome.read_failed, outcome.unread) == (1, frozenset({"mail"}))


@pytest.mark.asyncio
async def test_two_runs_at_once_analyse_each_mail_once(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    ids = [
        await analysis_row(async_engine, owner, f"m{index}", minutes_ago=index + 1)
        for index in range(6)
    ]
    doubles = _install(monkeypatch, _Mailbox())

    first, second = await asyncio.gather(_run(owner), _run(owner))

    assert sorted(doubles.sorts) == [f"m{index}" for index in range(6)], "each mail once"
    assert first.claimed + second.claimed == 6
    for row_id in ids:
        assert (await stored_row(async_engine, row_id)).status is MailAnalysisStatus.READY


@pytest.mark.asyncio
async def test_a_cancelled_run_gives_its_claims_back(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    asked, never = asyncio.Event(), asyncio.Event()
    _install(monkeypatch, _Mailbox())

    async def waiting_sort(mail: Any, context: Any, *, user_id: UUID, tokens: Any) -> SortedMail:
        asked.set()
        await never.wait()
        raise AssertionError("never answered")

    monkeypatch.setattr(executor, "sort_mail", waiting_sort)
    run = asyncio.create_task(_run(owner))
    await asyncio.wait_for(asked.wait(), timeout=10)
    run.cancel()

    with pytest.raises(asyncio.CancelledError):
        await run
    row = await stored_row(async_engine, row_id)
    assert (row.status, row.attempts, row.claim_token) == (MailAnalysisStatus.PENDING, 0, None)


@pytest.mark.asyncio
async def test_a_row_due_for_its_brief_reads_back_the_sort_it_holds(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    sealed = seal_record(recorded(_sorted(), None, MailSender("contact", "Claire Martin")))
    row_id = await analysis_row(
        async_engine,
        owner,
        "m1",
        status=MailAnalysisStatus.SORTED,
        nature=MailNature.ACTION,
        priority=MailPriority.URGENT,
        deadline_on=date(2026, 11, 26),
        analysis_encrypted=sealed,
    )
    doubles = _install(monkeypatch, _Mailbox())

    await _run(owner)

    record = open_record((await stored_row(async_engine, row_id)).analysis_encrypted or "")
    assert record is not None and record.briefed
    assert record.event_start == _sorted().event_start, "the appointment read back"
    assert doubles.sorts == [] and doubles.briefs == ["m1"]
    # A brief alone proposes no label: the person's labels are not read for it.
    assert doubles.label_reads == 0


@pytest.mark.asyncio
async def test_the_label_a_sort_proposes_is_kept_the_labels_read_once_per_run(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """The person's labels are read ONCE for the run's sorts (owner request 2026-12-12)."""
    from src.domains.mail_analysis.labels import ChosenLabel, OwnLabel, OwnLabels

    owner = await analysis_owner(async_engine, committed_user_ids)
    first = await analysis_row(async_engine, owner, "m1")
    second = await analysis_row(async_engine, owner, "m2")
    theirs = OwnLabels(kind="label", entries=(OwnLabel(ref="Label_1", name="Factures"),))
    filed = ChosenLabel(kind="label", ref="Label_1", name="Factures")
    doubles = _install(
        monkeypatch,
        _Mailbox(),
        sort=lambda message: replace(_sorted(), label=filed if message == "m1" else None),
        labels=theirs,
    )

    await _run(owner)

    assert doubles.label_reads == 1
    assert doubles.labels == [theirs, theirs]
    kept = open_record((await stored_row(async_engine, first)).analysis_encrypted or "")
    plain = open_record((await stored_row(async_engine, second)).analysis_encrypted or "")
    assert kept is not None and kept.label is not None
    assert (kept.label.kind, kept.label.ref, kept.label.name) == ("label", "Label_1", "Factures")
    assert plain is not None and plain.label is None


@pytest.mark.asyncio
async def test_the_labels_a_mail_wears_are_told_to_its_sort(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A label the mail already wears is never proposed: its sort knows which it wears."""
    owner = await analysis_owner(async_engine, committed_user_ids)
    await analysis_row(async_engine, owner, "m1")

    class _Labelled(_Mailbox):
        async def get_message(self, message_id: str, **kwargs: Any) -> dict[str, Any]:
            mail = await super().get_message(message_id, **kwargs)
            return {**mail, "labelIds": ["INBOX", "Label_1"]}

    doubles = _install(monkeypatch, _Labelled())

    await _run(owner)

    assert doubles.applied == [frozenset({"INBOX", "Label_1"})]
