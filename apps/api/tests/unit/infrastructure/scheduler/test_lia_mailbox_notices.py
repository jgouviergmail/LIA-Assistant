"""What the sender of an e-mail is told when its files are refused: every refusal is said.

The notice's key is derived from the refusal, so a refusal added to the channels' own
vocabulary must come with its sentence — a notice nobody wrote would fail when it is told,
and the person would learn nothing.
"""

from __future__ import annotations

from string import Formatter

import pytest

from src.core.i18n_lia_mailbox import LIA_MAILBOX_SENTENCES
from src.domains.channels.channel_files import FileRefusal
from src.infrastructure.scheduler.lia_mailbox_answers import FILES_REFUSED_NOTICE

pytestmark = pytest.mark.unit


def test_every_way_files_are_refused_has_a_notice() -> None:
    assert set(FILES_REFUSED_NOTICE) == set(FileRefusal)


@pytest.mark.parametrize("refusal", list(FileRefusal))
def test_a_refusal_s_notice_is_a_sentence_that_was_written(refusal: FileRefusal) -> None:
    sentence = LIA_MAILBOX_SENTENCES[FILES_REFUSED_NOTICE[refusal]]["en"]

    # The one value a notice may name is the limit of files, which only « too many » states.
    named = {name for _, name, _, _ in Formatter().parse(sentence) if name}
    assert named == ({"limit"} if refusal is FileRefusal.TOO_MANY else set())
