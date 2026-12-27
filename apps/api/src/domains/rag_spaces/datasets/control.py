"""Whether a transcription holds its document: a pure check, line by line.

A model that transcribes a document cannot be asked whether it left something out. This
module answers for it, from the two texts alone:

- every line of the document that holds a number has all its numbers among the transcribed
  values (a decimal comma and a decimal point write the same number);
- every sentence is found among them, by its runs of words: a sentence cut short or reworded
  loses most of them. A sentence is judged cell by cell: the remark that sits in a row of
  figures is one, a row of short cells (column headers) holds many words and none;
- every transcribed value is written in the document: exactly, or once accents, case and
  punctuation are set aside, or by most of its runs of words.

A line the transcription does not hold is ``missing``. The transcriber may declare a missing
line page furniture (an address, a page number, a legend); it is then set apart, never taken
for held. What is left is NAMED, line by line and value by value: a count tells nobody whether
it touches what they asked for. The thresholds are measured constants (``core.constants``).

No model, no database, no setting: the same inputs give the same verdict.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from src.core.constants import (
    RAG_DATASET_SENTENCE_HELD_SHARE,
    RAG_DATASET_SENTENCE_MIN_WORDS,
    RAG_DATASET_SENTENCE_RUN_WORDS,
    RAG_DATASET_VALUE_RUN_WORDS,
    RAG_DATASET_VALUE_WRITTEN_SHARE,
)
from src.domains.shared.text_normalization import normalize_search_text

#: A number as a document writes it: digits, with decimal or grouping marks inside, that
#: touch no letter (``1ER`` and ``T1`` are words).
_NUMBER: Final = re.compile(r"(?<![^\W_])\d+(?:[.,]\d+)*(?![^\W_])")
#: A run of letters and digits, in any script.
_RUN: Final = re.compile(r"[^\W_]+")
#: A character that is a word by itself: scripts written without spaces between words.
_LONE: Final = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")
#: What separates two cells of a row laid out as text. A slash parts cells, spaced or not,
#: except between two digits: the slash of a date or of a fraction parts nothing.
_CELLS: Final = re.compile(r"\s*(?:\||\t|;| {2,}|(?<!\d)/|/(?!\d))\s*")
#: The shortest value worth holding to the document: one character says nothing.
_VALUE_MIN_CHARS: Final = 2


@dataclass(frozen=True, slots=True)
class Remark:
    """A sentence or a figure of the document that belongs to no record.

    Attributes:
        about: What it is about, in the transcriber's own words: a label, never checked.
        text: The document's words, whole.
    """

    about: str
    text: str


@dataclass(frozen=True, slots=True)
class Transcript:
    """What a document was transcribed into.

    Attributes:
        document: What the document is as a whole (whom, when, its own figures).
        records: Its records, every one in the fields of the set's record type.
        remarks: What else it says that carries information.
    """

    document: Mapping[str, str]
    records: Sequence[Mapping[str, str]]
    remarks: Sequence[Remark]

    def values(self) -> Iterator[str]:
        """Every value the transcription copied from the document, label apart."""
        yield from self.document.values()
        for record in self.records:
            yield from record.values()
        for remark in self.remarks:
            yield remark.text


@dataclass(frozen=True, slots=True)
class Check:
    """What a transcription holds of its document.

    Attributes:
        checked: The document's lines that hold a number or a sentence, each once.
        figure_lines: The document's lines that hold a number.
        figure_lines_held: Those whose every number is among the transcribed values.
        sentences: The document's lines that read as a sentence.
        sentences_held: Those found among the transcribed values.
        missing: The lines (numbered from 0) the transcription does not hold.
        furniture: Those of the missing lines the transcriber declared page furniture.
        values: The values transcribed.
        unwritten: Those the document does not write, as they were transcribed.
    """

    checked: int = 0
    figure_lines: int = 0
    figure_lines_held: int = 0
    sentences: int = 0
    sentences_held: int = 0
    missing: tuple[int, ...] = ()
    furniture: tuple[int, ...] = ()
    values: int = 0
    unwritten: tuple[str, ...] = ()

    @property
    def held(self) -> int:
        """How much of the document the transcription holds, in checked lines."""
        return self.figure_lines_held + self.sentences_held

    @property
    def unresolved(self) -> tuple[int, ...]:
        """The missing lines nobody accounted for."""
        return tuple(number for number in self.missing if number not in self.furniture)


def _words(text: str) -> list[str]:
    """The words of a text, lowercased, in any script.

    A run of letters and digits is a word; in a script written without spaces, each
    character is one, so a sentence there is still several words long.
    """
    words: list[str] = []
    for run in _RUN.findall(text.lower()):
        if _LONE.search(run) is None:
            words.append(run)
        else:
            words.extend(run)
    return words


def _runs(text: str, size: int) -> set[tuple[str, ...]]:
    """Every run of ``size`` consecutive words of a text."""
    words = _words(text)
    return {tuple(words[at : at + size]) for at in range(len(words) - size + 1)}


def _numbers(text: str) -> list[str]:
    """The numbers a text writes, a decimal comma read as a point."""
    return [number.replace(",", ".") for number in _NUMBER.findall(text)]


def _flat(text: str) -> str:
    """A text on one line, lowercased: what an exact match is made on."""
    return " ".join(text.split()).lower()


def _plain(text: str) -> str:
    """A text without its accents, case, spacing and punctuation: a respelling still matches."""
    return "".join(char for char in normalize_search_text(text) if char.isalnum())


def sentences_of(line: str) -> list[str]:
    """The cells of a document's line that read as a sentence something must carry.

    Args:
        line: One line of the document's text.

    Returns:
        Each cell of ``RAG_DATASET_SENTENCE_MIN_WORDS`` words or more that holds one number
        at most; none for a row of short cells, or of labels and figures. A cell that
        writes several numbers is held by its numbers alone: its words are not checked,
        those of a sentence that carries a date (three numbers) included. Reading such a
        cell as a sentence was measured (2026-12-24): it read as missing the lines whose
        labels a transcription makes the names of its fields.
    """
    return [
        cell
        for cell in _CELLS.split(line)
        if len(_words(cell)) >= RAG_DATASET_SENTENCE_MIN_WORDS and len(_numbers(cell)) <= 1
    ]


def _share(own: Collection[tuple[str, ...]], held: Collection[tuple[str, ...]]) -> float:
    """The share of a text's runs found in another; 0 for a text too short to have any."""
    return sum(1 for run in own if run in held) / len(own) if own else 0.0


class _Held:
    """What a transcription copied, as a line of the document is looked up in it."""

    def __init__(self, values: Sequence[str]) -> None:
        self._numbers = {number for value in values for number in _numbers(value)}
        self._runs = {
            run for value in values for run in _runs(value, RAG_DATASET_SENTENCE_RUN_WORDS)
        }
        #: The values themselves, as words: a line may give its parts to several of them.
        self._wholes = {
            tuple(_words(value)) for value in values if len(_flat(value)) >= _VALUE_MIN_CHARS
        } - {()}
        self._longest = max(map(len, self._wholes), default=0)

    def numbers_of(self, line: str) -> bool:
        """Whether every number the line writes is among the transcribed values."""
        return all(number in self._numbers for number in _numbers(line))

    def sentence(self, cell: str) -> bool:
        """Whether a sentence is among them: most of its words, in the values' own order.

        A word is held when it lies in a run of words a value writes too (a sentence
        copied, a word or two apart), or in a value the sentence writes whole (a line
        whose parts were given to the fields they belong to, its labels left out).
        """
        words = _words(cell)
        held = [False] * len(words)
        run = RAG_DATASET_SENTENCE_RUN_WORDS
        for at in range(len(words) - run + 1):
            if tuple(words[at : at + run]) in self._runs:
                held[at : at + run] = [True] * run
        for at in range(len(words)):
            for size in range(1, min(self._longest, len(words) - at) + 1):
                if tuple(words[at : at + size]) in self._wholes:
                    held[at : at + size] = [True] * size
        return sum(held) >= RAG_DATASET_SENTENCE_HELD_SHARE * len(words)


@dataclass(frozen=True, slots=True)
class Spelling:
    """A value as it is looked up in a text: spelled once, looked up in many texts.

    Attributes:
        flat: The value on one line, lowercased.
        plain: The value without its accents, case, spacing and punctuation.
        runs: Its runs of words.
    """

    flat: str
    plain: str
    runs: frozenset[tuple[str, ...]]

    @classmethod
    def of(cls, value: str) -> Spelling:
        """The spelling of a value."""
        return cls(
            flat=_flat(value),
            plain=_plain(value),
            runs=frozenset(_runs(value, RAG_DATASET_VALUE_RUN_WORDS)),
        )


class Written:
    """A text as a value is looked up in it: a document for what was transcribed from it,
    what a page shows for the data it is built on (``interactive_pages.run_check``).
    """

    def __init__(self, text: str) -> None:
        self._flat = _flat(text)
        self._plain = _plain(text)
        self._runs = _runs(text, RAG_DATASET_VALUE_RUN_WORDS)

    def writes(self, value: str) -> bool:
        """Whether the text writes this value, a respelling or a line break apart."""
        return self.spells(Spelling.of(value))

    def spells(self, value: Spelling) -> bool:
        """Whether the text writes a value spelled beforehand."""
        if value.flat in self._flat or value.plain in self._plain:
            return True
        return _share(value.runs, self._runs) >= RAG_DATASET_VALUE_WRITTEN_SHARE


@dataclass(frozen=True, slots=True)
class _Line:
    """One line of the document, as the transcription holds it.

    Attributes:
        figures: It holds a number.
        sentence: It reads as a sentence.
        numbers_held: Every number it writes is among the transcribed values.
        words_held: Every sentence it reads as is among them.
    """

    figures: bool
    sentence: bool
    numbers_held: bool
    words_held: bool

    @classmethod
    def judged(cls, line: str, held: _Held) -> _Line:
        """Look a line of the document up in what the transcription copied."""
        cells = sentences_of(line)
        return cls(
            figures=bool(_numbers(line)),
            sentence=bool(cells),
            numbers_held=held.numbers_of(line),
            words_held=all(held.sentence(cell) for cell in cells),
        )

    @property
    def checked(self) -> bool:
        """Whether the line says something a transcription must hold."""
        return self.figures or self.sentence

    @property
    def figures_held(self) -> bool:
        return self.figures and self.numbers_held

    @property
    def sentence_held(self) -> bool:
        return self.sentence and self.words_held

    @property
    def missing(self) -> bool:
        """Whether the transcription does not hold what the line says."""
        return self.checked and not (self.numbers_held and self.words_held)


def check_transcript(text: str, transcript: Transcript, furniture: Collection[int] = ()) -> Check:
    """Hold a transcription to its document.

    Args:
        text: The document's whole text.
        transcript: What it was transcribed into.
        furniture: The lines (numbered from 0) the transcriber declared page furniture.

    Returns:
        What the transcription holds, misses and adds.
    """
    copied = list(transcript.values())
    held = _Held(copied)
    lines = [_Line.judged(line, held) for line in text.splitlines()]
    missing = tuple(index for index, line in enumerate(lines) if line.missing)
    source = Written(text)
    # A value of one character says too little to be looked up; it still counts above.
    values = [value for value in copied if len(_flat(value)) >= _VALUE_MIN_CHARS]
    return Check(
        checked=sum(line.checked for line in lines),
        figure_lines=sum(line.figures for line in lines),
        figure_lines_held=sum(line.figures_held for line in lines),
        sentences=sum(line.sentence for line in lines),
        sentences_held=sum(line.sentence_held for line in lines),
        missing=missing,
        furniture=tuple(index for index in missing if index in furniture),
        values=len(values),
        unwritten=tuple(value for value in values if not source.writes(value)),
    )
