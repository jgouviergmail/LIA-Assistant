"""The workbook's issue vocabulary exists in two languages and must say the same thing.

The pricing workbook's preview returns ``CellIssue.code`` values of
:class:`~src.infrastructure.tabular_io.report.IssueCode`; the admin dialog types them
as ``SheetIssueCode`` (``apps/web/src/hooks/useLLMPricingSheet.ts``) and words each
through ``settings.admin.llm.sheet.issue.<code>``. Measured 2026-12-07: the TypeScript
union had drifted both ways (a code the API produces missing, one nothing produces
kept). A code the API returns with no wording reaches the administrator as a raw key.

The backend is the authority; this test holds the frontend copy and its wording to it.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from src.infrastructure.tabular_io.report import IssueCode
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit


def _web() -> Path:
    path = Path(repo_root_or_skip()) / "apps" / "web"
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    return path


def _union_values() -> set[str]:
    source = (_web() / "src" / "hooks" / "useLLMPricingSheet.ts").read_text(encoding="utf-8")
    match = re.search(r"export type SheetIssueCode =(.*?);", source, re.S)
    assert match, "SheetIssueCode is not declared as a union of string literals"
    return set(re.findall(r"'([a-z_]+)'", match.group(1)))


def test_the_dialog_types_exactly_the_codes_the_api_returns() -> None:
    assert _union_values() == {code.value for code in IssueCode}


def test_every_code_has_its_wording() -> None:
    locale = json.loads((_web() / "locales" / "en" / "translation.json").read_text("utf-8"))
    worded = set(locale["settings"]["admin"]["llm"]["sheet"]["issue"])

    assert {code.value for code in IssueCode} - worded == set()
