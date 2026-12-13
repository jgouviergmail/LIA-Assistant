"""A refusal judges one answer, under one rule: it never retires an article for good.

One door for « is this refused translation offered again, and when? », read by the automatic
pass that offers it (`translation/automatic.py`), the preparation that re-admits it
(`translation/service.py`) and the feed that says what waits and what failed (`selection.py`).
An unknown outcome is never offered again by itself (ADR-221: a generation whose outcome is
unknown is never relaunched); the person's own retry stays open whatever the verdict.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import SQLColumnExpression, and_, false, or_
from sqlalchemy.sql import ColumnElement

from src.core.config import settings
from src.core.constants import NEWS_TRANSLATION_RULES_VERSION
from src.domains.news.translation.schemas import TranslationState

_REFUSED = (TranslationState.REFUSED, TranslationState.STALE)


def attempts_max() -> int:
    """Calls one translation may spend under one rules version: one, then one per wait."""
    return len(settings.news_translation_retry_waits_seconds) + 1


@dataclass(frozen=True, slots=True)
class RefusalVerdict:
    """What a refused projection records.

    Attributes:
        attempts: Calls sent toward a provider under ``rules_version``, billed or not.
        retry_at: When the automatic pass may offer it again; None, never by itself.
        rules_version: The rules version the spent attempts were judged under.
    """

    attempts: int
    retry_at: datetime | None
    rules_version: int | None


def refusal_verdict(
    *,
    uncertain: bool,
    attempted: bool,
    rejected: bool,
    attempts: int,
    rules_version: int | None,
    now: datetime,
) -> RefusalVerdict:
    """Decide when a refused translation is offered again.

    Args:
        uncertain: The call's outcome is unknown: never offered again by itself.
        attempted: A call left for the provider, billed or not: a provider refusing the words,
            or a slot that cannot run, would refuse them again at once, so it waits.
        rejected: The attempt ended without words (a rule or the provider refused them); else
            it was withdrawn unjudged (cancelled, stale) or refused before any call left.
        attempts: The projection's recorded attempts.
        rules_version: The rules version those attempts were judged under.
        now: The aware instant of the refusal.

    Returns:
        Its attempts, its next offer and its rules version.
    """
    if uncertain:
        # No rules version either: a later change of rules must not offer it again.
        return RefusalVerdict(attempts, None, None)
    spent = attempts if rules_version == NEWS_TRANSLATION_RULES_VERSION else 0
    spent += int(attempted)
    version = NEWS_TRANSLATION_RULES_VERSION if attempted else rules_version
    if spent >= attempts_max():
        return RefusalVerdict(spent, None, version)
    waits = settings.news_translation_retry_waits_seconds
    wait = waits[spent - 1] if rejected and spent > 0 else 0
    return RefusalVerdict(spent, now + timedelta(seconds=wait), version)


def offered_again(
    state: SQLColumnExpression[TranslationState],
    retry_at: SQLColumnExpression[datetime | None],
    rules_version: SQLColumnExpression[int | None],
    *,
    now: datetime,
) -> ColumnElement[bool]:
    """A refused projection the automatic pass may offer now; never NULL, so it negates safely.

    Due when its wait ended, or when it was judged under rules since changed.
    """
    return and_(
        state.in_(_REFUSED),
        or_(
            and_(retry_at.is_not(None), retry_at <= now),
            and_(rules_version.is_not(None), rules_version < NEWS_TRANSLATION_RULES_VERSION),
            false(),
        ),
    )


def final_refusal(
    state: SQLColumnExpression[TranslationState],
    retry_at: SQLColumnExpression[datetime | None],
    rules_version: SQLColumnExpression[int | None],
) -> ColumnElement[bool]:
    """A refused projection nothing will offer again by itself: only the person's retry."""
    return and_(
        state.in_(_REFUSED),
        retry_at.is_(None),
        or_(rules_version.is_(None), rules_version >= NEWS_TRANSLATION_RULES_VERSION),
    )
