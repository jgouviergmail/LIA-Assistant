"""
Service for admin broadcast messages.

Handles sending broadcast messages to all active users via:
- SSE (Server-Sent Events) for real-time delivery
- FCM (Firebase Cloud Messaging) for push notifications

Messages are automatically translated to each user's preferred language.
"""

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from uuid import UUID

import structlog
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.constants import MAX_UNREAD_BROADCASTS, NTFY_BROADCAST_CONCURRENCY
from src.core.exceptions import raise_invalid_input
from src.core.exceptions_domains import raise_usage_limit_exceeded
from src.core.i18n import _, get_language_name, normalize_language, resolve_language
from src.core.i18n_types import Language
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.notifications.models import AdminBroadcast
from src.domains.notifications.ntfy_delivery import (
    NtfyNotice,
    click_url,
    deliver,
    ntfy_available,
)
from src.domains.notifications.ntfy_repository import NtfySubscriptionRepository, NtfyTarget
from src.domains.notifications.repository import BroadcastRepository
from src.domains.notifications.schemas import BroadcastInfo
from src.domains.notifications.service import FCMNotificationService
from src.domains.usage_limits.instance_spend import (
    is_instance_spend_blocked,
    record_instance_llm_call,
)
from src.domains.users.repository import UserRepository
from src.infrastructure.cache.redis import get_redis_cache
from src.infrastructure.cache.user_channel import ChannelNotice, user_notifications_channel
from src.infrastructure.llm import get_llm
from src.infrastructure.llm.answer_text import required_answer
from src.infrastructure.llm.usage_metadata import model_name_of

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel

logger = structlog.get_logger(__name__)


@dataclass
class BroadcastResult:
    """Result of sending a broadcast message."""

    success: bool
    broadcast_id: UUID
    total_users: int
    fcm_sent: int
    fcm_failed: int


class BroadcastService:
    """
    Service for admin broadcast operations.

    Handles:
    - Sending broadcasts to all active users
    - Automatic message translation to user's preferred language
    - SSE real-time delivery
    - FCM push notifications (batch)
    - Tracking read receipts
    """

    def __init__(self, db: AsyncSession) -> None:
        """
        Initialize broadcast service.

        Args:
            db: SQLAlchemy async session
        """
        self.db = db
        self.broadcast_repo = BroadcastRepository(db)
        self.user_repo = UserRepository(db)
        self.fcm_service = FCMNotificationService(db)

    async def send_broadcast(
        self,
        message: str,
        admin_user_id: UUID,
        expires_in_days: int | None = None,
        source_language: str | None = None,
        user_ids: list[UUID] | None = None,
    ) -> BroadcastResult:
        """
        Send a broadcast message to users.

        Flow:
        1. Resolve the addressed users grouped by language (all or selected),
           and their device tokens — every read before any network call
        2. Create the broadcast record WITH its audience (Archive-First)
        3. Translate message to each language
        4. Send SSE + FCM to each language group with translated message
        5. Update stats

        The audience is resolved BEFORE the row is written (ADR-312): a targeted
        broadcast stored without its recipients was served to every account by
        the unread listing, and a selection addressing nobody (an empty list,
        or only inactive accounts) is refused rather than sent to everyone.

        Args:
            message: The broadcast message content
            admin_user_id: Admin user ID who is sending
            expires_in_days: Optional expiration in days (null = never)
            source_language: Language of the original message; the declared
                one — the sending admin's own — when absent (ADR-323). Stored
                with the broadcast: a late read translates from it.
            user_ids: Accounts to target; None = all active users

        Returns:
            BroadcastResult with delivery stats

        Raises:
            ValidationError: A selection that addresses no active account.
        """
        source_language = resolve_language(source_language)
        expires_at = None
        if expires_in_days:
            expires_at = datetime.now(UTC) + timedelta(days=expires_in_days)

        is_targeted = user_ids is not None
        users_by_language = await self._resolve_audience(user_ids)
        addressed = [user_id for group in users_by_language.values() for user_id in group]
        total_users = len(addressed)
        tokens_by_language = await self._tokens_by_language(users_by_language)
        ntfy_by_language = await self._ntfy_targets_by_language(users_by_language)

        # Create broadcast (Archive-First: persist, audience included, before sending)
        broadcast = await self.broadcast_repo.create_broadcast(
            message=message,
            sent_by=admin_user_id,
            expires_at=expires_at,
            recipient_ids=addressed if is_targeted else None,
            source_language=source_language,
        )
        await self.db.commit()

        logger.info(
            "broadcast_created",
            broadcast_id=str(broadcast.id),
            admin_user_id=str(admin_user_id),
            expires_at=expires_at.isoformat() if expires_at else None,
            is_targeted=is_targeted,
            target_user_count=total_users if is_targeted else None,
        )

        logger.info(
            "broadcast_sending",
            broadcast_id=str(broadcast.id),
            total_users=total_users,
            languages=list(users_by_language.keys()),
        )

        # Translate message to each target language
        translations = await self._translate_to_languages(
            message=message,
            source_language=source_language,
            target_languages=[lang for lang in users_by_language if lang != source_language],
        )

        await self._persist_translations(broadcast.id, message, translations)
        translations[source_language] = message  # Add original message

        # Send SSE + FCM to each language group
        fcm_sent, fcm_failed = await self._broadcast_to_users_by_language(
            users_by_language=users_by_language,
            tokens_by_language=tokens_by_language,
            ntfy_by_language=ntfy_by_language,
            broadcast_id=broadcast.id,
            translations=translations,
        )

        # Update stats
        await self.broadcast_repo.update_stats(
            broadcast_id=broadcast.id,
            total_recipients=total_users,
            fcm_sent=fcm_sent,
            fcm_failed=fcm_failed,
        )
        await self.db.commit()

        logger.info(
            "broadcast_sent",
            broadcast_id=str(broadcast.id),
            total_users=total_users,
            fcm_sent=fcm_sent,
            fcm_failed=fcm_failed,
        )

        return BroadcastResult(
            success=True,
            broadcast_id=broadcast.id,
            total_users=total_users,
            fcm_sent=fcm_sent,
            fcm_failed=fcm_failed,
        )

    async def _resolve_audience(self, user_ids: list[UUID] | None) -> dict[str, list[UUID]]:
        """The addressed accounts, grouped by language — resolved BEFORE any write.

        A selection addressing no active account (an empty list, or only
        inactive accounts) is refused rather than widened to everyone (ADR-312).

        Args:
            user_ids: Accounts to target; None = all active users.

        Returns:
            ``{language: [user_id, ...]}``.

        Raises:
            ValidationError: A selection that addresses no active account.
        """
        if user_ids is None:
            return await self.user_repo.get_active_users_grouped_by_language()
        users_by_language = await self.user_repo.get_selected_users_grouped_by_language(user_ids)
        if not any(users_by_language.values()):
            raise_invalid_input(
                "None of the selected users is an active account.",
                requested=len(user_ids),
            )
        return users_by_language

    async def _tokens_by_language(
        self, users_by_language: dict[str, list[UUID]]
    ) -> dict[str, list[str]]:
        """Each language group's FCM tokens — every read before any network call.

        Read with the audience (ADR-304), so the commit that writes the
        broadcast ends the only read transaction and nothing stays open while
        the model translates or while Redis and FCM deliver. One query per
        language group, never one per recipient (ADR-312).
        """
        return {
            language: await self.fcm_service.get_active_token_strings(group)
            for language, group in users_by_language.items()
        }

    async def _ntfy_targets_by_language(
        self, users_by_language: dict[str, list[UUID]]
    ) -> dict[str, list[NtfyTarget]]:
        """Each language group's ntfy topics, read with the tokens (ADR-304, ADR-391).

        One query per language group, before the commit that ends the read; nothing when the
        operator switched ntfy off.
        """
        if not await ntfy_available():
            return {}
        repository = NtfySubscriptionRepository(self.db)
        return {
            language: await repository.active_targets(group)
            for language, group in users_by_language.items()
        }

    async def _persist_translations(
        self, broadcast_id: UUID, message: str, translations: dict[str, str]
    ) -> None:
        """Keep the successful translations so later reads cost 0 LLM calls (N-213.2).

        An entry equal to the source message is the fallback of a failed
        translation — never frozen in the cache.
        """
        persistable = {lang: text for lang, text in translations.items() if text != message}
        if persistable:
            await self.broadcast_repo.merge_translations(broadcast_id, persistable)
            await self.db.commit()

    async def _translate_to_languages(
        self,
        message: str,
        source_language: Language,
        target_languages: list[str],
    ) -> dict[str, str]:
        """
        Translate message to multiple target languages.

        Args:
            message: Original message
            source_language: Source language code
            target_languages: List of target language codes

        Returns:
            Dict mapping language code to translated message
        """
        translations: dict[str, str] = {}

        if not target_languages:
            return translations

        # One translation serves every recipient, so charging it to any of
        # them would pick a payer at random among people who did not ask.
        # The deployment pays — and its ceiling is asked first.
        if await is_instance_spend_blocked():
            raise_usage_limit_exceeded(
                limit_name="instance_daily_budget",
                reason="Instance daily spend ceiling reached",
            )

        llm = get_llm("broadcast_translator")
        prompt_template = load_prompt("broadcast_translation_prompt", version="v1")

        for target_lang in target_languages:
            try:
                translated = await self._translate_message(
                    llm=llm,
                    message=message,
                    source_language=source_language,
                    target_language=target_lang,
                    prompt_template=prompt_template,
                )
                translations[target_lang] = translated

                logger.debug(
                    "broadcast_translation_success",
                    source_language=source_language,
                    target_language=target_lang,
                )

            except Exception as e:
                logger.warning(
                    "broadcast_translation_failed",
                    target_language=target_lang,
                    error=str(e),
                    fallback="original_message",
                )
                translations[target_lang] = message

        return translations

    async def _translate_message(
        self,
        llm: BaseChatModel,
        message: str,
        source_language: Language,
        target_language: str,
        prompt_template: str,
    ) -> str:
        """
        Translate a single message using LLM.

        Args:
            llm: LLM instance
            message: Message to translate
            source_language: Source language code
            target_language: Target language code
            prompt_template: System prompt template

        Returns:
            Translated message

        Raises:
            NoFinishedAnswer: The translation was declined, cut or empty: the caller
                sends the original.
        """
        source_name = get_language_name(source_language)
        target_name = get_language_name(target_language)

        system_prompt = prompt_template.format(
            source_language=source_name,
            target_language=target_name,
        )

        from src.infrastructure.llm.invoke_helpers import enrich_config_with_node_metadata

        invoke_config = enrich_config_with_node_metadata(None, "broadcast_translation")
        from time import time

        from src.infrastructure.cache.pricing_cache import capture_pricing_snapshot

        started_at = time()
        pricing_snapshot = capture_pricing_snapshot()
        from langchain_core.runnables.config import merge_configs

        from src.infrastructure.llm.token_capture import TokenCaptureHandler

        capture = TokenCaptureHandler(model_name_of(llm))
        response = None
        try:
            response = await llm.ainvoke(
                [SystemMessage(content=system_prompt), HumanMessage(content=message)],
                config=merge_configs(invoke_config, {"callbacks": [capture]}),
            )
        finally:
            await record_instance_llm_call(
                surface="broadcast_translator",
                model_name=model_name_of(llm),
                response=response,
                started_at=started_at,
                pricing_snapshot=pricing_snapshot,
                capture=capture,
            )

        translated = required_answer(response).strip()

        # Remove surrounding quotes if present
        if (translated.startswith('"') and translated.endswith('"')) or (
            translated.startswith("'") and translated.endswith("'")
        ):
            translated = translated[1:-1]

        return translated

    async def _broadcast_to_users_by_language(
        self,
        users_by_language: dict[str, list[UUID]],
        tokens_by_language: dict[str, list[str]],
        broadcast_id: UUID,
        translations: dict[str, str],
        ntfy_by_language: dict[str, list[NtfyTarget]] | None = None,
    ) -> tuple[int, int]:
        """
        Send broadcast to users grouped by language.

        Network only: the tokens were read (and the read committed) by the
        caller, so no transaction is held while Redis and FCM answer (ADR-304).

        Args:
            users_by_language: Dict mapping language to user IDs
            tokens_by_language: Dict mapping language to the group's FCM tokens
            ntfy_by_language: Each group's ntfy topics, read with the tokens (ADR-391)
            broadcast_id: Broadcast UUID
            translations: Dict mapping language to translated message

        Returns:
            Tuple of (fcm_sent, fcm_failed)
        """
        redis = await get_redis_cache()
        if redis is None:
            logger.error("broadcast_redis_unavailable")
            return 0, 0

        total_fcm_sent = 0
        total_fcm_failed = 0

        for language, user_ids in users_by_language.items():
            # Every group has its entry: its translation, the original for the
            # source's own group, the original again when a translation failed.
            message = translations[language]
            fcm_title = _("Important message", language)
            payload = json.dumps(
                {
                    "type": ChannelNotice.ADMIN_BROADCAST,
                    "broadcast_id": str(broadcast_id),
                    "message": message,
                }
            )

            # Publish to each user's SSE channel with the translated message
            for user_id in user_ids:
                await redis.publish(user_notifications_channel(user_id), payload)

            # Send FCM batch for this language group
            fcm_tokens = tokens_by_language.get(language, [])
            fcm_body = message[:100] + "..." if len(message) > 100 else message
            if fcm_tokens:
                fcm_sent, fcm_failed = await self.fcm_service.send_multicast(
                    tokens=fcm_tokens,
                    title=fcm_title,
                    body=fcm_body,
                    data={
                        "type": ChannelNotice.ADMIN_BROADCAST,
                        "broadcast_id": str(broadcast_id),
                        "message": message,
                    },
                )
                total_fcm_sent += fcm_sent
                total_fcm_failed += fcm_failed

            # The group's ntfy topics receive the same words, a burst bounded (ADR-391).
            topics = (ntfy_by_language or {}).get(language, [])
            if topics:
                notice = NtfyNotice(
                    title=fcm_title, body=fcm_body, click=click_url(None), language=language
                )
                batch = await deliver(
                    [(topic, notice) for topic in topics], concurrency=NTFY_BROADCAST_CONCURRENCY
                )
                logger.info(
                    "broadcast_ntfy_sent",
                    broadcast_id=str(broadcast_id),
                    language=language,
                    sent=batch.sent,
                    failed=batch.failed,
                )

        return total_fcm_sent, total_fcm_failed

    async def get_unread_broadcasts(
        self,
        user_id: UUID,
        user_language: str | None = None,
        user_created_at: datetime | None = None,
    ) -> list[BroadcastInfo]:
        """
        Get unread broadcasts for a user, translated to their language.

        Only considers the N most recent *eligible* broadcasts (non-expired,
        created after the user's signup) and returns the unread ones among them.
        This prevents new users from being spammed with old broadcasts and caps
        the number of notifications for existing users.

        Args:
            user_id: User UUID
            user_language: User's preferred language
            user_created_at: User's account creation date (excludes older broadcasts)

        Returns:
            List of BroadcastInfo with translated messages
        """
        broadcasts = await self.broadcast_repo.get_unread_for_user(
            user_id,
            user_created_at=user_created_at,
            recent_limit=MAX_UNREAD_BROADCASTS,
        )

        result = []
        for broadcast in broadcasts:
            info = await self._to_broadcast_info(broadcast, resolve_language(user_language))
            result.append(info)

        return result

    async def mark_broadcast_read(self, user_id: UUID, broadcast_id: UUID) -> bool:
        """
        Mark a broadcast as read for a user.

        Args:
            user_id: User UUID
            broadcast_id: Broadcast UUID

        Returns:
            True (idempotent operation)
        """
        result = await self.broadcast_repo.mark_as_read(user_id, broadcast_id)
        await self.db.commit()

        logger.debug(
            "broadcast_marked_read",
            user_id=str(user_id),
            broadcast_id=str(broadcast_id),
        )

        return result

    async def _to_broadcast_info(
        self,
        broadcast: AdminBroadcast,
        user_language: str | None = None,
    ) -> BroadcastInfo:
        """
        Convert AdminBroadcast model to BroadcastInfo schema with translation.

        Uses the persisted translations cache first (0 LLM calls for an
        already-translated broadcast, N-213.2). On a miss (historical
        broadcast, or language group absent at send time), translates lazily
        and backfills the cache for subsequent reads.

        Args:
            broadcast: AdminBroadcast model
            user_language: User's preferred language for translation

        Returns:
            BroadcastInfo schema with translated message
        """
        user_language = resolve_language(user_language)
        sender_name = None
        if broadcast.sender:
            sender_name = broadcast.sender.full_name or broadcast.sender.email

        # Translate message if user's language differs from source
        message = broadcast.message
        source_language = normalize_language(broadcast.source_language)
        if user_language != source_language:
            cached = (broadcast.message_translations or {}).get(user_language)
            if cached:
                message = cached
            else:
                try:
                    translations = await self._translate_to_languages(
                        message=message,
                        source_language=source_language,
                        target_languages=[user_language],
                    )
                    translated = translations.get(user_language)
                    # A value equal to the source message is the fallback of a
                    # failed translation — use it for display but never persist
                    # it, so the next read retries the LLM.
                    if translated and translated != message:
                        await self.broadcast_repo.merge_translations(
                            broadcast.id, {user_language: translated}
                        )
                        await self.db.commit()
                        message = translated
                except Exception as e:
                    logger.warning(
                        "broadcast_info_translation_failed",
                        broadcast_id=str(broadcast.id),
                        user_language=user_language,
                        error=str(e),
                    )

        return BroadcastInfo(
            id=broadcast.id,
            message=message,
            sent_at=broadcast.created_at,
            sender_name=sender_name,
        )
