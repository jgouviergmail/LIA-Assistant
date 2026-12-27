"""Revision-bound journal updates and idempotent reaction accounting.

All writes lock the owner before the entry. Embedding work is prepared by
the service before this short critical section; no model is called here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from contextlib import suppress
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID, uuid4

from sqlalchemy import func, select, tuple_, update
from sqlalchemy.dialects.postgresql import insert

from src.core.exceptions import ResourceConflictError
from src.domains.journals.constants import JOURNAL_HIGH_CONFIDENCE_EVIDENCE_MIN
from src.domains.journals.evidence_models import JournalEvidenceEvent
from src.domains.journals.lifecycle import lock_journal_owner, mark_journal_changed
from src.domains.journals.models import JournalEntry, JournalTheme
from src.domains.shared.provenance_capture import conversation_id_of, record_outcome
from src.infrastructure.database.models import Base
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.observability.metrics_journals import (
    journal_confidence_clamped_total,
    journal_consolidation_promotions_total,
    journal_evidence_total,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.sql.elements import ColumnElement

logger = get_logger(__name__)
RESPONSE_EVENT_PREFIX = "response:"
#: The levels whose « high » rests on certified evidence: a pattern (L2) or a facet (L3)
#: rests on the convergence of its supports, never on a reaction counter.
_EVIDENCE_BOUND_LEVELS = ("L0", "L1")


def clamp_confidence(
    confidence: str,
    level: str,
    evidence_count: int,
    source: str,
    contradiction_count: int = 0,
) -> str:
    """The evidence count must be independently stored current-rule events."""
    effective = effective_confidence(confidence, level, evidence_count, contradiction_count)
    if effective == "medium" and confidence == "high":
        with suppress(Exception):
            journal_confidence_clamped_total.labels(source=source).inc()
        logger.info("journal_confidence_clamped", level=level, source=source)
    return effective


def effective_confidence(
    confidence: str, level: str, evidence_count: int, contradiction_count: int = 0
) -> str:
    """Pure source policy shared by observation/approval and recorded writes."""
    if contradiction_count > 0:
        return "low"
    if (
        confidence == "high"
        and level in _EVIDENCE_BOUND_LEVELS
        and evidence_count < JOURNAL_HIGH_CONFIDENCE_EVIDENCE_MIN
    ):
        return "medium"
    return confidence


def evidence_carries_high(level: str, certified_evidence: int, contradiction_count: int) -> bool:
    """Whether a rule's certified evidence carries it to « high » on its own.

    The bar is the clamp's own, read the other way: an observation or a directive whose
    current words hold the certified confirmations « high » asks for, and no
    contradiction. A pattern or a facet is not bound to a reaction counter either way.

    Args:
        level: The rule's level.
        certified_evidence: The certified confirmations of its current words.
        contradiction_count: Its contradictions.

    Returns:
        True when the evidence alone carries « high ».
    """
    return (
        level in _EVIDENCE_BOUND_LEVELS
        and contradiction_count == 0
        and certified_evidence >= JOURNAL_HIGH_CONFIDENCE_EVIDENCE_MIN
    )


def carried_confidence(
    asked: str | None,
    held: str,
    level: str,
    evidence_outcome: str | None,
    certified_evidence: int,
    contradiction_count: int,
) -> str:
    """The confidence an update asks for: the caller's, else what its evidence carries.

    An update that states a confirmation and names no confidence takes the confidence
    the rule's certified evidence carries: nobody has to think of asking for « high ».
    It used to be granted on request alone, and rules stayed below the confidence
    their evidence had carried for weeks (ADR-079 amendment 2026-12-22). A confidence
    the caller names is still the caller's, clamped as before.

    Args:
        asked: The confidence the caller names, or None.
        held: The confidence the rule holds.
        level: The level the rule will hold after this update.
        evidence_outcome: The outcome the update states, or None.
        certified_evidence: The certified confirmations of the rule's current words,
            this update's own included.
        contradiction_count: The rule's contradictions, this update's own included.

    Returns:
        The confidence to clamp.
    """
    if asked is not None:
        return asked
    if evidence_outcome == "evidence" and evidence_carries_high(
        level, certified_evidence, contradiction_count
    ):
        return "high"
    return held


def stale_rule() -> ResourceConflictError:
    """Return the existing API conflict vocabulary for a stale proposal."""
    return ResourceConflictError("journal_entry", detail={"error_code": "STALE_JOURNAL_RULE"})


async def owned_conversation(db: AsyncSession, user_id: UUID, source: str | None) -> UUID | None:
    """An unknown/deleted/foreign source leaves an honest empty pointer."""
    conversation_id = conversation_id_of(source)
    if conversation_id is None:
        return None
    conversations = Base.metadata.tables["conversations"]
    result = await db.execute(
        select(conversations.c.id).where(
            conversations.c.id == conversation_id,
            conversations.c.user_id == user_id,
            conversations.c.deleted_at.is_(None),
        )
    )
    return cast(UUID | None, result.scalar_one_or_none())


async def record_evidence_event(
    db: AsyncSession,
    entry: JournalEntry,
    outcome: str,
    event_key: str | None,
    source: str | None,
) -> tuple[bool, UUID | None]:
    """Claim one reaction once for this entry, before incrementing.

    An event is one exchange or one reaction of the person: it counts once for an ENTRY,
    whatever the entry's later versions. What was counted for words the entry no longer
    holds is not counted again for the new ones — a directive is never proved by the
    exchange that carried its promotion (ADR-079 amendment 2026-12-22 b).

    Returns:
        Whether the event was newly counted, and the conversation it came from.
    """
    if not event_key or len(event_key) > 200:
        raise ValueError("Journal evidence requires a nonempty event key of at most 200 characters")
    counted_for_other_words = await db.scalar(
        select(JournalEvidenceEvent.id)
        .where(
            JournalEvidenceEvent.journal_entry_id == entry.id,
            JournalEvidenceEvent.event_key == event_key,
            JournalEvidenceEvent.rule_revision != entry.revision,
        )
        .limit(1)
    )
    if counted_for_other_words is not None:
        logger.debug("journal_evidence_already_counted_for_other_words", entry_id=str(entry.id))
        return False, None
    conversation_id = await owned_conversation(db, entry.user_id, source)
    result = await db.execute(
        insert(JournalEvidenceEvent)
        .values(
            id=uuid4(),
            user_id=entry.user_id,
            journal_entry_id=entry.id,
            rule_revision=entry.revision,
            event_key=event_key,
            outcome=outcome,
            source_conversation_id=conversation_id,
            captured_at=datetime.now(UTC),
        )
        .on_conflict_do_nothing(index_elements=["journal_entry_id", "rule_revision", "event_key"])
        .returning(JournalEvidenceEvent.id)
    )
    return result.scalar_one_or_none() is not None, conversation_id


async def _lock_current_rule(
    db: AsyncSession, entry: JournalEntry, expected_revision: int
) -> JournalEntry:
    """Refresh under owner/entry locks before any stale ORM field can flush."""
    with db.no_autoflush:
        await lock_journal_owner(db, entry.user_id)
        found = await db.execute(
            select(JournalEntry)
            .where(JournalEntry.id == entry.id, JournalEntry.user_id == entry.user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    current: JournalEntry | None = found.scalar_one_or_none()
    if current is None or current.revision != expected_revision:
        raise stale_rule()
    return current


def _changed_values(current: JournalEntry, changes: dict[str, Any]) -> dict[str, Any]:
    """Vectors are prepared writes; scalar fields only change when different."""
    return {
        key: value
        for key, value in changes.items()
        if key in ("embedding", "keyword_embedding") or getattr(current, key) != value
    }


def starts_unproven(changed: Mapping[str, Any]) -> bool:
    """Whether what an update changes makes the rule a new proposition, proved by nothing.

    New words and a new level do: the evidence was of what the rule said, at the level it
    held. A new THEME does when it makes the entry an observation about the person: what
    a rule earned as a lesson, a reading or a note on LIA's own delivery proves no trait
    of theirs — the case the amendment of 2026-10-07 was written for. Moved between the
    other themes, the same words say the same thing and keep what proved them: every
    change of theme used to start the rule unproven, and the consolidation's own
    reclassification step took two confirmations away from a rule in four measured runs
    of eight (ADR-079 amendment 2026-12-22 b).

    Args:
        changed: The fields an update really changes (``_changed_values``).

    Returns:
        True when the rule starts again with no evidence.
    """
    return (
        "content" in changed
        or "level" in changed
        or changed.get("theme") == JournalTheme.USER_OBSERVATIONS.value
    )


def _retire_validation(
    current: JournalEntry, values: dict[str, Any], evidence_outcome: str | None
) -> None:
    """A new proposition (``starts_unproven``) has a fresh, unvalidated rule revision."""
    values.update(revision=current.revision + 1, evidence_count=0, contradiction_count=0)
    if evidence_outcome:
        logger.debug("journal_old_revision_outcome_ignored", entry_id=str(current.id))


async def _account_reaction(
    db: AsyncSession,
    current: JournalEntry,
    values: dict[str, Any],
    evidence_outcome: str | None,
    event_key: str | None,
    evidence_source: str | None,
) -> tuple[bool, UUID | None, int]:
    """Only a newly claimed event may add one to the stored counter."""
    if evidence_outcome not in ("evidence", "contradiction"):
        return False, None, current.contradiction_count
    counted, source = await record_evidence_event(
        db, current, evidence_outcome, event_key, evidence_source
    )
    if counted:
        field = "evidence_count" if evidence_outcome == "evidence" else "contradiction_count"
        values[field] = getattr(JournalEntry, field) + 1
    contradictions = current.contradiction_count + int(
        counted and evidence_outcome == "contradiction"
    )
    return counted, source, contradictions


def _certifying() -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    """What makes an event a certified confirmation, for every reader of one.

    Legacy totals have no event, and a whole answer liked cannot certify a causal rule.
    """
    return (
        JournalEvidenceEvent.outcome == "evidence",
        JournalEvidenceEvent.event_key.not_like(f"{RESPONSE_EVENT_PREFIX}%"),
    )


async def _certified_evidence(db: AsyncSession, current: JournalEntry) -> int:
    """The certified confirmations of one rule's current words."""
    result = await db.execute(
        select(func.count())
        .select_from(JournalEvidenceEvent)
        .where(
            JournalEvidenceEvent.journal_entry_id == current.id,
            JournalEvidenceEvent.rule_revision == current.revision,
            *_certifying(),
        )
    )
    count: int = result.scalar_one()
    return count


async def certified_confirmations(
    db: AsyncSession, entries: Sequence[JournalEntry]
) -> dict[str, int]:
    """The certified confirmations of each entry's CURRENT words, by entry id.

    One statement for a whole snapshot. What the promotion of an observation rests on
    (ADR-079 amendment 2026-12-22 b) is what « high » rests on: the same events, of the
    same revision — a confirmation of older words carries nothing.

    Args:
        db: A session of the caller.
        entries: The entries asked about, as the caller read them.

    Returns:
        The count by entry id, for the entries that hold at least one; the others are
        absent.
    """
    if not entries:
        return {}
    result = await db.execute(
        select(JournalEvidenceEvent.journal_entry_id, func.count())
        .where(
            tuple_(JournalEvidenceEvent.journal_entry_id, JournalEvidenceEvent.rule_revision).in_(
                [(entry.id, entry.revision) for entry in entries]
            ),
            *_certifying(),
        )
        .group_by(JournalEvidenceEvent.journal_entry_id)
    )
    return {str(entry_id): count for entry_id, count in result.all()}


def _invalidates_portrait(
    values: dict[str, Any],
    replaced: bool,
    counted: bool,
    outcome: str | None,
    old_confidence: str,
    final_confidence: str,
) -> bool:
    """Confirmations preserve words; weaker confidence retires derived certainty."""
    return (
        replaced
        or any(key in values for key in ("theme", "level", "status"))
        or (counted and outcome == "contradiction")
        or (old_confidence != "low" and final_confidence == "low")
        or (old_confidence == "high" and final_confidence == "medium")
    )


async def _persist_update(
    db: AsyncSession, current: JournalEntry, values: dict[str, Any], invalidate_portrait: bool
) -> None:
    """Use SQL arithmetic, then refresh before any later repository flush."""
    with db.no_autoflush:
        await db.execute(
            update(JournalEntry)
            .where(JournalEntry.id == current.id, JournalEntry.revision == current.revision)
            .values(**values)
            .execution_options(synchronize_session=False)
        )
        await db.refresh(current)
    await mark_journal_changed(db, current.user_id, invalidate_portrait=invalidate_portrait)


async def _record_applied_effects(
    db: AsyncSession,
    current: JournalEntry,
    old_level: str,
    counted: bool,
    source_conversation_id: UUID | None,
    evidence_outcome: str | None,
) -> None:
    """Record only newly applied reactions and actual level transitions."""
    if counted:
        assert evidence_outcome in ("evidence", "contradiction")
        with suppress(Exception):
            journal_evidence_total.labels(outcome=evidence_outcome).inc()
        await record_outcome(
            db,
            user_id=current.user_id,
            journal_entry_id=current.id,
            source=str(source_conversation_id) if source_conversation_id is not None else None,
            evidence_outcome=evidence_outcome,
        )
    if old_level != current.level:
        with suppress(Exception):
            journal_consolidation_promotions_total.labels(
                from_level=old_level, to_level=current.level
            ).inc()


async def apply_update(
    db: AsyncSession,
    entry: JournalEntry,
    changes: dict[str, Any],
    *,
    confidence: str | None,
    evidence_outcome: str | None,
    event_key: str | None,
    evidence_source: str | None,
    expected_revision: int | None,
) -> JournalEntry:
    """Apply a fresh snapshot with SQL arithmetic, never a stale ORM count."""
    expected = expected_revision if expected_revision is not None else entry.revision
    current = await _lock_current_rule(db, entry, expected)
    values = _changed_values(current, changes)
    replaced = starts_unproven(values)
    if replaced:
        _retire_validation(current, values, evidence_outcome)
        confidence = "medium"
        counted, source_conversation_id, contradiction_count = False, None, 0
    else:
        counted, source_conversation_id, contradiction_count = await _account_reaction(
            db, current, values, evidence_outcome, event_key, evidence_source
        )
    certified_evidence = 0 if replaced else await _certified_evidence(db, current)
    level = str(values.get("level", current.level))
    requested_confidence = carried_confidence(
        confidence,
        current.confidence,
        level,
        evidence_outcome,
        certified_evidence,
        contradiction_count,
    )
    final_confidence = clamp_confidence(
        requested_confidence, level, certified_evidence, "update", contradiction_count
    )
    if final_confidence != current.confidence:
        values["confidence"] = final_confidence
    if not values:
        return current
    old_level = current.level
    invalidate_portrait = _invalidates_portrait(
        values, replaced, counted, evidence_outcome, current.confidence, final_confidence
    )
    await _persist_update(db, current, values, invalidate_portrait)
    await _record_applied_effects(
        db, current, old_level, counted, source_conversation_id, evidence_outcome
    )
    return current
