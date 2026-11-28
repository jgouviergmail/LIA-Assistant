"""What an SMS's confirmation card shows (spec 2026-11-18, § 5.8), beside the renderer.

Each recipient, by name and E.164 line — the line the SMS will really go to; how it leaves (an
e-mail from the person's own mailbox, which their iPhone turns into the SMS, sent from their
number); then the words, last, as a block. Nothing here says « sent »: LIA cannot know the SMS
left the phone.
"""

from __future__ import annotations

from typing import Any

from src.domains.agents.drafts.card_spec import PreviewLine
from src.domains.agents.drafts.preview_rows import FormatDt, block, note, row


def _recipient(item: object) -> str:
    """One recipient as the card names it: « Alice (+33612345678) », or the line alone."""
    if not isinstance(item, dict):
        return ""
    name, line = str(item.get("name") or ""), str(item.get("line") or "")
    return line if not name or name == line else f"{name} ({line})"


def render_sms(
    content: dict[str, Any], lbl: dict[str, str], format_dt: FormatDt
) -> list[PreviewLine]:
    """Render an SMS preview: recipients, how it leaves, then its words.

    Args:
        content: The ``SmsDraftInput`` content.
        lbl: The localized labels.
        format_dt: Unused: an SMS leaves on confirmation.

    Returns:
        The card's lines.
    """
    shown = ", ".join(filter(None, (_recipient(item) for item in content.get("recipients") or [])))
    lines: list[PreviewLine] = []
    if shown:
        lines.append(row(lbl, "to", shown))
    lines.append(note(lbl["sms_hand_off"]))
    body = content.get("body") or ""
    if body:
        # Last: the words are a block that ends the preview.
        lines.append(block(lbl, "body", body))
    return lines


__all__ = ["render_sms"]
