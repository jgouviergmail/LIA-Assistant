"""The corpus a declared card is held to: every real draft, recorded or built (ADR-410).

A view is only as true as the envelopes it was read against. Two sources:

- the envelopes the contract and integration tests build through the
  production preparation, recorded in ``real_drafts.json``
  (``record_real_drafts``);
- the shapes no test builds — a value set nowhere else, a state reached only
  by a person — built here through the same schemas and the same factory
  (``build_action_content``), with the service rules they rest on named.

``test_declarations_are_tight`` refuses a fact no draft says, a consequence none
triggers, a hidden path none needs — and a declared operation that brings no
draft at all.
"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Final
from uuid import uuid4

from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.habit_action_schemas import (
    HabitDeletePatch,
    HabitStatusChange,
    HabitStatusPatch,
    HabitStatusValues,
    habit_after,
)
from src.domains.agents.application.habit_spec import (
    HABIT_DELETE_OPERATION,
    HABIT_STATUS_OPERATION,
)
from src.domains.agents.application.journal_consolidation_schemas import (
    JournalConsolidationScope,
)
from src.domains.agents.application.journal_feedback_schemas import (
    JournalFeedbackPatch,
    JournalFeedbackRequest,
    JournalFeedbackValues,
    feedback_public_scope,
)
from src.domains.agents.application.journal_feedback_spec import JOURNAL_FEEDBACK_OPERATION
from src.domains.agents.application.journal_update_schemas import (
    JournalUpdateChanges,
    JournalUpdatePatch,
    JournalUpdateValues,
)
from src.domains.agents.application.journal_update_spec import JOURNAL_UPDATE_OPERATION
from src.domains.agents.application.memory_create_schemas import (
    MemoryCreateConfiguration,
    MemoryCreatePatch,
    MemoryCreationValues,
)
from src.domains.agents.application.memory_import import import_draft
from src.domains.agents.application.memory_import_schemas import (
    MemoryImportInput,
    MemoryImportSnapshot,
)
from src.domains.agents.application.memory_spec import MEMORY_CREATE_OPERATION
from src.domains.agents.application.reminder_update_schemas import ReminderUpdateChanges
from src.domains.agents.application.weather_alert_schemas import (
    WeatherAlertRuleConfiguration,
    WeatherAlertRuleCreatePatch,
    WeatherAlertRuleCreation,
    WeatherAlertRuleSnapshot,
    WeatherAlertRuleUpdatePatch,
)
from src.domains.agents.application.weather_alert_spec import (
    WEATHER_ALERT_RULE_CREATE_OPERATION,
    WEATHER_ALERT_RULE_UPDATE_OPERATION,
)
from src.domains.habits.management_commands import ManagedHabit
from src.domains.journals.removal_snapshot import JournalRemovalSnapshot
from src.domains.journals.schemas import JournalEntryResponse
from src.domains.memories.protection import PINNED_AT_CREATION
from tests.unit.domains.agents.application.cards.corpus_composio import (
    built_composio_drafts,
)
from tests.unit.domains.agents.application.cards.corpus_connections import built_connection_drafts
from tests.unit.domains.agents.application.cards.corpus_files import (
    archive_with_a_missing_file,
    deletion_of_a_synced_document,
    export_ready_to_download,
    image_shared_in_a_conversation,
    kept_answer_to_download,
    move_with_a_missing_file,
)
from tests.unit.domains.agents.application.cards.corpus_meetings import (
    RECORDER_ACTIONS,
    recorder_action,
    template_with_a_description,
)
from tests.unit.domains.agents.application.cards.corpus_personal import (
    new_phone_number,
    sms_of_a_week,
    sms_token_revoked_twice,
    unreadable_number,
)
from tests.unit.domains.agents.application.cards.corpus_skills import (
    library_update_with_a_script,
    plugin_that_describes_itself,
    proposed_skill_install,
)
from tests.unit.domains.agents.application.cards.corpus_tickets import built_ticket_drafts
from tests.unit.domains.agents.application.cards.corpus_work import (
    context_item_use,
    context_purge_of,
    context_rebuild_of,
    discussion_settings,
    discussion_sources,
)
from tests.unit.domains.agents.application.cards.drafts import (
    ROUTINE_SHAPES,
    prepared,
    recorded_corpus,
    reminder_creation,
    reminder_removal,
    reminder_rhythm_change,
    reminder_update,
    routine_creation,
    routine_of,
    routine_removal,
    routine_run,
    routine_switch,
    routine_update,
    settings_patch,
)

_SOME_DAY: Final = datetime(2099, 1, 1, tzinfo=UTC)
#: A weather alert rule: frost at dawn, anywhere the person is.
_FROST: Final[Mapping[str, object]] = {
    "name": "Gel matinal",
    "metric": "temperature",
    "operator": "lte",
    "threshold": 0.0,
    "window": "next_24h",
    "place": "all",
    "severity": "warning",
    "enabled": True,
}
#: The fields of a stored journal entry the built updates start from.
_ENTRY: Final[Mapping[str, object]] = {
    "theme": "learnings",
    "title": "Réunion d’équipe",
    "content": "Le ton direct passe mieux.",
    "mood": "reflective",
    "status": "active",
    "source": "conversation",
    "personality_code": None,
    "injection_count": 0,
    "confidence": "medium",
    "evidence_count": 5,
    "contradiction_count": 2,
    "revision": 3,
    "level": "L1",
}


def habit_status(kind: str, key: str, status: str) -> dict[str, object]:
    """A learned habit whose status the person changes (``habit_actions``)."""
    expected = _habit(kind, key)
    change = HabitStatusChange(status=status)
    return prepared(
        build_action_content(
            uuid4(),
            HABIT_STATUS_OPERATION,
            HabitStatusPatch(habit=HabitStatusValues(expected=expected, status=change)),
            {"habit": expected.model_dump(mode="json")},
            habit_after(expected, change),
        )
    )


def habit_removal(kind: str, key: str) -> dict[str, object]:
    """A learned habit the person deletes (``habit_actions``)."""
    expected = _habit(kind, key)
    return prepared(
        build_action_content(
            uuid4(),
            HABIT_DELETE_OPERATION,
            HabitDeletePatch(habit=expected),
            {"habit": expected.model_dump(mode="json")},
            habit_after(expected, None),
        )
    )


def _habit(kind: str, key: str) -> ManagedHabit:
    return ManagedHabit(
        id=uuid4(),
        kind=kind,
        key=key,
        payload={"version": 1},
        status="active",
        positive_signals=2,
        negative_signals=0,
        last_observed_at=_SOME_DAY,
        created_at=_SOME_DAY,
    )


def journal_entry_update(changes: Mapping[str, object]) -> dict[str, object]:
    """A stored entry (:data:`_ENTRY`) and the projection a manual change leads to.

    The projection follows ``journals.manual_update_projection``: a new text or
    level is a new revision (``_retire_validation``), its evidence counted
    again from nothing and its confidence back to « medium ».
    """
    entry = JournalEntryResponse.model_validate(
        {
            **_ENTRY,
            "id": uuid4(),
            "char_count": len(str(_ENTRY["content"])),
            "created_at": _SOME_DAY,
            "updated_at": _SOME_DAY,
        }
    )
    previous = entry.model_dump(
        mode="json", exclude={"updated_at", "injection_count", "last_injected_at"}
    )
    values = dict(changes)
    if "content" in values:
        values["char_count"] = len(str(values["content"]))
    if "content" in values or "level" in values:
        revision = previous["revision"]
        assert isinstance(revision, int)
        values.update(
            revision=revision + 1, evidence_count=0, contradiction_count=0, confidence="medium"
        )
    projected = {**previous, **values}
    expected = JournalRemovalSnapshot(
        entry_id=entry.id,
        entries=1,
        evidence_events=0,
        total_chars=entry.char_count,
        entry=entry,
        digest="d" * 64,
    )
    patch = JournalUpdatePatch(
        journal_configuration=JournalUpdateValues(
            expected=expected,
            changes=JournalUpdateChanges.model_validate(dict(changes)),
            projected=projected,
            invalidates_portrait=True,
        )
    )
    return prepared(
        build_action_content(
            uuid4(),
            JOURNAL_UPDATE_OPERATION,
            patch,
            {"journal_entry": previous},
            {"journal_entry": projected},
        )
    )


def journal_correction(comment: str, highlighted: str | None) -> dict[str, object]:
    """A correction of the portrait, a passage of it highlighted or not (``journal_feedback``)."""
    scope = JournalConsolidationScope(
        corpus=JournalRemovalSnapshot(
            entry_id=None, entries=12, evidence_events=3, total_chars=900, digest="a" * 64
        ),
        source_digest="b" * 64,
        configuration={"journals_enabled": True, "journal_consolidation_with_history": True},
    )
    values = JournalFeedbackValues(
        request=JournalFeedbackRequest(comment=comment, highlighted_section=highlighted),
        expected=scope,
    )
    public = feedback_public_scope(values)
    return prepared(
        build_action_content(
            uuid4(),
            JOURNAL_FEEDBACK_OPERATION,
            JournalFeedbackPatch(journal_feedback=values),
            {"journal_feedback": public},
            {"journal_feedback": {**public, "requested": True}},
        )
    )


def memory_creation(**configuration: object) -> dict[str, object]:
    """A memory to create, as ``memory_creation`` freezes it (every field explicit)."""
    asked = MemoryCreateConfiguration.model_validate(dict(configuration))
    identity = uuid4()
    patch = MemoryCreatePatch(
        memory_to_create=MemoryCreationValues(
            id=identity,
            configuration=MemoryCreateConfiguration.model_validate(asked.model_dump()),
            pinned=PINNED_AT_CREATION,
        )
    )
    return prepared(
        build_action_content(
            uuid4(),
            MEMORY_CREATE_OPERATION,
            patch,
            {"memory_to_create": None},
            patch.model_dump(mode="json"),
            command_id=identity,
        )
    )


def memory_import(
    *, new: int, already_present: int, duplicates: int, invalid: int
) -> dict[str, object]:
    """An export to import and its counts, through the production proposal (``import_draft``)."""
    snapshot = MemoryImportSnapshot(
        request=MemoryImportInput(file_name="souvenirs.csv"),
        attachment_id=uuid4(),
        file_name="souvenirs.csv",
        total=new + already_present + duplicates + invalid,
        new=new,
        already_present=already_present,
        duplicates=duplicates,
        invalid=invalid,
        file_digest="e" * 64,
    )
    return prepared(import_draft(uuid4(), snapshot))


def weather_rule_creation(**configuration: object) -> dict[str, object]:
    """A weather alert rule to create (``weather_alerts.prepare_weather_alert_rule_creation``)."""
    identity = uuid4()
    patch = WeatherAlertRuleCreatePatch(
        weather_alert_rule_to_create=WeatherAlertRuleCreation(
            id=identity,
            configuration=WeatherAlertRuleConfiguration.model_validate(dict(configuration)),
        )
    )
    return prepared(
        build_action_content(
            uuid4(),
            WEATHER_ALERT_RULE_CREATE_OPERATION,
            patch,
            {"weather_alert_rule_to_create": None},
            patch.model_dump(mode="json", exclude_unset=True),
            command_id=identity,
        )
    )


def weather_rule_update(stored: Mapping[str, object], **changes: object) -> dict[str, object]:
    """A stored weather alert rule as it will read once changed (``weather_alerts``)."""
    before = WeatherAlertRuleSnapshot.model_validate(
        {**stored, "id": str(uuid4()), "updated_at": _SOME_DAY.isoformat()}
    )
    after = WeatherAlertRuleSnapshot.model_validate({**before.model_dump(mode="json"), **changes})
    patch = WeatherAlertRuleUpdatePatch(weather_alert_rule=after)
    return prepared(
        build_action_content(
            uuid4(),
            WEATHER_ALERT_RULE_UPDATE_OPERATION,
            patch,
            {"weather_alert_rule": before.model_dump(mode="json")},
            patch.model_dump(mode="json"),
        )
    )


def real_drafts() -> dict[str, list[dict[str, object]]]:
    """Real drafts by operation: recorded, then built.

    Returns:
        The drafts of every operation that has some.
    """
    kept = recorded_corpus()
    built = _built_here()
    return {
        operation: [*copy.deepcopy(kept.get(operation, [])), *built.get(operation, [])]
        for operation in sorted(kept.keys() | built.keys())
    }


def _built_here() -> dict[str, list[dict[str, object]]]:
    """The shapes no test builds."""
    return {
        **_reminders_and_routines(),
        **built_ticket_drafts(),
        **built_connection_drafts(),
        **built_composio_drafts(),
        # Each kind of habit, named in words of its own.
        "habits.status": [habit_status("active_window", "weekday:morning", "paused")],
        "habits.delete": [habit_removal("active_window", "weekend:evening")],
        # A new text resets the evidence (``_retire_validation``); keywords change alone.
        "journal_entries.update": [
            journal_entry_update({"content": "Le ton direct passe bien."}),
            journal_entry_update({"search_hints": ["réunion", "ton"]}),
        ],
        "journal_portrait.feedback": [
            journal_correction("Je ne suis plus étudiant.", "étudiant en droit")
        ],
        # The two weights a memory may carry, set (a zero says nothing).
        "memories.create": [
            memory_creation(
                content="Je préfère le thé au café",
                category="preference",
                importance=0.8,
                emotional_weight=-3,
            )
        ],
        "memories.import": [memory_import(new=8, already_present=2, duplicates=1, invalid=1)],
        # A rule created paused; one that passes the quiet hours, created or become so.
        "weather_alert_rule.create": [
            weather_rule_creation(**{**_FROST, "enabled": False}),
            weather_rule_creation(**{**_FROST, "severity": "critical"}),
        ],
        "weather_alert_rule.update": [weather_rule_update(_FROST, severity="critical")],
        **_settings_patches(),
        # A file gone from storage, a document a source re-creates, an image a
        # connection shared in a conversation, an export whose preparation ended.
        "knowledge_documents.archive": [archive_with_a_missing_file()],
        "knowledge_documents.move": [move_with_a_missing_file()],
        "knowledge_documents.delete": [deletion_of_a_synced_document("drive")],
        "generated_asset.download": [image_shared_in_a_conversation("Sam")],
        "account_export.download": [export_ready_to_download()],
        # LIA's Markdown answer, read as its words (the recorded one is markup alone).
        "saved_answer.download": [kept_answer_to_download("La salle est **réservée**.")],
        # Every action of the recorder; a template with a purpose of its own.
        "meeting_device.control": [recorder_action(action) for action in RECORDER_ACTIONS],
        "meeting_template.create": [
            template_with_a_description("Pour les points d’équipe du lundi.")
        ],
        # A library update bringing a script and dropping a file; a plugin that describes itself.
        "skill_library.update": [
            library_update_with_a_script("scripts/run.py", "references/old.md")
        ],
        "plugin_url.import": [plugin_that_describes_itself("Rassemble les outils de facturation.")],
        # A skill proposed in the chat, confirmed where no card is clicked: a new
        # one, and one that replaces the person's own (adds, changes and drops a file).
        "skill_proposal.install": [
            proposed_skill_install(replacing=False),
            proposed_skill_install(replacing=True),
        ],
        # No test records a context item's use: one set aside, one allowed again; nor a
        # purge of chosen items, a rebuild of a context holding some, sources allowed.
        "discussion_context.use": [context_item_use(False), context_item_use(True)],
        "discussion_context.purge": [context_purge_of("Court le dimanche matin.", "Aime le jazz.")],
        "discussion_context.rebuild": [context_rebuild_of(12)],
        "proactive_discussions.update": [
            discussion_sources(("calendar", "memories"), ("health",)),
            discussion_settings(
                {
                    "forbidden_topics": ["La politique"],
                    "start_hour": 8,
                    "end_hour": 21,
                    "paused_until": "2026-12-10T08:00:00+00:00",
                }
            ),
        ],
        # A week of SMS erased; an SMS token revoked twice; a number replaced by another.
        "sms_messages.delete": [sms_of_a_week(3)],
        "sms_token.revoke": [sms_token_revoked_twice()],
        "phone_number.update": [
            new_phone_number("+33698765432"),
            unreadable_number(None),
            unreadable_number("+33698765432"),
        ],
    }


def _reminders_and_routines() -> dict[str, list[dict[str, object]]]:
    """A series and a change of rhythm; a routine of every way it starts, every condition."""
    return {
        "reminder.create": [reminder_creation(), reminder_creation(weekly=True)],
        "reminder.update": [
            reminder_update(ReminderUpdateChanges(content="Appeler le médecin")),
            reminder_update(ReminderUpdateChanges(trigger_at=datetime(2099, 1, 20, 9, tzinfo=UTC))),
            reminder_rhythm_change(),
        ],
        "reminder.delete": [reminder_removal(), reminder_removal(weekly=True)],
        "routine.create": [
            routine_creation(**routine_of(shape)) for shape in ROUTINE_SHAPES if shape != "time"
        ]
        + [
            routine_creation(**routine_of("time", requires_approval=True)),
            routine_creation(
                **routine_of("time", notify_only_when_new=True, execution_mode="pipeline")
            ),
        ],
        "routine.execute": [
            routine_run(routine_of("time", requires_approval=True), ("Notion",)),
            routine_run(routine_of("mail", notify_only_when_new=True)),
        ],
        "routine.update": [
            routine_update(
                routine_of("time"),
                {"action_prompt": "Fais-moi un point détaillé.", "execution_mode": "pipeline"},
                preapproval=("Notion",),
            ),
            routine_update(
                routine_of("mail"), {"condition_config": ROUTINE_SHAPES["page"]["condition_config"]}
            ),
            routine_update(
                routine_of("time"),
                {"requires_approval": True, "title": "Veille du matin"},
                enabled=(False, True),
            ),
            routine_update(routine_of("health"), {"notify_only_when_new": True}),
            routine_update(
                routine_of("weather"),
                {"condition_config": ROUTINE_SHAPES["calendar"]["condition_config"]},
            ),
            routine_update(
                routine_of("time"),
                {
                    "trigger_kind": "condition",
                    "condition_config": ROUTINE_SHAPES["birthday"]["condition_config"],
                },
            ),
        ],
        "routine_state.update": [
            routine_switch("Veille", enabled=False, preapproval=("Notion",)),
            routine_switch("Veille", enabled=True),
        ],
        "routine.delete": [routine_removal("Veille")],
    }


def _settings_patches() -> dict[str, list[dict[str, object]]]:
    """A whole patch of each flat settings family."""
    return {
        # Every setting the portrait rests on, CHANGED: the service marks it stale.
        "journal_settings.update": [
            settings_patch(
                "journal_settings.update",
                {
                    "journals_enabled": False,
                    "journal_consolidation_with_history": False,
                    "journal_max_total_chars": 10000,
                    "journal_max_entry_chars": 300,
                },
                {
                    "journals_enabled": True,
                    "journal_consolidation_with_history": True,
                    "journal_max_total_chars": 20000,
                    "journal_max_entry_chars": 600,
                },
            )
        ],
        "assistant_preferences.update": [
            settings_patch(
                "assistant_preferences.update",
                {
                    "memory_enabled": True,
                    "health_metrics_agents_enabled": False,
                    "execution_mode": "pipeline",
                    "use_last_known_location": True,
                    "voice_enabled": False,
                    "voice_mode_enabled": False,
                    "voice_stt_mode": "local",
                    "tokens_display_enabled": True,
                    "login_notifications_enabled": True,
                    "onboarding_completed": False,
                    "debug_panel_enabled": False,
                    "response_display_mode": "cards",
                    "writing_style_enabled": True,
                },
                {
                    "memory_enabled": False,
                    "health_metrics_agents_enabled": True,
                    "execution_mode": "react",
                    "use_last_known_location": False,
                    "voice_enabled": True,
                    "voice_mode_enabled": True,
                    "voice_stt_mode": "remote",
                    "tokens_display_enabled": False,
                    "login_notifications_enabled": False,
                    "onboarding_completed": True,
                    "debug_panel_enabled": True,
                    "response_display_mode": "html_cards",
                    "writing_style_enabled": False,
                },
            )
        ],
        "peer_preferences.update": [
            settings_patch(
                "peer_preferences.update",
                {"discovery_enabled": False, "email_visible": False},
                {"discovery_enabled": True, "email_visible": True},
            )
        ],
        "psyche_settings.update": [
            settings_patch(
                "psyche_settings.update",
                {
                    "psyche_enabled": True,
                    "psyche_display_avatar": True,
                    "psyche_sensitivity": 50,
                    "psyche_stability": 50,
                },
                {
                    "psyche_enabled": False,
                    "psyche_display_avatar": False,
                    "psyche_sensitivity": 0,
                    "psyche_stability": 100,
                },
            )
        ],
    }
