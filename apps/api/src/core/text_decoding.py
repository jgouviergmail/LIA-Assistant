"""What the bytes of a text file say — one door for every reader.

A text file names no encoding. Three writers reach LIA: UTF-8 (nearly
everything), UTF-16 behind its byte-order mark (a Windows « Unicode » export),
and Windows' own letters — what a spreadsheet on a Western Windows desktop
writes when it exports a CSV. Read as UTF-8 with replacement, that last one
lost every accent to U+FFFD.

The rule, in order:

1. a UTF-16 mark is believed;
2. bytes that ARE UTF-8 are UTF-8 (a UTF-8 mark is no letter);
3. bytes that are not are told apart by what they mostly are: a UTF-8 text with
   a damaged byte keeps its letters and loses that byte alone, while a text
   whose accents are all single bytes is read in Windows' letters. Reading a
   UTF-8 text in Windows' letters would turn each of its accents into two wrong
   ones — one damaged byte must never cost the whole text.

No other legacy encoding is guessed: nothing in the bytes tells one from
another, and a wrong guess reads no better than the replacement it replaces.

A text can also come ALREADY mis-read: a model wrote it so (measured
2026-11-24, a whole summary written as if its UTF-8 had been read in a
Central-European code page, from an input that was clean). Such a text is told
by its marks (:func:`misencoding_marks`): the first byte of a two-byte UTF-8
letter of the Latin scripts as a legacy code page shows it, followed by what
the letter's next byte became there; the start of a three-byte punctuation
shown the same way; or a replacement character. No text well written in a
language LIA speaks holds one. Nothing here repairs such a text: a model's
mis-reading is no decoding, and reversing it would guess.
"""

from __future__ import annotations

import codecs
import re
from typing import Final

#: Windows' own letters, what a Western Windows desktop exports a CSV in.
WINDOWS_LETTERS: Final = "cp1252"
_UTF8: Final = "utf-8-sig"
_UTF16_MARKS: Final = (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)
_REPLACEMENT: Final = "�"
#: The code pages a UTF-8 text is mis-read in: Windows' Western and Central-European letters,
#: and ISO Latin-1.
_MISREAD_IN: Final = (WINDOWS_LETTERS, "cp1250", "latin-1")


def _shown(first: int, last: int) -> str:
    """Every character the bytes ``first``..``last`` are shown as in a code page above, escaped."""
    shown = {
        bytes([byte]).decode(letters, errors="ignore")
        for byte in range(first, last + 1)
        for letters in _MISREAD_IN
    }
    return "".join(re.escape(char) for char in sorted(shown - {""}))


#: The start of a three-byte UTF-8 punctuation (E2 80: a dash, a curly quote, an ellipsis) as
#: the Windows code pages show it.
_PUNCTUATION_START: Final = bytes([0xE2, 0x80]).decode(WINDOWS_LETTERS)
#: A mark: the first byte of a two-byte Latin letter (C2..C5) followed by a continuation byte
#: (80..BF) as a code page shows them, the start of a three-byte punctuation, or U+FFFD.
_MISENCODING: Final = re.compile(
    f"[{_shown(0xC2, 0xC5)}][{_shown(0x80, 0xBF)}]|{_PUNCTUATION_START}|{_REPLACEMENT}"
)


def decode_text(data: bytes, *, cut: bool = False) -> str:
    """The text a file's bytes say.

    Args:
        data: The file's bytes, or their beginning.
        cut: Whether ``data`` stops at a byte bound rather than at the file's
            end. A letter the bound cut in two is then withheld, and is never a
            reason to read the text otherwise.

    Returns:
        The text. A byte that is no letter in the encoding the text is read in
        becomes U+FFFD; nothing raises.
    """
    whole = not cut
    if data.startswith(_UTF16_MARKS):
        return codecs.getincrementaldecoder("utf-16")("replace").decode(data, final=whole)
    try:
        return codecs.getincrementaldecoder(_UTF8)("strict").decode(data, final=whole)
    except UnicodeDecodeError:
        as_utf8 = codecs.getincrementaldecoder(_UTF8)("replace").decode(data, final=whole)
    if _is_mostly_utf8(as_utf8):
        return as_utf8
    return data.decode(WINDOWS_LETTERS, errors="replace")


def _is_mostly_utf8(as_utf8: str) -> bool:
    """Whether a text read as UTF-8 with replacement was UTF-8 with damage.

    In a UTF-8 text nearly every non-ASCII letter decodes; in a text of
    single-byte accents nearly none does, each one becoming a replacement.

    Args:
        as_utf8: The bytes decoded as UTF-8, undecodable ones replaced.

    Returns:
        True when more non-ASCII letters were read than bytes were replaced.
    """
    damaged = as_utf8.count(_REPLACEMENT)
    beyond_ascii = len(as_utf8) - len(as_utf8.encode("ascii", errors="ignore"))
    return beyond_ascii - damaged > damaged


def storable_text(text: str) -> str:
    """The text without U+0000, the one character PostgreSQL refuses in a text.

    A PDF whose font names no letter for a glyph reads it as U+0000, and one of them
    made the database refuse the whole document (measured 2026-12-26 on two stored
    PDFs). It shows a reader nothing: it is left out, every word stays.

    Args:
        text: What a document's reader returned.

    Returns:
        The same text without that character.
    """
    return text.replace("\x00", "")


def misencoding_marks(text: str) -> frozenset[str]:
    """The marks of a text whose letters were read in the wrong encoding (see the module).

    Args:
        text: A text, as it was written or decoded.

    Returns:
        Each mark found, once; empty for a text well written.
    """
    return frozenset(_MISENCODING.findall(text))
