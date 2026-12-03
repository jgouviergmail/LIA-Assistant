"""The actual additive migration preserves existing copies and rebuilds localized search words."""

import importlib.util
from pathlib import Path

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.news.library import NewsLibrary
from src.domains.news.models import NewsSavedArticle
from src.domains.news.translation.models import NewsTranslation
from tests.integration.domains.news.test_queries import projected
from tests.integration.domains.news.test_storage import person

pytestmark = pytest.mark.integration


async def test_existing_copy_and_translation_survive_projection_down_up_round_trip(
    db_session: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await person(db_session)
    ref, subscription = await projected(db_session, owner.id, 0, "Énergie   solaire")
    subscription.label_encrypted = encrypt_data("Ma publication")
    await db_session.flush()
    saved = await NewsLibrary(db_session).save_article(owner.id, ref)
    saved_id, sub_id = saved.id, subscription.id
    source_words = saved.content_encrypted
    path = (
        Path(__file__).resolve().parents[4]
        / "alembic/versions/2026_12_01_0700-d2a68c490ef1_news_read_projections.py"
    )
    spec = importlib.util.spec_from_file_location("news_projection_migration", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def replay(connection: Connection) -> None:
        monkeypatch.setattr(module, "op", Operations(MigrationContext.configure(connection)))
        module.downgrade()
        module.upgrade()

    await (await db_session.connection()).run_sync(replay)
    db_session.expire_all()
    copy = await db_session.get(NewsSavedArticle, saved_id)
    assert copy is not None and copy.content_encrypted == source_words
    assert copy.origin_subscription_id == sub_id
    assert copy.source_label_encrypted is not None
    assert decrypt_data(copy.source_label_encrypted) == "Ma publication"
    translation = await db_session.scalar(
        select(NewsTranslation).where(NewsTranslation.saved_id == saved_id)
    )
    assert translation is not None and translation.search_text is not None
    assert "energie solaire" in translation.search_text
