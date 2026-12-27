"""Account deletion service — orchestrates user data purge with billing preservation.

Implements the "Deleted" step in the account lifecycle:
    Active → Deactivated → **Deleted** → Erased (GDPR)

The service purges ALL personal data while preserving the user row (email,
full_name) and billing tables (token_usage_logs, user_statistics,
google_api_usage_logs, message_token_summary) for dispute resolution.

Preconditions:
    - User must be deactivated (is_active=False) before deletion.
    - User must not be a superuser.
    - User must not already be deleted.

Created: 2026-03-31
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Delete, Update, delete, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.client_ip import resolve_client_ip
from src.core.constants import CONVERSATION_OWNER_LOCK_SCOPE
from src.core.exceptions import ResourceConflictError, raise_user_not_found
from src.domains.connectors.models import (
    Connector,
    ConnectorStatus,
    ConnectorType,
)
from src.domains.shared.focus_lifecycle import focus_lifecycle
from src.domains.shared.training_lifecycle import training_lifecycle
from src.domains.shared.world_cleanup import cleanup_world_presence
from src.domains.users.account_cleanup import (
    clean_account_runtime_page,
    require_account_cleanup_complete,
    stage_account_cleanup,
)
from src.domains.users.account_cleanup_port import account_cleanup
from src.domains.users.account_files import purge_account_files
from src.domains.users.models import User
from src.domains.users.resource_release import (
    build_capability_origin_scrub,
    workboard_release,
)
from src.infrastructure.database.owner_lock import hold_owner_lock
from src.infrastructure.database.registry import import_all_models
from src.infrastructure.database.session import Base
from src.infrastructure.observability.logging import get_logger
from src.infrastructure.utils.tls_context import shared_http1_tls_context

if TYPE_CHECKING:
    from fastapi import Request
    from sqlalchemy.sql.elements import ColumnElement

logger = get_logger(__name__)


def build_workboard_release(user_id: UUID) -> Update:
    """Hand back the workboard tickets ``user_id`` holds without owning them.

    Runs BEFORE the purge's DELETEs. Two mechanisms protect a ticket from a
    departing account and neither covers the other's case:
    ``workboard_tickets.assignee_user_id`` is ``ON DELETE SET NULL``, which
    releases it on every path that HARD-deletes a users row; account
    deletion, however, SCRUBS the users row instead of deleting it, so no
    foreign-key action fires at all — this statement is that path's release.

    ``NULL`` is the workboard's way of saying « the owner holds it » (ADR-276),
    so clearing the column IS the hand-back. The tickets the account OWNS are
    left alone: the purge deletes those, and releasing them first would be a
    wasted write that also masks a purge which failed to run.

    Written here rather than in ``domains/workboard`` for the reason the whole
    purge is metadata-driven: ``users`` imports no domain, and reaching into
    one would close a runtime import cycle the F009 ratchet counts — the peers
    block above is as domain-specific as this one and lives inline for exactly
    that reason.

    Args:
        user_id: The account being deleted.

    Returns:
        The UPDATE to execute before the purge loop.
    """
    return workboard_release(user_id)


def build_purge_statements(user_id: UUID) -> list[tuple[str, Delete]]:
    """Build the ordered DELETE statements purging all user-scoped tables.

    Module-level (not a method) so the completeness guard in
    ``tests/unit/domains/users/test_user_data_map_guard.py`` can cross-check
    the purged table set against ``user_data_map.TABLE_RULES`` without
    instantiating the service.

    Statements are built against ``Base.metadata`` Table objects, not ORM
    classes: the purge is a data-lifecycle concern keyed by table name, and
    importing every domain's models here would create users<->domain runtime
    import cycles (F009 ratchet).

    FK-safe order: Group 1 (child tables referencing other user-scoped
    tables) before Group 2 (tables referencing users only).

    Args:
        user_id: Target user UUID.

    Returns:
        Ordered list of ``(count key = table name, DELETE statement)`` pairs.
    """
    import_all_models()
    tables = Base.metadata.tables

    def by_user(table_name: str, column: str = "user_id") -> tuple[str, Delete]:
        table = tables[table_name]
        return table_name, delete(table).where(table.c[column] == user_id)

    # conversation_messages has NO user_id — it cascades from conversations.
    # We delete it explicitly via subquery for accurate counting.
    conversations = tables["conversations"]
    conversation_messages = tables["conversation_messages"]
    conversation_ids_subq = select(conversations.c.id).where(conversations.c.user_id == user_id)

    def by_either_side(table_name: str, col_a: str, col_b: str) -> tuple[str, Delete]:
        """DELETE rows where the user sits on EITHER side (two-sided peers tables).

        The users row is soft-deleted, so FK CASCADEs from users never fire —
        every peers table must be purged explicitly (same trap as open_loops).
        """
        table = tables[table_name]
        return table_name, delete(table).where(
            or_(table.c[col_a] == user_id, table.c[col_b] == user_id)
        )

    # peer_domain_shares has no two-sided user columns: BOTH owners' shares on a
    # connection involving the user die with that connection — delete them via
    # the connection subquery for accurate counting (conversation_messages
    # precedent; the FK CASCADE would cover them, but silently).
    peer_connections = tables["peer_connections"]
    peer_domain_shares = tables["peer_domain_shares"]
    peer_connection_ids_subq = select(peer_connections.c.id).where(
        or_(
            peer_connections.c.user_a_id == user_id,
            peer_connections.c.user_b_id == user_id,
        )
    )

    return [
        by_user("training_payloads"),
        by_user("training_mail_payloads"),
        by_user("training_mail_handoffs"),
        by_user("training_live_usage"),
        by_user("training_saved_outcomes"),
        by_user("training_checkpoints"),
        by_user("training_lineage"),
        by_user("training_command_receipts"),
        by_user("language_review_log"),
        by_user("language_session_metrics"),
        by_user("language_notebook_entries"),
        by_user("training_attempts"),
        by_user("language_learners"),
        by_user("focus_attempts"),
        by_user("focus_outcomes"),
        by_user("writing_receipts"),
        by_user("writing_assist_jobs"),
        by_user("writing_exports"),
        by_user("writing_documents"),
        by_user("focus_memberships"),
        by_user("focus_command_receipts"),
        by_user("focus_intervals"),
        # Group 1 — Child tables (FK to other user-scoped tables)
        by_user("discussion_outbox"),
        by_user("discussion_openings"),
        by_user("discussion_spend_reservations"),
        by_user("discussion_runs"),
        by_user("discussion_context_items"),
        by_user("discussion_context_observations"),
        by_user("discussion_context_exclusions"),
        by_user("discussion_context_resume_markers"),
        by_user("discussion_context_states"),
        by_user("discussion_preferences"),
        by_user("discussion_budget_buckets"),
        by_user("interest_notifications"),
        # ADR-406: the banner's pointers. Group 1: each references a chat message or
        # an SMS (both purged below), so it goes first and is counted exactly.
        by_user("notification_notices"),
        by_user("user_broadcast_reads"),
        # ADR-312: the targeted broadcasts addressed to the account. Group 1:
        # a child of admin_broadcasts (which is GLOBAL and stays).
        by_user("admin_broadcast_recipients"),
        by_user("conversation_audit_log"),
        # ADR-263: the effect ledger. It CASCADES from users, but the account
        # deletion scrubs the user row rather than deleting it, so the cascade
        # never fires — the explicit DELETE is what actually purges it, and it
        # is also what makes the count honest (same reason as
        # conversation_messages above). Group 1: a row may reference another
        # effect through retry_of.
        by_user("agent_effects"),
        by_user("application_commands", "actor_id"),
        by_user("agent_treatments"),
        # ADR-263 lot 6: the turns. Group 1 like its two neighbours — its
        # message references are SET NULL, so it never blocks and never
        # cascades the conversation away with itself.
        by_user("agent_decisions"),
        # ADR-263 lot 8: the gaps that named this account. The ones that named
        # nobody stay — they identify nobody and they are the instance's record.
        by_user("agent_integrity_events"),
        # ADR-263 lot 5: the chain, before the rows it covers. Deleting a whole
        # chain is not tampering — it is the erasure the per-account design
        # exists to make possible, and it leaves no gap in anyone else's.
        by_user("ledger_chain"),
        (
            "conversation_messages",
            delete(conversation_messages).where(
                conversation_messages.c.conversation_id.in_(conversation_ids_subq)
            ),
        ),
        # Peers (children of peer_connections first, then the pair rows).
        (
            "peer_domain_shares",
            delete(peer_domain_shares).where(
                peer_domain_shares.c.connection_id.in_(peer_connection_ids_subq)
            ),
        ),
        by_either_side("peer_messages", "sender_id", "recipient_id"),
        by_either_side("world_message_attempts", "user_id", "recipient_id"),
        by_user("peer_capability_transfers", "recipient_id"),
        by_either_side("peer_image_shares", "sender_id", "recipient_id"),
        by_either_side("peer_access_log", "accessor_id", "owner_id"),
        by_either_side("peer_blocks", "blocker_id", "blocked_id"),
        by_either_side("peer_connections", "user_a_id", "user_b_id"),
        # BEFORE its subjects: a reference row points at a journal entry or a
        # memory, and deleting those first would leave the DELETE below with
        # nothing to remove — the CASCADE would already have fired. Purging it
        # first keeps this statement meaningful rather than incidentally empty.
        by_user("psyche_efficacy_episodes"),
        by_user("provenance_references"),
        by_user("journal_evidence_events"),
        # Group 2 — Main tables (FK directly to users)
        # The feed's interface state (ADR-422): the users row is scrubbed, never deleted, so
        # its CASCADE never fires — the entries are purged here explicitly.
        by_user("feed_entries"),
        by_user("relation_favorites"),
        by_user("relation_aliases"),
        by_user("relation_debriefs"),
        by_user("conversation_creation_receipts"),
        by_user("conversation_executions"),
        by_user("conversations"),
        # What was said, kept beyond its discussion (ADR-416). It holds no link to a
        # discussion, so deleting one never reaches it; and the users row is scrubbed,
        # never deleted, so its own CASCADE never fires either.
        by_user("exchange_history"),
        by_user("memories"),
        by_user("journal_entries"),
        by_user("psyche_history"),
        by_user("psyche_states"),
        # How the account writes (ADR-383): learned from its own sent mail.
        by_user("writing_styles"),
        by_user("user_interests"),
        by_user("heartbeat_notifications"),
        # Anticipated moments (ADR-281). Explicit despite the ON DELETE CASCADE
        # on its user_id: account deletion SCRUBS the users row rather than
        # deleting it, so no FK action ever fires — the same trap open_loops
        # and the peers tables are named for.
        by_user("proactive_moments"),
        # The mails the Tools' records came from (the « Source » badge, 2026-11-25).
        # Explicit: the users row is scrubbed, never deleted, so its CASCADE never
        # fires; BEFORE the reminders, whose CASCADE would only take rows this takes.
        by_user("record_sources"),
        # BEFORE its reminders, for the same reason as the references above: its
        # reminder_id is SET NULL, so deleting the reminders first would only
        # rewrite rows this statement then deletes.
        by_user("reminder_firings"),
        by_user("reminders"),
        by_user("scheduled_actions"),
        # Weather alerts (2026-11-20): what was notified before the rules it may
        # name (``SET NULL`` would rewrite rows about to go), then the preferences.
        by_user("weather_alert_firings"),
        by_user("weather_alert_rules"),
        by_user("weather_alert_preferences"),
        # The inbox analysis (2026-11-24): three tables of the person's own, none naming
        # another, so no order is owed between them.
        by_user("mail_analysis_items"),
        by_user("mail_analysis_sender_rules"),
        by_user("mail_analysis_preferences"),
        # News: invalidate replay/selection before removing private technical sources.
        # Their raw articles cascade; kept copies are independent and explicitly purged.
        by_user("news_translations"),
        by_user("news_labels"),
        by_user("news_jobs"),
        by_user("news_source_commands"),
        by_user("news_article_states"),
        by_user("news_saved_articles"),
        by_user("news_topics"),
        by_user("news_subscriptions"),
        by_user("news_preferences"),
        by_user("news_sources"),
        # The Media section's choices (2026-11-26) and the films they keep to watch:
        # rows of the person's own, none naming another.
        by_user("media_preferences"),
        by_user("media_watchlist"),
        by_user("media_ai_requests"),
        # Workboard (ADR-276): the tickets the account OWNS. Comments and the
        # event log follow by FK CASCADE. Tickets it merely HELD are released
        # by ``release_assignments_statement`` in _purge_user_data_tables —
        # this DELETE must never take another person's ticket with it.
        by_user("workboard_tickets", column="owner_user_id"),
        # The account's own lanes. AFTER its tickets: a category leaving
        # first would only null the column on rows the line above deletes. A
        # ticket somebody else owns never names one of these — a category is
        # its ticket's OWNER's — so no other account's board is touched.
        by_user("workboard_categories", column="owner_user_id"),
        # The keys typed for a skill or a plugin (ADR-327 amendment 2026-12-04).
        # BEFORE their skills and plugins, whose cascade would take the person's
        # own ones uncounted; those typed for a SYSTEM skill hang on the account
        # alone, and the user row is soft-deleted — no cascade ever fires for them.
        by_user("skill_keys"),
        by_user("user_skill_states"),
        by_user("skills", column="owner_id"),
        by_user("user_mcp_servers"),
        # ADR-225: after skills/user_mcp_servers (their plugin_id FK is SET
        # NULL, order-safe either way) — the plugin rows themselves are purged.
        by_user("user_plugins"),
        # ADR-083 Phase 2 cleanup: sub_agents table dropped — nothing to delete.
        by_user("rag_spaces"),
        by_user("user_fcm_tokens"),
        by_user("ntfy_subscriptions"),
        by_user("notification_preferences"),
        by_user("user_channel_bindings"),
        by_user("attachments"),
        by_user("message_bookmarks"),
        by_user("sandbox_egress_grants"),
        # The sign-ins kept per site (ADR-403): credentials, gone with the account.
        by_user("browser_site_sessions"),
        # The acts the person dispensed LIA from asking about (ADR-418): the
        # addresses and numbers they typed, gone with the account.
        by_user("act_authorizations"),
        # The words of their own messages that dispensed an act (ADR-418, C4).
        by_user("act_message_waivers"),
        # The site logins they kept for LIA to sign in with (ADR-419): gone with the account.
        by_user("vault_logins"),
        # The keys of the person's devices (spec 2026-11-29): their secrets first, then the
        # keys. A device still calling is refused at its next request.
        by_user("external_access_tokens"),
        by_user("external_access_grants"),
        # An account lived in by a model (2026-12-22). Its state goes FIRST: whatever writes
        # a session or a note holds that row while it writes, so this removal waits for a
        # write in flight and nothing is written after it. A session still running finds
        # its claim gone and stops.
        by_user("residents"),
        by_user("resident_sessions"),
        by_user("resident_notes"),
        by_user("user_usage_limits"),
        # GDPR (audit N-207.1): physiological data + ingestion tokens.
        # The user row is soft-deleted, so FK CASCADEs never fire — these
        # rows MUST be purged explicitly. Deleting the tokens also cuts
        # off any device still pushing samples (its next write is a 401).
        by_user("sms_search_terms"),
        by_user("ingestion_deliveries"),
        by_user("sms_outgoing"),
        by_user("sms_messages"),
        by_user("sms_sending_settings"),
        by_user("sms_sender_identities"),
        by_user("sms_identity_states"),
        by_user("sms_sender_blocks"),
        by_user("ingestion_receipts"),
        by_user("ingestion_tokens"),
        by_user("ingestion_sources"),
        by_user("health_samples"),
        by_user("health_metric_tokens"),
        # Same soft-delete trap: commitments and telephony call records
        # reference users with ondelete=CASCADE that never fires.
        by_user("open_loops"),
        by_user("phone_calls"),
        # Meetings (ADR-258): recordings + minutes, the user's template and
        # preferences. Same soft-delete trap — explicit purge, files removed
        # by the meetings audio store through the deletion service.
        by_user("meetings"),
        by_user("meeting_templates"),
        by_user("meeting_preferences"),
        # The personal radio (ADR-324): the listener's settings and the sites
        # they added. Same soft-delete trap — explicit purge. A site's stories
        # (radio_news_items) go with it by the FK cascade a real DELETE fires;
        # catalogue feeds have no owner and are never matched.
        by_user("radio_preferences"),
        by_user("radio_feeds", column="owner_id"),
        # Habits (ADR-214): learned rhythm profile + discrete habits.
        by_user("user_habit_profiles"),
        by_user("user_habits"),
        by_user("user_activity_days"),
        by_user("habit_proposals"),
        by_user("account_export_jobs"),
        # Product analytics (ADR-178): plain user_id columns, no CASCADE.
        by_user("product_outcomes"),
        by_user("product_events"),
        # Authentication material (security program D1): passkeys must die
        # with the account — a surviving credential could otherwise still
        # complete a discoverable-credential login ceremony lookup.
        by_user("webauthn_credentials"),
        by_user("user_totp"),
        by_user("mfa_backup_codes"),
        # Google push channel registry (lot H): channel tokens are secret
        # material; live Google-side watches expire on their own TTL.
        by_user("webhook_channels"),
        by_user("connectors"),
        by_user("oauth_grants"),
        # LIA's own mailbox (2026-12-23), AFTER its connector: a sweep records only while
        # the connector exists and holds the account's row, then the connector, while it
        # writes (``hold_connection``, this deletion's own order), so the removal waits
        # for the rows a sweep is writing and nothing is written after it.
        # What arrived goes before what LIA sent, which it may name (``SET NULL`` would
        # rewrite rows about to go).
        by_user("lia_mailbox_messages"),
        by_user("lia_mailbox_sent"),
    ]


class AccountDeletionService:
    """Orchestrates user account deletion with billing history preservation.

    Purges all personal data across 20+ tables, external services (OAuth, Redis,
    MCP pool, LangGraph), and physical files — while preserving billing tables
    and the user row for dispute resolution.

    Args:
        db: SQLAlchemy async session (transaction boundary).
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def delete_account(
        self,
        user_id: UUID,
        admin_user_id: UUID | None,
        reason: str | None = None,
        request: Request | None = None,
        *,
        still_eligible: ColumnElement[bool] | None = None,
    ) -> tuple[User, dict[str, int]]:
        """Delete a user account: purge all personal data, preserve billing.

        This is an irreversible operation. The user row is kept (email, full_name
        preserved for billing contact) but all personal data is permanently deleted.

        Args:
            user_id: Target user UUID.
            admin_user_id: Admin performing the deletion.
            reason: Optional human-readable reason for deletion.
            request: FastAPI request for audit metadata.
            still_eligible: A caller's own policy over the user row (the
                unverified-signup purge), rechecked with this deletion's own
                preconditions under its lock, at both decision points: the
                transaction that stages the cleanup, then the one that purges. A
                caller never holds the account's lock across this call: the release
                of dead workers' work below runs before any lock, in sessions of
                its own.

        Returns:
            Tuple of (updated User with deleted_at set, dict of table → deleted row count).

        Raises:
            HTTPException 404: User not found, or no longer matching ``still_eligible``.
            HTTPException 409: User is active (must be deactivated first),
                already deleted, or is a superuser.
        """
        counts: dict[str, int] = {}

        # What a worker killed outright left holding the account would hold its
        # erasure back for good: freed first, before any lock, once PostgreSQL attests
        # the worker gone (ADR-378 amendment 2026-12-04).
        await account_cleanup().release_orphan_work(user_id)

        # =====================================================================
        # STEP 0 — Validate and lock
        # =====================================================================
        try:
            await hold_owner_lock(self.db, CONVERSATION_OWNER_LOCK_SCOPE, user_id)
            user = await self._load_and_validate_user(user_id, still_eligible)
            await stage_account_cleanup(self.db, user)
            await self.db.commit()
        except BaseException:
            await self.db.rollback()
            raise

        counts["attachment_files"] = await clean_account_runtime_page(self.db, user_id)

        # =====================================================================
        # STEP 1 — External services cleanup (best-effort, non-transactional)
        # NOTE: These operations are NOT rollbackable. If the DB commit below
        # fails, OAuth tokens are already revoked, Redis caches already cleared,
        # and files already deleted. This is acceptable because:
        # - User is already deactivated (precondition) so tokens are useless
        # - Redis caches have TTLs and self-heal
        # - File deletion is idempotent (missing files are harmless)
        # =====================================================================
        await self._revoke_all_oauth_tokens(user_id)
        await self._disconnect_mcp_pool(user_id)
        # Before the purge removes the keys and sessions it reads (ADR-413).
        await account_cleanup().erase_platform_accounts(user_id)
        await self._invalidate_redis_sessions(user_id)
        await self._cleanup_world_presence(user_id)
        await self._cleanup_redis_caches(user_id)

        # =====================================================================
        # STEP 1b — Physical file cleanup (before DB row deletion): every
        # per-account storage root the registry declares (core/storage_roots).
        # =====================================================================
        counts.update(await purge_account_files(user_id))

        # =====================================================================
        # STEP 2 — PostgreSQL data purge (single transaction)
        # =====================================================================

        # Runtime cleanup is complete. Account-level memories/context leave too.
        counts["store_items"] = await self._purge_langgraph_store(user_id)

        # Recheck under the same lock order before deleting any durable intent.
        await hold_owner_lock(self.db, CONVERSATION_OWNER_LOCK_SCOPE, user_id)
        user = await self._load_and_validate_user(user_id, still_eligible)
        await require_account_cleanup_complete(self.db, user_id)

        # 2c. Deactivate all connectors
        counts["connectors_deactivated"] = await self._deactivate_connectors(user_id)

        # 2d. Purge personal data tables (FK-safe order)
        table_counts = await self._purge_user_data_tables(user_id)
        counts.update(table_counts)

        # 2e. Mark user as deleted (scrub PII, keep email/name)
        await self._mark_user_deleted(user, reason)

        # 2f. Create audit log
        await self._create_audit_log(user, admin_user_id, reason, counts, request)

        # 2g. Commit
        await self.db.commit()

        # 2h. Invalidate the usage limit cache — AFTER the commit: a check running
        # in between on its own session would re-cache the verdict this deletion
        # replaces, for the cache TTL.
        await self._invalidate_usage_limit_cache(user_id)

        logger.warning(
            "account_deleted",
            user_id=str(user_id),
            admin_user_id=str(admin_user_id),
            # The administrator's words about a person: the audit log keeps them,
            # a log line above DEBUG carries their size (ADR-317).
            reason_length=len(reason or ""),
            counts=counts,
        )

        return user, counts

    # =========================================================================
    # STEP 0 — Validation
    # =========================================================================

    async def _load_and_validate_user(
        self, user_id: UUID, still_eligible: ColumnElement[bool] | None = None
    ) -> User:
        """Load user with FOR UPDATE lock and validate preconditions.

        Args:
            user_id: User UUID.
            still_eligible: A caller's own policy the row must still match.

        Returns:
            Locked User instance.

        Raises:
            HTTPException 404: User not found, or no longer matching ``still_eligible``.
            HTTPException 409: Precondition violated.
        """
        statement = select(User).where(User.id == user_id)
        if still_eligible is not None:
            statement = statement.where(still_eligible)
        result = await self.db.execute(
            statement.with_for_update().execution_options(populate_existing=True)
        )
        user = result.scalar_one_or_none()

        if not user:
            raise_user_not_found(user_id)
        assert user is not None  # Type narrowing after exception

        if user.is_superuser:
            raise ResourceConflictError(
                resource_type="user",
                detail="Cannot delete superuser accounts.",
            )

        if user.is_active:
            raise ResourceConflictError(
                resource_type="user",
                detail="User must be deactivated before deletion. "
                "Use PATCH /users/admin/{user_id}/activation first.",
            )

        if user.is_deleted:
            raise ResourceConflictError(
                resource_type="user",
                detail="User account is already deleted.",
            )

        return user

    # =========================================================================
    # STEP 1 — External services cleanup
    # =========================================================================

    async def _revoke_all_oauth_tokens(self, user_id: UUID) -> None:
        """Revoke every Google account grant and unlinked legacy token (best-effort).

        For account deletion, all connectors are being removed so we force
        revocation regardless of the "other active connectors" check.

        Args:
            user_id: User UUID.
        """
        try:
            import httpx

            from src.core.security.utils import decrypt_data
            from src.domains.connectors.models import OAuthGrant
            from src.domains.connectors.schemas import ConnectorCredentials

            grants = list(
                (
                    await self.db.scalars(
                        select(OAuthGrant).where(
                            OAuthGrant.user_id == user_id,
                            OAuthGrant.provider == "google",
                        )
                    )
                ).all()
            )

            result = await self.db.execute(
                select(Connector).where(
                    Connector.user_id == user_id,
                    Connector.connector_type.in_(ConnectorType.get_google_types()),
                    Connector.oauth_grant_id.is_(None),
                )
            )
            legacy_connectors = list(result.scalars().all())
            encrypted_tokens = [grant.credentials_encrypted for grant in grants] + [
                connector.credentials_encrypted for connector in legacy_connectors
            ]
            await self.db.commit()
            revoked_tokens: set[str] = set()
            for encrypted in encrypted_tokens:
                try:
                    decrypted_json = decrypt_data(encrypted)
                    credentials = ConnectorCredentials.model_validate_json(decrypted_json)
                    token = credentials.refresh_token or credentials.access_token
                    if token in revoked_tokens:
                        continue
                    revoked_tokens.add(token)
                    async with httpx.AsyncClient(
                        verify=shared_http1_tls_context(), follow_redirects=False
                    ) as client:
                        await client.post(
                            "https://oauth2.googleapis.com/revoke",
                            data={"token": token},
                        )
                    logger.info(
                        "account_deletion_google_oauth_revoked",
                        user_id=str(user_id),
                    )
                except Exception as e:
                    logger.warning(
                        "account_deletion_google_oauth_revoke_failed",
                        user_id=str(user_id),
                        error_type=type(e).__name__,
                    )
        except Exception as e:
            logger.warning(
                "account_deletion_oauth_revoke_error",
                user_id=str(user_id),
                error=str(e),
            )

    async def _disconnect_mcp_pool(self, user_id: UUID) -> None:
        """Disconnect all MCP server connections for the user (best-effort).

        Args:
            user_id: User UUID.
        """
        try:
            from src.infrastructure.mcp.user_pool import get_user_mcp_pool

            pool = get_user_mcp_pool()
            if pool:
                await pool.disconnect_user(user_id)
                logger.info(
                    "account_deletion_mcp_disconnected",
                    user_id=str(user_id),
                )
        except Exception as e:
            logger.warning(
                "account_deletion_mcp_disconnect_failed",
                user_id=str(user_id),
                error=str(e),
            )

    async def _invalidate_redis_sessions(self, user_id: UUID) -> None:
        """Invalidate all Redis sessions for the user (best-effort).

        Reuses the UserService pattern: SCAN session:* keys, filter by user_id,
        batch delete via pipeline.

        Args:
            user_id: User UUID.
        """
        try:
            from src.domains.users.service import UserService

            user_service = UserService(self.db)
            await user_service._invalidate_all_user_sessions(user_id)
        except Exception as e:
            logger.warning(
                "account_deletion_session_invalidation_failed",
                user_id=str(user_id),
                error=str(e),
            )

    async def _cleanup_world_presence(self, user_id: UUID) -> None:
        await cleanup_world_presence(user_id)

    async def _cleanup_redis_caches(self, user_id: UUID) -> None:
        """Delete every user-scoped Redis key (best-effort, ADR-260).

        Explicit known keys first, then every key of a family the registry
        declares user-scoped (conversation, cache, LEARNING and RUNTIME):
        account deletion is the one surface that removes learning state too.

        Args:
            user_id: User UUID.
        """
        try:
            from src.core.constants import (
                REDIS_KEY_CONVERSATION_ID_PREFIX,
                REDIS_KEY_GMAIL_LABELS_PREFIX,
                REDIS_KEY_PSYCHE_STATE_PREFIX,
                REDIS_KEY_USAGE_LIMIT_PREFIX,
            )
            from src.infrastructure.cache.redis import get_redis_cache

            redis = await get_redis_cache()
            uid = str(user_id)

            # Explicit known keys (using centralized constants).
            # NOTE: SUBAGENT_DAILY_BUDGET_KEY_PREFIX was removed in ADR-083
            # Phase 2 cleanup — the bespoke executor that wrote those keys is
            # gone, so any pre-existing keys (if any) become harmless orphans
            # that Redis will expire naturally (24h TTL).
            explicit_keys = [
                f"{REDIS_KEY_USAGE_LIMIT_PREFIX}{uid}",
                f"{REDIS_KEY_CONVERSATION_ID_PREFIX}{uid}",
                f"{REDIS_KEY_GMAIL_LABELS_PREFIX}{uid}",
                f"{REDIS_KEY_GMAIL_LABELS_PREFIX}{uid}:full",
                f"{REDIS_KEY_PSYCHE_STATE_PREFIX}{uid}",
            ]
            for key in explicit_keys:
                await redis.delete(key)

            # Every user-scoped family (ADR-260): the registry decides, the
            # scan is the same one the conversation reset uses. Account
            # deletion is the one surface that removes LEARNING and RUNTIME
            # keys too — a reset never does.
            from src.infrastructure.cache.key_families import (
                is_user_scoped,
                scan_keys,
                scan_patterns_for,
            )

            matched = await scan_keys(redis, scan_patterns_for(uid))
            user_keys = sorted(key for key in matched if is_user_scoped(key))
            for start in range(0, len(user_keys), 100):
                await redis.delete(*user_keys[start : start + 100])

            from src.infrastructure.browser.pool import forget_browser_sessions

            await forget_browser_sessions(user_id)

            logger.info(
                "account_deletion_redis_caches_cleaned",
                user_id=uid,
                user_keys_deleted=len(user_keys),
            )
        except Exception as e:
            logger.warning(
                "account_deletion_redis_cleanup_failed",
                user_id=str(user_id),
                error=str(e),
            )

    # =========================================================================
    # STEP 1b — Physical file cleanup
    # =========================================================================

    async def _purge_langgraph_store(self, user_id: UUID) -> int:
        """Purge all LangGraph Store entries for the user.

        The native Store owns namespace matching and vector removal. Page at
        zero while deleting, including the exact root namespace and children.

        Args:
            user_id: User UUID.

        Returns:
            Number of store items deleted.
        """
        return await account_cleanup().purge_store(user_id)

    async def _deactivate_connectors(self, user_id: UUID) -> int:
        """Deactivate all connectors: OAuth → REVOKED, non-OAuth → INACTIVE.

        Args:
            user_id: User UUID.

        Returns:
            Number of connectors deactivated.
        """
        # OAuth connectors → REVOKED
        oauth_result = await self.db.execute(
            update(Connector)
            .where(
                Connector.user_id == user_id,
                Connector.connector_type.in_(ConnectorType.get_oauth_types()),
            )
            .values(status=ConnectorStatus.REVOKED)
        )

        # Non-OAuth connectors → INACTIVE
        non_oauth_result = await self.db.execute(
            update(Connector)
            .where(
                Connector.user_id == user_id,
                Connector.connector_type.notin_(ConnectorType.get_oauth_types()),
            )
            .values(status=ConnectorStatus.INACTIVE)
        )

        return (oauth_result.rowcount or 0) + (non_oauth_result.rowcount or 0)  # type: ignore[attr-defined]

    async def _purge_user_data_tables(self, user_id: UUID) -> dict[str, int]:
        """Delete personal data from all user-scoped tables in FK-safe order.

        The statement list lives in the module-level ``build_purge_statements``
        so the user-data completeness guard can introspect it.

        Args:
            user_id: User UUID.

        Returns:
            Dict mapping table name → deleted row count.
        """
        # Workboard (ADR-276) — BEFORE the deletes: account deletion scrubs the
        # users row instead of deleting it, so the ``ON DELETE SET NULL`` that
        # releases a ticket on every hard-delete path never fires here. Without
        # this statement a departing account would stay named as the assignee
        # of somebody else's ticket, for good.
        await focus_lifecycle().account(self.db, user_id)
        await training_lifecycle().account(self.db, user_id)
        released = await self.db.execute(build_workboard_release(user_id))
        await self.db.execute(build_capability_origin_scrub(user_id))
        released_rows = int(released.rowcount or 0)  # type: ignore[attr-defined]
        if released_rows:
            logger.info(
                "workboard_assignments_released",
                user_id=str(user_id),
                tickets=released_rows,
            )

        counts: dict[str, int] = {"workboard_tickets_released": released_rows}
        for table_name, stmt in build_purge_statements(user_id):
            result = await self.db.execute(stmt)
            counts[table_name] = result.rowcount  # type: ignore[attr-defined]

        return counts

    async def _mark_user_deleted(self, user: User, reason: str | None) -> None:
        """Mark user as deleted: scrub sensitive PII, set deleted_at timestamp.

        Also scrubs the settings that serve nothing once the account is gone
        (``SCRUBBED_PREFERENCE`` in ``user_column_map``). Preserves email and
        full_name for billing contact purposes.

        Args:
            user: User ORM instance (already locked).
            reason: Deletion reason.
        """
        user.hashed_password = None
        user.oauth_provider = None
        user.oauth_provider_id = None
        user.picture_url = None
        user.home_location_encrypted = None
        # GDPR (audit N-207.2): GPS trail — scrubbed like home_location.
        user.last_known_location_encrypted = None
        user.last_known_location_updated_at = None
        # The person's own phone number and its verification (lot 1 of the
        # phone-as-a-channel programme) — an identity, scrubbed like the address.
        user.phone_number_encrypted = None
        user.phone_number_verified_at = None
        # ADR-079 commit 3 — Personal Journals portrait (synthesis of user
        # description, PII by content). Source entries in `journal_entries`
        # are already purged by `_purge_user_data_tables` via FK CASCADE.
        user.journal_portrait_full = None
        user.journal_portrait_brief = None
        user.journal_portrait_compiled_at = None
        # ADR-292 — what the portrait was compiled from: counts per source,
        # kept only WITH the portrait, so it goes with it.
        user.journal_portrait_sources = None
        # ADR-345 amendment 2026-10-14 — the voices the person chose for LIA: a
        # setting that serves nothing once the account is gone (owner decision),
        # exported while it lives, never kept after.
        user.lia_voices = None
        user.sms_preferences = None
        # The person's external-access switch (spec 2026-11-29): nothing to keep once gone.
        user.external_access_preferences = None
        user.world_preferences = None
        user.world_avatar_preferences = None
        user.world_experience_preferences = None
        user.ingestion_key_encrypted = None
        user.deleted_at = datetime.now(UTC)
        user.deleted_reason = reason

    async def _create_audit_log(
        self,
        user: User,
        admin_user_id: UUID | None,
        reason: str | None,
        counts: dict[str, int],
        request: Request | None,
    ) -> None:
        """Create admin audit log entry for the account deletion.

        Uses UserRepository.create_audit_log() for consistency with existing
        audit log creation pattern throughout the codebase.

        Skipped entirely for an automatic deletion, which has no administrator
        to credit: ``admin_audit_log.admin_user_id`` is a NOT NULL foreign key,
        so writing the line anyway raises and rolls the whole deletion back —
        the account then survives the sweep that was meant to remove it
        (measured 2026-08-06 on the demonstrator's nightly purge, where a
        fresh instance has no superuser at all). The structured log records
        the deletion either way.

        Args:
            user: User ORM instance.
            admin_user_id: Admin performing the deletion, or None when the
                deletion is automatic.
            reason: Deletion reason.
            counts: Purge counts by table.
            request: FastAPI request for IP/user-agent.
        """
        if admin_user_id is None:
            return

        from src.domains.users.repository import UserRepository

        ip_address = resolve_client_ip(request) if request else None
        user_agent = request.headers.get("user-agent") if request else None

        repo = UserRepository(self.db)
        await repo.create_audit_log(
            admin_user_id=admin_user_id,
            action="account_deleted",
            resource_type="user",
            resource_id=user.id,
            details={
                "user_email": user.email,
                "user_name": user.full_name,
                "reason": reason,
                "purge_counts": counts,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )

    async def _invalidate_usage_limit_cache(self, user_id: UUID) -> None:
        """Invalidate usage limit Redis cache for the user.

        Args:
            user_id: User UUID.
        """
        try:
            from src.domains.usage_limits.service import UsageLimitService

            await UsageLimitService.invalidate_cache_static(user_id)
        except Exception as e:
            logger.warning(
                "account_deletion_usage_limit_cache_invalidation_failed",
                user_id=str(user_id),
                error=str(e),
            )
