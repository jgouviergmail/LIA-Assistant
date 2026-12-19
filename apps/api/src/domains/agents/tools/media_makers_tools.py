"""The makers' works for the assistant (ADR-401 amendment 2026-12-17): « Films of the director ».

Two read tools on the page's own door (``domains/media/makers.read_work_makers``): the works of
a film's directors for the film agent, of a series' creators for the series agent. Each answers
the works the latest first in two typed lists, ``films`` and ``series`` — a work two makers made
is listed once, ``made_by`` naming both — and the makers read, each with its status: a page TMDB
could not read is said, never « no work ».

TMDB is the instance's keyless connector: no model, nothing billed; the tool gate records the
consultation like any capability's. The works become cards and the films' list in focus, so
« the second one » is the second film listed.
"""

from __future__ import annotations

from typing import Annotated, Any

from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg

from src.core.constants import (
    MEDIA_TMDB_ID_MAX,
    MEDIA_TOOL_MAKER_WORKS_DEFAULT,
    MEDIA_TOOL_MAKER_WORKS_MAX,
)
from src.domains.agents.constants import (
    AGENT_FILM,
    AGENT_SERIES,
    CONTEXT_DOMAIN_FILMS,
    CONTEXT_DOMAIN_SERIES,
)
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.media import stream_support
from src.domains.agents.media.stream_payloads import work_item
from src.domains.agents.media.stream_wordings import SERIES_ID_DESCRIPTION
from src.domains.agents.media.tool_support import cinema_failure, rejected_input, run_language
from src.domains.agents.media.wordings import (
    COUNTRY_DESCRIPTION,
    MAKER_WORKS_LIMIT_DESCRIPTION,
    TMDB_ID_DESCRIPTION,
)
from src.domains.agents.media.work_identity import WORK_VOCABULARY
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.decorators import connector_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import parse_user_id, validate_runtime_config
from src.domains.media.makers import read_work_makers, release_order
from src.domains.media.makers_api import MakerWorkResponse, WorkMakersResponse, makers_response
from src.domains.media.works import WorkKind, WorkRef

_RuntimeArg = Annotated[ToolRuntime[LiaRuntimeContext, Any], InjectedToolArg]

#: What is said of an id TMDB does not know, by the kind of work it was to name.
_UNKNOWN: dict[WorkKind, str] = {
    "movie": "TMDB knows no such film.",
    "tv": "TMDB knows no such series.",
}


def _limit(asked: int | None) -> int:
    """How many works of each maker: a number out of bounds is repaired, never refused (ADR-184)."""
    wanted = asked if asked is not None else MEDIA_TOOL_MAKER_WORKS_DEFAULT
    return min(max(wanted, 1), MEDIA_TOOL_MAKER_WORKS_MAX)


def _work_payload(work: MakerWorkResponse, made_by: list[dict[str, str]]) -> dict[str, Any]:
    """One work as the model reads it and its card draws it (a film's or a series' card)."""
    return {
        **work.model_dump(mode="json", exclude={"role"}),
        "id": f"{WORK_VOCABULARY[work.kind].domain}_{work.tmdb_id}",
        "year": work.release_date.year if work.release_date else None,
        "tmdb_url": f"https://www.themoviedb.org/{work.kind}/{work.tmdb_id}",
        "made_by": made_by,
    }


def _works(answer: WorkMakersResponse) -> dict[WorkKind, list[dict[str, Any]]]:
    """Every maker's works once each, the latest first, apart by kind.

    A work two makers made (co-directors, a series' two creators) is listed once, ``made_by``
    naming each with what they were to it.
    """
    found: dict[tuple[WorkKind, int], tuple[MakerWorkResponse, list[dict[str, str]]]] = {}
    for maker in answer.makers:
        for work in maker.works:
            _, made_by = found.setdefault((work.kind, work.tmdb_id), (work, []))
            made_by.append({"name": maker.name, "role": work.role})
    ordered = sorted(
        found.values(),
        key=lambda entry: release_order(entry[0].release_date, entry[0].kind, entry[0].tmdb_id),
    )
    works: dict[WorkKind, list[dict[str, Any]]] = {"movie": [], "tv": []}
    for work, made_by in ordered:
        works[work.kind].append(_work_payload(work, made_by))
    return works


def _header(answer: WorkMakersResponse, films: int, series: int, limit: int) -> str:
    """What the answer holds, in figures: TMDB's words are data, never the header's (ADR-347)."""
    if not answer.makers:
        return "TMDB links this work to no maker's page: no maker's works can be listed."
    header = (
        f"{films} films and {series} series by {len(answer.makers)} maker(s), the latest first."
    )
    unread = sum(1 for maker in answer.makers if maker.status == "unavailable")
    if unread:
        header += f" {unread} maker page(s) could not be read: their works are unknown, not none."
    if any(maker.truncated for maker in answer.makers):
        header += f" Each maker's latest {limit} works are listed; their `total` is exact."
    return header


async def _makers_answer(
    kind: WorkKind,
    tmdb_id: int,
    limit: int | None,
    country: str | None,
    runtime: ToolRuntime[LiaRuntimeContext, Any] | None,
    tool: str,
) -> UnifiedToolOutput:
    """The works of the makers of one work, read through the page's door."""
    config = validate_runtime_config(runtime, tool)
    if isinstance(config, UnifiedToolOutput):
        return config
    if not 0 < tmdb_id <= MEDIA_TMDB_ID_MAX:
        return rejected_input(
            f"tmdb_id is a TMDB id: a whole number from 1 to {MEDIA_TMDB_ID_MAX}."
        )
    language = run_language(runtime)
    each = _limit(limit)
    try:
        place = await stream_support.person_country(
            parse_user_id(config.user_id), country, language
        )
        if isinstance(place, UnifiedToolOutput):
            return place
        code, _preferences = place
        found = await read_work_makers(
            WorkRef(kind=kind, tmdb_id=tmdb_id), country=code, language=language, limit=each
        )
    except Exception as exc:
        return cinema_failure(exc, tool)
    if found is None:
        return rejected_input(_UNKNOWN[kind], ToolErrorCode.NOT_FOUND)
    answer = makers_response(found)
    works = _works(answer)
    items = [
        work_item(payload, WorkRef(kind=payload["kind"], tmdb_id=payload["tmdb_id"]), tool)
        for payload in (*works["movie"], *works["tv"])
    ]
    return UnifiedToolOutput.data_success(
        message=_header(answer, len(works["movie"]), len(works["tv"]), each),
        registry_updates={item.id: item for item in items},
        structured_data={
            "makers": [
                maker.model_dump(
                    mode="json", include={"name", "role", "status", "total", "truncated"}
                )
                for maker in answer.makers
            ],
            "films": works["movie"],
            "series": works["tv"],
        },
    )


@connector_tool(
    name="get_film_directors_works",
    agent_name=AGENT_FILM,
    context_domain=CONTEXT_DOMAIN_FILMS,
    category="read",
)
async def get_film_directors_works_tool(
    tmdb_id: Annotated[int, TMDB_ID_DESCRIPTION],
    limit: Annotated[int | None, MAKER_WORKS_LIMIT_DESCRIPTION] = None,
    country: Annotated[str | None, COUNTRY_DESCRIPTION] = None,
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """The works of a film's directors, the latest first: their films and their series."""
    return await _makers_answer(
        "movie", tmdb_id, limit, country, runtime, "get_film_directors_works_tool"
    )


@connector_tool(
    name="get_series_creators_works",
    agent_name=AGENT_SERIES,
    context_domain=CONTEXT_DOMAIN_SERIES,
    category="read",
)
async def get_series_creators_works_tool(
    tmdb_id: Annotated[int, SERIES_ID_DESCRIPTION],
    limit: Annotated[int | None, MAKER_WORKS_LIMIT_DESCRIPTION] = None,
    country: Annotated[str | None, COUNTRY_DESCRIPTION] = None,
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """The works of a series' creators, the latest first: their series and their films."""
    return await _makers_answer(
        "tv", tmdb_id, limit, country, runtime, "get_series_creators_works_tool"
    )
