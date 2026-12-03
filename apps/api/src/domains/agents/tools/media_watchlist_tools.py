"""The watch list's tools (Media, lot G): the films a person keeps to watch.

``get_watchlist_tool`` reads the selected list's films, newest first, without a TV read;
``update_watchlist_tool`` keeps one film or takes it out of that independent list —
a ``reversible`` act, undone by the opposite call (ADR-263). They read and write through
the page's door (``media.watchlist``): a film is kept with TMDB's snapshot (read with no
session open, ADR-304), within the list's ceiling, held under the account's lock.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg

from src.core.constants import MEDIA_TMDB_ID_MAX, MEDIA_WATCHLIST_MAX
from src.core.i18n_types import Language
from src.domains.agents.constants import AGENT_FILM, CONTEXT_DOMAIN_FILMS
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.context.schemas import ContextSaveMode
from src.domains.agents.media.payloads import film_item, watchlist_film_payload
from src.domains.agents.media.tool_support import cinema_failure, rejected_input, run_language
from src.domains.agents.media.wordings import (
    TMDB_ID_DESCRIPTION,
    WATCHLIST_KEEP_DESCRIPTION,
    WATCHLIST_SCOPE_DESCRIPTION,
)
from src.domains.agents.registry.value_dispositions import BEHAVIOUR_SWITCH
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.decorators import connector_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import (
    handle_tool_exception,
    parse_user_id,
    validate_runtime_config,
)
from src.domains.media.cinema_service import read_film_detail
from src.domains.media.models import MediaWatchlistItem
from src.domains.media.preferences import effective_country, load_preferences
from src.domains.media.watchlist import (
    WatchlistFull,
    drop_film,
    find_kept,
    item_response,
    keep_film,
    read_page,
    snapshot_of,
)
from src.domains.media.works import WatchlistScope
from src.infrastructure.database.session import get_db_context

_RuntimeArg = Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg]


async def _country_of(user_id: UUID, language: Language) -> str:
    """The person's country (their choice, else their language's), on a session of its own."""
    async with get_db_context() as db:
        preferences = await load_preferences(db, user_id)
    return effective_country(preferences, language)


@connector_tool(
    name="get_watchlist",
    agent_name=AGENT_FILM,
    context_domain=CONTEXT_DOMAIN_FILMS,
    category="read",
)
async def get_watchlist_tool(
    scope: Annotated[WatchlistScope, WATCHLIST_SCOPE_DESCRIPTION, BEHAVIOUR_SWITCH] = "cinema",
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """Read the selected list's films without a provider request or TV commentary."""
    config = validate_runtime_config(runtime, "get_watchlist_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    user_id = parse_user_id(config.user_id)
    try:
        async with get_db_context() as db:
            # The whole list, bounded by its ceiling: « is it on my list? » is never a
            # « no » for a film kept long ago.
            rows, total = await read_page(
                db, user_id, scope=scope, offset=0, limit=MEDIA_WATCHLIST_MAX
            )
    except Exception as exc:
        return handle_tool_exception(exc, "get_watchlist_tool", None)
    films = [watchlist_film_payload(item_response(row)) for row in rows]
    message = f"{total} films on the watch list." if total else "The watch list holds no film."
    return UnifiedToolOutput.data_success(
        message=message,
        registry_updates={film["id"]: film_item(film, "get_watchlist_tool") for film in films},
        structured_data={
            "films": films,
            "total": total,
            "scope": scope,
        },
    )


async def _keep(
    user_id: UUID, tmdb_id: int, language: Language, scope: WatchlistScope
) -> MediaWatchlistItem | None:
    """The person's row for the film, kept now if it was not; ``None`` when TMDB knows none."""
    async with get_db_context() as db:
        existing = await find_kept(db, user_id, tmdb_id, scope=scope)
    if existing is not None:
        return existing
    code = await _country_of(user_id, language)
    detail = await read_film_detail(tmdb_id, country_code=code, language=language)
    if detail is None:
        return None
    async with get_db_context() as db:
        return await keep_film(db, user_id, snapshot_of(detail.film), scope=scope)


@connector_tool(
    name="update_watchlist",
    agent_name=AGENT_FILM,
    context_domain=CONTEXT_DOMAIN_FILMS,
    # The film acted on is in focus: the list the person picked it from stays whole.
    context_save_mode=ContextSaveMode.CURRENT,
    category="write",
)
async def update_watchlist_tool(
    tmdb_id: Annotated[int, TMDB_ID_DESCRIPTION],
    keep: Annotated[bool, WATCHLIST_KEEP_DESCRIPTION],
    scope: Annotated[WatchlistScope, WATCHLIST_SCOPE_DESCRIPTION, BEHAVIOUR_SWITCH] = "cinema",
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """Keep a film to watch, or take it out of the person's watch list."""
    config = validate_runtime_config(runtime, "update_watchlist_tool")
    if isinstance(config, UnifiedToolOutput):
        return config
    if not 0 < tmdb_id <= MEDIA_TMDB_ID_MAX:
        return rejected_input(
            f"tmdb_id is a TMDB id: a whole number from 1 to {MEDIA_TMDB_ID_MAX}."
        )
    user_id = parse_user_id(config.user_id)
    if not keep:
        try:
            async with get_db_context() as db:
                held = await drop_film(db, user_id, tmdb_id, scope=scope)
        except Exception as exc:
            return handle_tool_exception(exc, "update_watchlist_tool", None)
        return UnifiedToolOutput.data_success(
            message="Taken out of the watch list." if held else "The watch list did not hold it.",
            structured_data={"film": {"tmdb_id": tmdb_id}, "kept": False, "scope": scope},
        )
    try:
        item = await _keep(user_id, tmdb_id, run_language(runtime), scope)
    except WatchlistFull:
        return rejected_input(
            f"This watch list holds its {MEDIA_WATCHLIST_MAX} works: take one out first.",
            ToolErrorCode.CONSTRAINT_VIOLATION,
        )
    except Exception as exc:
        return cinema_failure(exc, "update_watchlist_tool")
    if item is None:
        return rejected_input("TMDB knows no such film.", ToolErrorCode.NOT_FOUND)
    film = watchlist_film_payload(item_response(item))
    # TMDB's words are data: the header names none of them (ADR-347).
    return UnifiedToolOutput.data_success(
        message="Kept on the watch list.",
        registry_updates={film["id"]: film_item(film, "update_watchlist_tool")},
        structured_data={"film": film, "kept": True, "scope": scope},
    )
