"""The inbox analysis' tables, proven on PostgreSQL before any code reads them.

What must hold: ONE row per mail of one mailbox — the same mail inserted twice is refused,
so two sweeps never analyse it twice, while the same provider id in another mailbox is
another mail; a claim is whole or absent; a row shown holds its header and a row the person
removed holds no words; the vocabulary rests by VALUE, as raw SQL and the API read it; one
rule per sender; and the account's purge removes the settings, the rows and the rules.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import pytest
from sqlalchemy import CursorResult, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis.models import (
    MailAnalysisItem,
    MailAnalysisPreferences,
    MailAnalysisSenderRule,
)
from src.domains.mail_analysis.vocabulary import (
    MailAnalysisStatus,
    MailCategory,
    MailNature,
    MailPriority,
)
from src.domains.users.account_deletion_service import build_purge_statements
from src.domains.users.models import User
from tests.fixtures.factories import UserFactory

pytestmark = pytest.mark.integration

_BINDING = "a" * 64
_OTHER_BINDING = "c" * 64


async def _person(db: AsyncSession) -> User:
    user = UserFactory.create()
    db.add(user)
    await db.flush()
    return user


def _item(user_id: UUID, **overrides: object) -> MailAnalysisItem:
    values: dict[str, object] = {
        "user_id": user_id,
        "provider": ConnectorType.GOOGLE_GMAIL,
        "source_binding": _BINDING,
        "message_id": "18c2f0a1b2c3d4e5",
        "thread_id": "18c2f0a1b2c3d4e5",
        "received_at": datetime(2026, 11, 24, 8, 30, tzinfo=UTC),
        "sender_digest": "b" * 64,
        "header_encrypted": "ciphertext",
    }
    values.update(overrides)
    return MailAnalysisItem(**values)


async def _refused(db: AsyncSession, row: object) -> bool:
    """Whether PostgreSQL refuses ``row``, the surrounding transaction kept usable."""
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError:
        return True
    return False


async def _refused_sql(db: AsyncSession, statement: str, params: dict[str, object]) -> bool:
    """Whether PostgreSQL refuses a raw write — what no ORM validation stands in front of."""
    try:
        async with db.begin_nested():
            await db.execute(text(statement), params)
    except IntegrityError:
        return True
    return False


@pytest.mark.asyncio
async def test_one_row_per_mail_of_one_mailbox(async_session: AsyncSession) -> None:
    person = await _person(async_session)
    async_session.add(_item(person.id))
    await async_session.flush()

    assert await _refused(async_session, _item(person.id))
    # The same provider id read through another account is another mail.
    assert not await _refused(async_session, _item(person.id, source_binding=_OTHER_BINDING))
    # And another person's mailbox is theirs.
    other = await _person(async_session)
    assert not await _refused(async_session, _item(other.id))


@pytest.mark.asyncio
async def test_a_claim_is_whole_or_absent(async_session: AsyncSession) -> None:
    person = await _person(async_session)
    claimed = datetime(2026, 11, 24, 9, 0, tzinfo=UTC)

    assert await _refused(async_session, _item(person.id, claim_token=uuid4()))
    assert await _refused(
        async_session, _item(person.id, message_id="no-token", claimed_at=claimed)
    )
    assert not await _refused(
        async_session, _item(person.id, message_id="whole", claim_token=uuid4(), claimed_at=claimed)
    )
    assert await _refused(async_session, _item(person.id, message_id="negative", attempts=-1))


@pytest.mark.asyncio
@pytest.mark.parametrize("wordless", [MailAnalysisStatus.DISMISSED, MailAnalysisStatus.SET_ASIDE])
async def test_a_wordless_row_keeps_no_words_and_a_shown_one_its_header(
    async_session: AsyncSession, wordless: MailAnalysisStatus
) -> None:
    person = await _person(async_session)

    assert await _refused(async_session, _item(person.id, header_encrypted=None))
    assert await _refused(async_session, _item(person.id, message_id="kept", status=wordless))
    assert await _refused(
        async_session,
        _item(
            person.id,
            message_id="said",
            status=wordless,
            header_encrypted=None,
            analysis_encrypted="ciphertext",
        ),
    )
    assert not await _refused(
        async_session, _item(person.id, message_id="gone", status=wordless, header_encrypted=None)
    )


@pytest.mark.asyncio
async def test_the_vocabulary_rests_by_value(async_session: AsyncSession) -> None:
    person = await _person(async_session)
    async_session.add(
        _item(
            person.id,
            provider=ConnectorType.MICROSOFT_OUTLOOK,
            status=MailAnalysisStatus.SORTED,
            nature=MailNature.BILLING,
            priority=MailPriority.IMPORTANT,
            person_category=MailCategory.NOISE,
        )
    )
    async_session.add(
        MailAnalysisSenderRule(
            user_id=person.id,
            sender_digest="d" * 64,
            sender_encrypted="ciphertext",
            category=MailCategory.INFORMATION,
        )
    )
    await async_session.flush()

    stored = (
        await async_session.execute(
            text(
                "SELECT provider, status, nature, priority, person_category "
                "FROM mail_analysis_items WHERE user_id = :user"
            ),
            {"user": person.id},
        )
    ).one()
    rule = await async_session.scalar(
        text("SELECT category FROM mail_analysis_sender_rules WHERE user_id = :user"),
        {"user": person.id},
    )

    assert tuple(stored) == ("microsoft_outlook", "sorted", "billing", "important", "noise")
    assert rule == "information"
    # A word off the vocabulary never rests, whoever writes it.
    assert await _refused_sql(
        async_session,
        "UPDATE mail_analysis_items SET status = 'unknown' WHERE user_id = :user",
        {"user": person.id},
    )
    assert await _refused_sql(
        async_session,
        "UPDATE mail_analysis_sender_rules SET category = 'spam' WHERE user_id = :user",
        {"user": person.id},
    )


@pytest.mark.asyncio
async def test_one_rule_per_sender(async_session: AsyncSession) -> None:
    person = await _person(async_session)

    def rule(category: MailCategory) -> MailAnalysisSenderRule:
        return MailAnalysisSenderRule(
            user_id=person.id,
            sender_digest="e" * 64,
            sender_encrypted="ciphertext",
            category=category,
        )

    assert not await _refused(async_session, rule(MailCategory.NOISE))
    assert await _refused(async_session, rule(MailCategory.IMPORTANT))


@pytest.mark.asyncio
async def test_a_new_switch_starts_off_and_on_knows_where_it_starts(
    async_session: AsyncSession,
) -> None:
    person = await _person(async_session)
    await async_session.execute(
        text(
            "INSERT INTO mail_analysis_preferences (user_id, created_at, updated_at) "
            "VALUES (:user, now(), now())"
        ),
        {"user": person.id},
    )

    row = await async_session.get(MailAnalysisPreferences, person.id)

    assert row is not None
    assert (row.enabled, row.whole_inbox, row.attachment_text_enabled, row.sync_failures) == (
        False,
        False,
        True,
        0,
    )
    # Turned on, it knows where it starts: a missing date never means « the whole inbox ».
    assert await _refused_sql(
        async_session,
        "UPDATE mail_analysis_preferences SET enabled = true WHERE user_id = :user",
        {"user": person.id},
    )
    assert not await _refused_sql(
        async_session,
        "UPDATE mail_analysis_preferences SET enabled = true, since_on = DATE '2026-11-24' "
        "WHERE user_id = :user",
        {"user": person.id},
    )


@pytest.mark.asyncio
async def test_the_account_purge_removes_settings_rows_and_rules(
    async_session: AsyncSession,
) -> None:
    person = await _person(async_session)
    bystander = await _person(async_session)
    async_session.add(
        MailAnalysisPreferences(user_id=person.id, enabled=True, since_on=date(2026, 11, 24))
    )
    async_session.add(_item(person.id))
    async_session.add(_item(bystander.id))
    async_session.add(
        MailAnalysisSenderRule(
            user_id=person.id,
            sender_digest="f" * 64,
            sender_encrypted="ciphertext",
            category=MailCategory.NOISE,
        )
    )
    await async_session.flush()

    purged: dict[str, int] = {}
    for name, statement in build_purge_statements(person.id):
        result = await async_session.execute(statement)
        assert isinstance(result, CursorResult)
        purged[name] = result.rowcount

    assert (
        purged["mail_analysis_items"],
        purged["mail_analysis_sender_rules"],
        purged["mail_analysis_preferences"],
    ) == (1, 1, 1)
    kept = await async_session.scalar(
        select(func.count())
        .select_from(MailAnalysisItem)
        .where(MailAnalysisItem.user_id == bystander.id)
    )
    assert kept == 1
