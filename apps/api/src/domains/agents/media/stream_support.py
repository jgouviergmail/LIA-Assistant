"""Shared Stream orchestration: short preference reads and explicit source states."""

from uuid import UUID

from langchain.tools import ToolRuntime

from src.core.constants import (
    MEDIA_TOOL_FILMS_DEFAULT,
    MEDIA_TOOL_FILMS_MAX,
    MEDIA_TOOL_NAME_MAX_CHARS,
    MEDIA_TV_FILTER_VALUES_MAX,
)
from src.core.i18n_types import Language
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.media.payloads import name_key
from src.domains.agents.media.stream_payloads import work_item, work_payload
from src.domains.agents.media.tool_support import (
    asked_country,
    cinema_failure,
    rejected_input,
    run_language,
)
from src.domains.agents.media.work_identity import WORK_VOCABULARY
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.agents.tools.runtime_helpers import validate_runtime_config
from src.domains.media.cinema_origins import CinemaOrigin
from src.domains.media.cinema_service import read_work_genres
from src.domains.media.models import MediaPreferences
from src.domains.media.preferences import effective_country, load_preferences
from src.domains.media.stream_models import GenreRef, StreamQuery, StreamView, StreamWork
from src.domains.media.stream_platforms import PlatformKey
from src.domains.media.stream_service import read_stream
from src.domains.media.works import WorkKind
from src.infrastructure.database.session import get_db_context


async def person_country(
    user_id: UUID, asked: str | None, language: Language
) -> tuple[str, MediaPreferences | None] | UnifiedToolOutput:
    """Resolve preferences once, releasing SQL before every source wait."""
    code = asked_country(asked)
    if isinstance(code, UnifiedToolOutput):
        return code
    async with get_db_context() as db:
        preferences = await load_preferences(db, user_id)
    return code or effective_country(preferences, language), preferences


async def genre_refs(
    names: list[str] | None, kind: WorkKind, language: Language
) -> tuple[tuple[GenreRef, ...], list[str]] | UnifiedToolOutput:
    """Resolve names within one namespace, retaining unmatched filters explicitly."""
    if not names:
        return (), []
    if len(names) > MEDIA_TV_FILTER_VALUES_MAX or any(
        not name.strip() or len(name) > MEDIA_TOOL_NAME_MAX_CHARS for name in names
    ):
        return rejected_input(
            f"At most {MEDIA_TV_FILTER_VALUES_MAX} genre names, each 1 to {MEDIA_TOOL_NAME_MAX_CHARS} characters."
        )
    known = {name_key(genre.name): genre.id for genre in await read_work_genres(kind, language)}
    unknown = [name for name in names if name_key(name) not in known]
    refs = tuple(
        GenreRef(kind=kind, tmdb_id=value)
        for value in dict.fromkeys(
            known[name_key(name)] for name in names if name_key(name) in known
        )
    )
    if not refs:
        return rejected_input(
            "No requested genre matches the source vocabulary.", ToolErrorCode.NOT_FOUND
        )
    return refs, unknown


def works_answer(
    works: tuple[StreamWork, ...],
    *,
    kind: WorkKind,
    country: str,
    tool: str,
    facts: dict[str, object],
) -> UnifiedToolOutput:
    """One typed list, never merged by bare numeric id; source words stay in the data block."""
    payloads = [work_payload(work, country=country) for work in works]
    registry = [
        work_item(payload, work.ref, tool) for payload, work in zip(payloads, works, strict=True)
    ]
    return UnifiedToolOutput.data_success(
        message="Dated source facts; availability is regional and expires at its stated deadline.",
        registry_updates={item.id: item for item in registry},
        structured_data={WORK_VOCABULARY[kind].result_key: payloads, **facts},
    )


def pending_answer(facts: dict[str, object]) -> UnifiedToolOutput:
    """Preparation/refusal is never a successful empty search or a completion promise."""
    return UnifiedToolOutput.failure(
        message=f"Stream source state: {facts.get('status')}. No absence was established; retry only on a later explicit request.",
        error_code=ToolErrorCode.EXTERNAL_API_ERROR.value,
        metadata=facts,
    ).model_copy(update={"structured_data": facts})


async def list_works(
    *,
    kind: WorkKind,
    view: StreamView | None,
    platform: PlatformKey | None,
    genres: list[str] | None,
    origin: CinemaOrigin | None,
    limit: int | None,
    country: str | None,
    runtime: ToolRuntime[LiaRuntimeContext, object] | None,
) -> UnifiedToolOutput:
    """Use the same bounded, frozen selection as the page; no assistant-only discovery."""
    vocabulary = WORK_VOCABULARY[kind]
    tool = f"list_stream_{vocabulary.result_key}_tool"
    config = validate_runtime_config(runtime, tool)
    if isinstance(config, UnifiedToolOutput):
        return config
    language = run_language(runtime)
    try:
        place = await person_country(UUID(config.user_id), country, language)
        if isinstance(place, UnifiedToolOutput):
            return place
        code, preferences = place
        resolved = await genre_refs(genres, kind, language)
        if isinstance(resolved, UnifiedToolOutput):
            return resolved
        refs, unmatched = resolved
        query = StreamQuery(
            country=code,
            language=language,
            kind=kind,
            view=view or (preferences.stream_view if preferences else "all"),
            platform=platform,
            genres=refs,
            origin=origin,
        )
        read = await read_stream(
            query,
            generation=None,
            offset=0,
            limit=max(
                1,
                min(MEDIA_TOOL_FILMS_MAX, limit if limit is not None else MEDIA_TOOL_FILMS_DEFAULT),
            ),
            # A tool answers within its turn: it keeps the published selection, where the page
            # reads a chosen platform's own listing through a job it polls (ADR-401 §23).
            bounded=True,
        )
        facts = read.model_dump(mode="json", exclude={"page"})
        page = read.page
        if page is None:
            return pending_answer(facts)
        return works_answer(
            tuple(item.work for item in page.items),
            kind=kind,
            country=code,
            tool=tool,
            facts={
                **facts,
                **page.model_dump(mode="json", exclude={"items"}),
                "unmatched_genres": unmatched,
                "truncated": len(page.items) < page.total,
            },
        )
    except Exception as exc:
        return cinema_failure(exc, tool)
