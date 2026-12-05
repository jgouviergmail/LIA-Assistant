"""Structural and linguistic refusal checks, never a claim of semantic equivalence."""

import re
import unicodedata
from collections import deque

from src.core.i18n_types import canonical_language
from src.domains.news.translation.schemas import TranslatedUnit, TranslationUnitSpec
from src.infrastructure.web_content.language import identify_language

#: The spaces typography puts between groups of thousands: plain, no-break, narrow no-break.
_THOUSANDS_SPACES = " " + chr(0x00A0) + chr(0x202F)
#: A figure as the six languages write it. Grouped by spaces, it is an integer of one to three
#: digits followed by groups of exactly three (« 10 000 », « 1 234 567 », with any of the
#: spaces above), then perhaps a decimal part: « 2020 150 » or « 9.5 100 » stay two figures.
#: Otherwise its digit groups are joined by a period, a comma or an apostrophe. A colon, a
#: slash or a dash separates two figures: a time, a date or a range keeps each of its numbers.
#: A sign is not a digit: « GPT-4 » and « −5 % » are read as 4 and 5, whatever a translation
#: does with the dash.
_FIGURE = re.compile(
    r"\d{1,3}(?:[" + _THOUSANDS_SPACES + r"]\d{3})+(?!\d)(?:[.,]\d+)?" + r"|\d+(?:[.,'’]\d+)*"
)
_PARTS = re.compile(r"\d+|\D")
_DECIMAL_MARKS = frozenset(".,")

#: A figure's value: its integer digits without leading zeros, its fraction without trailing ones.
type FigureValue = tuple[str, str]


class NewsTranslationRefused(ValueError):
    """A paid translation a structural rule refused.

    Attributes:
        code: Which rule, from this module's bounded vocabulary: a fact a log may carry, never
            a word of the source or of the answer (ADR-317).
    """

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _value(integer: str, fraction: str = "") -> FigureValue:
    return integer.lstrip("0") or "0", fraction.rstrip("0")


def _readings(written: str) -> frozenset[FigureValue]:
    """Every value a written figure may stand for, in any of the six languages.

    A space or an apostrophe only ever groups thousands. A period or a comma that appears
    once is a decimal mark, unless exactly three digits follow it: « 1,500 » is 1500 in
    English and 1.5 in French, so it reads both ways and the other side decides. Repeated,
    it groups thousands (« 1.234.567 »); a different one after it is the decimal mark
    (« 1.234,5 »).
    """
    parts = _PARTS.findall(written)
    groups = ["".join(str(unicodedata.decimal(c)) for c in part) for part in parts[::2]]
    marks = parts[1::2]
    whole = _value("".join(groups))
    if not marks or marks[-1] not in _DECIMAL_MARKS or marks.count(marks[-1]) > 1:
        return frozenset({whole})
    decimal = _value("".join(groups[:-1]), groups[-1])
    return frozenset({whole, decimal}) if len(groups[-1]) == 3 else frozenset({decimal})


def figures(text: str) -> list[frozenset[FigureValue]]:
    """The figures a text states, each as the values it may stand for, in reading order.

    Args:
        text: A source span or its translation.

    Returns:
        One set of readings per figure; digits are read whatever their script.
    """
    return [_readings(match.group()) for match in _FIGURE.finditer(text)]


def _pair(
    root: int,
    left: list[frozenset[FigureValue]],
    holders: dict[FigureValue, list[int]],
    owner: list[int | None],
    partner: list[int | None],
) -> bool:
    """Give the source figure ``root`` a translated figure, moving earlier pairs along a path.

    Breadth first and without recursion: a long article's figures never reach a recursion
    limit. ``owner[t]`` is the source figure paired with translated figure ``t``, ``partner``
    the reverse; on success both are updated along the path found.
    """
    reached_from: dict[int, int] = {}
    queue = deque([root])
    while queue:
        figure = queue.popleft()
        for value in left[figure]:
            for candidate in holders.get(value, ()):
                if candidate in reached_from:
                    continue
                reached_from[candidate] = figure
                holder = owner[candidate]
                if holder is not None:
                    queue.append(holder)
                    continue
                current: int | None = candidate
                while current is not None:
                    source = reached_from[current]
                    previous = partner[source]
                    owner[current], partner[source] = source, current
                    current = previous
                return True
    return False


def same_figures(source: str, translation: str) -> bool:
    """Whether a translation states every figure of its source, and no other.

    A translation writes a figure as its own language does (« 10,000 » becomes « 10 000 » or
    « 10.000 », « 1.5 % » becomes « 1,5 % ») and may reorder a date (« 12/04 », « 04/12 »):
    what must survive is each value. Each figure of the source is paired with one figure of
    the translation that may stand for the same value, every figure once.

    Args:
        source: The span the model was given.
        translation: What it answered for that span.

    Returns:
        True when the two sides pair off exactly.
    """
    left, right = figures(source), figures(translation)
    if len(left) != len(right):
        return False
    holders: dict[FigureValue, list[int]] = {}
    for index, readings in enumerate(right):
        for value in readings:
            holders.setdefault(value, []).append(index)
    owner: list[int | None] = [None] * len(right)
    partner: list[int | None] = [None] * len(left)
    return all(_pair(root, left, holders, owner, partner) for root in range(len(left)))


async def validate_unit(spec: TranslationUnitSpec, result: TranslatedUnit) -> str:
    """Require exact coverage and the same figures, rejecting a detected wrong language.

    Short names and titles can have insufficient evidence for the offline classifier.
    They still pass through the translation model; its declared target alone never
    overrides positive contrary language evidence. Semantic fidelity needs corpus review.

    Raises:
        NewsTranslationRefused: The answer misses, repeats or invents a span, leaves one
            empty, changes the value of a figure, or is identified in another language.
    """
    if result.language != spec.language or [row.id for row in result.blocks] != [
        span.id for span in spec.spans
    ]:
        raise NewsTranslationRefused("news_translation_coverage")
    for source, output in zip(spec.spans, result.blocks, strict=True):
        if not output.text.strip():
            raise NewsTranslationRefused("news_translation_empty")
        if not same_figures(source.text, output.text):
            raise NewsTranslationRefused("news_translation_numbers")
        evidence = await identify_language(output.text)
        if evidence.language is not None and canonical_language(evidence.language) != spec.language:
            raise NewsTranslationRefused("news_translation_language")
    return result.model_dump_json()
