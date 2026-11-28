"""Public API used from the bundled py3langid model."""

from collections.abc import Collection
from typing import Self

MODEL_FILE: str

class LanguageIdentifier:
    @classmethod
    def from_model_file(cls, model_file: str, *, norm_probs: bool) -> Self: ...
    def set_languages(self, langs: Collection[str]) -> None: ...
    def classify(self, text: str) -> tuple[str | None, float]: ...
