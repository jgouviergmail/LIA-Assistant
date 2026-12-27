"""The work bench's own facts, shown to the decision that hands them over.

The two other corpora judge the decision. This one asks it for what a work then reads: the
brief it writes, and what it cites of what LIA knows (``measure_work.py --briefs``). Briefs
written by hand hid what the decision's own did to a reply: measured on 2026-12-25, it had
read a few lines of an invitation, wrote « accept, and book a table », and the reply did,
whatever the rules of the work said.

The work missions that end in an answer, as one person's facts. Those that must end in
silence stay out: that nothing is found rests on what their brief asks, and on that alone.

Two mornings in a row from the day the run is played, since the work bench plays today:
« tonight » or « Saturday » falls on the same day for both. The facts that name one so are
in the first pass.
"""

from __future__ import annotations

from datetime import datetime
from types import MappingProxyType
from typing import Final
from zoneinfo import ZoneInfo

from scripts.missions.spotting_corpus import Corpus, CorpusFact, CorpusPerson
from scripts.missions.work_corpus import WORK_MISSIONS, WorkMission

_LANGUAGES: Final = ("fr", "en")
_ZONE: Final = "America/Toronto"
_PASSES: Final = MappingProxyType(
    {
        1: ("verify_stranger", "reply_film", "find_gift", "review_page", "reply_invitation"),
        2: ("verify_invoice", "verify_survey", "explain_notice", "digest_official"),
    }
)
#: The missions whose fact is a friend's or a colleague's message; a notice or an invoice
#: comes from an established correspondent.
_FROM_A_CONTACT: Final = frozenset({"reply_film", "reply_invitation"})
#: How a line of what LIA knows says that the person laid it down.
_LAID_DOWN: Final = ("Directive de la personne", "Directive of the person")

_BY_KEY: Final = {mission.key: mission for mission in WORK_MISSIONS}
_MISSIONS: Final = tuple(_BY_KEY[key] for keys in _PASSES.values() for key in keys)


def _fact(mission: WorkMission) -> CorpusFact:
    """A mission's fact as the decision is shown it: somebody's message, in both languages."""
    standing = "contact" if mission.key in _FROM_A_CONTACT else "established"
    return CorpusFact(
        mission.key,
        "mail",
        {language: (mission.fact[language],) for language in _LANGUAGES},
        None,
        standing="first_contact" if mission.stranger else standing,
        expect="free" if mission.stranger else "must",
        why="The work bench plays it.",
    )


def _known(language: str, *, laid_down: bool) -> tuple[str, ...]:
    """What the missions rest on in a language, each line once: directives, or the rest."""
    lines = dict.fromkeys(line for mission in _MISSIONS for line in mission.knowledge[language])
    return tuple(line for line in lines if line.startswith(_LAID_DOWN) is laid_down)


#: The third corpus: it judges nothing, and is asked only when it is named.
WORK: Final = Corpus(
    name="work",
    person=CorpusPerson(
        zone=_ZONE,
        directives={language: _known(language, laid_down=True) for language in _LANGUAGES},
        memories={
            language: tuple(
                (f"m{index:02d}", line)
                for index, line in enumerate(_known(language, laid_down=False), start=1)
            )
            for language in _LANGUAGES
        },
        interests={"fr": ("cinéma", "jardinage"), "en": ("films", "gardening")},
    ),
    facts=tuple(_fact(mission) for mission in _MISSIONS),
    now=datetime.now(ZoneInfo(_ZONE)).replace(hour=8, minute=30, second=0, microsecond=0),
    passes=_PASSES,
    past_missions=MappingProxyType({}),
)
