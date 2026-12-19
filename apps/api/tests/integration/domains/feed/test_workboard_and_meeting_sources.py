"""The feed's workboard and meetings on real PostgreSQL (ADR-422)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest

from src.domains.feed.sources.meetings import MeetingSource
from src.domains.feed.sources.workboard import WorkboardSource
from src.domains.meetings.models import Meeting, MeetingAudioFormat, MeetingStatus
from src.domains.workboard.constants import TicketEventKind
from src.domains.workboard.models import WorkboardTicket, WorkboardTicketEvent
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.feed.conftest import SessionFactory, context_for

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)


async def _ticket(sessions: SessionFactory, owner: UUID, title: str, **columns: Any) -> UUID:
    async with sessions() as db:
        ticket = WorkboardTicket(
            id=uuid4(),
            owner_user_id=owner,
            title=title,
            status="waiting",
            created_at=NOW - timedelta(days=5),
            status_changed_at=NOW - timedelta(days=5),
            **columns,
        )
        db.add(ticket)
        await db.flush()
        return ticket.id


async def _event(
    sessions: SessionFactory,
    ticket: UUID,
    kind: TicketEventKind,
    at: datetime,
    *,
    actor: str,
    actor_user: UUID | None,
    payload: dict[str, object] | None = None,
) -> UUID:
    async with sessions() as db:
        event = WorkboardTicketEvent(
            ticket_id=ticket,
            actor_kind=actor,
            actor_user_id=actor_user,
            kind=kind.value,
            payload=payload,
            created_at=at,
        )
        db.add(event)
        await db.flush()
        return event.id


async def test_a_ticket_is_a_card_for_the_latest_news_someone_else_made(
    sessions: SessionFactory, async_engine: Any, committed_user_ids: list[UUID]
) -> None:
    me = await commit_owner(async_engine, committed_user_ids)
    peer = await commit_owner(async_engine, committed_user_ids, full_name=" Camille ")
    stranger = await commit_owner(async_engine, committed_user_ids)
    mine = await _ticket(sessions, me, "Préparer le devis")
    held = await _ticket(sessions, peer, "Relire le contrat", assignee_user_id=me)
    foreign = await _ticket(sessions, stranger, "Pas sur mon tableau")
    own_edit = await _ticket(sessions, me, "Seulement moi")
    await _event(
        sessions,
        mine,
        TicketEventKind.STATUS_CHANGED,
        NOW - timedelta(days=2),
        actor="lia",
        actor_user=None,
        payload={"from": "waiting", "to": "doing"},
    )
    latest = await _event(
        sessions,
        mine,
        TicketEventKind.RUN_FINISHED,
        NOW - timedelta(hours=3),
        actor="lia",
        actor_user=None,
        payload={"run_id": "run-1", "outcome": "done", "contract": "met", "closed": True},
    )
    await _event(
        sessions,
        mine,
        TicketEventKind.RUN_STARTED,
        NOW - timedelta(hours=1),
        actor="lia",
        actor_user=None,
    )
    peer_news = await _event(
        sessions,
        held,
        TicketEventKind.STATUS_CHANGED,
        NOW - timedelta(hours=6),
        actor="peer",
        actor_user=peer,
        payload={"from": "doing", "to": "done"},
    )
    await _event(
        sessions,
        foreign,
        TicketEventKind.STATUS_CHANGED,
        NOW - timedelta(hours=2),
        actor="peer",
        actor_user=stranger,
    )
    await _event(
        sessions,
        own_edit,
        TicketEventKind.PRIORITY_CHANGED,
        NOW - timedelta(hours=2),
        actor="user",
        actor_user=me,
    )
    await _event(
        sessions,
        held,
        TicketEventKind.STATUS_CHANGED,
        NOW - timedelta(days=20),
        actor="peer",
        actor_user=peer,
    )

    result = await WorkboardSource().read(await context_for(sessions, me, NOW), None)

    assert [card.item_key for card in result.cards] == [f"{mine}:{latest}", f"{held}:{peer_news}"]
    assert result.total == 2
    assert result.cards[1].facts[0].values == {
        "from": "doing",
        "to": "done",
        "event": "status_changed",
        "actor": "peer",
        "actor_name": "Camille",
    }
    # A run's facts, never its identifier; LIA has no name.
    assert result.cards[0].facts[0].values == {
        "outcome": "done",
        "contract": "met",
        "closed": True,
        "event": "run_finished",
        "actor": "lia",
        "actor_name": None,
    }
    assert result.cards[0].target is not None and result.cards[0].target.params == {"id": str(mine)}


async def test_a_meeting_is_a_card_once_its_minutes_are_ready(
    sessions: SessionFactory, async_engine: Any, committed_user_ids: list[UUID]
) -> None:
    me = await commit_owner(async_engine, committed_user_ids)

    async def meeting(status: MeetingStatus, ended: datetime, title: str) -> UUID:
        async with sessions() as db:
            row = Meeting(
                user_id=me,
                status=status,
                started_at=ended - timedelta(hours=1),
                stopped_at=ended,
                audio_format=MeetingAudioFormat.WEBM_OPUS,
                client_timezone="UTC",
                audio_duration_seconds=3600.0,
                report_current={
                    "title": title,
                    "participants": [],
                    "sections": [
                        {
                            "key": "transcript",
                            "label": "Transcription",
                            "kind": "transcript",
                            "transcript": [{"speaker": "A", "start": 0, "text": "Bonjour."}],
                        },
                        {
                            "key": "summary",
                            "label": "Résumé",
                            "kind": "paragraph",
                            "paragraph": "On **livre** vendredi.",
                        },
                    ],
                },
            )
            db.add(row)
            await db.flush()
            return row.id

    ready = await meeting(MeetingStatus.READY, NOW - timedelta(days=1), "Point d'équipe")
    await meeting(MeetingStatus.PROCESSING, NOW - timedelta(hours=1), "Encore en cours")
    await meeting(MeetingStatus.READY, NOW - timedelta(days=40), "Trop ancienne")

    result = await MeetingSource().read(await context_for(sessions, me, NOW), None)

    assert [card.item_key for card in result.cards] == [str(ready)]
    assert result.cards[0].title == "Point d'équipe"
    assert result.cards[0].facts[0].values["participants"] == 0
    assert result.cards[0].excerpt == "On livre vendredi."
    assert result.total == 1
