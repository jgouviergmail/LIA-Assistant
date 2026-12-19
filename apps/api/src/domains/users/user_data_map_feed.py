"""The feed's table (ADR-422): when each card was added, and whether the person removed it.

Interface state over records the export already carries from their own tables: an occurrence key,
the instant an update first met the card and the instant the person removed it — no content of
its own. Purged when the account is deleted (the account row is soft-deleted, so no cascade
fires: the purge deletes the rows); a reset keeps it.
"""

from src.domains.users.user_data_types import ExportPolicy, TableDataClass, TableRule

FEED_TABLE_RULES: dict[str, TableRule] = {
    "feed_entries": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="The feed's interface state (ADR-422): keys and instants over records the "
        "export already carries from their own tables; no content of its own.",
    ),
}
