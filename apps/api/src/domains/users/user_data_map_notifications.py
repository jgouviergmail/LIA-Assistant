"""Notification delivery: devices, ntfy topics, broadcast reads, per-event channels, notices."""

from src.domains.users.user_data_types import ExportPolicy, TableDataClass, TableRule

NOTIFICATION_TABLE_RULES: dict[str, TableRule] = {
    "user_broadcast_reads": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="Read receipts of admin broadcasts — trivial but user-scoped.",
    ),
    "notification_preferences": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason="The person's per-event notification channel switches (ADR-406) — their "
        "own settings, exported as they set them.",
    ),
    "notification_notices": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="The banner's unread pointers (ADR-406): derived from chat messages and "
        "SMS the export already carries; a pointer has no portability value.",
    ),
    "admin_broadcast_recipients": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason=(
            "Which targeted admin broadcasts were addressed to the account (ADR-312) "
            "— user-scoped addressing, purged with it (its users FK never fires: the "
            "row is scrubbed, not deleted)."
        ),
    ),
    "user_fcm_tokens": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Push delivery credentials (FCM tokens) — device secrets.",
    ),
    "ntfy_subscriptions": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="ntfy delivery credentials (ADR-391): the topic is a password and the token a "
        "credential — secrets, never exported.",
    ),
}
