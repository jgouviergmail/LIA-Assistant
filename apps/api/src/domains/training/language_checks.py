"""Local checks of what a language model answered: drop what is unsupported, never rescue.

A paid answer is never sent again. What can be checked here is checked: a quotation is the
learner's exact words, a claimed reuse quotes the term it claims, a note corrects the last
learner turn, an exercise item is answerable. What fails a check is removed or downgraded
(an unsupported « met » becomes « no evidence »); an answer with nothing usable left, or a
summary judging how the learner sounded, is refused.
"""

import re
from collections.abc import Callable, Sequence
from functools import cache
from typing import Protocol
from uuid import UUID

from src.core.constants import (
    LANGUAGE_CARD_VOCABULARY_MIN,
    LANGUAGE_DRILL_CHOICES_MIN,
    LANGUAGE_DRILL_ITEMS_MIN,
    LANGUAGE_DRILL_TRANSLATIONS_MAX,
)
from src.core.prompt_store import parse_prompt_sections
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.language_learning.answers import grade, holds_term, normalize
from src.domains.training.errors import InvocationRefused
from src.domains.training.evidence import Evidence
from src.domains.training.language_outputs import (
    DebriefObjective,
    DebriefReuse,
    DrillGrading,
    DrillItem,
    DrillSet,
    DrillVerdict,
    LanguageDebrief,
    PartnerReply,
    SituationCard,
)
from src.domains.training.language_schemas import DrillAnswer, ImmersionProfile


@cache
def _acoustic_patterns() -> tuple[re.Pattern[str], ...]:
    rows = parse_prompt_sections(load_prompt("language_acoustic_terms"), 2)
    return tuple(re.compile(pattern, re.IGNORECASE) for _, pattern in rows)


def acoustic_claim(text: str) -> bool:
    """Whether the text says how the learner SOUNDED, which no transcript can show."""
    return any(pattern.search(text) for pattern in _acoustic_patterns())


def _words(evidence: list[Evidence]) -> dict[UUID, str]:
    """The learner's quotable words, by segment."""
    return {piece.id: piece.text for piece in evidence if piece.can_quote}


def _quoted(words: dict[UUID, str], evidence_id: UUID | None, quote: str) -> bool:
    return evidence_id is not None and bool(quote) and quote in words.get(evidence_id, "")


class _Termed(Protocol):
    term: str


class _Quoting(Protocol):
    evidence_id: UUID
    quote: str


def _unique_terms[T: _Termed](items: Sequence[T]) -> list[T]:
    """One item per term, whatever its spelling, the first kept."""
    seen: set[str] = set()
    kept = []
    for item in items:
        key = normalize(item.term)
        if key and key not in seen:
            seen.add(key)
            kept.append(item)
    return kept


def _supported[T: _Quoting](
    items: Sequence[T], words: dict[UUID, str], said: Callable[[T], str]
) -> list[T]:
    """Items that quote the learner exactly and say nothing about how they sounded."""
    return [
        item
        for item in items
        if _quoted(words, item.evidence_id, item.quote) and not acoustic_claim(said(item))
    ]


def check_card(card: SituationCard) -> SituationCard:
    """One entry per term; a card left with fewer words than it may hold is refused."""
    vocabulary = _unique_terms(card.vocabulary)
    if len(vocabulary) < LANGUAGE_CARD_VOCABULARY_MIN:
        raise InvocationRefused("training_invalid_answer")
    return card.model_copy(update={"vocabulary": vocabulary})


def check_partner(
    reply: PartnerReply, profile: ImmersionProfile, last: Evidence | None
) -> PartnerReply:
    """A note survives only inline, quoting the learner's last turn exactly, and never about sound."""
    note = reply.note
    if note is not None and (
        profile.corrections != "inline"
        or last is None
        or not last.can_quote
        or note.quote not in last.text
        or acoustic_claim(note.explanation)
    ):
        note = None
    return reply.model_copy(update={"note": note})


def _objectives(
    answer: LanguageDebrief, count: int, words: dict[UUID, str]
) -> list[DebriefObjective]:
    """One entry per card objective; a positive verdict without its quote reads no_evidence.

    A comment about how the learner sounded is dropped, never the verdict its quote proves.
    """
    given: dict[int, DebriefObjective] = {}
    for item in answer.objectives:
        given.setdefault(item.index, item)
    result = []
    for index in range(count):
        verdict = given.get(index) or DebriefObjective(index=index, verdict="no_evidence")
        if verdict.verdict in {"met", "partial"} and not _quoted(
            words, verdict.evidence_id, verdict.quote
        ):
            verdict = DebriefObjective(index=index, verdict="no_evidence")
        if acoustic_claim(verdict.comment):
            verdict = verdict.model_copy(update={"comment": ""})
        result.append(verdict)
    return result


def _reuse(
    answer: LanguageDebrief, profile: ImmersionProfile, words: dict[UUID, str]
) -> list[DebriefReuse]:
    """One verdict per review target; a use counts only when the quote holds the term."""
    given: dict[UUID, DebriefReuse] = {}
    for item in answer.reuse:
        given.setdefault(item.entry_id, item)
    result = []
    for target in profile.review_targets:
        claim = given.get(target.entry_id)
        used = (
            claim is not None
            and claim.verdict != "not_used"
            and _quoted(words, claim.evidence_id, claim.quote)
            and holds_term(claim.quote, target.term, profile.language)
        )
        result.append(
            claim
            if used and claim is not None
            else DebriefReuse(entry_id=target.entry_id, verdict="not_used")
        )
    return result


def check_debrief(
    answer: LanguageDebrief,
    profile: ImmersionProfile,
    card: SituationCard | None,
    evidence: list[Evidence],
) -> LanguageDebrief:
    """Keep what the learner's words support; refuse a debrief about how they sounded.

    Raises:
        InvocationRefused: ``training_feedback_unsupported`` when the summary, or every
            next step, judges how the learner sounded.
    """
    next_steps = [step for step in answer.next_steps if not acoustic_claim(step)]
    if acoustic_claim(answer.summary) or not next_steps:
        raise InvocationRefused("training_feedback_unsupported")
    words = _words(evidence)
    focus = answer.grammar_focus
    return answer.model_copy(
        update={
            "objectives": _objectives(answer, len(card.objectives) if card else 0, words),
            "strengths": _supported(answer.strengths, words, lambda item: item.comment),
            "corrections": _supported(answer.corrections, words, lambda item: item.explanation),
            "upgrades": _supported(answer.upgrades, words, lambda item: item.why),
            "vocabulary": _unique_terms(answer.vocabulary),
            "reuse": _reuse(answer, profile, words),
            "next_steps": next_steps,
            "grammar_focus": None if focus and acoustic_claim(focus.explanation) else focus,
            "culture_note": "" if acoustic_claim(answer.culture_note) else answer.culture_note,
        }
    )


def _answerable(item: DrillItem) -> bool:
    if item.kind == "choice":
        return len(item.choices) >= LANGUAGE_DRILL_CHOICES_MIN and set(item.answers) <= set(
            item.choices
        )
    if item.kind == "cloze":
        return "___" in item.text
    if item.kind == "reorder":
        return " / " in item.text
    return True


def check_drill(drill: DrillSet, profile: ImmersionProfile) -> DrillSet:
    """Keep answerable items, the translations a set may hold, links to the session's entries.

    Raises:
        InvocationRefused: ``training_invalid_answer`` when fewer items remain than a set
            holds: a stored set is always one a reader can load.
    """
    allowed = {target.entry_id for target in profile.review_targets}
    items: list[DrillItem] = []
    translations = 0
    for item in drill.items:
        if not _answerable(item):
            continue
        if item.kind == "translate":
            if translations == LANGUAGE_DRILL_TRANSLATIONS_MAX:
                continue
            translations += 1
        items.append(
            item.model_copy(
                update={
                    "choices": item.choices if item.kind == "choice" else [],
                    "entry_id": item.entry_id if item.entry_id in allowed else None,
                }
            )
        )
    if len(items) < LANGUAGE_DRILL_ITEMS_MIN:
        raise InvocationRefused("training_invalid_answer")
    return drill.model_copy(update={"items": items})


def grade_drill(drill: DrillSet, given: dict[int, str], language: str) -> list[DrillAnswer]:
    """Grade every item locally; a translation waits for the coach, a blank one is wrong."""
    answers = []
    for index, item in enumerate(drill.items):
        text = given.get(index, "").strip()
        if item.kind == "translate" and text:
            answers.append(DrillAnswer(index=index, given=text, grade="pending"))
        else:
            answers.append(
                DrillAnswer(index=index, given=text, grade=grade(item.answers, text, language))
            )
    return answers


def check_grading(grading: DrillGrading, answers: list[DrillAnswer]) -> list[DrillAnswer]:
    """Apply the coach's verdicts to the translations that waited for them."""
    pending = {answer.index for answer in answers if answer.awaits_coach}
    verdicts: dict[int, DrillVerdict] = {}
    for item in grading.items:
        if item.index in pending and not acoustic_claim(item.explanation):
            verdicts.setdefault(item.index, item)
    if not verdicts:
        raise InvocationRefused("training_feedback_unsupported")
    return [
        (
            answer.model_copy(
                update={
                    "verdict": verdicts[answer.index].verdict,
                    "correction": verdicts[answer.index].correction,
                    "explanation": verdicts[answer.index].explanation,
                }
            )
            if answer.index in verdicts
            else answer
        )
        for answer in answers
    ]
