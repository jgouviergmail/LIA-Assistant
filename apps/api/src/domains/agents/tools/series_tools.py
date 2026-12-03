"""Series title, detail and personal-record doors; no model or graph state of their own."""

import json
from typing import Annotated
from uuid import NAMESPACE_URL, UUID, uuid5

from langchain.tools import ToolRuntime
from langchain_core.tools import InjectedToolArg

from src.core.constants import (
    MEDIA_FILM_SEARCH_MAX_CHARS,
    MEDIA_STREAM_SEARCH_MAX,
    MEDIA_TMDB_ID_MAX,
    MEDIA_TOOL_FILM_SEARCH_DEFAULT,
    MEDIA_WATCHLIST_MAX,
)
from src.core.i18n_types import Language
from src.core.run_config import run_id_of
from src.domains.agents.constants import AGENT_SERIES, CONTEXT_DOMAIN_SERIES
from src.domains.agents.context.decorators import ContextSaveMode
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.media import stream_support
from src.domains.agents.media.stream_payloads import detail_payload, work_item, work_payload
from src.domains.agents.media.stream_wordings import (
    KEEP_DESCRIPTION,
    SERIES_ID_DESCRIPTION,
    TITLE_DESCRIPTION,
    TITLE_LIMIT_DESCRIPTION,
)
from src.domains.agents.media.tool_support import cinema_failure, rejected_input, run_language
from src.domains.agents.media.wordings import COUNTRY_DESCRIPTION
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.decorators import connector_tool
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.media.stream_details import read_work_detail
from src.domains.media.stream_models import StreamQuery, StreamWork
from src.domains.media.stream_service import read_title_search
from src.domains.media.watchlist import (
    WatchlistFull,
    drop_work,
    find_kept_work,
    keep_work,
    read_work_page,
)
from src.domains.media.works import TMDBId, WorkRef, WorkSnapshot
from src.infrastructure.database.session import get_db_context

_RuntimeArg = Annotated[ToolRuntime[LiaRuntimeContext, object] | None, InjectedToolArg]


def _id_refusal(identifier: int) -> UnifiedToolOutput | None:
    return (
        None
        if type(identifier) is int and 0 < identifier <= MEDIA_TMDB_ID_MAX
        else rejected_input(SERIES_ID_DESCRIPTION)
    )


@connector_tool(
    name="search_series",
    agent_name=AGENT_SERIES,
    context_domain=CONTEXT_DOMAIN_SERIES,
    category="read",
)
async def search_series_tool(
    query: Annotated[str, TITLE_DESCRIPTION],
    limit: Annotated[int | None, TITLE_LIMIT_DESCRIPTION] = None,
    country: Annotated[str | None, COUNTRY_DESCRIPTION] = None,
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """Search series by title under global admission; preparation is explicitly not a result."""
    tool = "search_series_tool"
    config = validate_runtime_config(runtime, tool)
    if isinstance(config, UnifiedToolOutput):
        return config
    if not query.strip() or len(query) > MEDIA_FILM_SEARCH_MAX_CHARS:
        return rejected_input(TITLE_DESCRIPTION)
    run = run_id_of(runtime.config if runtime else None)
    if not run:
        return rejected_input(
            "A title search requires its execution run identity.", ToolErrorCode.INVALID_INPUT
        )
    language = run_language(runtime)
    try:
        place = await stream_support.person_country(UUID(config.user_id), country, language)
        if isinstance(place, UnifiedToolOutput):
            return place
        code, _ = place
        bound = max(
            1,
            min(
                MEDIA_STREAM_SEARCH_MAX,
                limit if limit is not None else MEDIA_TOOL_FILM_SEARCH_DEFAULT,
            ),
        )
        identity = json.dumps([run, query.strip(), code, language, bound], ensure_ascii=True)
        read = await read_title_search(
            UUID(config.user_id),
            uuid5(NAMESPACE_URL, identity),
            text=query.strip(),
            query=StreamQuery(country=code, language=language, kind="tv"),
            limit=bound,
        )
        if read.result is None:
            return stream_support.pending_answer(read.state.model_dump(mode="json"))
        result = read.result
        if result.failed_sources and not result.works:
            return stream_support.pending_answer(
                {"status": "unavailable", "failed_sources": list(result.failed_sources)}
            )
        return stream_support.works_answer(
            result.works,
            kind="tv",
            country=code,
            tool=tool,
            facts=result.model_dump(mode="json", exclude={"works"}),
        )
    except Exception as exc:
        return cinema_failure(exc, tool)


@connector_tool(
    name="get_series_details",
    agent_name=AGENT_SERIES,
    context_domain=CONTEXT_DOMAIN_SERIES,
    context_save_mode=ContextSaveMode.CURRENT,
    category="read",
)
async def get_series_details_tool(
    tmdb_id: Annotated[TMDBId, SERIES_ID_DESCRIPTION],
    country: Annotated[str | None, COUNTRY_DESCRIPTION] = None,
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """Read a series, preserving absent episode facts and separately unavailable offers."""
    tool = "get_series_details_tool"
    config = validate_runtime_config(runtime, tool)
    if isinstance(config, UnifiedToolOutput):
        return config
    refusal = _id_refusal(tmdb_id)
    if refusal is not None:
        return refusal
    language = run_language(runtime)
    try:
        place = await stream_support.person_country(UUID(config.user_id), country, language)
        if isinstance(place, UnifiedToolOutput):
            return place
        code, _ = place
        detail = await read_work_detail(
            WorkRef(kind="tv", tmdb_id=tmdb_id), country=code, language=language
        )
        if detail is None:
            return rejected_input("TMDB knows no such series.", ToolErrorCode.NOT_FOUND)
        payload = detail_payload(detail, country=code)
        item = work_item(payload, detail.work.ref, tool)
        return UnifiedToolOutput.data_success(
            message="One series read; offers are dated regional observations, not permanent promises.",
            registry_updates={item.id: item},
            structured_data={"series": payload},
        )
    except Exception as exc:
        return cinema_failure(exc, tool)


def _kept_payload(snapshot: WorkSnapshot, country: str) -> dict[str, object]:
    return {
        **work_payload(StreamWork.model_validate(snapshot.model_dump()), country=country),
        "kept": True,
    }


@connector_tool(
    name="get_series_watchlist",
    agent_name=AGENT_SERIES,
    context_domain=CONTEXT_DOMAIN_SERIES,
    category="read",
)
async def get_series_watchlist_tool(runtime: _RuntimeArg = None) -> UnifiedToolOutput:
    """Read every retained series without querying TMDB or claiming current availability."""
    tool = "get_series_watchlist_tool"
    config = validate_runtime_config(runtime, tool)
    if isinstance(config, UnifiedToolOutput):
        return config
    try:
        place = await stream_support.person_country(
            UUID(config.user_id), None, run_language(runtime)
        )
        if isinstance(place, UnifiedToolOutput):
            return place
        code, _ = place
        async with get_db_context() as db:
            rows, total = await read_work_page(
                db, UUID(config.user_id), kind="tv", offset=0, limit=MEDIA_WATCHLIST_MAX
            )
            payloads = [
                _kept_payload(
                    WorkSnapshot(
                        ref=WorkRef(kind="tv", tmdb_id=row.tmdb_id),
                        title=row.title,
                        original_title=row.original_title,
                        release_date=row.release_date,
                        poster_path=row.poster_path,
                    ),
                    code,
                )
                for row in rows
            ]
            registry = [
                work_item(payload, WorkRef(kind="tv", tmdb_id=row.tmdb_id), tool)
                for row, payload in zip(rows, payloads, strict=True)
            ]
        return UnifiedToolOutput.data_success(
            message="Retained series; no current availability was checked.",
            registry_updates={item.id: item for item in registry},
            structured_data={"series": payloads, "total": total, "truncated": False},
        )
    except Exception as exc:
        return cinema_failure(exc, tool)


async def _keep(user_id: UUID, ref: WorkRef, language: Language) -> bool:
    """Duplicate keeps never depend on the provider; SQL never spans its call."""
    async with get_db_context() as db:
        if await find_kept_work(db, user_id, ref) is not None:
            return True
    from_country = await stream_support.person_country(user_id, None, language)
    if isinstance(from_country, UnifiedToolOutput):
        return False
    detail = await read_work_detail(ref, country=from_country[0], language=language)
    if detail is None:
        return False
    snapshot = WorkSnapshot.model_validate(
        detail.work.model_dump(include=set(WorkSnapshot.model_fields))
    )
    async with get_db_context() as db:
        await keep_work(db, user_id, snapshot)
    return True


@connector_tool(
    name="update_series_watchlist",
    agent_name=AGENT_SERIES,
    context_domain=CONTEXT_DOMAIN_SERIES,
    context_save_mode=ContextSaveMode.CURRENT,
    category="write",
)
async def update_series_watchlist_tool(
    tmdb_id: Annotated[TMDBId, SERIES_ID_DESCRIPTION],
    keep: Annotated[bool, KEEP_DESCRIPTION],
    runtime: _RuntimeArg = None,
) -> UnifiedToolOutput:
    """Keep/remove a typed series using the Stream list quota and idempotent persistence door."""
    tool = "update_series_watchlist_tool"
    config = validate_runtime_config(runtime, tool)
    if isinstance(config, UnifiedToolOutput):
        return config
    refusal = _id_refusal(tmdb_id)
    if refusal is not None:
        return refusal
    ref = WorkRef(kind="tv", tmdb_id=tmdb_id)
    try:
        user_id = UUID(config.user_id)
        if keep:
            if not await _keep(user_id, ref, run_language(runtime)):
                return rejected_input("TMDB knows no such series.", ToolErrorCode.NOT_FOUND)
        else:
            async with get_db_context() as db:
                await drop_work(db, user_id, ref)
        return UnifiedToolOutput.action_success(
            message="Series watch list updated.",
            structured_data={"series": {"tmdb_id": tmdb_id, "kind": "tv"}, "kept": keep},
        )
    except WatchlistFull:
        return rejected_input(
            f"The Stream watch list holds at most {MEDIA_WATCHLIST_MAX} films and series.",
            ToolErrorCode.CONSTRAINT_VIOLATION,
        )
    except Exception as exc:
        return cinema_failure(exc, tool)
