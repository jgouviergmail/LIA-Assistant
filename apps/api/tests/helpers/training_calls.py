"""What a written training call read: its private data, wherever the call's layout puts it.

A call repeated through a session carries its scene at the end of its system message and the
conversation in its human message; a call made once carries both in its human message
(``history_window``). A test asserts what the call read, not where it sat.
"""

import json
from collections.abc import Iterable
from typing import Any

from src.core.constants import EXTERNAL_CONTENT_CLOSE_TAG

#: How every private training payload opens.
WRAPPER = '<external_content source="private_training" type="fiction">'


def private_blocks(text: str) -> list[dict[str, Any]]:
    """Every private payload one message's text carries, in order.

    Args:
        text: A message's text.

    Returns:
        The decoded payloads.
    """
    blocks: list[dict[str, Any]] = []
    _, found, rest = text.partition(WRAPPER)
    while found:
        body, _, rest = rest.partition(EXTERNAL_CONTENT_CLOSE_TAG)
        # The opening tag's line ends, then the warning's line, then the JSON.
        blocks.append(json.loads(body.split("\n", 2)[2]))
        _, found, rest = rest.partition(WRAPPER)
    return blocks


def instructions(text: str) -> str:
    """A message's text with every private payload cut out: what the application wrote.

    Args:
        text: A message's text.

    Returns:
        The text around the payloads.
    """
    kept, found, rest = text.partition(WRAPPER)
    while found:
        _, _, rest = rest.partition(EXTERNAL_CONTENT_CLOSE_TAG)
        more, found, rest = rest.partition(WRAPPER)
        kept += more
    return kept


def read_by(texts: Iterable[str]) -> dict[str, Any]:
    """The private data a call read, its scene and its conversation merged.

    Args:
        texts: The texts of the call's messages, in order.

    Returns:
        Every key the call's payloads carry.
    """
    merged: dict[str, Any] = {}
    for text in texts:
        for block in private_blocks(text):
            merged.update(block)
    return merged
