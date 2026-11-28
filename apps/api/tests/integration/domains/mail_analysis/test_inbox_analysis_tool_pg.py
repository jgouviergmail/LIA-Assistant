"""The assistant reads the inbox analysis on PostgreSQL, the mailbox a double (L10b, 2026-11-25).

« What is urgent in my mail? » is answered from what the panel shows, never from a second
judgement: the tool's rows are the panel's page, in its order and with the categories it shows,
judged at the same reading and counted the same way; the person's own switch decides whether a
turn offers the tool (``switched_on_by``).
"""

from __future__ import annotations

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from src.core.config import settings
from src.domains.agents.tools import mail_analysis_tools
from src.domains.mail_analysis import panel
from src.domains.mail_analysis.availability import switched_on_by
from src.domains.mail_analysis.vocabulary import MailCategory, MailNature, MailPriority
from tests.helpers.runtime_context import make_tool_runtime
from tests.integration.domains.mail_analysis.panel_doubles import (
    install_mailbox,
    reader_of,
    ready,
    sealed_header,
)
from tests.integration.domains.mail_analysis.rows import NOW, analysis_owner, analysis_row

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_the_tool_lists_what_the_panel_shows_in_its_order(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    tomorrow = NOW.date() + timedelta(days=1)
    await analysis_row(async_engine, owner, "pending", header_encrypted=sealed_header("p"))
    await analysis_row(
        async_engine,
        owner,
        "due-tomorrow",
        minutes_ago=60 * 24 * 5,
        **ready(MailNature.ACTION, MailPriority.NORMAL, "contract", deadline_on=tomorrow),
    )
    await analysis_row(
        async_engine, owner, "bill", **ready(MailNature.BILLING, MailPriority.NORMAL, "bill")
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
        "newsletter",
        minutes_ago=9,
        **ready(MailNature.NOISE, MailPriority.NORMAL, "news"),
    )
    install_mailbox(monkeypatch)
    reader, zone = await reader_of(async_engine, owner)
    shown = await panel.read_panel(
        reader, zone, category=None, limit=settings.mail_analysis_tool_max_rows, offset=0
    )

    output = await mail_analysis_tools.get_inbox_analysis_tool.coroutine(
        runtime=make_tool_runtime(
            store=object(), user_id=reader, timezone=str(zone), language="fr"
        ),
    )

    assert output.success, output.message
    data = output.structured_data or {}
    assert [row["message_id"] for row in data["rows"]] == [row.message_id for row in shown.rows]
    assert [row.get("category") for row in data["rows"]] == [
        row.category.value if row.category else None for row in shown.rows
    ]
    by_id = {row["message_id"]: row for row in data["rows"]}
    # Judged at this reading, as the panel judges it: the contract's date came into the window.
    assert by_id["due-tomorrow"]["category"] == MailCategory.URGENT.value
    assert by_id["due-tomorrow"]["subject"] == "contract"
    assert by_id["corrected"]["category_by_person"] is True
    assert by_id["pending"]["analysis"] == "being_analysed"
    assert data["counts"]["total"] == shown.counts.total == 5
    assert data["state"] == "used"


@pytest.mark.asyncio
async def test_a_filter_reads_the_panel_s_own_filter(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    for index in range(3):
        await analysis_row(
            async_engine,
            owner,
            f"bill{index}",
            minutes_ago=index + 1,
            **ready(MailNature.BILLING, MailPriority.NORMAL, f"b{index}"),
        )
    await analysis_row(
        async_engine, owner, "info", **ready(MailNature.INFORMATION, MailPriority.NORMAL, "i")
    )
    install_mailbox(monkeypatch)
    reader, zone = await reader_of(async_engine, owner)

    output = await mail_analysis_tools.get_inbox_analysis_tool.coroutine(
        runtime=make_tool_runtime(
            store=object(), user_id=reader, timezone=str(zone), language="fr"
        ),
        category="billing",
        max_results=2,
    )

    data = output.structured_data or {}
    assert [row["message_id"] for row in data["rows"]] == ["bill0", "bill1"]
    assert (data["matching"], data["listed"], data["counts"]["total"]) == (3, 2, 4)
    assert data["truncated"] is True


@pytest.mark.asyncio
async def test_the_person_s_switch_is_read_from_their_own_row(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    on = await analysis_owner(async_engine, committed_user_ids)
    off = await analysis_owner(async_engine, committed_user_ids, enabled=False)

    assert await switched_on_by(on) is True
    assert await switched_on_by(off) is False
    # Never asked: no row, so off.
    assert await switched_on_by(uuid4()) is False
