"""The assistant's Composio acts (ADR-413): prepared from the port, confirmed, then run.

Preparation reads through the port what the card shows, the request's session committed
first: nothing is held while the vendor answers (ADR-304). Execution refuses a draft
that no longer says what it was built from, rechecks the account's authority and the
draft's expiry, releases the session, runs the settings' own flow through the port,
then commits the receipt with what it observed. A refusal is a finite command refusal
under the tool error vocabulary, never the vendor's words.
"""

from collections.abc import Awaitable, Callable
from typing import TypeVar
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.agents.application.action_preparation import build_action_content
from src.domains.agents.application.command_repository import replace_pending_command
from src.domains.agents.application.command_service import CommandRejected
from src.domains.agents.application.composio_action_schemas import (
    ComposioConnectInput,
    ComposioConnectObservation,
    ComposioConnectPatch,
    ComposioDisconnectInput,
    ComposioDisconnectObservation,
    ComposioDisconnectPatch,
    ComposioServerSnapshot,
    ComposioToolkitSnapshot,
    ComposioToolsInput,
    ComposioToolsObservation,
    ComposioToolsPatch,
    canonical_composio_connect,
    canonical_composio_disconnect,
    canonical_composio_tools,
    server_target,
    toolkit_target,
    tools_target,
)
from src.domains.agents.application.composio_action_specs import (
    COMPOSIO_CONNECT_OPERATION,
    COMPOSIO_DISCONNECT_OPERATION,
    COMPOSIO_TOOLS_OPERATION,
)
from src.domains.agents.application.composio_refusals import rejected
from src.domains.agents.application.draft_models import ApplicationActionDraftContent
from src.domains.agents.application.operation_spec import ApplicationOperationSpec
from src.domains.agents.application.personal_mcp_execution import (
    check_personal_mcp_write,
    commit_personal_mcp_change,
)
from src.domains.agents.application.personal_mcp_read import require_personal_mcp_access
from src.domains.agents.context.runtime_context import runtime_context_if_running
from src.domains.users.preference_cas import PreferenceWriteReceipt
from src.infrastructure.database.session import get_db_context
from src.infrastructure.mcp.composio_contract import ComposioPortRefusal, get_composio_port
from src.infrastructure.mcp.personal_state_contract import PersonalMCPWriteCheck

_T = TypeVar("_T")


async def _through_port(act: Callable[[], Awaitable[_T]]) -> _T:
    """Run a port call; its refusal becomes a finite command refusal."""
    try:
        return await act()
    except ComposioPortRefusal as refusal:
        raise rejected(refusal) from refusal


async def _toolkit(actor_id: UUID, slug: str) -> ComposioToolkitSnapshot:
    view = await _through_port(lambda: get_composio_port().toolkit(actor_id, slug))
    return ComposioToolkitSnapshot(
        slug=view.slug,
        name=view.name,
        connection=view.connection,
        state=view.state,
        tools_count=view.tools_count,
    )


async def _server(actor_id: UUID, server_id: UUID) -> ComposioServerSnapshot:
    view = await _through_port(lambda: get_composio_port().server(actor_id, server_id))
    return ComposioServerSnapshot(
        server_id=view.server_id,
        name=view.name,
        toolkit=view.toolkit,
        status=view.status,
        is_enabled=view.is_enabled,
    )


def _owned(
    draft: ApplicationActionDraftContent,
    actor_id: UUID,
    spec: ApplicationOperationSpec,
    canonical: Callable[[ApplicationActionDraftContent], bool],
) -> None:
    if draft.actor_id != actor_id or draft.operation_id != spec.operation_id:
        raise CommandRejected("FORBIDDEN")
    if not canonical(draft):
        raise CommandRejected("INVALID_INPUT")


async def _receipt(
    db: AsyncSession,
    actor_id: UUID,
    draft: ApplicationActionDraftContent,
    receipt: PreferenceWriteReceipt,
    observed: dict[str, JsonValue],
) -> None:
    """Commit the receipt of an act the port already ran, with what it observed."""

    async def saved(check: PersonalMCPWriteCheck) -> bool:
        await check(db)
        return True

    await commit_personal_mcp_change(db, actor_id, draft, receipt, saved, committed_values=observed)


# --- Connect -------------------------------------------------------------------------


async def prepare_composio_connect(
    db: AsyncSession,
    actor_id: UUID,
    request: ComposioConnectInput,
    *,
    command_id: UUID | None = None,
) -> ApplicationActionDraftContent:
    """A connection's draft: the toolkit as the person's catalogue describes it."""
    desired = ComposioConnectInput.model_validate(request.model_dump())
    await require_personal_mcp_access(db, actor_id)
    await db.commit()
    expected = await _toolkit(actor_id, desired.slug)
    target: dict[str, JsonValue] = {"composio_connect": toolkit_target(expected)}
    return build_action_content(
        actor_id,
        COMPOSIO_CONNECT_OPERATION,
        ComposioConnectPatch(
            composio_connect=ComposioConnectObservation(request=desired, expected=expected)
        ),
        target,
        target,
        command_id=command_id,
    )


async def execute_composio_connect(
    db: AsyncSession,
    actor_id: UUID,
    draft: ApplicationActionDraftContent,
    receipt: PreferenceWriteReceipt,
) -> None:
    """Connect the toolkit; the receipt says connected, authorize or pending."""
    _owned(draft, actor_id, COMPOSIO_CONNECT_OPERATION, canonical_composio_connect)
    selected = ComposioConnectPatch.model_validate(draft.intent).composio_connect
    await check_personal_mcp_write(db, actor_id, draft)
    await db.commit()
    result = await _through_port(
        lambda: get_composio_port().connect(actor_id, selected.request.slug)
    )
    await _receipt(
        db,
        actor_id,
        draft,
        receipt,
        {
            "composio_connect": {
                **toolkit_target(selected.expected),
                "server_id": str(result.server_id),
                "connect_status": result.status,
            }
        },
    )


# --- Disconnect ----------------------------------------------------------------------


async def prepare_composio_disconnect(
    db: AsyncSession,
    actor_id: UUID,
    request: ComposioDisconnectInput,
    *,
    command_id: UUID | None = None,
) -> ApplicationActionDraftContent:
    """A disconnection's draft: the person's server as it stands."""
    desired = ComposioDisconnectInput.model_validate(request.model_dump())
    await require_personal_mcp_access(db, actor_id)
    await db.commit()
    expected = await _server(actor_id, desired.server_id)
    return build_action_content(
        actor_id,
        COMPOSIO_DISCONNECT_OPERATION,
        ComposioDisconnectPatch(
            composio_disconnect=ComposioDisconnectObservation(request=desired, expected=expected)
        ),
        {"composio_disconnect": server_target(expected)},
        {"composio_disconnect": None},
        command_id=command_id,
    )


async def execute_composio_disconnect(
    db: AsyncSession,
    actor_id: UUID,
    draft: ApplicationActionDraftContent,
    receipt: PreferenceWriteReceipt,
) -> None:
    """Disconnect; the receipt says whether Composio could be told."""
    _owned(draft, actor_id, COMPOSIO_DISCONNECT_OPERATION, canonical_composio_disconnect)
    selected = ComposioDisconnectPatch.model_validate(draft.intent).composio_disconnect
    await check_personal_mcp_write(db, actor_id, draft)
    await db.commit()
    cleared = await _through_port(
        lambda: get_composio_port().disconnect(actor_id, selected.request.server_id)
    )
    await _receipt(
        db,
        actor_id,
        draft,
        receipt,
        {"composio_disconnect": {**server_target(selected.expected), "vendor_cleared": cleared}},
    )


# --- Tools ---------------------------------------------------------------------------


async def prepare_composio_tools(
    db: AsyncSession,
    actor_id: UUID,
    request: ComposioToolsInput,
    *,
    command_id: UUID | None = None,
) -> ApplicationActionDraftContent:
    """A choice of tools' draft: the server, what it exposes, what it would expose."""
    desired = ComposioToolsInput.model_validate(request.model_dump())
    await require_personal_mcp_access(db, actor_id)
    await db.commit()
    expected = await _server(actor_id, desired.server_id)
    tools = await _through_port(lambda: get_composio_port().tools(actor_id, desired.server_id))
    offered = {tool.slug for tool in tools}
    if len(set(desired.tools)) != len(desired.tools) or not set(desired.tools) <= offered:
        raise CommandRejected("INVALID_PARAM_VALUE")
    exposed = tuple(tool.slug for tool in tools if tool.exposed)
    return build_action_content(
        actor_id,
        COMPOSIO_TOOLS_OPERATION,
        ComposioToolsPatch(
            composio_tools=ComposioToolsObservation(
                request=desired, expected=expected, exposed=exposed
            )
        ),
        {"composio_tools": tools_target(expected, exposed)},
        {"composio_tools": tools_target(expected, desired.tools)},
        command_id=command_id,
    )


async def execute_composio_tools(
    db: AsyncSession,
    actor_id: UUID,
    draft: ApplicationActionDraftContent,
    receipt: PreferenceWriteReceipt,
) -> None:
    """Expose exactly the chosen tools (the settings' flow holds the cap)."""
    _owned(draft, actor_id, COMPOSIO_TOOLS_OPERATION, canonical_composio_tools)
    selected = ComposioToolsPatch.model_validate(draft.intent).composio_tools
    await check_personal_mcp_write(db, actor_id, draft)
    await db.commit()
    await _through_port(
        lambda: get_composio_port().choose_tools(
            actor_id, selected.request.server_id, list(selected.request.tools)
        )
    )
    await _receipt(db, actor_id, draft, receipt, dict(draft.after))


# --- Amendments ----------------------------------------------------------------------


async def _rebuild(
    old: ApplicationActionDraftContent,
    prepare: Callable[[AsyncSession, UUID], Awaitable[ApplicationActionDraftContent]],
) -> dict[str, object]:
    context = runtime_context_if_running()
    if context is None or context.user_id != old.actor_id:
        raise CommandRejected("FORBIDDEN")
    async with get_db_context() as db:
        revised = await prepare(db, old.actor_id)
        if not await replace_pending_command(db, old, revised, origin=context.application_origin):
            raise CommandRejected("STALE_STATE")
    return revised.model_dump(mode="json")


def _amendment(modified: dict[str, object]) -> object:
    if modified.get("remove_fields"):
        raise CommandRejected("INVALID_INPUT")
    return modified.get("intent")


async def rebuild_composio_connect(
    old: ApplicationActionDraftContent, modified: dict[str, object]
) -> dict[str, object]:
    """An amendment keeps the same toolkit and asks again."""
    desired = ComposioConnectInput.model_validate(_amendment(modified))
    if (
        desired.slug
        != ComposioConnectPatch.model_validate(old.intent).composio_connect.request.slug
    ):
        raise CommandRejected("INVALID_INPUT")
    return await _rebuild(
        old,
        lambda db, actor: prepare_composio_connect(db, actor, desired, command_id=old.command_id),
    )


async def rebuild_composio_disconnect(
    old: ApplicationActionDraftContent, modified: dict[str, object]
) -> dict[str, object]:
    """An amendment keeps the same server and asks again."""
    desired = ComposioDisconnectInput.model_validate(_amendment(modified))
    selected = ComposioDisconnectPatch.model_validate(old.intent).composio_disconnect
    if desired.server_id != selected.request.server_id:
        raise CommandRejected("INVALID_INPUT")
    return await _rebuild(
        old,
        lambda db, actor: prepare_composio_disconnect(
            db, actor, desired, command_id=old.command_id
        ),
    )


async def rebuild_composio_tools(
    old: ApplicationActionDraftContent, modified: dict[str, object]
) -> dict[str, object]:
    """An amendment keeps the same server; its choice of tools may change."""
    desired = ComposioToolsInput.model_validate(_amendment(modified))
    selected = ComposioToolsPatch.model_validate(old.intent).composio_tools
    if desired.server_id != selected.request.server_id:
        raise CommandRejected("INVALID_INPUT")
    return await _rebuild(
        old,
        lambda db, actor: prepare_composio_tools(db, actor, desired, command_id=old.command_id),
    )
