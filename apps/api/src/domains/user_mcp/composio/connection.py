"""Connecting, verifying and disconnecting the person's Composio toolkits (ADR-413).

A connection claims its row first (``rows.claim_server``), then creates the toolkit's
session at the vendor — releasing the claim when that fails — then either activates it
(a toolkit needing no account, an account already active) or sends the person to the
vendor's Connect Link, whose return carries a single-use state. Every database step runs
in a short session of its own, never across a call to the vendor (ADR-304). A return
that got lost is recovered from the vendor's state (« verify »). Disconnecting removes
what the vendor holds first — the accounts and the session — then the row.
"""

from __future__ import annotations

import json
import secrets
from dataclasses import asdict, dataclass
from typing import Any, Literal, NoReturn
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    COMPOSIO_CALLBACK_PATH,
    REDIS_KEY_COMPOSIO_CONNECT_PREFIX,
)
from src.core.exceptions import BaseAPIException
from src.domains.connectors.clients.composio_client import ComposioClient
from src.domains.connectors.clients.composio_models import (
    ComposioError,
    ComposioSession,
    ComposioTool,
    ComposioToolkit,
)
from src.domains.user_mcp.composio.answers import declared_answers
from src.domains.user_mcp.composio.catalogue import read_toolkits
from src.domains.user_mcp.composio.errors import ComposioRefusal, refuse, refuse_vendor
from src.domains.user_mcp.composio.identity import client_for, composio_user_id
from src.domains.user_mcp.composio.rows import (
    ClaimedServer,
    claim_server,
    load_server,
    with_state,
)
from src.domains.user_mcp.composio.schemas import (
    ComposioConnectResponse,
    ComposioDisconnectResponse,
    ComposioToolItem,
    ComposioToolsResponse,
)
from src.domains.user_mcp.composio.selection import (
    READ_ONLY_TAG,
    SelectionRefused,
    default_tools,
    validated_selection,
)
from src.domains.user_mcp.models import UserMCPServerStatus
from src.domains.user_mcp.platform_credentials import PlatformUnavailableError
from src.domains.user_mcp.platforms import DECLARED_ANSWERS_KEY
from src.domains.user_mcp.service import UserMCPServerService
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.database.session import get_db_context
from src.infrastructure.observability.logging import get_logger

logger = get_logger(__name__)

#: A connected account's status once its authorization is complete.
_ACTIVE = "ACTIVE"

#: How a Connect Link's return went, as the settings page reads it (``?composio=``).
ReturnResult = Literal["connected", "pending", "failed"]


@dataclass(frozen=True, slots=True)
class PendingConnection:
    """What a Connect Link's return is checked against (one use, bounded life).

    Attributes:
        user_id: The account that started it.
        server_id: Its server.
        toolkit: The toolkit's slug.
        account_id: The connected account the link creates (ca_…).
        native: Whether a native shell started it (the return opens the app).
    """

    user_id: str
    server_id: str
    toolkit: str
    account_id: str
    native: bool


@dataclass(frozen=True, slots=True)
class ReturnOutcome:
    """How a Connect Link's return went, as the settings page is told.

    Attributes:
        result: ``connected``, ``pending`` (not authorized yet) or ``failed``.
        toolkit: The toolkit, when the state was readable.
        native: Whether to open the app rather than the web page.
    """

    result: ReturnResult
    toolkit: str | None
    native: bool


async def _client(user_id: UUID) -> ComposioClient:
    try:
        return await client_for(user_id)
    except PlatformUnavailableError:
        refuse(ComposioRefusal.PLATFORM_UNAVAILABLE, 409)


async def _catalogued(user_id: UUID, slug: str) -> ComposioToolkit:
    """A toolkit as the person's catalogue lists it: the reading its tile shows.

    The vendor describes ONE toolkit read alone in another shape (its modes under
    ``auth_config_details``, without the list's ``no_auth`` and ``auth_schemes``): read that
    way, a toolkit needing no account read as one needing a project setup and its
    connection was refused (measured 2026-12-09). One reading decides the tile and the act.

    Raises:
        PlatformUnavailableError: Composio is off, or the connector is not active.
        ComposioError: The vendor failed to list its catalogue.
        BaseAPIException: ``COMPOSIO_NOT_FOUND`` when the catalogue has no such toolkit.
    """
    found = next((kit for kit in await read_toolkits(user_id) if kit.slug == slug), None)
    if found is None:
        refuse(ComposioRefusal.NOT_FOUND, 404)
    return found


async def _session_auth_config(client: ComposioClient, toolkit: ComposioToolkit) -> str | None:
    """The project's auth config a toolkit's session must name, when it needs one.

    None for a toolkit a Composio-managed app, the person's own entry or no account serves.
    A toolkit with none of those gets a session only when the session NAMES the project's
    config (measured 2026-12-09); without one in the project, nothing is created.

    Raises:
        BaseAPIException: ``COMPOSIO_SETUP_REQUIRED`` when the project holds none.
        ComposioError: The vendor failed to list the project's configs.
    """
    if not toolkit.needs_project_auth_config:
        return None
    auth_config = await client.project_auth_config(toolkit.slug)
    if auth_config is None:
        refuse(ComposioRefusal.SETUP_REQUIRED, 409)
    return auth_config


def _callback_base() -> str:
    """The instance's public address a Connect Link brings the person back to."""
    base = getattr(settings, "mcp_user_oauth_callback_base_url", None)
    if not base:
        refuse(ComposioRefusal.RETURN_UNCONFIGURED, 409)
    return str(base)


def _state_key(state: str) -> str:
    return f"{REDIS_KEY_COMPOSIO_CONNECT_PREFIX}{state}"


async def _remember(state: str, pending: PendingConnection) -> None:
    """Keep what a Connect Link's return is checked against, for a bounded time."""
    await (await get_redis_cache()).set(
        _state_key(state),
        json.dumps(asdict(pending)),
        ex=settings.composio_connect_state_ttl_seconds,
    )


async def _take(state: str) -> PendingConnection | None:
    """The return's pending connection — once: a second use finds nothing."""
    raw = await (await get_redis_cache()).getdel(_state_key(state))
    if not raw:
        return None
    try:
        pending = PendingConnection(**json.loads(raw))
        UUID(pending.user_id), UUID(pending.server_id)
    except ValueError, TypeError, AttributeError:
        # Nothing LIA wrote: the return is a failure, never an error in a browser.
        return None
    return pending


async def _release(server_id: UUID, user_id: UUID) -> None:
    """Remove a claim whose session could not be created."""
    async with get_db_context() as db:
        await UserMCPServerService(db).delete_server(server_id, user_id, allow_platform_owned=True)


async def _write(user_id: UUID, server_id: UUID, **columns: object) -> None:
    """Write columns of a server, in a short session of their own."""
    async with get_db_context() as db:
        server = await load_server(db, user_id, server_id)
        for name, value in columns.items():
            setattr(server, name, value)


async def _state_of(user_id: UUID, server_id: UUID) -> tuple[str, dict[str, object]]:
    """A server's toolkit and its platform facts (a copy), read and released at once."""
    async with get_db_context() as db:
        server = await load_server(db, user_id, server_id)
        return str(server.managed_item), with_state(server)


async def _activate(user_id: UUID, server_id: UUID, account_id: str | None) -> None:
    """The toolkit is authorized: the server is usable, its catalogue discovered."""
    async with get_db_context() as db:
        server = await load_server(db, user_id, server_id)
        server.status = UserMCPServerStatus.ACTIVE.value
        server.last_error = None
        server.managed_state = with_state(server, account_id=account_id, phase="connected")
    await _discover(user_id, server_id)


async def _write_session(
    user_id: UUID,
    server_id: UUID,
    session: ComposioSession,
    tools: list[str],
    answers: dict[str, Any],
) -> None:
    """A server's new session: its endpoint, the tools it exposes and what they declare."""
    async with get_db_context() as db:
        server = await load_server(db, user_id, server_id)
        server.url = session.mcp_url
        server.managed_state = with_state(
            server,
            session_id=session.session_id,
            tools=tools,
            phase="session",
            **{DECLARED_ANSWERS_KEY: answers},
        )


async def _discover(user_id: UUID, server_id: UUID) -> None:
    """Read a connected server's catalogue now, holding no transaction while it connects.

    Best effort: a failure is the server's status and error, as for any probe.
    """

    async def end_reads(db: AsyncSession) -> None:
        await db.commit()

    async with get_db_context() as db:
        await UserMCPServerService(db).test_connection(server_id, user_id, before_connect=end_reads)


async def _active_account(client: ComposioClient, user_id: UUID, toolkit: str) -> str | None:
    accounts = await client.list_connected_accounts(composio_user_id(user_id), [toolkit])
    return next((account.id for account in accounts if account.status == _ACTIVE), None)


async def _authorize(
    client: ComposioClient,
    user_id: UUID,
    server_id: UUID,
    toolkit: ComposioToolkit,
    session_id: str,
    native: bool,
) -> ComposioConnectResponse:
    """Activate when nothing remains to authorize, else send the person to the vendor."""
    account_id = await _active_account(client, user_id, toolkit.slug)
    if toolkit.connection == "none" or account_id is not None:
        await _activate(user_id, server_id, account_id)
        return ComposioConnectResponse(server_id=server_id, status="connected")
    state = secrets.token_urlsafe(32)
    callback = f"{_callback_base()}{COMPOSIO_CALLBACK_PATH}?state={state}"
    link = await client.create_link(session_id, toolkit.slug, callback)
    await _remember(
        state,
        PendingConnection(
            str(user_id), str(server_id), toolkit.slug, link.connected_account_id, native
        ),
    )
    async with get_db_context() as db:
        server = await load_server(db, user_id, server_id)
        server.managed_state = with_state(
            server, account_id=link.connected_account_id, phase="awaiting_authorization"
        )
    return ComposioConnectResponse(
        server_id=server_id, status="authorize", redirect_url=link.redirect_url
    )


async def _resume(
    client: ComposioClient,
    user_id: UUID,
    claim: ClaimedServer,
    toolkit: ComposioToolkit,
    native: bool,
) -> ComposioConnectResponse:
    """A toolkit that already has its row: finish or report where it stands."""
    if not claim.is_enabled:
        # Connecting a server the person switched off is switching it back on.
        await _write(user_id, claim.server_id, is_enabled=True)
    if claim.status == UserMCPServerStatus.ACTIVE.value:
        return ComposioConnectResponse(server_id=claim.server_id, status="connected")
    session_id = claim.state.get("session_id")
    if not isinstance(session_id, str):
        # Its session is being created by another request (another tab, a double click).
        return ComposioConnectResponse(server_id=claim.server_id, status="pending")
    return await _authorize(client, user_id, claim.server_id, toolkit, session_id, native)


async def connect_toolkit(user_id: UUID, slug: str, *, native: bool) -> ComposioConnectResponse:
    """Connect a toolkit: its server, its session, then its authorization.

    Args:
        user_id: The account.
        slug: The toolkit.
        native: Whether a native shell asks (its return opens the app).

    Returns:
        Connected, a page to authorize on, or pending elsewhere.

    Raises:
        BaseAPIException: A ``COMPOSIO_*`` refusal.
    """
    client = await _client(user_id)
    try:
        try:
            toolkit = await _catalogued(user_id, slug)
        except PlatformUnavailableError:
            refuse(ComposioRefusal.PLATFORM_UNAVAILABLE, 409)
        auth_config = await _session_auth_config(client, toolkit)
        if toolkit.connection != "none":
            # Refused before anything is created: its authorization could not come back.
            _callback_base()
        async with get_db_context() as db:
            claim = await claim_server(db, user_id, toolkit)
        if not claim.created:
            return await _resume(client, user_id, claim, toolkit, native)
        try:
            listed = await client.list_tools(slug)
            tools = default_tools(listed)
            session = await client.create_session(
                composio_user_id(user_id), slug, tools, auth_config=auth_config
            )
        except ComposioError:
            await _release(claim.server_id, user_id)
            raise
        await _write_session(
            user_id, claim.server_id, session, tools, declared_answers(listed, tools)
        )
        return await _authorize(
            client, user_id, claim.server_id, toolkit, session.session_id, native
        )
    except ComposioError as error:
        refuse_vendor(error)
    finally:
        await client.close()


async def complete_return(state: str, account_id: str | None) -> ReturnOutcome:
    """Settle a Connect Link's return: its state once, then the vendor's own word.

    A browser lands here, so every outcome of the return itself is a result the settings
    page says — a used or unknown state, another account, the vendor's refusal, Composio
    switched off, the server removed meanwhile. Only a failure of LIA's own stores (Redis,
    the database) surfaces as an error, as on any route.

    Args:
        state: The single-use state the link carried.
        account_id: The connected account the vendor names in the return.

    Returns:
        The outcome.
    """
    pending = await _take(state)
    if pending is None:
        return ReturnOutcome("failed", None, False)
    failed = ReturnOutcome("failed", pending.toolkit, pending.native)
    if account_id and account_id != pending.account_id:
        return failed
    user_id, server_id = UUID(pending.user_id), UUID(pending.server_id)
    try:
        client = await client_for(user_id)
    except PlatformUnavailableError:
        return failed
    try:
        account = await client.get_connected_account(pending.account_id)
    except ComposioError as error:
        logger.info("composio_return_unverified", code=error.code.value)
        return failed
    finally:
        await client.close()
    if account.user_id != composio_user_id(user_id) or account.toolkit != pending.toolkit:
        return failed
    if account.status != _ACTIVE:
        return ReturnOutcome("pending", pending.toolkit, pending.native)
    try:
        await _activate(user_id, server_id, account.id)
    except BaseAPIException:
        # The server was removed while the person authorized it.
        logger.info("composio_return_server_gone")
        return failed
    return ReturnOutcome("connected", pending.toolkit, pending.native)


async def verify(user_id: UUID, server_id: UUID) -> None:
    """Recover a return that got lost: ask the vendor whether the toolkit is authorized.

    Raises:
        BaseAPIException: A ``COMPOSIO_*`` refusal.
    """
    toolkit, _ = await _state_of(user_id, server_id)
    client = await _client(user_id)
    try:
        account_id = await _active_account(client, user_id, toolkit)
    except ComposioError as error:
        refuse_vendor(error)
    finally:
        await client.close()
    if account_id is not None:
        await _activate(user_id, server_id, account_id)


async def disconnect(user_id: UUID, server_id: UUID) -> ComposioDisconnectResponse:
    """Remove what the vendor holds for a toolkit, then its server.

    Without the platform (the person's connector is off or gone), the server alone is
    removed — never a server nobody can remove — and the answer says the vendor still
    holds its session and account.

    Returns:
        Whether the vendor's session and accounts were removed too.

    Raises:
        BaseAPIException: A ``COMPOSIO_*`` refusal from the vendor; the server is kept.
    """
    toolkit, state = await _state_of(user_id, server_id)
    try:
        client = await client_for(user_id)
    except PlatformUnavailableError:
        await _release(server_id, user_id)
        return ComposioDisconnectResponse(vendor_cleared=False)
    try:
        for account in await client.list_connected_accounts(composio_user_id(user_id), [toolkit]):
            await client.delete_connected_account(account.id)
        session_id = state.get("session_id")
        if isinstance(session_id, str):
            await client.delete_session(session_id)
    except ComposioError as error:
        refuse_vendor(error)
    finally:
        await client.close()
    await _release(server_id, user_id)
    return ComposioDisconnectResponse(vendor_cleared=True)


async def tools_of(user_id: UUID, server_id: UUID) -> ComposioToolsResponse:
    """Every tool of a server's toolkit, and which the server exposes."""
    toolkit, state = await _state_of(user_id, server_id)
    chosen = state.get("tools")
    exposed = {str(slug) for slug in chosen} if isinstance(chosen, list) else set()
    client = await _client(user_id)
    try:
        tools = await client.list_tools(toolkit)
    except ComposioError as error:
        refuse_vendor(error)
    finally:
        await client.close()
    return ComposioToolsResponse(
        tools=[
            ComposioToolItem(
                slug=tool.slug,
                name=tool.name,
                description=tool.description,
                read_only=READ_ONLY_TAG in tool.tags,
                exposed=tool.slug in exposed,
            )
            for tool in tools
        ],
        cap=settings.mcp_max_tools_per_server,
    )


def _refuse_tools() -> NoReturn:
    refuse(ComposioRefusal.TOOLS_INVALID, 400)


async def choose_tools(user_id: UUID, server_id: UUID, chosen: list[str]) -> None:
    """Expose exactly these tools: the session first, then the server, then its catalogue.

    The choice is part of the server's configuration identity: the catalogue that
    follows is the person's own change, never « the server changed its contract ».

    Raises:
        BaseAPIException: ``COMPOSIO_TOOLS_INVALID``, or another ``COMPOSIO_*`` refusal.
    """
    toolkit, state = await _state_of(user_id, server_id)
    session_id = state.get("session_id")
    if not isinstance(session_id, str):
        refuse(ComposioRefusal.SESSION_MISSING, 409)
    client = await _client(user_id)
    try:
        listed = await client.list_tools(toolkit)
        try:
            selection = validated_selection(chosen, listed)
        except SelectionRefused:
            _refuse_tools()
        await client.update_session(session_id, toolkit, selection)
    except ComposioError as error:
        refuse_vendor(error)
    finally:
        await client.close()
    async with get_db_context() as db:
        server = await load_server(db, user_id, server_id)
        server.managed_state = with_state(
            server,
            tools=selection,
            **{DECLARED_ANSWERS_KEY: declared_answers(listed, selection)},
        )
        connected = server.status == UserMCPServerStatus.ACTIVE.value
    if connected:
        await _discover(user_id, server_id)


def _still_offered(stored: object, current: tuple[ComposioTool, ...]) -> list[str]:
    """The stored choice, without the tools the toolkit no longer offers, within the cap."""
    if not isinstance(stored, list):
        return []
    offered = {tool.slug for tool in current}
    kept = [str(slug) for slug in stored if str(slug) in offered]
    return kept[: settings.mcp_max_tools_per_server]


async def _delete_old_session(client: ComposioClient, session_id: str) -> None:
    """Remove a replaced session; best effort, its server no longer reads it."""
    try:
        await client.delete_session(session_id)
    except ComposioError as error:
        logger.info("composio_old_session_kept", code=error.code.value)


async def repair(user_id: UUID, server_id: UUID) -> None:
    """Give a server a new session (its own was deleted, or the key's project changed).

    The choice of tools is kept, but for the tools the toolkit no longer offers (all
    gone: its defaults); the replaced session is removed once the new one is written.

    Raises:
        BaseAPIException: A ``COMPOSIO_*`` refusal.
    """
    toolkit, state = await _state_of(user_id, server_id)
    client = await _client(user_id)
    try:
        try:
            kit = await _catalogued(user_id, toolkit)
        except PlatformUnavailableError:
            refuse(ComposioRefusal.PLATFORM_UNAVAILABLE, 409)
        auth_config = await _session_auth_config(client, kit)
        current = await client.list_tools(toolkit)
        tools = _still_offered(state.get("tools"), current) or default_tools(current)
        session = await client.create_session(
            composio_user_id(user_id), toolkit, tools, auth_config=auth_config
        )
        account_id = await _active_account(client, user_id, toolkit)
        await _write_session(user_id, server_id, session, tools, declared_answers(current, tools))
        old = state.get("session_id")
        if isinstance(old, str) and old != session.session_id:
            await _delete_old_session(client, old)
    except ComposioError as error:
        refuse_vendor(error)
    finally:
        await client.close()
    if account_id is not None:
        await _activate(user_id, server_id, account_id)


__all__ = [
    "PendingConnection",
    "ReturnOutcome",
    "ReturnResult",
    "choose_tools",
    "complete_return",
    "connect_toolkit",
    "disconnect",
    "repair",
    "tools_of",
    "verify",
]
