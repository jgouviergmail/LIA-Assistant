"""Private training tables share their native export, purge and producer policies."""

from src.domains.users.user_data_types import (
    PURGED_FULL,
    UNFINISHED_PRODUCER,
    ExportPolicy,
    TableDataClass,
    TableRule,
)

TRAINING_TABLE_RULES: dict[str, TableRule] = {
    "training_executions": UNFINISHED_PRODUCER,
    "training_attempts": PURGED_FULL,
    "training_live_usage": PURGED_FULL,
    "training_payloads": PURGED_FULL,
    "training_saved_outcomes": PURGED_FULL,
    "training_mail_payloads": PURGED_FULL,
    "training_mail_handoffs": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Content-free native draft submission fences; selected words are exported separately within their source lifetime.",
    ),
    "training_checkpoints": PURGED_FULL,
    "training_lineage": PURGED_FULL,
    "training_command_receipts": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Bounded content-free command replay and creation allowance; no personal words or billing.",
    ),
}
