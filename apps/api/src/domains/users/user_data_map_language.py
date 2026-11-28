"""The learning store's tables share one export and purge policy (ADR-396)."""

from src.domains.users.user_data_types import PURGED_FULL, TableRule

LANGUAGE_TABLE_RULES: dict[str, TableRule] = {
    "language_learners": PURGED_FULL,
    "language_notebook_entries": PURGED_FULL,
    "language_review_log": PURGED_FULL,
    "language_session_metrics": PURGED_FULL,
}
