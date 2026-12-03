"""Text windows may split paragraphs, never a numeric value or a combining sequence."""

import re
import unicodedata

NUMBERS = re.compile(r"[+\-−]?\d+(?:[.,:/\-]\d+)*", re.UNICODE)


def complete_boundary(text: str, ceiling: int) -> int:
    """Return a reversible bounded source cut, preferring words and keeping numbers whole."""
    ceiling = min(ceiling, len(text))
    if ceiling == len(text):
        return ceiling
    for index in range(ceiling, max(0, ceiling // 2), -1):
        if text[index - 1].isspace():
            ceiling = index
            break
    for number in NUMBERS.finditer(text, 0, ceiling + 1):
        if number.start() < ceiling < number.end():
            ceiling = number.start()
            break
    while ceiling and unicodedata.combining(text[ceiling]):
        ceiling -= 1
    return ceiling
