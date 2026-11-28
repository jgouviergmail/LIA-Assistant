"""Verify only confident mismatches in a generated written partner turn, entirely offline."""

from functools import cache
from threading import Lock
from typing import TYPE_CHECKING, get_args

from src.core.constants import LANGUAGE_PARTNER_MIN_LETTERS, LANGUAGE_PARTNER_MISMATCH_CONFIDENCE
from src.core.i18n_types import Language, canonical_language, frontend_language_code
from src.domains.training.errors import InvocationRefused

if TYPE_CHECKING:
    from py3langid.langid import LanguageIdentifier

_load_lock = Lock()


@cache
def _classifier() -> LanguageIdentifier:
    """Load once per worker on first use, restricted to the exchange and explanation languages."""
    from py3langid.langid import MODEL_FILE, LanguageIdentifier

    model = LanguageIdentifier.from_model_file(MODEL_FILE, norm_probs=True)
    model.set_languages([frontend_language_code(code) for code in get_args(Language)])
    return model


def require_partner_language(text: str, target: Language) -> None:
    """Refuse a confidently different language before publishing the reply as partner evidence.

    Args:
        text: Generated partner words, processed locally on the caller's worker thread.
        target: The conversation language frozen in the current attempt.

    Raises:
        InvocationRefused: The local classifier positively identified a different language.
    """
    if sum(char.isalpha() for char in text) < LANGUAGE_PARTNER_MIN_LETTERS:
        return
    with _load_lock:
        model = _classifier()
    label, confidence = model.classify(text)
    if confidence >= LANGUAGE_PARTNER_MISMATCH_CONFIDENCE and canonical_language(label) != target:
        raise InvocationRefused("language_partner_wrong_language")
