"""Atomic, token-conditioned receipt transitions, with no external wait in a transaction."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.llm_usage import LLMUsage
from src.core.repository import BaseRepository
from src.domains.media.ai.request_models import MediaAIRequest
from src.domains.media.ai.request_schemas import ResponseOrigin, SettledState


class MediaRequestRepository(BaseRepository[MediaAIRequest]):
    """Only this repository may decide whether a delivered gesture owns execution."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, MediaAIRequest)

    async def claim(self, row: MediaAIRequest) -> bool:
        """Insert once without updating the winning owner or its deadline on conflict."""
        statement = (
            insert(MediaAIRequest)
            .values(
                user_id=row.user_id,
                request_id=row.request_id,
                owner_token=row.owner_token,
                run_id=row.run_id,
                feature=row.feature,
                request_digest=row.request_digest,
                config_digest=row.config_digest,
                state="admitted",
                deadline=row.deadline,
            )
            .on_conflict_do_nothing(constraint="uq_media_ai_request_gesture")
            .returning(MediaAIRequest.id)
        )
        return (await self.db.scalar(statement)) is not None

    async def read_owned(self, user_id: UUID, request_id: UUID) -> MediaAIRequest | None:
        """Hide another account's receipt by including ownership in the lookup itself."""
        result = await self.db.scalars(
            select(MediaAIRequest).where(
                MediaAIRequest.user_id == user_id,
                MediaAIRequest.request_id == request_id,
            )
        )
        return result.one_or_none()

    async def expire(self, user_id: UUID, request_id: UUID, now: datetime) -> None:
        """Mark an overdue pending result unknown; never reclaim or replace its owner."""
        await self.db.execute(
            update(MediaAIRequest)
            .where(
                MediaAIRequest.user_id == user_id,
                MediaAIRequest.request_id == request_id,
                MediaAIRequest.state == "admitted",
                MediaAIRequest.deadline <= now,
            )
            .values(state="unknown", closed_at=now)
        )

    async def settle(
        self,
        user_id: UUID,
        request_id: UUID,
        token: UUID,
        state: SettledState,
        *,
        cost_known: bool,
        usage: LLMUsage | None,
        origin: ResponseOrigin | None,
        error_code: str | None,
    ) -> bool:
        """Only the original owner may settle pending/unknown; terminal evidence wins forever."""
        if state not in ("succeeded", "failed", "unknown"):
            raise ValueError("Invalid terminal Media outcome")
        allowed = ("admitted",) if state == "unknown" else ("admitted", "unknown")
        statement = (
            update(MediaAIRequest)
            .where(
                MediaAIRequest.user_id == user_id,
                MediaAIRequest.request_id == request_id,
                MediaAIRequest.owner_token == token,
                MediaAIRequest.state.in_(allowed),
            )
            .values(
                state=state,
                closed_at=datetime.now(UTC),
                cost_known=cost_known,
                usage=usage.model_dump(mode="json") if usage else None,
                response_origin=origin,
                error_code=error_code,
            )
            .returning(MediaAIRequest.id)
        )
        return (await self.db.scalar(statement)) is not None

    async def stamp_facts(self, user_id: UUID, request_id: UUID, token: UUID, digest: str) -> bool:
        """Freeze the actual prompt/schema fingerprint before the single model dispatch."""
        statement = (
            update(MediaAIRequest)
            .where(
                MediaAIRequest.user_id == user_id,
                MediaAIRequest.request_id == request_id,
                MediaAIRequest.owner_token == token,
                MediaAIRequest.state.in_(("admitted", "unknown")),
                MediaAIRequest.facts_digest.is_(None),
            )
            .values(facts_digest=digest)
            .returning(MediaAIRequest.id)
        )
        return (await self.db.scalar(statement)) is not None
