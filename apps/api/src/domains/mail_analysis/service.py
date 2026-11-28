"""What a person changes of their inbox analysis: the switch, a mail removed, a category given.

Every act here is the person's own, by hand (ADR-369): no model runs and no register row is
filed. Turning the analysis on — refused while the instance does not offer it; turning it off
never is — starts it on THAT day in the person's zone — or where it started before, a pause
kept — and asks a read of the mailbox at once; the whole inbox is
an explicit request, after its count and cost were shown. A mail removed keeps no words and
is never analysed again while its mail stays in the inbox; a mail put in the trash leaves the
panel at once, its analysis kept for the read that may find it back. A category given to one mail is
that mail's; given « for its sender », it is a rule every mail of that sender takes, now and
to come — a sender called noise is never sent to a model again. Every row and rule is read
through its owner (404 for another person's, as for none).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from uuid import UUID

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.exceptions import raise_unprocessable_entity
from src.core.security.utils import decrypt_data, encrypt_data
from src.core.time_utils import resolve_user_timezone
from src.domains.feature_switches.guard import require_capability
from src.domains.feature_switches.registry import PlatformCapability
from src.domains.mail_analysis.availability import analysis_available
from src.domains.mail_analysis.preferences_repository import MailAnalysisPreferencesRepository
from src.domains.mail_analysis.privacy import open_header
from src.domains.mail_analysis.repository import (
    MailAnalysisItemRepository,
    MailAnalysisSenderRuleRepository,
)
from src.domains.mail_analysis.schemas import (
    MailAnalysisCorrection,
    MailAnalysisRuleOut,
    MailAnalysisSettingsOut,
    MailAnalysisSettingsUpdate,
)
from src.domains.mail_analysis.vocabulary import MailAnalysisStatus
from src.domains.users.models import User

logger = structlog.get_logger(__name__)

#: The codes a refused act answers with (the screen words them).
NOT_ENABLED = "mail_analysis_not_enabled"
NOT_FAILED = "mail_analysis_not_failed"
SENDER_UNKNOWN = "mail_analysis_sender_unknown"

#: The guarded routes' own refusal, for the one act of the settings that starts something.
_REQUIRE_ANALYSIS = require_capability(PlatformCapability.MAIL_ANALYSIS)


class MailAnalysisService:
    """The person's acts on their analysis, on one session."""

    def __init__(self, db: AsyncSession) -> None:
        """Bind the repositories to the request's session.

        Args:
            db: The session, owned by the caller.
        """
        self.db = db
        self.preferences = MailAnalysisPreferencesRepository(db)
        self.items = MailAnalysisItemRepository(db)
        self.rules = MailAnalysisSenderRuleRepository(db)

    async def read_settings(self, user_id: UUID) -> MailAnalysisSettingsOut:
        """The person's switches, as the panel's dialog shows them — read, never written.

        Args:
            user_id: The person.

        Returns:
            Whether the instance offers the analysis, and the person's two switches (a person
            who never asked: off, a document's text read, as the panel says it).
        """
        row = await self.preferences.of(user_id)
        return MailAnalysisSettingsOut(
            available=await analysis_available(),
            enabled=bool(row and row.enabled),
            attachment_text_enabled=row.attachment_text_enabled if row else True,
        )

    async def update_settings(self, user: User, change: MailAnalysisSettingsUpdate) -> None:
        """Turn the analysis on or off, or choose whether a document's text is read.

        Args:
            user: The person.
            change: What they change; a field left out is kept.

        Raises:
            AuthorizationError: Turning it on while the instance does not offer it.
        """
        now = datetime.now(UTC)
        row = await self.preferences.locked(user.id)
        if change.enabled is True and not row.enabled:
            # Starting is the capability; stopping never is (ADR-280).
            await _REQUIRE_ANALYSIS()
            # Where it started before stays the start (a pause is no new beginning).
            row.since_on = row.since_on or now.astimezone(resolve_user_timezone(user)).date()
            row.sync_requested_at = now
            # Turned on again, it runs: a stop said before it was turned off is over.
            row.stopped_at = None
        if change.enabled is not None:
            row.enabled = change.enabled
        if change.attachment_text_enabled is not None:
            row.attachment_text_enabled = change.attachment_text_enabled
        row.updated_at = now
        await self.db.flush()
        logger.info(
            "mail_analysis_settings_changed",
            enabled=row.enabled,
            attachment_text_enabled=row.attachment_text_enabled,
        )

    async def stop(self, user_id: UUID) -> None:
        """Stop the analysis under way: each mail being analysed is finished, no other is
        taken until the person resumes it; the mailbox is still read. Always possible: stopping
        is not the capability (ADR-280); stopping what is not running changes nothing."""
        stopped = await self.preferences.stop(user_id, now=datetime.now(UTC))
        logger.info("mail_analysis_stopped", changed=stopped)

    async def resume(self, user_id: UUID) -> None:
        """Resume an analysis the person stopped, its mailbox read now.

        Raises:
            AuthorizationError: The instance does not offer the analysis now.
            UnprocessableEntityError: The analysis is off.
        """
        await _REQUIRE_ANALYSIS()
        now = datetime.now(UTC)
        if not await self.preferences.resume(user_id, now=now):
            preferences = await self.preferences.of(user_id)
            if preferences is None or not preferences.enabled:
                raise_unprocessable_entity(NOT_ENABLED, reason=NOT_ENABLED)
        logger.info("mail_analysis_resumed")

    async def request_read(self, user_id: UUID) -> None:
        """Ask a read of the mailbox now (the panel opened): the next sweep makes it.

        Raises:
            UnprocessableEntityError: The analysis is off.
        """
        if not await self.preferences.request_read(user_id, now=datetime.now(UTC)):
            raise_unprocessable_entity(NOT_ENABLED, reason=NOT_ENABLED)

    async def ask_whole_inbox(self, user_id: UUID, *, again: bool = False) -> None:
        """Ask for the whole inbox — its newest mails, up to the bound — read and analysed; with
        ``again``, every mail analysed already sorted again too (a complete re-analysis).

        Args:
            user_id: The person.
            again: Analyse again what was analysed — never what the person set apart from any
                model (removed, called noise) nor a mail answered: the first analysis' rules.

        Raises:
            UnprocessableEntityError: The analysis is off.
        """
        now = datetime.now(UTC)
        if not await self.preferences.ask_whole_inbox(user_id, now=now):
            raise_unprocessable_entity(NOT_ENABLED, reason=NOT_ENABLED)
        if again:
            made_due = await self.items.reanalyse(user_id, now=now)
            logger.info("mail_analysis_reanalysis_asked", rows=made_due)

    async def dismiss(self, user_id: UUID, row_ids: Sequence[UUID]) -> list[UUID]:
        """Remove mails from the analysis (see the module): a row's gesture, or a section's.

        Args:
            user_id: The person.
            row_ids: The rows asked; another person's is no row of theirs, and changes nothing.

        Returns:
            The rows removed, once each.
        """
        now = datetime.now(UTC)
        rows = await self.items.owned_rows(user_id, row_ids)
        for row in rows:
            await self.items.dismiss(row, now=now)
        return [row.id for row in rows]

    async def left(self, user_id: UUID, row_ids: Sequence[UUID]) -> list[UUID]:
        """Say mails the person put in the trash left the inbox: their rows leave the panel at
        once, as a read not finding them would say, their analyses kept — a mail taken back out
        of the trash is given back as it was by the next read.

        Args:
            user_id: The person.
            row_ids: The rows asked; another person's is no row of theirs, and changes nothing.

        Returns:
            The rows that left (a row already gone is said again, unchanged).
        """
        now = datetime.now(UTC)
        rows = await self.items.owned_rows(user_id, row_ids)
        for row in rows:
            if row.left_at is None:
                row.left_at = now
                row.updated_at = now
        await self.db.flush()
        return [row.id for row in rows]

    async def retry(self, user_id: UUID, row_id: UUID) -> None:
        """Analyse again a mail whose analysis failed.

        Raises:
            ResourceNotFoundError: No such row of this person's.
            UnprocessableEntityError: Its analysis did not fail.
        """
        row = await self.items.owned(user_id, row_id, lock=True)
        if row.status is not MailAnalysisStatus.FAILED:
            raise_unprocessable_entity(NOT_FAILED, reason=NOT_FAILED)
        await self.items.retry(row, now=datetime.now(UTC))

    async def correct(
        self, user_id: UUID, row_id: UUID, correction: MailAnalysisCorrection
    ) -> None:
        """Give a mail a category — for its sender too, when asked (see the module).

        Raises:
            ResourceNotFoundError: No such row of this person's.
            UnprocessableEntityError: The sender cannot be read (a rule names an address).
        """
        now = datetime.now(UTC)
        row = await self.items.owned(user_id, row_id, lock=True)
        if not correction.remember:
            row.person_category = correction.category
            row.updated_at = now
            await self.db.flush()
            return
        address = _sender_address(row.header_encrypted)
        if not address:
            raise_unprocessable_entity(SENDER_UNKNOWN, reason=SENDER_UNKNOWN)
        await self.rules.put(
            user_id, row.sender_digest, encrypt_data(address), correction.category, now=now
        )
        await self.items.categorise_sender(user_id, row.sender_digest, correction.category, now=now)

    async def rules_of(self, user_id: UUID) -> list[MailAnalysisRuleOut]:
        """The categories the person gave senders, the newest first."""
        rules = await self.rules.listed(user_id)
        return [
            MailAnalysisRuleOut(
                id=rule.id,
                sender_address=_decrypted(rule.sender_encrypted),
                category=rule.category,
                created_at=rule.created_at,
            )
            for rule in rules
        ]

    async def delete_rule(self, user_id: UUID, rule_id: UUID) -> None:
        """Forget a rule; the mails it gave a category keep it.

        Raises:
            ResourceNotFoundError: No such rule of this person's.
        """
        await self.rules.remove(user_id, rule_id)


def _sender_address(sealed: str | None) -> str:
    """The address a row's header holds, or "" when it holds none it can read."""
    if not sealed:
        return ""
    try:
        return open_header(sealed).sender_address.strip()
    except ValueError as failure:
        # Facts only (ADR-317): the value holds a third party's words.
        logger.warning("mail_analysis_header_unreadable", error_type=type(failure).__name__)
        return ""


def _decrypted(sealed: str) -> str:
    try:
        return decrypt_data(sealed)
    except ValueError as failure:
        logger.warning("mail_analysis_rule_unreadable", error_type=type(failure).__name__)
        return ""


__all__ = ["NOT_ENABLED", "NOT_FAILED", "SENDER_UNKNOWN", "MailAnalysisService"]
