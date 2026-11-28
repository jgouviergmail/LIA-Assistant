"""Word revision markup of a LIA proposal, and its resolution by the revision ids it issued.

A proposal is written as ordinary Word revisions (ECMA-376 §17.13.5): runs inserted or deleted
(``w:ins``/``w:del``), paragraph marks inserted or deleted (``w:pPr/w:rPr/w:ins|w:del``) and
paragraph forms changed (``w:pPrChange``). Accepting the ids it issued gives the clean document
LIA proposes; rejecting them gives back the document it read. A revision anybody else wrote carries
another id and is never resolved here.
"""

from collections.abc import Iterable
from copy import deepcopy
from typing import Literal

from lxml import etree

from src.domains.writing.word_package import WORD
from src.domains.writing.word_properties import property_element

RevisionKind = Literal["ins", "del"]

_PARAGRAPH = WORD + "p"
_PROPERTIES = WORD + "pPr"
_MARK_PROPERTIES = WORD + "rPr"
_FORM_CHANGE = WORD + "pPrChange"
# Children of a paragraph's properties that are not its form: the mark's run properties, the
# section it closes and the record of a former form.
_NOT_FORM = frozenset({_MARK_PROPERTIES, WORD + "sectPr", _FORM_CHANGE})
_MARK_RECORDS = frozenset(WORD + tag for tag in ("ins", "del", "moveFrom", "moveTo", "rPrChange"))
# Block-level range markers may stand between two paragraphs of a container.
RANGE_MARKERS = frozenset(
    WORD + tag
    for tag in (
        "bookmarkStart",
        "bookmarkEnd",
        "commentRangeStart",
        "commentRangeEnd",
        "permStart",
        "permEnd",
        "proofErr",
    )
)
# Rejecting a deletion gives its words back: deleted text and field code become text again.
_RESTORED_TEXT = {WORD + "delText": WORD + "t", WORD + "delInstrText": WORD + "instrText"}


def next_revision_id(*parts: etree._Element) -> int:
    """Return an id above every numeric ``w:id`` of the parts (revisions, bookmarks, comments).

    Annotation ids are unique across the whole document: the body, its notes, comments,
    headers and footers share them, so every part a revision could be decided in is read.
    """
    identifiers = (
        int(value)
        for part in parts
        for node in part.iter()
        if (value := node.get(WORD + "id", "")).isascii() and value.isdecimal() and len(value) <= 12
    )
    return max(identifiers, default=0) + 1


def same_form(left: etree._Element | None, right: etree._Element | None) -> bool:
    """Whether two paragraph properties (``w:pPr``, or None) give the same form.

    The mark's own formatting, the section break and a form-change record are no form: they
    stay with their paragraph when its form changes.
    """

    def form(props: etree._Element | None) -> list[bytes]:
        return [
            etree.tostring(child, method="c14n")
            for child in (props if props is not None else ())
            if child.tag not in _NOT_FORM
        ]

    return form(left) == form(right)


def paragraph_properties(paragraph: etree._Element) -> etree._Element:
    """Return the paragraph's ``w:pPr``, created as its first child when it has none."""
    props = paragraph.find(_PROPERTIES)
    if props is None:
        props = etree.Element(_PROPERTIES)
        paragraph.insert(0, props)
    return props


def stamped_revisions(body: etree._Element, author: str, date: str) -> int:
    """Count the revisions of one author dated at one instant: one proposal's own marks."""
    return sum(
        1
        for node in body.iter(WORD + "ins", WORD + "del", _FORM_CHANGE)
        if node.get(WORD + "author") == author and node.get(WORD + "date") == date
    )


_RECORDED = (
    WORD + "ins",
    WORD + "del",
    WORD + "moveFrom",
    WORD + "moveTo",
    WORD + "rPrChange",
    _FORM_CHANGE,
)


def revision_marks(body: etree._Element) -> frozenset[tuple[str, str, str]]:
    """Who recorded which kind of revision, and when: one entry per author, kind and instant.

    A revision split in two by an editor keeps its entry; a revision nobody resolved, written
    by somebody else or at another instant, adds one.
    """
    return frozenset(
        (
            etree.QName(node).localname,
            node.get(WORD + "author") or "",
            node.get(WORD + "date") or "",
        )
        for node in body.iter(*_RECORDED)
    )


def accepted_text(body: etree._Element) -> list[str]:
    """The paragraphs' words once every revision, whoever wrote it, is accepted.

    Two packages that differ only by revisions somebody would accept read the same here: it
    tells a tracked rendition from a document it does not describe.
    """
    resolved = deepcopy(body)
    issued = frozenset(
        identity
        for node in resolved.iter(WORD + "ins", WORD + "del", _FORM_CHANGE)
        if (identity := node.get(WORD + "id")) is not None
    )
    resolve_revisions(resolved, issued, accept=True)
    return [
        "".join(node.text or "" for node in paragraph.iter(WORD + "t"))
        for paragraph in resolved.iter(_PARAGRAPH)
    ]


def carries_revision(paragraph: etree._Element) -> bool:
    """Whether a paragraph's mark or form already carries a revision somebody recorded.

    LIA never writes over a pending revision of another author: such a paragraph is held as it
    is, like a protected one, until that revision is accepted or rejected.
    """
    props = paragraph.find(_PROPERTIES)
    if props is None:
        return False
    if props.find(_FORM_CHANGE) is not None:
        return True
    mark = props.find(_MARK_PROPERTIES)
    return mark is not None and any(child.tag in _MARK_RECORDS for child in mark)


def form_of(paragraph: etree._Element) -> etree._Element:
    """Copy a paragraph's properties as a form another paragraph can take.

    The copy keeps the style, list membership, alignment and the mark's own formatting; it drops
    the section break (it belongs to one paragraph) and every revision record.

    Args:
        paragraph: Paragraph whose form is copied.

    Returns:
        A detached ``w:pPr``.
    """
    source = paragraph.find(_PROPERTIES)
    form = deepcopy(source) if source is not None else etree.Element(_PROPERTIES)
    for child in list(form):
        if child.tag in (WORD + "sectPr", _FORM_CHANGE):
            form.remove(child)
    mark = form.find(_MARK_PROPERTIES)
    if mark is not None:
        for record in [child for child in mark if child.tag in _MARK_RECORDS]:
            mark.remove(record)
    return form


class RevisionWriter:
    """Issue unique revision ids for one document part, under one author and date."""

    def __init__(
        self,
        body: etree._Element,
        *,
        author: str,
        date: str,
        others: Iterable[etree._Element] = (),
    ) -> None:
        self._next = next_revision_id(body, *others)
        self._author = author
        self._date = date
        self._issued: list[str] = []

    @property
    def issued(self) -> frozenset[str]:
        """Every revision id this writer handed out."""
        return frozenset(self._issued)

    def record(self, tag: str) -> etree._Element:
        """Create one revision element with the next id, the author and the date."""
        identity = str(self._next)
        self._next += 1
        self._issued.append(identity)
        node = etree.Element(WORD + tag)
        node.set(WORD + "id", identity)
        node.set(WORD + "author", self._author)
        node.set(WORD + "date", self._date)
        return node

    def wrap(self, kind: RevisionKind, runs: Iterable[etree._Element]) -> etree._Element:
        """Wrap runs in one insertion or deletion."""
        revision = self.record(kind)
        revision.extend(runs)
        return revision

    def mark_paragraph(self, paragraph: etree._Element, kind: RevisionKind) -> None:
        """Record the paragraph mark itself as inserted or deleted.

        Raises:
            ValueError: When the mark already carries a revision: LIA never writes over one.
        """
        if carries_revision(paragraph):
            raise ValueError("A pending revision of the paragraph mark is never overwritten")
        mark = property_element(paragraph_properties(paragraph), _MARK_PROPERTIES)
        mark.insert(0, self.record(kind))

    def change_form(self, paragraph: etree._Element, form: etree._Element) -> None:
        """Give a paragraph another form and record the one it had (``w:pPrChange``).

        Its mark's formatting and its section break stay: they are the paragraph's own.

        Args:
            paragraph: Paragraph whose form changes.
            form: Properties of the form it takes, as :func:`form_of` returns them.

        Raises:
            ValueError: When the paragraph already carries a revision: LIA never writes over one.
        """
        if carries_revision(paragraph):
            raise ValueError("A pending revision of the paragraph form is never overwritten")
        props = paragraph_properties(paragraph)
        former = [child for child in props if child.tag not in _NOT_FORM]
        for child in former:
            props.remove(child)
        successor = next((child for child in props if child.tag in _NOT_FORM), None)
        for child in form:
            if child.tag in _NOT_FORM:
                continue
            if successor is None:
                props.append(deepcopy(child))
            else:
                successor.addprevious(deepcopy(child))
        change = self.record("pPrChange")
        etree.SubElement(change, _PROPERTIES).extend(former)
        props.append(change)


def _in_mark(node: etree._Element) -> bool:
    parent = node.getparent()
    return (
        parent is not None
        and parent.tag == _MARK_PROPERTIES
        and (grand := parent.getparent()) is not None
        and grand.tag == _PROPERTIES
    )


def _unwrap(node: etree._Element, *, restore_text: bool) -> None:
    parent = node.getparent()
    assert parent is not None
    position = parent.index(node)
    for offset, child in enumerate(list(node)):
        if restore_text:
            for text in child.iter(*_RESTORED_TEXT):
                text.tag = _RESTORED_TEXT[text.tag]
        parent.insert(position + offset, child)
    parent.remove(node)


def _drop_if_empty(properties: etree._Element) -> None:
    """Remove a mark's properties, then the paragraph's, that only held a revision record.

    An empty ``w:rPr`` or ``w:pPr`` says nothing; removing it gives back the paragraph exactly as
    it was before its mark was recorded.
    """
    while properties.tag in (_MARK_PROPERTIES, _PROPERTIES) and len(properties) == 0:
        parent = properties.getparent()
        if parent is None:
            return
        parent.remove(properties)
        properties = parent


def _restore_form(change: etree._Element) -> None:
    props = change.getparent()
    assert props is not None
    for child in [child for child in props if child.tag not in _NOT_FORM]:
        props.remove(child)
    recorded = change.find(_PROPERTIES)
    successor = next((child for child in props if child.tag in _NOT_FORM), None)
    for child in list(recorded) if recorded is not None else []:
        if successor is None:
            props.append(child)
        else:
            successor.addprevious(child)


def sibling_paragraph(paragraph: etree._Element, *, forward: bool) -> etree._Element | None:
    """Return the paragraph next to this one in its container, past block-level range markers.

    Args:
        paragraph: Paragraph to start from.
        forward: True for the following paragraph, False for the preceding one.

    Returns:
        That paragraph, or None at the container's edge or before another kind of block (a table).
    """
    sibling = paragraph.getnext() if forward else paragraph.getprevious()
    while sibling is not None and sibling.tag in RANGE_MARKERS:
        sibling = sibling.getnext() if forward else sibling.getprevious()
    return sibling if sibling is not None and sibling.tag == _PARAGRAPH else None


def merge_into_next(paragraph: etree._Element) -> None:
    """Join a paragraph whose mark goes into the paragraph that follows it, as Word does.

    The content moves to the start of the next paragraph, whose properties remain.

    Args:
        paragraph: Paragraph losing its mark.

    Raises:
        ValueError: When no paragraph follows in the same container (a mark the markup LIA
            writes never removes).
    """
    following = sibling_paragraph(paragraph, forward=True)
    if following is None:
        raise ValueError("A removed paragraph mark needs a following paragraph")
    position = 1 if following.find(_PROPERTIES) is not None else 0
    for offset, child in enumerate(child for child in paragraph if child.tag != _PROPERTIES):
        following.insert(position + offset, child)
    parent = paragraph.getparent()
    assert parent is not None
    parent.remove(paragraph)


def resolve_revisions(body: etree._Element, issued: frozenset[str], *, accept: bool) -> None:
    """Accept or reject exactly the revisions whose ids a proposal issued.

    Args:
        body: Document body, changed in place.
        issued: Revision ids to resolve; any other revision stays as it is.
        accept: True gives the document the proposal describes, False the one it was made on.
    """
    revisions = [
        node for node in body.iter(WORD + "ins", WORD + "del") if node.get(WORD + "id") in issued
    ]
    _resolve_runs([node for node in revisions if not _in_mark(node)], accept=accept)
    _resolve_forms(
        [node for node in body.iter(_FORM_CHANGE) if node.get(WORD + "id") in issued],
        accept=accept,
    )
    for paragraph in _resolve_marks([node for node in revisions if _in_mark(node)], accept=accept):
        merge_into_next(paragraph)


def _resolve_runs(revisions: list[etree._Element], *, accept: bool) -> None:
    """Keep the words a decision keeps (inserted when accepted, deleted when rejected)."""
    for node in revisions:
        if (node.tag == WORD + "ins") == accept:
            _unwrap(node, restore_text=not accept)
        else:
            parent = node.getparent()
            assert parent is not None
            parent.remove(node)


def _resolve_forms(changes: list[etree._Element], *, accept: bool) -> None:
    """Keep a paragraph's new form when accepted, give its former one back when rejected."""
    for change in changes:
        if not accept:
            _restore_form(change)
        parent = change.getparent()
        assert parent is not None
        parent.remove(change)
        _drop_if_empty(parent)


def _resolve_marks(markers: list[etree._Element], *, accept: bool) -> list[etree._Element]:
    """Settle paragraph marks; return the paragraphs whose mark goes, to join to the next."""
    joined: list[etree._Element] = []
    for marker in markers:
        mark = marker.getparent()
        props = mark.getparent() if mark is not None else None
        paragraph = props.getparent() if props is not None else None
        assert mark is not None and paragraph is not None
        mark.remove(marker)
        _drop_if_empty(mark)
        # Accepting a deleted mark, or rejecting an inserted one, takes the mark away.
        if (marker.tag == WORD + "del") == accept:
            joined.append(paragraph)
    return joined
