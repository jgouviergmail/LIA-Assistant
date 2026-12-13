"""Whose records a registry item comes from: the person's own, or anyone's.

Who WROTE a payload is one question (``trust.py``: a third party's text is data, never
instructions). Who may READ it is another, and this module answers it for one use: an address
found in a record only the person can read — a mail, an event, a file, a note — may be a key
(a link to confirm, to unsubscribe, to accept an invitation). An address the public web shows
is a place anyone may know. The browser acts under the person's account where a personal
record sent it (ADR-059 amendment (k), ``agents/browser/address_provenance.py``).

The two axes cross: a mail is a third party's text AND the person's own record.

Classification rule
-------------------
A type is :data:`RecordReach.PERSONAL` when its payload comes from a store only the person
(or those they share it with) can read, or may relay one. Ambiguity resolves to PERSONAL: a
wrong PERSONAL costs one question before a form is sent, a wrong PUBLIC lets a link that
carries their authority be acted on without one.
"""

from __future__ import annotations

from enum import StrEnum

from src.domains.agents.data_registry.models import RegistryItemType


class RecordReach(StrEnum):
    """Who can read the store a registry payload comes from."""

    PERSONAL = "personal"
    """The person's own records, or what may relay them."""

    PUBLIC = "public"
    """What anyone could have read: the public web, a public catalogue."""


# One entry per RegistryItemType; assert_record_reach_completeness() holds it complete at boot
# AND in CI.
REACH_BY_REGISTRY_TYPE: dict[RegistryItemType, RecordReach] = {
    # --- The person's mailbox, calendar, address book, files, tasks -------------
    RegistryItemType.EMAIL: RecordReach.PERSONAL,
    RegistryItemType.SMS: RecordReach.PERSONAL,
    RegistryItemType.EVENT: RecordReach.PERSONAL,
    RegistryItemType.CONTACT: RecordReach.PERSONAL,
    RegistryItemType.CALENDAR: RecordReach.PERSONAL,
    RegistryItemType.TASK: RecordReach.PERSONAL,
    RegistryItemType.FILE: RecordReach.PERSONAL,
    # --- What LIA keeps for them ---------------------------------------------------
    RegistryItemType.DRAFT: RecordReach.PERSONAL,
    RegistryItemType.REMINDER: RecordReach.PERSONAL,
    RegistryItemType.NOTE: RecordReach.PERSONAL,
    RegistryItemType.TICKET: RecordReach.PERSONAL,
    RegistryItemType.CALENDAR_SLOT: RecordReach.PERSONAL,
    RegistryItemType.LOCATION: RecordReach.PERSONAL,
    RegistryItemType.ROUTE: RecordReach.PERSONAL,
    RegistryItemType.HUE_LIGHT: RecordReach.PERSONAL,
    RegistryItemType.CHART: RecordReach.PERSONAL,
    # --- What may relay their records ----------------------------------------------
    # a personal MCP server reads the person's own tools; a skill's or a model's page may
    # carry what a mail said.
    RegistryItemType.MCP_RESULT: RecordReach.PERSONAL,
    RegistryItemType.MCP_APP: RecordReach.PERSONAL,
    RegistryItemType.SKILL_APP: RecordReach.PERSONAL,
    RegistryItemType.PAGE_APP: RecordReach.PERSONAL,
    # --- The public web and public catalogues --------------------------------------
    RegistryItemType.PLACE: RecordReach.PUBLIC,
    RegistryItemType.WIKIPEDIA_ARTICLE: RecordReach.PUBLIC,
    RegistryItemType.SEARCH_RESULT: RecordReach.PUBLIC,
    RegistryItemType.WEB_SEARCH: RecordReach.PUBLIC,
    RegistryItemType.WEB_PAGE: RecordReach.PUBLIC,
    # a page the browser read: where it is signed in, the site is under account already.
    RegistryItemType.BROWSER_PAGE: RecordReach.PUBLIC,
    RegistryItemType.WEATHER: RecordReach.PUBLIC,
    RegistryItemType.BROADCAST: RecordReach.PUBLIC,
    RegistryItemType.NEWS_ARTICLE: RecordReach.PUBLIC,
    RegistryItemType.FILM: RecordReach.PUBLIC,
    RegistryItemType.SERIES: RecordReach.PUBLIC,
}


def is_personal(item_type: RegistryItemType | str | None) -> bool:
    """Whether a registry type comes from the person's own records.

    Unknown or missing types are PERSONAL (fail-closed): the boot-time assert makes that
    path unreachable for declared types, so it only ever covers malformed checkpoint data.

    Args:
        item_type: A :class:`RegistryItemType`, its raw string value, or None.

    Returns:
        True when an address found in such an item may carry the person's authority.
    """
    try:
        resolved = RegistryItemType(str(getattr(item_type, "value", item_type)))
    except ValueError:
        return True
    return REACH_BY_REGISTRY_TYPE.get(resolved, RecordReach.PERSONAL) is RecordReach.PERSONAL


def assert_record_reach_completeness() -> None:
    """Assert every ``RegistryItemType`` declares whose records it comes from.

    Called at startup beside the trust classification, and from a unit test.

    Raises:
        AssertionError: If a ``RegistryItemType`` is missing from
            :data:`REACH_BY_REGISTRY_TYPE`, listing the missing types.
    """
    missing = {t for t in RegistryItemType if t not in REACH_BY_REGISTRY_TYPE}
    if missing:
        names = ", ".join(sorted(t.value for t in missing))
        raise AssertionError(
            f"REACH_BY_REGISTRY_TYPE is missing {len(missing)} RegistryItemType(s): {names}. "
            "Every registry type must declare whether it comes from the person's own records "
            "— see src/domains/agents/data_registry/record_reach.py."
        )


__all__ = [
    "REACH_BY_REGISTRY_TYPE",
    "RecordReach",
    "assert_record_reach_completeness",
    "is_personal",
]
