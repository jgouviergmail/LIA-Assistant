"""The writing-style cards the assistant prepares, in the six languages (ADR-383).

A learning card says what is read and what it costs, a forgetting card what is removed
and what is not; both say nothing happens before the person confirms.
"""

from typing import NamedTuple


class WritingStyleActionCopy(NamedTuple):
    """The words of the two writing-style cards."""

    learn_note: str
    forget_note: str
    mails_to_read: str
    nothing_learned: str
    replaces: str
    learned_on: str
    mails_read: str
