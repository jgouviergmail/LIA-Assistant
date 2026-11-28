"""Private workspace, exact history counts and published request bounds."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from src.core.constants import (
    LANGUAGE_FOCUS_MAX_CHARS,
    LANGUAGE_HELP_QUESTION_MAX_CHARS,
    LANGUAGE_LINE_MAX_CHARS,
    LANGUAGE_REVIEW_TARGETS_MAX,
)
from src.core.training import PracticeLanguage
from src.domains.training.errors import TrainingFailure
from src.domains.training.live_schemas import TrainingLiveStatus
from src.domains.training.policy import Phase
from src.domains.training.research_schemas import ResearchProvider
from src.domains.training.run_schemas import RunView
from src.domains.training.usage_schemas import AttemptUsage


class HistoryEntry(BaseModel):
    """One repetition, coalescing its readable attempt and independent retained selection."""

    id: UUID = Field(description="Attempt identity")
    revision: int = Field(description="Observed revision required for a deletion")
    kind: Literal["attempt", "saved"] = Field(
        default="attempt", description="Currently readable source for opening this repetition"
    )
    saved_outcome_id: UUID | None = Field(
        default=None, description="Independent retained selection, if present"
    )
    saved_revision: int | None = Field(default=None, description="Observed retained revision")
    usage: AttemptUsage = Field(description="Native consumption of this repetition alone")
    exercise_id: UUID = Field(description="Stable exercise identity")
    title: str = Field(description="Private exercise title")
    phase: Phase = Field(description="Current attempt state")
    created_at: datetime = Field(description="History ordering instant")
    expires_at: datetime | None = Field(
        description="Transient deadline, absent for independently retained words alone"
    )


class ModelOffer(BaseModel):
    """An administrative slot's exact HTTP budget; admission rechecks it."""

    available: bool = Field(
        description="Native credential, tariff and one-attempt transport are configured within the HTTP budget; not a paid runtime qualification"
    )
    reason: TrainingFailure | None = Field(
        default=None, description="Bounded configuration refusal"
    )
    wait_seconds: float = Field(description="Full slot timeout plus finalization allowance")
    payer: Literal["instance"] = Field(default="instance", description="Native platform accounting")


class ResearchOffer(ModelOffer):
    """Private query planning and the current public search provider."""

    provider: ResearchProvider | None = Field(description="Available public search service")
    during_live_available: bool = Field(
        default=False, description="Private in-session lookup has not yet been qualified"
    )


class VoiceOffer(BaseModel):
    """The chosen personal connector's offer, independent of written coaching."""

    available: bool = Field(
        default=False, description="The chosen connector can open a private voice session"
    )
    provider: str | None = Field(default=None, description="Currently selected native provider")
    model: str | None = Field(default=None, description="Currently selected native model")
    transport: Literal["websocket", "webrtc"] = Field(
        default="websocket", description="Transport this offer describes"
    )
    reason: str | None = Field(
        default=None, description="Coded configuration or qualification refusal"
    )
    payer: Literal["personal_connector"] = Field(
        default="personal_connector", description="The person's native provider key"
    )


class TrainingBounds(BaseModel):
    """The same bounds the write doors enforce, published without a second table."""

    title_chars: int = Field(description="Maximum title length")
    goal_chars: int = Field(description="Maximum objective length")
    context_chars: int = Field(description="Maximum volunteered or approved source length")
    documents_count: int = Field(description="Maximum volunteered documents per preparation")
    document_bytes: int = Field(description="Maximum upload size per document")
    document_chars: int = Field(description="Maximum extracted characters per document")
    documents_chars: int = Field(description="Maximum combined extracted document characters")
    document_extensions: list[str] = Field(
        description="Readable extensions allowed by the instance"
    )
    message_chars: int = Field(description="Maximum personal written turn length")
    notes_chars: int = Field(description="Maximum personal review notes length")
    retention_seconds: int = Field(
        description="Creation-anchored lifetime; 0 keeps a rehearsal until deleted"
    )
    lineage_depth: int = Field(description="Maximum inherited prefix depth")
    checkpoints_per_attempt: int = Field(description="Maximum acknowledged checkpoints")
    turns_per_attempt: int = Field(description="Maximum admitted actor, coach and research calls")
    saved_outcomes: int = Field(description="Maximum retained selections per account")
    saved_quote_chars: int = Field(description="Maximum explicitly retained citation length")
    feedback_items: int = Field(description="Maximum individually selectable observations")
    feedback_chars: int = Field(description="Maximum editable observation length")
    mail_handoff_seconds: int = Field(description="Maximum unadopted imported mail lifetime")
    mail_handoffs: int = Field(description="Maximum simultaneously readable mail compositions")
    mail_body_chars: int = Field(description="Maximum reviewed mail body length in the composer")
    poll_seconds: int = Field(description="Read-only workspace synchronization period")
    review_targets: int = Field(
        default=LANGUAGE_REVIEW_TARGETS_MAX,
        description="Language: maximum notebook entries a review conversation brings back",
    )
    language_focus_chars: int = Field(
        default=LANGUAGE_FOCUS_MAX_CHARS,
        description="Language: maximum length of what an exercise set works on",
    )
    language_answer_chars: int = Field(
        default=LANGUAGE_LINE_MAX_CHARS,
        description="Language: maximum length of one answer to an exercise item",
    )
    help_question_chars: int = Field(
        default=LANGUAGE_HELP_QUESTION_MAX_CHARS,
        description="Language: maximum length of a question asked to the coach",
    )


class TrainingWorkspace(BaseModel):
    """One owner-local screen; refresh never starts or resumes paid work."""

    server_now: datetime = Field(description="Post-lock database clock")
    practice_languages: tuple[PracticeLanguage, ...] = Field(
        default=(),
        description="Ordered conversation languages admitted for new Language Quarter practice",
    )
    can_create: bool = Field(description="Current feature capability, checked again on writes")
    actor: ModelOffer = Field(description="Native written acting slot")
    feedback: ModelOffer = Field(description="Separate native written coach slot")
    research: ResearchOffer = Field(description="Opt-in public research, billed per repetition")
    live: VoiceOffer = Field(description="Explicitly qualified native voice offer")
    unfinished_live: TrainingLiveStatus | None = Field(
        description="Native private generation still owned, even after erasure"
    )
    active_attempt_id: UUID | None = Field(
        description="Owned practising or paused attempt, the most recently started if several"
    )
    active_attempts: dict[PracticeLanguage, UUID] = Field(
        default_factory=dict,
        description="Language Quarter: the open session of each practised language",
    )
    unfinished_run: RunView | None = Field(
        description="Content-free unresolved producer, including erased attempts"
    )
    history: list[HistoryEntry] = Field(description="Current dated history page")
    history_total: int = Field(description="Exact total from the same filtered SQL statement")
    history_offset: int = Field(description="Requested row offset")
    history_limit: int = Field(description="Published page size")
    bounds: TrainingBounds = Field(description="Authoritative server bounds")
