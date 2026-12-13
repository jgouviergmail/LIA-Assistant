"""Export completeness + exclusion guards (security program D3).

Extends the Lot 0 classification guard to the archive builder: every table
classified FULL must be resolvable by the generic exporter (owner column or
parent route EXISTS in the metadata), redaction/decryption specs must
reference real columns, and EXCLUDED tables can never appear in the
exportable set — by construction AND by assertion. The users row leaves its
secrets out and keeps every setting, one erased with the account included.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from pgvector.sqlalchemy import Vector

from src.domains.account_export import builder
from src.domains.account_export.builder import (
    _DECRYPTED_COLUMNS,
    _OPENED_COLUMNS,
    _OWNER_COLUMN_OVERRIDES,
    _REDACTED_COLUMNS,
    _SIDE_SCOPED_COLUMNS,
    _TWO_SIDED,
    _VIA_PARENT,
    _row_to_dict,
    _table_query,
    exportable_tables,
)
from src.domains.users.models import User
from src.domains.users.user_column_map import USER_COLUMNS, UserColumnClass
from src.domains.users.user_data_map import TABLE_RULES, ExportPolicy
from src.infrastructure.database.registry import import_all_models
from src.infrastructure.database.session import Base

import_all_models()


@pytest.mark.unit
class TestExportCoverage:
    """Every FULL table is exportable; no EXCLUDED table ever is."""

    def test_every_full_table_is_resolvable(self) -> None:
        """The generic exporter must know how to scope each FULL table."""
        unresolvable: list[str] = []
        for table_name in exportable_tables():
            table = Base.metadata.tables[table_name]
            if table_name in _VIA_PARENT:
                parent_name, fk_column, parent_owner = _VIA_PARENT[table_name]
                parent = Base.metadata.tables[parent_name]
                if fk_column not in table.c or parent_owner not in parent.c:
                    unresolvable.append(table_name)
                continue
            if table_name in _TWO_SIDED:
                side_a, side_b = _TWO_SIDED[table_name]
                if side_a not in table.c or side_b not in table.c:
                    unresolvable.append(table_name)
                continue
            owner = _OWNER_COLUMN_OVERRIDES.get(table_name, "user_id")
            if owner not in table.c:
                unresolvable.append(table_name)
        assert not unresolvable, (
            f"FULL tables the exporter cannot scope: {unresolvable} — add an "
            "owner override or a _VIA_PARENT route in builder.py."
        )

    def test_no_excluded_table_in_exportable_set(self) -> None:
        """EXCLUDED tables (secret material) can never reach an archive."""
        excluded = {
            name for name, rule in TABLE_RULES.items() if rule.export is ExportPolicy.EXCLUDED
        }
        leak = excluded & set(exportable_tables())
        assert not leak, f"EXCLUDED tables leaked into the export set: {sorted(leak)}"

    def test_secret_tables_are_excluded(self) -> None:
        """The audited secret-material tables stay out of every archive."""
        exportable = set(exportable_tables())
        for secret_table in (
            "connectors",
            "user_mcp_servers",
            "health_metric_tokens",
            "user_fcm_tokens",
            "webauthn_credentials",
            "user_totp",
            "mfa_backup_codes",
        ):
            assert secret_table not in exportable, f"{secret_table} must never be exported"

    def test_a_routine_leaves_without_its_address_or_its_secret(self) -> None:
        """ADR-386: the key opens a public door and the secret signs for it."""
        owner = uuid4()
        row = _row_to_dict(
            "scheduled_actions",
            SimpleNamespace(
                _mapping={
                    "user_id": owner,
                    "title": "Door",
                    "trigger_kind": "webhook",
                    "webhook_key": "AbCdEfGhIjKlMnOpQrStUvWxYz012345",  # gitleaks:allow
                    "webhook_secret": "gAAAAAB-ciphertext",
                }
            ),
            owner,
        )

        assert row["title"] == "Door" and row["trigger_kind"] == "webhook"
        assert "webhook_key" not in row and "webhook_secret" not in row
        assert "routine_webhook_deliveries" not in exportable_tables()

    def test_redaction_and_decryption_specs_reference_real_columns(self) -> None:
        """A renamed column must break these specs loudly, not silently."""
        opened = {table: frozenset(columns) for table, columns in _OPENED_COLUMNS.items()}
        for spec in (_REDACTED_COLUMNS, _DECRYPTED_COLUMNS, opened):
            for table_name, columns in spec.items():
                table = Base.metadata.tables[table_name]
                missing = columns - set(table.c.keys())
                assert not missing, f"{table_name}: unknown columns in spec: {sorted(missing)}"

    def test_a_kept_login_leaves_with_its_identifier_and_never_its_password(self) -> None:
        """ADR-419: the identifier is the person's, readable; the password stays home."""
        from src.domains.vault.crypto import seal

        owner, login = uuid4(), uuid4()
        row = _row_to_dict(
            "vault_logins",
            SimpleNamespace(
                _mapping={
                    "id": login,
                    "user_id": owner,
                    "site": "example.org",
                    "username_sealed": seal(
                        "person@example.org", user_id=owner, login_id=login, field="username"
                    ),
                    "password_sealed": seal(
                        "hunter2", user_id=owner, login_id=login, field="password"
                    ),
                }
            ),
            owner,
        )

        assert row["site"] == "example.org"
        assert row["username_sealed"] == "person@example.org"
        assert "password_sealed" not in row

    def test_a_login_whose_seal_no_longer_opens_leaves_the_marker(self) -> None:
        """An unreadable identifier never sinks the archive."""
        owner = uuid4()
        row = _row_to_dict(
            "vault_logins",
            SimpleNamespace(
                _mapping={"id": uuid4(), "user_id": owner, "username_sealed": "v1:broken"}
            ),
            owner,
        )

        assert row["username_sealed"] == "[undecryptable]"

    def test_side_scoped_spec_references_real_columns(self) -> None:
        """Both halves of the rule must exist: the column AND its owner column."""
        for table_name, pairs in _SIDE_SCOPED_COLUMNS.items():
            table = Base.metadata.tables[table_name]
            known = set(table.c.keys())
            for column, owner_column in pairs:
                assert column in known, f"{table_name}: unknown column {column}"
                assert owner_column in known, f"{table_name}: unknown owner column {owner_column}"

    def test_side_scoped_tables_are_two_sided(self) -> None:
        """A one-sided table cannot need side scoping — the rule would be dead."""
        for table_name in _SIDE_SCOPED_COLUMNS:
            assert table_name in _TWO_SIDED

    def test_narrative_domains_are_covered(self) -> None:
        """The dual-format promise covers the narrative domains."""
        exportable = set(exportable_tables())
        assert {"conversation_messages", "journal_entries", "memories"} <= exportable

    def test_no_vector_ever_leaves_in_an_archive(self) -> None:
        """A vector is derived from words the row already exports: it is never read for it.

        By the column's TYPE, over every exportable table: a table that gains a vector
        column tomorrow is covered the day it does.
        """
        owner = uuid4()
        vectors: dict[str, list[str]] = {}
        for table_name in exportable_tables():
            selected = _table_query(table_name, owner).selected_columns
            leaked = [column.name for column in selected if isinstance(column.type, Vector)]
            if leaked:
                vectors[table_name] = leaked
        assert not vectors, f"vector columns read for the archive: {vectors}"

    def test_the_tables_that_hold_vectors_keep_every_other_column(self) -> None:
        """Leaving the vectors in the database costs the archive no other column."""
        owner = uuid4()
        holding = 0
        for table_name in exportable_tables():
            table = Base.metadata.tables[table_name]
            derived = {column.name for column in table.c if isinstance(column.type, Vector)}
            if not derived:
                continue
            holding += 1
            selected = {column.name for column in _table_query(table_name, owner).selected_columns}
            assert selected == set(table.c.keys()) - derived, table_name
        # The memories, the journal and the exchange history at least: a guard that
        # runs for no table guards nothing.
        assert holding >= 3

    def test_journal_evidence_is_portable_with_its_rule_version(self) -> None:
        assert "journal_evidence_events" in exportable_tables()
        owner = uuid4()
        row = _row_to_dict(
            "journal_evidence_events",
            SimpleNamespace(
                _mapping={
                    "user_id": owner,
                    "journal_entry_id": uuid4(),
                    "rule_revision": 4,
                    "event_key": "feedback:example",
                    "outcome": "contradiction",
                }
            ),
            owner,
        )
        assert row["rule_revision"] == 4
        assert row["outcome"] == "contradiction"

    def test_a_proactive_discussion_leaves_with_its_evidence(self) -> None:
        """Every discussion record is portable (owner rule 2026-10-21).

        The support links alone stay out — each item's exported ``proofs`` name
        them — and the rows lose only the server's own tokens.
        """
        discussion = {name for name in TABLE_RULES if name.startswith("discussion_")}
        assert discussion - set(exportable_tables()) == {"discussion_context_supports"}
        owner = uuid4()
        tokens = {
            "discussion_runs": {"fence": 7, "state": "skipped", "reason": "decision_skip"},
            "discussion_outbox": {"attempt_token": uuid4(), "state": "delivered"},
            "discussion_preferences": {
                "run_fence": 3,
                "active_run_id": uuid4(),
                "lease_until": None,
                "enabled": True,
            },
            "discussion_context_states": {
                "ready_context": {"signature": "s", "references": {}},
                "rule_cache": {"denied": ["sms"], "abstain": False},
            },
        }
        rows = {
            name: _row_to_dict(name, SimpleNamespace(_mapping=values), owner)
            for name, values in tokens.items()
        }
        assert rows["discussion_runs"] == {"state": "skipped", "reason": "decision_skip"}
        assert rows["discussion_outbox"] == {"state": "delivered"}
        assert rows["discussion_preferences"] == {"enabled": True}
        assert rows["discussion_context_states"] == {
            "rule_cache": {"denied": ["sms"], "abstain": False}
        }

    def test_markdown_renderer_references_real_columns(self) -> None:
        """A renamed column must break the readable rendering loudly.

        ``_render_markdown`` reads row keys with ``.get`` — a silently
        missing column would produce empty markdown instead of failing.
        """
        markdown_columns = {
            "conversation_messages": {"role", "content", "created_at"},
            "journal_entries": {"created_at", "content"},
            "memories": {"content"},
        }
        for table_name, columns in markdown_columns.items():
            table = Base.metadata.tables[table_name]
            missing = columns - set(table.c.keys())
            assert not missing, (
                f"{table_name}: _render_markdown reads missing columns {sorted(missing)} "
                "— update builder._render_markdown AND this pin together."
            )


@pytest.mark.unit
class TestSideScopedSerialization:
    """Each participant exports THEIR OWN words, never the other's (ADR-186 §2).

    The relayed directive belongs to the sender and the delivered rendering to
    the recipient; crossing them in the archive would undo on disk exactly what
    the relay guarantees on screen.
    """

    @staticmethod
    def _row(sender_id, recipient_id):
        return SimpleNamespace(
            _mapping={
                "id": uuid4(),
                "sender_id": sender_id,
                "recipient_id": recipient_id,
                "content": "Dis-lui que je serai en retard",
                "delivered_text": "Marie vous fait dire qu'elle sera en retard.",
                "prepared_text_encrypted": "internal rendition",
                "claim_token": uuid4(),
                "claim_generation": 2,
                "lease_expires_at": None,
                "generation_started": True,
                "status": "delivered",
            }
        )

    def test_the_sender_gets_their_directive_and_not_the_rendering(self) -> None:
        sender, recipient = uuid4(), uuid4()
        row = _row_to_dict("peer_messages", self._row(sender, recipient), sender)
        assert row["content"] == "Dis-lui que je serai en retard"
        assert "delivered_text" not in row
        assert row["status"] == "delivered"  # the FACT stays on both sides

    def test_the_recipient_gets_the_rendering_and_not_the_directive(self) -> None:
        sender, recipient = uuid4(), uuid4()
        row = _row_to_dict("peer_messages", self._row(sender, recipient), recipient)
        assert row["delivered_text"] == "Marie vous fait dire qu'elle sera en retard."
        assert "content" not in row
        assert row["status"] == "delivered"

    def test_a_table_without_a_rule_is_untouched(self) -> None:
        row = _row_to_dict("memories", SimpleNamespace(_mapping={"content": "x"}), uuid4())
        assert row == {"content": "x"}

    @pytest.mark.parametrize("side", ["sender", "recipient"])
    def test_delivery_checkpoint_and_ownership_never_leave_the_server(self, side: str) -> None:
        sender, recipient = uuid4(), uuid4()
        row = _row_to_dict(
            "peer_messages", self._row(sender, recipient), sender if side == "sender" else recipient
        )
        assert (
            not {
                "prepared_text_encrypted",
                "claim_token",
                "claim_generation",
                "lease_expires_at",
                "generation_started",
            }
            & row.keys()
        )


@pytest.mark.unit
class TestUserProfileExport:
    """The users row leaves every secret out and keeps every setting in."""

    async def test_a_setting_erased_with_the_account_is_exported_while_it_lives(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        voices = {"fishaudio/s2.1-pro": {"male": "voice-id"}}
        user = User(id=uuid4(), email="person@example.com", hashed_password="hash")
        user.lia_voices = voices

        class _Result:
            def scalar_one(self) -> User:
                return user

        class _Db:
            async def execute(self, statement: object) -> _Result:
                return _Result()

        @asynccontextmanager
        async def session() -> AsyncIterator[_Db]:
            yield _Db()

        monkeypatch.setattr(builder, "get_db_context", session)

        exported = await builder._fetch_user_profile(user.id)

        erased = {n for n, c in USER_COLUMNS.items() if c is UserColumnClass.SCRUBBED_PREFERENCE}
        assert erased and erased <= set(exported)
        assert exported["lia_voices"] == voices
        assert "hashed_password" not in exported
