"""Price the official weather alerts LIA now reads.

Revision ID: 1e76e2554a04
Revises: 9b4e2c7a1d35
Create Date: 2026-11-20 19:00:00.000000

The weather card, the assistant's weather answers and the weather alerts read
the authorities' warnings from Google Weather's publicAlerts:lookup. That method
is billed under the same « Weather Usage » SKU as the three weather rows the
table already holds (SKU details, Environment: currentConditions, forecast.days,
forecast.hours, history.hours, publicAlerts), and a tracked call with no row is
billed at zero. An upgraded instance never replays the seed bundle, so the price
travels here, dated like the bundle's row; it is added only where the endpoint
has no active row — a price an administrator entered stands.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import NamedTuple

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "1e76e2554a04"
down_revision: str | None = "9b4e2c7a1d35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# print() raises UnicodeEncodeError under a CP1252 Windows console (audit F047).
logger = logging.getLogger("alembic.runtime.migration")

#: Same instant as the seed bundle's row; asyncpg refuses a string for a
#: timestamptz parameter, so it is bound as a datetime.
EFFECTIVE_FROM_AT = datetime.fromisoformat("2026-11-20T00:00:00+00:00")


class GooglePrice(NamedTuple):
    """One Maps Platform price, USD per 1000 billable events."""

    api_name: str
    endpoint: str
    sku_name: str
    price: str


#: developers.google.com/maps/billing-and-pricing/sku-details/environment, « Weather
#: Usage » (SKU 9DB8-727A-ACFE) — the first paid tier's list price, the one the
#: three existing weather rows carry.
GOOGLE_PRICES: tuple[GooglePrice, ...] = (
    GooglePrice("weather", "/v1/publicAlerts:lookup", "Weather Public Alerts", "0.15"),
)

#: Add a price where the endpoint has no active row.
INSERT_GOOGLE = sa.text("""
    INSERT INTO google_api_pricing (
        id, api_name, endpoint, sku_name, cost_per_1000_usd, effective_from,
        is_active, created_at, updated_at
    )
    SELECT gen_random_uuid(), v.api_name, v.endpoint, v.sku_name, v.price,
           v.effective_from, true, NOW(), NOW()
      FROM (VALUES (
           CAST(:api_name AS varchar), CAST(:endpoint AS varchar),
           CAST(:sku_name AS varchar), CAST(:price AS numeric),
           CAST(:effective_from AS timestamptz)
      )) AS v(api_name, endpoint, sku_name, price, effective_from)
     WHERE NOT EXISTS (
           SELECT 1 FROM google_api_pricing p
            WHERE p.api_name = v.api_name AND p.endpoint = v.endpoint AND p.is_active
     )
    """)

#: Downgrade: remove the row this migration added (dated like the bundle).
DELETE_GOOGLE = sa.text("""
    DELETE FROM google_api_pricing
     WHERE api_name = CAST(:api_name AS varchar)
       AND endpoint = CAST(:endpoint AS varchar)
       AND effective_from = CAST(:effective_from AS timestamptz)
    """)


def upgrade() -> None:
    """Add the public alerts price an instance does not hold yet."""
    bind = op.get_bind()
    added = 0
    for row in GOOGLE_PRICES:
        added += bind.execute(
            INSERT_GOOGLE,
            {
                "api_name": row.api_name,
                "endpoint": row.endpoint,
                "sku_name": row.sku_name,
                "price": Decimal(row.price),
                "effective_from": EFFECTIVE_FROM_AT,
            },
        ).rowcount
    logger.info("weather public alerts price: %d row(s) added", added)


def downgrade() -> None:
    """Remove the public alerts price this migration dated."""
    bind = op.get_bind()
    for row in GOOGLE_PRICES:
        bind.execute(
            DELETE_GOOGLE,
            {
                "api_name": row.api_name,
                "endpoint": row.endpoint,
                "effective_from": EFFECTIVE_FROM_AT,
            },
        )
