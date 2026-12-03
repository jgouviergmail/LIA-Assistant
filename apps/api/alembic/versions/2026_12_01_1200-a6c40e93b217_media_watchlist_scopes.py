"""Separate Cinema and Stream membership without deleting any retained snapshot.

Earlier rows did not record the originating surface. Films retain their historical
Cinema membership; series belong to Stream. No title, date or provider availability
can reconstruct a film's missing origin. Downgrade refuses Stream films because
the previous schema would silently merge their independent membership.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "a6c40e93b217"
down_revision: str | None = "f47a1d9e632b"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _indexes(*, scoped: bool) -> None:
    """Keep pagination and typed lookups on the same list prefix."""
    owner = ["user_id", "scope"] if scoped else ["user_id"]
    for name, columns in (
        ("ix_media_watchlist_owner_kind_order", [*owner, "kind", "created_at", "id"]),
        ("ix_media_watchlist_owner_order", [*owner, "created_at", "id"]),
    ):
        op.drop_index(name, table_name="media_watchlist")
        op.create_index(name, "media_watchlist", columns)
    op.drop_constraint("uq_media_watchlist_work", "media_watchlist", type_="unique")
    op.create_unique_constraint(
        "uq_media_watchlist_work", "media_watchlist", [*owner, "kind", "tmdb_id"]
    )


def upgrade() -> None:
    """Retain film history in Cinema and place previously retained series in Stream."""
    op.add_column(
        "media_watchlist",
        sa.Column("scope", sa.String(6), nullable=False, server_default="cinema"),
    )
    op.execute("UPDATE media_watchlist SET scope = 'stream' WHERE kind = 'tv'")
    op.create_check_constraint(
        "ck_media_watchlist_scope",
        "media_watchlist",
        "scope = 'stream' OR (scope = 'cinema' AND kind = 'movie')",
    )
    _indexes(scoped=True)


def downgrade() -> None:
    """Refuse to erase independent membership before restoring the old schema."""
    connection = op.get_bind()
    connection.execute(sa.text("LOCK TABLE media_watchlist IN ACCESS EXCLUSIVE MODE"))
    if connection.scalar(
        sa.text(
            "SELECT EXISTS (SELECT 1 FROM media_watchlist WHERE scope = 'stream' AND kind = 'movie')"
        )
    ):
        raise RuntimeError("Cannot downgrade Media while independent Stream films exist")
    _indexes(scoped=False)
    op.drop_constraint("ck_media_watchlist_scope", "media_watchlist", type_="check")
    op.drop_column("media_watchlist", "scope")
