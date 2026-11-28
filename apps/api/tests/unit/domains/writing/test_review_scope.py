"""A proposal is limited to the precise document range the person selected."""

import pytest

from src.core.exceptions import BaseAPIException
from src.domains.writing.review_schemas import WritingScope
from src.domains.writing.review_scope import (
    capture_scope,
    passage_slices,
    replace_scope,
    require_editable_scope,
    scope_intersects_protection,
)
from src.domains.writing.schemas import Content, WordBlock

pytestmark = pytest.mark.unit


def _office_with_a_locked_paragraph() -> Content:
    blocks = (
        WordBlock(id=0, text="Editable intro", editable=True),
        WordBlock(id=1, text="Locked field text", editable=False),
        WordBlock(id=2, text="Editable outro", editable=True),
    )
    return Content(
        title="Office", text="\n".join(block.text for block in blocks), word_blocks=blocks
    )


def _slices(content: Content, scope: WritingScope) -> list[tuple[int, int, int, bool]]:
    return [
        (piece.block.id, piece.start, piece.end, piece.block.editable)
        for piece in passage_slices(content, capture_scope(content, scope))
    ]


def test_a_locked_word_paragraph_is_read_through_every_scope_shape() -> None:
    source = _office_with_a_locked_paragraph()
    # The whole document and a range across paragraphs already read the locked one.
    assert "Locked field text" in capture_scope(source, WritingScope()).before
    crossing = capture_scope(source, WritingScope(block_id=0, end_block_id=1, start=9, end=12))
    assert crossing.before == "intro\nLocked field"
    # Its own selection, active paragraph and cursor are the same reading.
    selection = capture_scope(source, WritingScope(block_id=1, start=7, end=12))
    assert (selection.block_id, selection.start, selection.end) == (1, 7, 12)
    assert selection.before == "field"
    assert capture_scope(source, WritingScope(block_id=1)).before == "Locked field text"
    cursor = capture_scope(source, WritingScope(block_id=1, start=6, end=6))
    assert (cursor.block_id, cursor.start, cursor.end, cursor.before) == (1, 6, 6, "")
    # A paragraph the document does not hold is still no scope at all.
    with pytest.raises(BaseAPIException) as missing:
        capture_scope(source, WritingScope(block_id=9))
    assert missing.value.detail == {"error_code": "writing_word_scope_conflict"}


@pytest.mark.parametrize(
    "scope",
    [
        WritingScope(block_id=1),
        WritingScope(block_id=1, start=7, end=12),
        WritingScope(block_id=1, start=6, end=6),
    ],
)
def test_an_edit_of_a_passage_holding_only_locked_paragraphs_is_refused(
    scope: WritingScope,
) -> None:
    source = _office_with_a_locked_paragraph()
    with pytest.raises(BaseAPIException) as refused:
        require_editable_scope(source, capture_scope(source, scope))
    assert refused.value.status_code == 409
    assert refused.value.detail == {"error_code": "writing_word_locked"}
    # A passage holding an editable paragraph beside it is an edit LIA may propose.
    for open_scope in (
        WritingScope(),
        WritingScope(block_id=0, end_block_id=1, start=9, end=12),
        WritingScope(block_id=2),
    ):
        require_editable_scope(source, capture_scope(source, open_scope))


def test_a_word_document_is_never_changed_by_a_flat_replacement() -> None:
    source = _office_with_a_locked_paragraph()
    scopes = (WritingScope(), WritingScope(block_id=0), WritingScope(block_id=0, start=0, end=4))
    for scope in scopes:
        with pytest.raises(BaseAPIException) as refused:
            replace_scope(source, capture_scope(source, scope), "LIA's words")
        assert refused.value.detail == {"error_code": "writing_word_scope_conflict"}


def test_a_word_passage_holds_each_paragraph_whole_or_cut_where_the_selection_is() -> None:
    blocks = tuple(
        WordBlock(id=i, text=value, editable=True)
        for i, value in enumerate(("Before 🙂first", "second after", "", "untouched"))
    )
    source = Content(title="Draft", text="\n".join(b.text for b in blocks), word_blocks=blocks)
    # The browser counts UTF-16 units: the emoji is two of them, one scalar.
    assert _slices(source, WritingScope(block_id=0, end_block_id=1, start=9, end=6)) == [
        (0, 8, 13, True),
        (1, 0, 6, True),
    ]
    assert _slices(source, WritingScope(block_id=1, end_block_id=3, start=0, end=4)) == [
        (1, 0, 12, True),
        (2, 0, 0, True),
        (3, 0, 4, True),
    ]
    assert _slices(source, WritingScope(block_id=3, start=2, end=2)) == [(3, 2, 2, True)]
    assert [piece[0] for piece in _slices(source, WritingScope())] == [0, 1, 2, 3]


def test_protected_phrases_close_the_paragraphs_they_meet_and_only_those() -> None:
    blocks = (
        WordBlock(id=0, text="Intro brève", editable=True, heading=1),
        WordBlock(id=1, text="Sujet bref", editable=True),
        WordBlock(id=2, text="Annexe secrète", editable=True),
        WordBlock(id=3, text="Confidentiel", editable=True),
        WordBlock(id=4, text="Champ Word", editable=False),
    )
    source = Content(
        title="Draft",
        text="\n".join(block.text for block in blocks),
        word_blocks=blocks,
        protected_phrases=("secrète\nConfidentiel",),
    )
    whole = capture_scope(source, WritingScope())
    assert [piece[3] for piece in _slices(source, WritingScope())] == [
        True,
        True,
        False,
        False,
        False,
    ]
    # The whole document keeps paragraphs LIA may rewrite: it is no protected scope.
    assert scope_intersects_protection(source, whole) is False
    # Words next to the phrase stay open; words of the phrase close their paragraph.
    adjacent = WritingScope(block_id=2, start=0, end=6)
    assert _slices(source, adjacent) == [(2, 0, 6, True)]
    assert scope_intersects_protection(source, capture_scope(source, adjacent)) is False
    overlap = WritingScope(block_id=2, start=7, end=9)
    assert _slices(source, overlap) == [(2, 7, 9, False)]
    assert scope_intersects_protection(source, capture_scope(source, overlap)) is True
    # A paragraph the parser locked is no protected phrase: an edit is refused as locked.
    locked = capture_scope(source, WritingScope(block_id=4))
    assert scope_intersects_protection(source, locked) is False


def test_utf16_selection_changes_the_second_occurrence_only() -> None:
    content = Content(title="Private", text="🌿alpha / alpha / fin")
    anchor = capture_scope(content, WritingScope(start=10, end=15))
    assert anchor.before == "alpha"
    updated = replace_scope(content, anchor, "bêta")
    assert updated.text == "🌿alpha / bêta / fin"


@pytest.mark.parametrize("offset", [1, 3])
def test_split_surrogate_or_combining_mark_is_refused(offset: int) -> None:
    content = Content(title="Private", text="🌿e\u0301clair")
    with pytest.raises(BaseAPIException) as refusal:
        capture_scope(content, WritingScope(start=offset, end=offset))
    assert refusal.value.status_code == 422


def _caret(text: str, index: int) -> WritingScope:
    """The browser's UTF-16 offset of a caret standing before the scalar at ``index``."""
    offset = len(text[:index].encode("utf-16-le")) // 2
    return WritingScope(start=offset, end=offset)


@pytest.mark.parametrize(
    ("text", "index"),
    [
        # Burmese vowel signs and visarga are spacing marks UAX #29 keeps out of SpacingMark.
        ("မာ", 1),
        ("ပါ", 1),
        ("ကား", 1),
        ("ကား", 2),
        ("ᨠᩣ", 1),
        # A joiner glues emoji only: after it, a letter or a punctuation mark starts a cluster.
        ("ක්‍ර", 3),
        ("ه‍.", 2),
        ("ന്‍\U0001f600", 3),
        ("a‍\U0001f600", 2),
        ("\U0001f680ေ‍\U0001f600", 3),
        # A line break, a tab or a format character ends its cluster, whatever follows it.
        ("a\ńb", 2),
        ("\t́", 1),
        ("a\n‍b", 2),
        ("a‎́", 2),
        # Two flags side by side separate between the pairs.
        ("\U0001f1eb\U0001f1f7\U0001f1e9\U0001f1ea", 2),
    ],
)
def test_a_caret_the_browser_offers_is_a_selection_boundary(text: str, index: int) -> None:
    content = Content(title="Private", text=text)
    anchor = capture_scope(content, _caret(text, index))
    assert (anchor.start, anchor.end, anchor.before) == (index, index, "")
    assert capture_scope(content, WritingScope(start=0, end=_caret(text, index).end)).before == (
        text[:index]
    )


@pytest.mark.parametrize(
    ("text", "index"),
    [
        # An emoji joined by a ZWJ, with and without a skin tone or a presentation selector.
        ("\U0001f469‍\U0001f680", 1),
        ("\U0001f469‍\U0001f680", 2),
        ("\U0001f469\U0001f3fd‍\U0001f680", 1),
        ("\U0001f469\U0001f3fd‍\U0001f680", 2),
        ("\U0001f469\U0001f3fd‍\U0001f680", 3),
        ("❤️‍\U0001f525", 1),
        ("❤️‍\U0001f525", 2),
        ("❤️‍\U0001f525", 3),
        # The joined pictograph may be an arrow or a sign, not only a picture.
        ("🙂‍↔️", 2),
        ("🙂‍↔️", 3),
        ("\U0001f3f3️‍⚧️", 3),
        # A skin tone, a flag, a keycap and a line ending are one character each.
        ("\U0001f44d\U0001f3fd", 1),
        ("\U0001f1eb\U0001f1f7\U0001f1e9\U0001f1ea", 1),
        ("\U0001f1eb\U0001f1f7\U0001f1e9\U0001f1ea", 3),
        ("1️⃣", 1),
        ("1️⃣", 2),
        ("a\r\nb", 2),
        # Marks that do belong to their base: combining, spacing, and the joiner itself.
        ("é", 1),
        ("ကေ", 1),
        ("ကိ", 1),
        ("कि", 1),
        ("ක්‍ර", 1),
        ("ක්‍ර", 2),
        # Format characters that do not end their cluster keep the mark that follows them:
        # a non-joiner, an Arabic number sign, an emoji tag.
        ("a‌́", 2),
        ("؀́", 1),
        ("\U0001f3f4\U000e0067́", 2),
    ],
)
def test_a_caret_inside_one_character_is_refused(text: str, index: int) -> None:
    content = Content(title="Private", text=text)
    with pytest.raises(BaseAPIException) as refusal:
        capture_scope(content, _caret(text, index))
    assert refusal.value.status_code == 422
    assert refusal.value.detail == {"error_code": "writing_invalid_selection"}


def test_a_text_replacement_never_lands_on_words_that_moved() -> None:
    content = Content(title="Notes", text="Safe words here")
    anchor = capture_scope(content, WritingScope(start=5, end=10))
    assert replace_scope(content, anchor, "plain").text == "Safe plain here"
    moved = content.model_copy(update={"text": "Other words here"})
    with pytest.raises(BaseAPIException) as refused:
        replace_scope(moved, anchor, "plain")
    assert refused.value.detail == {"error_code": "writing_selection_conflict"}
    beyond = capture_scope(content, WritingScope(start=15, end=15))
    shorter = content.model_copy(update={"text": "Safe"})
    with pytest.raises(BaseAPIException):
        replace_scope(shorter, beyond, " end")


def test_an_editor_can_protect_a_phrase_from_lia_without_locking_adjacent_text() -> None:
    content = Content(title="Notes", text="open protected end", protected_phrases=("protected",))
    with pytest.raises(BaseAPIException) as refusal:
        replace_scope(content, capture_scope(content, WritingScope(start=6, end=7)), "x")
    assert refusal.value.status_code == 409
    result = replace_scope(content, capture_scope(content, WritingScope(start=0, end=4)), "start")
    assert result.text == "start protected end"
    assert result.protected_phrases == ("protected",)
