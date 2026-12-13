"""The key a registry card is filed under, for every card kind.

A step's result exposes its cards under this key (``$steps.step_N.<key>``), and a
manifest declares a card's fields under the same key (``<key>[].<field>``). It
lives beside the card model so that every layer reading a card — the tools that
file it, the semantic layer that reads its meaning — reaches it without importing
the tool package.
"""

from src.domains.agents.data_registry.models import RegistryItemType
from src.domains.agents.media.work_identity import WORK_VOCABULARY

# Unified naming convention (v3.2):
# - domain = singular entity name (contact, email, event, weather, etc.)
# - result_key = domain + "s" (contacts, emails, events, weathers, etc.)
REGISTRY_TYPE_TO_KEY: dict[RegistryItemType, str] = {
    RegistryItemType.CONTACT: "contacts",
    RegistryItemType.EMAIL: "emails",
    RegistryItemType.SMS: "sms_messages",
    RegistryItemType.EVENT: "events",
    RegistryItemType.CALENDAR: "calendars",
    RegistryItemType.TASK: "tasks",
    RegistryItemType.FILE: "files",
    RegistryItemType.PLACE: "places",
    RegistryItemType.LOCATION: "locations",  # GPS position (get_current_location_tool)
    RegistryItemType.ROUTE: "routes",  # Google Routes directions
    RegistryItemType.WEATHER: "weathers",  # domain + "s" pattern
    RegistryItemType.WIKIPEDIA_ARTICLE: "wikipedias",  # domain + "s" pattern
    RegistryItemType.SEARCH_RESULT: "perplexitys",  # domain + "s" pattern (perplexity search)
    RegistryItemType.WEB_SEARCH: "web_searchs",  # Unified triple source search
    RegistryItemType.REMINDER: "reminders",  # User reminders (internal)
    RegistryItemType.WEB_PAGE: "web_fetchs",  # domain + "s" pattern (evolution F1)
    RegistryItemType.MCP_RESULT: "mcps",  # domain + "s" pattern (evolution F2.3)
    RegistryItemType.MCP_APP: "mcp_apps",  # MCP interactive widgets (evolution F2.5)
    RegistryItemType.SKILL_APP: "skill_apps",  # Skill rich outputs (frame/image widgets)
    RegistryItemType.PAGE_APP: "page_apps",  # Interactive pages (ADR-370)
    RegistryItemType.DRAFT: "drafts",
    RegistryItemType.CHART: "charts",
    RegistryItemType.NOTE: "notes",
    RegistryItemType.CALENDAR_SLOT: "slots",
    RegistryItemType.HUE_LIGHT: "hues",  # Philips Hue smart lights
    RegistryItemType.TICKET: "tickets",  # Workboard tickets (ADR-276)
    RegistryItemType.BROADCAST: "broadcasts",  # TV broadcasts (Media)
    RegistryItemType.NEWS_ARTICLE: "news_articles",  # Owned immutable News references
    **{value.item_type: value.result_key for value in WORK_VOCABULARY.values()},
    RegistryItemType.BROWSER_PAGE: "browsers",  # Browser page snapshot (evolution F7)
}

# The inverse, read by whoever knows a key and needs the kind: keys are unique
# (asserted below), so a key names exactly one kind.
_KIND_BY_KEY: dict[str, RegistryItemType] = {
    key: kind for kind, key in REGISTRY_TYPE_TO_KEY.items()
}


def card_kind_for_key(key: str) -> RegistryItemType | None:
    """The card kind filed under ``key``, or None when no card is filed there.

    Args:
        key: A result key, as a manifest output root spells it (``contacts``).

    Returns:
        The card kind, or None.
    """
    return _KIND_BY_KEY.get(key)


def assert_registry_key_completeness(table: dict[RegistryItemType, str] | None = None) -> None:
    """Assert every ``RegistryItemType`` declares the one key its payload is filed under.

    ADR-085 doctrine. The readers fall back to ``value.lower() + "s"`` for an
    undeclared type, and a fallback is exactly what hides the omission: measured
    2026-09-10, ``BROWSER_PAGE`` was missing and the fallback filed its payload under
    ``browser_pages`` while ``DOMAIN_REGISTRY`` and ``TYPE_TO_DOMAIN_MAP`` both
    declare ``browsers`` — so a plan referencing ``$steps.step_N.browsers`` resolved
    to nothing, in silence. Two kinds sharing a key would make a card's kind
    unreadable from its key, so a shared key is refused too.

    Called from ``run_failfast_validations`` (startup) so a missing entry refuses
    to boot, and from a unit test so CI catches it before merge.

    Args:
        table: The mapping to check; the shipped one by default (tests inject).

    Raises:
        AssertionError: If any ``RegistryItemType`` is missing or a key is shared.
    """
    checked = REGISTRY_TYPE_TO_KEY if table is None else table
    missing = {item_type for item_type in RegistryItemType if item_type not in checked}
    if missing:
        names = ", ".join(sorted(item_type.value for item_type in missing))
        raise AssertionError(
            f"REGISTRY_TYPE_TO_KEY is missing {len(missing)} RegistryItemType(s): "
            f"{names}. Every registry type must declare the plural key its payload "
            "is filed under, and it must be the one the domain taxonomy declares — "
            "see src/domains/agents/data_registry/card_keys.py."
        )
    keys = list(checked.values())
    shared = sorted({key for key in keys if keys.count(key) > 1})
    if shared:
        raise AssertionError(f"REGISTRY_TYPE_TO_KEY files several kinds under: {', '.join(shared)}")
