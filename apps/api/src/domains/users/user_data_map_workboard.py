"""Lifecycle and export policies of the workboard tables (ADR-276).

Two-sided like the peers tables: a ticket belongs to the archive when the requester
OWNS it or is ASSIGNED it. The purge deletes what the account owns; what it merely
HELD is released back to its owner FIRST, by ``build_workboard_release`` in
``users/account_deletion_service.py`` — inline there because ``users`` imports no
domain. The ``ON DELETE SET NULL`` on ``assignee_user_id`` covers the four paths that
hard-delete a users row; account deletion SCRUBS that row instead, so no foreign-key
action fires and the statement is the only release there.

What hangs off a ticket — its comments, its history, the order between tickets —
cascades from it and is exported through it.
"""

from src.domains.users.user_data_types import ExportPolicy, TableDataClass, TableRule

WORKBOARD_TABLE_RULES: dict[str, TableRule] = {
    "workboard_tickets": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason=(
            "Tickets the account owns or holds — purged when owned, released "
            "when merely held, exported on both sides."
        ),
    ),
    # A category is ONE-sided, unlike the ticket filed under it: it is the
    # owner's own name for a lane of their board. A peer who holds such a
    # ticket exports the ticket row with its `category_id` — an id they can
    # already read as a lane on their screen — and never the category row.
    "workboard_categories": TableRule(
        data_class=TableDataClass.USER_PURGED,
        export=ExportPolicy.FULL,
        reason=(
            "The names the account files its tickets under (the lanes of its "
            "board) — the owner's own, purged and exported with the account."
        ),
    ),
    "workboard_comments": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.FULL,
        reason=(
            "Comments on a ticket (ADR-276), by the owner, a peer or LIA. "
            "Cascades from workboard_tickets; exported through its ticket."
        ),
    ),
    "workboard_ticket_events": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.FULL,
        reason=(
            "Append-only ticket history (ADR-276): who changed what, and when "
            "a run ran. Cascades from workboard_tickets; exported with it."
        ),
    ),
    "workboard_ticket_links": TableRule(
        data_class=TableDataClass.USER_CASCADE,
        export=ExportPolicy.FULL,
        reason=(
            "« This ticket comes after that one » (ADR-276, lot 29a): an order "
            "between two tickets of ONE board. Cascades from workboard_tickets; "
            "exported with the following ticket."
        ),
    ),
}
