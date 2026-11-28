"""Publish a checked language answer into its session, with what a debrief teaches.

Runs in the publishing transaction, under the training authority its caller holds. What a
call answered is checked first (``language_checks``): an unsupported part is dropped or
downgraded, never rescued with another call. A debrief also keeps its vocabulary in the
notebook, records each reviewed entry's use in context and files the session summary; an
exercise set reschedules the entries its items practise once all of them are graded. The
learning fence is taken after the training one, the only order any path takes both in.
Nothing here calls a model.
"""

from collections import Counter
from collections.abc import Iterable
from datetime import datetime
from typing import Final
from uuid import UUID, uuid4, uuid5

from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.language_learning import fsrs
from src.domains.language_learning.answers import RATING_OF
from src.domains.language_learning.metrics import record_session
from src.domains.language_learning.notebook import NotebookService
from src.domains.language_learning.notebook_schemas import HarvestItem, ReviewMode
from src.domains.language_learning.repository import lock_learner
from src.domains.training.evidence import Evidence
from src.domains.training.execution_models import TrainingExecution
from src.domains.training.language_checks import (
    check_card,
    check_debrief,
    check_drill,
    check_grading,
    check_partner,
)
from src.domains.training.language_outputs import (
    DrillGrading,
    DrillSet,
    LanguageDebrief,
    LanguageHelp,
    PartnerReply,
    SituationCard,
)
from src.domains.training.language_quarter import (
    LanguageAnswer,
    eligible_dialogue,
    last_learner_turn,
    profile_of,
)
from src.domains.training.language_schemas import (
    DebriefRecord,
    DrillAnswer,
    HelpRecord,
    ImmersionProfile,
    InlineNote,
)
from src.domains.training.models import TrainingAttempt
from src.domains.training.schemas import AttemptContent

#: What a learner's use of a reviewed entry earns in its memory.
_REUSE_RATING: Final = {"correct": fsrs.GOOD, "attempted": fsrs.HARD}
#: What a coach's verdict on a translation earns the entry it practises.
_VERDICT_RATING: Final = {"correct": fsrs.GOOD, "partial": fsrs.HARD, "incorrect": fsrs.AGAIN}


def practice_command(attempt: UUID, mode: ReviewMode, entry: UUID) -> UUID:
    """The one identity of an entry's use in a session: a second debrief reviews it no more."""
    return uuid5(attempt, f"{mode}:{entry}")


def _item_rating(answer: DrillAnswer) -> int | None:
    """What an answered item earns its entry; None while a translation waits for the coach."""
    if answer.grade != "pending":
        return RATING_OF[answer.grade]
    return _VERDICT_RATING[answer.verdict] if answer.verdict is not None else None


def drill_ratings(drill: DrillSet, answers: Iterable[DrillAnswer]) -> dict[UUID, int]:
    """One rating per linked entry, the worst of its items, once all of them are graded."""
    ratings: dict[UUID, list[int | None]] = {}
    for answer in answers:
        entry = drill.items[answer.index].entry_id if answer.index < len(drill.items) else None
        if entry is not None:
            ratings.setdefault(entry, []).append(_item_rating(answer))
    return {
        entry: min(rating for rating in given if rating is not None)
        for entry, given in ratings.items()
        if None not in given
    }


async def practise_entries(
    db: AsyncSession,
    owner: UUID,
    attempt: UUID,
    ratings: dict[UUID, int],
    now: datetime,
    *,
    mode: ReviewMode,
) -> None:
    """Record each entry's use in the session as a review, once per session and entry."""
    if not ratings:
        return
    await lock_learner(db, owner)
    notebook = NotebookService(db)
    for entry, rating in ratings.items():
        await notebook.record_practice(
            owner, entry, rating, practice_command(attempt, mode, entry), now, mode=mode
        )


def _prepared(content: AttemptContent, profile: ImmersionProfile, answer: LanguageAnswer) -> bool:
    """The card of a conversation, or the items of an exercise set; another answer misfits."""
    if profile.activity == "drill" and isinstance(answer, DrillSet):
        content.drill = check_drill(answer, profile)
        return True
    if profile.activity != "drill" and isinstance(answer, SituationCard):
        content.card = check_card(answer)
        return True
    return False


def _partner(
    content: AttemptContent,
    profile: ImmersionProfile,
    answer: PartnerReply,
    now: datetime,
    omitted: int,
) -> None:
    """The partner's turn joins the dialogue; its note, if it holds, stays beside it.

    The turn keeps how many of the earliest turns it was written without (``omitted``).
    """
    last = last_learner_turn(content.evidence)
    reply = check_partner(answer, profile, last)
    content.evidence = [
        *content.evidence,
        Evidence(
            id=uuid4(),
            sequence=len(content.evidence) + 1,
            speaker="actor",
            provenance="generated",
            text=reply.text,
            created_at=now,
            omitted_turns=omitted,
        ),
    ]
    if reply.note is not None and last is not None:
        content.inline_notes = [
            *content.inline_notes,
            InlineNote(evidence_id=last.id, **reply.note.model_dump()),
        ]


def _helped(content: AttemptContent, execution: UUID, answer: LanguageHelp) -> bool:
    """The coach's answer to the help asked for; without a request there is nothing to answer."""
    request = content.help_request
    if request is None:
        return False
    content.help = [
        *content.help,
        HelpRecord(
            execution_id=execution,
            kind=request.kind,
            question=request.question,
            answer=answer.answer,
            examples=answer.examples,
        ),
    ]
    content.help_request = None
    return True


async def _debriefed(
    db: AsyncSession,
    execution: TrainingExecution,
    row: TrainingAttempt,
    content: AttemptContent,
    answer: LanguageDebrief,
    now: datetime,
    omitted: int,
) -> None:
    """Keep the debrief, its vocabulary, the reviewed entries' uses and the session summary.

    The coach read the latest turns, its ``omitted`` earliest left out: the debrief is checked
    against those, and its record keeps exactly them.
    """
    profile = profile_of(content)
    dialogue = eligible_dialogue(content.evidence)[omitted:]
    debrief = check_debrief(answer, profile, content.card, dialogue)
    await lock_learner(db, row.user_id)
    harvest = await NotebookService(db).harvest(
        row.user_id,
        profile.language,
        [HarvestItem.model_validate(item.model_dump()) for item in debrief.vocabulary],
        origin="debrief",
        source_attempt_id=row.id,
        now=now,
    )
    await practise_entries(
        db,
        row.user_id,
        row.id,
        {
            item.entry_id: _REUSE_RATING[item.verdict]
            for item in debrief.reuse
            if item.verdict != "not_used"
        },
        now,
        mode="context",
    )
    content.debriefs = [
        *content.debriefs,
        DebriefRecord(
            execution_id=execution.id,
            created_at=now,
            evidence_ids=[piece.id for piece in dialogue],
            evidence_revision=row.revision,
            debrief=debrief,
            added_entry_ids=harvest.added,
            existing_entry_ids=harvest.existing,
            skipped_entries=harvest.skipped,
            omitted_turns=omitted,
        ),
    ]
    await record_session(
        db,
        owner=row.user_id,
        attempt=row.id,
        language=profile.language,
        level=profile.level,
        activity=profile.activity,
        situation=profile.situation,
        modality=row.modality,
        objectives=(
            sum(1 for item in debrief.objectives if item.verdict == "met"),
            len(debrief.objectives),
        ),
        corrections=Counter(item.category for item in debrief.corrections),
        entries_added=sum(len(record.added_entry_ids) for record in content.debriefs),
        challenge=debrief.challenge,
        now=now,
    )


async def _graded(
    db: AsyncSession,
    row: TrainingAttempt,
    content: AttemptContent,
    answer: DrillGrading,
    now: datetime,
) -> bool:
    """Apply the coach's verdicts to the waiting translations, then review their entries."""
    if content.drill is None:
        return False
    content.drill_answers = check_grading(answer, content.drill_answers)
    await practise_entries(
        db,
        row.user_id,
        row.id,
        drill_ratings(content.drill, content.drill_answers),
        now,
        mode="drill",
    )
    return True


async def publish_answer(
    db: AsyncSession,
    execution: TrainingExecution,
    row: TrainingAttempt,
    content: AttemptContent,
    answer: LanguageAnswer,
    now: datetime,
    *,
    omitted: int = 0,
) -> bool:
    """Apply the answer the execution's purpose expects to the session's content.

    ``omitted`` is how many of the earliest turns the call was sent without (its window).

    Returns:
        False when the answer no longer fits the session (another kind of answer, a help
        nobody asked for); the caller then publishes nothing.

    Raises:
        InvocationRefused: The answer kept nothing usable after its checks.
    """
    profile = profile_of(content)
    purpose = execution.purpose
    if purpose == "prepare":
        return _prepared(content, profile, answer)
    if purpose == "actor" and isinstance(answer, PartnerReply):
        _partner(content, profile, answer, now, omitted)
        return True
    if purpose == "help" and isinstance(answer, LanguageHelp):
        return _helped(content, execution.id, answer)
    if purpose == "feedback" and isinstance(answer, LanguageDebrief):
        await _debriefed(db, execution, row, content, answer, now, omitted)
        return True
    if purpose == "feedback" and isinstance(answer, DrillGrading):
        return await _graded(db, row, content, answer, now)
    return False
