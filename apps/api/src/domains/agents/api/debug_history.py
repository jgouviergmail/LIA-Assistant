"""Read-only, bounded facts of an explicitly owned invocation; no inference or replay.

Each page and its exact total share one SQL statement. Tables are read sequentially
on the caller's short session. A bill is the persisted amount as read, never a
promise that no later modality will bill the run.
"""

from datetime import UTC, datetime
from decimal import Decimal
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, JsonValue
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import DEBUG_OBSERVATION_HISTORY_ROWS
from src.core.conversation_target import ConversationRef
from src.core.exceptions import raise_not_found_or_unauthorized
from src.core.repository import BaseRepository
from src.domains.agents.effects.decision_repository import DecisionRepository
from src.domains.agents.effects.models import AgentDecision, AgentEffect, AgentTreatment
from src.domains.agents.effects.repository import EffectLedgerRepository
from src.domains.agents.effects.treatment_repository import TreatmentRepository
from src.domains.chat.models import MessageTokenSummary, TokenUsageLog
from src.domains.chat.repository import ChatRepository
from src.domains.conversations.execution_models import ConversationExecution


class HistorySection(BaseModel):
    """An exact count with a bounded page of declared, content-free columns."""

    total: int = Field(ge=0, description="Exact total of the filtered statement.")
    rows: list[dict[str, JsonValue]] = Field(description="Oldest first; IDs break timestamp ties.")
    truncated: bool = Field(description="More rows exist than are included in this page.")


class RunHistory(BaseModel):
    """Durable records remain separate from the partial live observation."""

    schema_version: Literal[1] = Field(default=1, description="Historical read contract.")
    run_id: str = Field(description="The explicitly authorized billing run.")
    read_at: datetime = Field(description="UTC end of the short database reading.")
    billing: dict[str, JsonValue] | None = Field(description="Recorded totals; null means absent.")
    invocations: HistorySection = Field(description="Transport segments, including HITL resumes.")
    calls: HistorySection = Field(description="Persisted, priced LLM calls; no repricing.")
    decisions: HistorySection = Field(description="Turn outcomes, never inferred from transport.")
    actions: HistorySection = Field(description="Effect claims and their explicit settlement.")
    consultations: HistorySection = Field(description="Read capabilities, separate from actions.")


def _wire(value: object) -> JsonValue:
    """Only declared scalar SQL columns cross this door; objects never stringify themselves."""
    if isinstance(value, Enum):
        return _wire(value.value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, UUID | Decimal):
        return str(value)
    if value is None or isinstance(value, str | int | float | bool):
        return value
    raise TypeError("Unsupported diagnostic column")


class DebugHistoryRepository(BaseRepository[ConversationExecution]):
    """A bounded reader composed from the existing repositories' query doors."""

    def __init__(self, db: AsyncSession) -> None:
        super().__init__(db, ConversationExecution)

    async def _page[T](
        self,
        query: Select[tuple[T]],
        model: type[T],
        fields: tuple[str, ...],
    ) -> HistorySection:
        """Select only allowlisted columns; never load encrypted labels or arbitrary metadata."""
        rows = (
            (
                await self.db.execute(
                    query.with_only_columns(
                        *(getattr(model, name) for name in fields),
                        func.count().over().label("_total"),
                    ).limit(DEBUG_OBSERVATION_HISTORY_ROWS)
                )
            )
            .mappings()
            .all()
        )
        total = int(rows[0]["_total"]) if rows else 0
        return HistorySection(
            total=total,
            rows=[{name: _wire(row[name]) for name in fields} for row in rows],
            truncated=total > len(rows),
        )

    async def read_run(self, target: ConversationRef, run_id: str) -> RunHistory:
        """Prove the immutable owner/discussion/revision/runtime/run before any ledger read."""
        executions = (
            select(ConversationExecution)
            .where(
                ConversationExecution.user_id == target.owner_id,
                ConversationExecution.conversation_id == target.id,
                ConversationExecution.conversation_revision == target.revision,
                ConversationExecution.runtime_id == target.runtime_id,
                ConversationExecution.run_id == run_id,
            )
            .order_by(ConversationExecution.created_at, ConversationExecution.id)
        )
        invocations = await self._page(
            executions,
            ConversationExecution,
            (
                "id",
                "stream_id",
                "kind",
                "phase",
                "created_at",
                "closed_at",
                "end_state",
            ),
        )
        if not invocations.total:
            raise_not_found_or_unauthorized("run")

        calls = ChatRepository.inference_export_query(
            since=None, until=None, user_ids=[target.owner_id]
        )
        decisions = DecisionRepository.export_query(
            since=None, until=None, user_ids=[target.owner_id]
        )
        actions = EffectLedgerRepository.export_query(user_id=target.owner_id)
        treatments = TreatmentRepository.export_query(
            since=None, until=None, user_ids=[target.owner_id]
        )
        summary = await ChatRepository(self.db).get_token_summary_by_run_id(run_id)
        billing = self._billing(summary, target) if summary is not None else None
        result = RunHistory(
            run_id=run_id,
            read_at=datetime.now(UTC),
            billing=billing,
            invocations=invocations,
            calls=await self._page(
                calls.where(TokenUsageLog.run_id == run_id).order_by(
                    TokenUsageLog.created_at, TokenUsageLog.id
                ),
                TokenUsageLog,
                (
                    "id",
                    "created_at",
                    "node_name",
                    "model_name",
                    "llm_type",
                    "provider",
                    "prompt_tokens",
                    "completion_tokens",
                    "cached_tokens",
                    "cache_write_tokens",
                    "cache_write_extended_tokens",
                    "cost_eur",
                    "cost_usd",
                    "usd_to_eur_rate",
                    "latency_ms",
                    "status",
                    "failure_kind",
                    "temperature",
                    "top_p",
                    "max_output_tokens",
                    "reasoning_level",
                    "reasoning_budget_tokens",
                    "params_digest",
                ),
            ),
            decisions=await self._page(
                decisions.where(
                    AgentDecision.run_id == run_id,
                    AgentDecision.thread_id == str(target.runtime_id),
                ).order_by(AgentDecision.started_at, AgentDecision.id),
                AgentDecision,
                (
                    "id",
                    "source",
                    "execution_mode",
                    "requested_mode",
                    "resolution_reason",
                    "route",
                    "plan_step_count",
                    "outcome",
                    "stop_reason",
                    "segments",
                    "started_at",
                    "ended_at",
                    "duration_ms",
                ),
            ),
            actions=await self._page(
                actions.where(
                    AgentEffect.run_id == run_id, AgentEffect.thread_id == str(target.runtime_id)
                ).order_by(AgentEffect.claimed_at, AgentEffect.id),
                AgentEffect,
                (
                    "id",
                    "tool_name",
                    "source",
                    "execution_mode",
                    "mutation_policy",
                    "status",
                    "claimed_at",
                    "closed_at",
                    "approval_kind",
                    "retry_of",
                    "error_code",
                ),
            ),
            consultations=await self._page(
                treatments.where(
                    AgentTreatment.run_id == run_id,
                    AgentTreatment.thread_id == str(target.runtime_id),
                ).order_by(AgentTreatment.occurred_at, AgentTreatment.id),
                AgentTreatment,
                (
                    "id",
                    "tool_name",
                    "source",
                    "execution_mode",
                    "mutation_policy",
                    "outcome",
                    "duration_ms",
                    "occurred_at",
                ),
            ),
        )
        result.read_at = datetime.now(UTC)
        return result

    @staticmethod
    def _billing(row: MessageTokenSummary, target: ConversationRef) -> dict[str, JsonValue] | None:
        """The summary's authoritative billed property includes every persisted modality."""
        if row.user_id != target.owner_id or row.conversation_id != target.id:
            return None
        return {
            "tokens_in": row.total_prompt_tokens,
            "tokens_out": row.total_completion_tokens,
            "tokens_cache": row.total_cached_tokens,
            "billed_cost_eur": str(row.billed_cost_eur),
            "llm_cost_eur": str(row.total_cost_eur),
            "google_api_cost_eur": str(row.google_api_cost_eur),
            "image_generation_cost_eur": str(row.image_generation_cost_eur),
            "tts_cost_eur": str(row.tts_cost_eur),
            "google_api_requests": row.google_api_requests,
            "image_generation_requests": row.image_generation_requests,
            "tts_characters": row.tts_characters,
            "provenance": "message_token_summary",
            "payer": "platform",
        }
