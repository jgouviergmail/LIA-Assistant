"""The Composio routes: the catalogue, a connection and its return, a server's tools.

Mounted under the MCP capability AND the Composio one (the router is the ability,
ADR-280). Every route but the return authenticates the person; the return is proved by
its single-use state, since it may land in a system browser without the app's session
(a native shell). The request's session is committed before any call to the vendor:
nothing is held across a wait (ADR-304).
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import (
    COMPOSIO_CATALOGUE_PAGE_SIZE_DEFAULT,
    COMPOSIO_CATALOGUE_PAGE_SIZE_MAX,
    COMPOSIO_RETURN_PARAM,
    COMPOSIO_RETURN_SECTION,
    COMPOSIO_RETURN_TOOLKIT_PARAM,
    MCP_USER_OAUTH_REDIRECT_PATH,
)
from src.core.dependencies import get_db
from src.core.native_client import detect_native_client, is_native_client
from src.core.native_deep_link import NativeDeepLinkHost
from src.core.oauth.native_return import oauth_return_redirect
from src.core.private_input_route import PrivateApplicationInputRoute
from src.core.session_dependencies import get_current_active_session
from src.domains.connectors.clients.composio_models import ComposioError
from src.domains.feature_switches.guard import capability_dependencies
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.user_mcp.composio import connection, setup
from src.domains.user_mcp.composio.catalogue import CatalogueQuery, catalogue_page, read_toolkits
from src.domains.user_mcp.composio.errors import ComposioRefusal, refuse, refuse_vendor
from src.domains.user_mcp.composio.schemas import (
    ComposioCataloguePage,
    ComposioConnectResponse,
    ComposioDisconnectResponse,
    ComposioSetupForm,
    ComposioSetupRequest,
    ComposioSetupResult,
    ComposioToolsRequest,
    ComposioToolsResponse,
    ToolkitState,
)
from src.domains.user_mcp.models import UserMCPServer
from src.domains.user_mcp.platform_credentials import PlatformUnavailableError
from src.domains.user_mcp.platforms import ManagedPlatform
from src.domains.user_mcp.projection import owned_server_response
from src.domains.user_mcp.schemas import UserMCPServerResponse
from src.domains.user_mcp.service import UserMCPServerService
from src.domains.users.models import User

#: A toolkit's slug, as the vendor spells every one.
_Slug = Annotated[str, Path(min_length=1, max_length=100, pattern=r"^[a-z0-9_\-]+$")]

router = APIRouter(
    prefix="/mcp/composio",
    tags=["Composio"],
    # A project auth config is created from the person's secrets: no answer echoes a
    # refused value, and none is cached (the whole router: every answer is the person's).
    route_class=PrivateApplicationInputRoute,
    dependencies=[
        *capability_dependencies(PlatformCapability.MCP),
        *capability_dependencies(PlatformCapability.COMPOSIO),
        # A Connect Link leaves for a system browser in a native shell (ADR-246).
        Depends(detect_native_client),
    ],
)


async def _server_answer(db: AsyncSession, user: User, server_id: UUID) -> UserMCPServerResponse:
    service = UserMCPServerService(db)
    return await owned_server_response(
        db, await service.get_with_ownership_check(server_id, user.id), service
    )


@router.get(
    "/toolkits",
    response_model=ComposioCataloguePage,
    summary="Read the Composio catalogue",
    description="One page of the person's Composio catalogue, its exact total and categories.",
)
async def list_toolkits(
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
    q: Annotated[str, Query(max_length=200)] = "",
    category: Annotated[str | None, Query(max_length=100)] = None,
    state: ToolkitState | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[
        int, Query(ge=1, le=COMPOSIO_CATALOGUE_PAGE_SIZE_MAX)
    ] = COMPOSIO_CATALOGUE_PAGE_SIZE_DEFAULT,
) -> ComposioCataloguePage:
    """The catalogue page, the person's servers read before the vendor is."""
    rows = list(
        await db.scalars(
            select(UserMCPServer).where(
                UserMCPServer.user_id == user.id,
                UserMCPServer.managed_by == ManagedPlatform.COMPOSIO.value,
            )
        )
    )
    await db.commit()
    try:
        toolkits = await read_toolkits(user.id)
    except PlatformUnavailableError:
        refuse(ComposioRefusal.PLATFORM_UNAVAILABLE, 409)
    except ComposioError as error:
        refuse_vendor(error)
    query = CatalogueQuery(q, category, state, offset, limit)
    return catalogue_page(toolkits, rows, query)


@router.post(
    "/toolkits/{slug}/connect",
    response_model=ComposioConnectResponse,
    summary="Connect a Composio toolkit",
    description="Create the toolkit's server and session, then authorize it if it needs to.",
)
async def connect_toolkit(
    slug: _Slug,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ComposioConnectResponse:
    """Connect a toolkit; nothing is held while the vendor is asked."""
    await db.commit()
    return await connection.connect_toolkit(user.id, slug, native=is_native_client())


@router.get(
    "/toolkits/{slug}/setup",
    response_model=ComposioSetupForm,
    summary="What a toolkit's project auth config asks",
    description=(
        "The values creating the toolkit's auth config in the person's Composio project "
        "asks for, the address to register at the provider, and whether one exists."
    ),
)
async def setup_form(
    slug: _Slug,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ComposioSetupForm:
    """Read the toolkit's setup; nothing is held while the vendor is asked."""
    await db.commit()
    return await setup.setup_form(user.id, slug)


@router.post(
    "/toolkits/{slug}/setup",
    response_model=ComposioSetupResult,
    summary="Create a toolkit's project auth config",
    description=(
        "Create the toolkit's auth config in the person's Composio project from their own "
        "values: sent to Composio once, kept, logged and answered nowhere by LIA."
    ),
)
async def create_setup(
    slug: _Slug,
    request: ComposioSetupRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ComposioSetupResult:
    """Create the config; nothing is held while the vendor is asked."""
    await db.commit()
    await setup.create_setup(user.id, slug, request.mode, request.values)
    return ComposioSetupResult(configured=True)


@router.get(
    "/callback",
    summary="Return from a Composio Connect Link",
    description="Settle a Connect Link's return by its single-use state, then open settings.",
)
async def connect_return(
    state: Annotated[str, Query(min_length=1, max_length=200)],
    connected_account_id: Annotated[str | None, Query(max_length=100)] = None,
) -> RedirectResponse:
    """Say how the authorization went on the surface that started it."""
    outcome = await connection.complete_return(state, connected_account_id)
    params = {"section": COMPOSIO_RETURN_SECTION, COMPOSIO_RETURN_PARAM: outcome.result}
    if outcome.toolkit:
        params[COMPOSIO_RETURN_TOOLKIT_PARAM] = outcome.toolkit
    return oauth_return_redirect(
        is_native=outcome.native,
        host=NativeDeepLinkHost.MCP_CALLBACK,
        path=MCP_USER_OAUTH_REDIRECT_PATH,
        params=params,
    )


@router.post(
    "/servers/{server_id}/verify",
    response_model=UserMCPServerResponse,
    summary="Verify a Composio toolkit's authorization",
    description="Recover a lost return: activate the server when the vendor says it is authorized.",
)
async def verify_server(
    server_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> UserMCPServerResponse:
    """Ask the vendor, then answer the server as it now stands."""
    await db.commit()
    await connection.verify(user.id, server_id)
    return await _server_answer(db, user, server_id)


@router.post(
    "/servers/{server_id}/repair",
    response_model=UserMCPServerResponse,
    summary="Repair a Composio server",
    description="Give the server a new Composio session, keeping its chosen tools.",
)
async def repair_server(
    server_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> UserMCPServerResponse:
    """A new session, then the server as it now stands."""
    await db.commit()
    await connection.repair(user.id, server_id)
    return await _server_answer(db, user, server_id)


@router.get(
    "/servers/{server_id}/tools",
    response_model=ComposioToolsResponse,
    summary="Read a Composio server's tools",
    description="Every tool of the server's toolkit, and which the server exposes.",
)
async def server_tools(
    server_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ComposioToolsResponse:
    """The toolkit's tools, read on the person's key."""
    await db.commit()
    return await connection.tools_of(user.id, server_id)


@router.put(
    "/servers/{server_id}/tools",
    response_model=UserMCPServerResponse,
    summary="Choose a Composio server's tools",
    description="Expose exactly these tools, within the per-server cap.",
)
async def choose_server_tools(
    server_id: UUID,
    body: ComposioToolsRequest,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> UserMCPServerResponse:
    """The session first, then the server, then its catalogue."""
    await db.commit()
    await connection.choose_tools(user.id, server_id, body.tools)
    return await _server_answer(db, user, server_id)


@router.delete(
    "/servers/{server_id}",
    response_model=ComposioDisconnectResponse,
    summary="Disconnect a Composio toolkit",
    description="Remove the vendor's account and session for the toolkit, then its server.",
)
async def disconnect_server(
    server_id: UUID,
    user: User = Depends(get_current_active_session),
    db: AsyncSession = Depends(get_db),
) -> ComposioDisconnectResponse:
    """The vendor's part first, then the row; said when the vendor could not be reached."""
    await db.commit()
    return await connection.disconnect(user.id, server_id)
