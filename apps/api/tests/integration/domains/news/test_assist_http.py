"""The HTTP surface separates paid commands from passive retained results and history."""

from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from src.core.config import settings
from src.domains.news.translation.schemas import NewsReadContext, TranslationPart
from src.domains.news.translation.service import ensure_translation
from tests.integration.domains.news.test_api import news_http
from tests.integration.domains.news.test_original_publication import commit_original
from tests.integration.domains.news.test_translation_jobs import translation_tariff

pytestmark = pytest.mark.integration
__all__ = ["news_http", "translation_tariff"]


async def test_manual_assist_has_passive_history_and_remains_readable_when_ai_is_off(
    news_http: tuple[httpx.AsyncClient, UUID],
    async_engine: AsyncEngine,
    translation_tariff: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, owner = news_http
    monkeypatch.setattr(settings, "news_ai_enabled", True)
    ref, _, _ = await commit_original(async_engine, owner)
    await ensure_translation(
        NewsReadContext(owner, "fr"), ref, part=TranslationPart.BODY, command_id=uuid4()
    )
    body = {
        "command_id": str(uuid4()),
        "action": "summarize",
        "refs": [ref.model_dump(mode="json")],
    }
    admitted = await client.post("/news/assists", json=body)
    assert admitted.status_code == 202
    identity = admitted.json()["job"]["job_id"]
    history = await client.post("/news/assists/history", json={"refs": body["refs"]})
    assert history.status_code == 200 and history.json()["total"] == 1
    assert history.json()["items"][0]["job_id"] == identity
    monkeypatch.setattr(settings, "news_ai_enabled", False)
    assert (await client.get(f"/news/assists/{identity}")).status_code == 200
    assert (
        await client.post("/news/assists", json={**body, "command_id": str(uuid4())})
    ).status_code == 403
    assert (await client.get("/news/assists/feed")).status_code == 200
