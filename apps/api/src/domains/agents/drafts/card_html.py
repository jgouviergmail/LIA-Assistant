"""The ``lia-card`` form of a described draft card, and which surface gets it (ADR-289).

The chat draws data as ``lia-card`` HTML cards; a draft about to become one of
those data is drawn the same way, from the same description the Markdown form
is drawn from (:mod:`~src.domains.agents.drafts.card_spec`). The classes are
the ones the data cards already use — the stylesheet knows them and the
sanitiser lets them through — and every value is the one the Markdown form
shows (``card_spec.shown_value``), escaped: a subject is data, never markup.
A link is drawn only where the description says there is one.

A surface that renders no markup keeps the Markdown form: a ticket comment
(escaped text flattened by
:func:`~src.domains.agents.display.plain_text.markdown_to_plain_text`), an
external channel (Telegram strips every card from the first ``<div``), a
person who chose the ``markdown`` rendering. The surface is decided by the
RUN, not by a caller's guess — see :func:`card_surface`.
"""

from __future__ import annotations

import re
from enum import StrEnum

from src.core.constants import RESPONSE_DISPLAY_MODE_MARKDOWN
from src.core.text_clip import one_line
from src.domains.agents.api.run_origin import out_of_turn_origin_ctx, plain_surface_ctx
from src.domains.agents.context.runtime_context import runtime_display_mode
from src.domains.agents.display.components.base import (
    compact_html,
    escape_html,
    render_desc_block,
    render_section_header,
    safe_url,
)
from src.domains.agents.display.icons import Icons
from src.domains.agents.drafts.card_spec import (
    Block,
    CardSpec,
    Note,
    ResultItem,
    ResultSpec,
    Row,
    shown_value,
)
from src.domains.shared.markdown_literal import read_as_markdown

__all__ = ["CardSurface", "card_surface", "to_html_card", "to_html_result"]


class CardSurface(StrEnum):
    """Where a card is drawn, which decides its form."""

    CHAT = "chat"  # renders HTML: the lia-card form
    PLAIN = "plain"  # renders no markup: the lot-13 Markdown form


def card_surface() -> CardSurface:
    """The surface of the current run, decided by the run, never by a caller.

    Plain — the lot-13 Markdown — for a ticket run (its out-of-turn origin
    is HIDDEN: the board shows the rows, not the chat), for an external
    channel (its handler declares ``plain_surface_ctx`` around the stream),
    and for a person who chose the ``markdown`` rendering (they asked for
    text). The chat's ``lia-card`` otherwise — including a relayed phone
    turn (ADR-290), whose origin is out-of-turn but VISIBLE: its rows are
    the chat's, and so is their card.

    Returns:
        The surface.
    """
    origin = out_of_turn_origin_ctx.get()
    if (origin is not None and origin.hidden) or plain_surface_ctx.get():
        return CardSurface.PLAIN
    if runtime_display_mode() == RESPONSE_DISPLAY_MODE_MARKDOWN:
        return CardSurface.PLAIN
    return CardSurface.CHAT


#: The icon a labelled row wears, by the field key the renderer named
#: (``DRAFT_PREVIEW_LABELS`` keys). A key with no entry draws no icon.
_ROW_ICONS: dict[str, str] = {
    "to": Icons.PERSON,
    "cc": Icons.GROUP,
    "bcc": Icons.GROUP,
    "recipient": Icons.PERSON,
    "from": Icons.PERSON,
    "callee": Icons.PHONE,
    "subject": Icons.TEXT,
    "date": Icons.CALENDAR,
    "attachments": Icons.ATTACHMENT,
    "event": Icons.EVENT,
    "start": Icons.SCHEDULE,
    "end": Icons.SCHEDULE,
    "location": Icons.LOCATION,
    "attendees": Icons.GROUP,
    "answer": Icons.REPLY,
    "already_answered": Icons.REPLY,
    "organizer": Icons.PERSON,
    "reminder": Icons.ALARM,
    "availability": Icons.CALENDAR,
    "visibility": Icons.VISIBILITY,
    "video_conference": Icons.VIDEO_CALL,
    "contact": Icons.PERSON,
    "email": Icons.EMAIL,
    "phone": Icons.PHONE,
    "organization": Icons.WORK,
    "given_name": Icons.PERSON,
    "family_name": Icons.PERSON,
    "job_title": Icons.WORK,
    "website": Icons.LINK,
    "birthday": Icons.CALENDAR,
    "task": Icons.TASK,
    "importance": Icons.INFO,
    "repeat": Icons.SCHEDULE,
    "steps": Icons.TASK,
    "due": Icons.CALENDAR,
    "title": Icons.TASK,
    "file": Icons.FILE,
    "sheet": Icons.SPREADSHEET,
    "range": Icons.SPREADSHEET,
    "changes": Icons.EDIT,
    "type": Icons.INFO,
    "label": Icons.LABEL,
    "label_parent": Icons.LABEL,
    "sublabels_to_delete": Icons.LABEL,
    "sublabels_included": Icons.LABEL,
    "objective": Icons.INFO,
    "schedule": Icons.SCHEDULE,
    "instruction": Icons.TEXT,
    "server": Icons.SETTINGS,
    "tool": Icons.EXTENSION,
    "details": Icons.INFO,
    "context": Icons.INFO,
    "query": Icons.SEARCH,
    "filter_archive": Icons.ARCHIVE,
    "filter_forward": Icons.FORWARD,
    "filter_mark_read": Icons.MARK_EMAIL_READ,
}


def _symbol(name: str) -> str:
    """A Material Symbols marker, which the chat draws in the person's icon style."""
    return f'<span class="material-symbols-outlined">{escape_html(name)}</span>'


def _row_html(row: Row, separator: str) -> str:
    icon_name = _ROW_ICONS.get(row.key or "")
    icon = _symbol(icon_name) if icon_name else ""
    text = f"<strong>{escape_html(row.label)}</strong>{escape_html(separator)}{escape_html(shown_value(row.value))}"
    return f'<div class="lia-d-row">{icon}<span>{text}</span></div>'


def _note_html(note: Note) -> str:
    """A note as a detail row: a link wears the link icon; its emoji is the Markdown's."""
    text = escape_html(shown_value(note.text))
    href = safe_url(note.href) if note.href else ""
    icon = ""
    if href:
        text = f'<a href="{href}" target="_blank" rel="noopener">{text}</a>'
        icon = _symbol(Icons.LINK)
    return f'<div class="lia-d-row">{icon}<span>{text}</span></div>'


def _block_html(block: Block) -> str:
    shown = shown_value(block.text, one_row=False)
    text = "<br>".join(escape_html(line) for line in shown.split("\n"))
    icon_name = _ROW_ICONS.get(block.key or "", Icons.DESCRIPTION)
    return render_section_header(block.label, icon_name, "indigo") + render_desc_block(text)


#: The illustration colour of a result, by its outcome mark.
_MARK_COLORS: dict[str, str] = {"✅": "green", "⚠️": "amber", "🚫": "gray", "❌": "red"}

#: The icon an outcome wears on the HTML card, by its mark: the mark itself is
#: an emoji, which no icon style draws (owner request 2026-11-24).
_MARK_ICONS: dict[str, str] = {
    "✅": Icons.SUCCESS,
    "⚠️": Icons.WARNING,
    "🚫": Icons.BLOCK,
    "❌": Icons.ERROR,
}


#: LIA's own emphasis in a result's headline (``phone_call``); a value's marks
#: are references, which the reader keeps out of this rule's reach.
_HEADLINE_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*")


def _headline_html(headline: str) -> str:
    """A result's headline — Markdown, its values drawn as data — in HTML.

    Escaped whole, LIA's own emphasis showed as literal asterisks
    (« J'appelle **Paul** »), and a value's references as typed.

    Args:
        headline: The described headline (``ResultSpec.headline``).

    Returns:
        One line of HTML: LIA's emphasis drawn, every value's character
        written back escaped.
    """
    return read_as_markdown(
        one_line(headline),
        lambda text: _HEADLINE_BOLD.sub(r"<strong>\1</strong>", escape_html(text)),
        restore=escape_html,
    )


def _card_top(icon_name: str, title_html: str, color: str) -> str:
    return (
        '<div class="lia-card-top">'
        f'<div class="lia-illus lia-illus--{color}">{_symbol(icon_name)}</div>'
        '<div class="lia-card-top__info">'
        f'<div class="lia-card-top__title">{title_html}</div>'
        "</div></div>"
    )


def _lines_html(lines: tuple[Row | Note | Block, ...], separator: str) -> list[str]:
    parts: list[str] = []
    for line in lines:
        if isinstance(line, Row):
            parts.append(_row_html(line, separator))
        elif isinstance(line, Note):
            parts.append(_note_html(line))
        else:
            parts.append(_block_html(line))
    return parts


def _item_html(item: ResultItem, separator: str, first: bool) -> str:
    title = shown_value(item.label)
    if item.secondary:
        title += f" — {shown_value(item.secondary)}"
    parts = [
        render_section_header(
            title,
            _MARK_ICONS.get(item.mark, Icons.INFO),
            _MARK_COLORS.get(item.mark, "indigo"),
            first=first,
        )
    ]
    parts.extend(_row_html(row, separator) for row in item.fields)
    if item.excerpt:
        parts.append(render_desc_block(escape_html(shown_value(item.excerpt))))
    return "".join(parts)


def to_html_result(spec: ResultSpec) -> str:
    """Draw a described execution result as the chat's ``lia-card``.

    Args:
        spec: The result's description.

    Returns:
        One line of HTML: the outcome on top, then the single result's rows
        and blocks, or one section per batch item with its key fields.
    """
    # The outcome is the result's news: its icon, in its colour, heads the card
    # and the headline says it in words (the emojis are the Markdown form's).
    top = _card_top(
        _MARK_ICONS.get(spec.mark, Icons.INFO),
        _headline_html(spec.headline),
        _MARK_COLORS.get(spec.mark, "indigo"),
    )
    parts = _lines_html(spec.lines, spec.separator)
    parts.extend(
        _item_html(item, spec.separator, first=index == 0) for index, item in enumerate(spec.items)
    )
    return compact_html(
        f'<div class="lia-card lia-draft-result">{top}'
        f'<div class="lia-draft__paper">{"".join(parts)}</div></div>'
    )


def to_html_card(spec: CardSpec) -> str:
    """Draw a described card as the chat's ``lia-card``.

    Args:
        spec: The card's description.

    Returns:
        One line of HTML: the draft type's icon and the title on top, the rows
        and notes as detail rows, each block as a section over a description
        block.
    """
    top = _card_top(spec.icon or Icons.INFO, escape_html(shown_value(spec.title)), "indigo")
    parts = _lines_html(spec.lines, spec.separator)
    return compact_html(
        f'<div class="lia-card lia-draft">{top}'
        f'<div class="lia-draft__paper">{"".join(parts)}</div></div>'
    )
