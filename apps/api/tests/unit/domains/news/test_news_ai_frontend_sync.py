"""The vocabularies of « Explain » and « Check the facts » exist in two languages (2026-12-05).

TypeScript cannot import a Python ``Literal``: the screen groups an explanation's context by
the dimensions of ``apps/web/src/types/news.ts``, frames the model's own additions by their
kind, and sets a fact-check's flagged passages apart by theirs, while the API admits the
answers against ``domains/news``. A dimension the API spells that the page does not list is
context filed under « other angles »; a kind the page cannot name is a frame showing its key.
The backend is the authority; this test holds the frontend copy to it, and every one of the
six languages to a name for each (the ``test_news_category_frontend_sync`` precedent).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, get_args

import pytest

from src.domains.news.ai.schemas import NEWS_CONTEXT_DIMENSIONS, NewsAIInsight
from src.domains.news.factcheck.schemas import FACT_SIGNAL_KINDS
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

LOCALES = ("en", "fr", "de", "es", "it", "zh")
INSIGHT_KINDS: tuple[str, ...] = get_args(NewsAIInsight.model_fields["kind"].annotation)


def _web() -> Path:
    path = Path(repo_root_or_skip()) / "apps" / "web"
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    return path


def _types() -> str:
    return (_web() / "src" / "types" / "news.ts").read_text(encoding="utf-8")


def _kind_union(source: str, interface: str) -> list[str]:
    """The values of an interface's ``kind`` union, in their order."""
    match = re.search(rf"export interface {interface} \{{\s*kind:([^;]+);", source)
    assert match, f"{interface} declares no `kind` union first"
    return re.findall(r"'([a-z_]+)'", match.group(1))


def _locale(locale: str) -> dict[str, Any]:
    path = _web() / "locales" / locale / "translation.json"
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return loaded


def test_the_page_lists_the_api_dimensions_in_the_api_order() -> None:
    """The page tells the context dimension after dimension, in this order."""
    match = re.search(r"export const NEWS_CONTEXT_DIMENSIONS = \[(.*?)\] as const", _types(), re.S)
    assert match, "NEWS_CONTEXT_DIMENSIONS is not declared as an `as const` tuple"

    assert re.findall(r"'([a-z_]+)'", match.group(1)) == list(NEWS_CONTEXT_DIMENSIONS)


def test_the_page_knows_every_kind_the_api_admits() -> None:
    """The model's additions and a fact-check's flagged passages, kind for kind."""
    source = _types()

    assert _kind_union(source, "NewsAIInsight") == list(INSIGHT_KINDS)
    assert _kind_union(source, "NewsFactSignal") == list(FACT_SIGNAL_KINDS)


@pytest.mark.parametrize("locale", LOCALES)
def test_every_dimension_and_kind_has_a_name(locale: str) -> None:
    """A name for each, and none left behind; a model's frame also says whose words it holds."""
    news = _locale(locale)["news"]
    dimensions = news["ai"]["dimensions"]
    insights = news["ai"]["insights"]
    signals = news["fact"]["signals"]["kinds"]

    assert set(dimensions) == set(NEWS_CONTEXT_DIMENSIONS)
    assert set(insights) == {*INSIGHT_KINDS, *(f"{kind}_note" for kind in INSIGHT_KINDS)}
    assert set(signals) == set(FACT_SIGNAL_KINDS)
    for names in (dimensions, insights, signals):
        assert all(isinstance(name, str) and name.strip() for name in names.values())
    # Two dimensions or two kinds read alike would be two headings nobody can tell apart.
    assert len(set(dimensions.values())) == len(dimensions)
    assert len(set(signals.values())) == len(signals)
