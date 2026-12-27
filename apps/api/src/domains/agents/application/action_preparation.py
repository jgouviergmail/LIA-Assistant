"""One canonical draft envelope for reviewed application action families.

It carries until when the act can be confirmed (:func:`_validity`), which the card states and
the execution enforces. An act that loses its meaning earlier ends earlier: its preparation
lowers the bound (a reminder's first occurrence, an archive's own expiry).
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from pydantic import BaseModel, JsonValue

from src.core.config import settings
from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.domains.agents.api.run_origin import AnswerSurface, answer_surface
from src.domains.agents.application.cards.door import operation_title
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.operation_spec import ApplicationOperationSpec, OperationKind
from src.domains.agents.context.runtime_context import runtime_context_if_running
from src.domains.agents.effects.digest import payload_digest


def _validity(spec: ApplicationOperationSpec) -> timedelta:
    """How long what is prepared now can be confirmed.

    The setting's, wherever the person answers at once. By e-mail they answer when they read
    it: an act then holds at least as long as the engine keeps the question that asks for it,
    or that question would outlive what it asks. What no reply finishes — a private form, an
    upload — keeps the setting: its short validity is its protection.

    Args:
        spec: The operation prepared.

    Returns:
        Its validity, from now.
    """
    seconds = settings.application_command_ttl_seconds
    if spec.kind == OperationKind.ACTION and answer_surface() is AnswerSurface.EMAIL:
        seconds = max(seconds, settings.hitl_pending_data_ttl_seconds)
    return timedelta(seconds=seconds)


def build_action_content(
    actor_id: UUID,
    spec: ApplicationOperationSpec,
    intent: BaseModel,
    before: dict[str, JsonValue],
    after: dict[str, JsonValue],
    *,
    command_id: UUID | None = None,
) -> ApplicationActionDraftContent:
    if spec.kind not in {OperationKind.ACTION, OperationKind.SECURE_HANDOFF, OperationKind.DEVICE}:
        raise ValueError("Only reviewed action families may prepare an action draft")
    if spec.version != ApplicationActionDraftContent.model_fields["schema_version"].default:
        raise ValueError("An operation schema change requires an explicit draft migration")
    validated = spec.input_model.model_validate(intent)
    context = runtime_context_if_running()
    return ApplicationActionDraftContent(
        command_id=command_id or uuid4(),
        actor_id=actor_id,
        operation_id=spec.operation_id,
        schema_fingerprint=payload_digest(spec.input_model.model_json_schema()),
        expected_digest=payload_digest(before),
        intent=validated.model_dump(mode="json", exclude_unset=True),
        before=before,
        after=after,
        # The operation's own title (« Créer un rappel »): what the card, a
        # sequence row and a batch entry are named by (ADR-410).
        title=operation_title(spec.operation_id, context.language if context else None),
        user_timezone=context.timezone if context else DEFAULT_USER_DISPLAY_TIMEZONE,
        expires_at=datetime.now(UTC) + _validity(spec),
    )
