"""Native HTTP routers, cookie authentication and real SQL preserve the owner journey."""

from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.domains.focus.attempt_models import FocusExecution
from src.domains.focus.router import router as focus_router
from src.domains.focus.schemas import GrantView, OwnerView, PrivateContent
from src.domains.workboard.models import WorkboardTicket
from src.domains.workboard.router import router as board_router
from src.infrastructure.cache.redis import get_redis_session
from src.infrastructure.cache.session_store import SessionStore
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_native_cookie_journey_reads_ticket_edits_duration_and_erases_both_records(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exercise the real route shapes without replacing authentication or persistence."""
    monkeypatch.setattr(settings, "focus_enabled", True)
    monkeypatch.setattr(settings, "workboard_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    ticket_id = uuid4()
    async with AsyncSession(async_engine) as db:
        db.add(WorkboardTicket(id=ticket_id, owner_user_id=owner, title="Fictional task"))
        await db.commit()
    app = FastAPI()
    app.include_router(focus_router, prefix="/api/v1")
    app.include_router(board_router, prefix="/api/v1")
    store = SessionStore(await get_redis_session())
    session = await store.create_session(str(owner))
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get("/api/v1/focus")).status_code == 401
            client.cookies.set("lia_session", session.session_id)
            board = await client.get("/api/v1/workboard/tickets", params={"limit": 20})
            assert board.status_code == 200
            assert [row["id"] for row in board.json()["tickets"]] == [str(ticket_id)]
            grant_response = await client.post("/api/v1/focus/grants")
            assert grant_response.status_code == 200
            grant = GrantView.model_validate(grant_response.json())
            content = PrivateContent(intention="Write the introduction")
            response = await client.post(
                "/api/v1/focus/intervals",
                json={
                    "command_id": str(uuid4()),
                    "resource_id": str(grant.resource_id),
                    "grant": grant.grant,
                    "ticket_id": str(ticket_id),
                    "content": content.model_dump(),
                },
            )
            assert response.status_code == 200
            path = f"/api/v1/focus/intervals/{grant.resource_id}/commands"
            view_response = await client.get("/api/v1/focus")
            assert view_response.headers["cache-control"] == "private, no-store"
            assert view_response.headers["vary"] == "Cookie"
            view = OwnerView.model_validate(view_response.json())
            assert view.current is not None and view.current.started_at is None
            duration = view.bounds.duration_min
            edit = await client.post(
                path,
                json={
                    "command_id": str(uuid4()),
                    "revision": 1,
                    "action": "edit",
                    "duration_seconds": duration,
                },
            )
            assert edit.status_code == 200
            for action, revision in (("start", 2), ("pause", 3), ("resume", 4), ("finish", 5)):
                result = await client.post(
                    path,
                    json={
                        "command_id": str(uuid4()),
                        "revision": revision,
                        "action": action,
                    },
                )
                assert result.status_code == 200
                if action == "pause":
                    paused = OwnerView.model_validate((await client.get("/api/v1/focus")).json())
                    assert paused.current is not None and paused.current.phase == "paused"
                    assert paused.current.paused_at is not None and paused.current.ended_at is None
                    assert paused.outcomes == []
            content.recap, content.next_step = "Introduction written", "Choose examples"
            saved = await client.post(
                path,
                json={
                    "command_id": str(uuid4()),
                    "revision": 6,
                    "action": "save",
                    "content": content.model_dump(),
                },
            )
            assert saved.status_code == 200
            view = OwnerView.model_validate((await client.get("/api/v1/focus")).json())
            assert view.current is None
            assert view.intervals[0].duration_seconds == duration
            assert view.outcomes[0].content == content
            assert view.outcomes[0].interval_id == grant.resource_id
            assert view.outcomes[0].created_at.tzinfo is not None
            assert view.outcomes[0].session.id == grant.resource_id
            assert view.outcomes[0].session.title == content.intention
            next_grant = GrantView.model_validate(
                (await client.post("/api/v1/focus/grants")).json()
            )
            continuation = await client.post(
                "/api/v1/focus/intervals",
                json={
                    "command_id": str(uuid4()),
                    "resource_id": str(next_grant.resource_id),
                    "grant": next_grant.grant,
                    "resume_from": {
                        "kind": "outcome",
                        "id": str(view.outcomes[0].id),
                        "revision": 1,
                    },
                    "content": PrivateContent(intention=content.next_step).model_dump(),
                },
            )
            assert continuation.status_code == 200
            continued = OwnerView.model_validate((await client.get("/api/v1/focus")).json())
            assert continued.current is not None and continued.current.content is not None
            assert continued.current.session == view.outcomes[0].session
            assert continued.current.content.intention == content.next_step
            assert continued.current.started_at is None
            cancelled = await client.post(
                f"/api/v1/focus/intervals/{next_grant.resource_id}/commands",
                json={"command_id": str(uuid4()), "revision": 1, "action": "discard"},
            )
            assert cancelled.status_code == 200
            monkeypatch.setattr(settings, "focus_enabled", False)
            outcome_id = view.outcomes[0].id
            erased = await client.delete(
                f"/api/v1/focus/outcomes/{outcome_id}", params={"delete_interval": True}
            )
            assert erased.status_code == 204
            empty = OwnerView.model_validate((await client.get("/api/v1/focus")).json())
            assert empty.intervals == [] and empty.outcomes == [] and empty.current is None
            async with AsyncSession(async_engine) as db:
                assert (
                    await db.scalar(
                        select(func.count())
                        .select_from(FocusExecution)
                        .where(FocusExecution.user_id == owner)
                    )
                    == 0
                )
    finally:
        await store.delete_session(session.session_id)
