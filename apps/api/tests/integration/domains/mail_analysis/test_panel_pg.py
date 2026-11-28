"""The panel (``mail_analysis.panel``) on PostgreSQL, the mailbox a double.

What must hold: each row is judged at THIS reading — an action whose date came into the window
is urgent, an « urgent » whose window passed is not —, the person's category wins, the counts
are every visible row's, exact; the order is the most pressing first, mails still being
analysed above; the filter and the page cut the rows, never the counts; only the page's words
are decrypted; a mail answered stays until the end of that day and the page's answers are
asked of the one door and kept; rows removed, set aside, left or of another mailbox are never
shown; with no mailbox open no row is shown; the mails the person's analysis analysed since
their day began, and what it was billed for them, are said.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, timedelta
from uuid import UUID

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from src.core.exceptions import ConnectorTokenExpiredError
from src.domains.connectors.active_client import ClientUnavailable
from src.domains.mail_analysis import panel
from src.domains.mail_analysis.brief import BRIEF_NODE
from src.domains.mail_analysis.preferences_repository import MailAnalysisPreferencesRepository
from src.domains.mail_analysis.sort import SORT_NODE
from src.domains.mail_analysis.vocabulary import (
    MailAnalysisStatus,
    MailCategory,
    MailNature,
    MailPriority,
)
from src.infrastructure.database.session import get_db_context
from tests.integration.domains.mail_analysis.panel_doubles import (
    install_mailbox,
    reader_of,
    ready,
    sealed_header,
)
from tests.integration.domains.mail_analysis.rows import (
    NOW,
    OUTLOOK,
    analysis_owner,
    analysis_row,
    billed,
    stored_row,
)

pytestmark = pytest.mark.integration

TODAY = NOW.date()


@pytest.mark.asyncio
async def test_each_row_is_judged_at_this_reading_counted_whole_the_most_pressing_first(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    tomorrow = TODAY + timedelta(days=1)
    await analysis_row(
        async_engine, owner, "pending", minutes_ago=1, header_encrypted=sealed_header("p")
    )
    await analysis_row(
        async_engine,
        owner,
        "due-tomorrow",
        minutes_ago=60 * 24 * 5,
        **ready(MailNature.ACTION, MailPriority.NORMAL, "due", deadline_on=tomorrow),
    )
    await analysis_row(
        async_engine,
        owner,
        "old-urgent",
        minutes_ago=60 * 24 * 10,
        **ready(MailNature.INFORMATION, MailPriority.URGENT, "old"),
    )
    await analysis_row(
        async_engine,
        owner,
        "bill",
        minutes_ago=5,
        **ready(MailNature.BILLING, MailPriority.NORMAL, "bill"),
    )
    await analysis_row(
        async_engine,
        owner,
        "corrected",
        minutes_ago=6,
        **ready(MailNature.NOISE, MailPriority.NORMAL, "c", person_category=MailCategory.IMPORTANT),
    )
    await analysis_row(
        async_engine,
        owner,
        "answered-today",
        minutes_ago=30,
        **ready(MailNature.INFORMATION, MailPriority.NORMAL, "t", answered_at=NOW),
    )
    await analysis_row(
        async_engine,
        owner,
        "answered-yesterday",
        minutes_ago=60 * 30,
        **ready(
            MailNature.INFORMATION,
            MailPriority.NORMAL,
            "y",
            answered_at=NOW - timedelta(days=1),
        ),
    )
    await analysis_row(
        async_engine,
        owner,
        "dismissed",
        status=MailAnalysisStatus.DISMISSED,
        header_encrypted=None,
    )
    await analysis_row(
        async_engine,
        owner,
        "answered-unanalysed",
        minutes_ago=2,
        status=MailAnalysisStatus.READY,
        answered_at=NOW,
        header_encrypted=sealed_header("u"),
    )
    await analysis_row(
        async_engine, owner, "left", left_at=NOW, header_encrypted=sealed_header("l")
    )
    await analysis_row(
        async_engine, owner, "other", source=OUTLOOK, header_encrypted=sealed_header("o")
    )
    install_mailbox(monkeypatch)

    shown = await panel.read_panel(
        *await reader_of(async_engine, owner), category=None, limit=50, offset=0
    )

    assert [row.message_id for row in shown.rows] == [
        "pending",
        "due-tomorrow",
        "corrected",
        "answered-today",
        "old-urgent",
        "bill",
        "answered-unanalysed",
    ]
    by_id = {row.message_id: row for row in shown.rows}
    # Judged now: the action's date came into the window, the old « urgent » passed it.
    assert (by_id["due-tomorrow"].category, by_id["due-tomorrow"].priority) == (
        MailCategory.URGENT,
        MailPriority.URGENT,
    )
    assert by_id["old-urgent"].category is MailCategory.INFORMATION
    assert (by_id["corrected"].category, by_id["corrected"].corrected) == (
        MailCategory.IMPORTANT,
        True,
    )
    assert by_id["pending"].category is None
    assert (by_id["bill"].subject, by_id["bill"].summary) == ("bill", "About bill.")
    counts = shown.counts
    assert (counts.total, counts.pending, counts.failed, counts.unjudged) == (7, 1, 0, 1)
    # The counts partition every visible row.
    assert sum(counts.by_category.values()) + counts.pending + counts.failed + counts.unjudged == 7
    assert counts.by_category[MailCategory.URGENT] == 1
    assert counts.by_category[MailCategory.INFORMATION] == 2
    assert counts.by_category[MailCategory.NOISE] == 0


@pytest.mark.asyncio
async def test_the_filter_and_the_page_cut_the_rows_never_the_counts(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    for index in range(3):
        await analysis_row(
            async_engine,
            owner,
            f"info{index}",
            minutes_ago=index + 1,
            **ready(MailNature.INFORMATION, MailPriority.NORMAL, f"i{index}"),
        )
    await analysis_row(
        async_engine, owner, "bill", **ready(MailNature.BILLING, MailPriority.NORMAL, "b")
    )
    install_mailbox(monkeypatch)
    reader = await reader_of(async_engine, owner)

    page = await panel.read_panel(*reader, category=MailCategory.INFORMATION, limit=2, offset=1)

    assert [row.message_id for row in page.rows] == ["info1", "info2"]
    assert (page.matching, page.counts.total, page.limit, page.offset) == (3, 4, 2, 1)


@pytest.mark.asyncio
async def test_the_page_s_answers_are_asked_of_the_door_and_kept(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    asked = await analysis_row(
        async_engine,
        owner,
        "m1",
        thread_id="t1",
        **ready(MailNature.ACTION, MailPriority.NORMAL, "a"),
    )
    answer = NOW - timedelta(minutes=10)
    door = install_mailbox(monkeypatch, answered={"m1": answer})

    shown = await panel.read_panel(
        *await reader_of(async_engine, owner), category=None, limit=50, offset=0
    )

    _client, refs = door.await_args.args
    assert refs == [("m1", "t1")]
    assert shown.rows[0].answered_at == answer
    assert (await stored_row(async_engine, asked)).answered_at == answer


@pytest.mark.asyncio
async def test_the_mails_whose_analysis_is_under_way_are_counted(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    info = ready(MailNature.INFORMATION, MailPriority.NORMAL, "i")
    await analysis_row(async_engine, owner, "first", header_encrypted=sealed_header("f"))
    await analysis_row(
        async_engine, owner, "briefing", **{**info, "status": MailAnalysisStatus.SORTED}
    )
    # Analysed again: its category is still shown, its analysis under way all the same.
    await analysis_row(
        async_engine, owner, "again", **{**info, "status": MailAnalysisStatus.PENDING}
    )
    await analysis_row(async_engine, owner, "done", **info)
    await analysis_row(
        async_engine, owner, "gone", left_at=NOW, header_encrypted=sealed_header("g")
    )
    install_mailbox(monkeypatch)

    shown = await panel.read_panel(
        *await reader_of(async_engine, owner), category=None, limit=50, offset=0
    )

    assert shown.under_way == 3
    assert (shown.counts.pending, shown.counts.by_category[MailCategory.INFORMATION]) == (1, 3)
    assert shown.stopped is False

    # Stopped by the person: the same mails wait, said so.
    async with get_db_context() as db:
        await MailAnalysisPreferencesRepository(db).stop(owner, now=NOW)
    waiting = await panel.read_panel(
        *await reader_of(async_engine, owner), category=None, limit=50, offset=0
    )
    assert (waiting.stopped, waiting.under_way) == (True, 3)


@pytest.mark.asyncio
async def test_what_the_analysis_did_and_cost_today_is_said(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    stranger = await analysis_owner(async_engine, committed_user_ids)
    earlier, yesterday = NOW - timedelta(minutes=1), NOW - timedelta(days=1)
    info = ready(MailNature.INFORMATION, MailPriority.NORMAL, "i")
    # Analysed today: shown, being briefed, removed since, of another mailbox of theirs.
    await analysis_row(async_engine, owner, "m1", **info, sorted_at=earlier)
    await analysis_row(
        async_engine, owner, "m2", status=MailAnalysisStatus.SORTED, sorted_at=earlier
    )
    await analysis_row(
        async_engine,
        owner,
        "removed",
        status=MailAnalysisStatus.DISMISSED,
        header_encrypted=None,
        sorted_at=earlier,
    )
    await analysis_row(async_engine, owner, "elsewhere", source=OUTLOOK, sorted_at=earlier)
    # Not today's: analysed yesterday, never analysed, another person's.
    await analysis_row(async_engine, owner, "old", **info, sorted_at=yesterday)
    await analysis_row(async_engine, owner, "pending")
    await analysis_row(async_engine, stranger, "theirs", sorted_at=earlier)
    await billed(async_engine, owner, SORT_NODE, "0.0010", earlier)
    await billed(async_engine, owner, BRIEF_NODE, "0.0025", earlier)
    await billed(async_engine, owner, SORT_NODE, "0.5", yesterday)
    await billed(async_engine, owner, "response", "1.0", earlier)
    await billed(async_engine, stranger, SORT_NODE, "2.0", earlier)
    install_mailbox(monkeypatch)

    shown = await panel.read_panel(
        *await reader_of(async_engine, owner), category=None, limit=50, offset=0
    )

    # The mails analysed since the person's day began, and what the analysis was billed.
    assert shown.today.mails == 4
    assert shown.today.cost_eur == pytest.approx(0.0035)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reason", "said"),
    [(ClientUnavailable.NO_CONNECTOR, "none"), (ClientUnavailable.NO_CREDENTIALS, "unavailable")],
)
async def test_without_an_open_mailbox_no_row_is_shown(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    reason: ClientUnavailable,
    said: str,
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    await analysis_row(
        async_engine,
        owner,
        "m1",
        **ready(MailNature.ACTION, MailPriority.NORMAL, "a"),
        sorted_at=NOW - timedelta(minutes=1),
    )
    install_mailbox(monkeypatch, unavailable=reason)

    shown = await panel.read_panel(
        *await reader_of(async_engine, owner), category=None, limit=50, offset=0
    )

    assert (shown.mailbox, shown.rows, shown.counts.total, shown.enabled) == (said, [], 0, True)
    assert shown.since_on == date(2026, 11, 24)
    # What the analysis did and cost is the person's, whichever mailbox is open.
    assert shown.today.mails == 1


@pytest.mark.asyncio
async def test_a_grant_revoked_when_the_panel_opens_the_mailbox_reads_as_unavailable(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    await analysis_row(
        async_engine, owner, "m1", **ready(MailNature.ACTION, MailPriority.NORMAL, "a")
    )
    install_mailbox(monkeypatch)

    @asynccontextmanager
    async def revoked(_category: str, _user_id: UUID) -> AsyncIterator[object]:
        raise ConnectorTokenExpiredError("The refresh token was revoked.", "google_gmail")
        yield  # pragma: no cover - never reached

    monkeypatch.setattr(panel, "open_active_client", revoked)
    reader = await reader_of(async_engine, owner)

    shown = await panel.read_panel(*reader, category=None, limit=50, offset=0)
    marks = await panel.read_marks(*reader, ["m1"])

    assert (shown.mailbox, shown.rows, shown.enabled) == ("unavailable", [], True)
    assert (marks.covers, marks.items) == (False, [])


@pytest.mark.asyncio
async def test_the_listed_mails_are_marked_with_the_category_the_panel_shows(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Owner, 2026-11-25: in the Tools the analysis is authoritative for the list's sort chip.
    owner = await analysis_owner(async_engine, committed_user_ids)
    await analysis_row(
        async_engine, owner, "urgent", **ready(MailNature.ACTION, MailPriority.URGENT, "u")
    )
    await analysis_row(
        async_engine,
        owner,
        "corrected",
        **ready(MailNature.NOISE, MailPriority.NORMAL, "c", person_category=MailCategory.IMPORTANT),
    )
    await analysis_row(async_engine, owner, "pending", header_encrypted=sealed_header("p"))
    await analysis_row(
        async_engine,
        owner,
        "elsewhere",
        source=OUTLOOK,
        **ready(MailNature.ACTION, MailPriority.URGENT, "e"),
    )
    await analysis_row(
        async_engine,
        owner,
        "removed",
        status=MailAnalysisStatus.DISMISSED,
        header_encrypted=None,
    )
    install_mailbox(monkeypatch)
    reader = await reader_of(async_engine, owner)

    marks = await panel.read_marks(
        *reader, ["urgent", "corrected", "pending", "elsewhere", "removed", "unknown"]
    )

    assert marks.covers is True
    assert {item.message_id: item.category for item in marks.items} == {
        "urgent": MailCategory.URGENT,
        "corrected": MailCategory.IMPORTANT,
        "pending": None,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("why", ["off", "no mailbox"])
async def test_the_analysis_marks_nothing_where_it_does_not_cover_the_list(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
    why: str,
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids, enabled=why != "off")
    await analysis_row(
        async_engine, owner, "urgent", **ready(MailNature.ACTION, MailPriority.URGENT, "u")
    )
    unavailable = ClientUnavailable.NO_CONNECTOR if why == "no mailbox" else None
    install_mailbox(monkeypatch, unavailable=unavailable)

    marks = await panel.read_marks(*await reader_of(async_engine, owner), ["urgent"])

    # The chip then weighs the page as before: no category of the analysis is authoritative.
    assert (marks.covers, marks.items) == (False, [])
