"""Read a private training workspace without any model, provider or automatic resume."""

from typing import get_args
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    TRAINING_CHECKPOINTS_PER_ATTEMPT,
    TRAINING_CONTEXT_MAX_CHARS,
    TRAINING_DOCUMENT_MAX_BYTES,
    TRAINING_DOCUMENT_MAX_CHARS,
    TRAINING_DOCUMENTS_MAX_CHARS,
    TRAINING_DOCUMENTS_MAX_COUNT,
    TRAINING_FEEDBACK_MAX_CHARS,
    TRAINING_FEEDBACK_MAX_ITEMS,
    TRAINING_GOAL_MAX_CHARS,
    TRAINING_HISTORY_PAGE_SIZE,
    TRAINING_HTTP_CEILING_SECONDS,
    TRAINING_LINEAGE_MAX_DEPTH,
    TRAINING_MESSAGE_MAX_CHARS,
    TRAINING_NOTES_MAX_CHARS,
    TRAINING_POLL_SECONDS,
    TRAINING_SAVED_QUOTE_MAX_CHARS,
    TRAINING_TITLE_MAX_CHARS,
    WORKBENCH_MAIL_BODY_MAX_CHARS,
)
from src.core.conversation_execution import ExecutionPhase
from src.core.exceptions import AuthorizationError
from src.core.llm_config_helper import get_llm_config_for_agent
from src.core.training import PracticeLanguage
from src.domains.attachments.document_formats import composer_accepts
from src.domains.conversations.live_models import LiveReservation
from src.domains.feature_switches.guard import require_capability_fresh
from src.domains.training.errors import TrainingFailure
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.export import training_export_query
from src.domains.training.features import training_policy
from src.domains.training.history import history_page
from src.domains.training.invoke import configuration_refusal
from src.domains.training.live_closing import status_of
from src.domains.training.live_offers import read_voice_offer
from src.domains.training.model_config import http_wait_seconds
from src.domains.training.models import TrainingAttempt
from src.domains.training.repository import lock_owner
from src.domains.training.research import research_provider
from src.domains.training.run_reads import read_run
from src.domains.training.types import TrainingFeature
from src.domains.training.workspace_schemas import (
    ModelOffer,
    ResearchOffer,
    TrainingBounds,
    TrainingWorkspace,
)


async def _offer(feature: TrainingFeature, purpose: str, enabled: bool) -> ModelOffer:
    """Publish actual configuration feasibility; no request is made to the provider."""
    slot = training_policy(feature).slot_for(purpose)
    snapshot = get_llm_config_for_agent(settings, slot)
    wait = http_wait_seconds(slot, snapshot)
    reason: TrainingFailure | None = (
        "training_configuration_unavailable" if wait > TRAINING_HTTP_CEILING_SECONDS else None
    )
    if enabled and reason is None:
        reason = await configuration_refusal(slot, snapshot)
    return ModelOffer(available=enabled and reason is None, wait_seconds=wait, reason=reason)


async def read_workspace(
    db: AsyncSession,
    owner: UUID,
    feature: TrainingFeature,
    offset: int,
    *,
    language: PracticeLanguage | None = None,
) -> TrainingWorkspace:
    """Retained reads survive a disabled feature; source/owner authority still applies.

    A language names the practised language whose history is listed (Language Quarter).
    """
    now = await lock_owner(db, owner)
    policy = training_policy(feature)
    enabled = True
    try:
        await require_capability_fresh(db, policy.capability)
    except AuthorizationError:
        enabled = False
    history, total = await history_page(
        db, owner, feature, offset, TRAINING_HISTORY_PAGE_SIZE, language=language
    )
    visible = (
        training_export_query("training_attempts", owner)
        .with_only_columns(TrainingAttempt.__table__.c.id)
        .order_by(None)
    )
    open_rows = (
        await db.execute(
            select(TrainingAttempt.id, TrainingAttempt.practice_language)
            .where(
                TrainingAttempt.user_id == owner,
                TrainingAttempt.feature == feature,
                TrainingAttempt.phase.in_(("practising", "paused")),
                TrainingAttempt.id.in_(visible),
            )
            .order_by(TrainingAttempt.started_at.desc(), TrainingAttempt.id)
        )
    ).all()
    active = open_rows[0].id if open_rows else None
    active_attempts = {
        row.practice_language: row.id for row in reversed(open_rows) if row.practice_language
    }
    unfinished = await db.scalar(
        select(TrainingExecution.id).where(
            TrainingExecution.user_id == owner,
            TrainingExecution.feature == feature,
            TrainingExecution.closed_at.is_(None),
        )
    )
    live = await db.scalar(
        select(LiveReservation).where(
            LiveReservation.user_id == owner,
            LiveReservation.feature == feature,
            LiveReservation.phase != ExecutionPhase.CLOSED,
        )
    )
    research_offer = ResearchOffer(
        available=False, wait_seconds=0, reason="training_research_unavailable", provider=None
    )
    if "research_before" in policy.purposes:
        research_model = await _offer(feature, "research_before", enabled)
        provider = await research_provider(db, owner) if enabled else None
        research_offer = ResearchOffer(
            **research_model.model_dump(exclude={"available", "reason"}),
            available=research_model.available and provider is not None,
            reason=research_model.reason
            or ("training_research_unavailable" if provider is None else None),
            provider=provider,
        )
    return TrainingWorkspace(
        server_now=now,
        can_create=enabled,
        practice_languages=(
            get_args(PracticeLanguage) if feature == TrainingFeature.LANGUAGE else ()
        ),
        actor=await _offer(feature, "actor", enabled),
        feedback=await _offer(feature, "feedback", enabled),
        research=research_offer,
        live=await read_voice_offer(db, owner, enabled),
        unfinished_live=status_of(live) if live is not None else None,
        active_attempt_id=active,
        active_attempts=active_attempts,
        unfinished_run=await read_run(db, owner, unfinished) if unfinished else None,
        history=history,
        history_total=total,
        history_offset=offset,
        history_limit=TRAINING_HISTORY_PAGE_SIZE,
        bounds=TrainingBounds(
            title_chars=TRAINING_TITLE_MAX_CHARS,
            goal_chars=TRAINING_GOAL_MAX_CHARS,
            context_chars=TRAINING_CONTEXT_MAX_CHARS,
            documents_count=TRAINING_DOCUMENTS_MAX_COUNT,
            document_bytes=TRAINING_DOCUMENT_MAX_BYTES,
            document_chars=TRAINING_DOCUMENT_MAX_CHARS,
            documents_chars=TRAINING_DOCUMENTS_MAX_CHARS,
            document_extensions=composer_accepts()["document_extensions"],
            message_chars=TRAINING_MESSAGE_MAX_CHARS,
            notes_chars=TRAINING_NOTES_MAX_CHARS,
            retention_seconds=policy.retention_seconds(),
            lineage_depth=TRAINING_LINEAGE_MAX_DEPTH,
            checkpoints_per_attempt=TRAINING_CHECKPOINTS_PER_ATTEMPT,
            turns_per_attempt=settings.training_turns_per_attempt,
            saved_outcomes=settings.training_saved_max,
            saved_quote_chars=TRAINING_SAVED_QUOTE_MAX_CHARS,
            feedback_items=TRAINING_FEEDBACK_MAX_ITEMS,
            feedback_chars=TRAINING_FEEDBACK_MAX_CHARS,
            mail_handoff_seconds=settings.training_mail_handoff_seconds,
            mail_handoffs=settings.training_mail_handoffs_max,
            mail_body_chars=WORKBENCH_MAIL_BODY_MAX_CHARS,
            poll_seconds=TRAINING_POLL_SECONDS,
        ),
    )
