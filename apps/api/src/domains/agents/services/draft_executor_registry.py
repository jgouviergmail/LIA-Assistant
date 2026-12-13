"""Draft-executor registry population (extracted from ``draft_executor``).

One function, one job: import every per-domain executor and bind it to its
``DraftType``. It lives apart from the execution engine because it is the only
part that must import the whole tool surface — keeping it here is what lets
``draft_executor`` stay a small engine as draft types keep being added.

The imports are deliberately LAZY (inside the function): the tool modules
import the drafts package back, so importing them at module load would close a
cycle.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

import structlog

from src.domains.agents.drafts.models import DraftType
from src.domains.agents.services.draft_executor_types import (
    EXECUTOR_REGISTRY,
    SOURCE_POLICY_ATTRIBUTE,
    DraftSourceKind,
    DraftSourcePolicy,
    register_executor,
    register_refusal_release,
)

logger = structlog.get_logger(__name__)

#: The source contracts several draft families share, each declared once.
_RECORD_SOURCE = DraftSourcePolicy(
    DraftSourceKind.RECORD,
    "The actual provider client must match the previewed account and record before acting.",
)
_DESTINATION_SOURCE = DraftSourcePolicy(
    DraftSourceKind.DESTINATION,
    "The actual provider account and resolved destination must match the preview; "
    "no record exists yet.",
)
_RETIRED_SOURCE = DraftSourcePolicy(
    DraftSourceKind.RETIRED,
    "Historical drafts are refused; current removal uses the application command authority.",
)


def assert_executor_source_policies(
    registry: Mapping[str, object], expected_types: Iterable[str]
) -> None:
    """Refuse absent, stale or unclassified executors, including new draft families."""
    expected = set(expected_types)
    if set(registry) != expected:
        raise AssertionError("Draft executor source declarations are incomplete or stale")
    for name, executor in registry.items():
        policy = getattr(executor, SOURCE_POLICY_ATTRIBUTE, None)
        if (
            not isinstance(policy, DraftSourcePolicy)
            or not isinstance(policy.kind, DraftSourceKind)
            or not policy.reason.strip()
        ):
            raise AssertionError(f"Draft executor has no valid source authority: {name}")


def assert_draft_source_completeness() -> None:
    """Every draft declares its executor's source authority at the same registration door."""
    # Sandbox egress is a network grant settled by react_egress_question, not a draft effect.
    assert_executor_source_policies(
        EXECUTOR_REGISTRY,
        (kind.value for kind in DraftType if kind is not DraftType.SANDBOX_EGRESS),
    )


def ensure_executors_registered() -> None:
    """
    Lazy-load executor functions to avoid circular imports.

    Called on first use of DraftExecutor.
    Registers all draft type executors for the HITL confirmation flow.
    """
    if EXECUTOR_REGISTRY:
        return  # Already registered

    # Import and register all executor functions
    try:
        # Calendar executors
        # Register all executors
        # Email
        # ADR-263: a tool whose policy demands a confirmation and that builds
        # no draft of its own. The gate handed the call back as this draft; the
        # executor replays it once the user has answered.
        from src.domains.agents.effects.confirmation import execute_tool_call_draft
        from src.domains.agents.tools.calendar_draft_execution import execute_event_answer_draft
        from src.domains.agents.tools.calendar_tools import (
            execute_event_delete_draft,
            execute_event_draft,
            execute_event_update_draft,
        )

        # Contact executors
        from src.domains.agents.tools.contacts_draft_executors import (
            execute_contact_delete_draft,
            execute_contact_draft,
            execute_contact_update_draft,
        )

        # Drive executors
        from src.domains.agents.tools.drive_tools import execute_file_delete_draft

        # Email executors
        from src.domains.agents.tools.email_draft_execution import (
            execute_email_delete_draft,
            execute_email_draft,
            execute_email_forward_draft,
            execute_email_reply_draft,
        )
        from src.domains.agents.tools.file_share_tools import execute_file_share_draft

        # Label executors
        from src.domains.agents.tools.labels_tools import execute_label_delete_draft

        # Reminder executors
        from src.domains.agents.tools.reminder_tools import execute_reminder_delete_draft

        # Task executors
        from src.domains.agents.tools.tasks_draft_executors import (
            execute_task_delete_draft,
            execute_task_draft,
            execute_task_update_draft,
        )

        # Telephony executor (per-user connector; import is flag-independent — a
        # confirmed phone_call draft must always resolve to an executor)
        from src.domains.agents.tools.telephony_tools import execute_phone_call_draft

        register_executor(
            DraftType.TOOL_CALL.value,
            execute_tool_call_draft,
            source_policy=DraftSourcePolicy(
                DraftSourceKind.TOOL_REPLAY,
                "Replay re-enters the actual tool owner and its source, authorization and effect gates.",
            ),
        )
        from src.domains.agents.tools.browser_commitments import (
            execute_browser_commitment_draft,
            release_browser_commitment_draft,
        )

        register_executor(
            DraftType.BROWSER_COMMITMENT.value,
            execute_browser_commitment_draft,
            source_policy=DraftSourcePolicy(
                DraftSourceKind.INTERNAL,
                "The discussion's own browser session: the executor rechecks the page and the "
                "form against the card's fingerprint before the act.",
            ),
        )
        # A refused act releases the page it stood on, as a confirmed one does.
        register_refusal_release(
            DraftType.BROWSER_COMMITMENT.value, release_browser_commitment_draft
        )
        from src.domains.agents.tools.browser_handover import (
            execute_browser_takeover_draft,
            release_browser_takeover_draft,
        )

        # A page handed to the person (ADR-403): they act themself, the executor only ends
        # the wait — no effect of LIA's, so no gate (``UNGATED_EXECUTORS``).
        register_executor(
            DraftType.BROWSER_TAKEOVER.value,
            execute_browser_takeover_draft,
            source_policy=DraftSourcePolicy(
                DraftSourceKind.INTERNAL,
                "The person's own hands on the discussion's browser page: nothing of LIA's "
                "is sent, the executor ends the waiting request and releases the page.",
            ),
        )
        register_refusal_release(DraftType.BROWSER_TAKEOVER.value, release_browser_takeover_draft)
        from src.domains.agents.tools.browser_sign_in import (
            execute_browser_sign_in_draft,
            release_browser_sign_in_draft,
        )

        # ADR-419: LIA's own act — the server types the login the person kept — so the
        # draft gate claims and settles its effect like any other act of LIA's.
        register_executor(
            DraftType.BROWSER_SIGN_IN.value,
            execute_browser_sign_in_draft,
            source_policy=DraftSourcePolicy(
                DraftSourceKind.INTERNAL,
                "The discussion's own browser session and the person's own vault: the executor "
                "rechecks the page is the login's site and opens the login itself.",
            ),
        )
        register_refusal_release(DraftType.BROWSER_SIGN_IN.value, release_browser_sign_in_draft)
        from src.domains.agents.application.draft_execution import execute_application_action_draft

        register_executor(
            DraftType.APPLICATION_ACTION.value,
            execute_application_action_draft,
            source_policy=DraftSourcePolicy(
                DraftSourceKind.INTERNAL,
                "The application command rechecks its owned target through authorized_application_executor.",
            ),
        )
        register_executor(
            DraftType.EMAIL.value,
            execute_email_draft,
            source_policy=_DESTINATION_SOURCE,
        )
        register_executor(
            DraftType.EMAIL_REPLY.value,
            execute_email_reply_draft,
            source_policy=_RECORD_SOURCE,
        )
        register_executor(
            DraftType.EMAIL_FORWARD.value,
            execute_email_forward_draft,
            source_policy=_RECORD_SOURCE,
        )
        register_executor(
            DraftType.EMAIL_DELETE.value,
            execute_email_delete_draft,
            source_policy=_RECORD_SOURCE,
        )

        # A mailbox draft sent as confirmed (ADR-344)
        from src.domains.agents.tools.mailbox_draft_send_tools import (
            execute_mailbox_draft_send_draft,
        )

        register_executor(
            DraftType.MAILBOX_DRAFT_SEND.value,
            execute_mailbox_draft_send_draft,
            source_policy=_RECORD_SOURCE,
        )

        # Calendar events
        register_executor(
            DraftType.EVENT.value,
            execute_event_draft,
            source_policy=_DESTINATION_SOURCE,
        )
        register_executor(
            DraftType.EVENT_UPDATE.value,
            execute_event_update_draft,
            source_policy=_RECORD_SOURCE,
        )
        register_executor(
            DraftType.EVENT_DELETE.value,
            execute_event_delete_draft,
            source_policy=_RECORD_SOURCE,
        )
        register_executor(
            DraftType.EVENT_ANSWER.value,
            execute_event_answer_draft,
            source_policy=_RECORD_SOURCE,
        )

        # Files
        register_executor(
            DraftType.FILE_SHARE.value,
            execute_file_share_draft,
            source_policy=_RECORD_SOURCE,
        )

        # Contacts
        register_executor(
            DraftType.CONTACT.value,
            execute_contact_draft,
            source_policy=_DESTINATION_SOURCE,
        )
        register_executor(
            DraftType.CONTACT_UPDATE.value,
            execute_contact_update_draft,
            source_policy=_RECORD_SOURCE,
        )
        register_executor(
            DraftType.CONTACT_DELETE.value,
            execute_contact_delete_draft,
            source_policy=_RECORD_SOURCE,
        )

        # Tasks
        register_executor(
            DraftType.TASK.value,
            execute_task_draft,
            source_policy=_DESTINATION_SOURCE,
        )
        register_executor(
            DraftType.TASK_UPDATE.value,
            execute_task_update_draft,
            source_policy=_RECORD_SOURCE,
        )
        register_executor(
            DraftType.TASK_DELETE.value,
            execute_task_delete_draft,
            source_policy=_RECORD_SOURCE,
        )

        # Drive files
        register_executor(
            DraftType.FILE_DELETE.value,
            execute_file_delete_draft,
            source_policy=_RECORD_SOURCE,
        )

        # Labels
        register_executor(
            DraftType.LABEL_DELETE.value,
            execute_label_delete_draft,
            source_policy=_RECORD_SOURCE,
        )

        # Reminders
        register_executor(
            DraftType.REMINDER_DELETE.value,
            execute_reminder_delete_draft,
            source_policy=_RETIRED_SOURCE,
        )

        # Telephony
        register_executor(
            DraftType.PHONE_CALL.value,
            execute_phone_call_draft,
            source_policy=DraftSourcePolicy(
                DraftSourceKind.TRANSPORT,
                "The card approves a number and mandate; the live telephony authority selects the configured transport.",
            ),
        )

        # SMS (spec 2026-11-18, § 5.8): the confirmed draft goes through the one sending
        # door. Flag-independent, like telephony: a confirmed draft resolves to an executor.
        from src.domains.agents.tools.sms_send_tools import execute_sms_draft

        register_executor(
            DraftType.SMS.value,
            execute_sms_draft,
            source_policy=DraftSourcePolicy(
                DraftSourceKind.DEFERRED,
                "SMS sending source semantics are not yet declared; the current sending authority "
                "(its one sending door) is preserved.",
            ),
        )

        # Automations (chat-created scheduled actions, ADR-140)
        from src.domains.agents.tools.automation_tools import execute_scheduled_action_draft

        register_executor(
            DraftType.SCHEDULED_ACTION.value,
            execute_scheduled_action_draft,
            source_policy=DraftSourcePolicy(
                DraftSourceKind.INTERNAL,
                "An account-owned schedule is created through the local service and execution authority.",
            ),
        )

        # Operations actions (ADR-408): the draft IS the confirmation of the exact commands
        from src.domains.agents.tools.devops_tools import execute_devops_task_draft

        register_executor(
            DraftType.DEVOPS_TASK.value,
            execute_devops_task_draft,
            source_policy=DraftSourcePolicy(
                DraftSourceKind.TRANSPORT,
                "The card approves exact server commands; the declared host's operations kit remains their last authority.",
            ),
        )

        # Workboard ticket deletion (ADR-276): the draft IS the confirmation
        # gate. Flag-independent, like telephony: a confirmed draft must
        # always resolve to an executor.
        from src.domains.agents.tools.workboard_tools import execute_ticket_delete_draft

        register_executor(
            DraftType.TICKET_DELETE.value,
            execute_ticket_delete_draft,
            source_policy=_RETIRED_SOURCE,
        )

        # Peers relayed messages (A3): the draft IS the confirmation gate
        from src.domains.agents.tools.peers_tools import execute_peer_message_draft

        register_executor(
            DraftType.PEER_MESSAGE.value,
            execute_peer_message_draft,
            source_policy=DraftSourcePolicy(
                DraftSourceKind.INTERNAL,
                "The actor and recipient relationship are checked by the internal peer service before delivery.",
            ),
        )

        # Gmail settings writes (lot I): the draft IS the confirmation gate
        from src.domains.agents.tools.mailbox_settings_tools import (
            execute_email_filter_delete_draft,
            execute_email_filter_draft,
            execute_vacation_responder_draft,
        )

        register_executor(
            DraftType.VACATION_RESPONDER.value,
            execute_vacation_responder_draft,
            source_policy=_DESTINATION_SOURCE,
        )
        register_executor(
            DraftType.EMAIL_FILTER.value,
            execute_email_filter_draft,
            source_policy=_DESTINATION_SOURCE,
        )
        register_executor(
            DraftType.EMAIL_FILTER_DELETE.value,
            execute_email_filter_delete_draft,
            source_policy=_RECORD_SOURCE,
        )

        # Workspace writes (lot F phase write): the draft IS the confirmation gate
        from src.domains.agents.tools.workspace_docs_executors import (
            execute_document_append_draft,
            execute_document_replace_draft,
            execute_spreadsheet_write_draft,
        )

        register_executor(
            DraftType.SPREADSHEET_WRITE.value,
            execute_spreadsheet_write_draft,
            source_policy=_RECORD_SOURCE,
        )
        register_executor(
            DraftType.DOCUMENT_APPEND.value,
            execute_document_append_draft,
            source_policy=_RECORD_SOURCE,
        )
        register_executor(
            DraftType.DOCUMENT_REPLACE.value,
            execute_document_replace_draft,
            source_policy=_RECORD_SOURCE,
        )

        logger.info(
            "draft_executors_initialized",
            registered_types=list(EXECUTOR_REGISTRY.keys()),
            total_count=len(EXECUTOR_REGISTRY),
        )
    except ImportError as error:
        logger.error(
            "draft_executor_import_error",
            error_type=type(error).__name__,
        )
