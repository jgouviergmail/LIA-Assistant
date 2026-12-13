"""The act authority's tables (ADR-418): what the person dispensed LIA from asking about.

Both are the person's own data — exported with their account and purged when it is deleted
(the account row is soft-deleted, so no cascade fires: the purge deletes them).
"""

from src.domains.users.user_data_types import ExportPolicy, TableDataClass, TableRule

AUTHORITY_TABLE_RULES: dict[str, TableRule] = {
    "act_authorizations": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="The acts and the targets (addresses, numbers) the person dispensed LIA "
        "from asking about, revoked ones included: theirs, exported, gone with the account.",
    ),
    # The words of the person's own message that dispensed one act (C4).
    "act_message_waivers": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="The person's own words that dispensed one act from its card, shown in the "
        "register beside the act: theirs, exported decrypted, gone with the account.",
    ),
}
