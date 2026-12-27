"""Archive builder for full-account exports (security program D3).

Metadata-driven by design: the table set comes from ``user_data_map``
(ExportPolicy.FULL only — EXCLUDED tables can never leak by construction),
rows are serialized generically per table, secret-bearing columns are
redacted by an explicit, tested list, and sealed columns leave decrypted
(portability means readable data): a table's through ``_DECRYPTED_COLUMNS`` /
``_OPENED_COLUMNS``, the users row's through its owning domains' readers
(``profile``, ADR-145 amendment 2026-12-16).
Binary files are copied as ``file_roots`` decides for every per-account
storage root (attachments and knowledge originals since arbitration A5, kept
meeting recordings and the skills the person wrote since 2026-12-16); derived
data (chunks, vectors) is excluded.
"""

import json
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import structlog
from pgvector.sqlalchemy import Vector
from sqlalchemy import Select, exists, or_, select

from src.core.config import settings
from src.core.i18n import normalize_language, resolve_language
from src.core.i18n_account_export import render_export_heading, render_export_turn
from src.core.retention import published_deadline
from src.core.security.utils import decrypt_data
from src.domains.account_export.archive_stream import (
    ExportTooLargeError as ExportTooLargeError,
)
from src.domains.account_export.archive_stream import (
    run_disk_io,
    write_streaming_archive,
)
from src.domains.account_export.file_roots import file_selections
from src.domains.account_export.profile import UNREADABLE, profile_values
from src.domains.account_export.publication import (
    ExportInvalidatedError as ExportInvalidatedError,
)
from src.domains.account_export.publication import (
    publish_archive,
)
from src.domains.conversations.exchange_history_models import AUTHOR_BY_ROLE
from src.domains.focus.export import FOCUS_EXPORT_TABLES, focus_export_query
from src.domains.shared.markdown_literal import literal_quote, markdown_data_literal
from src.domains.training.export import TRAINING_EXPORT_TABLES, training_export_query
from src.domains.users.models import User
from src.domains.users.user_data_map import TABLE_RULES, ExportPolicy, TableDataClass
from src.domains.vault.export import exported_username
from src.infrastructure.database.session import Base, get_db_context

logger = structlog.get_logger(__name__)


# Owner column when it is not ``user_id``.
_OWNER_COLUMN_OVERRIDES: dict[str, str] = {
    "skills": "owner_id",
    # Peers: deliberately ONE-sided scopes where the other side would leak.
    # peer_blocks by blocker only — an archive must never reveal who blocked
    # the requester (hide-existence, peers spec §12.2). Shares by owner only —
    # incoming shares are the OTHER user's choices, not the requester's data.
    "peer_blocks": "blocker_id",
    "peer_domain_shares": "owner_user_id",
    # Ticket categories (ADR-276): the owner's own lanes. One-sided on purpose
    # — a peer holding a ticket filed under one reads its name on their board,
    # and the name stays the owner's data.
    "workboard_categories": "owner_user_id",
    # The personal radio (ADR-324): the sites a listener added. The catalogue's
    # rows share the table with no owner, so they never match.
    "radio_feeds": "owner_id",
}

# Columns stripped from exported rows even on FULL tables: secrets, key
# material, or server-internal bookkeeping. Asserted by the exclusion test.
_REDACTED_COLUMNS: dict[str, frozenset[str]] = {
    "writing_exports": frozenset({"fingerprint"}),
    # Delivery checkpoints are not correspondence; neither side may export them.
    "peer_messages": frozenset(
        {
            "prepared_text_encrypted",
            "claim_token",
            "claim_generation",
            "lease_expires_at",
            "generation_started",
        }
    ),
    # Proactive discussions: the server's own fencing, claim and cache tokens.
    "discussion_context_states": frozenset({"ready_context"}),
    "discussion_outbox": frozenset({"attempt_token"}),
    # A notebook term's keyed identity is owner-keyed material, never data of its own.
    "language_notebook_entries": frozenset({"fingerprint"}),
    "discussion_preferences": frozenset({"active_run_id", "lease_until", "run_fence"}),
    "discussion_runs": frozenset({"fence"}),
    "peer_capability_transfers": frozenset(
        {"snapshot", "lease_owner", "lease_expires_at", "fence"}
    ),
    "phone_calls": frozenset({"return_webhook_encrypted"}),
    # ADR-386: a routine's address opens a public door and its secret signs for
    # it; neither leaves the server after the answer that drew the secret.
    "scheduled_actions": frozenset({"webhook_key", "webhook_secret"}),
    "sms_messages": frozenset({"sender_hash", "receipt_id"}),
    "sms_sender_blocks": frozenset({"sender_hash"}),
    "sms_outgoing": frozenset({"attempt_token", "idempotency_key"}),
    # The code the iPhone obeys is a credential; the digests (of the address, of the code
    # e-mailed to prove a new one) are owner-keyed material.
    "sms_sending_settings": frozenset(
        {"code_encrypted", "destination_digest", "pending_code_digest"}
    ),
    # The inbox analysis: a sender's digest is owner-keyed material, a claim is the
    # server's own fencing.
    "mail_analysis_items": frozenset({"sender_digest", "claim_token", "claimed_at"}),
    "mail_analysis_sender_rules": frozenset({"sender_digest"}),
    "mail_analysis_preferences": frozenset({"sync_claim_token", "sync_claimed_at"}),
    # LIA's own mailbox: the claim of a turn is the server's own fencing.
    "lia_mailbox_messages": frozenset(
        {"claim_token", "claimed_at", "worker_boot_id", "liveness_attested"}
    ),
    # A lived-in account: the claim of its running session is the server's own fencing.
    "residents": frozenset({"claim_token", "claimed_at", "worker_boot_id", "liveness_attested"}),
    "news_sources": frozenset(
        {"claim_token", "claim_fence", "claimed_at", "manual_requested_by", "manual_requested_at"}
    ),
    # ADR-419: a kept password or authenticator key never leaves the server; the identifier
    # leaves opened (below).
    "vault_logins": frozenset({"password_sealed", "authenticator_sealed"}),
}

# Fernet-encrypted columns that MUST leave the archive decrypted
# (portability means readable data). Undecryptable values degrade to a
# marker instead of failing the whole export.
_DECRYPTED_COLUMNS: dict[str, frozenset[str]] = {
    "training_payloads": frozenset({"content_encrypted"}),
    "training_saved_outcomes": frozenset({"content_encrypted"}),
    "training_mail_payloads": frozenset({"body_encrypted", "html_encrypted"}),
    "language_learners": frozenset({"goals_encrypted"}),
    "language_notebook_entries": frozenset({"content_encrypted"}),
    "focus_intervals": frozenset({"content_encrypted"}),
    "focus_attempts": frozenset({"input_encrypted", "result_encrypted"}),
    "focus_outcomes": frozenset({"content_encrypted", "coach_encrypted"}),
    "writing_documents": frozenset({"title_encrypted", "original_encrypted"}),
    "writing_revisions": frozenset({"content_encrypted"}),
    "writing_proposals": frozenset({"payload_encrypted"}),
    "phone_calls": frozenset({"callee_phone"}),
    "sms_messages": frozenset({"sender_encrypted", "body_encrypted"}),
    "sms_sender_blocks": frozenset({"sender_encrypted"}),
    # ADR-394: the address the person proved theirs for the SMS commands, and the one being
    # proved — theirs, readable (it left as ciphertext from v6.0.0 to 2026-12-16).
    "sms_sending_settings": frozenset({"destination_encrypted", "pending_destination_encrypted"}),
    "ingestion_sources": frozenset({"label_encrypted"}),
    # External access (spec 2026-11-29): the person's words for each device.
    "external_access_grants": frozenset({"label_encrypted"}),
    # A lived-in account (spec 2026-12-22): why it was paused, its line for its next wake,
    # and the notebook of the model that lives there — the account's own, readable.
    "residents": frozenset({"pause_note_encrypted", "rest_line_encrypted"}),
    "resident_notes": frozenset({"text_encrypted"}),
    # ADR-258: the meeting transcript rests encrypted (third parties' speech)
    # and leaves the archive readable — it is the user's own record.
    "meetings": frozenset({"transcript_encrypted"}),
    # ADR-263: the ledger rests encrypted (a label names people, a result can
    # quote a third party) and leaves the archive readable — portability means
    # readable data, and these are the user's own actions.
    "agent_effects": frozenset({"label", "result_payload"}),
    # ADR-383: how the person writes rests encrypted and leaves readable — theirs.
    "writing_styles": frozenset({"profile_encrypted"}),
    # ADR-418 C4: the words of their own message that dispensed an act — theirs, readable.
    "act_message_waivers": frozenset({"passage_encrypted"}),
    # The inbox analysis: who wrote, the subject and what LIA said of each mail, and the
    # senders the person gave a category to — theirs, readable.
    "mail_analysis_items": frozenset({"header_encrypted", "analysis_encrypted"}),
    "mail_analysis_sender_rules": frozenset({"sender_encrypted"}),
    # The « Source » badge: who wrote the mail a record came from, and its subject — theirs.
    "record_sources": frozenset({"mail_words_encrypted"}),
    "news_sources": frozenset({"url_encrypted"}),
    "news_subscriptions": frozenset({"label_encrypted"}),
    "news_topics": frozenset({"content_encrypted"}),
    "news_saved_articles": frozenset({"content_encrypted", "source_label_encrypted"}),
    "news_translations": frozenset({"view_encrypted"}),
}

# Columns sealed by their own domain's cipher, not Fernet, leave readable through that
# domain's door; an unreadable one degrades to the same marker.
_OPENED_COLUMNS: dict[str, dict[str, Callable[[str, Mapping[str, Any]], str]]] = {
    # ADR-419: the identifier the person kept for a site — theirs, readable.
    "vault_logins": {"username_sealed": exported_username},
}

# Tables whose rows resolve through a parent (no owner column of their own).
_VIA_PARENT: dict[str, tuple[str, str, str]] = {
    "peer_capability_components": ("peer_capability_transfers", "transfer_id", "recipient_id"),
    # table → (parent_table, local_fk_column, parent_owner_column)
    "conversation_messages": ("conversations", "conversation_id", "user_id"),
    "writing_revisions": ("writing_documents", "document_id", "user_id"),
    "writing_proposals": ("writing_documents", "document_id", "user_id"),
    # Workboard (ADR-276): a ticket's thread and history reach the archive
    # through the ticket the requester OWNS. What a peer wrote on someone
    # else's ticket belongs to that ticket's owner, and the peer's own archive
    # carries the ticket row itself (two-sided, below).
    "workboard_comments": ("workboard_tickets", "ticket_id", "owner_user_id"),
    "workboard_ticket_events": ("workboard_tickets", "ticket_id", "owner_user_id"),
    # Both ends of an order are on one owner's board (the link service refuses
    # any other), so the following ticket alone reaches every link.
    "workboard_ticket_links": ("workboard_tickets", "successor_id", "owner_user_id"),
    "rag_drive_sources": ("rag_spaces", "space_id", "user_id"),
    "rag_documents": ("rag_spaces", "space_id", "user_id"),
    "skill_library_sources": ("skills", "skill_id", "owner_id"),
}

# Columns of a two-sided row that belong to ONE participant only. The archive
# gives each side THEIR OWN words and never the other's: on a relayed message
# the sender wrote the directive and the recipient received their assistant's
# rendering, and crossing the two would undo the relay itself (ADR-186 §2) —
# the recipient would read the raw instruction instead of the wording they
# actually got, and the sender would discover the other assistant's tone.
# Same doctrine as `_OWNER_COLUMN_OVERRIDES` above, one column finer.
_SIDE_SCOPED_COLUMNS: dict[str, tuple[tuple[str, str], ...]] = {
    # table → ((column, the column naming its rightful owner), …)
    "peer_messages": (("content", "sender_id"), ("delivered_text", "recipient_id")),
}

# Two-sided tables (peers program): a row belongs to the archive when the
# requester sits on EITHER column — connections, relayed correspondence and
# the cross-user read audit are genuinely shared records.
_TWO_SIDED: dict[str, tuple[str, str]] = {
    "peer_capability_transfers": ("sender_id", "recipient_id"),
    # table → (side_a_column, side_b_column)
    "peer_connections": ("user_a_id", "user_b_id"),
    "peer_messages": ("sender_id", "recipient_id"),
    "peer_image_shares": ("sender_id", "recipient_id"),
    "peer_access_log": ("accessor_id", "owner_id"),
    # A ticket is on the archive of whoever OWNS it and of whoever HOLDS it:
    # the board of user U is « owner = U or assignee = U », and an archive
    # that showed only one of the two would omit half of somebody's board.
    "workboard_tickets": ("owner_user_id", "assignee_user_id"),
}


def exportable_tables() -> list[str]:
    """Tables the archive must cover (FULL policy, user-scoped)."""
    return sorted(
        name
        for name, rule in TABLE_RULES.items()
        if rule.export is ExportPolicy.FULL
        and rule.data_class
        in (
            TableDataClass.USER_PURGED,
            TableDataClass.USER_CASCADE,
            TableDataClass.BILLING_RETAINED,
        )
    )


def _json_default(value: Any) -> str:
    """Serialize non-JSON scalars (UUID, datetime, bytes) readably."""
    if isinstance(value, bytes):
        return value.hex()
    return str(value)


def _fernet_opened(value: str, _row: Mapping[str, Any]) -> str:
    """A Fernet-encrypted column, decrypted."""
    return decrypt_data(value)


def _column_opener(table_name: str, column: str) -> Callable[[str, Mapping[str, Any]], str] | None:
    """How one column leaves the archive readable; None when it leaves as stored."""
    if column in _DECRYPTED_COLUMNS.get(table_name, frozenset()):
        return _fernet_opened
    return _OPENED_COLUMNS.get(table_name, {}).get(column)


def _row_to_dict(table_name: str, row: Any, user_id: UUID) -> dict[str, Any]:
    """Serialize one SQLAlchemy Row with redaction and opening applied.

    Args:
        table_name: Table the row came from.
        row: The SQLAlchemy Row.
        user_id: The requester — decides which side-scoped columns are theirs.
    """
    redacted = _REDACTED_COLUMNS.get(table_name, frozenset())
    # Columns of this row that belong to the OTHER participant.
    not_mine = {
        column
        for column, owner_column in _SIDE_SCOPED_COLUMNS.get(table_name, ())
        if row._mapping.get(owner_column) != user_id
    }
    output: dict[str, Any] = {}
    for key, value in row._mapping.items():
        if key in redacted or key in not_mine:
            continue
        opener = _column_opener(table_name, key)
        if opener is not None and isinstance(value, str) and value:
            # Best-effort opening: an unreadable historical value must not
            # sink the whole archive.
            opened = UNREADABLE
            with suppress(Exception):
                opened = opener(value, row._mapping)
            output[key] = opened
            continue
        output[key] = value
    return output


def _table_query(table_name: str, user_id: UUID) -> Select[tuple[object, ...]]:
    if table_name in TRAINING_EXPORT_TABLES:
        return training_export_query(table_name, user_id)
    if table_name in FOCUS_EXPORT_TABLES:
        return focus_export_query(table_name, user_id)
    table = Base.metadata.tables[table_name]
    if table_name == "news_sources":
        subscriptions = Base.metadata.tables["news_subscriptions"]
        selected = select(subscriptions.c.source_id).where(subscriptions.c.user_id == user_id)
        query = select(table).where(
            or_(table.c.user_id == user_id, table.c.user_id.is_(None) & table.c.id.in_(selected))
        )
    elif table_name == "peer_capability_transfers":
        components = Base.metadata.tables["peer_capability_components"]
        published = exists(
            select(components.c.id).where(
                components.c.transfer_id == table.c.id, components.c.resource_id.is_not(None)
            )
        )
        query = select(table).where(
            or_(table.c.sender_id == user_id, (table.c.recipient_id == user_id) & published)
        )
    elif table_name in _VIA_PARENT:
        parent_name, fk_column, parent_owner = _VIA_PARENT[table_name]
        parent = Base.metadata.tables[parent_name]
        subquery = select(parent.c.id).where(parent.c[parent_owner] == user_id)
        query = select(table).where(table.c[fk_column].in_(subquery))
    elif table_name in _TWO_SIDED:
        side_a, side_b = _TWO_SIDED[table_name]
        query = select(table).where(or_(table.c[side_a] == user_id, table.c[side_b] == user_id))
    else:
        owner_column = _OWNER_COLUMN_OVERRIDES.get(table_name, "user_id")
        query = select(table).where(table.c[owner_column] == user_id)

    event_column = {
        "sms_messages": "received_at",
        "agent_effects": "claimed_at",
        "agent_treatments": "occurred_at",
        "agent_decisions": "started_at",
        "ledger_chain": "seq",
        # When it was SAID: an exchange adopted at the upgrade was created that day.
        "exchange_history": "written_at",
    }.get(table_name, "created_at")
    ordering = [table.c[event_column]] if event_column in table.c else []
    # A vector is derived from words the row already carries (a memory, a journal
    # entry, an exchange): by its TYPE it stays in the database, never read for an
    # archive it has no place in.
    carried = [column for column in table.c if not isinstance(column.type, Vector)]
    return query.with_only_columns(*carried).order_by(*ordering, *table.primary_key.columns)


def export_deadline(table_name: str, row: dict[str, object]) -> datetime | None:
    """The deadline one exported row sets on its archive, published in the row itself.

    A Focus or Theatre record kept until its owner deletes it has none: the archive
    states no deadline for it, and it never shortens the archive's own life.

    Args:
        table_name: The exported table.
        row: The row about to be written; its ``expires_at`` is rewritten as read.

    Returns:
        The row's own deadline, or None when it has none.
    """
    if table_name not in FOCUS_EXPORT_TABLES | TRAINING_EXPORT_TABLES:
        return None
    stored = row.get("expires_at")
    if not isinstance(stored, datetime):
        return None
    deadline = published_deadline(stored)
    row["expires_at"] = deadline
    return deadline


async def _iter_table_rows(table_name: str, user_id: UUID) -> AsyncGenerator[dict[str, object]]:
    """Core rows use a dedicated server cursor; no ORM identity map can grow."""
    async with get_db_context() as db:
        result = await db.stream(_table_query(table_name, user_id).execution_options(yield_per=64))
        try:
            async for partition in result.partitions(64):
                for row in partition:
                    yield _row_to_dict(table_name, row, user_id)
        finally:
            await result.close()


async def _fetch_table_rows(table_name: str, user_id: UUID) -> list[dict[str, object]]:
    """Compatibility for small diagnostic callers; full exports use the iterator."""
    return [row async for row in _iter_table_rows(table_name, user_id)]


async def _fetch_user_profile(user_id: UUID) -> dict[str, Any]:
    """Export the users row as its owner may read it (``profile.profile_values``)."""
    async with get_db_context() as db:
        result = await db.execute(select(User).where(User.id == user_id))
        return profile_values(result.scalar_one())


def _render_conversations(rows: list[dict[str, Any]], language: str) -> str:
    """The conversation, as it was read — each message opens on who spoke."""
    lines = [f"# {render_export_heading('conversations', language)}\n"]
    for row in rows:
        lines.append(
            render_export_turn(
                str(row.get("role", "?")),
                row.get("created_at", ""),
                row.get("content") or "",
                language,
            )
        )
    return "\n".join(lines)


def _render_exchanges(rows: list[dict[str, Any]], language: str) -> str:
    """What was said, kept beyond its discussion (ADR-416): who said it, when, the words.

    The history names an author where the archive names a role: each exchange opens on
    the speaker the conversations open on.
    """
    role_of = {author.value: role for role, author in AUTHOR_BY_ROLE.items()}
    lines = [f"# {render_export_heading('exchanges', language)}\n"]
    for row in rows:
        author = str(row.get("author", "?"))
        lines.append(
            render_export_turn(
                role_of.get(author, author),
                row.get("written_at", ""),
                row.get("words") or "",
                language,
            )
        )
    return "\n".join(lines)


def _render_journal(rows: list[dict[str, Any]], language: str) -> str:
    """The personal journal, newest entries as written."""
    lines = [f"# {render_export_heading('journals', language)}\n"]
    for row in rows:
        lines.append(f"## {row.get('created_at', '')}\n\n{row.get('content', '')}\n")
    return "\n".join(lines)


def _render_memories(rows: list[dict[str, Any]], language: str) -> str:
    """What LIA remembers, one line each."""
    lines = [f"# {render_export_heading('memories', language)}\n"]
    for row in rows:
        lines.append(f"- {row.get('content', '')}\n")
    return "\n".join(lines)


def _render_effects(rows: list[dict[str, Any]], language: str) -> str:
    """The action register, in the reader's language (ADR-263).

    The stored label is ``{i18n_key, values}``, never a sentence, so it is
    rendered HERE — an archive requested in German reads in German about an
    action taken while the interface was in French.

    Refused and abandoned effects are kept: a register that showed only what
    succeeded would be an advertisement, not a record.
    """
    from src.core.i18n_effects import render_effect_heading, render_effect_label

    lines = [f"# {render_effect_heading(language)}\n"]
    for row in rows:
        label = row.get("label")
        if isinstance(label, str):
            try:
                label = json.loads(label)
            except TypeError, ValueError:
                label = None
        sentence = render_effect_label(label, language)
        status = row.get("status", "?")
        stamp = row.get("claimed_at", "")
        marker = {"succeeded": "✓", "failed": "✗", "refused": "⊘"}.get(str(status), "·")
        lines.append(f"- {marker} {stamp} — {sentence} ({status})")
    return "\n".join(lines) + "\n"


def _render_treatments(rows: list[dict[str, Any]], language: str) -> str:
    """The consultation register, in the reader's language (ADR-263, lot 4).

    The companion of :func:`_render_effects`, and the one that answers the
    question a person actually asks: not *what did the assistant do* but *what
    did it look at*. Its wording is the DOMAIN — "E-mails", never
    ``get_email_details_tool`` — because a consultation records the capability
    and nothing of the call. The tool name travels beside it, so the technical
    half is present without being the half a reader must decode.

    Args:
        rows: The register's rows, oldest first.
        language: The reader's language.

    Returns:
        One markdown line per consultation.
    """
    from src.core.i18n_treatments import render_treatment_domain, render_treatment_heading
    from src.domains.agents.effects.treatment_labels import treatment_domain

    lines = [f"# {render_treatment_heading(language)}\n"]
    for row in rows:
        tool_name = str(row.get("tool_name", ""))
        domain = render_treatment_domain(treatment_domain(tool_name), language)
        marker = "✓" if row.get("outcome") == "ok" else "✗"
        duration = row.get("duration_ms")
        suffix = f" — {duration} ms" if isinstance(duration, int) else ""
        lines.append(f"- {marker} {row.get('occurred_at', '')} — {domain} ({tool_name}){suffix}")
    return "\n".join(lines) + "\n"


def _render_decisions(rows: list[dict[str, Any]], language: str) -> str:
    """The turns themselves, in the reader's language (ADR-263, lot 6).

    The archive already carries the conversations; what this adds is what a
    transcript shows badly — the turns that did NOT end in an answer, and the
    ones that were stopped for a confirmation and resumed.

    Args:
        rows: The register's rows, oldest first.
        language: The reader's language.

    Returns:
        One markdown line per turn.
    """
    from src.core.i18n_treatments import (
        render_decision_heading,
        render_decision_outcome,
        render_stop_reason,
    )

    lines = [f"# {render_decision_heading(language)}\n"]
    for row in rows:
        outcome = render_decision_outcome(str(row.get("outcome", "")), language)
        stopped = row.get("stop_reason")
        if stopped:
            outcome = f"{outcome} ({render_stop_reason(str(stopped), language)})"
        segments = row.get("segments")
        resumed = f" ×{segments}" if isinstance(segments, int) and segments > 1 else ""
        steps = row.get("plan_step_count")
        plan = f" — {steps}" if isinstance(steps, int) and steps else ""
        lines.append(
            f"- {row.get('started_at', '')} — {row.get('execution_mode', '')}"
            f"{plan} → {outcome}{resumed}"
        )
    return "\n".join(lines) + "\n"


def _render_sms(rows: list[dict[str, object]], language: str) -> str:
    lines = ["# SMS\n"]
    for row in rows:
        sender = markdown_data_literal(" ".join(str(row.get("sender_encrypted", "")).split()))
        body = literal_quote(str(row.get("body_encrypted", "")), strict=True)
        lines.append(f"## {row.get('received_at', '')} — {sender}\n\n{body}\n")
    return "\n".join(lines)


def _render_chain(rows: list[dict[str, Any]], language: str) -> str:
    """The chain, as an ATTESTATION rather than ten thousand hashes.

    The raw entries travel in the structured half of the archive, where a tool
    can walk them. What a person needs from them is three facts: how much of
    their history is sealed, until when, and the one value to write down —
    comparing that head hash later is what detects a rewrite of the chain AND
    its rows at once.

    Args:
        rows: The chain's entries, oldest first.
        language: The reader's language.

    Returns:
        A short attestation; hash lines would be noise nobody can act on.
    """
    from src.core.i18n_treatments import render_chain_attestation

    return render_chain_attestation(
        language,
        entries=len(rows),
        sealed_until=str(rows[-1].get("occurred_at", "")) if rows else "",
        head_hash=str(rows[-1].get("entry_hash", "")) if rows else "",
    )


#: table → renderer. A dispatch table rather than an ``if`` cascade, the same
#: shape ``drafts/preview_renderer`` uses: a fourth branch is where a cascade
#: starts costing complexity, and every renderer here is one small function.
_MARKDOWN_RENDERERS: dict[str, Callable[[list[dict[str, Any]], str], str]] = {
    "conversation_messages": _render_conversations,
    "exchange_history": _render_exchanges,
    "journal_entries": _render_journal,
    "memories": _render_memories,
    "agent_effects": _render_effects,
    "agent_treatments": _render_treatments,
    "agent_decisions": _render_decisions,
    "ledger_chain": _render_chain,
    "sms_messages": _render_sms,
}


def _render_markdown(
    table_name: str, rows: list[dict[str, Any]], language: str | None = None
) -> str | None:
    """Human-readable rendering for the narrative domains (spec: dual format).

    Args:
        table_name: The exported table.
        rows: Its rows, already decrypted and redacted.
        language: The reader's language — every heading, speaker and
            register line is ours and follows it; the person's own words
            (messages, journal entries, memories) are exported unchanged.

    Returns:
        The markdown, or None for a table with no readable form.
    """
    renderer = _MARKDOWN_RENDERERS.get(table_name)
    return renderer(rows, resolve_language(language)) if renderer else None


def _prepare_exports_dir(exports_dir: Path) -> None:
    """The account's export directory, created private and never reached through a link."""
    if exports_dir.is_symlink():
        raise ExportInvalidatedError("invalid_export_directory")
    exports_dir.mkdir(parents=True, exist_ok=True, mode=0o700)


def _discard_build(tmp_path: Path, final_path: Path | None) -> None:
    """Remove what a build that did not complete left: its working file, its published one."""
    tmp_path.unlink(missing_ok=True)
    if final_path is not None:
        final_path.unlink(missing_ok=True)


async def build_export_archive(user_id: UUID, job_id: UUID) -> tuple[Path, int]:
    """Stream a complete archive on the destination filesystem, with bounded RAM."""
    profile = await _fetch_user_profile(user_id)
    tables = exportable_tables()
    selections = await file_selections(user_id)
    exports_dir = Path(settings.exports_storage_path) / str(user_id)
    await run_disk_io(_prepare_exports_dir, exports_dir)
    final_path = exports_dir / f"{job_id}.zip"
    tmp_path = exports_dir / f".{job_id}.building.zip"
    published = False
    content_deadline: datetime | None = None

    async def rows_with_lifetime(table_name: str, owner: UUID) -> AsyncGenerator[dict[str, object]]:
        """The archive cannot outlive its earliest included transient content."""
        nonlocal content_deadline
        async for row in _iter_table_rows(table_name, owner):
            deadline = export_deadline(table_name, row)
            if deadline is not None:
                content_deadline = min(content_deadline, deadline) if content_deadline else deadline
            yield row

    try:
        await write_streaming_archive(
            tmp_path,
            profile,
            user_id,
            tables,
            rows_with_lifetime,
            _render_markdown,
            normalize_language(profile.get("language")),
            selections,
        )
        async with get_db_context() as db:
            await publish_archive(
                db,
                user_id,
                job_id,
                int(profile.get("extraction_revision") or 0),
                tmp_path,
                final_path,
                content_deadline=content_deadline,
            )
            published = True
    except BaseException:
        # ONE disk call: run_disk_io sees it through a cancellation re-delivered meanwhile.
        await run_disk_io(_discard_build, tmp_path, final_path if published else None)
        raise
    size = (await run_disk_io(final_path.stat)).st_size
    logger.info(
        "account_export_archive_built",
        user_id=str(user_id),
        job_id=str(job_id),
        size_bytes=size,
        tables=len(tables),
        built_at=datetime.now(UTC).isoformat(),
    )
    return final_path, size
