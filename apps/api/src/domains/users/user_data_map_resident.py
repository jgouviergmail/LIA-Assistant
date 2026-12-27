"""The tables of an account lived in by a model (spec 2026-12-22).

All three are the account's own record: its state and rhythm, the journal of its
sessions, and the notebook the model that lives there keeps. They are exported readable —
the notebook and the two lines of the account row leave decrypted, the claim of a running
session stays out as the server's own fencing — and purged when the account is deleted
(the account row is scrubbed in place, so no cascade fires: the purge deletes the rows).
"""

from src.domains.users.user_data_types import ExportPolicy, TableDataClass, TableRule

RESIDENT_TABLE_RULES: dict[str, TableRule] = {
    "residents": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Whether the account is lived in by a model, its pause and its rhythm: the "
        "account's own state, exported without the claim of a running session, gone with "
        "the account.",
    ),
    "resident_sessions": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="The journal of the account's sessions, facts only (what woke it, how it "
        "ended, what it did): exported, gone with the account.",
    ),
    "resident_notes": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="The notebook the model living in the account keeps for itself: the "
        "account's own words, exported readable, gone with the account.",
    ),
}
