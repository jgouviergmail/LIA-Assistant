"""Single source of truth classifying user data across tables.

Every SQLAlchemy table is deliberately classified here; the columns of the
``users`` row itself are classified in ``user_column_map``. The CI guard
``tests/unit/domains/users/test_user_data_map_guard.py`` fails on any
unclassified (or stale) entry and cross-checks the USER_PURGED set against
``account_deletion_service.build_purge_statements``, closing the defect class
where a new user-scoped table silently escapes both the account-deletion purge
(ADR-067) and the GDPR export.

Consumers:
    - Account deletion (ADR-067): purge coverage is asserted against this map.
    - GDPR export: exporters are wired against ``ExportPolicy.FULL``
      entries; ``EXCLUDED`` entries never reach an archive.

It is subject to the logical-SLOC cap like any module: when it outgrows it, a
cohesive table family moves to a module of its own (as the ``users`` columns
did, 2026-09-30).
"""

from src.domains.users.user_data_map_authority import AUTHORITY_TABLE_RULES
from src.domains.users.user_data_map_billing import BILLING_TABLE_RULES
from src.domains.users.user_data_map_feed import FEED_TABLE_RULES
from src.domains.users.user_data_map_global import GLOBAL_TABLE_RULES
from src.domains.users.user_data_map_language import LANGUAGE_TABLE_RULES
from src.domains.users.user_data_map_news import NEWS_TABLE_RULES
from src.domains.users.user_data_map_notifications import NOTIFICATION_TABLE_RULES
from src.domains.users.user_data_map_resident import RESIDENT_TABLE_RULES
from src.domains.users.user_data_map_training import TRAINING_TABLE_RULES
from src.domains.users.user_data_map_vault import VAULT_TABLE_RULES
from src.domains.users.user_data_map_workboard import WORKBOARD_TABLE_RULES
from src.domains.users.user_data_map_writing import WRITING_TABLE_RULES
from src.domains.users.user_data_types import PURGED_FULL as _PURGED_FULL
from src.domains.users.user_data_types import UNFINISHED_PRODUCER as _UNFINISHED_PRODUCER
from src.domains.users.user_data_types import (
    ExportPolicy as ExportPolicy,
)
from src.domains.users.user_data_types import (
    TableDataClass as TableDataClass,
)
from src.domains.users.user_data_types import (
    TableRule as TableRule,
)

# Tables that exist at runtime but are NOT SQLAlchemy metadata tables —
# purged out-of-band by the deletion service (LangGraph checkpointer /
# store) or infrastructure-owned (alembic).
EXTERNAL_TABLES: frozenset[str] = frozenset(
    {
        "checkpoints",
        "checkpoint_writes",
        "checkpoint_blobs",
        "store",
        "store_vectors",
        "alembic_version",
    }
)


TABLE_RULES: dict[str, TableRule] = {
    "live_reservations": _UNFINISHED_PRODUCER,
    "conversation_reservation_work": _UNFINISHED_PRODUCER,
    "conversation_reservation_recaps": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.EXCLUDED,
        reason="Temporary encrypted ordinary relay prose cascades with its protected discussion execution.",
    ),
    **TRAINING_TABLE_RULES,
    **LANGUAGE_TABLE_RULES,
    **NEWS_TABLE_RULES,
    **FEED_TABLE_RULES,
    "usage_persistence_batches": TableRule(
        data_class=TableDataClass.BILLING_RETAINED,
        export=ExportPolicy.EXCLUDED,
        reason="Facts-only native usage ingestion receipts; canonical usage logs and summaries supply the portable bill.",
    ),
    "focus_intervals": _PURGED_FULL,
    "focus_attempts": _PURGED_FULL,
    "focus_executions": _UNFINISHED_PRODUCER,
    "focus_outcomes": _PURGED_FULL,
    **WRITING_TABLE_RULES,
    "focus_memberships": _PURGED_FULL,
    "focus_command_receipts": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Bounded private command replay and quota receipts, containing no prose or money.",
    ),
    "account_file_writers": TableRule(
        data_class=TableDataClass.OPERATIONAL_RETAINED,
        export=ExportPolicy.EXCLUDED,
        reason="Content-free unknown filesystem writers; joined completion or attested boot stop alone removes them.",
    ),
    "rag_file_intents": TableRule(
        data_class=TableDataClass.OPERATIONAL_RETAINED,
        export=ExportPolicy.EXCLUDED,
        reason="Server-issued file coordinates retained until exact physical cleanup; no content, no age-based takeover.",
    ),
    "world_message_attempts": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason=(
            "Short-lived direct-message idempotency and spend fences without message bodies; "
            "native token usage exports the billable act. Purged on either participant's deletion."
        ),
    ),
    # ------------------------------------------------------------------
    # The users row: kept, PII-scrubbed column by column (USER_COLUMNS).
    # ------------------------------------------------------------------
    "users": TableRule(
        data_class=TableDataClass.USER_ROW_SCRUBBED,
        export=ExportPolicy.FULL,
        reason="Row kept for billing contact; PII columns scrubbed per USER_COLUMNS; "
        "settings columns exported as the user's preferences.",
    ),
    # ------------------------------------------------------------------
    # User content: purged + exported.
    # ------------------------------------------------------------------
    "conversations": _PURGED_FULL,
    "conversation_operations": TableRule(
        data_class=TableDataClass.OPERATIONAL_RETAINED,
        export=ExportPolicy.EXCLUDED,
        reason="Content-free retired runtime and file identities survive account removal until cleanup succeeds; only successful receipts expire.",
    ),
    "conversation_creation_receipts": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Content-free creation idempotency receipts; retained through discussion deletion, purged with the account.",
    ),
    "conversation_executions": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Content-free invocation authority and recovery state; purged after account writers are stopped.",
    ),
    "conversation_messages": _PURGED_FULL,
    # What was said, kept beyond its discussion (ADR-416): a copy with no link to the
    # discussion, so it leaves with the account, by its age, or when the person asks.
    "exchange_history": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="The words of the person's discussions, theirs and LIA's; outlives a "
        "reset or a deleted discussion, purged with the account.",
    ),
    # Words written while LIA worked, waiting for their turn (ADR-384): the
    # person's own text, exported with them, gone with each discussion.
    "waiting_messages": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.FULL,
        reason="The person's words before they enter a discussion; cascade with it.",
    ),
    "application_commands": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason=(
            "Transient encrypted confirmation, expiry and worker-fencing state; "
            "the conversation and effect ledger already export the user's action record. "
            "Explicitly purged because account deletion keeps a scrubbed users row."
        ),
    ),
    # ------------------------------------------------------------------
    # Peers (peer-connections program): two-sided rows — a user sits on
    # either side, so every table is explicitly purged (users-row soft
    # delete means FK CASCADEs from users never fire). Shares/messages
    # also die with their connection, but are deleted explicitly first
    # for accurate counting (conversation_messages precedent).
    # ------------------------------------------------------------------
    "relation_favorites": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="CRM favorites (starred relationship names) — purged on deletion.",
    ),
    "relation_aliases": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason=(
            "CRM identity merges declared by the user (which spellings are one "
            "person) — purged on deletion."
        ),
    ),
    "relation_debriefs": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason=(
            "The daily relationship debrief: an LLM synthesis of what the "
            "account already holds about one person. Exported because it IS "
            "the reader's own record of a relationship, purged on deletion "
            "like every source it was written from."
        ),
    ),
    "peer_connections": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="User-to-user connection lifecycle rows (either side) — purged on deletion.",
    ),
    "peer_blocks": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Anti-harassment blocks (either side) — purged on deletion.",
    ),
    "peer_domain_shares": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Sharing choices on connections involving the user — purged with them.",
    ),
    "peer_messages": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason=(
            "Relayed correspondence: delivery metadata forever, both texts until "
            "the retention horizon clears them (ADR-186). Exported side-scoped — "
            "each participant gets their own words — and purged on deletion."
        ),
    ),
    "peer_capability_transfers": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Recipient-owned copies; recipient purge deletes, sender erasure anonymizes origin.",
    ),
    "peer_capability_components": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.FULL,
        reason="Durable copy identities cascade from the recipient-owned transfer receipt.",
    ),
    "agent_effects": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason=(
            "Ledger of the external effects performed for this user (ADR-263) — "
            "their own record of what the assistant did, so it leaves with the "
            "archive and dies with the account (owner decision, 2026-09-03)."
        ),
    ),
    "agent_treatments": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason=(
            "Register of what the assistant CONSULTED for this user (ADR-263, "
            "lot 4) — the companion of agent_effects: that one says what was "
            "done, this one what was read to answer. It carries no argument "
            "and no label, so nothing here names a third party; it still "
            "leaves with the archive and dies with the account, because it is "
            "the user's own record of their assistant's work."
        ),
    ),
    "agent_decisions": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason=(
            "Register of the TURNS themselves (ADR-263, lot 6) — the spine the "
            "two others hang off: agent_effects says what was done and "
            "agent_treatments what was read, and both file their rows under a "
            "run_id that this table gives a meaning to. It POINTS at the "
            "request and the answer (SET NULL, so deleting a conversation "
            "leaves a dated tombstone) and copies neither, so it holds no "
            "content of its own. The user's record of their assistant's work: "
            "it leaves with the archive and dies with the account."
        ),
    ),
    "agent_integrity_events": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason=(
            "Gaps in the transparency record itself (ADR-263, lot 8): an effect "
            "performed with no ledger row, a turn whose consultations nobody "
            "collected, a chain that stopped verifying, a sealing pass rolled "
            "back. It holds a bounded classification and no content. Exported "
            "because a user is entitled to know their own record is incomplete, "
            "and purged with the account like the registers it qualifies. Rows "
            "that name no account (a detection with no run context) are "
            "instance-level and stay — they identify nobody."
        ),
    ),
    "ledger_chain": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason=(
            "The tamper-evident chain over the two registers (ADR-263, lot 5). "
            "One chain per ACCOUNT, and that is the decision the whole design "
            "turns on: deleting an account removes a COMPLETE chain instead of "
            "punching a permanent hole in a shared one, which is how "
            "inalterability and the right to erasure coexist. It holds digests "
            "and identifiers only — never content — so exporting it gives the "
            "user their proof without copying anything the registers already "
            "carry."
        ),
    ),
    "peer_image_shares": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason=(
            "Ledger of images shared with a connection (ADR-316): who, with whom, "
            "which copy — no comment is stored. Exported to both sides and purged "
            "on deletion of either."
        ),
    ),
    "peer_access_log": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Cross-user read audit (accessor or owner side) — purged on deletion.",
    ),
    "conversation_audit_log": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="User-scoped conversation audit trail (deletions/exports of threads).",
    ),
    "memories": _PURGED_FULL,
    "journal_entries": _PURGED_FULL,
    "journal_evidence_events": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Versioned journal evidence outcomes and their source references; "
        "portable with the journal, explicitly purged before its entries.",
    ),
    # Bounded pointers from a belief to the turn behind it — never a copy of
    # that turn (the source columns are FKs with ON DELETE SET NULL, so a
    # deleted conversation leaves a dated tombstone). Exported in full: it is
    # the only thing that lets the reader see WHY LIA concluded something, and
    # the export resolves nothing the account does not already own.
    "provenance_references": _PURGED_FULL,
    "psyche_efficacy_episodes": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Private bounded evidence and active explicit feedback; retained across conversation resets, "
        "purged on account deletion or full Psyche reset.",
    ),
    "psyche_states": _PURGED_FULL,
    "psyche_history": _PURGED_FULL,
    # How the account writes (ADR-383): its voice, never its facts, read from its
    # own sent mail and decrypted in the export, where it is the person's record.
    "writing_styles": _PURGED_FULL,
    "user_interests": _PURGED_FULL,
    "interest_notifications": _PURGED_FULL,
    # Habits (ADR-214): derived rhythm profile + discrete learned habits.
    # Hours and domain names only — never message content.
    "user_habit_profiles": _PURGED_FULL,
    "user_habits": _PURGED_FULL,
    # Per-day hour counts only (no content) — survives conversation resets
    # by design, purged with the account and by "forget everything".
    "user_activity_days": _PURGED_FULL,
    # Proposals (ADR-375): facts only (days, hours, counts, ids) and the
    # person's decision — survives conversation resets, purged with the
    # account and by "forget everything".
    "habit_proposals": _PURGED_FULL,
    "heartbeat_notifications": _PURGED_FULL,
    # Proactive discussions (ADR-358, ADR-359): everything a discussion rests on
    # leaves in the archive — the context and its evidence, the runs, the
    # deliveries, the person's exclusions and forgetting marks. Only the support
    # links stay out (each item's exported proofs already name them), and the
    # builder strips the server's own fencing, claim and cache tokens.
    "discussion_preferences": _PURGED_FULL,
    "discussion_openings": _PURGED_FULL,
    "discussion_context_items": _PURGED_FULL,
    "discussion_context_exclusions": _PURGED_FULL,
    "discussion_spend_reservations": _PURGED_FULL,
    "discussion_budget_buckets": _PURGED_FULL,
    "discussion_runs": TableRule(
        TableDataClass.USER_PURGED,
        ExportPolicy.FULL,
        "Each time LIA weighed opening a discussion or rebuilt the context the person asked for: when, how it ended and why, counts only. The fence is redacted.",
    ),
    "discussion_outbox": TableRule(
        TableDataClass.USER_PURGED,
        ExportPolicy.FULL,
        "Whether each published opening reached the person; the attempt token is redacted.",
    ),
    "discussion_context_states": TableRule(
        TableDataClass.USER_PURGED,
        ExportPolicy.FULL,
        "When the context was last forgotten, a pending rebuild, what the last read of each source covered and the sources the person's own rules deny; the ready-context fingerprint is redacted.",
    ),
    "discussion_context_observations": TableRule(
        TableDataClass.USER_PURGED,
        ExportPolicy.FULL,
        "What LIA read of the person's sources to build the context — identity, version, dates, who a fact is about, its sensitive topics and weight, never a body. A checkpoint whose evidence produced no item is in no other record.",
    ),
    "discussion_context_resume_markers": TableRule(
        TableDataClass.USER_PURGED,
        ExportPolicy.FULL,
        "The content-free mark of each version the person had forgotten, which keeps LIA from learning it again.",
    ),
    "discussion_context_supports": TableRule(
        TableDataClass.USER_CASCADE,
        ExportPolicy.EXCLUDED,
        "Duplicate proof links cascade from the explicitly purged context items, whose exported data already includes every proof.",
    ),
    # Anticipated moments (ADR-281): scheduling bookkeeping, not a record.
    # A row says « at this instant there will be something to say about this
    # calendar event » and holds a title, two instants and a score — no
    # attendee, no address, no body. It is EXCLUDED from the export because it
    # is not a trace of what LIA did: a settled row is purged after
    # ``MOMENTS_RETENTION_DAYS``, while the notification it produced lives in
    # ``heartbeat_notifications`` and in ``agent_effects``, both exported.
    # Exporting it would hand someone rows about meetings LIA never mentioned.
    "proactive_moments": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason=(
            "Scheduling bookkeeping for the proactive sweep, self-purging after "
            "the retention. What LIA actually said is exported through "
            "heartbeat_notifications and agent_effects (ADR-281)."
        ),
    ),
    "reminders": _PURGED_FULL,
    # A fired reminder's occurrence, kept while it can be postponed (ADR-268
    # amendment 2026-11-16): a copy of what rang, self-purging after the window.
    "reminder_firings": _PURGED_FULL,
    # Weather alerts (2026-11-20): the person's thresholds, their switch and hours,
    # and what was notified to them — their content, exported and purged.
    "weather_alert_rules": _PURGED_FULL,
    "weather_alert_preferences": _PURGED_FULL,
    "weather_alert_firings": _PURGED_FULL,
    # The inbox analysis (2026-11-24): the person's switch, what LIA said of each mail of
    # their inbox, and the category they gave a sender — their content, exported readable
    # (the words rest encrypted) and purged.
    "mail_analysis_preferences": _PURGED_FULL,
    # The Media section's choices (2026-11-26): the person's country, views, channels.
    "media_preferences": _PURGED_FULL,
    # The films a person keeps to watch (Media, lot G): their own list.
    "media_watchlist": _PURGED_FULL,
    "media_ai_requests": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Content-free replay authority and encrypted fingerprints; canonical usage logs supply the portable bill.",
    ),
    "mail_analysis_items": _PURGED_FULL,
    "mail_analysis_sender_rules": _PURGED_FULL,
    # LIA's own mailbox (2026-12-23): what became of each e-mail the person sent it, and
    # each e-mail LIA sent them — identifiers, instants and outcomes, never a word of an
    # e-mail. Their own record: exported (the claim columns are the server's fencing).
    "lia_mailbox_messages": _PURGED_FULL,
    "lia_mailbox_sent": _PURGED_FULL,
    # An account lived in by a model (2026-12-22): its state, its sessions, its notebook.
    **RESIDENT_TABLE_RULES,
    # Where a record of the Tools came from (the « Source » badge, 2026-11-25): the mail an
    # event, a task or a reminder was made or changed from — the person's own, exported.
    "record_sources": _PURGED_FULL,
    "scheduled_actions": _PURGED_FULL,
    "open_loops": _PURGED_FULL,
    # Workboard (ADR-276): tickets, their lanes, threads, history and order.
    **WORKBOARD_TABLE_RULES,
    # Product analytics (ADR-178): outcome truth + lifecycle events. No FK
    # CASCADE (plain user_id columns) — purged explicitly by the deletion
    # service, exported in full (bounded telemetry, no free text).
    "product_outcomes": _PURGED_FULL,
    "product_events": _PURGED_FULL,
    "phone_calls": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Call records: metadata + synthesis (transcripts never stored, D-8); "
        "callee_phone decrypted by the telephony service at export time.",
    ),
    "health_samples": _PURGED_FULL,
    "sms_messages": _PURGED_FULL,
    **{
        name: TableRule(
            TableDataClass.USER_PURGED,
            ExportPolicy.EXCLUDED,
            "Derived SMS sender resolutions, encrypted and resettable; explicitly purged.",
        )
        for name in ("sms_sender_identities", "sms_identity_states")
    },
    "sms_sender_blocks": _PURGED_FULL,
    "sms_outgoing": TableRule(
        TableDataClass.USER_PURGED,
        ExportPolicy.FULL,
        "The hand-off of each SMS the person sent from LIA (state, author, instants); the "
        "attempt token and the idempotency key are server bookkeeping and stay out.",
    ),
    "sms_sending_settings": TableRule(
        TableDataClass.USER_PURGED,
        ExportPolicy.FULL,
        "The person's activation of SMS sending; the code the iPhone checks and the "
        "destination's digest are a secret and key material, never exported.",
    ),
    "ingestion_sources": _PURGED_FULL,
    **{
        name: TableRule(
            TableDataClass.USER_PURGED,
            ExportPolicy.EXCLUDED,
            "Opaque derived ingestion state or secret credential; explicitly purged on soft deletion.",
        )
        for name in (
            "ingestion_tokens",
            "ingestion_receipts",
            "ingestion_deliveries",
            "sms_search_terms",
        )
    },
    "user_skill_states": _PURGED_FULL,
    "skills": _PURGED_FULL,
    "skill_library_sources": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.FULL,
        reason=(
            "Where a skill installed from a library came from (ADR-327): the "
            "repository, folder and commit the person chose. Cascades from skills; "
            "exported with its skill."
        ),
    ),
    "user_plugins": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Installed Agent Plugins packages (ADR-225): manifest metadata "
        "the user chose to install — no secrets (the spec forbids them in "
        "packages), portable by nature.",
    ),
    "rag_spaces": _PURGED_FULL,
    "attachments": _PURGED_FULL,
    "conversation_attachment_usages": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.EXCLUDED,
        reason=(
            "Derived accepted file-use links; removed with their attachment or discussion. "
            "The original attachment and archived message already belong to the export."
        ),
    ),
    # The answers a person kept (ADR-282): their own copy, purged with them
    # and handed back in full by the export.
    "message_bookmarks": _PURGED_FULL,
    # The hosts a person allowed a sandbox script to reach (ADR-298): their
    # own decisions, purged with them and handed back by the export.
    "sandbox_egress_grants": _PURGED_FULL,
    # The sign-ins a person kept for a site (ADR-403): purged with them, never exported —
    # its rows ARE credentials, whose export would hand a session to whoever holds the file.
    "browser_site_sessions": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Rows carry Fernet-encrypted site session cookies: credentials, never "
        "exported; the settings list shows each kept site and forgets any.",
    ),
    # The acts the person dispensed LIA from asking about (ADR-418).
    **AUTHORITY_TABLE_RULES,
    # The site logins the person keeps for LIA to sign in with (ADR-419).
    **VAULT_TABLE_RULES,
    # External access (spec 2026-11-29): the keys are the person's, their secrets are not data.
    "external_access_grants": _PURGED_FULL,
    "external_access_tokens": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="SHA-256 digests of the keys' secrets: credential material, never exported.",
    ),
    # Meeting recording & minutes (ADR-258). The transcript column is
    # Fernet-encrypted at rest (third parties' speech) and decrypted at export
    # time by the account-export builder so the archive stays readable.
    "meetings": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Meeting records: header, minutes and encrypted transcript "
        "(decrypted at export); audio files exported when kept.",
    ),
    "meeting_templates": _PURGED_FULL,
    # The personal radio (ADR-324): the listener's settings, and the sites they
    # added to their newsroom — purged and handed back with them. The same
    # table holds the shipped catalogue (owner_id NULL), which is the
    # instance's: the purge and the export read the owner's rows only.
    "radio_preferences": _PURGED_FULL,
    "radio_feeds": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="The sites a listener added (owner_id = the account); catalogue rows "
        "have no owner and are not user data.",
    ),
    "radio_news_items": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.EXCLUDED,
        reason="Public articles read from the feeds; those of a listener's own site "
        "go with it by FK cascade, and the site itself is what the export hands back.",
    ),
    "meeting_preferences": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Per-user meeting preferences (engine, language, retention, auto-email) — settings, not secrets.",
    ),
    "user_usage_limits": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Per-user quota configuration — settings, not secrets.",
    ),
    "user_channel_bindings": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Channel links (e.g. Telegram chat binding) — the exporter redacts "
        "verification codes if present.",
    ),
    **NOTIFICATION_TABLE_RULES,
    "account_export_jobs": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Transient export bookkeeping (paths, sizes) — no portability value; "
        "archives on disk are purged with the account.",
    ),
    # ------------------------------------------------------------------
    # User-scoped secret material: purged, never exported.
    # ------------------------------------------------------------------
    "connectors": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Rows carry Fernet-encrypted OAuth credentials/app passwords; "
        "connector configuration has no portability value without them.",
    ),
    "oauth_grants": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Shared encrypted provider tokens and account identifiers are purged, never exported.",
    ),
    "user_mcp_servers": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Rows carry encrypted MCP auth material (tokens, headers).",
    ),
    "skill_keys": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Rows carry the Fernet-encrypted keys a person typed for a skill or a "
        "plugin (ADR-327 amendment 2026-12-04); a variable's name and host have no "
        "portability value without the key.",
    ),
    "user_mcp_tool_choices": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.EXCLUDED,
        reason="A tool's always/never-ask choice (D6) cascades from, and is excluded with, its server.",
    ),
    "user_mcp_server_icons": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.EXCLUDED,
        reason="A product icon found on the public web cascades from, and is excluded with, its server.",
    ),
    "user_mcp_tool_disables": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.EXCLUDED,
        reason="A switched-off tool cascades from, and is excluded with, its server.",
    ),
    "health_metric_tokens": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Ingestion token hashes — secret material, never exported.",
    ),
    "webhook_channels": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Google push channel registry (lot H): channel tokens are secret "
        "material and the rows are transient plumbing with no portability value.",
    ),
    "webauthn_credentials": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="WebAuthn passkey key material (credential id, public key, counter) — "
        "authentication material is never exported.",
    ),
    "user_totp": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Fernet-encrypted TOTP shared secret — authentication material is never exported.",
    ),
    "mfa_backup_codes": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="SHA-256 hashes of single-use MFA backup codes — secret material.",
    ),
    # ------------------------------------------------------------------
    # Cascade children of purged tables (hard-deleted parents ⇒ FK fires).
    # ------------------------------------------------------------------
    "scheduled_action_runs": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.FULL,
        reason=(
            "One row per tick of a routine (ADR-265): outcome, served slot, "
            "attempts, error — the user's own execution history, bounded by "
            "retention. Cascades from scheduled_actions AND users."
        ),
    ),
    "routine_webhook_deliveries": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.EXCLUDED,
        reason=(
            "The calls another system made to a routine's address (ADR-386): "
            "transient inputs of its next run, the body erased once served and "
            "the row purged a week later. The runs they started and their "
            "answers are exported. Cascades from scheduled_actions."
        ),
    ),
    "rag_drive_sources": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.FULL,
        reason="Drive sync source config — exported as part of the space metadata.",
    ),
    "rag_mail_sources": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.FULL,
        reason=(
            "Gmail label source config (ADR-262) — which label a space follows, "
            "exported as part of the space metadata; the indexed threads "
            "themselves are rag_documents."
        ),
    ),
    "rag_documents": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.FULL,
        reason="Document metadata; original files exported per arbitration A5.",
    ),
    "rag_chunks": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.EXCLUDED,
        reason="Derived data (chunks/embeddings) — rebuildable, no portability value (A5).",
    ),
    # Billing history: retained post-deletion (ADR-067), exportable usage data.
    **BILLING_TABLE_RULES,
    # Global (non-user) tables: config, pricing, catalogs, admin records.
    **GLOBAL_TABLE_RULES,
}
