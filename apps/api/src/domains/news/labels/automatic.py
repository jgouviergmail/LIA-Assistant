"""Judge the served accounts' readable articles, one decision request each, bounded twice.

A pass serves the accounts whose sweep is due and those that just gained readable articles.
For each it reads the newest articles the feed shows that carry no label yet, asks the
decision provider what each one is, and files the answer at once. Nothing is held across a
request: the candidates are read and the session closed, and each answer is filed in a
short transaction of its own. The account's open pages are told once per pass that filed a
judgement: they re-read in place, and a reader never waits for a whole feed to be judged
before seeing its first categories.

The account's daily News allowance bounds the spend, as it bounds everything News asks of a
model (ADR-402 amendment (n)): a judgement is automatic work, admitted while that work's
share has room, the day's earlier judgements counted at their invoice; an account whose
allowance is nothing is never judged. Two counts guard against a runaway beside it: a pass
judges at most ``news_labelling_batch`` articles per account, and an account at most
``news_labelling_daily_max`` per UTC day. The decision provider's own door enforces the
account's and the instance's ceilings; a refusal there ends the account's pass, counted as
skipped. A request that was billed and answered nothing usable is filed too, with its
attempts, so one article is never paid for without end.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from time import monotonic, perf_counter
from uuid import UUID, uuid4

import structlog
from sqlalchemy import case, exists, func, literal, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import (
    NEWS_LABEL_POLICY,
    NEWS_LABELLING_ATTEMPTS_MAX,
    NEWS_LABELLING_PASS_SECONDS,
)
from src.core.exceptions import UsageLimitExceededError
from src.core.i18n import normalize_language
from src.domains.llm_config.jev_settings import (
    JevSnapshot,
    load_jev_snapshot,
    read_configuration,
    read_flags,
)
from src.domains.llm_config.jev_statistics_sink import count_jev_outcome
from src.domains.news.access import news_enabled
from src.domains.news.budget import news_room
from src.domains.news.consultations import news_labels_run_id
from src.domains.news.events import arm_news_changed
from src.domains.news.job_state import NewsWorkClass
from src.domains.news.labels.conditions import NEWS_CONDITIONS, article_state
from src.domains.news.labels.models import NewsLabel
from src.domains.news.labels.verdict import USAGE, LabelVerdict, read_verdict
from src.domains.news.models import NewsPreferences
from src.domains.news.selection import feed_cohort
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from src.infrastructure.llm.decision_types import DecisionAttempt
from src.infrastructure.llm.jev_debug_store import record_action
from src.infrastructure.llm.jev_runtime import choose_many_with_jev
from src.infrastructure.observability.metrics_jev import jev_decision_duration_seconds

logger = structlog.get_logger(__name__)

#: The consumer's bounded outcomes, beside the provider's own failure codes.
_LABELLED = "labelled"
_INCOMPLETE = "incomplete"
_QUOTA = "quota_exceeded"
_UNAVAILABLE = "processing_error"
#: How often a pass changes the account it starts with.
_ROTATION_SECONDS = 60


#: Files one account's billed pass in the decision register: (account, run, start, labelled).
#: Injected by the composition that owns the register's door: this domain imports none.
LabelRunFiler = Callable[[UUID, str, datetime, bool], Awaitable[None]]


@dataclass(frozen=True, slots=True)
class _AccountPass:
    """What one account's pass did: its run, the labels it filed, whether anything was billed."""

    run_id: str
    labelled: int
    billed: bool


@dataclass(frozen=True, slots=True)
class _Candidate:
    """One article as its reader is shown it: the words the judgement reads."""

    revision_id: UUID
    title: str
    lead: str


async def labelling_offered(db: AsyncSession) -> bool:
    """Whether this instance judges articles now.

    Args:
        db: The caller's short read transaction.

    Returns:
        True when News enrichment is on and the decision usage is switched on and ready: the
        screens offer categories and curation exactly where an article can be judged.
    """
    if not await news_enabled(db, enrichment=True):
        return False
    flags = await read_flags(db)
    if not flags["global"] or not flags[USAGE.value]:
        return False
    readiness, _ = await read_configuration(db, USAGE)
    return readiness == "ready"


async def _readers(db: AsyncSession, owners: tuple[UUID, ...]) -> list[tuple[UUID, str]]:
    """The due accounts that ask for labels, with the language they read in.

    An account whose News allowance is nothing asked that News spend nothing: it is not
    judged, whatever its other choices say.
    """
    allowance = func.coalesce(
        NewsPreferences.account_daily_eur, literal(settings.news_account_daily_eur)
    )
    rows = (
        await db.execute(
            select(NewsPreferences.user_id, User.language)
            .join(User, User.id == NewsPreferences.user_id)
            .where(
                NewsPreferences.user_id.in_(owners),
                NewsPreferences.enabled.is_(True),
                or_(
                    NewsPreferences.categories_enabled.is_(True),
                    NewsPreferences.curation_enabled.is_(True),
                ),
                allowance > 0,
                User.is_active.is_(True),
                User.deleted_at.is_(None),
            )
        )
    ).all()
    languages = {row.user_id: normalize_language(row.language) for row in rows}
    # The caller's order is the fairness cursor's: keep it.
    return [(owner, languages[owner]) for owner in owners if owner in languages]


def _rotated(readers: list[tuple[UUID, str]], now: datetime) -> list[tuple[UUID, str]]:
    """The same accounts, starting at another one each minute.

    A pass stops taking articles at its deadline: while several feeds are being judged for
    the first time, the accounts at the end of a fixed order would wait for the first ones
    to finish. The minute decides where the pass starts, so each gets its share.
    """
    if not readers:
        return readers
    start = int(now.timestamp() // _ROTATION_SECONDS) % len(readers)
    return readers[start:] + readers[:start]


async def _room_today(db: AsyncSession, owner: UUID, now: datetime) -> int:
    """How many more articles this account may have judged in the current UTC day."""
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    used = await db.scalar(
        select(func.count())
        .select_from(NewsLabel)
        .where(NewsLabel.user_id == owner, NewsLabel.updated_at >= day)
    )
    return max(0, settings.news_labelling_daily_max - int(used or 0))


async def take_label_candidates(
    db: AsyncSession, owner: UUID, language: str, *, now: datetime, limit: int
) -> list[_Candidate]:
    """The newest readable articles of the feed that carry no label, bounded.

    The feed's own cohort supplies them, so what is judged is what the reader is shown, in
    the language shown. An article whose judgement was billed and unusable is tried again
    until ``NEWS_LABELLING_ATTEMPTS_MAX``, then left unlabelled.

    Args:
        db: The caller's short read transaction.
        owner: The account whose feed is read.
        language: The canonical language the account reads in.
        now: The pass's instant.
        limit: The most candidates to take; none when not positive.

    Returns:
        The candidates, newest first.
    """
    if limit <= 0:
        return []
    cohort = feed_cohort(owner, language, now, now=now)
    spent = exists().where(
        NewsLabel.user_id == owner,
        NewsLabel.revision_id == cohort.c.revision_id,
        NewsLabel.policy == NEWS_LABEL_POLICY,
        NewsLabel.attempts >= NEWS_LABELLING_ATTEMPTS_MAX,
    )
    title = func.coalesce(cohort.c.title, "")
    lead = func.coalesce(cohort.c.preview, "")
    rows = (
        await db.execute(
            select(cohort.c.revision_id, title.label("title"), lead.label("lead"))
            .where(
                cohort.c.translation == "ready",
                cohort.c.hidden.is_(False),
                cohort.c.categories.is_(None),
                or_(title != "", lead != ""),
                ~spent,
            )
            .order_by(cohort.c.order_at.desc(), cohort.c.id.desc())
            .limit(limit)
        )
    ).all()
    return [_Candidate(row.revision_id, row.title, row.lead) for row in rows]


async def file_label(
    db: AsyncSession, owner: UUID, revision_id: UUID, verdict: LabelVerdict | None
) -> None:
    """File one judgement, or one billed attempt that answered nothing usable.

    One atomic statement: a second judgement of the same revision replaces the first, and
    the attempts count from one again when the conditions changed.

    Args:
        db: The caller's short transaction.
        owner: The account the judgement belongs to.
        revision_id: The article revision judged.
        verdict: The verdict, or ``None`` for an attempt that judged nothing.
    """
    statement = pg_insert(NewsLabel).values(
        user_id=owner,
        revision_id=revision_id,
        policy=NEWS_LABEL_POLICY,
        categories=(
            [category.value for category in verdict.categories] if verdict is not None else None
        ),
        commercial=verdict.commercial if verdict is not None else None,
        attempts=1,
    )
    await db.execute(
        statement.on_conflict_do_update(
            constraint="uq_news_label_revision",
            set_={
                "policy": statement.excluded.policy,
                "categories": statement.excluded.categories,
                "commercial": statement.excluded.commercial,
                "attempts": case(
                    (NewsLabel.policy == statement.excluded.policy, NewsLabel.attempts + 1),
                    else_=1,
                ),
                # The proposed row's own stamp: one clock for a first and a later judgement.
                "updated_at": statement.excluded.updated_at,
            },
        )
    )


async def _ask(
    owner: UUID, run_id: str, candidate: _Candidate, language: str, snapshot: JevSnapshot
) -> DecisionAttempt:
    """One decision request for one article; a refusal or a failure is an outcome, never raised."""
    try:
        return await choose_many_with_jev(
            usage=USAGE,
            user_id=owner,
            run_id=run_id,
            state=article_state(candidate.title, candidate.lead, language),
            questions=NEWS_CONDITIONS,
            snapshot=snapshot,
        )
    except UsageLimitExceededError:
        return DecisionAttempt(outcome=_QUOTA)
    except Exception as exc:  # noqa: BLE001 - a judgement never breaks the News pass
        logger.info("news_labelling_unavailable", error_type=type(exc).__name__)
        return DecisionAttempt(outcome=_UNAVAILABLE)


def _outcome(attempt: DecisionAttempt, verdict: LabelVerdict | None) -> str:
    """The bounded outcome the statistics and the diagnostic file."""
    if verdict is not None:
        return _LABELLED
    return _INCOMPLETE if attempt.outcome == "success" else attempt.outcome


async def _judge(
    owner: UUID, run_id: str, candidate: _Candidate, language: str, snapshot: JevSnapshot
) -> tuple[DecisionAttempt, LabelVerdict | None]:
    """Ask, read the verdict and file what the statistics and the diagnostic read of it."""
    started = perf_counter()
    attempt = await _ask(owner, run_id, candidate, language, snapshot)
    verdict = read_verdict(attempt)
    outcome = _outcome(attempt, verdict)
    count_jev_outcome(USAGE, outcome)
    jev_decision_duration_seconds.labels(usage=USAGE, outcome=outcome).observe(
        perf_counter() - started
    )
    await record_action(
        owner,
        attempt.diagnostic,
        action="selected" if verdict is not None else "aborted",
        outcome=outcome,
        target="news_label",
    )
    return attempt, verdict


async def _file(owner: UUID, revision_id: UUID, verdict: LabelVerdict | None) -> bool:
    """File in a transaction of its own; an article that expired meanwhile files nothing."""
    try:
        async with get_db_context() as db:
            await file_label(db, owner, revision_id, verdict)
    except IntegrityError:
        # The revision left with its article between the read and this write.
        logger.info("news_label_target_gone")
        return False
    return True


async def _open_pass(
    owner: UUID, language: str, *, now: datetime
) -> tuple[Decimal, list[_Candidate]]:
    """What one account's pass may spend, and, while that is something, what it may judge.

    The automatic share of the account's allowance is read once: the pass takes each billed
    judgement from it and stops when it is spent; the next day starts it again. Nothing is
    held across a request: the room is a reading, the invoice is the provider's.
    """
    async with get_db_context() as db:
        room = await news_room(db, owner, NewsWorkClass.AUTOMATIC, now=now)
        if room <= 0:
            return room, []
        limit = min(settings.news_labelling_batch, await _room_today(db, owner, now))
        return room, await take_label_candidates(db, owner, language, now=now, limit=limit)


async def _label_account(
    owner: UUID, language: str, snapshot: JevSnapshot, *, now: datetime, deadline: float
) -> _AccountPass:
    """Judge one account's newest unlabelled articles, under one run of its own."""
    room, waiting = await _open_pass(owner, language, now=now)
    run_id = news_labels_run_id(uuid4())
    labelled, billed = 0, False
    for candidate in waiting:
        if monotonic() >= deadline or room <= 0:
            break
        attempt, verdict = await _judge(owner, run_id, candidate, language, snapshot)
        billed = billed or attempt.charge is not None
        if attempt.charge is not None:
            room -= Decimal(str(attempt.charge.cost_eur))
        # What was billed is filed, verdict or not; what was never billed files nothing.
        if verdict is not None or attempt.charge is not None:
            filed = await _file(owner, candidate.revision_id, verdict)
            labelled += int(filed and verdict is not None)
        if verdict is None:
            # The provider did not answer usably: this account waits for the next pass.
            logger.info("news_labelling_skipped", outcome=_outcome(attempt, verdict))
            break
    if labelled:
        async with get_db_context() as db:
            # The transaction is opened so that its commit carries the pass's one hint.
            await db.connection()
            arm_news_changed(db, owner)
    return _AccountPass(run_id, labelled, billed)


async def label_news_articles(
    *, now: datetime, owners: tuple[UUID, ...], file_run: LabelRunFiler
) -> None:
    """One bounded pass over the served accounts; never raises into the News collection.

    Args:
        now: The pass's aware instant.
        owners: The accounts whose sweep is due, in their fairness order, then those that
            just gained readable articles.
        file_run: Files an account's pass in the decision register once it was billed: a
            run with a ledger and no decision is a run nobody answers for (ADR-263).
    """
    if not settings.news_enabled or not owners:
        return
    snapshot = await load_jev_snapshot(USAGE)
    if not snapshot.requested or snapshot.configuration is None:
        return
    try:
        async with get_db_context() as db:
            if not await news_enabled(db, enrichment=True):
                return
            readers = await _readers(db, owners)
        deadline = monotonic() + NEWS_LABELLING_PASS_SECONDS
        labelled = 0
        for owner, language in _rotated(readers, now):
            if monotonic() >= deadline:
                break
            started_at = datetime.now(UTC)
            try:
                served = await _label_account(owner, language, snapshot, now=now, deadline=deadline)
                labelled += served.labelled
                if served.billed:
                    await file_run(owner, served.run_id, started_at, served.labelled > 0)
            except Exception:
                # One account's failure never costs the others their pass.
                logger.exception("news_labelling_account_failed", owner_id=str(owner))
        logger.info("news_labelling_pass", account_count=len(readers), labelled_count=labelled)
    except Exception:
        logger.exception("news_labelling_pass_failed")
