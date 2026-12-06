"""Find a quotation in the text it cites, and give it back as the text spells it.

ONE implementation for every act that quotes its sources: a News answer and its fact-check
(their articles, their pages), Media's « Why watch it » (the pages it read).

A model asked to quote a passage copies its words and often retypes its typography: a
straight apostrophe for a typographic one, an ordinary space for the non-breaking space a
French sentence puts before a colon, one space for a line break. Such a quotation is the
passage's own words. Refusing it discards an answer for a character nobody reads; accepting
it as typed would show words the source does not spell that way.

The quotation is therefore located under a fold of those variants alone, and what is kept is
the SOURCE's span, character for character. Nothing else is folded: a different word, a
different figure, a missing accent or another letter case is not the passage.
"""

from src.core.constants import QUOTE_FOLDS

_WHITESPACE = frozenset(" \t\n\r\f\v")


def _fold(text: str) -> tuple[str, list[int], list[int]]:
    """Fold typographic variants and runs of spaces, remembering where each character stood.

    Args:
        text: The words to fold.

    Returns:
        The folded words, then for each folded character the index where it starts in
        ``text`` and the index just after it: a run of spaces is one folded space spanning
        the whole run.
    """
    folded: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    for index, character in enumerate(text):
        simple = QUOTE_FOLDS.get(character, character)
        if simple in _WHITESPACE:
            if folded and folded[-1] == " ":
                ends[-1] = index + 1
                continue
            simple = " "
        folded.append(simple)
        starts.append(index)
        ends.append(index + 1)
    return "".join(folded), starts, ends


def locate_quote(text: str, quote: str) -> str | None:
    """The passage of ``text`` that ``quote`` cites, as ``text`` spells it.

    Args:
        text: The source block's exact words.
        quote: What an answer quotes from it.

    Returns:
        The source's own span: ``quote`` itself when it is found verbatim, the matching
        passage when it differs only by the folded typography; None when the block does not
        hold these words.
    """
    if not quote.strip():
        return None
    if quote in text:
        return quote
    wanted, _, _ = _fold(quote)
    wanted = wanted.strip()
    if not wanted:
        return None
    folded, starts, ends = _fold(text)
    found = folded.find(wanted)
    if found < 0:
        return None
    return text[starts[found] : ends[found + len(wanted) - 1]]
