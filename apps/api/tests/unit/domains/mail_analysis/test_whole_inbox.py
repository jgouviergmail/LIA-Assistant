"""What analysing the whole inbox would take (``mail_analysis.whole_inbox``), boundaries replaced.

What is proven: the mails counted are the inbox's the rows do not know yet, a cut said, and the
analysed ones a complete re-analysis would sort again; each cost is its count at what a mail cost
lately, and none when nothing was billed to price it on; a
provider failing while it lists the inbox — a stalled listing included — is refused as the Tools
refuse it (a stable code the screen words), never a raw failure.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from src.core.exceptions import BaseAPIException, ConnectorAPIError
from src.domains.connectors.act_refusals import PROVIDER_UNAVAILABLE
from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis import whole_inbox
from src.domains.mail_analysis.inbox import InboxIds, InboxListingStalledError
from src.domains.mail_analysis.source import MailSource
from src.domains.users.models import User
from src.domains.workbench.features import WorkbenchTool

pytestmark = pytest.mark.unit

_SOURCE = MailSource(provider=ConnectorType.GOOGLE_GMAIL, binding="account")


def _person() -> User:
    return User(id=uuid4(), email="person@example.test", timezone="Asia/Tokyo")


def _boundaries(
    monkeypatch: pytest.MonkeyPatch,
    *,
    listed: InboxIds | Exception,
    known: dict[str, bool],
    each: float | None,
    analysed: int = 0,
) -> list[WorkbenchTool]:
    """Replace the mailbox, the rows and the spend history; return the tools opened."""
    opened: list[WorkbenchTool] = []

    @asynccontextmanager
    async def tool_client(tool: WorkbenchTool, _user_id: UUID) -> AsyncIterator[object]:
        opened.append(tool)
        yield SimpleNamespace(client=object())

    async def read_ids(_client: object, _query: str, *, limit: int) -> InboxIds:
        if isinstance(listed, Exception):
            raise listed
        return listed

    class Items:
        def __init__(self, _db: object) -> None:
            pass

        async def known(self, _user_id: UUID, source: MailSource) -> dict[str, bool]:
            assert source == _SOURCE, "the rows of the mailbox listed, no other"
            return known

        async def reanalysable(self, _user_id: UUID) -> int:
            return analysed

    @asynccontextmanager
    async def session() -> AsyncIterator[object]:
        yield object()

    monkeypatch.setattr(whole_inbox, "open_tool_client", tool_client)
    monkeypatch.setattr(whole_inbox, "source_of", lambda _opened: _SOURCE)
    monkeypatch.setattr(whole_inbox, "read_inbox_ids", read_ids)
    monkeypatch.setattr(whole_inbox, "MailAnalysisItemRepository", Items)
    monkeypatch.setattr(whole_inbox, "get_db_context", session)
    monkeypatch.setattr(whole_inbox, "cost_per_mail", AsyncMock(return_value=each))
    return opened


@pytest.mark.asyncio
async def test_the_mails_the_rows_do_not_know_are_counted_and_priced(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    opened = _boundaries(
        monkeypatch,
        listed=InboxIds(ids=("m1", "m2", "m3", "m4"), complete=False),
        # Known whether shown or left: neither is analysed again.
        known={"m2": False, "m4": True},
        each=0.0015,
        analysed=6,
    )

    estimate = await whole_inbox.estimate_whole_inbox(_person())

    assert opened == [WorkbenchTool.MAIL], "the Tools' own mailbox door"
    assert (estimate.mails, estimate.complete, estimate.cost_eur) == (2, False, 0.003)
    # Everything again: the mails not analysed yet and the 6 analysed already, at that price.
    assert (estimate.analysed, estimate.again_cost_eur) == (6, 0.012)


@pytest.mark.asyncio
async def test_nothing_billed_yet_says_no_price_rather_than_an_invented_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _boundaries(monkeypatch, listed=InboxIds(ids=("m1",), complete=True), known={}, each=None)

    estimate = await whole_inbox.estimate_whole_inbox(_person())

    assert (estimate.mails, estimate.complete, estimate.cost_eur) == (1, True, None)
    assert estimate.again_cost_eur is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "failure",
    [
        InboxListingStalledError("a page with nothing"),
        ConnectorAPIError("google_gmail", 503, "down"),
    ],
    ids=["stalled listing", "provider down"],
)
async def test_a_provider_failing_while_it_lists_is_refused_as_the_tools_refuse(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    _boundaries(monkeypatch, listed=failure, known={}, each=0.001)

    with pytest.raises(BaseAPIException) as refused:
        await whole_inbox.estimate_whole_inbox(_person())

    assert isinstance(refused.value.detail, dict)
    assert refused.value.detail["code"] == PROVIDER_UNAVAILABLE
