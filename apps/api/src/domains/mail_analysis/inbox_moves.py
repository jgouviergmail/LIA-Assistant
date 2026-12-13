"""What the person did to the inbox through LIA, applied to the analysis at once (owner 2026-12-03).

« When I delete a mail in Tools › Mail, it must leave the analysed mails »: a mail that left the
inbox — deleted, archived, moved, reported as spam — leaves the panel at once, its analysis kept
as a read not finding it keeps it (``mark_left``), and a mail brought back is given back as it was
(``bring_back``) where the provider kept its id — Gmail does; Graph and IMAP give a moved mail a
new id, so the analysis meets a new mail there, as its next read always did. The next read of
the mailbox would say the same thing; this only makes it immediate. A mail given a label of the
person's own through LIA stays, its label proposal settled (``settle_labels``, owner request
2026-12-12), and a label or folder of theirs made, renamed or deleted through LIA forgets the
listing kept of that mailbox (``labels_cache``): the next sort reads them again. Installed on the
shared seam (``domains/shared/inbox_moves``) with the analysis' routes.
"""

from __future__ import annotations

from datetime import UTC, datetime

import structlog

from src.domains.connectors.models import ConnectorType
from src.domains.mail_analysis.labels_cache import forget_labels
from src.domains.mail_analysis.repository import MailAnalysisItemRepository
from src.domains.mail_analysis.source import MailSource
from src.domains.shared.inbox_moves import InboxMoves
from src.infrastructure.database.session import get_db_context

logger = structlog.get_logger(__name__)


async def apply_inbox_moves(moves: InboxMoves) -> None:
    """Leave the rows of the mails that left the inbox, give back those that came into it,
    settle the label proposed for those given one, and forget the listing of the person's labels
    kept of that mailbox when one was made, renamed or deleted.

    Args:
        moves: What one act did to the inbox of one mailbox.

    Raises:
        ValueError: The mailbox names no connector LIA knows (the seam says it, never the act).
    """
    source = MailSource(provider=ConnectorType(moves.provider), binding=moves.binding)
    if moves.labels_changed:
        await forget_labels(moves.user_id, source)
    if not (moves.left or moves.back or moves.labelled):
        return
    now = datetime.now(UTC)
    async with get_db_context() as db:
        items = MailAnalysisItemRepository(db)
        left = await items.mark_left(moves.user_id, source, moves.left, now=now)
        back = await items.bring_back(moves.user_id, source, moves.back, now=now)
        filed = await items.settle_labels(moves.user_id, source, moves.labelled, now=now)
    if left or back or filed:
        # Facts only (ADR-317): how many rows, never a mail.
        logger.info("mail_analysis_inbox_moved", left=left, back=back, filed=filed)


__all__ = ["apply_inbox_moves"]
