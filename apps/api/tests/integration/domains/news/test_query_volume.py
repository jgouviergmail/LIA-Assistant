"""Large unrelated corpora cannot change exact owned counts or turn pages into N+1 reads."""

from collections.abc import Callable
from time import perf_counter
from uuid import uuid4

import pytest
from sqlalchemy import event, text
from sqlalchemy.engine import Connection, ExecutionContext
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import NEWS_TRANSLATION_POLICY
from src.core.security.utils import encrypt_data
from src.domains.news.job_models import NewsJob
from src.domains.news.job_state import NewsJobState, NewsOperation, NewsWorkClass
from src.domains.news.queries import read_news_page
from src.domains.news.read_schemas import NewsQuery
from src.domains.news.sources_service import NewsSourcesService
from tests.integration.domains.news.test_storage import NOW, candidate, person

pytestmark = [pytest.mark.integration, pytest.mark.slow]


async def test_exact_owned_projection_with_one_hundred_thousand_global_articles(
    db_session: AsyncSession, record_property: Callable[[str, object], None]
) -> None:
    owner, stranger = await person(db_session), await person(db_session)
    owned = await NewsSourcesService(db_session).subscribe_source(
        owner.id, candidate(), command_id=uuid4()
    )
    foreign = await NewsSourcesService(db_session).subscribe_source(
        stranger.id, candidate(), command_id=uuid4()
    )
    jobs = [
        NewsJob(
            user_id=user.id,
            command_id=uuid4(),
            operation=NewsOperation.TRANSLATE_METADATA,
            operation_key=uuid4().hex * 2,
            work_class=NewsWorkClass.INTERACTIVE,
            state=NewsJobState.SUCCEEDED,
            plan_encrypted=encrypt_data("{}"),
            due_at=NOW,
        )
        for user in (owner, stranger)
    ]
    db_session.add_all(jobs)
    await db_session.flush()
    await db_session.execute(
        text(
            "CREATE TEMP TABLE news_volume_seed ON COMMIT DROP AS "
            "SELECT n, md5('article:' || n)::uuid AS article_id, md5('revision:' || n)::uuid AS revision_id, "
            "CASE WHEN n <= 5000 THEN CAST(:owned_source AS uuid) ELSE CAST(:foreign_source AS uuid) END AS source_id, "
            "CASE WHEN n <= 5000 THEN CAST(:owner AS uuid) ELSE CAST(:stranger AS uuid) END AS owner_id, "
            "CASE WHEN n <= 5000 THEN CAST(:owned_job AS uuid) ELSE CAST(:foreign_job AS uuid) END AS job_id "
            "FROM generate_series(1, 100000) AS n"
        ),
        {
            "owned_source": owned.source_id,
            "foreign_source": foreign.source_id,
            "owner": owner.id,
            "stranger": stranger.id,
            "owned_job": jobs[0].id,
            "foreign_job": jobs[1].id,
        },
    )
    await db_session.execute(
        text(
            "INSERT INTO news_articles (id,source_id,identity_hash,current_revision_id,first_seen_at,last_seen_at,created_at,updated_at) "
            "SELECT article_id,source_id,md5(n::text),revision_id,:stamp,:stamp,:stamp,:stamp FROM news_volume_seed"
        ),
        {"stamp": NOW},
    )
    await db_session.execute(
        text(
            "INSERT INTO news_article_revisions (id,article_id,content_hash,content_encrypted,source_language,content_kind,fetched_at,created_at,updated_at) "
            "SELECT revision_id,article_id,md5(n::text),:content,'en','excerpt',:stamp,:stamp,:stamp FROM news_volume_seed"
        ),
        {
            "stamp": NOW,
            "content": encrypt_data("Synthetic publisher evidence, never read by this projection."),
        },
    )
    await db_session.execute(
        text(
            "INSERT INTO news_translations (id,user_id,revision_id,job_id,language,part,policy,state,title_text,preview_text,search_text,view_encrypted,created_at,updated_at) "
            "SELECT md5('locale:' || n)::uuid,owner_id,revision_id,job_id,'fr','metadata',:policy,'ready',"
            "'Science 15%_', 'Résultat traduit', 'science 15%_ résultat traduit', :view, :stamp, :stamp FROM news_volume_seed"
        ),
        {
            "stamp": NOW,
            "policy": NEWS_TRANSLATION_POLICY,
            "view": encrypt_data("Synthetic completed-view presence."),
        },
    )
    for table in ("news_articles", "news_article_revisions", "news_translations"):
        await db_session.execute(text(f"ANALYZE {table}"))
    statements: list[str] = []

    def observe(
        connection: Connection,
        cursor: object,
        statement: str,
        parameters: object,
        context: ExecutionContext,
        executemany: bool,
    ) -> None:
        statements.append(statement)

    connection = await db_session.connection()
    event.listen(connection.sync_connection, "before_cursor_execute", observe)
    try:
        start = perf_counter()
        first = await read_news_page(
            db_session, owner.id, NewsQuery(search="%_", limit=17), language="fr", now=NOW
        )
        record_property("first_page_seconds", perf_counter() - start)
        assert first.total == first.unread == 5000
        assert len(first.items) == 17 and sum(first.by_source.values()) == 5000
        # Active owner, explicit topics, the account's label choices (one row by its key:
        # curation and favourite categories), one page/count/facet statement.
        assert len(statements) == 4
        second = await read_news_page(
            db_session,
            owner.id,
            NewsQuery(search="%_", limit=17, cursor=first.next_cursor),
            language="fr",
            now=NOW,
        )
        assert len(statements) == 8
        assert second.total == 5000 and not {x.id for x in first.items} & {
            x.id for x in second.items
        }
        record_property("two_pages_seconds", perf_counter() - start)
    finally:
        event.remove(connection.sync_connection, "before_cursor_execute", observe)
