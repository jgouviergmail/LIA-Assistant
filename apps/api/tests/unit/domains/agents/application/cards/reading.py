"""How the family tests read a card: through the chat's own door, as a person would.

A test builds or picks a real draft (``drafts.py``) and reads the card the chat
draws (``build_card_spec``): what heads it, the facts it lists, what it warns
of. The foot (how long the approval holds) is checked once here, so a family
test states the card's content alone.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from src.core.i18n_drafts import DRAFT_PREVIEW_LABELS
from src.domains.agents.display.icons import Icons
from src.domains.agents.drafts.card_html import to_html_card
from src.domains.agents.drafts.card_spec import Block, CardSpec, Note, PreviewLine, Row
from src.domains.agents.drafts.models import Draft, DraftType
from src.domains.agents.drafts.preview_renderer import build_card_spec
from tests.unit.domains.agents.application.cards.drafts import READER_ZONE

#: Every language a card is drawn in.
LANGUAGES = tuple(DRAFT_PREVIEW_LABELS)
#: The one sentence of a card that cannot be read.
UNAVAILABLE = DRAFT_PREVIEW_LABELS["fr"]["application_unavailable"]
#: The marks a change and a removal put before a family's emoji (the classic cards' own).
CHANGED = "\N{MEMO}"
REMOVED = "\N{WASTEBASKET}\N{VARIATION SELECTOR-16}"
#: A key of the card vocabulary or of the former labels left unresolved, or a
#: structure dumped — never a name that happens to hold « card. » (« my-card.zip »).
_NOT_WORDS = re.compile(
    r"\{|\bcard\.(?:label|note|word|choice|title|validity|summary|cancel)\b|\bapplication_[a-z_]+\b"
)


def card(content: dict[str, object], language: str = "fr") -> CardSpec:
    """The card the chat draws for one draft, read from :data:`READER_ZONE`."""
    draft = Draft(type=DraftType.APPLICATION_ACTION, content=content)
    return build_card_spec(draft, language, READER_ZONE)


def head(spec: CardSpec) -> tuple[str, str, str]:
    """What heads a card: its title, its emoji, its icon."""
    return spec.title, spec.emoji, spec.icon or ""


def _body(spec: CardSpec) -> list[PreviewLine]:
    """What the card says, less its foot: how long the approval holds."""
    foot = spec.lines[-1]
    assert isinstance(foot, Note) and foot.icon == Icons.TIMER, "a card ends on its validity"
    return list(spec.lines[:-1])


def facts(spec: CardSpec) -> list[tuple[str, str]]:
    """The facts a card lists: each row or block as ``(label, words)``."""
    return [
        (line.label, str(line.value) if isinstance(line, Row) else line.text)
        for line in _body(spec)
        if isinstance(line, Row | Block)
    ]


def warned(spec: CardSpec) -> list[str]:
    """What the approval warns of: the sentences under the facts."""
    return [line.text for line in _body(spec) if isinstance(line, Note)]


def unavailable(spec: CardSpec) -> bool:
    """Whether the card says it cannot be read, and nothing else."""
    return spec.lines == (Note(UNAVAILABLE),)


def html(spec: CardSpec) -> str:
    """The card as the chat receives it."""
    return to_html_card(spec)


def said(lines: Iterable[PreviewLine]) -> str:
    """Everything a card's lines say, as one text: their labels, their words, their sentences."""
    return " | ".join(
        " ".join(
            str(part)
            for part in (
                getattr(line, "label", ""),
                getattr(line, "value", ""),
                getattr(line, "text", ""),
            )
            if part
        )
        for line in lines
    )


def speaks_its_language(spec: CardSpec) -> bool:
    """Whether a card holds words alone: no structure dumped, no key left unresolved."""
    return bool(spec.title) and not _NOT_WORDS.search(said(spec.lines))
