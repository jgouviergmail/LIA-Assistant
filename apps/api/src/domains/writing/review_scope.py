"""Translate browser ranges once and apply them only to the captured words."""

import unicodedata
from collections.abc import Iterator
from dataclasses import dataclass

from src.domains.writing.errors import refuse
from src.domains.writing.review_schemas import EditAnchor, WritingScope
from src.domains.writing.schemas import Content, ProtectedPhrases, WordBlock, require_text_capacity


def _source(content: Content, block_id: int | None) -> str:
    """Read the text a scope addresses; reading asks for no write authority."""
    if block_id is None and not content.word_blocks:
        return content.text
    block = next((block for block in content.word_blocks if block.id == block_id), None)
    if block is None:
        refuse("writing_word_scope_conflict")
    return block.text


def require_editable_scope(content: Content, anchor: EditAnchor) -> None:
    """Refuse an edit of a Word passage holding no paragraph the parser admits for editing.

    Args:
        content: Revision the anchor was captured from.
        anchor: Captured scope an edit would be written to.

    Raises:
        BaseAPIException: 409 ``writing_word_locked`` when no paragraph of the passage is
            editable. The code is its own: retrying a conflict helps, retrying this never does.
    """
    if not content.word_blocks:
        return
    covered = {piece.block.id for piece in passage_slices(content, anchor)}
    if not any(block.editable for block in content.word_blocks if block.id in covered):
        refuse("writing_word_locked")


def _spans(listing: str) -> tuple[tuple[int, int], ...]:
    """Read a listing of hexadecimal code points and ``FIRST-LAST`` ranges."""
    return tuple(
        (int(first, 16), int(last or first, 16))
        for first, _, last in (item.partition("-") for item in listing.split())
    )


def _listed(spans: tuple[tuple[int, int], ...], character: str) -> bool:
    return any(first <= ord(character) <= last for first, last in spans)


_ZWJ = "\u200d"
# Controls, format characters and line separators end their cluster whatever follows them
# (UAX #29, GB4), except the format characters the standard attaches to their neighbours:
# the two join controls, the prepended concatenation marks and the emoji tag characters.
_CONTROL_CATEGORIES = frozenset({"Cc", "Cf", "Zl", "Zp"})
_ATTACHING_FORMATS = _spans("600-605 6DD 70F 890-891 8E2 200C-200D 110BD 110CD E0020-E007F")
# Nonspacing and enclosing marks: with the skin tones, what UAX #29 calls Extend (GB9).
_EXTEND_CATEGORIES = frozenset({"Mn", "Me"})
# Spacing marks UAX #29 (Table 2) keeps out of SpacingMark: a caret stands before them.
_DETACHED_MARKS = _spans(
    "102B-102C 1038 1062-1064 1067-106D 1083 1087-108C 108F 109A-109C 1A61 1A63-1A64 AA7B AA7D "
    "11720-11721"
)
# Extended_Pictographic as published for Unicode 16.0 (emoji-data.txt): the only characters
# a joiner glues into one emoji (UAX #29, GB11).
_PICTOGRAPHS = _spans(
    "A9 AE 203C 2049 2122 2139 2194-2199 21A9-21AA 231A-231B 2328 2388 23CF 23E9-23F3 "
    "23F8-23FA 24C2 25AA-25AB 25B6 25C0 25FB-25FE 2600-2605 2607-2612 2614-2685 2690-2705 "
    "2708-2712 2714 2716 271D 2721 2728 2733-2734 2744 2747 274C 274E 2753-2755 2757 "
    "2763-2767 2795-2797 27A1 27B0 27BF 2934-2935 2B05-2B07 2B1B-2B1C 2B50 2B55 3030 303D "
    "3297 3299 1F000-1F0FF 1F10D-1F10F 1F12F 1F16C-1F171 1F17E-1F17F 1F18E 1F191-1F19A "
    "1F1AD-1F1E5 1F201-1F20F 1F21A 1F22F 1F232-1F23A 1F23C-1F23F 1F249-1F3FA 1F400-1F53D "
    "1F546-1F64F 1F680-1F6FF 1F774-1F77F 1F7D5-1F7FF 1F80C-1F80F 1F848-1F84F 1F85A-1F85F "
    "1F888-1F88F 1F8AE-1F8FF 1F90C-1F93A 1F93C-1F945 1F947-1FAFF 1FC00-1FFFD"
)


def _ends_cluster(character: str) -> bool:
    """GB4: a control, a line separator or a plain format character ends its cluster."""
    return unicodedata.category(character) in _CONTROL_CATEGORIES and not _listed(
        _ATTACHING_FORMATS, character
    )


def _extend(character: str) -> bool:
    """GB9: a nonspacing or enclosing mark, or a skin tone, extends the character before it."""
    if "\U0001f3fb" <= character <= "\U0001f3ff":
        return True
    return unicodedata.category(character) in _EXTEND_CATEGORIES


def _attached(character: str) -> bool:
    """GB9, GB9a: the character belongs to the one before it."""
    return _extend(character) or (
        unicodedata.category(character) == "Mc" and not _listed(_DETACHED_MARKS, character)
    )


def _joins_emoji(text: str, index: int) -> bool:
    """GB11: the joiner before ``index`` continues an emoji only between two pictographs."""
    if not _listed(_PICTOGRAPHS, text[index]):
        return False
    base = index - 2
    while base >= 0 and _extend(text[base]):
        base -= 1
    return base >= 0 and _listed(_PICTOGRAPHS, text[base])


def _starts_flag(text: str, index: int) -> bool:
    """GB12, GB13: regional indicators pair up from the start of their run."""
    count = 0
    for character in reversed(text[:index]):
        if not "\U0001f1e6" <= character <= "\U0001f1ff":
            break
        count += 1
    return count % 2 == 0


def _grapheme_boundary(text: str, index: int) -> bool:
    """Tell whether a caret may stand at ``index``, as a browser decides it (UAX #29).

    The rules are applied where refusing protects one character from being split: a line
    ending, a mark or a skin tone after its base, an emoji joined by a ZWJ, a flag. Any
    other position is a boundary, so that no caret a browser offers is turned away.

    Args:
        text: Source the offsets were observed on.
        index: Scalar offset of the caret.

    Returns:
        Whether the offset separates two user-perceived characters.
    """
    if index in (0, len(text)):
        return True
    next_character, previous = text[index], text[index - 1]
    if previous == "\r" and next_character == "\n":
        return False
    if _ends_cluster(previous):
        return True
    if next_character == _ZWJ or _attached(next_character):
        return False
    if previous == _ZWJ:
        return not _joins_emoji(text, index)
    if "\U0001f1e6" <= next_character <= "\U0001f1ff":
        return _starts_flag(text, index)
    return True


def _boundaries(text: str, start: int, end: int) -> tuple[int, int]:
    wire = text.encode("utf-16-le")
    if not 0 <= start <= end <= len(wire) // 2:
        refuse("writing_invalid_selection", 422)
    try:
        left = len(wire[: start * 2].decode("utf-16-le"))
        right = left + len(wire[start * 2 : end * 2].decode("utf-16-le"))
    except UnicodeDecodeError:
        refuse("writing_invalid_selection", 422)
    if not _grapheme_boundary(text, left) or not _grapheme_boundary(text, right):
        refuse("writing_invalid_selection", 422)
    return left, right


def capture_scope(content: Content, scope: WritingScope) -> EditAnchor:
    """Resolve browser offsets against one immutable source, including insertion points.

    Capturing is a reading: a Word paragraph closed to editing is anchored like any other,
    as the whole-document and multi-paragraph scopes already read it. Whoever then writes
    asks ``replace_scope`` or ``require_editable_scope``.

    Args:
        content: Immutable revision the offsets were observed on.
        scope: Paragraph, range or whole document the browser sent.

    Returns:
        The anchor in Unicode scalar offsets, with the exact words it covers.

    Raises:
        BaseAPIException: 409 when the paragraph does not exist, 422 when an offset is
            out of range or splits a character.
    """
    if scope.end_block_id is not None:
        return _capture_word_range(content, scope)
    if content.word_blocks and scope.block_id is None:
        if scope.start is not None:
            refuse("writing_invalid_selection", 422)
        return EditAnchor(block_id=None, start=0, end=len(content.text), before=content.text)
    text = _source(content, scope.block_id)
    if scope.start is None or scope.end is None:
        left, right = 0, len(text)
    else:
        left, right = _boundaries(text, scope.start, scope.end)
    return EditAnchor(block_id=scope.block_id, start=left, end=right, before=text[left:right])


def _capture_word_range(content: Content, scope: WritingScope) -> EditAnchor:
    offsets = {b.id: (b, left) for b, left, _ in _word_offsets(content)}
    first = offsets.get(scope.block_id) if scope.block_id is not None else None
    last = offsets.get(scope.end_block_id) if scope.end_block_id is not None else None
    if first is None or last is None or scope.start is None or scope.end is None:
        refuse("writing_invalid_selection", 422)
    start = _boundaries(first[0].text, scope.start, scope.start)[0]
    end = _boundaries(last[0].text, scope.end, scope.end)[0]
    left, right = first[1] + start, last[1] + end
    # A selection dragged to the start of the next line holds that paragraph's mark, not its
    # words: the paragraph is outside it (and the end of the last line before it likewise).
    if start == len(first[0].text) and left < right:
        left += 1
    if end == 0 and left < right:
        right -= 1
    if left == right:
        # Nothing but a paragraph mark was selected: an insertion point where the next begins.
        return EditAnchor(block_id=last[0].id, start=0, end=0, before="")
    return EditAnchor(block_id=None, start=left, end=right, before=content.text[left:right])


def replace_scope(content: Content, anchor: EditAnchor, replacement: str) -> Content:
    """Change only the captured words of a text document, after checking the saved selection.

    A Word document is never changed here: its proposals are paragraph edits written as
    revisions (``proposal_word``).

    Raises:
        BaseAPIException: 409 ``writing_word_scope_conflict`` on a Word document,
            ``writing_selection_conflict`` when the words moved, ``writing_protected_phrase``
            when a protected phrase meets a change.
    """
    if content.word_blocks:
        refuse("writing_word_scope_conflict")
    text = content.text
    if (
        anchor.block_id is not None
        or anchor.end > len(text)
        or text[anchor.start : anchor.end] != anchor.before
    ):
        refuse("writing_selection_conflict")
    if replacement != anchor.before and scope_intersects_protection(content, anchor):
        refuse("writing_protected_phrase")
    changed = text[: anchor.start] + replacement + text[anchor.end :]
    require_text_capacity(len(changed))
    return content.model_copy(update={"text": changed})


def anchor_span(content: Content, anchor: EditAnchor) -> tuple[int, int]:
    """Locate an anchor in the whole document text, whichever paragraph it addresses.

    Args:
        content: Revision the anchor was captured from.
        anchor: Captured scope, in the offsets of its Word paragraph or of the document.

    Returns:
        The first scalar of the scope and the first scalar after it, in ``content.text``.

    Raises:
        BaseAPIException: 409 ``writing_word_scope_conflict`` when the paragraph is gone.
    """
    offset = 0
    if anchor.block_id is not None:
        start = next(
            (left for block, left, _ in _word_offsets(content) if block.id == anchor.block_id), None
        )
        if start is None:
            refuse("writing_word_scope_conflict")
        offset = start
    return offset + anchor.start, offset + anchor.end


def scope_intersects_protection(content: Content, anchor: EditAnchor) -> bool:
    """Whether protected phrases leave nothing of the scope LIA may rewrite.

    A text scope is protected as soon as one occurrence meets it, adjacent words aside. A Word
    passage is authorized paragraph by paragraph: it is protected only when the phrases close
    every paragraph the parser had admitted.
    """
    if not content.protected_phrases:
        return False
    if content.word_blocks:
        passage = passage_slices(content, anchor)
        admitted = {block.id for block in content.word_blocks if block.editable}
        return any(piece.block.id in admitted for piece in passage) and not any(
            piece.block.editable for piece in passage
        )
    start, end = anchor_span(content, anchor)
    return _intersects_phrase(content.text, start, end, content.protected_phrases)


def _intersects_phrase(text: str, start: int, end: int, phrases: ProtectedPhrases) -> bool:
    for phrase in phrases:
        left = max(0, start - len(phrase) + 1)
        right = end + len(phrase) - 1
        if text.find(phrase, left, right) != -1:
            return True
    return False


def _word_offsets(content: Content) -> Iterator[tuple[WordBlock, int, int]]:
    offset = 0
    for block in content.word_blocks:
        end = offset + len(block.text)
        yield block, offset, end
        offset = end + 1


@dataclass(frozen=True)
class PassageSlice:
    """The part of one Word paragraph a request authorized, in Unicode scalar offsets.

    ``block`` is the whole paragraph, editable only when the parser admits it AND no protected
    phrase meets the authorized part.
    """

    block: WordBlock
    start: int
    end: int


def _covered(
    anchor: EditAnchor, block_id: int, offset: int, end: int, *, whole: bool
) -> tuple[int, int] | None:
    """The document offsets of a paragraph the anchor covers, or None when it covers none."""
    if anchor.block_id is not None:
        if block_id != anchor.block_id:
            return None
        return offset + anchor.start, offset + anchor.end
    if whole or (offset < anchor.end and end > anchor.start):
        return max(offset, anchor.start), min(end, anchor.end)
    if offset == end and anchor.start <= offset < anchor.end:
        # An empty paragraph inside a range across paragraphs belongs to it.
        return offset, offset
    return None


def passage_slices(content: Content, anchor: EditAnchor) -> tuple[PassageSlice, ...]:
    """The Word paragraphs an anchor covers, whole or cut, in reading order.

    Args:
        content: Revision the anchor was captured from.
        anchor: A paragraph's range, a range across paragraphs, or the whole document.

    Returns:
        One slice per covered paragraph; an empty paragraph inside the range counts.

    Raises:
        BaseAPIException: 409 ``writing_word_scope_conflict`` when the paragraph is gone.
    """
    whole = anchor.block_id is None and anchor.start == 0 and anchor.end == len(content.text)
    result: list[PassageSlice] = []
    for block, offset, end in _word_offsets(content):
        covered = _covered(anchor, block.id, offset, end, whole=whole)
        if covered is None:
            continue
        left, right = covered
        editable = block.editable and not _intersects_phrase(
            content.text, left, right, content.protected_phrases
        )
        if editable != block.editable:
            block = block.model_copy(update={"editable": False})
        result.append(PassageSlice(block, left - offset, right - offset))
    if not result:
        refuse("writing_word_scope_conflict")
    return tuple(result)
