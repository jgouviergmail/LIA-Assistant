"""Source renewals need the live claimant, including background synchronizations."""

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.rag_spaces.jobs_repository import RAGJobsRepository
from src.domains.rag_spaces.models import RAGDriveSource, RAGMailSource, RAGSpace
from src.domains.rag_spaces.source_worker_lease import SourceLeaseLost
from src.domains.users.models import User

pytestmark = pytest.mark.integration


@pytest.mark.parametrize("kind", ["drive", "mail"])
@pytest.mark.parametrize("expired", [False, True])
async def test_an_anonymous_heartbeat_cannot_renew_another_worker(
    async_session: AsyncSession, test_user: User, kind: str, expired: bool
) -> None:
    space = RAGSpace(user_id=test_user.id, name="Source owner")
    async_session.add(space)
    await async_session.flush()
    source: RAGDriveSource | RAGMailSource
    if kind == "drive":
        source = RAGDriveSource(
            user_id=test_user.id, space_id=space.id, folder_id="root", folder_name="Root"
        )
    else:
        source = RAGMailSource(
            user_id=test_user.id, space_id=space.id, label_id="label", label_name="Label"
        )
    async_session.add(source)
    await async_session.flush()
    await async_session.execute(
        text(
            f"UPDATE {source.__tablename__} SET sync_status = 'syncing', "
            "worker_id = 'successor', lease_expires_at = clock_timestamp() "
            "+ (:ttl * interval '1 second') WHERE id = :id"
        ),
        {"id": source.id, "ttl": -1 if expired else 60},
    )
    await async_session.commit()
    await async_session.refresh(source)
    original_lease = source.lease_expires_at
    await async_session.commit()

    with pytest.raises(SourceLeaseLost):
        await RAGJobsRepository(async_session).heartbeat_source(
            source.id, 300, table=source.__tablename__
        )

    await async_session.rollback()
    await async_session.refresh(source)
    assert source.worker_id == "successor"
    assert source.lease_expires_at == original_lease
