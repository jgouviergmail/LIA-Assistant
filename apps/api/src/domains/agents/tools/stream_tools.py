"""Thin catalogue doors for films and series, sharing Stream's selection and admission."""

from typing import Annotated

from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg

from src.domains.agents.constants import (
    AGENT_FILM,
    AGENT_SERIES,
    CONTEXT_DOMAIN_FILMS,
    CONTEXT_DOMAIN_SERIES,
)
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.media.stream_support import list_works
from src.domains.agents.media.stream_wordings import PLATFORM_DESCRIPTION, VIEW_DESCRIPTION
from src.domains.agents.media.wordings import (
    COUNTRY_DESCRIPTION,
    FILM_GENRES_DESCRIPTION,
    FILM_ORIGIN_DESCRIPTION,
    FILMS_LIMIT_DESCRIPTION,
)
from src.domains.agents.tools.decorators import connector_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.stream_models import StreamView
from src.domains.media.stream_platforms import PlatformKey

_RuntimeArg = Annotated[ToolRuntime[LiaRuntimeContext, object] | None, InjectedToolArg]


@connector_tool(
    name="list_stream_films",
    agent_name=AGENT_FILM,
    context_domain=CONTEXT_DOMAIN_FILMS,
    category="read",
)
async def list_stream_films_tool(
    view: Annotated[StreamView | None, VIEW_DESCRIPTION] = None,
    platform: Annotated[PlatformKey | None, PLATFORM_DESCRIPTION] = None,
    genres: Annotated[list[str] | None, FILM_GENRES_DESCRIPTION] = None,
    origin: Annotated[CinemaOrigin | None, FILM_ORIGIN_DESCRIPTION] = None,
    limit: Annotated[int | None, FILMS_LIMIT_DESCRIPTION] = None,
    country: Annotated[str | None, COUNTRY_DESCRIPTION] = None,
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """Read Stream's film selection with its country, cut, failures and original deadlines."""
    return await list_works(
        kind="movie",
        view=view,
        platform=platform,
        genres=genres,
        origin=origin,
        limit=limit,
        country=country,
        runtime=runtime,
    )


@connector_tool(
    name="list_stream_series",
    agent_name=AGENT_SERIES,
    context_domain=CONTEXT_DOMAIN_SERIES,
    category="read",
)
async def list_stream_series_tool(
    view: Annotated[StreamView | None, VIEW_DESCRIPTION] = None,
    platform: Annotated[PlatformKey | None, PLATFORM_DESCRIPTION] = None,
    genres: Annotated[list[str] | None, FILM_GENRES_DESCRIPTION] = None,
    origin: Annotated[CinemaOrigin | None, FILM_ORIGIN_DESCRIPTION] = None,
    limit: Annotated[int | None, FILMS_LIMIT_DESCRIPTION] = None,
    country: Annotated[str | None, COUNTRY_DESCRIPTION] = None,
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """Read Stream's series selection with its country, cut, failures and original deadlines."""
    return await list_works(
        kind="tv",
        view=view,
        platform=platform,
        genres=genres,
        origin=origin,
        limit=limit,
        country=country,
        runtime=runtime,
    )
