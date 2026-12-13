"""The notification grid is a current-account read and a reversible change (ADR-406)."""

from src.domains.agents.application.notification_preference_schemas import (
    NotificationGridProjection,
    NotificationPreferencesPatch,
)
from src.domains.agents.application.operation_spec import (
    ApplicationEmptyRead,
    ApplicationOperationSpec,
    OperationKind,
)
from src.domains.agents.application.outcomes import ApplicationExecutionOutcome

NOTIFICATION_PREFERENCES_READ_OPERATION = ApplicationOperationSpec(
    operation_id="notification_preferences.read",
    tool_name="get_lia_notification_preferences_tool",
    sections=("notifications",),
    input_model=ApplicationEmptyRead,
    output_model=NotificationGridProjection,
    kind=OperationKind.READ,
)
NOTIFICATION_PREFERENCES_UPDATE_OPERATION = ApplicationOperationSpec(
    operation_id="notification_preferences.update",
    tool_name="update_lia_notification_preferences_tool",
    sections=("notifications",),
    input_model=NotificationPreferencesPatch,
    output_model=ApplicationExecutionOutcome,
    kind=OperationKind.ACTION,
)
