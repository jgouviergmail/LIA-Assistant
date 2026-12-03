"""Assistant Stream doors preserve source failures, identity and cancellation."""

import asyncio
from collections.abc import Iterator
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

import pytest
from langchain.tools import ToolRuntime
from langgraph.store.memory import InMemoryStore

from src.core.constants import MEDIA_TMDB_ID_MAX
from src.domains.agents.context.runtime_context import LiaRuntimeContext
from src.domains.agents.media import stream_support
from src.domains.agents.tools import series_tools, stream_tools
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.media.stream_detail_models import WorkDetail
from src.domains.media.stream_jobs import BuildState
from src.domains.media.stream_models import StreamWork
from src.domains.media.stream_reads import StreamRead
from src.domains.media.stream_search import StreamSearchResult
from src.domains.media.stream_title_jobs import TitleSearchRead
from src.domains.media.works import WorkKind, WorkRef
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit


@pytest.fixture
def reader() -> Iterator[ToolRuntime[LiaRuntimeContext, object]]:
    with patch.object(stream_support, "person_country", AsyncMock(return_value=("FR", None))):
        yield make_tool_runtime(store=InMemoryStore(), language="fr")


@pytest.mark.parametrize(
    "name,kind", [("list_stream_films_tool", "movie"), ("list_stream_series_tool", "tv")]
)
async def test_cold_catalogue_is_preparing_never_empty_success(
    name: str, kind: WorkKind, reader: ToolRuntime[LiaRuntimeContext, object]
) -> None:
    read = AsyncMock(return_value=StreamRead(status="preparing", server_now=datetime.now(UTC)))
    with patch.object(stream_support, "read_stream", read):
        output = await getattr(stream_tools, name).coroutine(runtime=reader)
    assert not output.success
    assert output.structured_data["status"] == "preparing"
    assert output.registry_updates == {}
    assert read.await_args.args[0].kind == kind


async def test_a_platform_asked_of_the_assistant_keeps_the_published_selection(
    reader: ToolRuntime[LiaRuntimeContext, object],
) -> None:
    # The page reads a chosen platform's own listing through a job it polls; a tool answers
    # within its turn, so it asks for the bounded selection and never starts that job.
    read = AsyncMock(return_value=StreamRead(status="preparing", server_now=datetime.now(UTC)))
    with patch.object(stream_support, "read_stream", read):
        await stream_tools.list_stream_films_tool.coroutine(platform="netflix", runtime=reader)
    query = read.await_args.args[0]
    assert query.platform is not None and query.platform.value == "netflix"
    assert read.await_args.kwargs["bounded"] is True


@pytest.mark.parametrize("identifier", [0, -1, MEDIA_TMDB_ID_MAX + 1, True, 1.0])
async def test_invalid_series_id_never_reaches_provider(
    identifier: object, reader: ToolRuntime[LiaRuntimeContext, object]
) -> None:
    read = AsyncMock()
    with patch.object(series_tools, "read_work_detail", read):
        output = await series_tools.get_series_details_tool.coroutine(
            tmdb_id=identifier, runtime=reader
        )
    assert not output.success
    assert output.error_code == ToolErrorCode.INVALID_INPUT.value
    read.assert_not_awaited()


async def test_series_detail_is_external_and_episode_length_stays_distinct(
    reader: ToolRuntime[LiaRuntimeContext, object],
) -> None:
    detail = WorkDetail(
        work=StreamWork(ref=WorkRef(kind="tv", tmdb_id=42), title="Twin"),
        episode_runtime_minutes=48,
        seasons=2,
        availability_unavailable=True,
    )
    with patch.object(series_tools, "read_work_detail", AsyncMock(return_value=detail)):
        output = await series_tools.get_series_details_tool.coroutine(tmdb_id=42, runtime=reader)
    assert output.success
    payload = output.registry_updates["series_42"].payload
    assert payload["episode_runtime_minutes"] == 48
    assert payload["runtime_minutes"] is None
    assert payload["availability_unavailable"] is True


async def test_cancellation_is_propagated_without_fabricated_answer(
    reader: ToolRuntime[LiaRuntimeContext, object],
) -> None:
    with patch.object(stream_support, "read_stream", AsyncMock(side_effect=asyncio.CancelledError)):
        with pytest.raises(asyncio.CancelledError):
            await stream_tools.list_stream_series_tool.coroutine(runtime=reader)


async def test_bad_country_is_a_refusal_before_any_catalogue_call(
    reader: ToolRuntime[LiaRuntimeContext, object],
) -> None:
    refusal = UnifiedToolOutput.failure(
        message="Invalid country.", error_code=ToolErrorCode.INVALID_INPUT.value
    )
    read = AsyncMock()
    with (
        patch.object(stream_support, "person_country", AsyncMock(return_value=refusal)),
        patch.object(stream_support, "read_stream", read),
    ):
        output = await stream_tools.list_stream_series_tool.coroutine(country="UK", runtime=reader)
    assert not output.success
    read.assert_not_awaited()


async def test_title_read_reuses_run_identity_and_keeps_source_failures(
    reader: ToolRuntime[LiaRuntimeContext, object],
) -> None:
    reader.config["metadata"] = {"run_id": "stream-search-test"}
    result = StreamSearchResult(
        works=(StreamWork(ref=WorkRef(kind="tv", tmdb_id=42), title="Twin"),),
        provider_totals={"tv": 39},
        examined=1,
        rejected=0,
        truncated=True,
        offer_failures=(WorkRef(kind="tv", tmdb_id=42),),
        failed_sources=(),
    )
    read = AsyncMock(
        return_value=TitleSearchRead(
            state=BuildState(status="succeeded", attempt="one", epoch="epoch", updated=1),
            result=result,
        )
    )
    with patch.object(series_tools, "read_title_search", read):
        first = await series_tools.search_series_tool.coroutine(query=" Twin ", runtime=reader)
        second = await series_tools.search_series_tool.coroutine(query="Twin", runtime=reader)
    assert first.success and second.success
    assert read.await_args_list[0].args[1] == read.await_args_list[1].args[1]
    assert read.await_args.kwargs["query"].kind == "tv"
    assert first.structured_data["provider_totals"] == {"tv": 39}
    assert first.structured_data["offer_failures"] == [{"kind": "tv", "tmdb_id": 42}]
    assert first.structured_data["truncated"] is True


async def test_unknown_genre_never_broadens_into_all_series(
    reader: ToolRuntime[LiaRuntimeContext, object],
) -> None:
    source = AsyncMock()
    with (
        patch.object(stream_support, "read_work_genres", AsyncMock(return_value=())),
        patch.object(stream_support, "read_stream", source),
    ):
        result = await stream_tools.list_stream_series_tool.coroutine(
            genres=["Unknown genre"], runtime=reader
        )
    assert not result.success and result.error_code == ToolErrorCode.NOT_FOUND.value
    source.assert_not_awaited()
