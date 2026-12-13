"""A declaration whose envelope the model garbled never reaches the reader of a stream.

``MachineTagFilter`` removes a declaration the model OPENED correctly — from its
opening to its first « > », across tokens. A declaration whose envelope the model
garbled has no such opening (measured 2026-12-11 and 2026-12-13: a lost « < », a
JSON object): it is a LINE at the end of the answer that is nothing but one
declaration (``answer_declarations.read_declaration_line``). This hold reads each
line's start with the very probe the stored answer is read with:

- a line whose first token cannot open a declaration streams at once — prose is
  never held beyond its first word;
- a line whose first token can is held until it ends, then read whole: anything
  but a declaration is released as written; a declaration is held while only blank
  lines and other declarations follow it — released when anything visible comes
  after (a line in the middle of the answer is the answer's), dropped when the
  answer ends.

So the stream keeps what the response node keeps of the stored answer, and the
chat voice never speaks a self-report the model mis-wrapped. Each character is read
a bounded number of times, however the answer is cut into tokens (ADR-326).
"""

from __future__ import annotations

from typing import Final

from src.core.constants import ANSWER_DECLARATION_LINE_MAX_CHARS
from src.domains.agents.services.answer_declarations import (
    LineProbe,
    LineVerdict,
    read_declaration_line,
)

_PROBING: Final = "probing"
_CANDIDATE: Final = "candidate"
_PROSE: Final = "prose"


class DeclarationLineHold:
    """Holds back the garbled declarations that end ONE streamed answer.

    One instance per stream: it carries the state of the answer it reads.
    """

    _state: str
    _probe: LineProbe
    #: What of the current line is held: all of it while probing, its body once a
    #: candidate whose closing tags were released.
    _line: list[str]
    #: Characters of the current line read so far, released ones included.
    _line_length: int
    #: The candidate line's leading closing tags, released already (empty: none).
    _kept: str
    #: Declaration lines read so far that nothing visible followed yet, and the
    #: blank lines among them.
    _tail: list[str]

    def __init__(self) -> None:
        self._tail = []
        self._start_line()

    def feed(self, text: str) -> str:
        """The answer's part of ``text``, with what was held before it.

        Args:
            text: The answer's next text, machine tags already removed.

        Returns:
            What the reader may receive now.
        """
        out: list[str] = []
        position = 0
        while position < len(text):
            newline = text.find("\n", position)
            end = len(text) if newline < 0 else newline
            self._read_line_part(text[position:end], out)
            if newline < 0:
                break
            self._end_line(out)
            position = newline + 1
        return "".join(out)

    def flush(self) -> str:
        """What is still held when the answer ends, as the stored answer keeps it.

        The last line is read whole; declarations that trail the answer are
        dropped. The hold is then ready for another answer.

        Returns:
            The text to release, possibly empty.
        """
        out: list[str] = []
        if self._state == _CANDIDATE:
            self._settle_candidate(out, "")
        elif self._state == _PROBING:
            line = "".join(self._line)
            if self._probe.finish() is LineVerdict.CANDIDATE:
                self._become_candidate(out)
                self._settle_candidate(out, "")
            elif line.strip() or not self._tail:
                self._release_line(out)
        # Whatever the tail holds trails the answer: the stored answer drops it too.
        self._tail = []
        self._start_line()
        return "".join(out)

    def _start_line(self) -> None:
        self._state = _PROBING
        self._probe = LineProbe()
        self._line = []
        self._line_length = 0
        self._kept = ""

    def _read_line_part(self, part: str, out: list[str]) -> None:
        if not part:
            return
        self._line_length += len(part)
        if self._state == _PROSE:
            out.append(part)
            return
        self._line.append(part)
        if self._state == _PROBING:
            verdict = self._probe.feed(part)
            if verdict is LineVerdict.PROSE:
                self._release_line(out)
                self._state = _PROSE
                return
            if verdict is LineVerdict.CANDIDATE:
                self._become_candidate(out)
        if self._state == _CANDIDATE and self._line_length > ANSWER_DECLARATION_LINE_MAX_CHARS:
            self._release_line(out)
            self._state = _PROSE

    def _end_line(self, out: list[str]) -> None:
        if self._state == _PROSE:
            out.append("\n")
        elif self._state == _CANDIDATE:
            self._settle_candidate(out, "\n")
        elif self._probe.finish() is LineVerdict.CANDIDATE:
            self._become_candidate(out)
            self._settle_candidate(out, "\n")
        elif "".join(self._line).strip():
            self._release_line(out)
            out.append("\n")
        else:
            # A blank line: part of the tail when one is held, the answer's otherwise.
            (self._tail if self._tail else out).append("".join(self._line) + "\n")
        self._start_line()

    def _become_candidate(self, out: list[str]) -> None:
        """The line may be a declaration: hold it — but its closing tags are the answer's."""
        self._state = _CANDIDATE
        line = "".join(self._line)
        kept = line[: self._probe.kept_end]
        if kept.strip():
            # Closing tags before the declaration: the answer ends HERE, so nothing
            # held above this line trails it.
            self._release_tail(out)
            out.append(kept)
            self._kept = kept
            self._line = [line[self._probe.kept_end :]]

    def _settle_candidate(self, out: list[str], newline: str) -> None:
        """The candidate line ended: read whole, it is a declaration or the answer's."""
        body = "".join(self._line)
        within_bound = self._line_length <= ANSWER_DECLARATION_LINE_MAX_CHARS
        if within_bound and read_declaration_line(self._kept + body) is not None:
            self._tail.append(body + newline)
        else:
            self._release_tail(out)
            out.append(body + newline)
        self._line = []

    def _release_line(self, out: list[str]) -> None:
        self._release_tail(out)
        out.append("".join(self._line))
        self._line = []

    def _release_tail(self, out: list[str]) -> None:
        out.extend(self._tail)
        self._tail = []
