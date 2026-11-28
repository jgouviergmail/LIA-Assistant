"""
Chat repository for token tracking database operations.

Implements repository pattern for MessageTokenSummary and TokenUsageLog models.
Provides data access layer for token tracking and statistics.
"""

from collections.abc import AsyncIterator, Sequence
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError, OperationalError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.field_names import (
    FIELD_COST_EUR,
    FIELD_GOOGLE_API_COST_EUR,
    FIELD_GOOGLE_API_REQUESTS,
    FIELD_IMAGE_GENERATION_COST_EUR,
    FIELD_IMAGE_GENERATION_REQUESTS,
    FIELD_MESSAGE_COUNT,
    FIELD_MODEL_NAME,
    FIELD_NODE_NAME,
    FIELD_TOKENS_CACHE,
    FIELD_TOKENS_IN,
    FIELD_TOKENS_OUT,
    FIELD_TTS_CHARACTERS,
    FIELD_TTS_COST_EUR,
)
from src.core.repository import BaseRepository
from src.domains.chat.models import (
    MessageTokenSummary,
    TokenUsageLog,
    UserStatistics,
)
from src.domains.chat.statistics_write import add_statistics
from src.infrastructure.database.export_stream import stream_all
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)


class ChatRepository(BaseRepository[MessageTokenSummary]):
    """
    Repository for chat token tracking operations.

    Provides methods for managing token summaries, usage logs, and user statistics.
    """

    def __init__(self, db: AsyncSession) -> None:
        """
        Initialize chat repository.

        Args:
            db: SQLAlchemy async session
        """
        super().__init__(db, MessageTokenSummary)

    async def get_token_summary_by_run_id(
        self,
        run_id: str,
    ) -> MessageTokenSummary | None:
        """
        Get token summary by run_id.

        Used for UPSERT check when persisting token data.

        Args:
            run_id: Run ID string

        Returns:
            MessageTokenSummary or None if not found

        Example:
            >>> summary = await repo.get_token_summary_by_run_id("run_123")
            >>> if summary:
            ...     print(f"Found summary with {summary.total_prompt_tokens} tokens")
        """
        try:
            stmt = select(MessageTokenSummary).where(MessageTokenSummary.run_id == run_id)

            result = await self.db.execute(stmt)
            summary = result.scalar_one_or_none()

            if summary:
                logger.debug(
                    "token_summary_found",
                    run_id=run_id,
                    prompt_tokens=summary.total_prompt_tokens,
                )

            return summary

        except (SQLAlchemyError, IntegrityError, OperationalError) as e:
            logger.error(
                "get_token_summary_failed",
                run_id=run_id,
                error=str(e),
                error_type=type(e).__name__,
            )
            raise

    async def bulk_create_token_logs(
        self,
        run_id: str,
        user_id: UUID,
        logs: list[dict],
    ) -> list[TokenUsageLog]:
        """
        Bulk create token usage logs.

        Efficiently creates multiple token logs in a single batch operation.

        Args:
            run_id: Run ID for all logs
            user_id: User UUID
            logs: List of log dictionaries with keys:
                - node_name: str
                - model_name: str (use FIELD_MODEL_NAME constant)
                - prompt_tokens: int
                - completion_tokens: int
                - cached_tokens: int
                - cache_write_tokens: int | None (ADR-306/ADR-362)
                - cache_write_extended_tokens: int | None (ADR-362)
                - cost_usd: Decimal
                - cost_eur: Decimal
                - usd_to_eur_rate: Decimal
                - latency_ms: int | None (ADR-244 observation)
                - status: str | None ("success" / "error")
                - failure_kind: str | None (an LLM_FAILURE_KINDS member)
                - llm_type: str | None (the configured slot)

        Returns:
            List of created TokenUsageLog objects

        Example:
            >>> logs = [
            ...     {FIELD_NODE_NAME: "router", "model_name": "gpt-4.1-mini", ...},
            ...     {FIELD_NODE_NAME: "agent", "model_name": "gpt-4.1-mini", ...},
            ... ]
            >>> created_logs = await repo.bulk_create_token_logs("run_123", user_id, logs)
        """
        try:
            log_entries = []
            for log_data in logs:
                log_entry = TokenUsageLog(
                    user_id=user_id,
                    run_id=run_id,
                    node_name=log_data[FIELD_NODE_NAME],
                    model_name=log_data[FIELD_MODEL_NAME],
                    prompt_tokens=log_data["prompt_tokens"],
                    completion_tokens=log_data["completion_tokens"],
                    cached_tokens=log_data["cached_tokens"],
                    # ADR-362. A caller that does not report them leaves NULL:
                    # unknown, never a zero nobody measured.
                    cache_write_tokens=log_data.get("cache_write_tokens"),
                    cache_write_extended_tokens=log_data.get("cache_write_extended_tokens"),
                    cost_usd=Decimal(str(log_data["cost_usd"])),
                    cost_eur=Decimal(str(log_data[FIELD_COST_EUR])),
                    usd_to_eur_rate=log_data.get("usd_to_eur_rate"),
                    latency_ms=log_data.get("latency_ms"),
                    status=log_data.get("status"),
                    failure_kind=log_data.get("failure_kind"),
                    llm_type=log_data.get("llm_type"),
                    # ADR-263 lot 7. Absent on rows written before the
                    # migration, and on any path that has no invocation
                    # parameters — NULL says so rather than inventing a default.
                    provider=log_data.get("provider"),
                    temperature=log_data.get("temperature"),
                    top_p=log_data.get("top_p"),
                    max_output_tokens=log_data.get("max_output_tokens"),
                    reasoning_level=log_data.get("reasoning_level"),
                    reasoning_budget_tokens=log_data.get("reasoning_budget_tokens"),
                    params_digest=log_data.get("params_digest"),
                )
                log_entries.append(log_entry)
                if log_data.get("created_at") is not None:
                    log_entry.created_at = log_data["created_at"]

            self.db.add_all(log_entries)
            await self.db.flush()

            logger.info(
                "token_logs_bulk_created",
                run_id=run_id,
                count=len(log_entries),
            )

            return log_entries

        except (SQLAlchemyError, IntegrityError, OperationalError) as e:
            logger.error(
                "bulk_create_token_logs_failed",
                run_id=run_id,
                error_type=type(e).__name__,
                count=len(logs),
                error=str(e),
            )
            raise

    async def create_or_update_token_summary(
        self,
        run_id: str,
        user_id: UUID,
        session_id: str | None,
        conversation_id: UUID | None,
        summary_data: dict,
    ) -> MessageTokenSummary:
        """
        Create or update token summary (UPSERT) with atomic UPDATE to prevent race conditions.

        This method uses an atomic UPDATE statement followed by INSERT if no rows were updated.
        This prevents race conditions where two concurrent commits could lose token data.

        Args:
            run_id: Run ID
            user_id: User UUID
            session_id: Session ID (optional)
            conversation_id: UUID (optional)
            summary_data: Dictionary with:
                - tokens_in: int (prompt tokens)
                - tokens_out: int (completion tokens)
                - tokens_cache: int (cached tokens)
                - cost_eur: Decimal
                - the Maps Platform, image and paid-speech families
                  (``FIELD_GOOGLE_API_*``, ``FIELD_IMAGE_GENERATION_*``,
                  ``FIELD_TTS_*``): optional, 0 when absent

        Returns:
            Created or updated MessageTokenSummary

        Example:
            >>> summary = await repo.create_or_update_token_summary(
            ...     run_id="run_123",
            ...     user_id=user_id,
            ...     session_id="session_123",
            ...     conversation_id=conv_id,
            ...     summary_data={FIELD_TOKENS_IN: 100, FIELD_TOKENS_OUT: 50, ...}
            ... )
        """
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        try:
            # Use PostgreSQL native INSERT ... ON CONFLICT DO UPDATE (true upsert)
            # This is atomic and eliminates race conditions between concurrent calls
            stmt = pg_insert(MessageTokenSummary).values(
                user_id=user_id,
                session_id=session_id,
                run_id=run_id,
                conversation_id=conversation_id,
                total_prompt_tokens=summary_data[FIELD_TOKENS_IN],
                total_completion_tokens=summary_data[FIELD_TOKENS_OUT],
                total_cached_tokens=summary_data[FIELD_TOKENS_CACHE],
                total_cost_eur=Decimal(str(summary_data[FIELD_COST_EUR])),
                google_api_requests=summary_data.get(FIELD_GOOGLE_API_REQUESTS, 0),
                google_api_cost_eur=Decimal(str(summary_data.get(FIELD_GOOGLE_API_COST_EUR, 0))),
                image_generation_requests=summary_data.get(FIELD_IMAGE_GENERATION_REQUESTS, 0),
                image_generation_cost_eur=Decimal(
                    str(summary_data.get(FIELD_IMAGE_GENERATION_COST_EUR, 0))
                ),
                tts_characters=int(summary_data.get(FIELD_TTS_CHARACTERS, 0) or 0),
                tts_cost_eur=Decimal(str(summary_data.get(FIELD_TTS_COST_EUR, 0) or 0)),
            )

            stmt = stmt.on_conflict_do_update(
                index_elements=["run_id"],
                set_={
                    "total_prompt_tokens": MessageTokenSummary.total_prompt_tokens
                    + stmt.excluded.total_prompt_tokens,
                    "total_completion_tokens": MessageTokenSummary.total_completion_tokens
                    + stmt.excluded.total_completion_tokens,
                    "total_cached_tokens": MessageTokenSummary.total_cached_tokens
                    + stmt.excluded.total_cached_tokens,
                    "total_cost_eur": MessageTokenSummary.total_cost_eur
                    + stmt.excluded.total_cost_eur,
                    "google_api_requests": MessageTokenSummary.google_api_requests
                    + stmt.excluded.google_api_requests,
                    "google_api_cost_eur": MessageTokenSummary.google_api_cost_eur
                    + stmt.excluded.google_api_cost_eur,
                    "image_generation_requests": MessageTokenSummary.image_generation_requests
                    + stmt.excluded.image_generation_requests,
                    "image_generation_cost_eur": MessageTokenSummary.image_generation_cost_eur
                    + stmt.excluded.image_generation_cost_eur,
                    "tts_characters": MessageTokenSummary.tts_characters
                    + stmt.excluded.tts_characters,
                    "tts_cost_eur": MessageTokenSummary.tts_cost_eur + stmt.excluded.tts_cost_eur,
                    "updated_at": func.now(),
                },
            )

            await self.db.execute(stmt)
            await self.db.flush()

            # Fetch the upserted record
            result = await self.get_token_summary_by_run_id(run_id)
            if result is None:
                raise RuntimeError(f"Token summary not found after upsert: {run_id}")

            logger.info(
                "token_summary_upserted",
                run_id=run_id,
                tokens_in=summary_data[FIELD_TOKENS_IN],
                tokens_out=summary_data[FIELD_TOKENS_OUT],
            )

            return result

        except (SQLAlchemyError, IntegrityError, OperationalError) as e:
            logger.error(
                "create_or_update_token_summary_failed",
                run_id=run_id,
                error_type=type(e).__name__,
                error=str(e),
            )
            raise

    async def get_token_summaries_by_run_ids(
        self,
        run_ids: list[str],
        *,
        user_id: UUID | None = None,
    ) -> dict[str, MessageTokenSummary]:
        """
        Get token summaries by multiple run IDs (batch query).

        Optimized batch query to avoid N+1 problem.

        Args:
            run_ids: List of run ID strings
            user_id: Restrict a user-facing consumption projection to this owner.

        Returns:
            Dictionary mapping run_id -> MessageTokenSummary

        Example:
            >>> summaries = await repo.get_token_summaries_by_run_ids(["run_1", "run_2"])
            >>> for run_id, summary in summaries.items():
            ...     print(f"{run_id}: {summary.total_prompt_tokens} tokens")
        """
        try:
            if not run_ids:
                return {}

            stmt = select(MessageTokenSummary).where(MessageTokenSummary.run_id.in_(run_ids))
            if user_id is not None:
                stmt = stmt.where(MessageTokenSummary.user_id == user_id)

            result = await self.db.execute(stmt)
            summaries = result.scalars().all()

            # Build dictionary
            summaries_dict = {s.run_id: s for s in summaries}

            logger.debug(
                "token_summaries_batch_retrieved",
                requested_count=len(run_ids),
                found_count=len(summaries_dict),
            )

            return summaries_dict

        except (SQLAlchemyError, IntegrityError, OperationalError) as e:
            logger.error(
                "get_token_summaries_batch_failed",
                run_ids_count=len(run_ids),
                error_type=type(e).__name__,
                error=str(e),
            )
            raise

    @staticmethod
    def inference_export_query(
        *,
        since: datetime | None,
        until: datetime | None,
        user_ids: list[UUID] | None,
    ) -> Select[tuple[TokenUsageLog]]:
        """The filtered SELECT an inference extraction reads (ADR-263 lot 7).

        Args:
            since: Inclusive lower bound on ``created_at``.
            until: Exclusive upper bound.
            user_ids: One, several, or (None) every account.

        Returns:
            The statement, without order or ceiling.
        """
        filters = []
        if since is not None:
            filters.append(TokenUsageLog.created_at >= since)
        if until is not None:
            filters.append(TokenUsageLog.created_at < until)
        if user_ids:
            filters.append(TokenUsageLog.user_id.in_(user_ids))
        return select(TokenUsageLog).where(*filters)

    def stream_inference_for_export(
        self, query: Select[tuple[TokenUsageLog]], *, batch: int
    ) -> AsyncIterator[TokenUsageLog]:
        """Every inference row the filters match, oldest first, at constant memory.

        The same shape the three registers offer, so one extraction reads five
        sources through one contract. Oldest first, like the others: an export
        is read forward, as a history — and whole (ADR-273).

        Args:
            query: What :meth:`inference_export_query` built.
            batch: How many rows the cursor buffers at a time.

        Yields:
            The rows, oldest first.
        """
        return stream_all(
            self.db,
            query,
            oldest_first=(TokenUsageLog.created_at.asc(), TokenUsageLog.id.asc()),
            batch=batch,
        )

    async def get_token_logs_by_run_id(
        self,
        run_id: str,
    ) -> Sequence[TokenUsageLog]:
        """
        Get all token logs for a specific run_id.

        Args:
            run_id: Run ID string

        Returns:
            List of TokenUsageLog objects

        Example:
            >>> logs = await repo.get_token_logs_by_run_id("run_123")
            >>> for log in logs:
            ...     print(f"{log.node_name}: {log.prompt_tokens} tokens")
        """
        try:
            stmt = select(TokenUsageLog).where(TokenUsageLog.run_id == run_id)

            result = await self.db.execute(stmt)
            logs = result.scalars().all()

            logger.debug(
                "token_logs_retrieved",
                run_id=run_id,
                count=len(logs),
            )

            return logs

        except (SQLAlchemyError, IntegrityError, OperationalError) as e:
            logger.error(
                "get_token_logs_failed",
                run_id=run_id,
                error_type=type(e).__name__,
                error=str(e),
            )
            raise

    async def get_token_logs_by_run_ids(
        self,
        run_ids: list[str],
    ) -> dict[str, list[TokenUsageLog]]:
        """
        Get token logs for multiple run IDs (batch query).

        Args:
            run_ids: List of run ID strings

        Returns:
            Dictionary mapping run_id -> list of TokenUsageLog

        Example:
            >>> logs_dict = await repo.get_token_logs_by_run_ids(["run_1", "run_2"])
            >>> for run_id, logs in logs_dict.items():
            ...     print(f"{run_id}: {len(logs)} log entries")
        """
        try:
            if not run_ids:
                return {}

            stmt = select(TokenUsageLog).where(TokenUsageLog.run_id.in_(run_ids))

            result = await self.db.execute(stmt)
            all_logs = result.scalars().all()

            # Group by run_id
            logs_dict: dict[str, list[TokenUsageLog]] = {}
            for log in all_logs:
                if log.run_id not in logs_dict:
                    logs_dict[log.run_id] = []
                logs_dict[log.run_id].append(log)

            logger.debug(
                "token_logs_batch_retrieved",
                requested_run_ids=len(run_ids),
                found_run_ids=len(logs_dict),
                total_logs=len(all_logs),
            )

            return logs_dict

        except (SQLAlchemyError, IntegrityError, OperationalError) as e:
            logger.error(
                "get_token_logs_batch_failed",
                run_ids_count=len(run_ids),
                error_type=type(e).__name__,
                error=str(e),
            )
            raise

    async def link_token_summary_to_conversation(
        self,
        run_id: str,
        conversation_id: UUID,
    ) -> MessageTokenSummary | None:
        """
        Link a token summary to a conversation by updating conversation_id.

        Used when token summary is created before conversation is established.

        Args:
            run_id: Run ID to find the summary
            conversation_id: Conversation UUID to link to

        Returns:
            Updated MessageTokenSummary or None if not found

        Example:
            >>> summary = await repo.link_token_summary_to_conversation(
            ...     "run_123",
            ...     conversation_id
            ... )
        """
        try:
            summary = await self.get_token_summary_by_run_id(run_id)

            if summary:
                summary.conversation_id = conversation_id
                await self.db.flush()
                await self.db.refresh(summary)

                logger.info(
                    "token_summary_linked_to_conversation",
                    run_id=run_id,
                    conversation_id=str(conversation_id),
                )

            return summary

        except (SQLAlchemyError, IntegrityError, OperationalError) as e:
            logger.error(
                "link_token_summary_failed",
                run_id=run_id,
                error_type=type(e).__name__,
                conversation_id=str(conversation_id),
                error=str(e),
            )
            raise

    async def delete_token_summaries_for_conversation(
        self,
        conversation_id: UUID,
    ) -> int:
        """
        Delete all token summaries for a conversation (for reset operation).

        Args:
            conversation_id: Conversation UUID

        Returns:
            Number of token summaries deleted

        Example:
            >>> count = await repo.delete_token_summaries_for_conversation(conv_id)
            >>> print(f"Deleted {count} token summaries")
        """
        from sqlalchemy import delete

        try:
            stmt = delete(MessageTokenSummary).where(
                MessageTokenSummary.conversation_id == conversation_id
            )

            result = await self.db.execute(stmt)
            count: int = result.rowcount  # type: ignore[attr-defined]

            logger.info(
                "token_summaries_deleted_for_conversation",
                conversation_id=str(conversation_id),
                count=count,
            )

            return count

        except (SQLAlchemyError, IntegrityError, OperationalError) as e:
            logger.error(
                "delete_token_summaries_for_conversation_failed",
                conversation_id=str(conversation_id),
                error_type=type(e).__name__,
                error=str(e),
            )
            raise


class UserStatisticsRepository(BaseRepository[UserStatistics]):
    """
    Repository for user statistics operations.

    Provides methods for managing user token usage statistics.
    """

    def __init__(self, db: AsyncSession) -> None:
        """
        Initialize user statistics repository.

        Args:
            db: SQLAlchemy async session
        """
        super().__init__(db, UserStatistics)

    async def get_by_user_id(
        self,
        user_id: UUID,
    ) -> UserStatistics | None:
        """
        Get user statistics by user_id.

        Args:
            user_id: User UUID

        Returns:
            UserStatistics or None if not found

        Example:
            >>> stats = await repo.get_by_user_id(user_id)
            >>> if stats:
            ...     print(f"User has used {stats.total_prompt_tokens} tokens")
        """
        try:
            stmt = select(UserStatistics).where(UserStatistics.user_id == user_id)

            result = await self.db.execute(stmt)
            stats = result.scalar_one_or_none()

            if stats:
                logger.debug(
                    "user_statistics_found",
                    user_id=str(user_id),
                    total_messages=stats.total_messages,
                )

            return stats

        except (SQLAlchemyError, IntegrityError, OperationalError) as e:
            logger.error(
                "get_user_statistics_failed",
                user_id=str(user_id),
                error_type=type(e).__name__,
                error=str(e),
            )
            raise

    async def create_or_update(
        self,
        user_id: UUID,
        current_cycle_start: datetime,
        summary_data: dict,
        is_new_cycle: bool = False,
    ) -> UserStatistics:
        """Atomically add native model/Google/image/speech counters.

        Args:
            user_id: Native billing account.
            current_cycle_start: Cycle of the received usage.
            summary_data: Native summary, with separate modality cost columns.
            is_new_cycle: Legacy caller hint; SQL compares the stored cycle itself.

        Returns:
            The database's current statistics after the increment.
        """
        tts_cost = Decimal(str(summary_data.get(FIELD_TTS_COST_EUR, 0) or 0))
        return await add_statistics(
            self.db,
            user_id,
            current_cycle_start,
            {
                "prompt_tokens": summary_data[FIELD_TOKENS_IN],
                "completion_tokens": summary_data[FIELD_TOKENS_OUT],
                "cached_tokens": summary_data[FIELD_TOKENS_CACHE],
                "cost_eur": Decimal(str(summary_data[FIELD_COST_EUR])) + tts_cost,
                "messages": summary_data[FIELD_MESSAGE_COUNT],
                "google_api_requests": summary_data.get(FIELD_GOOGLE_API_REQUESTS, 0),
                "google_api_cost_eur": Decimal(str(summary_data.get(FIELD_GOOGLE_API_COST_EUR, 0))),
                "image_generation_requests": summary_data.get(FIELD_IMAGE_GENERATION_REQUESTS, 0),
                "image_generation_cost_eur": Decimal(
                    str(summary_data.get(FIELD_IMAGE_GENERATION_COST_EUR, 0))
                ),
                "tts_characters": int(summary_data.get(FIELD_TTS_CHARACTERS, 0) or 0),
                "tts_cost_eur": tts_cost,
            },
        )

    async def add_stt_usage(
        self,
        user_id: UUID,
        audio_duration_seconds: float,
        cost_eur: Decimal,
        current_cycle_start: datetime,
        is_new_cycle: bool = False,
    ) -> UserStatistics:
        """Atomically add paid dictation beside concurrent model accounting.

        Args:
            user_id: Native billing account.
            audio_duration_seconds: Received billed audio duration.
            cost_eur: Received native tariff cost.
            current_cycle_start: Cycle of the received usage.
            is_new_cycle: Legacy hint; the database owns the cycle comparison.

        Returns:
            The current statistics row after this increment.
        """
        return await add_statistics(
            self.db,
            user_id,
            current_cycle_start,
            {
                "stt_audio_seconds": Decimal(str(audio_duration_seconds)),
                "stt_cost_eur": cost_eur,
                "cost_eur": cost_eur,
            },
        )
