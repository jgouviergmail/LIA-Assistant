"""Resolve model-authored filters only against a declared source vocabulary."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from src.core.constants import MEDIA_TV_FILTER_VALUES_MAX
from src.domains.shared.text_normalization import normalize_search_text

_ANNOTATION = re.compile(r"\s*(?:\(.*|=.*)$")


@dataclass(slots=True)
class Resolution:
    """How many of a model's values named nothing, counted while they are read."""

    unmatched: int = 0

    def one[T](self, value: str | None, table: dict[str, T], *, bare: bool = True) -> T | None:
        """The member a value names, or ``None``; a value naming nothing is counted.

        Args:
            value: What the model answered.
            table: The vocabulary, keyed by folded name.
            bare: Read the value without an annotation its listing gave it (a day's weekday,
                a moment's hours, a genre's meaning); a channel's or a genre's NAME is whole.

        Returns:
            The member, or ``None``.
        """
        if value is None or not value.strip():
            return None
        spelled = _ANNOTATION.sub("", value.strip()) if bare else value.strip()
        found = table.get(normalize_search_text(spelled))
        if found is None:
            self.unmatched += 1
        return found

    def many[T](self, values: Sequence[str], table: dict[str, T], *, bare: bool = True) -> list[T]:
        """The members values name, once each, in their order, cut to the filter's count."""
        found: list[T] = []
        for value in values:
            member = self.one(value, table, bare=bare)
            if member is not None and member not in found:
                found.append(member)
        return found[:MEDIA_TV_FILTER_VALUES_MAX]


def value_table[T](pairs: Sequence[tuple[str, T]]) -> dict[str, T]:
    """Names folded once (case and accents), the first name of a fold winning."""
    table: dict[str, T] = {}
    for name, member in pairs:
        table.setdefault(normalize_search_text(name), member)
    return table
