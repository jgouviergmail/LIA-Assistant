"""Billing history outlives the account and stays exportable (ADR-067).

What the platform paid for a person — model tokens, per-message aggregates,
usage counters, Google API calls — is retained after an account deletion for
dispute resolution, and belongs in the person's export while the account lives.
"""

from src.domains.users.user_data_types import ExportPolicy, TableDataClass, TableRule

BILLING_TABLE_RULES: dict[str, TableRule] = {
    "token_usage_logs": TableRule(
        data_class=TableDataClass.BILLING_RETAINED,
        export=ExportPolicy.FULL,
        reason="LLM usage/costs — retained for dispute resolution; already "
        "user-exportable via /usage/export.",
    ),
    "message_token_summary": TableRule(
        data_class=TableDataClass.BILLING_RETAINED,
        export=ExportPolicy.FULL,
        reason="Per-message token aggregates — billing history.",
    ),
    "user_statistics": TableRule(
        data_class=TableDataClass.BILLING_RETAINED,
        export=ExportPolicy.FULL,
        reason="Usage aggregates — billing history.",
    ),
    "google_api_usage_logs": TableRule(
        data_class=TableDataClass.BILLING_RETAINED,
        export=ExportPolicy.FULL,
        reason="Google API usage/costs — retained for dispute resolution.",
    ),
}
