"""The meeting drafts no test builds, through the production schemas (ADR-410).

Every action of a recording tab's recorder, from the phase it is allowed in
(``recording_action_allowed``), and a minutes template created with a purpose
of its own — each sealed by the factory, both sides written by the operation's
own ``*_states``.
"""

from __future__ import annotations

from typing import Final, get_args
from uuid import uuid4

from src.core.application_device_snapshot import RecordingPhase
from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.meeting_template_schemas import (
    TemplateCreatePatch,
    template_creation_states,
)
from src.domains.agents.application.meeting_template_spec import TEMPLATE_CREATE_OPERATION
from src.domains.agents.application.recording_device_schemas import (
    RecordingAction,
    RecordingDeviceIntent,
    RecordingDevicePatch,
    recording_states,
)
from src.domains.agents.application.recording_device_spec import RECORDING_DEVICE_OPERATION
from tests.unit.domains.agents.application.cards.drafts import prepared, recorded

__all__ = ["RECORDER_ACTIONS", "recorder_action", "template_with_a_description"]

#: Every action a recorder knows.
RECORDER_ACTIONS: Final[tuple[RecordingAction, ...]] = get_args(RecordingAction)
#: A phase each action is allowed in (``recording_device_schemas._PHASES``).
_ALLOWED_FROM: Final[dict[RecordingAction, RecordingPhase]] = {
    "start": "idle",
    "stop": "recording",
    "resume": "interrupted",
    "finalize_with_gaps": "interrupted",
    "discard": "recording",
}


def recorder_action(action: RecordingAction) -> dict[str, object]:
    """One action of this tab's recorder, from a phase it is allowed in."""
    intent = RecordingDeviceIntent(
        action=action,
        phase=_ALLOWED_FROM[action],
        meeting_id=None if action == "start" else uuid4(),
    )
    before, after = recording_states(intent)
    return prepared(
        build_action_content(
            uuid4(),
            RECORDING_DEVICE_OPERATION,
            RecordingDevicePatch(device_recording=intent),
            before,
            after,
        )
    )


def template_with_a_description(description: str) -> dict[str, object]:
    """A minutes template created with a purpose of its own (``meeting_template``)."""
    intent = recorded("meeting_template.create")["intent"]
    selected = TemplateCreatePatch.model_validate(intent).meeting_template_create
    values = {**selected.expected.values, "description": description}
    creation = selected.model_copy(
        update={
            "request": selected.request.model_copy(update={"description": description}),
            "expected": selected.expected.model_copy(update={"values": values}),
        }
    )
    before, after = template_creation_states(creation)
    return prepared(
        build_action_content(
            uuid4(),
            TEMPLATE_CREATE_OPERATION,
            TemplateCreatePatch(meeting_template_create=creation),
            before,
            after,
        )
    )
