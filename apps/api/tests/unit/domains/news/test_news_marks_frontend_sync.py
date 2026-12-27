"""What a translation's checks could not vouch for is said by the page, kind for kind.

TypeScript cannot import a Pydantic model: the reader draws a note after a marked block from
the union of ``apps/web/src/types/news.ts``, while the API writes the marks of
``translation/schemas.py``. A kind the API writes that the page does not know is a doubt
nobody is told of; a title or a lead the page names otherwise than the API is a mark that
never meets its words. The same holds of what a list and an answer carry: the parts of a
listed article to check, the marks of an article an answer read. The backend is the
authority; this test holds the frontend copy to it, and each of the six languages to a
sentence per kind (the ``test_news_ai_frontend_sync`` precedent) and to the one sign the
chat's cards already speak (``core/i18n_news``): a doubt has one name wherever it is read.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, get_args

import pytest

from src.core.i18n_news import news_label
from src.domains.news.ai.schemas import NewsEvidenceArticle
from src.domains.news.read_schemas import NewsItem
from src.domains.news.translation.evidence import PREVIEW_BLOCK, TITLE_BLOCK
from src.domains.news.translation.schemas import (
    NewsFigureMark,
    NewsLanguageMark,
    NewsListedPart,
)
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

LOCALES = ("en", "fr", "de", "es", "it", "zh")
#: Each kind of mark with the fields it carries beside its kind, as the API writes them.
MARKS: dict[str, set[str]] = {
    get_args(model.model_fields["kind"].annotation)[0]: set(model.model_fields) - {"kind"}
    for model in (NewsFigureMark, NewsLanguageMark)
}


def _web() -> Path:
    path = Path(repo_root_or_skip()) / "apps" / "web"
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    return path


def _types() -> str:
    return (_web() / "src" / "types" / "news.ts").read_text(encoding="utf-8")


def _interface(source: str, name: str) -> list[str]:
    """The lines of one interface of the page, a nested block's own included."""
    match = re.search(rf"^export interface {name} \{{\n(.*?)^\}}$", source, re.S | re.M)
    assert match, f"{name} is not declared as an interface"
    return match.group(1).splitlines()


def _news(locale: str) -> dict[str, Any]:
    path = _web() / "locales" / locale / "translation.json"
    loaded: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))["news"]
    return loaded


def test_the_page_knows_every_kind_of_mark_with_its_fields() -> None:
    match = re.search(r"export type NewsBlockMark =(.*?);\n", _types(), re.S)
    assert match, "NewsBlockMark is not declared as a union of object types"
    members = re.findall(r"\{\s*kind: '([a-z_]+)';([^{}]*)\}", match.group(1))

    declared = {kind: set(re.findall(r"(\w+):", fields)) for kind, fields in members}

    assert declared == MARKS


def test_the_page_names_the_title_and_the_lead_as_the_api_does() -> None:
    source = _types()

    assert f"export const NEWS_TITLE_BLOCK = '{TITLE_BLOCK}';" in source
    assert f"export const NEWS_PREVIEW_BLOCK = '{PREVIEW_BLOCK}';" in source


def test_the_page_reads_what_a_list_and_an_answer_say_of_a_figure_to_check() -> None:
    source = _types()

    union = re.search(r"export type NewsListedPart = ([^;]+);", source)
    assert union, "NewsListedPart is not declared"
    assert set(re.findall(r"'([a-z_]+)'", union.group(1))) == set(get_args(NewsListedPart))
    # A list always says it, empty when nothing is in doubt; an answer leaves it out then. The
    # page reads it as absent all the same: in front of an older API it still draws the articles.
    assert "figures_to_check" in NewsItem.model_fields
    assert NewsItem.model_fields["figures_to_check"].is_required()
    assert "  figures_to_check?: NewsListedPart[];" in _interface(source, "NewsItem")
    marks = NewsEvidenceArticle.model_fields["marks"]
    assert marks.annotation == tuple[NewsFigureMark, ...]
    assert marks.exclude_if is not None and marks.exclude_if(())
    assert "  marks?: NewsFigureMark[];" in _interface(source, "NewsEvidenceArticle")
    assert "NewsFigureMark = Extract<NewsBlockMark, { kind: 'figures' }>;" in source


@pytest.mark.parametrize("locale", LOCALES)
def test_every_kind_of_mark_has_its_sentence(locale: str) -> None:
    sentences = _news(locale)["reader"]["marks"]

    assert set(sentences) == set(MARKS)
    # The language a block was left in is named inside its sentence.
    assert "{{language}}" in sentences["language"]
    assert "{{" not in sentences["figures"]


@pytest.mark.parametrize("locale", LOCALES)
def test_the_page_names_the_doubt_as_the_chat_does(locale: str) -> None:
    said = _news(locale)["article"]["figures_to_check"]

    assert said == news_label("figures_to_check", locale)
