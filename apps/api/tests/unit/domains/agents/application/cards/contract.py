"""The contract every declared card keeps, on whatever real envelope it is read from (ADR-410).

A declared card replaced a card that dumped its envelope. What made the dump
unacceptable is what a declared card may never do again, and what made it safe
is what a declared card must still guarantee:

- it accounts for every change (``CardReading.unaccounted`` is empty);
- it says nothing a person cannot read — no JSON fragment, no identifier (a
  value that is one file name is a name, whatever it carries).
"""

from __future__ import annotations

import re

from src.domains.agents.application.cards.model import CardReading
from src.domains.agents.drafts.card_spec import Block, Note, Row

_IDENTIFIER = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
_JSON_FRAGMENT = re.compile(r'[{\[]\s*"|"\s*:\s*["{\[\d]')
#: A whole value that is one file name: what a file is called is what is sent,
#: even when its stored name carries an id (``generated_<uuid>.png``).
_FILE_NAME = re.compile(r"[^\s/\\]+\.[A-Za-z0-9]{1,8}")


def _text(line: Row | Note | Block) -> str:
    if isinstance(line, Row):
        return str(line.value)
    return line.text


def card_contract_breaches(reading: CardReading) -> list[str]:
    """Everything one reading does that a declared card may not.

    Args:
        reading: What the engine read from one real envelope.

    Returns:
        One sentence per breach, empty when the card keeps its contract.
    """
    breaches = [f"a change nobody declared: {path}" for path in reading.unaccounted]
    for line in reading.lines:
        text = _text(line)
        if _IDENTIFIER.search(text) and not _FILE_NAME.fullmatch(text):
            breaches.append(f"an identifier shown to the person: {text[:80]}")
        if _JSON_FRAGMENT.search(text):
            breaches.append(f"a JSON fragment shown to the person: {text[:80]}")
    return breaches
