"""Install native SQL behavior that ORM create_all cannot describe."""

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection

from tests.helpers.alembic_migrations import load_migration


def install_database_contracts(connection: Connection) -> None:
    """Reuse the actual migration's triggers on the disposable metadata-built schema."""
    migration = load_migration("2026_11_21_2355-b25e4f6a0d93_rag_corpus_revisions.py")
    with Operations.context(MigrationContext.configure(connection)):
        migration.install_triggers()
