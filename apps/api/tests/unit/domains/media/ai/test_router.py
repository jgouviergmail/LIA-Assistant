"""The Media AI routes: both switches on each, the account's limit, the answer and its cost.

What must hold (lot H spec): every route carries the section's switch AND its AI's, so either
off refuses with the capability's code and no model is asked; each route is rate limited per
account; an answer carries what it cost now or says it was kept; the request names its work
whole; the person's own country and favourites are read for the click.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.core.llm_usage import LLMUsage
from src.core.session_dependencies import get_current_active_session_for_stream
from src.domains.feature_switches import guard
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.media.ai import router as router_module
from src.domains.media.ai.door import Answered
from src.domains.media.ai.schemas import (
    SearchAnswer,
    TonightAnswer,
    TranslationAnswer,
    WhyAnswer,
)
from src.domains.media.schemas import GuideState
from tests._routes import served_routes

pytestmark = pytest.mark.unit

USER_ID = uuid.uuid4()
USAGE = LLMUsage(tokens_in=10, tokens_out=5, cost_eur=0.0001)


@asynccontextmanager
async def _a_session() -> AsyncIterator[object]:
    yield object()


@pytest.fixture
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict[str, Any]]]:
    seen: list[tuple[str, dict[str, Any]]] = []

    async def load_preferences(_db: object, user_id: uuid.UUID) -> Any:
        return SimpleNamespace(country="FR", favorite_channels=["arte.fr"])

    async def tonight_for_me(**asked: Any) -> Answered[TonightAnswer]:
        seen.append(("tonight", asked))
        answer = TonightAnswer(country="FR", guide_state=GuideState.READY, cinema_state="empty")
        return Answered(answer, USAGE)

    async def search_in_plain_words(request: Any, **asked: Any) -> Answered[SearchAnswer]:
        seen.append(("search", {"request": request, **asked}))
        return Answered(SearchAnswer(tab="tv"), USAGE)

    async def why_watch(reference: Any, **asked: Any) -> Answered[WhyAnswer]:
        seen.append(("why", {"reference": reference, **asked}))
        return Answered(WhyAnswer(brief="Worth it."), None, held=True)

    async def translate_work(reference: Any, **asked: Any) -> Answered[TranslationAnswer]:
        seen.append(("translate", {"reference": reference, **asked}))
        return Answered(TranslationAnswer(text="Traduit.", source_language="en"), USAGE)

    for name, double in {
        "get_db_context": _a_session,
        "load_preferences": load_preferences,
        "tonight_for_me": tonight_for_me,
        "search_in_plain_words": search_in_plain_words,
        "why_watch": why_watch,
        "translate_work": translate_work,
    }.items():
        monkeypatch.setattr(router_module, name, double)
    return seen


def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(router_module.router)
    app.dependency_overrides[get_current_active_session_for_stream] = lambda: SimpleNamespace(
        id=USER_ID, language="fr"
    )
    app.dependency_overrides[router_module.rate_limit_ai] = lambda: None
    return app


@pytest.fixture
def switches(monkeypatch: pytest.MonkeyPatch) -> set[PlatformCapability]:
    off: set[PlatformCapability] = set()

    async def enabled(capability: PlatformCapability) -> bool:
        return capability not in off

    monkeypatch.setattr(guard, "is_capability_enabled", enabled)
    return off


@pytest.fixture
def client(calls: list[Any], switches: set[PlatformCapability]) -> Iterator[TestClient]:
    with TestClient(_app()) as test_client:
        yield test_client


class TestTheSwitches:
    @pytest.mark.parametrize("off", [PlatformCapability.MEDIA, PlatformCapability.MEDIA_AI])
    @pytest.mark.parametrize(
        ("path", "body"),
        [
            ("/media/ai/tonight", {}),
            ("/media/ai/search", {"text": "un film", "tab": "tv"}),
            ("/media/ai/why", {"film": 550}),
            ("/media/ai/translate", {"film": 550}),
        ],
    )
    def test_either_switch_off_refuses_and_asks_nothing(
        self,
        client: TestClient,
        calls: list[Any],
        switches: set[PlatformCapability],
        off: PlatformCapability,
        path: str,
        body: dict[str, Any],
    ) -> None:
        switches.add(off)

        response = client.post(path, json=body)

        assert response.status_code == 403
        assert response.json()["detail"]["capability"] == off.value
        assert calls == []

    def test_every_route_is_limited_per_account(self) -> None:
        for route in served_routes(router_module.router):
            calls = {dependency.call for dependency in route.dependant.dependencies}
            assert router_module.rate_limit_ai in calls, route.path


class TestTheAnswers:
    def test_tonight_reads_the_person_s_country_and_favourites(
        self, client: TestClient, calls: list[Any]
    ) -> None:
        response = client.post("/media/ai/tonight", json={})

        assert response.status_code == 200
        body = response.json()
        assert body["usage"]["tokens_in"] == 10 and body["held"] is False
        [(feature, asked)] = calls
        assert feature == "tonight"
        assert (asked["code"], asked["favorites"], asked["language"]) == ("FR", ["arte.fr"], "fr")

    def test_a_kept_answer_says_so_and_carries_no_usage(self, client: TestClient) -> None:
        response = client.post("/media/ai/why", json={"film": 550})

        assert response.json() == {
            "usage": None,
            "held": True,
            "answer": {"brief": "Worth it."},
        }

    def test_an_asked_country_wins_over_the_person_s(
        self, client: TestClient, calls: list[Any]
    ) -> None:
        client.post("/media/ai/translate", json={"film": 550, "country": "de"})

        assert calls[0][1]["code"] == "DE"

    @pytest.mark.parametrize(
        "body",
        [
            {"text": "", "tab": "tv"},
            {"text": "x" * 201, "tab": "tv"},
            {"text": "un film", "tab": "radio"},
        ],
    )
    def test_a_search_is_bounded(self, client: TestClient, body: dict[str, Any]) -> None:
        assert client.post("/media/ai/search", json=body).status_code == 422

    @pytest.mark.parametrize(
        "body",
        [
            {},
            {"film": 550, "channel": "arte.fr", "start": "2026-11-27T20:10:00+00:00"},
            {"channel": "arte.fr"},
            {"start": "2026-11-27T20:10:00"},
        ],
    )
    def test_a_work_is_named_whole(self, client: TestClient, body: dict[str, Any]) -> None:
        assert client.post("/media/ai/why", json=body).status_code == 422
