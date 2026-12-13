"""The vault's table (ADR-419): the site logins a person keeps for LIA to sign in with.

The person's own data — exported with the identifier readable and the password and the
authenticator key left out, and purged when the account is deleted (the account row is
soft-deleted, so no cascade fires: the purge deletes the rows).
"""

from src.domains.users.user_data_types import ExportPolicy, TableDataClass, TableRule

VAULT_TABLE_RULES: dict[str, TableRule] = {
    "vault_logins": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="The sites and identifiers the person kept for LIA to sign in with: theirs, "
        "exported readable without the password or the authenticator key (neither leaves the "
        "server), gone with the account; a reset keeps them.",
    ),
}
