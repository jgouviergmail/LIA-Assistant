"""Shared lifecycle classifications; the table and column maps remain their authorities."""

from dataclasses import dataclass
from enum import Enum


class TableDataClass(str, Enum):
    """How a table relates to a user's personal data lifecycle."""

    USER_PURGED = "user_purged"
    """User-scoped rows explicitly deleted by the account-deletion purge."""
    USER_CASCADE = "user_cascade"
    """Deleted through a CASCADE chain from a USER_PURGED table."""
    USER_ROW_SCRUBBED = "user_row_scrubbed"
    """The users row is retained with its personal columns scrubbed."""
    BILLING_RETAINED = "billing_retained"
    """Kept for dispute resolution after account deletion."""
    OPERATIONAL_RETAINED = "operational_retained"
    """Content-free unfinished cleanup debt; only explicit success permits expiry."""
    GLOBAL = "global"
    """Instance configuration, catalogues and administrative records."""


class ExportPolicy(str, Enum):
    """Whether the GDPR export includes a table's rows."""

    FULL = "full"
    """Exported, with secret-column redaction where needed."""
    EXCLUDED = "excluded"
    """Never exported: secret, derived or non-user data."""


@dataclass(frozen=True)
class TableRule:
    """Lifecycle class, export policy and audited rationale for one table."""

    data_class: TableDataClass
    export: ExportPolicy
    reason: str


PURGED_FULL = TableRule(
    data_class=TableDataClass.USER_PURGED,
    export=ExportPolicy.FULL,
    reason="User content — purged on deletion, included in the GDPR export.",
)

UNFINISHED_PRODUCER = TableRule(
    data_class=TableDataClass.OPERATIONAL_RETAINED,
    export=ExportPolicy.EXCLUDED,
    reason="Content-free producer ownership survives erasure; only joined completion or an attested stopped worker closes it.",
)
