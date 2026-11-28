"""The Media vocabularies exist in two languages and must say the same thing.

TypeScript cannot import a Python enum: the page's chips and filters read
``apps/web/src/types/media.ts``, while the API validates against the enums of
``domains/media``. A view the page offers and the API refuses is a 422 behind a chip;
a genre the API serves that the page does not know is a badge it cannot name. The
backend is the authority; this test holds the frontend copy to it (the
``test_execution_mode_frontend_sync`` precedent).
"""

from __future__ import annotations

import re
from enum import StrEnum
from pathlib import Path
from typing import TypeAliasType, get_args

import pytest

from src.core.constants import MEDIA_IMAGE_VARIANTS, SERVICE_NOT_SET_UP_ERROR_CODE
from src.domains.media.cinema_origins import ORIGIN_AREAS, ORIGIN_COUNTRIES, CinemaOrigin
from src.domains.media.schemas import CinemaPickState, KeptState, TonightPool
from src.domains.media.tv_genres import TvGenre
from src.domains.media.tv_windows import TimeSlice
from src.domains.media.views import CinemaView, TvView
from src.domains.media.xmltv_parser import CREDIT_ROLES
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit


def _frontend_source() -> str:
    path = Path(repo_root_or_skip()) / "apps" / "web" / "src" / "types" / "media.ts"
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    return path.read_text(encoding="utf-8")


def _tuple_values(source: str, name: str) -> list[str]:
    """Read one ``export const NAME = [...] as const`` tuple, in its order."""
    match = re.search(rf"export const {name} = \[(.*?)\] as const", source, re.S)
    assert match, f"{name} is not declared as an `as const` tuple"
    return re.findall(r"'([a-z_]+)'", match.group(1))


@pytest.mark.parametrize(
    ("name", "enum"),
    [
        ("TV_VIEWS", TvView),
        ("CINEMA_VIEWS", CinemaView),
        ("TV_GENRES", TvGenre),
        ("TIME_SLICES", TimeSlice),
    ],
)
def test_the_page_speaks_the_api_vocabulary(name: str, enum: type[StrEnum]) -> None:
    """Every value, in the API's order (the page shows its chips in that order)."""
    assert _tuple_values(_frontend_source(), name) == [member.value for member in enum]


def test_the_page_offers_exactly_the_origins_the_api_reads() -> None:
    """The countries then the parts of the world, in the API's order.

    An origin the page offers and the API refuses is a 422 behind a list; one the API reads
    and the page does not offer is a cut nobody can ask for. The page keeps them as two
    lists (it draws them as two groups), each held to its side of the API's own split.
    """
    source = _frontend_source()
    countries = _tuple_values(source, "CINEMA_ORIGIN_COUNTRIES")
    areas = _tuple_values(source, "CINEMA_ORIGIN_AREAS")
    assert countries + areas == [origin.value for origin in CinemaOrigin]
    assert countries == [origin.value for origin in ORIGIN_COUNTRIES]
    assert areas == [origin.value for origin in ORIGIN_AREAS]


def test_the_page_reads_a_service_not_set_up_by_its_code() -> None:
    """The settings tell an instance with no cinema from TMDB not answering by this code."""
    path = Path(repo_root_or_skip()) / "apps" / "web" / "src" / "lib" / "api-error.ts"
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    source = path.read_text(encoding="utf-8")
    assert f"export const SERVICE_NOT_SET_UP = '{SERVICE_NOT_SET_UP_ERROR_CODE}';" in source


def test_the_page_asks_only_the_frames_the_proxy_draws() -> None:
    """A frame the page names and the route refuses is a 422 where a picture should be."""
    assert _tuple_values(_frontend_source(), "MEDIA_IMAGE_VARIANTS") == list(MEDIA_IMAGE_VARIANTS)


def test_the_page_names_every_credit_role_the_parser_keeps() -> None:
    """A role the parser keeps and the page cannot name would be a heading with no words."""
    assert tuple(_tuple_values(_frontend_source(), "CREDIT_ROLES")) == CREDIT_ROLES


@pytest.mark.parametrize(
    ("name", "alias"),
    [
        ("TONIGHT_POOLS", TonightPool),
        ("CINEMA_PICK_STATES", CinemaPickState),
        ("KEPT_STATES", KeptState),
    ],
)
def test_the_page_speaks_tonight_s_vocabulary(name: str, alias: TypeAliasType) -> None:
    """Tonight's states (lot I): the card and « tonight for me » say why a source is empty."""
    assert _tuple_values(_frontend_source(), name) == list(get_args(alias.__value__))
