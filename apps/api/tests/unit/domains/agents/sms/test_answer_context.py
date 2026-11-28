"""What an answer to a received SMS is written from (spec 2026-11-18, § 5.8, § 5.9).

The assistant's reply tool and the « Suggest a reply » assist read it through ONE function, as
the assistant (the SMS read gate asks the person's consent), so the one writer is handed the
same facts for the same message on both surfaces.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest

from src.core.constants import SMS_WRITER_THREAD_MESSAGES
from src.domains.agents.sms import answer_context
from src.domains.agents.sms.answer_context import AnswerContext, read_answer_context
from src.domains.sms.read_schemas import SmsPage, SmsQuery, SmsView

pytestmark = pytest.mark.unit

OWNER = uuid4()
AT = datetime(2026, 11, 19, 8, 0, tzinfo=UTC)


def _sms(direction: str = "in", minute: int = 0, **fields: Any) -> SmsView:
    return SmsView(
        **{
            "id": uuid4(),
            "direction": direction,
            "sender": "+33612345678",
            "display_name": "Alice",
            "body": "Tu viens ce soir ?",
            "received_at": AT + timedelta(minutes=minute),
            "date_kind": "received",
            "origin": "iphone",
            **fields,
        }
    )


@pytest.fixture
def archive(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The SMS read facade, doubled: what it was asked, and a thread served newest first."""
    answered = _sms(minute=10)
    held: dict[str, Any] = {
        "answered": answered,
        "page": [answered, _sms("out", 5, body="Je pars"), _sms(minute=0, body="Coucou")],
        "calls": [],
    }

    class Facade:
        def __init__(self, db: object) -> None:
            self.db = db

        async def get(self, owner: UUID, message_id: UUID, **how: Any) -> SmsView:
            held["calls"].append(("get", owner, message_id, how))
            return answered

        async def list(self, owner: UUID, query: SmsQuery, **how: Any) -> SmsPage:
            held["calls"].append(("list", owner, query, how))
            return SmsPage(items=held["page"], total=len(held["page"]), as_of=AT, revision=1)

    @asynccontextmanager
    async def session() -> AsyncIterator[object]:
        yield object()

    monkeypatch.setattr(answer_context, "SmsFacade", Facade)
    monkeypatch.setattr(answer_context, "get_db_context", session)
    return held


async def test_the_thread_reaches_the_writer_oldest_first_saying_who_wrote(
    archive: dict[str, Any],
) -> None:
    context = await read_answer_context(OWNER, archive["answered"].id)

    assert context.answered == archive["answered"]
    assert [line.text for line in context.thread] == ["Coucou", "Je pars", "Tu viens ce soir ?"]
    assert [line.mine for line in context.thread] == [False, True, False]
    assert context.thread[0].at < context.thread[-1].at


async def test_it_is_read_as_the_assistant_across_both_directions(
    archive: dict[str, Any],
) -> None:
    message_id = archive["answered"].id

    await read_answer_context(OWNER, message_id)

    (get, owner, asked, how), (listed, list_owner, query, list_how) = archive["calls"]
    assert (get, owner, asked) == ("get", OWNER, message_id)
    assert (listed, list_owner) == ("list", OWNER)
    # The assistant's read: the person's SMS consent is asked by the gate itself (ADR-357).
    assert how == list_how == {"assistant": True, "direction": "conversation"}
    assert query.sender_id == message_id
    assert query.limit == SMS_WRITER_THREAD_MESSAGES


def test_an_answer_addresses_the_sender_as_the_person_sees_them() -> None:
    known = AnswerContext(answered=_sms(sender="+33612345678", display_name="Maman"), thread=())
    raw = AnswerContext(
        answered=_sms(sender="+33698765432", display_name="+33698765432"), thread=()
    )

    assert known.addressee == "Maman"
    assert raw.addressee == "+33698765432"
