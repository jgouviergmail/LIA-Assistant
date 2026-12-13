"""The revision that makes a News refusal record its verdict (ADR-402 amendment 2026-12-13).

The upgrade adds a projection's attempts, retry instant and rules version, and offers every
existing refusal whose outcome is known again at once; an unknown outcome stays for the person
alone (ADR-221). The downgrade drops the verdicts. Proven on PostgreSQL, the revision's own
statements run against the test connection.
"""

from __future__ import annotations

import importlib.util
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from uuid import UUID, uuid4

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, inspect, text
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_TRANSLATION_POLICY
from src.domains.news.contracts import NewsContentKind, NewsSourceKind
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import NewsJobState, NewsOperation, NewsWorkClass
from src.domains.news.models import NewsArticle, NewsArticleRevision, NewsSource
from src.domains.news.translation.models import NewsTranslation
from src.domains.news.translation.schemas import TranslationPart, TranslationState
from src.domains.users.models import User

pytestmark = pytest.mark.integration

_REVISION = (
    Path(__file__).resolve().parents[2]
    / "alembic/versions/2026_12_13_1410-b81e4c7d2f95_news_translation_refusal_verdict.py"
)
NOW = datetime(2026, 12, 13, 12, tzinfo=UTC)
_VERDICT = ("attempts", "retry_at", "rules_version")


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("migration_b81e4c7d2f95", _REVISION)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def test_the_revision_follows_the_chain() -> None:
    module = _load()

    assert (module.revision, module.down_revision) == ("b81e4c7d2f95", "a3f6c1d9e274")


async def _title(
    db: AsyncSession, owner: UUID, source: UUID, state: TranslationState, job: NewsJobState
) -> UUID:
    article = NewsArticle(
        id=uuid4(), source_id=source, identity_hash=uuid4().hex, first_seen_at=NOW, last_seen_at=NOW
    )
    db.add(article)
    await db.flush()
    revision = NewsArticleRevision(
        id=uuid4(),
        article_id=article.id,
        content_hash=uuid4().hex,
        content_encrypted="sealed",
        content_kind=NewsContentKind.EXCERPT,
        fetched_at=NOW,
    )
    db.add(revision)
    await db.flush()
    work = NewsJob(
        id=uuid4(),
        user_id=owner,
        command_id=uuid4(),
        operation=NewsOperation.TRANSLATE_METADATA,
        operation_key=uuid4().hex,
        work_class=NewsWorkClass.AUTOMATIC,
        state=job,
        due_at=NOW,
    )
    db.add(work)
    await db.flush()
    translation = NewsTranslation(
        id=uuid4(),
        user_id=owner,
        revision_id=revision.id,
        job_id=work.id,
        language="fr",
        part=TranslationPart.METADATA,
        policy=NEWS_TRANSLATION_POLICY,
        state=state,
        view_encrypted="sealed" if state == TranslationState.READY else None,
    )
    db.add(translation)
    await db.flush()
    return translation.id


def _retry_instants(connection: Connection, rows: list[UUID]) -> dict[UUID, bool]:
    found = connection.execute(
        text("SELECT id, retry_at IS NOT NULL FROM news_translations WHERE id = ANY(:rows)"),
        {"rows": rows},
    ).all()
    return {row[0]: bool(row[1]) for row in found}


def _columns(connection: Connection) -> set[str]:
    return {column["name"] for column in inspect(connection).get_columns("news_translations")}


async def test_known_refusals_are_offered_again_and_unknown_ones_wait_for_the_person(
    async_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = User(email=f"reader-{uuid4().hex[:8]}@test.local", hashed_password="x")
    async_session.add(owner)
    await async_session.flush()
    source = NewsSource(
        id=uuid4(), user_id=owner.id, url_encrypted="sealed", kind=NewsSourceKind.RSS
    )
    async_session.add(source)
    await async_session.flush()
    rejected = await _title(
        async_session, owner.id, source.id, TranslationState.REFUSED, NewsJobState.FAILED
    )
    unknown = await _title(
        async_session, owner.id, source.id, TranslationState.REFUSED, NewsJobState.UNCERTAIN
    )
    stale = await _title(
        async_session, owner.id, source.id, TranslationState.STALE, NewsJobState.SUCCEEDED
    )
    ready = await _title(
        async_session, owner.id, source.id, TranslationState.READY, NewsJobState.SUCCEEDED
    )
    rows = [rejected, unknown, stale, ready]
    module = _load()
    seen: dict[str, object] = {}

    def migrate(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        module.downgrade()
        seen["columns before"] = _columns(connection) & set(_VERDICT)
        module.upgrade()
        seen["columns after"] = _columns(connection) & set(_VERDICT)
        seen["offered"] = _retry_instants(connection, rows)
        seen["attempts"] = set(
            connection.execute(
                text("SELECT attempts FROM news_translations WHERE id = ANY(:rows)"), {"rows": rows}
            ).scalars()
        )

    await (await async_session.connection()).run_sync(migrate)

    assert seen["columns before"] == set()
    assert seen["columns after"] == set(_VERDICT)
    assert seen["offered"] == {rejected: True, unknown: False, stale: True, ready: False}
    assert seen["attempts"] == {0}
