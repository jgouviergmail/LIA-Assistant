"""The person's acts on their analysis (``mail_analysis.service``) and the estimate's price, on
PostgreSQL.

What must hold: turning the analysis on starts it that day and asks a read, a pause keeps its
start, two first changes racing make one row; a mail put in the trash leaves the panel, its
analysis kept; the person may always turn it off, never on while
the operator has it off; a read or the whole inbox is refused when the analysis is off; a
complete re-analysis sorts again every mail analysed or failed, its analysis shown until replaced,
and none the person set apart (removed, called noise), answered, or held by a run; a mail removed keeps no words and no claim; only a failed mail is retried; a
category is one mail's, or — remembered — its sender's rule, given to every shown mail of that
sender, and noise sets the not-yet-analysed ones aside from any model; another person's row or
rule is not found; and a mail is priced at what analysed mails cost lately, the person's own
first, the instance's else, nothing when none was billed.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from src.core.constants import CAPABILITY_DISABLED_ERROR_CODE
from src.core.exceptions import AuthorizationError, ResourceNotFoundError, UnprocessableEntityError
from src.core.security.utils import decrypt_data
from src.core.time_utils import resolve_user_timezone
from src.domains.feature_switches import guard
from src.domains.mail_analysis import service as service_module
from src.domains.mail_analysis.brief import BRIEF_NODE
from src.domains.mail_analysis.inbox_moves import apply_inbox_moves
from src.domains.mail_analysis.models import MailAnalysisPreferences, MailAnalysisSenderRule
from src.domains.mail_analysis.privacy import MailHeader, seal_header
from src.domains.mail_analysis.repository import MailAnalysisItemRepository
from src.domains.mail_analysis.schemas import MailAnalysisCorrection, MailAnalysisSettingsUpdate
from src.domains.mail_analysis.service import MailAnalysisService
from src.domains.mail_analysis.sort import SORT_NODE
from src.domains.mail_analysis.spend import cost_per_mail
from src.domains.mail_analysis.vocabulary import (
    MailAnalysisStatus,
    MailCategory,
    MailNature,
    MailPriority,
)
from src.domains.shared.inbox_moves import InboxMoves
from src.domains.users.models import User
from src.infrastructure.database.session import get_db_context
from tests.helpers.committed_users import commit_owner
from tests.integration.domains.mail_analysis.rows import (
    GMAIL,
    OUTLOOK,
    analysis_owner,
    analysis_row,
    billed,
    stored_row,
)

pytestmark = pytest.mark.integration


async def _user(engine: AsyncEngine, owner: UUID) -> User:
    async with AsyncSession(engine) as db:
        user = await db.get(User, owner)
        assert user is not None
        return user


async def _preferences(engine: AsyncEngine, owner: UUID) -> MailAnalysisPreferences:
    async with AsyncSession(engine) as db:
        row = await db.get(MailAnalysisPreferences, owner)
        assert row is not None
        return row


async def _settings(user: User, change: MailAnalysisSettingsUpdate) -> None:
    async with get_db_context() as db:
        await MailAnalysisService(db).update_settings(user, change)


@pytest.mark.asyncio
async def test_turning_it_on_starts_that_day_and_a_pause_keeps_its_start(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await commit_owner(async_engine, committed_user_ids)
    user = await _user(async_engine, owner)
    on, off = MailAnalysisSettingsUpdate(enabled=True), MailAnalysisSettingsUpdate(enabled=False)

    # Two first changes racing make ONE row, turned on once — on the person's own day.
    await asyncio.gather(_settings(user, on), _settings(user, on))
    first = await _preferences(async_engine, owner)
    today = datetime.now(UTC).astimezone(resolve_user_timezone(user)).date()
    assert first.enabled and first.since_on == today
    assert first.sync_requested_at is not None
    async with AsyncSession(async_engine) as db:
        row = await db.get(MailAnalysisPreferences, owner)
        assert row is not None
        row.since_on = first.since_on - timedelta(days=12)
        await db.commit()

    await _settings(user, off)
    await _settings(user, on)

    again = await _preferences(async_engine, owner)
    assert again.since_on == first.since_on - timedelta(days=12), "a pause is no new beginning"
    await _settings(user, MailAnalysisSettingsUpdate(attachment_text_enabled=False))
    assert (await _preferences(async_engine, owner)).attachment_text_enabled is False


@pytest.mark.asyncio
async def test_the_person_may_always_turn_it_off_never_on_while_the_operator_has_it_off(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    user = await _user(async_engine, owner)
    monkeypatch.setattr(guard, "is_capability_enabled", AsyncMock(return_value=False))

    # Stopping never needs the capability: what resumes when the operator switches it back
    # on is the person's choice, not the analysis' state when it was switched off.
    await _settings(user, MailAnalysisSettingsUpdate(enabled=False))
    assert not (await _preferences(async_engine, owner)).enabled
    with pytest.raises(AuthorizationError) as refused:
        await _settings(user, MailAnalysisSettingsUpdate(enabled=True))
    assert refused.value.detail["error_code"] == CAPABILITY_DISABLED_ERROR_CODE
    # A choice that starts nothing stays the person's.
    await _settings(user, MailAnalysisSettingsUpdate(attachment_text_enabled=False))
    kept = await _preferences(async_engine, owner)
    assert (kept.enabled, kept.attachment_text_enabled) == (False, False)


@pytest.mark.asyncio
async def test_the_person_may_always_stop_it_and_resume_it_while_it_is_offered(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    user = await _user(async_engine, owner)

    async with get_db_context() as db:
        await MailAnalysisService(db).stop(owner)
    stopped = await _preferences(async_engine, owner)
    assert stopped.stopped_at is not None and stopped.enabled

    # Resuming starts work: the operator's switch decides; stopping never needs it.
    monkeypatch.setattr(guard, "is_capability_enabled", AsyncMock(return_value=False))
    with pytest.raises(AuthorizationError):
        async with get_db_context() as db:
            await MailAnalysisService(db).resume(owner)
    async with get_db_context() as db:
        await MailAnalysisService(db).stop(owner)
    monkeypatch.setattr(guard, "is_capability_enabled", AsyncMock(return_value=True))
    async with get_db_context() as db:
        await MailAnalysisService(db).resume(owner)
    resumed = await _preferences(async_engine, owner)
    assert resumed.stopped_at is None and resumed.sync_requested_at is not None

    # Asking the whole inbox again, or turning the analysis on again, runs it.
    for start in ("whole_inbox", "turned_on"):
        async with get_db_context() as db:
            await MailAnalysisService(db).stop(owner)
        if start == "whole_inbox":
            async with get_db_context() as db:
                await MailAnalysisService(db).ask_whole_inbox(owner)
        else:
            await _settings(user, MailAnalysisSettingsUpdate(enabled=False))
            await _settings(user, MailAnalysisSettingsUpdate(enabled=True))
        assert (await _preferences(async_engine, owner)).stopped_at is None, start


@pytest.mark.asyncio
async def test_resuming_an_analysis_that_is_off_is_refused(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids, enabled=False)

    with pytest.raises(UnprocessableEntityError):
        async with get_db_context() as db:
            await MailAnalysisService(db).resume(owner)


@pytest.mark.asyncio
async def test_a_read_and_the_whole_inbox_are_refused_while_it_is_off(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    off = await analysis_owner(async_engine, committed_user_ids, enabled=False, since_on=None)
    on = await analysis_owner(async_engine, committed_user_ids)

    for act in ("request_read", "ask_whole_inbox"):
        with pytest.raises(UnprocessableEntityError):
            async with get_db_context() as db:
                await getattr(MailAnalysisService(db), act)(off)
    async with get_db_context() as db:
        await MailAnalysisService(db).ask_whole_inbox(on)

    asked = await _preferences(async_engine, on)
    assert asked.whole_inbox and asked.sync_requested_at is not None


@pytest.mark.asyncio
async def test_a_complete_reanalysis_sorts_again_what_was_analysed_and_nothing_set_apart(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    ready = {"status": MailAnalysisStatus.READY, "analysis_encrypted": "record"}
    again = {
        "analysed": await analysis_row(
            async_engine,
            owner,
            "analysed",
            **ready,
            nature=MailNature.ACTION,
            priority=MailPriority.URGENT,
            error_code="no_answer",
            attempts=2,
        ),
        "failed": await analysis_row(
            async_engine, owner, "failed", status=MailAnalysisStatus.FAILED, attempts=4
        ),
        "corrected": await analysis_row(
            async_engine, owner, "corrected", **ready, person_category=MailCategory.URGENT
        ),
    }
    apart = {
        # What the person set apart from any model, or nothing to decide, or in a run's hands.
        "dismissed": await analysis_row(
            async_engine,
            owner,
            "dismissed",
            status=MailAnalysisStatus.DISMISSED,
            header_encrypted=None,
        ),
        "noise": await analysis_row(
            async_engine, owner, "noise", **ready, person_category=MailCategory.NOISE
        ),
        "answered": await analysis_row(
            async_engine, owner, "answered", **ready, answered_at=datetime.now(UTC)
        ),
        "never": await analysis_row(async_engine, owner, "never", status=MailAnalysisStatus.READY),
        "held": await analysis_row(
            async_engine,
            owner,
            "held",
            **ready,
            claim_token=uuid4(),
            claimed_at=datetime.now(UTC),
        ),
        "left": await analysis_row(async_engine, owner, "left", **ready, left_at=datetime.now(UTC)),
        "briefing": await analysis_row(
            async_engine,
            owner,
            "briefing",
            status=MailAnalysisStatus.SORTED,
            analysis_encrypted="sort",
        ),
    }
    before = {name: await stored_row(async_engine, row_id) for name, row_id in apart.items()}
    async with get_db_context() as db:
        assert await MailAnalysisItemRepository(db).reanalysable(owner) == len(again)

    async with get_db_context() as db:
        await MailAnalysisService(db).ask_whole_inbox(owner, again=True)

    for name, row_id in again.items():
        row = await stored_row(async_engine, row_id)
        assert (row.status, row.attempts, row.error_code, row.next_attempt_at) == (
            MailAnalysisStatus.PENDING,
            0,
            None,
            None,
        ), name
    # The analysis shown stays until the new one replaces it, the person's category too.
    kept = await stored_row(async_engine, again["analysed"])
    assert (kept.nature, kept.priority, kept.analysis_encrypted) == (
        MailNature.ACTION,
        MailPriority.URGENT,
        "record",
    )
    corrected = await stored_row(async_engine, again["corrected"])
    assert corrected.person_category is MailCategory.URGENT
    for name, row_id in apart.items():
        row = await stored_row(async_engine, row_id)
        assert (row.status, row.attempts, row.updated_at) == (
            before[name].status,
            before[name].attempts,
            before[name].updated_at,
        ), name
    asked = await _preferences(async_engine, owner)
    assert asked.whole_inbox and asked.sync_requested_at is not None


def _moves(owner: UUID, **ids: tuple[str, ...]) -> InboxMoves:
    """What an act did to the inbox of the Gmail mailbox the rows are read from."""
    return InboxMoves(owner, GMAIL.provider.value, GMAIL.binding, **ids)


@pytest.mark.asyncio
async def test_a_mail_moved_out_of_the_inbox_leaves_the_panel_its_analysis_kept(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    # Owner request 2026-12-03: a mail deleted in the Tools leaves the analysed mails at once.
    owner = await analysis_owner(async_engine, committed_user_ids)
    trashed = await analysis_row(
        async_engine, owner, "m1", status=MailAnalysisStatus.READY, analysis_encrypted="record"
    )
    elsewhere = await analysis_row(async_engine, owner, "m1", source=OUTLOOK)

    await apply_inbox_moves(_moves(owner, left=("m1",)))
    first = await stored_row(async_engine, trashed)
    await apply_inbox_moves(_moves(owner, left=("m1",)))

    # Gone from the panel at once, as a read not finding it would say; its words kept, so a
    # mail brought back into the inbox is given back as it was.
    row = await stored_row(async_engine, trashed)
    assert first.left_at is not None and row.left_at == first.left_at, "said once"
    assert (row.status, row.header_encrypted, row.analysis_encrypted) == (
        MailAnalysisStatus.READY,
        "sealed",
        "record",
    )
    # Another mailbox's mail of the same id is no mail of this one.
    assert (await stored_row(async_engine, elsewhere)).left_at is None

    await apply_inbox_moves(_moves(owner, back=("m1",)))

    assert (await stored_row(async_engine, trashed)).left_at is None


@pytest.mark.asyncio
async def test_a_label_put_by_lias_hand_settles_the_label_proposed(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    """A mail the person labelled through LIA needs no proposal any more (owner, 2026-12-12)."""
    from src.domains.mail_analysis.record import (
        AnalysisRecord,
        RecordedLabel,
        open_record,
        seal_record,
    )

    owner = await analysis_owner(async_engine, committed_user_ids)
    proposed = seal_record(
        AnalysisRecord(
            summary="Ta facture de novembre.",
            label=RecordedLabel(kind="label", ref="Label_1", name="Factures"),
        )
    )
    labelled = await analysis_row(
        async_engine, owner, "m1", status=MailAnalysisStatus.READY, analysis_encrypted=proposed
    )
    untouched = await analysis_row(
        async_engine, owner, "m2", status=MailAnalysisStatus.READY, analysis_encrypted=proposed
    )
    elsewhere = await analysis_row(
        async_engine, owner, "m1", source=OUTLOOK, analysis_encrypted=proposed
    )

    await apply_inbox_moves(_moves(owner, labelled=("m1",)))

    settled = open_record((await stored_row(async_engine, labelled)).analysis_encrypted or "")
    assert settled is not None
    # The proposal is settled; every other word of the analysis is kept, and the mail stays.
    assert (settled.label, settled.summary) == (None, "Ta facture de novembre.")
    assert (await stored_row(async_engine, labelled)).left_at is None
    for other in (untouched, elsewhere):
        kept = open_record((await stored_row(async_engine, other)).analysis_encrypted or "")
        assert kept is not None and kept.label is not None


@pytest.mark.asyncio
async def test_a_mail_removed_keeps_no_words_and_only_a_failed_one_is_retried(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    held = await analysis_row(
        async_engine,
        owner,
        "m1",
        claim_token=uuid4(),
        claimed_at=datetime.now(UTC),
        analysis_encrypted="record",
    )
    failed = await analysis_row(
        async_engine, owner, "m2", status=MailAnalysisStatus.FAILED, attempts=4, error_code="x"
    )
    ready = await analysis_row(async_engine, owner, "m3", status=MailAnalysisStatus.READY)

    async with get_db_context() as db:
        service = MailAnalysisService(db)
        assert await service.dismiss(owner, [held, held]) == [held]
        await service.retry(owner, failed)
    with pytest.raises(UnprocessableEntityError):
        async with get_db_context() as db:
            await MailAnalysisService(db).retry(owner, ready)

    removed = await stored_row(async_engine, held)
    assert (removed.status, removed.header_encrypted, removed.analysis_encrypted) == (
        MailAnalysisStatus.DISMISSED,
        None,
        None,
    )
    assert removed.claim_token is None, "a run holding it writes nothing more"
    again = await stored_row(async_engine, failed)
    assert (again.status, again.attempts, again.error_code) == (MailAnalysisStatus.PENDING, 0, None)


@pytest.mark.asyncio
async def test_a_category_is_one_mail_s_or_remembered_its_sender_s_rule(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    header = seal_header(
        MailHeader(sender_name="Shop", sender_address="news@shop.example", subject="Sale")
    )
    first = await analysis_row(
        async_engine, owner, "m1", sender_digest="s" * 64, header_encrypted=header
    )
    second = await analysis_row(
        async_engine,
        owner,
        "m2",
        sender_digest="s" * 64,
        header_encrypted=header,
        status=MailAnalysisStatus.READY,
    )
    awaiting_brief = await analysis_row(
        async_engine,
        owner,
        "m4",
        sender_digest="s" * 64,
        header_encrypted=header,
        status=MailAnalysisStatus.SORTED,
        analysis_encrypted="sort",
    )
    held = await analysis_row(
        async_engine,
        owner,
        "m5",
        sender_digest="s" * 64,
        header_encrypted=header,
        claim_token=uuid4(),
        claimed_at=datetime.now(UTC),
    )
    other = await analysis_row(async_engine, owner, "m3", sender_digest="t" * 64)

    async with get_db_context() as db:
        await MailAnalysisService(db).correct(
            owner, other, MailAnalysisCorrection(category=MailCategory.URGENT)
        )
        await MailAnalysisService(db).correct(
            owner, first, MailAnalysisCorrection(category=MailCategory.NOISE, remember=True)
        )

    assert (await stored_row(async_engine, other)).person_category is MailCategory.URGENT
    for row_id in (first, second, awaiting_brief, held):
        assert (await stored_row(async_engine, row_id)).person_category is MailCategory.NOISE
    # A sender called noise: no mail of theirs a run does not hold is sent to a model again —
    # neither one awaiting its sort, nor one awaiting its brief (its sort kept, already paid).
    assert (await stored_row(async_engine, first)).status is MailAnalysisStatus.READY
    briefless = await stored_row(async_engine, awaiting_brief)
    assert (briefless.status, briefless.analysis_encrypted) == (MailAnalysisStatus.READY, "sort")
    # The one a run holds is the run's to settle (its writes are conditioned on its claim).
    assert (await stored_row(async_engine, held)).status is MailAnalysisStatus.PENDING
    async with get_db_context() as db:
        (rule,) = await MailAnalysisService(db).rules_of(owner)
    assert (rule.sender_address, rule.category) == ("news@shop.example", MailCategory.NOISE)
    async with AsyncSession(async_engine) as db:
        stored = await db.get(MailAnalysisSenderRule, rule.id)
        assert stored is not None and decrypt_data(stored.sender_encrypted) == "news@shop.example"


@pytest.mark.asyncio
async def test_another_person_s_row_or_rule_is_not_found(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    owner = await analysis_owner(async_engine, committed_user_ids)
    stranger = await analysis_owner(async_engine, committed_user_ids)
    row_id = await analysis_row(async_engine, owner, "m1")
    rule_id = uuid4()
    async with AsyncSession(async_engine) as db:
        db.add(
            MailAnalysisSenderRule(
                id=rule_id,
                user_id=owner,
                sender_digest="s" * 64,
                sender_encrypted="x",
                category=MailCategory.NOISE,
            )
        )
        await db.commit()

    # A selection acts on the person's own rows alone: another's is no row of theirs.
    async with get_db_context() as db:
        service = MailAnalysisService(db)
        assert await service.dismiss(stranger, [row_id]) == []
    # A move in another person's mailbox leaves none of theirs, whatever its ids.
    await apply_inbox_moves(_moves(stranger, left=("m1",)))
    assert (await stored_row(async_engine, row_id)).left_at is None
    for act in (
        lambda service: service.retry(stranger, row_id),
        lambda service: service.correct(
            stranger, row_id, MailAnalysisCorrection(category=MailCategory.URGENT)
        ),
        lambda service: service.delete_rule(stranger, rule_id),
    ):
        with pytest.raises(ResourceNotFoundError):
            async with get_db_context() as db:
                await act(MailAnalysisService(db))
    assert (await stored_row(async_engine, row_id)).status is MailAnalysisStatus.PENDING


@pytest.mark.asyncio
async def test_a_mail_is_priced_at_what_analysed_mails_cost_lately(
    async_engine: AsyncEngine, committed_user_ids: list[UUID]
) -> None:
    now = datetime.now(UTC)
    owner = await commit_owner(async_engine, committed_user_ids)
    newcomer = await commit_owner(async_engine, committed_user_ids)
    # The instance's history may hold other tests' rows: the person's own is read first.
    await billed(async_engine, owner, SORT_NODE, "0.0010", now - timedelta(days=1))
    await billed(async_engine, owner, SORT_NODE, "0.0010", now - timedelta(days=2))
    await billed(async_engine, owner, BRIEF_NODE, "0.0020", now - timedelta(days=2))
    await billed(async_engine, owner, SORT_NODE, "9.0", now - timedelta(days=90))

    assert await cost_per_mail(owner, now=now) == pytest.approx(0.002)
    # With none of their own, the instance's lately; it holds at least the owner's.
    assert await cost_per_mail(newcomer, now=now) is not None


@pytest.mark.asyncio
async def test_the_settings_say_the_person_s_switches_and_whether_it_is_offered(
    async_engine: AsyncEngine, committed_user_ids: list[UUID], monkeypatch: pytest.MonkeyPatch
) -> None:
    # The settings' door (L10c): the same switches as the panel's dialog, no mailbox opened.
    on = await analysis_owner(async_engine, committed_user_ids, attachment_text_enabled=False)
    never = await commit_owner(async_engine, committed_user_ids)
    monkeypatch.setattr(service_module, "analysis_available", AsyncMock(return_value=True))

    async with get_db_context() as db:
        said = await MailAnalysisService(db).read_settings(on)
        untouched = await MailAnalysisService(db).read_settings(never)

    assert (said.available, said.enabled, said.attachment_text_enabled) == (True, True, False)
    # Never asked: off, and a document's text read as the panel says it by default.
    assert (untouched.available, untouched.enabled, untouched.attachment_text_enabled) == (
        True,
        False,
        True,
    )
    # Reading writes nothing: the person who never asked still has no row.
    async with AsyncSession(async_engine) as db:
        assert await db.get(MailAnalysisPreferences, never) is None

    # The operator's switch off: said, the person's own choice kept as their record.
    monkeypatch.setattr(service_module, "analysis_available", AsyncMock(return_value=False))
    async with get_db_context() as db:
        withdrawn = await MailAnalysisService(db).read_settings(on)
    assert (withdrawn.available, withdrawn.enabled) == (False, True)
