"""The learning store's HTTP doors, behind the real session cookie."""

from uuid import UUID, uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine

from src.core.config import settings
from src.domains.language_learning.catalog import CatalogView, QuarterView
from src.domains.language_learning.notebook_schemas import (
    EntryView,
    NotebookPage,
    ReviewOutcome,
    ReviewQueue,
)
from src.domains.language_learning.progress import ProgressView
from src.domains.language_learning.router import router
from src.domains.language_learning.schemas import LearnersView, LearnerView
from src.infrastructure.cache.redis import get_redis_session
from src.infrastructure.cache.session_store import SessionStore
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_catalogue_quarter_and_profile_through_the_cookie(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "language_quarter_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    store = SessionStore(await get_redis_session())
    session = await store.create_session(str(owner))
    base = "/api/v1/language"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get(base + "/catalog")).status_code == 401
            client.cookies.set("lia_session", session.session_id)
            response = await client.get(base + "/catalog")
            assert response.headers["cache-control"] == "private, no-store"
            catalogue = CatalogView.model_validate(response.json())
            assert len(catalogue.venues) == 18 and "zh-CN" in catalogue.languages
            italian = QuarterView.model_validate(
                (await client.get(base + "/quarter", params={"language": "it"})).json()
            )
            bakery = next(venue for venue in italian.venues if venue.id == "bakery")
            assert (bakery.sign, bakery.keeper.name) == ("Panetteria", "Rosa")
            refused = await client.get(base + "/quarter", params={"language": "xx"})
            assert refused.status_code == 422
            saved = await client.put(
                base + "/learners/it", json={"level": "B1", "explanation_language": "fr"}
            )
            profile = LearnerView.model_validate(saved.json())
            assert (profile.level, profile.variant, profile.revision) == ("B1", "it-IT", 1)
            listed = LearnersView.model_validate((await client.get(base + "/learners")).json())
            assert [item.language for item in listed.learners] == ["it"]
            removed = await client.request(
                "DELETE", base + "/learners/it", json={"revision": profile.revision}
            )
            assert removed.status_code == 204
            listed = LearnersView.model_validate((await client.get(base + "/learners")).json())
            assert listed.learners == []
    finally:
        await store.delete_session(session.session_id)


async def test_the_notebook_journey_through_the_cookie(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "language_quarter_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    store = SessionStore(await get_redis_session())
    session = await store.create_session(str(owner))
    base = "/api/v1/language"
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            client.cookies.set("lia_session", session.session_id)
            made = EntryView.model_validate(
                (
                    await client.post(
                        base + "/notebook",
                        json={
                            "language": "es",
                            "kind": "expression",
                            "term": "¿Me pone un café?",
                            "gloss": "Je voudrais un café",
                        },
                    )
                ).json()
            )
            page = NotebookPage.model_validate(
                (
                    await client.get(base + "/notebook", params={"language": "es", "q": "cafe"})
                ).json()
            )
            assert [item.id for item in page.items] == [made.id]
            queue = ReviewQueue.model_validate(
                (await client.get(base + "/review-queue", params={"language": "es"})).json()
            )
            assert [item.id for item in queue.items] == [made.id] and queue.new_total == 1
            command = {"command_id": str(uuid4()), "rating": 3, "mode": "typing"}
            reviewed = await client.post(f"{base}/notebook/{made.id}/reviews", json=command)
            outcome = ReviewOutcome.model_validate(reviewed.json())
            assert outcome.entry.reps == 1 and not outcome.replayed
            progress = ProgressView.model_validate(
                (await client.get(base + "/progress", params={"language": "es"})).json()
            )
            assert progress.notebook.total == 1 and progress.reviews.last_7_days == 1
            erased = await client.post(
                base + "/notebook/bulk-delete",
                json={"items": [{"id": str(made.id), "revision": made.revision}]},
            )
            assert erased.json()["deleted"] == [str(made.id)]
    finally:
        await store.delete_session(session.session_id)
