"""A mailbox's settings, for Gmail and Outlook (lot I, 2026-08; ADR-369, lot 12).

Two capabilities, on Gmail's ``gmail.settings.basic`` and Outlook's
``MailboxSettings.ReadWrite``:

- **Read**: vacation responder state, filters and sendAs aliases in one call —
  the mailbox's standing behavior, previously invisible to LIA.
- **Write**: the vacation responder, behind the full HITL draft flow. The
  auto-reply is sent verbatim to every correspondent, so the user confirms the
  exact wording before anything is written.

Filter creation joined at lot completion (HITL draft — a filter rewrites how
every future matching email is handled), and its deletion with the Tools screen
(ADR-369). sendAs writes stay out of scope.
The tools serve the account's active mailbox (``functional_category``), and leave
the catalogue of one that holds no such settings (``served_by``). Both providers
speak one vocabulary (``mailbox_settings_of``); what Outlook cannot hold is refused
before the card.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from typing import Annotated, Any, Final
from uuid import UUID

import structlog
from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg
from pydantic import ConfigDict, Field

from src.core.i18n import resolve_language
from src.domains.agents.constants import AGENT_EMAIL, CONTEXT_DOMAIN_EMAILS
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.draft_source import (
    SourceDependenciesFields,
    SourceDestination,
    SourceDestinationFields,
    SourceTarget,
    SourceTargetFields,
    captured_source_provider,
    confirmed_source_dependency,
    confirmed_source_destination,
    confirmed_source_target,
)
from src.domains.agents.drafts.models import DraftType
from src.domains.agents.drafts.service import DraftService
from src.domains.agents.tools.base import ConnectorTool
from src.domains.agents.tools.common import ToolErrorCode, connector_not_activated_refusal
from src.domains.agents.tools.decorators import connector_tool, with_user_preferences
from src.domains.agents.tools.draft_source_preview import (
    capture_preview_destination,
    capture_preview_source,
    source_provider,
)
from src.domains.agents.tools.mailbox_vacation import (
    _date_bounds_ms as _date_bounds_ms,
)
from src.domains.agents.tools.mailbox_vacation import (
    _vacation_limits as _vacation_limits,
)
from src.domains.agents.tools.mailbox_vacation import (
    _vacation_subject as _vacation_subject,
)
from src.domains.agents.tools.mailbox_vacation import (
    _validate_vacation_request as _validate_vacation_request,
)
from src.domains.agents.tools.mixins import ToolOutputMixin
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.connectors.active_client import ActiveClient, open_active_client
from src.domains.connectors.clients.google_gmail_client import GoogleGmailClient
from src.domains.connectors.clients.mailbox_settings import (
    MAILBOX_SETTINGS_PROVIDERS,
    mailbox_settings_of,
)
from src.domains.connectors.clients.outlook_mailbox_settings_mixin import (
    MailboxSettingsNotGrantedError,
    OutlookMailboxSettingsMixin,
)
from src.domains.connectors.clients.protocols import MailboxSettingsProtocol
from src.domains.connectors.models import ConnectorType

logger = structlog.get_logger(__name__)

#: The system labels a filter's « archive » and « mark read » remove.
_INBOX: Final = "INBOX"
_UNREAD: Final = "UNREAD"
_EMAIL: Final = "email"
#: The error of a connection made before the settings' right was asked.
RECONNECT_TO_GRANT: Final = "reconnect_to_grant_mailbox_settings"


@asynccontextmanager
async def _confirmed_settings(user_id: UUID) -> AsyncIterator[MailboxSettingsProtocol | None]:
    """What a confirmed act writes through: the mailbox active NOW, or nothing to say so."""
    async with open_active_client(_EMAIL, user_id, fresh=True) as opened:
        if (
            not isinstance(opened, ActiveClient)
            or opened.connector_type not in MAILBOX_SETTINGS_PROVIDERS
        ):
            yield None
            return
        async with mailbox_settings_of(opened.client, user_id) as client:
            yield client


async def _run_confirmed(
    user_id: UUID,
    content: Mapping[str, object],
    act: Callable[[MailboxSettingsProtocol], Awaitable[dict[str, Any]]],
) -> dict[str, Any]:
    """A confirmed act on the active mailbox, or the refusal that says why it cannot run."""
    try:
        async with _confirmed_settings(user_id) as client:
            if client is None:
                return connector_not_activated_refusal(captured_source_provider(content))
            return await act(client)
    except MailboxSettingsNotGrantedError:
        return connector_not_activated_refusal(ConnectorType.MICROSOFT_OUTLOOK)


class VacationResponderDraftInput(SourceDestinationFields):
    """Content of a VACATION_RESPONDER draft (persisted until confirmation)."""

    model_config = ConfigDict(frozen=True)

    enable: bool = Field(description="Turn the auto-reply on (True) or off (False)")
    subject: str = Field(default="", description="Auto-reply subject")
    body: str = Field(default="", description="Auto-reply plain-text body")
    start_date: str = Field(default="", description="First active day (YYYY-MM-DD, optional)")
    end_date: str = Field(default="", description="Last active day inclusive (YYYY-MM-DD)")
    user_timezone: str = Field(default="UTC", description="IANA timezone for the date bounds")
    user_language: str = Field(
        default_factory=resolve_language, description="User language for result messages"
    )


# ============================================================================
# READ: mailbox settings overview
# ============================================================================


def _normalize_vacation(vacation: dict[str, Any]) -> dict[str, Any]:
    """Compact vacation payload for the LLM (Gmail's camelCase stays at the API)."""
    return {
        "enabled": bool(vacation.get("enableAutoReply", False)),
        "subject": vacation.get("responseSubject", ""),
        "body": vacation.get("responseBodyPlainText", ""),
        "start_time_ms": vacation.get("startTime"),
        "end_time_ms": vacation.get("endTime"),
    }


def _normalize_filters(filters: dict[str, Any]) -> list[dict[str, Any]]:
    """Compact filter list — criteria and action, no raw internals."""
    return [
        {
            "id": item.get("id", ""),
            "criteria": item.get("criteria", {}),
            "action": item.get("action", {}),
        }
        for item in filters.get("filter", [])
    ]


def _normalize_send_as(send_as: dict[str, Any]) -> list[dict[str, Any]]:
    """Compact sendAs aliases — address, display name and default flags."""
    return [
        {
            "email": alias.get("sendAsEmail", ""),
            "display_name": alias.get("displayName", ""),
            "is_default": bool(alias.get("isDefault", False)),
            "is_primary": bool(alias.get("isPrimary", False)),
        }
        for alias in send_as.get("sendAs", [])
    ]


class GetMailboxSettingsTool(ToolOutputMixin, ConnectorTool[GoogleGmailClient]):
    """Read the mailbox's standing behavior: vacation, filters, sendAs."""

    connector_type = ConnectorType.GOOGLE_GMAIL
    client_class = GoogleGmailClient
    functional_category = _EMAIL
    served_by = MAILBOX_SETTINGS_PROVIDERS
    registry_enabled = True

    def __init__(self) -> None:
        """Initialize the mailbox settings read tool."""
        super().__init__(tool_name="get_mailbox_settings_tool", operation="details")

    async def execute_api_call(
        self,
        client: Any,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Fetch the three settings surfaces (small sequential GETs)."""
        try:
            async with mailbox_settings_of(client, user_id) as settings:
                vacation = _normalize_vacation(await settings.get_vacation())
                filters = _normalize_filters(await settings.list_filters())
                send_as = _normalize_send_as(await settings.list_send_as())
        except MailboxSettingsNotGrantedError:
            return {"success": False, "error": RECONNECT_TO_GRANT}

        logger.info(
            "mailbox_settings_read",
            user_id=str(user_id),
            vacation_enabled=vacation["enabled"],
            filter_count=len(filters),
            send_as_count=len(send_as),
        )
        # The filters/sendAs endpoints return the WHOLE set (no pagination),
        # so len() here is the exact total, not a page-derived claim.
        return {
            "success": True,
            "vacation_responder": vacation,
            "filters": filters,
            "filter_count": len(filters),
            "send_as": send_as,
            "send_as_count": len(send_as),
        }

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """Settings are a short structured snapshot — no registry items needed."""
        if not result.get("success"):
            return UnifiedToolOutput.failure(
                message=str(result.get("error", "mailbox settings request failed")).replace(
                    "_", " "
                ),
                error_code=result.get("error"),
            )
        enabled = result["vacation_responder"]["enabled"]
        return UnifiedToolOutput.data_success(
            message=(
                f"vacation responder {'on' if enabled else 'off'}, "
                f"{result['filter_count']} filters, {result['send_as_count']} aliases"
            ),
            structured_data={
                "vacation_responder": result["vacation_responder"],
                "filters": result["filters"],
                "filter_count": result["filter_count"],
                "send_as": result["send_as"],
                "send_as_count": result["send_as_count"],
            },
        )


_get_mailbox_settings_instance = GetMailboxSettingsTool()


@connector_tool(
    name="get_mailbox_settings",
    agent_name=AGENT_EMAIL,
    context_domain=CONTEXT_DOMAIN_EMAILS,
    category="read",
)
async def get_mailbox_settings_tool(
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """
    Read the Gmail mailbox settings: vacation responder, filters, send-as aliases.

    Use to answer "is my auto-reply on?", "what filters do I have?" or before
    changing the vacation responder. Gmail only.

    Returns:
        UnifiedToolOutput with the vacation responder state, the exact filter
        list and the sendAs aliases.
    """
    return await _get_mailbox_settings_instance.execute(runtime=runtime)


# ============================================================================
# WRITE: vacation responder (HITL draft)
# ============================================================================


@connector_tool(
    name="set_vacation_responder",
    agent_name=AGENT_EMAIL,
    context_domain=CONTEXT_DOMAIN_EMAILS,
    category="write",
)
@with_user_preferences
async def set_vacation_responder_tool(
    enable: Annotated[bool, "True to turn the auto-reply on, False to turn it off"],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
    subject: Annotated[str, "Auto-reply subject (when enabling)"] = "",
    body: Annotated[str, "Auto-reply message body, sent verbatim (required when enabling)"] = "",
    start_date: Annotated[str, "First active day, YYYY-MM-DD (optional)"] = "",
    end_date: Annotated[str, "Last active day INCLUSIVE, YYYY-MM-DD (optional)"] = "",
    user_timezone: Annotated[str, InjectedToolArg] = "UTC",
    locale: Annotated[str | None, InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """Set or disable the mailbox's auto-reply (returns a confirmation draft).

    The auto-reply is sent to every correspondent, so nothing is written until
    the user confirms the exact wording and dates in the HITL flow. Gmail and
    Outlook; an Outlook reply has no subject, and needs a last day with a first.

    Args:
        enable: Turn the auto-reply on or off.
        runtime: LangChain tool runtime.
        subject: Auto-reply subject.
        body: Auto-reply plain-text body (required when enabling).
        start_date: Optional first active day (user timezone).
        end_date: Optional last active day, inclusive (user timezone).
        user_timezone: User timezone (injected by @with_user_preferences).
        locale: User language (injected by @with_user_preferences).

    Returns:
        UnifiedToolOutput carrying the draft (requires_confirmation=True),
        or a validation failure the LLM can relay.
    """
    locale = locale or resolve_language()
    config = validate_runtime_config(runtime, "set_vacation_responder_tool")
    if isinstance(config, UnifiedToolOutput):
        return config

    error_code = _validate_vacation_request(enable, body, start_date, end_date)
    if error_code is not None:
        return UnifiedToolOutput.failure(
            message=error_code.replace("_", " "), error_code=error_code
        )

    async with open_active_client(_EMAIL, UUID(config.user_id), fresh=True) as opened:
        if (
            not isinstance(opened, ActiveClient)
            or opened.connector_type not in MAILBOX_SETTINGS_PROVIDERS
        ):
            return UnifiedToolOutput.failure(
                message="No supported mailbox is active.",
                error_code=ToolErrorCode.CONNECTOR_NOT_ACTIVATED,
            )
        source = capture_preview_destination(opened.client)
    error_code = _vacation_limits(start_date, end_date, source.provider) if enable else None
    if error_code is not None:
        return UnifiedToolOutput.failure(
            message=error_code.replace("_", " "),
            error_code=error_code,
        )

    draft_input = VacationResponderDraftInput(
        enable=enable,
        subject=_vacation_subject(subject, source.provider),
        source_target=source,
        body=body,
        start_date=start_date,
        end_date=end_date,
        user_timezone=user_timezone,
        user_language=locale,
    )
    return DraftService().create_draft(
        draft_type=DraftType.VACATION_RESPONDER,
        content=draft_input.model_dump(),
        related_registry_ids=[],
        source_tool="set_vacation_responder_tool",
        user_language=locale,
    )


async def execute_vacation_responder_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: Any,
) -> dict[str, Any]:
    """Execute a confirmed VACATION_RESPONDER draft: write the mailbox's setting.

    Registered in ``draft_executor_registry.ensure_executors_registered()``.

    Args:
        draft_content: VACATION_RESPONDER draft content (VacationResponderDraftInput).
        user_id: Draft owner.
        deps: ToolDependencies (the mailbox's credentials come through it).

    Returns:
        {"success", "enabled"} on write; a typed refusal when no mailbox with
        such a setting is active any more (``connector_not_activated_refusal``).
    """
    enable = bool(draft_content.get("enable", False))

    async def write(client: MailboxSettingsProtocol) -> dict[str, Any]:
        confirmed_source_destination(draft_content, client, source_provider(client))
        if enable:
            start_ms, end_ms = _date_bounds_ms(
                draft_content.get("start_date", ""),
                draft_content.get("end_date", ""),
                draft_content.get("user_timezone") or "UTC",
            )
            await client.update_vacation(
                enable=True,
                subject=draft_content.get("subject", ""),
                body=draft_content.get("body", ""),
                start_time_ms=start_ms,
                end_time_ms=end_ms,
            )
        else:
            await client.update_vacation(enable=False)
        logger.info(
            "vacation_responder_draft_executed",
            user_id=str(user_id),
            enabled=enable,
        )
        return {"success": True, "enabled": enable}

    return await _run_confirmed(user_id, draft_content, write)


# ============================================================================
# WRITE: filter creation (HITL draft)
# ============================================================================


class EmailFilterDraftInput(SourceDestinationFields, SourceDependenciesFields):
    """Content of an EMAIL_FILTER draft (persisted until confirmation)."""

    model_config = ConfigDict(frozen=True)

    criteria: dict[str, str] = Field(description="What it matches (from/subject/query)")
    label_id: str = Field(default="", description="The resolved label or folder to apply")
    label_name: str = Field(default="", description="Label display name (preview)")
    archive: bool = Field(default=False, description="Skip the inbox (archive)")
    mark_as_read: bool = Field(default=False, description="Mark matching mail as read")
    filter_summary: str = Field(default="", description="Compact one-line summary (card)")
    user_language: str = Field(
        default_factory=resolve_language, description="User language for messages"
    )


def _filter_summary(criteria: Mapping[str, object], label_name: str, archive: bool) -> str:
    """Compact neutral one-line summary for the draft card label."""
    parts = [
        f"{key}:{value}" for key, value in criteria.items() if value and isinstance(value, str)
    ]
    target = label_name or ("archive" if archive else "")
    joined = " ".join(parts)
    return f"{joined} → {target}" if target else joined


class CreateEmailFilterTool(ToolOutputMixin, ConnectorTool[GoogleGmailClient]):
    """Create a filter or rule (label / archive / mark-read) via HITL draft."""

    connector_type = ConnectorType.GOOGLE_GMAIL
    client_class = GoogleGmailClient
    functional_category = _EMAIL
    served_by = MAILBOX_SETTINGS_PROVIDERS
    registry_enabled = True

    def __init__(self) -> None:
        """Initialize create email filter tool."""
        super().__init__(tool_name="create_email_filter_tool", operation="write")

    @staticmethod
    def _collect_criteria(kwargs: dict[str, Any]) -> dict[str, str]:
        """Non-empty criteria from the tool parameters."""
        pairs = (("from", "from_sender"), ("subject", "subject_contains"), ("query", "query"))
        return {
            key: value for key, param in pairs if (value := str(kwargs.get(param) or "").strip())
        }

    @staticmethod
    async def _resolve_label(client: Any, label_name: str) -> dict[str, Any]:
        """Resolve a label name to its id, or a label_not_found error dict."""
        labels = await client.list_labels()
        wanted = label_name.casefold()
        match = next(
            ((lid, name) for lid, name in labels.items() if str(name).casefold() == wanted),
            None,
        )
        if match is None:
            return {
                "success": False,
                "error": "label_not_found",
                "available_labels": sorted(str(name) for name in labels.values()),
            }
        return {"success": True, "label_id": match[0], "label_name": str(match[1])}

    @staticmethod
    def _refusal(client: Any, criteria: dict[str, str], *, has_action: bool) -> str | None:
        """Why this filter cannot be drafted: nothing a repair could invent.

        A filter needs something to match and something to do, and no Outlook rule can read a
        Gmail search.
        """
        if not criteria:
            return "criteria_required"
        if not has_action:
            return "action_required"
        if "query" in criteria and isinstance(client, OutlookMailboxSettingsMixin):
            return "query_not_supported"
        return None

    async def execute_api_call(
        self,
        client: Any,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Validate criteria/actions and resolve the label BEFORE drafting.

        Resolving at draft time gives immediate feedback on an unknown label
        (with the available names) instead of a failure after confirmation.
        """
        criteria = self._collect_criteria(kwargs)
        label_name: str = str(kwargs.get("label_name") or "").strip()
        archive = bool(kwargs.get("archive", False))
        mark_as_read = bool(kwargs.get("mark_as_read", False))

        has_action = bool(label_name) or archive or mark_as_read
        refusal = self._refusal(client, criteria, has_action=has_action)
        if refusal is not None:
            return {"success": False, "error": refusal}

        label_id = ""
        if label_name:
            resolved = await self._resolve_label(client, label_name)
            if not resolved["success"]:
                return resolved
            label_id, label_name = resolved["label_id"], resolved["label_name"]

        return {
            "success": True,
            "criteria": criteria,
            "label_id": label_id,
            "label_name": label_name,
            "archive": archive,
            "mark_as_read": mark_as_read,
            "source_target": capture_preview_destination(client),
            "source_dependencies": (
                [capture_preview_source(client, item_id=label_id)] if label_id else []
            ),
        }

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """Create the EMAIL_FILTER draft (requires confirmation)."""
        if not result.get("success"):
            return UnifiedToolOutput.failure(
                message=str(result.get("error", "filter creation failed")).replace("_", " "),
                error_code=result.get("error"),
                metadata={"available_labels": result.get("available_labels", [])},
            )
        draft_input = EmailFilterDraftInput(
            source_target=SourceDestination.model_validate(result.get("source_target")),
            source_dependencies=[
                SourceTarget.model_validate(value)
                for value in result.get("source_dependencies", [])
            ],
            criteria=result["criteria"],
            label_id=result["label_id"],
            label_name=result["label_name"],
            archive=result["archive"],
            mark_as_read=result["mark_as_read"],
            filter_summary=_filter_summary(
                result["criteria"], result["label_name"], result["archive"]
            ),
            user_language=self.get_user_language(),
        )
        return DraftService().create_draft(
            draft_type=DraftType.EMAIL_FILTER,
            content=draft_input.model_dump(),
            related_registry_ids=[],
            source_tool="create_email_filter_tool",
            user_language=draft_input.user_language,
        )


_create_email_filter_instance = CreateEmailFilterTool()


@connector_tool(
    name="create_email_filter",
    agent_name=AGENT_EMAIL,
    context_domain=CONTEXT_DOMAIN_EMAILS,
    category="write",
)
async def create_email_filter_tool(
    from_sender: Annotated[str, "Match mail from this sender (address or domain)"] = "",
    subject_contains: Annotated[str, "Match mail whose subject contains this text"] = "",
    query: Annotated[
        str, "Gmail query criteria (e.g. 'has:attachment larger:5M'), Gmail only"
    ] = "",
    label_name: Annotated[
        str, "Existing label to apply (matched case-insensitively). Create it first if needed."
    ] = "",
    archive: Annotated[bool, "Skip the inbox for matching mail (archive)"] = False,
    mark_as_read: Annotated[bool, "Mark matching mail as read"] = False,
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """
    Create a filter ("label every mail from X as Newsletters and archive it").

    Needs at least one criterion (sender, subject, query) and one action
    (label or folder, archive, mark as read). Returns a confirmation draft: a
    filter rewrites how every future matching email is handled, so nothing is
    created until the user approves. A Gmail filter or an Outlook rule.

    Returns:
        UnifiedToolOutput carrying the draft (requires_confirmation=True).
    """
    return await _create_email_filter_instance.execute(
        runtime=runtime,
        from_sender=from_sender,
        subject_contains=subject_contains,
        query=query,
        label_name=label_name,
        archive=archive,
        mark_as_read=mark_as_read,
    )


async def execute_email_filter_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: Any,
) -> dict[str, Any]:
    """Execute a confirmed EMAIL_FILTER draft: create the filter or rule.

    Registered in ``draft_executor_registry.ensure_executors_registered()``.

    Args:
        draft_content: EmailFilterDraftInput content.
        user_id: Draft owner.
        deps: ToolDependencies (the mailbox's credentials come through it).

    Returns:
        {"success", "filter_id"} on creation; typed failure otherwise.
    """
    action: dict[str, Any] = {}
    if draft_content.get("label_id"):
        action["addLabelIds"] = [draft_content["label_id"]]
    remove_ids = []
    if draft_content.get("archive"):
        remove_ids.append(_INBOX)
    if draft_content.get("mark_as_read"):
        remove_ids.append(_UNREAD)
    if remove_ids:
        action["removeLabelIds"] = remove_ids

    async def create(client: MailboxSettingsProtocol) -> dict[str, Any]:
        provider = source_provider(client)
        confirmed_source_destination(draft_content, client, provider)
        if label_id := draft_content.get("label_id"):
            confirmed_source_dependency(draft_content, client, provider, item_id=label_id)
        response = await client.create_filter(
            criteria=draft_content.get("criteria") or {}, action=action
        )
        logger.info(
            "email_filter_draft_executed",
            user_id=str(user_id),
            filter_id=response.get("id"),
        )
        return {"success": True, "filter_id": response.get("id")}

    return await _run_confirmed(user_id, draft_content, create)


# ============================================================================
# WRITE: filter deletion (HITL draft)
# ============================================================================


class EmailFilterDeleteDraftInput(SourceTargetFields):
    """Content of an EMAIL_FILTER_DELETE draft (persisted until confirmation)."""

    model_config = ConfigDict(frozen=True)

    filter_id: str = Field(description="The filter or rule to delete")
    criteria: dict[str, Any] = Field(description="What it matches, as the provider states it")
    label_names: list[str] = Field(default_factory=list, description="The labels it adds")
    archive: bool = Field(default=False, description="Whether it skips the inbox")
    mark_as_read: bool = Field(default=False, description="Whether it marks mail as read")
    forward: str = Field(default="", description="Where it forwards mail")
    filter_summary: str = Field(default="", description="Compact one-line summary (card)")
    user_language: str = Field(
        default_factory=resolve_language, description="User language for messages"
    )


def _deletion_card(
    filter_id: str, found: dict[str, Any], names: Mapping[str, str]
) -> dict[str, Any]:
    """What the card of a filter's deletion shows: what the filter does, in words."""
    action = found.get("action") or {}
    removed = action.get("removeLabelIds") or []
    return {
        "success": True,
        "filter_id": filter_id,
        "criteria": found.get("criteria") or {},
        "label_names": [
            names.get(label_id, label_id) for label_id in action.get("addLabelIds") or []
        ],
        "archive": _INBOX in removed,
        "mark_as_read": _UNREAD in removed,
        "forward": action.get("forward") or "",
    }


class DeleteEmailFilterTool(ToolOutputMixin, ConnectorTool[GoogleGmailClient]):
    """Delete a filter or rule via HITL draft, from what the mailbox holds."""

    connector_type = ConnectorType.GOOGLE_GMAIL
    client_class = GoogleGmailClient
    functional_category = _EMAIL
    served_by = MAILBOX_SETTINGS_PROVIDERS
    registry_enabled = True

    def __init__(self) -> None:
        """Initialize delete email filter tool."""
        super().__init__(tool_name="delete_email_filter_tool", operation="delete_draft")

    async def execute_api_call(
        self,
        client: Any,
        user_id: UUID,
        **kwargs: Any,
    ) -> dict[str, Any]:
        """Read the filter BEFORE drafting: an id the mailbox does not hold is refused here."""
        filter_id = str(kwargs.get("filter_id") or "").strip()
        try:
            async with mailbox_settings_of(client, user_id) as settings:
                listed = (await settings.list_filters()).get("filter") or []
                found = next((item for item in listed if item.get("id") == filter_id), None)
                if found is None:
                    return {"success": False, "error": "filter_not_found"}

                added = (found.get("action") or {}).get("addLabelIds") or []
                names = await settings.label_names() if added else {}
        except MailboxSettingsNotGrantedError:
            return {"success": False, "error": RECONNECT_TO_GRANT}
        return {
            **_deletion_card(filter_id, found, names),
            "source_target": capture_preview_source(client, item_id=filter_id),
        }

    def format_registry_response(self, result: dict[str, Any]) -> UnifiedToolOutput:
        """Create the EMAIL_FILTER_DELETE draft (requires confirmation)."""
        if not result.get("success"):
            return UnifiedToolOutput.failure(
                message=str(result.get("error", "filter deletion failed")).replace("_", " "),
                error_code=result.get("error"),
            )
        draft_input = EmailFilterDeleteDraftInput(
            source_target=SourceTarget.model_validate(result.get("source_target")),
            filter_id=result["filter_id"],
            criteria=result["criteria"],
            label_names=result["label_names"],
            archive=result["archive"],
            mark_as_read=result["mark_as_read"],
            forward=result["forward"],
            filter_summary=_filter_summary(
                result["criteria"], ", ".join(result["label_names"]), result["archive"]
            ),
            user_language=self.get_user_language(),
        )
        return DraftService().create_draft(
            draft_type=DraftType.EMAIL_FILTER_DELETE,
            content=draft_input.model_dump(),
            related_registry_ids=[],
            source_tool="delete_email_filter_tool",
            user_language=draft_input.user_language,
        )


_delete_email_filter_instance = DeleteEmailFilterTool()


@connector_tool(
    name="delete_email_filter",
    agent_name=AGENT_EMAIL,
    context_domain=CONTEXT_DOMAIN_EMAILS,
    category="write",
)
async def delete_email_filter_tool(
    filter_id: Annotated[str, "The filter's id, read from get_mailbox_settings_tool"],
    runtime: Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg] = None,
) -> UnifiedToolOutput:
    """
    Delete a filter ("stop sorting the mail from X").

    Returns a confirmation draft stating what the filter matches and does:
    nothing is deleted until the user approves. Mail it already sorted stays
    where it is. A Gmail filter or an Outlook rule.

    Returns:
        UnifiedToolOutput carrying the draft (requires_confirmation=True).
    """
    return await _delete_email_filter_instance.execute(runtime=runtime, filter_id=filter_id)


async def execute_email_filter_delete_draft(
    draft_content: dict[str, Any],
    user_id: UUID,
    deps: Any,
) -> dict[str, Any]:
    """Execute a confirmed EMAIL_FILTER_DELETE draft: delete the filter or rule.

    Registered in ``draft_executor_registry.ensure_executors_registered()``.

    Args:
        draft_content: EmailFilterDeleteDraftInput content.
        user_id: Draft owner.
        deps: ToolDependencies (the mailbox's credentials come through it).

    Returns:
        {"success", "filter_id"} once deleted; a typed refusal when no mailbox
        with such a setting is active any more.
    """
    filter_id = str(draft_content.get("filter_id") or "")

    async def delete(client: MailboxSettingsProtocol) -> dict[str, Any]:
        confirmed_source_target(draft_content, client, source_provider(client), item_id=filter_id)
        await client.delete_filter(filter_id)
        logger.info("email_filter_delete_draft_executed", user_id=str(user_id), filter_id=filter_id)
        return {"success": True, "filter_id": filter_id}

    return await _run_confirmed(user_id, draft_content, delete)
