"""The page reads Composio in the API's words, and only those (ADR-411, ADR-413).

The web words every refusal the API can send (``errors.ComposioRefusal``) and no other —
an unknown one would fall back to the generic failure in silence, a stale one is a
translation nobody reads (ADR-303). The settings page reads a Connect Link's return
under the parameter and results the API writes, draws logos from the one host the API
keeps them on, and reads each answer through a schema naming exactly the fields the
API's model declares. TypeScript is erased at run time: Python reads the SOURCE.
"""

from __future__ import annotations

import re
import typing
from pathlib import Path

import pytest
from pydantic import BaseModel

from src.core.constants import (
    COMPOSIO_CATALOGUE_PAGE_SIZE_MAX,
    COMPOSIO_LOGO_HOST,
    COMPOSIO_RETURN_PARAM,
    COMPOSIO_RETURN_TOOLKIT_PARAM,
)
from src.domains.user_mcp.composio.connection import ReturnResult
from src.domains.user_mcp.composio.errors import ComposioRefusal
from src.domains.user_mcp.composio.schemas import (
    ComposioCataloguePage,
    ComposioConnectResponse,
    ComposioDisconnectResponse,
    ComposioSetupField,
    ComposioSetupForm,
    ComposioSetupResult,
    ComposioSetupScheme,
    ComposioToolItem,
    ComposioToolkitItem,
    ComposioToolsResponse,
)

pytestmark = pytest.mark.unit

_SOURCE_DIR = Path(__file__).resolve().parents[6] / "web" / "src"
_SOURCE = (_SOURCE_DIR / "lib" / "composio.ts").read_text(encoding="utf-8")


def _constant(name: str) -> str:
    match = re.search(rf"export const {name} = (\[[^\]]*\]|'[^']*')", _SOURCE)
    assert match is not None, f"{name} moved: update this contract test"
    return match.group(1)


def _words(name: str) -> list[str]:
    return re.findall(r"'([A-Za-z_]+)'", _constant(name))


def _schema_fields(name: str) -> set[str]:
    """The keys of a web schema's own object: its braces matched, nested objects left out."""
    opening = f"export const {name} = z.object({{"
    start = _SOURCE.find(opening)
    assert start != -1, f"{name} moved: update this contract test"
    body_start = start + len(opening)
    depth, end = 1, body_start
    while depth:
        depth += {"{": 1, "}": -1}.get(_SOURCE[end], 0)
        end += 1
    body = re.sub(r"/\*\*.*?\*/", "", _SOURCE[body_start : end - 1], flags=re.S)
    while re.search(r"\{[^{}]*\}", body):
        body = re.sub(r"\{[^{}]*\}", "", body)
    return {m.group(1) for m in re.finditer(r"(?:^|[,\n(])\s*(\w+):", body)}


def test_the_web_words_every_refusal_the_api_sends_and_no_other() -> None:
    assert _words("COMPOSIO_REFUSALS") == [member.value for member in ComposioRefusal]


def test_the_return_is_read_under_the_api_s_parameter_and_results() -> None:
    assert _constant("COMPOSIO_RETURN_PARAM") == f"'{COMPOSIO_RETURN_PARAM}'"
    assert _constant("COMPOSIO_RETURN_TOOLKIT_PARAM") == f"'{COMPOSIO_RETURN_TOOLKIT_PARAM}'"
    assert _words("COMPOSIO_RETURN_RESULTS") == list(typing.get_args(ReturnResult))


def test_logos_are_drawn_from_the_api_s_one_host() -> None:
    assert _constant("COMPOSIO_LOGO_HOST") == f"'{COMPOSIO_LOGO_HOST}'"


@pytest.mark.parametrize(
    ("schema", "model"),
    [
        ("composioToolkitSchema", ComposioToolkitItem),
        ("composioCataloguePageSchema", ComposioCataloguePage),
        ("composioConnectResultSchema", ComposioConnectResponse),
        ("composioToolSchema", ComposioToolItem),
        ("composioToolsSchema", ComposioToolsResponse),
        ("composioDisconnectSchema", ComposioDisconnectResponse),
        ("composioSetupFieldSchema", ComposioSetupField),
        ("composioSetupSchemeSchema", ComposioSetupScheme),
        ("composioSetupFormSchema", ComposioSetupForm),
        ("composioSetupResultSchema", ComposioSetupResult),
    ],
)
def test_each_answer_is_read_with_exactly_the_fields_the_api_declares(
    schema: str, model: type[BaseModel]
) -> None:
    assert _schema_fields(schema) == set(model.model_fields)


def test_the_page_asks_for_a_page_the_api_serves() -> None:
    hook = (_SOURCE_DIR / "hooks" / "useComposio.ts").read_text(encoding="utf-8")
    match = re.search(r"export const COMPOSIO_CATALOGUE_PAGE_SIZE = (\d+);", hook)
    assert match is not None, "COMPOSIO_CATALOGUE_PAGE_SIZE moved: update this contract test"

    assert 1 <= int(match.group(1)) <= COMPOSIO_CATALOGUE_PAGE_SIZE_MAX
