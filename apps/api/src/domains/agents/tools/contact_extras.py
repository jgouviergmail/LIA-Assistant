"""What the assistant may write of a contact beyond its lists (ADR-369, lot 9, D2).

Out of ``google_contacts_tools.py``, frozen at its audited size. The three providers keep all of
it, so nothing is refused by provider: only a date the tool cannot read, under the one contract
of a date a tool is given (``core/date_contract``). What is accepted rides the draft, shows on the
card and is carried at execution. The groups a contact joins or leaves are applied once the contact
is written, by the door the « Tools » form shares (``clients/contact_group_membership``, owner
request 2026-11-26): a group refused is said, never a failed write.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping
from datetime import date
from typing import Any, Final

from src.core.constants import CONTACT_GROUPS_PER_SAVE_MAX
from src.core.date_contract import unreadable_date_message
from src.domains.agents.google_contacts.extras import ContactExtras, read_extras
from src.domains.agents.tools.common import ToolErrorCode
from src.domains.agents.tools.mailbox_draft_base import refusal
from src.domains.connectors.clients.contact_details import ContactDetails
from src.domains.connectors.clients.contact_group_membership import (
    ContactGroupsClient,
    GroupsOutcome,
    change_contact_groups,
)
from src.domains.shared.text_normalization import fold_name

#: The one form of a day: ``date.fromisoformat`` alone also reads ``19900515`` and week dates.
_ISO_DAY: Final = re.compile(r"\d{4}-\d{2}-\d{2}")


def _is_a_day(raw: str) -> bool:
    if not _ISO_DAY.fullmatch(raw):
        return False
    try:
        date.fromisoformat(raw)
    except ValueError:
        return False
    return True


def extras_refusal(extras: ContactExtras, user_timezone: str) -> dict[str, Any] | None:
    """Why a call cannot be taken as it stands; None when it can.

    Args:
        extras: What the call asks.
        user_timezone: The person's IANA timezone, which defines « today ».

    Returns:
        The refusal to hand back to the model.
    """
    if (refused := _groups_refusal(extras)) is not None:
        return refused
    if extras.birthday is None:
        return None
    if extras.clear_birthday:
        return refusal(
            ToolErrorCode.INVALID_INPUT, "a birthday is set or removed, never both: pass one."
        )
    if not _is_a_day(extras.birthday):
        return refusal(
            ToolErrorCode.INVALID_INPUT,
            unreadable_date_message(extras.birthday, user_timezone),
        )
    return None


async def refusal_of(
    extras: ContactExtras, preferences: Callable[[], Awaitable[tuple[str, str]]]
) -> dict[str, Any] | None:
    """``extras_refusal`` for a tool, which reads the person's zone only when a birthday asks.

    Args:
        extras: What the call asks.
        preferences: The tool's reader of the person's timezone and locale.

    Returns:
        The refusal to hand back to the model.
    """
    if (refused := _groups_refusal(extras)) is not None:
        return refused
    if extras.birthday is None:
        return None
    user_timezone, _ = await preferences()
    return extras_refusal(extras, user_timezone)


def _groups_refusal(extras: ContactExtras) -> dict[str, Any] | None:
    """Why the groups a call names cannot be taken as they stand; None when they can."""
    joining = {fold_name(name) for name in extras.add_to_groups}
    if joining & {fold_name(name) for name in extras.remove_from_groups}:
        return refusal(
            ToolErrorCode.INVALID_INPUT,
            "a group is either added or removed, never both: name it in one list only.",
        )
    if len(extras.add_to_groups) + len(extras.remove_from_groups) > CONTACT_GROUPS_PER_SAVE_MAX:
        return refusal(
            ToolErrorCode.INVALID_INPUT,
            f"at most {CONTACT_GROUPS_PER_SAVE_MAX} groups in one change: split the request.",
        )
    return None


async def apply_groups(
    client: ContactGroupsClient, contact_id: str, content: Mapping[str, Any]
) -> GroupsOutcome:
    """Put a confirmed contact in the groups its draft names, and out of those it leaves.

    Args:
        client: The account's contacts client, the one that wrote the contact.
        contact_id: The contact written.
        content: The confirmed draft.

    Returns:
        What was done, and the groups not applied.
    """
    extras = read_extras(content)
    return await change_contact_groups(
        client, contact_id, join=extras.add_to_groups, leave=extras.remove_from_groups
    )


def details_of(content: Mapping[str, Any]) -> ContactDetails | None:
    """The client's details a confirmed draft carries; None when it carries none."""
    extras = read_extras(content)
    if not extras.asked:
        return None
    return ContactDetails(
        given_name=extras.given_name,
        family_name=extras.family_name,
        job_title=extras.job_title,
        website=extras.website,
        birthday=date.fromisoformat(extras.birthday) if extras.birthday else None,
        clear_birthday=extras.clear_birthday,
    )


__all__ = [
    "ContactExtras",
    "apply_groups",
    "details_of",
    "extras_refusal",
    "read_extras",
    "refusal_of",
]
