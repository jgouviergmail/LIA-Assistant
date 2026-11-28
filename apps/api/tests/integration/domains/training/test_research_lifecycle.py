"""Opt-in research binds real SQL authority to public reads, with no fictional speech."""

from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.config import settings
from src.core.exceptions import BaseAPIException
from src.domains.agents.effects.models import AgentTreatment
from src.domains.connectors import instance_search
from src.domains.connectors.clients.searxng_client import SearXNGClient
from src.domains.training.controls import TrainingControls
from src.domains.training.executions import TrainingExecutions
from src.domains.training.research import search_public
from src.domains.training.research_schemas import ResearchResult, SearchIntent
from src.domains.training.run_reads import read_run
from src.domains.training.run_schemas import RunRequest
from src.domains.training.schemas import ControlCommand, CreateAttempt, Preparation
from src.domains.training.service import TrainingService
from tests.helpers.committed_users import commit_owner

pytestmark = pytest.mark.integration


async def test_research_before_and_during_are_once_only_and_never_add_dialogue(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "theatre_enabled", True)
    owner = await commit_owner(async_engine, committed_user_ids)
    async with AsyncSession(async_engine) as db:
        service = TrainingService(db)
        grant = await service.grant(owner)
        identity = grant.resource_id
        await service.create(
            owner,
            CreateAttempt(
                command_id=uuid4(),
                resource_id=identity,
                grant=grant.grant,
                preparation=Preparation(
                    title="Negotiate scope",
                    goal="Agree a realistic delivery",
                    research_before=True,
                    research_during=True,
                ),
            ),
        )
        await db.commit()
        with pytest.raises(BaseAPIException, match="training_research_required"):
            await TrainingControls(db).apply(
                owner, identity, ControlCommand(command_id=uuid4(), revision=1, action="start")
            )
        await db.rollback()
        request = RunRequest(command_id=uuid4(), revision=1, purpose="research_before")
        receipt, producer = await TrainingExecutions(db).reserve(owner, identity, request)
        assert producer is not None
        await db.commit()
        replay, duplicate = await TrainingExecutions(db).reserve(owner, identity, request)
        assert duplicate is None and replay.execution_id == receipt.execution_id
        await db.commit()
        await TrainingExecutions(db).dispatch(producer)
        assert await TrainingExecutions(db).publish_research(
            producer, ResearchResult(status="not_needed", query=None, provider=None)
        )
        # Publishing is not permission to overlap an owner whose finalizers have not joined.
        await db.commit()
        view = await service.read(owner, identity)
        assert not view.evidence and view.research[0].status == "not_needed"
        with pytest.raises(BaseAPIException, match="training_producer_busy"):
            await TrainingControls(db).apply(
                owner,
                identity,
                ControlCommand(command_id=uuid4(), revision=view.revision, action="start"),
            )
        await db.rollback()
        await TrainingExecutions(db).close(
            producer, outcome="answered", usage_state="available", decision_available=False
        )
        await db.commit()
        started = await TrainingControls(db).apply(
            owner,
            identity,
            ControlCommand(command_id=uuid4(), revision=view.revision, action="start"),
        )
        await db.commit()
        draft = "What delivery date is realistic?"
        _, during = await TrainingExecutions(db).reserve(
            owner,
            identity,
            RunRequest(
                command_id=uuid4(), revision=started.revision, purpose="research_during", text=draft
            ),
        )
        assert during is not None
        await db.commit()
        await TrainingExecutions(db).dispatch(during)
        assert await TrainingExecutions(db).publish_research(
            during,
            ResearchResult(
                status="empty", query="project estimation practices", provider="searxng"
            ),
        )
        await TrainingExecutions(db).close(
            during, outcome="answered", usage_state="available", decision_available=False
        )
        await db.commit()
        view = await service.read(owner, identity)
        assert not view.evidence and view.research[-1].draft == draft
        assert view.research[-1].evidence_count == 0
        with pytest.raises(BaseAPIException, match="training_research_required"):
            await TrainingExecutions(db).reserve(
                owner,
                identity,
                RunRequest(
                    command_id=uuid4(),
                    revision=view.revision,
                    purpose="actor",
                    text="A changed draft",
                ),
            )
        await db.rollback()
        _, actor = await TrainingExecutions(db).reserve(
            owner,
            identity,
            RunRequest(command_id=uuid4(), revision=view.revision, purpose="actor", text=draft),
        )
        assert actor is not None
        await TrainingExecutions(db).close(
            actor, outcome="not_sent", usage_state="not_sent", decision_available=False
        )
        await db.commit()
        view = await service.read(owner, identity)
        assert [piece.text for piece in view.evidence] == [draft]
        assert (await read_run(db, owner, during.id)).outcome == "answered"


@pytest.mark.parametrize("status", [200, 503])
async def test_public_lookup_uses_native_transport_and_files_success_or_failure(
    status: int,
    async_engine: AsyncEngine,
    committed_user_ids: list[UUID],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "searxng_url", "http://inert-search.invalid")
    owner = await commit_owner(async_engine, committed_user_ids)
    run_id = "training_" + uuid4().hex
    sent: list[httpx.Request] = []

    async def respond(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        assert request.url.params["q"] == "project estimation practices"
        assert request.url.params["safesearch"] == "0"
        async with async_engine.connect() as connection:
            # The public request is outside the preparation's transaction.
            assert (
                await connection.scalar(
                    text(
                        "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid() AND state = 'idle in transaction'"
                    )
                )
                == 0
            )
        return httpx.Response(
            status,
            json={
                "results": [
                    {
                        "title": "<b>Planning</b>",
                        "url": "https://example.org/planning",
                        "content": "Current planning guidance.",
                    }
                ]
            },
        )

    native = SearXNGClient(user_id=owner)
    native._http = httpx.AsyncClient(transport=httpx.MockTransport(respond))
    monkeypatch.setattr(instance_search, "SearXNGClient", lambda **kwargs: native)
    result = await search_public(
        SearchIntent(query="project estimation practices"),
        owner=owner,
        language="en",
        run_id=run_id,
    )
    assert len(sent) == 1 and native._http is None
    assert result.status == ("used" if status == 200 else "unavailable")
    if status == 200:
        assert result.sources[0].title == "Planning"
        assert str(result.sources[0].url) == "https://example.org/planning"
    async with AsyncSession(async_engine) as db:
        treatments = (
            await db.scalars(select(AgentTreatment).where(AgentTreatment.user_id == owner))
        ).all()
        assert len(treatments) == 1
        assert treatments[0].tool_name == "training:searxng"
        assert treatments[0].outcome.value == ("ok" if status == 200 else "failed")
