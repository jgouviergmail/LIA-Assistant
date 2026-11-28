"""Lifecycle and export policies of private document workspace tables."""

from src.domains.users.user_data_types import PURGED_FULL, ExportPolicy, TableDataClass, TableRule

WRITING_TABLE_RULES = {
    "writing_documents": PURGED_FULL,
    "writing_exports": PURGED_FULL,
    "writing_revisions": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.FULL,
        reason="Immutable prose cascades with its document and is exported through that owner.",
    ),
    "writing_proposals": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.FULL,
        reason="Private review content belongs to its document and follows its erasure and export.",
    ),
    "writing_receipts": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Expiring command receipts hold no editorial content or spend.",
    ),
    "writing_assist_jobs": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.EXCLUDED,
        reason="Private dispatch and reservation facts. The billing register exports actual spend.",
    ),
}
