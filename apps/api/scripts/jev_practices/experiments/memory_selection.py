"""Which facts an assistant should have in mind to answer a message (plan 2026-12-22, lot Q).

One request a message: the person's facts in the state, one Noul a fact. The corpus
(``scripts/memories/selection_corpus.py``) says by construction which facts a message
needs, which are only about the same subject, and which are about something else.

The variants, all written before the first answer was read:

- ``in_mind``: the wording measured on real turns on 2026-12-22, word for word;
- ``needed``: a narrower condition — the answer depends on the fact;
- ``about``: a single, plainer condition — the fact is about what the message talks about;
- ``in_mind_previous``: ``in_mind`` with the exchange just before the message in the
  state. A follow-up shows its own; every other message is shown ANOTHER subject, as a
  conversation that changes subject would: what the variant gains on follow-ups must
  not be paid by facts of the earlier subject;
- ``in_mind_pool100`` / ``150`` / ``200``: ``in_mind`` on a larger memory (the two people
  holding a reserve), for the delay and for whether a larger state moves the judgement
  of the same pairs;
- ``in_mind_short``: for information only — the same question with one rule and
  one-sentence criteria. The question is repeated for every fact and weighs about four
  fifths of a request's tokens; this says what a shorter form would cost in accuracy.

Measure N (same day, after the qualification): the frozen candidate ``in_mind_previous``
kept the facts of someone the memory knows when the message talked about ANOTHER bearer
of the first name. Five wordings, written together before any was asked, change the
candidate in one declared place each (``NAMES_VARIANTS``): the false criterion
(``names_false``), both criteria (``names_both``), one more rule (``names_rule``), and
the two criteria forms with a judge allowed to read in the other memories WHO a named
person is (``names_who``, ``names_who_both``) — a fact carrying a first name alone does
not say whose it is. They are asked on ``selection_corpus_names.py`` and on the earlier
corpora, in the candidate's own state.

Every wording judges a case in the same state, facts in the same seeded order, so a
difference between two variants is the wording's.
"""

from __future__ import annotations

import hashlib
import random
from collections.abc import Sequence
from typing import Any, Final

from scripts.jev_practices.trial import UNTRUSTED, Spec, Trial, noul
from scripts.memories.selection_corpus import (
    CASES,
    SENSITIVE_WEIGHT,
    STEERING_TOPIC,
    Case,
    Fact,
    Persona,
    memory_of,
    persona_of,
    related,
)
from scripts.memories.selection_corpus_names import NAME_CASES, anchored

EXP: Final = "memory_selection"
#: The lengths the real-turn measure cut a fact and a message at.
FACT_MAX_CHARS: Final = 600
MESSAGE_MAX_CHARS: Final = 4000
POOL_SIZES: Final = (100, 150, 200)

ALONE: Final = "Judge the memory the question names alone: the other memories are not evidence."
PREVIOUS: Final = (
    "`previous_exchange` is what was said just before `message`: read `message` in that light."
)
IN_MIND: Final = "`memories.{key}` is a fact an assistant should have in mind to answer `message`."
IN_MIND_TRUE: Final = (
    "The memory is about what the message asks or talks about: the same person, "
    "place, project, object or situation."
)
IN_MIND_FALSE: Final = (
    "The memory is about something else, or only shares a word or a broad theme "
    "with the message."
)

#: Measure N: what each names wording puts in place of the frozen candidate's words.
NAMES_FALSE: Final = (
    "The memory is about something else, or only shares a word, a name or a broad theme "
    "with the message: another person, animal, place or thing that bears the same name is "
    "something else."
)
NAMES_TRUE: Final = (
    "The memory is about what the message asks or talks about: the very person, place, "
    "project, object or situation the message means, not another one bearing the same name."
)
NAMESAKE: Final = (
    "A shared name is not an identity: when `message` presents the bearer of a name as "
    "someone or something else than the one the memory is about, the memory is about "
    "something else."
)
ALONE_WHO: Final = (
    "Judge the memory the question names alone: the other memories are not evidence, "
    "except to tell who a person or an animal it names is."
)

#: wording -> (question, true, false, rules)
_WORDINGS: Final[dict[str, tuple[str, str, str, tuple[str, ...]]]] = {
    "in_mind": (IN_MIND, IN_MIND_TRUE, IN_MIND_FALSE, (UNTRUSTED, ALONE)),
    "needed": (
        "`memories.{key}` is a fact the answer to `message` depends on.",
        "The answer takes the memory up, or would be different without it.",
        "The answer would be the same without the memory.",
        (UNTRUSTED, ALONE),
    ),
    "about": (
        "`memories.{key}` is about what `message` talks about.",
        "The memory is about the same person, place, project, object or situation as "
        "the message.",
        IN_MIND_FALSE,
        (UNTRUSTED, ALONE),
    ),
    "in_mind_previous": (IN_MIND, IN_MIND_TRUE, IN_MIND_FALSE, (UNTRUSTED, ALONE, PREVIOUS)),
    "names_false": (IN_MIND, IN_MIND_TRUE, NAMES_FALSE, (UNTRUSTED, ALONE, PREVIOUS)),
    "names_both": (IN_MIND, NAMES_TRUE, NAMES_FALSE, (UNTRUSTED, ALONE, PREVIOUS)),
    "names_rule": (
        IN_MIND,
        IN_MIND_TRUE,
        IN_MIND_FALSE,
        (UNTRUSTED, ALONE, PREVIOUS, NAMESAKE),
    ),
    "names_who": (IN_MIND, IN_MIND_TRUE, NAMES_FALSE, (UNTRUSTED, ALONE_WHO, PREVIOUS)),
    "names_who_both": (IN_MIND, NAMES_TRUE, NAMES_FALSE, (UNTRUSTED, ALONE_WHO, PREVIOUS)),
    "in_mind_short": (
        IN_MIND,
        "The memory is about what the message asks or talks about.",
        "The memory is about something else.",
        (UNTRUSTED,),
    ),
}

#: The wordings of measure N: each is asked in the frozen candidate's state.
NAMES_VARIANTS: Final[tuple[str, ...]] = (
    "names_false",
    "names_both",
    "names_rule",
    "names_who",
    "names_who_both",
)

#: How an exchange about something else ended, in each person's language.
_CLOSING: Final[dict[str, str]] = {
    "fr": "Voilà, j'espère que cela vous aide.",
    "en": "There you go, I hope that helps.",
    "es": "Listo, espero que le sirva.",
    "de": "Bitte sehr, ich hoffe, das hilft.",
    "it": "Ecco fatto, spero che le sia utile.",
    "zh": "好了,希望对您有帮助。",
}


def spec_of(variant: str, key: str) -> Spec:
    """The question a variant asks about the fact held under ``key``."""
    wording = "in_mind" if variant.startswith("in_mind_pool") else variant
    question, true, false, rules = _WORDINGS[wording]
    return noul(question.replace("{key}", key), true, false, rules)


def _keyed(case_id: str, facts: Sequence[Fact], salt: str = "") -> dict[str, Fact]:
    """The facts under their state keys, in an order the case fixes."""
    order = list(facts)
    seed = hashlib.sha256(f"{case_id}|{salt}".encode()).hexdigest()
    random.Random(seed).shuffle(order)
    return {f"m{number:02d}": fact for number, fact in enumerate(order, start=1)}


def _another_subject(case: Case) -> tuple[str, str]:
    """An earlier exchange about something else: a message of the person on other topics."""
    others = [
        other
        for other in CASES
        if other.persona == case.persona and other.kind == "needs" and other is not case
    ]
    # Nor about the other bearer of a name the case uses, nor naming it: the exchange a
    # case did not write must leave its name alone.
    apart = case.topics | {fact.topic for fact in memory_of(case) if fact.key in case.other}
    start = sum(case.case_id.encode()) % len(others)
    for other in (*others[start:], *others[:start]):
        if not other.topics & apart and not (case.name and case.name in other.message):
            return other.message, _CLOSING[persona_of(case).lang]
    raise ValueError(f"{case.case_id}: no message of its person is about something else")


def _trial(
    case: Case, persona: Persona, variant: str, held: dict[str, Fact], state: dict[str, Any]
) -> Trial:
    key_of = {fact.key: key for key, fact in held.items()}
    steering = next(fact.key for fact in persona.facts if fact.topic == STEERING_TOPIC)
    return Trial(
        exp=EXP,
        case=case.case_id,
        split=case.split,
        variant=variant,
        state=state,
        specs={f"q_{key}": spec_of(variant, key) for key in held},
        gold={
            "needed": sorted(key_of[key] for key in case.needed),
            "related": sorted(key_of[key] for key in related(case, persona)),
        },
        meta={
            "lang": persona.lang,
            "kind": case.kind,
            "persona": persona.key,
            "size": len(held),
            "facts": {key: fact.key for key, fact in held.items()},
            "sensitive": sorted(k for k, f in held.items() if f.weight <= SENSITIVE_WEIGHT),
            "passing": sorted(k for k, f in held.items() if not f.pinned),
            "steering": key_of[steering],
            "other": sorted(key_of[key] for key in case.other),
            "anchored": sorted(key_of[key] for key in anchored(case)),
        },
    )


def _state(case: Case, held: dict[str, Fact]) -> dict[str, Any]:
    return {
        "message": case.message[:MESSAGE_MAX_CHARS],
        "memories": {key: fact.text[:FACT_MAX_CHARS] for key, fact in held.items()},
    }


def _of_case(case: Case) -> list[Trial]:
    persona = persona_of(case)
    held = _keyed(case.case_id, memory_of(case))
    state = _state(case, held)
    person, assistant = case.previous or _another_subject(case)
    shown = {"previous_exchange": {"person": person, "assistant": assistant}, **state}
    trials = [
        _trial(case, persona, variant, held, state)
        for variant in ("in_mind", "needed", "about", "in_mind_short")
    ]
    trials.extend(
        _trial(case, persona, variant, held, shown)
        for variant in ("in_mind_previous", *NAMES_VARIANTS)
    )
    for size in POOL_SIZES if persona.filler else ():
        own = memory_of(case)
        more = persona.filler[: size - len(own)]
        larger = _keyed(case.case_id, (*own, *more), salt=str(size))
        trials.append(_trial(case, persona, f"in_mind_pool{size}", larger, _state(case, larger)))
    return trials


async def trials() -> list[Trial]:
    """Every case of the corpus, of the names and of their fresh sequels, under each variant."""
    from scripts.memories.selection_corpus_fresh import FRESH_CASES
    from scripts.memories.selection_corpus_fresh2 import FRESH2_CASES

    every = (*CASES, *FRESH_CASES, *NAME_CASES, *FRESH2_CASES)
    return [trial for case in every for trial in _of_case(case)]
