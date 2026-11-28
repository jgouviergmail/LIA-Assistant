"""Keeping an answer, listing what was kept, letting it go (ADR-282).

A bookmark is a COPY taken at the click — the answer, the request that
produced it, the answer's date — so it survives the conversation. The service
owns the four refusals (not the caller's, nothing to keep, the cap, unknown
id) and the one idempotence the bubble's toggle relies on.

Since the 2026-09-16 design (part A) a kept answer is also PROJECTED into the
person's « Kept answers » knowledge space: the projection is scheduled after
the commit that created the row, and discarded inside the transaction that
removes it (``bookmarks/indexing.py``).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING
from uuid import UUID

import structlog
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.config import settings
from src.core.constants import PROACTIVE_MESSAGE_TYPE_PREFIX
from src.core.field_names import FIELD_RUN_ID
from src.core.i18n import resolve_language
from src.domains.bookmarks.errors import (
    raise_bookmark_limit_reached,
    raise_bookmark_not_found,
    raise_bookmark_nothing_to_keep,
)
from src.domains.bookmarks.indexing import cleanup_index, discard_index, index_bookmark
from src.domains.bookmarks.models import MessageBookmark
from src.domains.bookmarks.queries import BookmarkFilters
from src.domains.bookmarks.repository import BookmarkRepository
from src.domains.chat.models import MessageTokenSummary
from src.domains.chat.repository import ChatRepository
from src.domains.conversations.models import ConversationMessage
from src.infrastructure.async_utils import safe_fire_and_forget

if TYPE_CHECKING:
    from src.domains.rag_spaces.models import RAGDocument

logger = structlog.get_logger(__name__)


def _answers_no_request(message: ConversationMessage) -> bool:
    """Whether the message is a notification LIA sent on its own initiative.

    The person's last words before a notification did not produce it, so a
    bookmark of it keeps no request rather than a wrong one.

    Args:
        message: The assistant message being kept.

    Returns:
        True for a ``proactive_*`` archived type.
    """
    kind = (message.message_metadata or {}).get("type", "")
    return isinstance(kind, str) and kind.startswith(PROACTIVE_MESSAGE_TYPE_PREFIX)


def _run_id_of(message: ConversationMessage) -> str | None:
    """The run id the answer was archived with — the chat's join key to its cost.

    Args:
        message: The assistant message being kept.

    Returns:
        The run id, or None when the message carries none (or not a string).
    """
    run_id = (message.message_metadata or {}).get(FIELD_RUN_ID)
    return run_id if isinstance(run_id, str) and run_id else None


def enqueue_bookmark_index(bookmark_id: UUID) -> None:
    """Use the existing durable reconciliation/index lifecycle after a known keep."""
    safe_fire_and_forget(index_bookmark(bookmark_id), name=f"bookmark_index_{bookmark_id}")


class BookmarkService:
    """Service for the answers a person keeps.

    Args:
        db: Async session; the service commits its own writes.
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repository = BookmarkRepository(db)

    async def keep(
        self, user_id: UUID, message_id: UUID, *, language: str | None = None, commit: bool = True
    ) -> tuple[MessageBookmark, bool]:
        """Keep one assistant answer.

        Idempotent: the toggle asks for a STATE, so a message already kept
        returns its bookmark — even at the cap, which bounds new rows only.

        Args:
            user_id: The caller.
            message_id: The archived assistant message the bubble carries.
            language: The caller's language, for the translated refusals.
            commit: False stages the copy only; the caller owns commit and post-ack indexing.

        Returns:
            The bookmark, and whether this call created it.

        Raises:
            ResourceNotFoundError: The message is not the caller's, not the
                assistant's, or hidden — one answer for all three.
            ValidationError: The answer carries no text.
            BookmarkLimitReachedError: The account keeps as many as it may.
        """
        language = resolve_language(language)
        await self.repository.lock_keep_owner(user_id)
        existing = await self.repository.get_by_message(user_id, message_id)
        if existing is not None:
            return existing, False

        copy = await self.copy_owned_answer(user_id, message_id, language=language)
        cap = settings.bookmarks_max_per_user
        if await self.repository.count_for_user(user_id) >= cap:
            raise_bookmark_limit_reached(cap, language)

        try:
            bookmark = await self.repository.add(copy)
            if not commit:
                return bookmark, True
            await self.db.commit()
        except IntegrityError:
            if not commit:
                raise
            # Two clicks in flight for one message: the partial unique index
            # let exactly one row through, and the toggle asked for a state —
            # the row the other click wrote IS that state.
            await self.db.rollback()
            existing = await self.repository.get_by_message(user_id, message_id)
            if existing is None:
                raise
            return existing, False
        logger.info(
            "bookmark_kept",
            user_id=str(user_id),
            bookmark_id=str(bookmark.id),
            message_id=str(message_id),
            has_request=bookmark.request_content is not None,
        )
        # The projection rides the commit that created the row — a bookmark
        # that already existed was projected when it was kept.
        enqueue_bookmark_index(bookmark.id)
        return bookmark, True

    async def copy_owned_answer(
        self, user_id: UUID, message_id: UUID, *, language: str | None = None
    ) -> MessageBookmark:
        """Observe the exact visible answer/request copy without saving or scheduling work."""
        language = resolve_language(language)
        message = await self.repository.owned_assistant_message(user_id, message_id)
        if message is None:
            raise_bookmark_not_found(message_id)
        if not (message.content or "").strip():
            raise_bookmark_nothing_to_keep(language)

        request = (
            None
            if _answers_no_request(message)
            else (await self.repository.preceding_user_message(message))
        )
        return MessageBookmark(
            user_id=user_id,
            message_id=message.id,
            conversation_id=message.conversation_id,
            content=message.content,
            request_content=request.content if request is not None else None,
            answered_at=message.created_at,
            run_id=_run_id_of(message),
        )

    async def list_page(
        self, user_id: UUID, filters: BookmarkFilters
    ) -> tuple[Sequence[MessageBookmark], int]:
        """One page of the account's bookmarks and the exact total behind it.

        Args:
            user_id: Whose bookmarks.
            filters: What they are narrowed to.

        Returns:
            The rows and the count over the whole filtered set.
        """
        return await self.repository.list_page(user_id, filters)

    async def documents_of(self, bookmarks: Sequence[MessageBookmark]) -> dict[UUID, RAGDocument]:
        """The projection rows of a page — ONE query, keyed by document id.

        Args:
            bookmarks: The rows a response describes.

        Returns:
            ``document_id → rag_documents row`` for the links that resolve.
        """
        return await self.repository.documents_of(bookmarks)

    async def answer_costs_of(
        self, bookmarks: Sequence[MessageBookmark]
    ) -> dict[str, MessageTokenSummary]:
        """The turn summaries of a page — ONE query, keyed by run id.

        Read through the chat repository's own batched lookup: the row the
        chat bubble reads is the row the bookmark shows.

        Args:
            bookmarks: The rows a response describes.

        Returns:
            ``run_id → message_token_summary row`` for the turns that left one.
        """
        run_ids = sorted({row.run_id for row in bookmarks if row.run_id})
        references = {(row.run_id, row.user_id) for row in bookmarks if row.run_id}
        summaries = await ChatRepository(self.db).get_token_summaries_by_run_ids(run_ids)
        return {
            run: summary
            for run, summary in summaries.items()
            if (run, summary.user_id) in references
        }

    async def attached_message_ids(self, user_id: UUID) -> dict[UUID, UUID]:
        """What every bubble needs to draw its toggle: ``message_id → bookmark_id``.

        Args:
            user_id: The account.

        Returns:
            The map, for bookmarks still attached to a message.
        """
        return await self.repository.attached_message_ids(user_id)

    async def remove(self, user_id: UUID, bookmark_id: UUID, *, commit: bool = True) -> UUID | None:
        """Delete one bookmark the account owns.

        Args:
            user_id: The caller.
            bookmark_id: The bookmark.

        Raises:
            ResourceNotFoundError: Unknown, or somebody else's.
        """
        await self.repository.lock_keep_owner(user_id)
        bookmark = await self.repository.get_for_user(user_id, bookmark_id)
        if bookmark is None:
            raise_bookmark_not_found(bookmark_id)
        retirement = await self._delete_with_projection(bookmark, commit=commit)
        if commit:
            logger.info("bookmark_removed", user_id=str(user_id), bookmark_id=str(bookmark_id))
        return retirement

    async def remove_by_message(self, user_id: UUID, message_id: UUID) -> bool:
        """The bubble's second click: drop the bookmark taken from one message.

        Args:
            user_id: The caller.
            message_id: The archived message.

        Returns:
            True when a bookmark went, False when none was attached — the
            caller reports what happened rather than assuming.
        """
        await self.repository.lock_keep_owner(user_id)
        bookmark = await self.repository.get_by_message(user_id, message_id)
        if bookmark is None:
            return False
        await self._delete_with_projection(bookmark)
        logger.info("bookmark_removed_by_message", user_id=str(user_id), message_id=str(message_id))
        return True

    async def _delete_with_projection(
        self, bookmark: MessageBookmark, *, commit: bool = True
    ) -> UUID | None:
        """Delete the projection and the row in ONE commit, then the stored file.

        The chunks and the document row go in the same transaction as the
        bookmark. Its exact file retirement survives an interrupted caller
        and the maintenance worker resumes any incomplete physical cleanup.

        Args:
            bookmark: The row to remove.
        """
        retirement = await discard_index(self.db, bookmark)
        await self.repository.delete(bookmark)
        if not commit:
            await self.db.flush()
            return retirement
        await self.db.commit()
        await cleanup_index(retirement)
        return None
