"""The News categories exist in two languages and must say the same thing.

TypeScript cannot import a Python enum: the page's filter chips, its settings and its
address read ``apps/web/src/lib/news/categories.ts``, while the API validates a query and
files a label against ``NewsCategory``. A category the page offers and the API refuses is a
422 behind a chip; one the API files and the page cannot name is an article nobody can find.
The backend is the authority; this test holds the frontend copy to it, and every one of the
six languages to a name for each (the ``test_media_frontend_sync`` precedent).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from src.domains.news.categories import NewsCategory
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

LOCALES = ("en", "fr", "de", "es", "it", "zh")


def _web() -> Path:
    path = Path(repo_root_or_skip()) / "apps" / "web"
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    return path


def test_the_page_speaks_the_api_vocabulary_in_the_api_order() -> None:
    """Every value, in the API's order: the page offers its chips in that order."""
    source = (_web() / "src" / "lib" / "news" / "categories.ts").read_text(encoding="utf-8")
    match = re.search(r"export const NEWS_CATEGORIES = \[(.*?)\] as const", source, re.S)
    assert match, "NEWS_CATEGORIES is not declared as an `as const` tuple"

    assert re.findall(r"'([a-z_]+)'", match.group(1)) == [member.value for member in NewsCategory]


@pytest.mark.parametrize("locale", LOCALES)
def test_every_category_and_only_those_has_a_name(locale: str) -> None:
    """A category with no name shows its key; a name left behind is a word nothing shows."""
    path = _web() / "locales" / locale / "translation.json"
    names = json.loads(path.read_text(encoding="utf-8"))["news"]["categories"]

    assert set(names) == {member.value for member in NewsCategory}
    assert all(isinstance(name, str) and name.strip() for name in names.values())
    # Two categories read alike would be two chips nobody can tell apart.
    assert len(set(names.values())) == len(names)
