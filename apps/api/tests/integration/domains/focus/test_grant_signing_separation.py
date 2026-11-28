"""A real ticket preview must never become a signing oracle for a Focus creation."""

import base64
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.constants import FOCUS_GRANT_SECONDS
from src.domains.focus.attempt_schemas import SourcePreview
from src.domains.focus.coach_router import router as coach_router
from src.domains.focus.grants import CreationGrant
from src.domains.focus.models import FocusInterval
from src.domains.focus.router import router as focus_router
from src.domains.workboard.models import WorkboardTicket
from src.infrastructure.cache.redis import get_redis_session
from src.infrastructure.cache.session_store import SessionStore
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_preview_digest_cannot_authorize_an_unissued_long_lived_grant(
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Cookie, source visibility, HMAC and resource creation all use their native doors."""
    monkeypatch.setattr(settings, "focus_enabled", True)
    monkeypatch.setattr(settings, "workboard_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    now = datetime.now(UTC)
    resource = uuid4()
    payload = CreationGrant(
        owner=owner,
        resource=resource,
        nonce=uuid4(),
        kind="interval",
        issued=now,
        expires=now + timedelta(seconds=FOCUS_GRANT_SECONDS * 10),
    )
    body = base64.urlsafe_b64encode(payload.model_dump_json().encode()).decode()
    # Both fields obey the normal title/description bounds. Base64 permits the
    # two joining newlines, and the preview returns the digest of those words.
    ticket = uuid4()
    async with AsyncSession(async_engine) as db:
        db.add(
            WorkboardTicket(
                id=ticket, owner_user_id=owner, title=body[:100], description=body[100:]
            )
        )
        await db.commit()
    app = FastAPI()
    app.include_router(focus_router, prefix="/api/v1")
    app.include_router(coach_router, prefix="/api/v1")
    store = SessionStore(await get_redis_session())
    session = await store.create_session(str(owner))
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            client.cookies.set("lia_session", session.session_id)
            response = await client.get(f"/api/v1/focus/sources/{ticket}")
            assert response.status_code == 200
            preview = SourcePreview.model_validate(response.json())
            response = await client.post(
                "/api/v1/focus/intervals",
                json={
                    "command_id": str(uuid4()),
                    "resource_id": str(resource),
                    "grant": f"{preview.text}.{preview.digest}",
                    "content": {"intention": "Unissued creation"},
                },
            )
        assert response.status_code == 400
        async with AsyncSession(async_engine) as db:
            assert await db.get(FocusInterval, resource) is None
    finally:
        await store.delete_session(session.session_id)
