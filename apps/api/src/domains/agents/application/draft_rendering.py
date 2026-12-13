"""An application draft, validated before its card is drawn, and named in one line (ADR-410).

The validation stays whole: an operation of the right kind, an intent its schema
reads, sides the operation itself would write. The card is the declared one
(``cards``), never a dump of the envelope.
"""

from collections.abc import Callable

import structlog
from pydantic import ValidationError

from src.domains.agents.application.cards.door import card_lines, operation_summary_key
from src.domains.agents.application.cards.registry import OPERATION_VIEWS
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.habit_action_schemas import canonical_habit
from src.domains.agents.application.habit_forgetting import canonical_habit_forgetting
from src.domains.agents.application.habit_recompute import canonical_habit_recompute
from src.domains.agents.application.ingestion_rendering import INGESTION_CANONICAL
from src.domains.agents.application.interest_reactivation_schemas import (
    canonical_interest_reactivation,
)
from src.domains.agents.application.journal_consolidation_schemas import (
    canonical_journal_consolidation,
)
from src.domains.agents.application.journal_feedback_schemas import canonical_journal_feedback
from src.domains.agents.application.journal_removal import canonical_journal_removal
from src.domains.agents.application.journal_update import canonical_journal_update
from src.domains.agents.application.management_rendering import (
    MANAGEMENT_CANONICAL,
)
from src.domains.agents.application.open_loop_action_schemas import canonical_open_loop
from src.domains.agents.application.operation_spec import OperationKind
from src.domains.agents.application.phone_number_schemas import PhoneNumberCommandValues
from src.domains.agents.application.psyche_reset import canonical_psyche_reset
from src.domains.agents.application.psyche_summary import canonical_psyche_summary
from src.domains.agents.application.registry import APPLICATION_OPERATIONS
from src.domains.agents.application.writing_style_forgetting import (
    canonical_writing_style_forgetting,
)
from src.domains.agents.application.writing_style_learning import (
    canonical_writing_style_learning,
)
from src.domains.agents.drafts.card_spec import Note, PreviewLine

logger = structlog.get_logger(__name__)

_UNLINK_FIELDS = {
    "interests.delete_all": "interests_to_delete",
    "interests.delete": "interest_to_delete",
    "memories.delete_all": "memories_to_delete",
    "memories.delete": "memory_to_delete",
    "reminder.delete": "reminder_to_delete",
    "weather_alert_rule.delete": "weather_alert_rule_to_delete",
    "routine.delete": "routine_to_delete",
    "device_sessions.revoke_others": "other_sessions_to_revoke",
    "device_session.revoke": "session_to_revoke",
    "channel_binding.unlink": "channel_binding",
    "connector_connection.unlink": "connector_to_disconnect",
    "notification_device.remove": "notification_device_to_remove",
}
_EDITABLE_NESTED_FIELDS = {
    "interests.update": ("interest_configuration", "configuration"),
    "memories.update": ("memory_configuration", "configuration"),
    "memories.pin": ("memory_pin", "pinned"),
    "routine_state.update": ("routine_state", "enabled"),
    "phone_number.update": ("phone_number", "number"),
    "phone_preferences.update": ("phone_preferences", "values"),
    "live_connector_preferences.update": ("live_connector_settings", "settings"),
    "live_preferences.update": ("live_reflexes", "values"),
    "shared_mcp_preferences.update": ("shared_mcp_server", "enabled_for_user"),
}
_STRUCTURED_OPERATIONS = frozenset(
    {
        "proactive_discussions.update",
        "discussion_context.use",
        "discussion_context.purge",
        "discussion_context.rebuild",
        *INGESTION_CANONICAL,
        *MANAGEMENT_CANONICAL,
        "relation_settings.update",
        "journal_portrait.feedback",
        "journals.consolidate",
        "journal_entries.update",
        "journal_entries.create",
        "journal_entries.delete",
        "psyche.reset",
        "psyche.summary",
        "habits.recompute",
        "habits.forget",
        "writing_style.learn",
        "writing_style.forget",
        "habits.status",
        "habits.delete",
        "open_loops.update",
        "open_loops.close",
        "interests.export",
        "memories.export",
        "journals.export",
        "interests.reactivate",
        "interests.feedback",
        "interests.create",
        "interests.delete_all",
        "interests.delete",
        "interests.update",
        "memories.create",
        "memories.update",
        "memories.delete",
        "memories.delete_all",
        "memories.pin",
        "account_export.download",
        "routine.delete",
        "routine.create",
        "reminder.create",
        "reminder.delete",
        "reminder.update",
        "weather_alert_rule.create",
        "weather_alert_rule.update",
        "weather_alert_rule.delete",
        "routine.update",
        "routine.execute",
        "routine_state.update",
        "channel_binding.update",
        "channel_binding.unlink",
        "connector_connection.unlink",
        "notification_device.remove",
        "connector_preferences.update",
        "shared_mcp_preferences.update",
        "layout_preferences.update",
        "home_location.update",
        "heartbeat_preferences.update",
        "live_preferences.update",
        "live_connector_preferences.update",
        "phone_preferences.update",
        "phone_number.update",
        "device_session.revoke",
        "device_sessions.revoke_others",
    }
)


def _preview_draft(content: dict[str, object]) -> ApplicationActionDraftContent:
    draft = ApplicationActionDraftContent.model_validate(content)
    spec = APPLICATION_OPERATIONS.get(draft.operation_id)
    if spec.kind not in {OperationKind.ACTION, OperationKind.SECURE_HANDOFF, OperationKind.DEVICE}:
        raise ValueError("Operation cannot produce an action preview")
    spec.input_model.model_validate(draft.intent)
    if not _canonical_after(draft) or draft.before.keys() != draft.after.keys():
        raise ValueError("Inconsistent preview")
    if draft.operation_id not in _STRUCTURED_OPERATIONS and any(
        isinstance(value, dict | list) for value in draft.before.values()
    ):
        raise ValueError("Unexpected structured preview")
    return draft


def render_application_preview(
    content: dict[str, object], labels: dict[str, str], format_dt: Callable[[str | None], str]
) -> list[PreviewLine]:
    """The lines of the card a person confirms for one application operation.

    ADR-410: every operation's card is declared and read by the one engine; a
    draft that fails its validation, or names no declared card, is said
    unavailable.
    """
    try:
        draft = _preview_draft(content)
    except ValidationError, ValueError, KeyError:
        return [Note(text=labels["application_unavailable"])]
    if (view := OPERATION_VIEWS.get(draft.operation_id)) is not None:
        return card_lines(view, draft, labels, format_dt)
    # Every operation that can ask declares its card, and the boot refuses one
    # that does not (``cards.completeness``): reaching here is a defect, said
    # unavailable to the person, never a dump of the envelope.
    logger.error("application_card_undeclared", operation_id=draft.operation_id)
    return [Note(text=labels["application_unavailable"])]


_CANONICAL_OPERATIONS = {
    **INGESTION_CANONICAL,
    **MANAGEMENT_CANONICAL,
    "journal_portrait.feedback": canonical_journal_feedback,
    "journals.consolidate": canonical_journal_consolidation,
    "journal_entries.update": canonical_journal_update,
    "journal_entries.delete": canonical_journal_removal,
    "psyche.reset": canonical_psyche_reset,
    "psyche.summary": canonical_psyche_summary,
    "habits.recompute": canonical_habit_recompute,
    "habits.forget": canonical_habit_forgetting,
    "writing_style.learn": canonical_writing_style_learning,
    "writing_style.forget": canonical_writing_style_forgetting,
    "habits.status": canonical_habit,
    "habits.delete": canonical_habit,
    "open_loops.update": canonical_open_loop,
    "open_loops.close": canonical_open_loop,
    "interests.reactivate": canonical_interest_reactivation,
}


def _canonical_after(draft: ApplicationActionDraftContent) -> bool:
    if validator := _CANONICAL_OPERATIONS.get(draft.operation_id):
        return validator(draft)
    if draft.operation_id == "phone_number.update":
        previous_number = PhoneNumberCommandValues.model_validate(draft.before.get("phone_number"))
        if previous_number.number != previous_number.expected.values.phone_number:
            return False
    if not _unchanged_snapshot(draft):
        return False
    if draft.operation_id in _UNLINK_FIELDS:
        return draft.intent == draft.before and draft.after == {
            _UNLINK_FIELDS[draft.operation_id]: None
        }
    return draft.after == draft.intent


def _unchanged_snapshot(draft: ApplicationActionDraftContent) -> bool:
    contract = _EDITABLE_NESTED_FIELDS.get(draft.operation_id)
    if contract is None:
        return True
    field, editable = contract
    before = draft.before.get(field)
    after = draft.after.get(field)
    if not isinstance(before, dict) or not isinstance(after, dict):
        return False
    return {key: value for key, value in before.items() if key != editable} == {
        key: value for key, value in after.items() if key != editable
    }


def summarize_application_action(
    content: dict[str, object], format_dt: Callable[[str | None], str]
) -> tuple[str, dict[str, str]]:
    """Name an application draft by its operation (« Créer un rappel »), in one line."""
    return operation_summary_key(content.get("operation_id")), {}
