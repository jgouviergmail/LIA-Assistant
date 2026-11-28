"""Every refusal of the learning store must have a sentence to show, in six languages.

The store refuses with a closed code and nothing else (``language_learning/errors.py``): the
browser words it from ``languageQuarter.errors.<code>`` and falls back to the general sentence
for a code it never learnt (``apps/web/src/lib/language-quarter/refusal.ts``). That fallback is
the silent failure mode: the person is told « that did not go through » where the store knew
exactly why (a profile changed elsewhere, a full notebook). Same contract as
``workboard/test_frontend_error_keys.py``: a vocabulary the backend owns and the frontend words
is a two-table fact, and only a guard keeps the two tables in step.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import get_args

import pytest

from src.domains.language_learning.errors import LearningFailure
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

#: The frontend locale DIRECTORIES, where Chinese is ``zh``.
LOCALES = ("en", "fr", "de", "es", "it", "zh")

#: Sentences the reader itself falls back to, beside the store's codes.
READER_KEYS = ("generic", "rate_limited")


def _errors(locale: str) -> dict[str, object]:
    """One locale's ``languageQuarter.errors`` table.

    Args:
        locale: Frontend locale directory name.

    Returns:
        The table, or an empty dict when the locale omits it.
    """
    path = repo_root_or_skip() / "apps" / "web" / "locales" / locale / "translation.json"
    if not path.exists():  # pragma: no cover - the frontend tree is absent
        pytest.skip("apps/web is not checked out beside apps/api")
    section = json.loads(Path(path).read_text(encoding="utf-8")).get("languageQuarter", {})
    errors = section.get("errors", {}) if isinstance(section, dict) else {}
    return errors if isinstance(errors, dict) else {}


@pytest.mark.parametrize("locale", LOCALES)
def test_every_store_refusal_has_a_sentence(locale: str) -> None:
    """A code the store can answer with is worded in every language."""
    errors = _errors(locale)
    missing = [code for code in get_args(LearningFailure) if not str(errors.get(code, "")).strip()]

    assert not missing, f"{locale}: no sentence for {missing}"


@pytest.mark.parametrize("locale", LOCALES)
def test_the_reader_fallbacks_are_worded(locale: str) -> None:
    """The general sentence and the « wait a moment » one exist everywhere."""
    errors = _errors(locale)

    assert all(str(errors.get(key, "")).strip() for key in READER_KEYS), locale
