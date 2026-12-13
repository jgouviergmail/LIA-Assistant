"""Real drafts of application operations, built through the production preparation.

Every builder returns the JSON content a confirmation card is rendered from —
the envelope ``build_action_content`` writes, never a hand-made dict: a card is
proven on what the application really asks a person to approve. The reminders
are kept in ``Europe/Paris``; a card is read from :data:`READER_ZONE`, away from
UTC and from that zone, so a moment shown in the wrong zone cannot pass.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from datetime import UTC, date, datetime
from functools import cache
from typing import Final
from uuid import uuid4

from pydantic import BaseModel, JsonValue, TypeAdapter

from src.core.recurrence import DailyTimes, RecurrenceSpec, TimeOfDay
from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.operation_spec import ApplicationOperationSpec
from src.domains.agents.application.registry import APPLICATION_OPERATIONS
from src.domains.agents.application.reminder_create_schemas import (
    ReminderCreatePatch,
    ReminderCreateRequest,
    ReminderCreationValues,
    ReminderRecurrence,
)
from src.domains.agents.application.reminder_operations import reminder_snapshot
from src.domains.agents.application.reminder_removal_schemas import (
    ReminderDeletePatch,
    ReminderSnapshot,
)
from src.domains.agents.application.reminder_spec import (
    REMINDER_CREATE_OPERATION,
    REMINDER_DELETE_OPERATION,
    REMINDER_UPDATE_OPERATION,
)
from src.domains.agents.application.reminder_update_schemas import (
    ReminderConfigurationValues,
    ReminderUpdateChanges,
    ReminderUpdatePatch,
    ReminderUpdateValues,
)
from src.domains.agents.application.routine_create_schemas import (
    RoutineCreatePatch,
    RoutineCreateRequest,
    RoutineCreationValues,
)
from src.domains.agents.application.routine_removal_schemas import RoutineDeletePatch
from src.domains.agents.application.routine_run_schemas import RoutineRunPatch, RoutineRunValues
from src.domains.agents.application.routine_schemas import (
    RoutineSnapshot,
    RoutineStatePatch,
    RoutineStateValues,
)
from src.domains.agents.application.routine_spec import (
    ROUTINE_CREATE_OPERATION,
    ROUTINE_DELETE_OPERATION,
    ROUTINE_RUN_OPERATION,
    ROUTINE_STATE_OPERATION,
    ROUTINE_UPDATE_OPERATION,
)
from src.domains.agents.application.routine_update_schemas import (
    RoutineUpdateChanges,
    RoutineUpdatePatch,
    RoutineUpdateValues,
)
from src.domains.reminders.models import Reminder
from src.domains.reminders.schemas import ReminderUpdate
from src.domains.reminders.service import (
    once_at,
    preview_reminder_update,
    resolve_reminder_creation,
)
from src.domains.scheduled_actions.schemas import ScheduledActionCreate
from src.domains.scheduled_actions.service import validate_routine_creation
from tests.unit.domains.agents.application.cards.record_real_drafts import CORPUS

#: Where the cards of these tests are read from.
READER_ZONE = "America/New_York"
#: A JSON object, as a draft side is stored.
_JSON_OBJECT: Final = TypeAdapter(dict[str, JsonValue])
#: Where the reminders of these tests are kept.
REMINDER_ZONE = "Europe/Paris"
#: 10:03 in Paris, 04:03 in New York.
ONE_SHOT = datetime(2099, 1, 15, 9, 3, 19, tzinfo=UTC)
_NOW = datetime(2099, 1, 1, tzinfo=UTC)
_ABSENT: Final = object()
#: In ``recorded(where=…)``: the draft holds a value there, whatever it is.
SOMETHING: Final = object()


def _every_monday_at_19() -> RecurrenceSpec:
    return RecurrenceSpec(
        freq="weekly",
        anchor_date=date(2099, 1, 5),
        byweekday=(1,),
        times=DailyTimes(mode="at", at=(TimeOfDay(hour=19, minute=0),)),
    )


def _native(recurrence: RecurrenceSpec) -> ReminderRecurrence:
    return ReminderRecurrence.model_validate(recurrence.model_dump(mode="json"))


def prepared(envelope: ApplicationActionDraftContent) -> dict[str, object]:
    """The envelope as production writes it for a person living in :data:`READER_ZONE`.

    ``build_action_content`` reads the person's zone from the run's context,
    which a unit test has none of; production always has one.
    """
    return envelope.model_copy(update={"user_timezone": READER_ZONE}).model_dump(mode="json")


def reminder_creation(*, weekly: bool = False) -> dict[str, object]:
    """A reminder to create: one shot on 15 January, or every Monday at 19:00 (Paris)."""
    identity = uuid4()
    request = ReminderCreateRequest(
        content="Appeler le dentiste",
        original_message="rappelle-moi d'appeler le dentiste",
        trigger_at=None if weekly else ONE_SHOT,
        recurrence=_native(_every_monday_at_19()) if weekly else None,
    )
    arming = resolve_reminder_creation(request, REMINDER_ZONE, now=_NOW)
    patch = ReminderCreatePatch(
        reminder_to_create=ReminderCreationValues(
            id=identity,
            configuration=request,
            user_timezone=REMINDER_ZONE,
            trigger_at=arming.trigger_at,
            recurrence=_native(arming.recurrence),
        )
    )
    return prepared(
        build_action_content(
            uuid4(),
            REMINDER_CREATE_OPERATION,
            patch,
            {"reminder_to_create": None},
            patch.model_dump(mode="json", exclude_unset=True),
            command_id=identity,
        )
    )


def _stored_reminder(*, weekly: bool) -> Reminder:
    recurrence = _every_monday_at_19() if weekly else once_at(ONE_SHOT, REMINDER_ZONE)
    return Reminder(
        id=uuid4(),
        user_id=uuid4(),
        content="Appeler le dentiste",
        original_message="rappelle-moi d'appeler le dentiste",
        trigger_at=datetime(2099, 1, 5, 18, 0, tzinfo=UTC) if weekly else ONE_SHOT,
        user_timezone=REMINDER_ZONE,
        recurrence=recurrence.model_dump(mode="json"),
        created_at=_NOW,
    )


def reminder_update(changes: ReminderUpdateChanges, *, weekly: bool = False) -> dict[str, object]:
    """A stored reminder (one shot, or every Monday) and the changes asked of it."""
    row = _stored_reminder(weekly=weekly)
    before = ReminderUpdateValues(
        expected=reminder_snapshot(row),
        requested_timezone=READER_ZONE,
        changes=changes,
        configuration=ReminderConfigurationValues.of(
            preview_reminder_update(row, ReminderUpdate(), READER_ZONE, now=_NOW)
        ),
    )
    after = before.model_copy(
        update={
            "configuration": ReminderConfigurationValues.of(
                preview_reminder_update(row, changes, READER_ZONE, now=_NOW)
            )
        }
    )
    desired = ReminderUpdatePatch(reminder_configuration=after)
    return prepared(
        build_action_content(
            row.user_id,
            REMINDER_UPDATE_OPERATION,
            desired,
            ReminderUpdatePatch(reminder_configuration=before).model_dump(
                mode="json", exclude_unset=True
            ),
            desired.model_dump(mode="json", exclude_unset=True),
        )
    )


def reminder_removal(*, weekly: bool = False) -> dict[str, object]:
    """A stored reminder to delete: one shot, or every Monday at 19:00 (Paris)."""
    recurrence = _every_monday_at_19() if weekly else once_at(ONE_SHOT, REMINDER_ZONE)
    patch = ReminderDeletePatch(
        reminder_to_delete=ReminderSnapshot(
            id=uuid4(),
            content="Appeler le dentiste",
            trigger_at=datetime(2099, 1, 5, 18, 0, tzinfo=UTC) if weekly else ONE_SHOT,
            user_timezone=REMINDER_ZONE,
            recurrence=_native(recurrence),
            created_at=_NOW,
            configuration_digest="d" * 64,
            card_selection=None,
        )
    )
    return prepared(
        build_action_content(
            uuid4(),
            REMINDER_DELETE_OPERATION,
            patch,
            patch.model_dump(mode="json"),
            {"reminder_to_delete": None},
        )
    )


def reminder_rhythm_change() -> dict[str, object]:
    """A reminder of every Monday moved to every Tuesday."""
    every_tuesday = _native(_every_monday_at_19().model_copy(update={"byweekday": (2,)}))
    return reminder_update(ReminderUpdateChanges(recurrence=every_tuesday), weekly=True)


def settings_patch(
    operation_id: str, before: Mapping[str, object], after: Mapping[str, object]
) -> dict[str, object]:
    """A flat settings patch: what the named settings hold, and what they are set to.

    Both sides are validated as JSON, as the preparation stores them.
    """
    spec: ApplicationOperationSpec = APPLICATION_OPERATIONS.get(operation_id)
    held = _JSON_OBJECT.validate_python(dict(before))
    wanted = _JSON_OBJECT.validate_python(dict(after))
    intent: BaseModel = spec.input_model.model_validate(wanted)
    return prepared(build_action_content(uuid4(), spec, intent, held, wanted))


def _routine_configuration(fields: Mapping[str, object]) -> RoutineCreateRequest:
    """A routine's whole configuration, every setting explicit — as the preparation freezes it."""
    asked = RoutineCreateRequest.model_validate(dict(fields))
    return RoutineCreateRequest.model_validate(asked.model_dump(mode="json"))


def _routine_snapshot(title: str, *, enabled: bool = True) -> RoutineSnapshot:
    return RoutineSnapshot(id=uuid4(), title=title, enabled=enabled, configuration_digest="d" * 64)


def routine_creation(**fields: object) -> dict[str, object]:
    """A routine to create, kept in :data:`REMINDER_ZONE`."""
    configuration = _routine_configuration(fields)
    validate_routine_creation(
        ScheduledActionCreate.model_validate(configuration.model_dump(mode="json")), REMINDER_ZONE
    )
    identity = uuid4()
    patch = RoutineCreatePatch(
        routine_to_create=RoutineCreationValues(
            id=identity, user_timezone=REMINDER_ZONE, configuration=configuration
        )
    )
    return prepared(
        build_action_content(
            uuid4(),
            ROUTINE_CREATE_OPERATION,
            patch,
            {"routine_to_create": None},
            patch.model_dump(mode="json"),
            command_id=identity,
        )
    )


def routine_run(
    fields: Mapping[str, object], preapproval: tuple[str, ...] = ()
) -> dict[str, object]:
    """A stored routine to run now, and the MCP servers it confirms for itself."""
    configuration = _routine_configuration(fields)
    patch = RoutineRunPatch(
        routine_to_run=RoutineRunValues(
            expected=_routine_snapshot(configuration.title),
            user_timezone=REMINDER_ZONE,
            configuration=configuration,
            mcp_preapproval=preapproval,
        )
    )
    return prepared(
        build_action_content(
            uuid4(),
            ROUTINE_RUN_OPERATION,
            patch,
            {"routine_to_run": None},
            patch.model_dump(mode="json", exclude_unset=True),
        )
    )


def routine_update(
    stored: Mapping[str, object],
    changes: Mapping[str, object],
    *,
    enabled: tuple[bool, bool] = (True, True),
    preapproval: tuple[str, ...] = (),
) -> dict[str, object]:
    """A stored routine, the changes asked of it, and how it stands after them."""
    previous = RoutineUpdateValues(
        expected=_routine_snapshot(str(stored["title"]), enabled=enabled[0]),
        user_timezone=REMINDER_ZONE,
        enabled=enabled[0],
        configuration=_routine_configuration(stored),
        changes=RoutineUpdateChanges.model_validate(dict(changes)),
        mcp_preapproval=preapproval,
    )
    resulting = {**stored, **changes}
    if resulting.get("trigger_kind") != "time":
        # A routine that leaves its schedule for another clock keeps none (the
        # service's ``preview_configuration`` applies the same trigger rule).
        resulting.pop("recurrence", None)
    desired = previous.model_copy(
        update={"configuration": _routine_configuration(resulting), "enabled": enabled[1]}
    )
    before = RoutineUpdatePatch(routine_configuration=previous)
    after = RoutineUpdatePatch(routine_configuration=desired)
    return prepared(
        build_action_content(
            uuid4(),
            ROUTINE_UPDATE_OPERATION,
            after,
            before.model_dump(mode="json", exclude_unset=True),
            after.model_dump(mode="json", exclude_unset=True),
        )
    )


def routine_switch(
    title: str, *, enabled: bool, preapproval: tuple[str, ...] = ()
) -> dict[str, object]:
    """A stored routine switched on (``enabled``) or paused."""
    snapshot = _routine_snapshot(title, enabled=not enabled)
    before = RoutineStatePatch(
        routine_state=RoutineStateValues(
            expected=snapshot, enabled=not enabled, mcp_preapproval=preapproval
        )
    )
    after = RoutineStatePatch(
        routine_state=RoutineStateValues(
            expected=snapshot, enabled=enabled, mcp_preapproval=preapproval
        )
    )
    return prepared(
        build_action_content(
            uuid4(),
            ROUTINE_STATE_OPERATION,
            after,
            before.model_dump(mode="json"),
            after.model_dump(mode="json"),
        )
    )


def routine_removal(title: str) -> dict[str, object]:
    """A stored routine to delete."""
    patch = RoutineDeletePatch(routine_to_delete=_routine_snapshot(title))
    return prepared(
        build_action_content(
            uuid4(),
            ROUTINE_DELETE_OPERATION,
            patch,
            patch.model_dump(mode="json"),
            {"routine_to_delete": None},
        )
    )


#: A routine read every morning at 09:00 where it is kept (Paris).
EVERY_MORNING: Final[Mapping[str, object]] = {
    "freq": "daily",
    "anchor_date": "2099-01-05",
    "times": {"mode": "at", "at": [{"hour": 9, "minute": 0}]},
}
#: A routine of each way to start, and of each condition a card words differently.
ROUTINE_SHAPES: Final[Mapping[str, Mapping[str, object]]] = {
    "time": {"trigger_kind": "time", "recurrence": EVERY_MORNING},
    "webhook": {"trigger_kind": "webhook"},
    "mail": {
        "trigger_kind": "condition",
        "condition_config": {"type": "mail_match", "query": "facture"},
    },
    "weather": {
        "trigger_kind": "condition",
        "condition_config": {"type": "weather_change", "kinds": ["snow", "rain"]},
    },
    "page": {
        "trigger_kind": "condition",
        "condition_config": {
            "type": "page_change",
            "url": "https://example.com/prix",
            "contains": "€",
            "until": "2099-03-01",
        },
    },
    "health": {
        "trigger_kind": "condition",
        "condition_config": {
            "type": "health_threshold",
            "metric": "steps",
            "direction": "above",
            "value": 8000,
        },
    },
    "calendar": {
        "trigger_kind": "condition",
        "condition_config": {"type": "calendar_event", "query": "dentiste", "within_hours": 6},
    },
    "birthday": {
        "trigger_kind": "condition",
        "condition_config": {"type": "birthday_upcoming", "within_days": 2},
    },
}


def routine_of(shape: str, **fields: object) -> dict[str, object]:
    """The fields of a routine of one of :data:`ROUTINE_SHAPES`, named and instructed."""
    return {
        "title": "Veille",
        "action_prompt": "Fais-moi un point.",
        **ROUTINE_SHAPES[shape],
        **fields,
    }


@cache
def recorded_corpus() -> dict[str, list[dict[str, object]]]:
    corpus: dict[str, list[dict[str, object]]] = json.loads(CORPUS.read_text(encoding="utf-8"))
    return corpus


def _at(tree: object, path: str) -> object:
    for name in path.split("."):
        if not isinstance(tree, dict) or name not in tree:
            return _ABSENT
        tree = tree[name]
    return tree


def recorded(operation_id: str, where: Mapping[str, object] | None = None) -> dict[str, object]:
    """One real draft of the recorded corpus, as production built it (a copy).

    Args:
        operation_id: The operation.
        where: Values the draft must hold, by path from the envelope's root
            (``after.memory_pin.pinned``) — :data:`SOMETHING` for any value;
            the first recorded draft otherwise.

    Returns:
        The draft's content.

    Raises:
        LookupError: The corpus records no such draft: build it (``reshaped``),
            or record it (``record_real_drafts``).
    """
    for content in recorded_corpus().get(operation_id, []):
        if all(_holds(_at(content, path), value) for path, value in (where or {}).items()):
            return copy.deepcopy(content)
    raise LookupError(f"No recorded draft of {operation_id} holds {where}")


def _holds(found: object, wanted: object) -> bool:
    if wanted is SOMETHING:
        return found is not None and found is not _ABSENT
    return found == wanted


def reshaped(content: dict[str, object], values: Mapping[str, object]) -> dict[str, object]:
    """A real draft with some of its values replaced: a case the corpus does not record.

    The result is still judged by the application (``_preview_draft`` refuses
    an envelope whose sides or command disagree), so a careless reshaping gets
    the « unavailable » card, never a false proof.

    Args:
        content: A real draft.
        values: The values to set, by path from the envelope's root — every
            side that states one (``before…``, ``after…``, ``intent…``).

    Returns:
        A copy with those values set.
    """
    shaped = copy.deepcopy(content)
    for path, value in values.items():
        *parents, leaf = path.split(".")
        node: object = shaped
        for name in parents:
            assert isinstance(node, dict), path
            node = node[name]
        assert isinstance(node, dict), path
        node[leaf] = value
    return shaped


def with_values(
    content: dict[str, object],
    root: str,
    values: Mapping[str, object],
    *,
    sides: tuple[str, ...],
) -> dict[str, object]:
    """A real draft whose thing holds the values a test states.

    The corpus is re-recorded as the tests that build it change: a test that
    asserts words sets them itself, on a real envelope, rather than depend on
    which free text the corpus happens to hold.

    Args:
        content: A real draft.
        root: Path of the thing, from the root of each side.
        values: The thing's fields to set.
        sides: The sides that state them (``before``, ``after``, ``intent``).

    Returns:
        A copy with those values set.
    """
    return reshaped(
        content,
        {f"{side}.{root}.{name}": value for side in sides for name, value in values.items()},
    )
