"""The figures a text states, read as values whatever the language that wrote them.

A translation keeps a figure's value and writes it as its own language does: other separators
(« 10,000 », « 10 000 »), another unit (« 3万 », « 30 000 »; « 70亿 », « 7 milliards »), the
other clock (« 9 p.m. », « 21 h »), and words where its source wrote a digit (« 3次元 »,
« tridimensionnel »; « 11月 », « novembre »; « 1 million », « un million »). This module reads
those values and says when a translation leaves one in doubt; it never claims that two texts
say the same thing.
"""

import re
import unicodedata
from collections import Counter, deque
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from src.core.constants import NEWS_TRANSLATION_SMALL_FIGURE_MAX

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

#: The units East Asian languages count in, as powers of ten. Written after a number, one is
#: part of the figure: « 3万 » is 30,000 and nothing else, « 1億2000万 » is 120,000,000.
_MYRIAD_POWERS = {"十": 1, "百": 2, "千": 3, "万": 4, "萬": 4, "億": 8, "亿": 8, "兆": 12}
#: One such unit: a myriad, perhaps itself multiplied (« 百万 », « 千億 », « 万亿 »; at most three,
#: « 万亿亿 »), or a bare thousand. « 千米 », « 千克 », « 千瓦 » and « 千卡 » are a kilometre, a
#: kilogram, a kilowatt and a kilocalorie: no thousand.
_MYRIAD = re.compile(r"[十百千]?[万萬億亿兆]{1,3}|千(?![米克瓦卡])")

#: Scale words of the application's languages and their abbreviations, by power of ten. A
#: translation may keep one, abbreviate it or expand it (« 7 milliards », « 7 Mrd. »,
#: « 7 000 000 000 », « 70亿 »): the figure before it reads both as written and scaled. A letter
#: may be a unit instead (« 100 m », « 5 T »): as written, the figure still meets a bare one.
#: « billion » is the English one; German's singular, a thousand times more, is rare.
_SCALES = {
    3: "k thousand tausend mil mila mille",
    6: "m mn mln mio million millions millionen millón millones milione milioni",
    9: "b bn md mds mld mrd milliard milliards milliarde milliarden miliardo miliardi billion",
    12: "t tn trillion billions billionen billón billones",
}
_SCALE_POWERS = {word: power for power, words in _SCALES.items() for word in words.split()} | {
    "mil millones": 9
}
#: What may stand between a figure and its scale: a space, or a hyphen (« 30-billion-parameter »).
_SCALE_JOINTS = _THOUSANDS_SPACES + chr(0x2010) + chr(0x2011) + "-"
#: No Latin letter follows: a word that only begins like a scale (« millimètres », « miles »,
#: « km ») is none, while a Chinese or a Japanese word may follow at once (« 10k用户 »).
_WORD_ENDS = r"(?![a-zÀ-ɏ])"
#: A scale word right after a figure, the longest spelling first.
_SCALE = re.compile(
    "["
    + _SCALE_JOINTS
    + "]?("
    + "|".join(sorted(map(re.escape, _SCALE_POWERS), key=len, reverse=True))
    + ")"
    + _WORD_ENDS,
    re.IGNORECASE,
)
#: A Japanese tenth: « 3割 » is 30 %.
_TENTH = "割"
#: An afternoon hour as English and Spanish write it (« 9 p.m. », « 9:30 PM », « 9 p. m. »).
_AFTERNOON_AFTER = re.compile(r"(?::\d{2})?\s?p\.?\s?m\.?" + _WORD_ENDS, re.IGNORECASE)
#: The same, said before the hour in Japanese and Chinese.
_AFTERNOON_BEFORE = re.compile(r"(?:午後|下午|晚上)\s?$")
_AFTERNOON_BEFORE_SPAN = 3
_NOON = 12

#: A figure's value: its integer digits without leading zeros, its fraction without trailing ones.
type FigureValue = tuple[str, str]
#: A value one side offers, and whether it leaves out a scale the text states.
type _Reading = tuple[FigureValue, bool]


@dataclass(frozen=True, slots=True)
class Figure:
    """One figure a text states.

    Attributes:
        values: Every value its writing may stand for.
        precise: Whether its number, as written, is more than a small whole one: above
            ``NEWS_TRANSLATION_SMALL_FIGURE_MAX``, or with decimals. A language may write a
            small whole number in words, before a scale too (« un million »); never a precise
            one.
        unscaled: Of the values, those that leave out the scale written after the number.
            They meet a figure whose scale nothing says, never another such value: « 7
            billion » is not « 7 millions ».
    """

    values: frozenset[FigureValue]
    precise: bool
    unscaled: frozenset[FigureValue] = frozenset()


def _value(integer: str, fraction: str = "") -> FigureValue:
    return integer.lstrip("0") or "0", fraction.rstrip("0")


def _is_precise(value: FigureValue) -> bool:
    """Whether a value is more than a small whole number; no digit string is ever converted whole."""
    integer, fraction = value
    ceiling = str(NEWS_TRANSLATION_SMALL_FIGURE_MAX)
    return (
        bool(fraction)
        or len(integer) > len(ceiling)
        or int(integer) > NEWS_TRANSLATION_SMALL_FIGURE_MAX
    )


def _scaled(value: FigureValue, power: int) -> FigureValue:
    """``value`` times ten to the ``power``, exactly."""
    integer, fraction = value
    return _value(integer + fraction[:power].ljust(power, "0"), fraction[power:])


def _said_count(value: FigureValue) -> FigureValue:
    """The number other languages say a myriad figure with: « 100万 » is « un million »."""
    integer, fraction = value
    if fraction:
        return value
    zeros = len(integer) - len(integer.rstrip("0"))
    return integer[: len(integer) - zeros // 3 * 3], fraction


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


def _counted(written: str) -> Decimal:
    """The number before a myriad unit: there a comma groups thousands and a period is decimal."""
    kept = "".join(
        str(unicodedata.decimal(char)) if char.isdecimal() else char
        for char in written
        if char.isdecimal() or char == "."
    )
    return Decimal(kept.replace(".", "") if kept.count(".") > 1 else kept)


def _myriad_figure(text: str, matches: list[re.Match[str]], first: int) -> tuple[Figure, int]:
    """Read the figure counted in myriads that starts at ``matches[first]``.

    Its terms follow one another without a character between them, each under a smaller unit
    than the one before (« 1億2000万 », « 3万5千 »); a last number under no unit is what is left
    below the last unit (« 1万2000 » is 12,000). Anything else is another figure.

    Args:
        text: The text being read.
        matches: Every number of the text, in order.
        first: The index of a number a myriad unit follows.

    Returns:
        The figure, and how many of the numbers it took.
    """
    total = Decimal(0)
    floor: int | None = None
    position = matches[first].start()
    taken = 0
    for match in (matches[index] for index in range(first, len(matches))):
        if match.start() != position:
            break
        number = _counted(match.group())
        unit = _MYRIAD.match(text, match.end())
        if unit is None:
            if floor is not None and number == number.to_integral_value() and number < 10**floor:
                total += number
                taken += 1
            break
        power = sum(_MYRIAD_POWERS[char] for char in unit.group())
        if floor is not None and power >= floor:
            break
        total += number * 10**power
        floor, position, taken = power, unit.end(), taken + 1
    integer, _, fraction = format(total, "f").partition(".")
    value = _value(integer, fraction)
    return Figure(frozenset({value}), _is_precise(_said_count(value))), taken


def _scale_power(text: str, end: int) -> int:
    """The power of ten a tenth or a scale word right after a figure multiplies it by, or zero."""
    if text.startswith(_TENTH, end):
        return 1
    scale = _SCALE.match(text, end)
    return _SCALE_POWERS[scale.group(1).lower()] if scale else 0


def _in_the_afternoon(text: str, match: re.Match[str]) -> bool:
    """Whether a number is said to be an hour of the afternoon."""
    before = max(0, match.start() - _AFTERNOON_BEFORE_SPAN)
    return bool(
        _AFTERNOON_AFTER.match(text, match.end())
        or _AFTERNOON_BEFORE.search(text, before, match.start())
    )


def _written_figure(text: str, match: re.Match[str]) -> Figure:
    """Read a figure written in digits, with what the words around it add to its readings."""
    readings = _readings(match.group())
    power = _scale_power(text, match.end())
    scaled = frozenset(_scaled(reading, power) for reading in readings if power)
    values = set(readings | scaled)
    if _in_the_afternoon(text, match):
        values |= {
            (str(int(integer) + _NOON), "")
            for integer, fraction in readings
            if not fraction and len(integer) <= 2 and int(integer) < _NOON
        }
    return Figure(
        frozenset(values),
        precise=any(map(_is_precise, readings)),
        unscaled=readings - scaled if power else frozenset(),
    )


def figures(text: str) -> list[Figure]:
    """The figures a text states, each with the values it may stand for, in reading order.

    Args:
        text: A source span or its translation.

    Returns:
        One figure per number written in digits, whatever their script; a number and the
        myriad units after it are one figure.
    """
    matches = list(_FIGURE.finditer(text))
    found: list[Figure] = []
    index = 0
    while index < len(matches):
        match = matches[index]
        if _MYRIAD.match(text, match.end()):
            figure, taken = _myriad_figure(text, matches, index)
        else:
            figure, taken = _written_figure(text, match), 1
        found.append(figure)
        index += taken
    return found


def _pair(
    root: Figure,
    sought: dict[Figure, frozenset[_Reading]],
    holders: dict[_Reading, list[Figure]],
    free: Counter[Figure],
    held: dict[Figure, Counter[Figure]],
) -> bool:
    """Give one ``root`` a figure of the other side, moving earlier pairs along a path.

    Breadth first and without recursion: a long article's figures never reach a recursion
    limit. Equal figures are one node that counts its copies: a figure repeated a thousand
    times, as a table or a model that loops writes it, is searched once.

    Args:
        root: The figure that wants one more pair.
        sought: The readings each figure of its side may be paired on.
        holders: The figures of the other side found under each reading.
        free: How many copies of each of those nothing holds; one less on success.
        held: Who holds the others, and how many; updated along the path found.

    Returns:
        Whether a pair was found.
    """
    taken_by: dict[Figure, Figure] = {}
    given_up: dict[Figure, Figure] = {}
    queue = deque([root])
    while queue:
        figure = queue.popleft()
        for candidate in (one for reading in sought[figure] for one in holders.get(reading, ())):
            if candidate in taken_by:
                continue
            taken_by[candidate] = figure
            if free[candidate]:
                free[candidate] -= 1
                held[candidate][figure] += 1
                while figure != root:
                    released = given_up[figure]
                    held[released][figure] -= 1
                    figure = taken_by[released]
                    held[released][figure] += 1
                return True
            for holder, copies in held[candidate].items():
                if copies and holder != root and holder not in given_up:
                    given_up[holder] = candidate
                    queue.append(holder)
    return False


def _offered(figure: Figure, *, precise_only: bool) -> list[_Reading]:
    """The readings a figure is found under: every one, or those of its precise values alone."""
    return [
        (value, value in figure.unscaled)
        for value in figure.values
        if not precise_only or _is_precise(value)
    ]


def _sought(figure: Figure, *, precise_only: bool) -> frozenset[_Reading]:
    """The readings of the other side a figure may be paired with.

    A value that leaves out its scale only meets one that says none.
    """
    return frozenset(
        (value, theirs_unscaled)
        for value, unscaled in _offered(figure, precise_only=precise_only)
        for theirs_unscaled in (False, True)
        if not (unscaled and theirs_unscaled)
    )


def _holders(theirs: Iterable[Figure], *, precise_only: bool) -> dict[_Reading, list[Figure]]:
    """Which figures of the other side are found under each reading."""
    holders: dict[_Reading, list[Figure]] = {}
    for figure in theirs:
        for reading in _offered(figure, precise_only=precise_only):
            holders.setdefault(reading, []).append(figure)
    return holders


def _unpaired(ours: Counter[Figure], theirs: Counter[Figure]) -> list[Figure]:
    """The figures of ``ours`` that no figure of ``theirs`` is left to stand for.

    Each figure is paired with one figure of the other side that may stand for the same value,
    every figure once. Pairs are made on a precise value first (« 7 milliards » with « 70亿 »
    before a bare « 7 » takes its place), then on any value, the small whole numbers first:
    where two figures compete for one, the precise one is the one found missing. The verdict
    therefore never depends on the order of the text.

    Args:
        ours: The figures of one text, each with how many times it is stated.
        theirs: The figures of the other.

    Returns:
        The distinct figures of ``ours`` left without a pair, at least once.
    """
    waiting, free = ours.copy(), theirs.copy()
    held: dict[Figure, Counter[Figure]] = {figure: Counter() for figure in theirs}
    for precise_only in (True, False):
        sought = {figure: _sought(figure, precise_only=precise_only) for figure in ours}
        holders = _holders(theirs, precise_only=precise_only)
        for root in sorted(ours, key=lambda figure: figure.precise):
            while waiting[root] and _pair(root, sought, holders, free, held):
                waiting[root] -= 1
    return [figure for figure, copies in waiting.items() if copies]


def figure_in_doubt(source: str, translation: str) -> bool:
    """Whether a translation leaves a figure of its source in doubt.

    A translation writes a figure as its own language does, and may write a small whole
    number, a rank, a month or a small count of millions in words. What cannot be explained
    that way is a doubt: a value that seems to have changed (a figure is left unpaired on each
    side), or a precise figure that vanished or appeared.

    What this gives up: a small whole number that vanished, or that the translation spelled
    out wrongly, is not seen.

    Args:
        source: The span the model was given.
        translation: What it answered for that span.

    Returns:
        True when a figure is in doubt.
    """
    stated, written = Counter(figures(source)), Counter(figures(translation))
    gone, new = _unpaired(stated, written), _unpaired(written, stated)
    return bool(gone and new) or any(figure.precise for figure in (*gone, *new))
