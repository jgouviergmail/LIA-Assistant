"""Every refusal the Media AI sends can be read, in the six languages (the ADR-369 pairing).

The web tells a refusal by its ``detail.code`` (``apps/web/src/lib/media/ai-errors.ts``). A code
the API sends that the web does not list, or a sentence one locale lacks, is a refusal the
reader cannot read: the generic sentence in its place.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

from src.core.constants import CAPABILITY_DISABLED_ERROR_CODE, MEDIA_AI_SEARCH_MAX_CHARS
from src.domains.media.ai.errors import MEDIA_AI_CODES

pytestmark = pytest.mark.unit

LOCALES = ("en", "fr", "de", "es", "it", "zh")
_WEB = Path(__file__).resolve().parents[6] / "web"
_ERRORS_MODULE = _WEB / "src" / "lib" / "media" / "ai-errors.ts"
#: The sentences the page says beside the API's own codes, and the figure each quotes.
_OWN: dict[str, str | None] = {
    "media_ai_paused_wait": "minutes",
    "switched_off": None,
    "rate_limited": None,
    "generic": None,
}


def _errors(locale: str) -> dict[str, Any]:
    raw = (_WEB / "locales" / locale / "translation.json").read_text(encoding="utf-8")
    node: object = json.loads(raw).get("media", {}).get("ai", {}).get("errors", {})
    return node if isinstance(node, dict) else {}


def test_the_web_lists_exactly_the_codes_the_api_sends() -> None:
    source = _ERRORS_MODULE.read_text(encoding="utf-8")
    block = re.search(r"MEDIA_AI_ERROR_CODES = \[(.*?)\] as const", source, re.DOTALL)
    assert block is not None, "lib/media/ai-errors.ts no longer declares MEDIA_AI_ERROR_CODES"
    assert set(re.findall(r"'([a-z_]+)'", block.group(1))) == set(MEDIA_AI_CODES)


@pytest.mark.parametrize("locale", LOCALES)
def test_every_refusal_has_its_sentence(locale: str) -> None:
    errors = _errors(locale)
    missing = [
        code for code in sorted({*MEDIA_AI_CODES, *_OWN}) if not str(errors.get(code, "")).strip()
    ]
    assert not missing, f"{locale}: refusals nobody can read: {missing}"


@pytest.mark.parametrize("locale", LOCALES)
def test_a_sentence_quoting_a_figure_names_it(locale: str) -> None:
    errors = _errors(locale)
    for key, figure in _OWN.items():
        if figure is not None:
            assert f"{{{{{figure}}}}}" in str(errors.get(key, "")), (locale, key)


def test_the_page_holds_a_search_to_the_api_s_bound() -> None:
    source = (_WEB / "src" / "types" / "media.ts").read_text(encoding="utf-8")
    found = re.search(r"MEDIA_AI_SEARCH_MAX_CHARS = (\d+);", source)
    assert found is not None, "types/media.ts no longer publishes MEDIA_AI_SEARCH_MAX_CHARS"
    assert int(found.group(1)) == MEDIA_AI_SEARCH_MAX_CHARS


def test_the_page_reads_a_closed_switch_by_the_guard_s_own_code() -> None:
    source = _ERRORS_MODULE.read_text(encoding="utf-8")
    found = re.search(r"CAPABILITY_DISABLED_CODE = '([a-z_]+)';", source)
    assert found is not None, "lib/media/ai-errors.ts no longer names the guard's code"
    assert found.group(1) == CAPABILITY_DISABLED_ERROR_CODE
