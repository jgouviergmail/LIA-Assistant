"""The browser's confirmation cards (ADR-059, ADR-403, ADR-419): an act, a page handed, a sign-in.

Each is described in the card vocabulary (``card_spec``) from what the page and the task
produced: the site and the control as data, a form's labels made plain words, never a page's
address nor a password. ``preview_renderer`` dispatches to them by draft type.
"""

from __future__ import annotations

import re
from typing import Any, get_args

from src.core.text_clip import one_line
from src.domains.agents.drafts.card_spec import PreviewLine, Row
from src.domains.agents.drafts.preview_rows import FormatDt, argument_value, note, row
from src.infrastructure.browser.stakes import Stake

#: All a page's label keeps on a card: letters, digits, spaces, apostrophes and hyphens —
#: no emphasis, link, autolinked address (« www. », « https: »), code, HTML or escape.
_NOT_PLAIN = re.compile(r"[^\w\s'’-]|_")


def _plain_words(text: object) -> str:
    """A page's label as plain words: a row's label is drawn as written, never as data."""
    return one_line(_NOT_PLAIN.sub(" ", str(text)))


def render_browser_commitment(
    content: dict[str, Any], lbl: dict[str, str], format_dt: FormatDt
) -> list[PreviewLine]:
    """Render an act the browser would send (ADR-059): the site, the control, what it sends, why.

    The control's name comes from the page and the values from the task: both are drawn
    as data. Each field sent is a row of its own, under the page's label made plain words
    (a row's label is drawn as written), joined to its value by the reader's punctuation.
    Last, why LIA asks: what the act carries of the person (amendment (k)), in LIA's words.
    """
    lines: list[PreviewLine] = [
        row(lbl, "site", argument_value(content.get("site") or "?")),
        row(lbl, "control", argument_value(content.get("label") or "?")),
    ]
    fields = content.get("fields")
    for pair in fields if isinstance(fields, list) else []:
        if isinstance(pair, list | tuple) and len(pair) == 2:
            lines.append(Row(_plain_words(pair[0]) or "?", argument_value(pair[1])))
    reasons = content.get("reasons")
    carried = reasons if isinstance(reasons, list | tuple) else ()
    lines.extend(note(lbl[f"commits_{stake}"]) for stake in get_args(Stake) if stake in carried)
    return lines


def render_browser_takeover(
    content: dict[str, Any], lbl: dict[str, str], format_dt: FormatDt
) -> list[PreviewLine]:
    """Render a page handed to the person (ADR-403): the site, why, and what stays private.

    The site comes from the page: it is drawn as data, and the page's address never is. Why
    the person must act is LIA's own wording, by the request's reason (a reason the labels do
    not know is drawn as unknown, never as the raw value); the note says who acts.
    """
    why = lbl.get(f"takeover_{content.get('reason')}", "?")
    return [
        row(lbl, "site", argument_value(content.get("site") or "?")),
        Row(lbl["takeover_reason"], why),
        note(lbl["takeover_note"]),
    ]


def render_browser_sign_in(
    content: dict[str, Any], lbl: dict[str, str], format_dt: FormatDt
) -> list[PreviewLine]:
    """Render a sign-in with a kept login (ADR-419): the site, the identifier, who types.

    The site and the identifier are drawn as data; no secret is in the draft to draw. The
    note says that LIA types the password the person kept — and the code its authenticator
    key gives, when the card announces one (A3) — and that no model sees them.
    """
    with_code = content.get("authenticator") is True
    return [
        row(lbl, "site", argument_value(content.get("site") or "?")),
        row(lbl, "identifier", argument_value(content.get("identifier") or "?")),
        note(lbl["sign_in_note_with_code" if with_code else "sign_in_note"]),
    ]


__all__ = ["render_browser_commitment", "render_browser_sign_in", "render_browser_takeover"]
