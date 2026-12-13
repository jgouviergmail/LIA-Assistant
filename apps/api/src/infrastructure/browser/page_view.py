"""What the browser agent sees of a page: Playwright's AI snapshot, lean and budgeted.

``aria_snapshot(mode="ai")`` names the elements of every frame with references (``e12``; ``f1e3`` in
a frame or a later document) that the ``aria-ref=`` locator resolves to THAT element, so the agent
acts on exactly what it read. Each new document takes a new prefix: a reference read on a page left
behind never names an element of the next one (measured on Chromium 156, 2026-12-06).

A real page's full snapshot weighs 6k to 136k tokens. The lean view keeps what an agent acts on and
reads by — every actionable control, named or not, headings, landmarks, named images and cells, text
cut at ``BROWSER_VIEW_TEXT_CHARS`` — and folds a list past ``BROWSER_VIEW_LIST_KEEP`` items behind the
reference that unfolds it (median 7.5k tokens on 9 real pages, every control and field kept). A view
longer than its budget is cut at a line and counts what it hid, for the caller to state (ADR-185). A
TARGET view, one element unfolded, is the snapshot itself: addresses and every item included.

Pure functions over text: the session runs :func:`render_view` off the event loop.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from typing import Final

from src.core.constants import (
    BROWSER_INTERACTIVE_ROLES,
    BROWSER_LANDMARK_ROLES,
    BROWSER_NAMED_CONTENT_ROLES,
    BROWSER_VIEW_LINE_CHARS,
    BROWSER_VIEW_LIST_KEEP,
    BROWSER_VIEW_TEXT_CHARS,
)
from src.core.token_budget import count_external_tokens

#: A reference as Playwright writes it.
REF_FORMAT: Final = re.compile(r"(?:f\d+)?e\d+")

_ROLE_LINE: Final = re.compile(r"^\s*- ([a-z]+)\b")
_REF_MARK: Final = re.compile(r"\[ref=((?:f\d+)?e\d+)\]")
_URL_PREFIX: Final = "- /url:"
_TEXT_PREFIX: Final = "- text:"
#: Containers whose items fold past ``BROWSER_VIEW_LIST_KEEP``, and the role of their items.
_FOLDED_ITEMS: Final = {"list": "listitem", "listbox": "option", "combobox": "option"}


@dataclass(frozen=True, slots=True)
class PageView:
    """A view of a page as the agent reads it."""

    text: str
    #: Lines the token budget cut off the end of the view.
    hidden_lines: int
    #: References of actionable controls the view shows.
    actionable: int
    #: References of the whole snapshot the view was built from.
    total_refs: int
    #: Tokens the view takes, counted as its budget counts them.
    tokens: int


@dataclass(slots=True)
class _Fold:
    """A container whose items are being counted."""

    indent: int
    item_role: str
    ref: str | None
    items: int = 0


def normalize_ref(raw: str) -> str | None:
    """The reference a model meant, or None when it names none.

    A model copies what it read: ``[ref=e12]``, ``[E12]``, ``ref=e12``, `` e12 ``.

    Args:
        raw: The reference as the model wrote it.

    Returns:
        The reference in Playwright's form, or None.
    """
    candidate = raw.strip().strip("[]").strip()
    if candidate.lower().startswith("ref="):
        candidate = candidate[len("ref=") :]
    candidate = candidate.strip().lower()
    return candidate if REF_FORMAT.fullmatch(candidate) else None


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _role(line: str) -> str | None:
    match = _ROLE_LINE.match(line)
    return match.group(1) if match else None


def _ref_of(line: str) -> str | None:
    match = _REF_MARK.search(line)
    return match.group(1) if match else None


def _cut(line: str, limit: int) -> str:
    return line if len(line) <= limit else line[:limit] + "…"


def _line_limit(stripped: str, role: str | None) -> int | None:
    """How much of a line the lean view keeps, or None when it leaves the line out."""
    if stripped.startswith(_URL_PREFIX):
        return None
    if stripped.startswith(_TEXT_PREFIX) or role == "paragraph":
        return BROWSER_VIEW_TEXT_CHARS
    if role in BROWSER_INTERACTIVE_ROLES or role == "heading" or role in BROWSER_LANDMARK_ROLES:
        return BROWSER_VIEW_LINE_CHARS
    if role in BROWSER_NAMED_CONTENT_ROLES and '"' in stripped:
        return BROWSER_VIEW_LINE_CHARS
    return None


def _close(fold: _Fold, out: list[str]) -> None:
    hidden = fold.items - BROWSER_VIEW_LIST_KEEP
    if hidden > 0:
        expand = f" (expand with ref={fold.ref})" if fold.ref else ""
        out.append(" " * (fold.indent + 2) + f"- … {hidden} more items{expand}")


def lean_view(snapshot: str) -> str:
    """The lines of an AI snapshot an agent acts on and reads by, long lists folded.

    Args:
        snapshot: ``aria_snapshot(mode="ai")`` of a page.

    Returns:
        The lean view, each kept line at its original indentation.
    """
    out: list[str] = []
    folds: list[_Fold] = []
    skip_below: int | None = None
    for line in snapshot.splitlines():
        indent = _indent(line)
        if skip_below is not None:
            if indent > skip_below:
                continue
            skip_below = None
        while folds and indent <= folds[-1].indent:
            _close(folds.pop(), out)
        role = _role(line)
        if folds and role == folds[-1].item_role and indent > folds[-1].indent:
            folds[-1].items += 1
            if folds[-1].items > BROWSER_VIEW_LIST_KEEP:
                skip_below = indent
                continue
        if role in _FOLDED_ITEMS:
            folds.append(_Fold(indent=indent, item_role=_FOLDED_ITEMS[role], ref=_ref_of(line)))
        limit = _line_limit(line.strip(), role)
        if limit is not None:
            out.append(_cut(line, indent + limit))
    while folds:
        _close(folds.pop(), out)
    return "\n".join(out)


def _within(text: str, budget_tokens: int) -> tuple[str, int, int]:
    """``text`` cut at the line its budget ends on, the lines that hid, the tokens kept."""
    lines = text.splitlines()
    spent = 0
    for index, line in enumerate(lines):
        cost = count_external_tokens(line) + 1  # the line and its break
        if spent + cost > budget_tokens:
            return "\n".join(lines[:index]), len(lines) - index, spent
        spent += cost
    return text, 0, spent


def _actionable(text: str) -> int:
    return sum(
        1
        for line in text.splitlines()
        if _role(line) in BROWSER_INTERACTIVE_ROLES and _REF_MARK.search(line)
    )


def render_view(snapshot: str, *, lean: bool, budget_tokens: int) -> PageView:
    """The view of a snapshot an agent reads, within its token budget.

    Args:
        snapshot: ``aria_snapshot(mode="ai")`` of a page or of one element.
        lean: True for a page (the lean view); False for an element unfolded whole.
        budget_tokens: The tokens the view may take.

    Returns:
        The view, with what the budget hid and the references it counts.
    """
    text, hidden, tokens = _within(lean_view(snapshot) if lean else snapshot, budget_tokens)
    return PageView(
        text=text,
        hidden_lines=hidden,
        actionable=_actionable(text),
        total_refs=len(_REF_MARK.findall(snapshot)),
        tokens=tokens,
    )


def document_key(view: str) -> str:
    """The document a view shows, by its references' prefix: ``e12`` → ``""``, ``f3e2`` → ``f3``.

    Each new document of a tab takes a new prefix (measured on Chromium 156), so two views
    with one key show one document, its references unchanged.
    """
    match = _REF_MARK.search(view)
    return "" if match is None else match.group(1).rsplit("e", 1)[0]


def view_changes(before: str, after: str, max_share: float) -> str | None:
    """The lines of ``after`` that differ from ``before``: removed ``-``, added ``+``.

    Args:
        before: The last view the agent read of this document.
        after: The view now.
        max_share: Past this share of ``after``'s lines, the changes are the page itself.

    Returns:
        The changed lines, at their indentation ("" when nothing changed); None when they
        exceed ``max_share`` of the new view, which is then shown whole.
    """
    old, new = before.splitlines(), after.splitlines()
    changed: list[str] = []
    matcher = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    for tag, start, end, new_start, new_end in matcher.get_opcodes():
        if tag != "equal":
            changed += [f"- {line}" for line in old[start:end]]
            changed += [f"+ {line}" for line in new[new_start:new_end]]
    if len(changed) > max(len(new), 1) * max_share:
        return None
    return "\n".join(changed)


def _address_after(lines: list[str], index: int) -> str | None:
    """The address Playwright writes as a link's first child line, if any.

    YAML quotes an address that starts with a character it reserves (``"#offre-3"``); the
    quotes are notation, not part of the address.
    """
    if index + 1 >= len(lines):
        return None
    following = lines[index + 1]
    stripped = following.strip()
    if _indent(following) > _indent(lines[index]) and stripped.startswith(_URL_PREFIX):
        address = stripped[len(_URL_PREFIX) :].strip()
        quoted = len(address) >= 2 and address[0] == address[-1] == '"'
        return address[1:-1] if quoted else address
    return None


def find_matches(snapshot: str, needle: str) -> list[str]:
    """Every element or text of a snapshot that ``needle`` names, as the agent can act on it.

    Matching ignores case and reads an element's line and its address. A link match carries
    its address; a text without a reference names the nearest element around it that has one.

    Args:
        snapshot: The whole ``aria_snapshot(mode="ai")`` of a page.
        needle: The text to look for.

    Returns:
        One line per match, in page order.
    """
    if not needle.strip():
        return []
    # A literal pattern: positions stay those of the line, and no input can backtrack.
    wanted = re.compile(re.escape(needle.strip()), re.IGNORECASE)
    lines = snapshot.splitlines()
    anchors: list[tuple[int, str]] = []
    found: list[str] = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith(_URL_PREFIX):
            continue
        indent = _indent(line)
        while anchors and anchors[-1][0] >= indent:
            anchors.pop()
        element = stripped.removeprefix("- ").rstrip(":")
        address = _address_after(lines, index)
        hit = wanted.search(element)
        if hit or (address and wanted.search(address)):
            anchor = anchors[-1][1] if anchors and _ref_of(stripped) is None else None
            found.append(_match_line(element, hit.start() if hit else 0, address, anchor))
        if _ref_of(stripped) is not None:
            anchors.append((indent, _cut(element, BROWSER_VIEW_LINE_CHARS)))
    return found


def _match_line(element: str, at: int, address: str | None, anchor: str | None) -> str:
    """One match as the agent reads it: a link with its address, a text with its anchor."""
    entry = _excerpt(element, at)
    if address:
        return f"{entry} → {_cut(address, BROWSER_VIEW_LINE_CHARS)}"
    if anchor is not None:
        return f"{entry} (in {anchor})"
    return entry


def _excerpt(text: str, at: int) -> str:
    """``text`` within a line of the view, the character at ``at`` kept in sight."""
    limit = BROWSER_VIEW_LINE_CHARS
    if len(text) <= limit:
        return text
    if at < limit * 2 // 3:
        return text[:limit] + "…"
    head = limit // 3
    start = at - head
    return f"{text[:head]}…{text[start : start + limit - head]}…"


__all__ = [
    "REF_FORMAT",
    "PageView",
    "document_key",
    "find_matches",
    "lean_view",
    "normalize_ref",
    "render_view",
    "view_changes",
]
