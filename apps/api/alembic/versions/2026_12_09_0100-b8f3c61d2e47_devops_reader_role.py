"""The operations kit reads the database through a role that writes nothing (ADR-408, R64).

An administrator asked the operations CLI, from the chat, which data had been inserted or
updated last (2026-12-08, development). The CLI typed the right query, through the
application's own role, which may write: the kit could not call that a read, and asked for
an approval no card carried. A role the server holds to reading is a read whatever its SQL;
no ``SET`` in the session lifts it, unlike a read-only transaction.

``lia_ops_reader`` logs in through the database server's local socket alone (it holds no
password, and a connection from the network asks for one), reads every table
(``pg_read_all_data``) and the server's statistics (``pg_monitor``), and owns nothing.
Credentials stored in the tables are readable through it: the owner's rule (2026-12-09)
frees reads and credentials for the administrators who reach the operations tools.

A role belongs to the cluster, not to one database. Where the migrating account may not
create roles or grant these, the revision says so in a NOTICE and changes nothing: the
kit's reads of the database then wait for an approval, as before.

The downgrade drops the role where it can.

Revision ID: b8f3c61d2e47
Revises: e9b2d4a7c1f6
Create Date: 2026-12-09 01:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b8f3c61d2e47"
down_revision: str | None = "e9b2d4a7c1f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

#: The role the operations kit's policy names a reader (``sql_reader_roles``): a guard
#: holds the two equal (``tests/unit/ops_host_kit/test_kit_guard.py``).
_ROLE = "lia_ops_reader"


def upgrade() -> None:
    """Create the reader role and grant it every table's reading, where the account may."""
    op.execute(f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{_ROLE}') THEN
                CREATE ROLE {_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
            END IF;
            GRANT pg_read_all_data, pg_monitor TO {_ROLE};
        EXCEPTION
            WHEN insufficient_privilege OR undefined_object THEN
                RAISE NOTICE 'The operations reader role was not set up: %', SQLERRM;
        END
        $$;
        """)


def downgrade() -> None:
    """Drop the reader role, where the account may and nothing depends on it."""
    op.execute(f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{_ROLE}') THEN
                DROP ROLE {_ROLE};
            END IF;
        EXCEPTION
            WHEN insufficient_privilege OR dependent_objects_still_exist THEN
                RAISE NOTICE 'The operations reader role was kept: %', SQLERRM;
        END
        $$;
        """)
