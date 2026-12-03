"""The admin screen's rubrics exist in two languages and must say the same thing.

The API declares which rubric each LLM slot stands in, and in what order
(``LLM_CATEGORY_LAYOUT``). The screen cannot import a Python table: it keeps the
order in ``apps/web/src/types/llm-config.ts`` and an icon per rubric in
``categoryIcons.ts``. A rubric known on one side only is drawn last under the
section's fallback icon, or never drawn at all: this test holds both copies to
the API's declaration. It reads the TypeScript source rather than a generated
artefact, which would be a third place to keep in step.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.domains.llm_config.constants import LLM_CATEGORIES_ORDER
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit


def _web_source(*parts: str) -> str:
    path = Path(repo_root_or_skip()).joinpath("apps", "web", "src", *parts)
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    return path.read_text(encoding="utf-8")


def test_the_screen_draws_the_rubrics_in_the_api_order() -> None:
    source = _web_source("types", "llm-config.ts")
    match = re.search(
        r"export const LLM_CATEGORIES_ORDER: readonly string\[\] = \[(.*?)\];", source, re.S
    )
    assert match, "LLM_CATEGORIES_ORDER is not declared as a list of string literals"
    assert re.findall(r"'([a-z_]+)'", match.group(1)) == LLM_CATEGORIES_ORDER


def test_every_rubric_has_its_icon_and_no_icon_names_a_rubric_that_left() -> None:
    source = _web_source("components", "settings", "llm-config", "categoryIcons.ts")
    match = re.search(r"export const LLM_CATEGORY_ICONS[^=]*= \{(.*?)\};", source, re.S)
    assert match, "LLM_CATEGORY_ICONS is not declared as an object literal"
    assert re.findall(r"^\s+([a-z_]+):", match.group(1), re.M) == LLM_CATEGORIES_ORDER
