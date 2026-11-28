"""Retire OpenWeatherMap: Google Weather is the one weather source.

The weather category had two members — a person's own OpenWeatherMap key and
the instance's keyless Google Weather (ADR-307). The application now reads
Google Weather alone, and ``ConnectorType`` loses its ``OPENWEATHERMAP``
member. Both connector tables store the member's NAME through a non-native
enum, so a row left behind would make every load of its owner's connectors
fail: the rows go first, here, before the code that no longer knows them
serves anything (the entrypoint migrates before it starts the server).

The statements are module constants, so the integration test runs the SAME
SQL the revision runs (``tests/integration/test_retire_openweathermap_migration.py``).

The downgrade restores nothing: the deleted row held an encrypted personal
key, and a re-enabled member would only bring the connector back empty.

Revision ID: 9b4e2c7a1d35
Revises: 7c2d4e6f8a10
Create Date: 2026-11-20 18:00:00
"""

from __future__ import annotations

import logging

import sqlalchemy as sa
from alembic import op

revision: str = "9b4e2c7a1d35"
down_revision: str = "7c2d4e6f8a10"
branch_labels: str | None = None
depends_on: str | None = None

logger = logging.getLogger("alembic.runtime.migration")

#: The enum member's NAME, as the non-native ``Enum(ConnectorType)`` columns store it.
RETIRED_STORED_TYPE = "OPENWEATHERMAP"

#: Every per-account row of the retired type.
DELETE_RETIRED_CONNECTORS = sa.text("DELETE FROM connectors WHERE connector_type = :retired")
#: The administrator's switch of the retired type, when one was ever stored.
DELETE_RETIRED_GLOBAL_CONFIG = sa.text(
    "DELETE FROM connector_global_config WHERE connector_type = :retired"
)


def statement_params() -> dict[str, str]:
    """The bound value both statements read."""
    return {"retired": RETIRED_STORED_TYPE}


def upgrade() -> None:
    """Delete every OpenWeatherMap connector row and its global configuration."""
    bind = op.get_bind()
    rows = bind.execute(DELETE_RETIRED_CONNECTORS, statement_params()).rowcount
    configs = bind.execute(DELETE_RETIRED_GLOBAL_CONFIG, statement_params()).rowcount
    logger.info("openweathermap rows deleted: connectors=%s global_config=%s", rows, configs)


def downgrade() -> None:
    """Nothing to restore: the deleted rows held personal keys LIA no longer reads."""
