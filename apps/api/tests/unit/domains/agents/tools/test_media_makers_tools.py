"""The makers' works for the assistant (ADR-401 amendment 2026-12-17): « Films of the director ».

The two tools read the page's door and answer the works once each, the latest first, apart by
kind (each id in its own namespace), the work asked marked; a maker TMDB could not read is said,
never « no work »; a limit out of bounds is repaired; an unknown work, a bad id and TMDB down are
refusals said by their kind.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from langgraph.store.memory import InMemoryStore

from src.core.constants import (
    MEDIA_TMDB_ID_MAX,
    MEDIA_TOOL_MAKER_WORKS_DEFAULT,
    MEDIA_TOOL_MAKER_WORKS_MAX,
)
from src.domains.agents.data_registry.models import RegistryItemType
from src.domains.agents.media import stream_support
from src.domains.agents.media.makers_manifests import MAKERS_TOOL_MANIFESTS
from src.domains.agents.media.tool_support import cinema_failure
from src.domains.agents.tools import media_makers_tools
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.output import UnifiedToolOutput
from src.domains.connectors.clients.tmdb_client import REASON_TRANSPORT, TmdbError
from src.domains.media.cinema_service import CinemaUnavailable
from src.domains.media.makers import Maker, MakerWork, WorkMakers
from src.domains.media.works import WorkKind, WorkRef
from tests.helpers.runtime_context import make_tool_runtime

pytestmark = pytest.mark.unit

FILMS = media_makers_tools.get_film_directors_works_tool
SERIES = media_makers_tools.get_series_creators_works_tool


def _work(
    tmdb_id: int,
    released: date | None,
    *,
    kind: WorkKind = "movie",
    current: bool = False,
    role: str = "director",
) -> MakerWork:
    return MakerWork(
        kind=kind,
        tmdb_id=tmdb_id,
        title=f"Work {tmdb_id}",
        release=released,
        poster_path=f"/poster-{tmdb_id}.jpg",
        genres=("Drame",),
        role=role,
        current=current,
    )


def _maker(name: str, *works: MakerWork, **over: Any) -> Maker:
    fields: dict[str, Any] = {
        "tmdb_id": sum(map(ord, name)),
        "name": name,
        "role": "director",
        "profile_path": None,
        "status": "used",
        "works": works,
        "total": len(works),
        "truncated": False,
        **over,
    }
    return Maker(**fields)


@contextmanager
def _doors(found: WorkMakers | None | Exception) -> Iterator[AsyncMock]:
    """The person's country (FR) and the page's door, answering ``found``."""
    read = AsyncMock(side_effect=found) if isinstance(found, Exception) else AsyncMock()
    if not isinstance(found, Exception):
        read.return_value = found
    with (
        patch.object(stream_support, "person_country", AsyncMock(return_value=("FR", None))),
        patch.object(media_makers_tools, "read_work_makers", read),
    ):
        yield read


def _runtime() -> Any:
    return make_tool_runtime(store=InMemoryStore(), language="fr")


def _refused(output: UnifiedToolOutput, code: ToolErrorCode) -> None:
    assert output.success is False
    assert output.error_code == code.value


class TestTheWorks:
    async def test_each_work_once_the_latest_first_apart_by_kind_the_one_asked_marked(
        self,
    ) -> None:
        asked = _work(10, date(2016, 11, 10), current=True)
        found = WorkMakers(
            makers=(
                _maker(
                    "Ann",
                    asked,
                    _work(20, date(2019, 4, 2), kind="tv", role="creator"),
                    _work(30, date(2001, 1, 1)),
                ),
                _maker("Bob", asked, _work(40, date(2022, 9, 30)), _work(50, None)),
            )
        )
        with _doors(found) as read:
            output = await FILMS.coroutine(tmdb_id=10, runtime=_runtime())

        assert read.await_args.args == (WorkRef(kind="movie", tmdb_id=10),)
        assert read.await_args.kwargs == {
            "country": "FR",
            "language": "fr",
            "limit": MEDIA_TOOL_MAKER_WORKS_DEFAULT,
        }
        assert output.success
        films = output.structured_data["films"]
        # The latest first, a work with no date last; the one two directors made once.
        assert [film["tmdb_id"] for film in films] == [40, 10, 30, 50]
        assert films[1]["current"] is True
        assert films[1]["made_by"] == [
            {"name": "Ann", "role": "director"},
            {"name": "Bob", "role": "director"},
        ]
        assert films[0]["year"] == 2022 and films[3]["year"] is None
        [series] = output.structured_data["series"]
        assert series["tmdb_id"] == 20
        assert series["made_by"] == [{"name": "Ann", "role": "creator"}]
        # Each a card of its kind, under the ids every sheet's tool files them by.
        assert {key: item.type for key, item in output.registry_updates.items()} == {
            "film_40": RegistryItemType.FILM,
            "film_10": RegistryItemType.FILM,
            "film_30": RegistryItemType.FILM,
            "film_50": RegistryItemType.FILM,
            "series_20": RegistryItemType.SERIES,
        }
        assert output.message.startswith("4 films and 1 series by 2 maker(s)")

    async def test_a_series_creators_works_read_the_series_sheet(self) -> None:
        found = WorkMakers(
            makers=(
                _maker(
                    "Cleo",
                    _work(55, date(2008, 1, 20), kind="tv", current=True, role="creator"),
                    _work(66, date(2019, 10, 11), role="director"),
                    role="creator",
                ),
            )
        )
        with _doors(found) as read:
            output = await SERIES.coroutine(tmdb_id=55, limit=5, runtime=_runtime())

        assert read.await_args.args == (WorkRef(kind="tv", tmdb_id=55),)
        assert [film["tmdb_id"] for film in output.structured_data["films"]] == [66]
        [series] = output.structured_data["series"]
        assert series["current"] is True
        assert output.structured_data["makers"] == [
            {"name": "Cleo", "role": "creator", "status": "used", "total": 2, "truncated": False}
        ]


class TestWhatIsSaid:
    async def test_a_maker_whose_page_could_not_be_read_is_said_never_none(self) -> None:
        found = WorkMakers(
            makers=(
                _maker("Ann", _work(10, date(2016, 1, 1), current=True)),
                _maker("Unread", status="unavailable", total=None),
            )
        )
        with _doors(found):
            output = await FILMS.coroutine(tmdb_id=10, runtime=_runtime())

        unread = output.structured_data["makers"][1]
        assert (unread["status"], unread["total"]) == ("unavailable", None)
        assert "1 maker page(s) could not be read" in output.message

    async def test_a_cut_is_said_with_the_exact_total(self) -> None:
        found = WorkMakers(
            makers=(_maker("Ann", _work(10, date(2016, 1, 1)), total=168, truncated=True),)
        )
        with _doors(found):
            output = await FILMS.coroutine(tmdb_id=10, limit=1, runtime=_runtime())

        assert output.structured_data["makers"][0]["total"] == 168
        assert "Each maker's latest 1 works are listed" in output.message

    async def test_a_work_no_maker_of_which_tmdb_names_is_said(self) -> None:
        with _doors(WorkMakers(makers=())):
            output = await FILMS.coroutine(tmdb_id=10, runtime=_runtime())

        assert output.success
        assert output.structured_data["films"] == []
        assert output.message.startswith("TMDB links this work to no maker's page")


class TestTheCall:
    @pytest.mark.parametrize(
        ("asked", "read"),
        [
            (None, MEDIA_TOOL_MAKER_WORKS_DEFAULT),
            (0, 1),
            (7, 7),
            (MEDIA_TOOL_MAKER_WORKS_MAX + 1_000, MEDIA_TOOL_MAKER_WORKS_MAX),
        ],
    )
    async def test_a_limit_out_of_bounds_is_repaired(self, asked: int | None, read: int) -> None:
        with _doors(WorkMakers(makers=())) as door:
            await FILMS.coroutine(tmdb_id=10, limit=asked, runtime=_runtime())

        assert door.await_args.kwargs["limit"] == read

    @pytest.mark.parametrize("tmdb_id", [0, -3, MEDIA_TMDB_ID_MAX + 1])
    async def test_an_id_out_of_bounds_reads_nothing(self, tmdb_id: int) -> None:
        with _doors(WorkMakers(makers=())) as door:
            output = await SERIES.coroutine(tmdb_id=tmdb_id, runtime=_runtime())

        _refused(output, ToolErrorCode.INVALID_INPUT)
        door.assert_not_awaited()

    async def test_a_work_tmdb_does_not_know_is_not_found(self) -> None:
        with _doors(None):
            output = await SERIES.coroutine(tmdb_id=99, runtime=_runtime())

        _refused(output, ToolErrorCode.NOT_FOUND)
        assert output.message == "TMDB knows no such series."

    @pytest.mark.parametrize("failure", [CinemaUnavailable("no_key"), TmdbError(REASON_TRANSPORT)])
    async def test_tmdb_down_is_said_by_its_kind(self, failure: Exception) -> None:
        with _doors(failure):
            output = await FILMS.coroutine(tmdb_id=10, runtime=_runtime())

        expected = cinema_failure(failure, "get_film_directors_works_tool")
        _refused(output, ToolErrorCode(expected.error_code))


class TestThePublishedBounds:
    def test_the_bounds_the_planner_reads_are_the_ones_the_tool_enforces(self) -> None:
        for manifest in MAKERS_TOOL_MANIFESTS:
            bounds = {
                parameter.name: {c.kind: c.value for c in parameter.constraints}
                for parameter in manifest.parameters
            }
            assert bounds["limit"] == {"minimum": 1, "maximum": MEDIA_TOOL_MAKER_WORKS_MAX}
            assert bounds["tmdb_id"] == {"minimum": 1, "maximum": MEDIA_TMDB_ID_MAX}
