"""Which ontology entity each registry card is — one table, every card kind.

ADR-335 amendment 2026-12-06. A card's kind says what the card IS in the
ontology: a CONTACT card is a ``Contact``, a LOCATION card (a reverse-geocoded
position) is a ``Place``. The guard reads a card's fields through that entity;
domain expansion reads the same entities, so this is the one place the fact is
written. A kind with no entity is declared so, never left out (ADR-085): a card
the ontology does not describe holds no value whose meaning it can establish.
"""

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType

from src.domains.agents.data_registry.models import RegistryItemType
from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
from src.domains.agents.registry.value_contracts import ImplicitSubject
from src.domains.agents.semantic.type_registry import TypeRegistry


@dataclass(frozen=True)
class CardEntity:
    """The ontology entity a card is.

    Attributes:
        entity: The ontology entity type (``Contact``).
        evidence_domain: The domain whose earlier items are expansion evidence for
            this entity (a reference to a shown contact adds the contact domain), or
            None when a reference to this card is no expansion evidence.
        subject: The one subject every card of this kind describes, when a consumer
            can resolve that subject from an empty value (the current-location card
            is always the person's own position); None otherwise.
    """

    entity: str
    evidence_domain: str | None = None
    subject: ImplicitSubject | None = None


#: Card kinds whose entity the ontology cannot declare, each with its reason: the
#: boot refuses any other kind without an entity (ADR-335 amendment 2026-12-06).
UNDECLARED_CARD_KINDS: Mapping[RegistryItemType, str] = MappingProxyType(
    {
        RegistryItemType.MCP_RESULT: (
            "an MCP server's result is discovered at run time: its shape and meaning are the "
            "server's, never declared in LIA's ontology"
        ),
        RegistryItemType.MCP_APP: (
            "an MCP application widget is discovered at run time with its server's tools"
        ),
    }
)

CARD_ENTITIES: Mapping[RegistryItemType, CardEntity | None] = MappingProxyType(
    {
        RegistryItemType.CONTACT: CardEntity("Contact", evidence_domain="contact"),
        RegistryItemType.EMAIL: CardEntity("EmailMessage", evidence_domain="email"),
        RegistryItemType.SMS: CardEntity("SmsMessage"),
        RegistryItemType.EVENT: CardEntity("CalendarEvent", evidence_domain="event"),
        RegistryItemType.PLACE: CardEntity("Place", evidence_domain="place"),
        RegistryItemType.LOCATION: CardEntity("Place", subject=ImplicitSubject.OWN_POSITION),
        RegistryItemType.TASK: CardEntity("Task"),
        RegistryItemType.FILE: CardEntity("DigitalDocument"),
        RegistryItemType.CALENDAR: CardEntity("Calendar"),
        RegistryItemType.ROUTE: CardEntity("Route"),
        RegistryItemType.WEATHER: CardEntity("WeatherReport"),
        RegistryItemType.WIKIPEDIA_ARTICLE: CardEntity("WikipediaArticle"),
        RegistryItemType.SEARCH_RESULT: CardEntity("SearchAnswer"),
        RegistryItemType.WEB_SEARCH: CardEntity("WebSearchResult"),
        RegistryItemType.HUE_LIGHT: CardEntity("Light"),
        RegistryItemType.DRAFT: CardEntity("Draft"),
        RegistryItemType.CHART: CardEntity("Chart"),
        RegistryItemType.REMINDER: CardEntity("Reminder"),
        RegistryItemType.WEB_PAGE: CardEntity("WebPage"),
        RegistryItemType.MCP_RESULT: None,
        RegistryItemType.MCP_APP: None,
        RegistryItemType.SKILL_APP: CardEntity("SkillApp"),
        RegistryItemType.PAGE_APP: CardEntity("InteractivePage"),
        RegistryItemType.BROWSER_PAGE: CardEntity("BrowserPage"),
        RegistryItemType.NOTE: CardEntity("Note"),
        RegistryItemType.CALENDAR_SLOT: CardEntity("TimeSlot"),
        RegistryItemType.TICKET: CardEntity("Ticket"),
        RegistryItemType.BROADCAST: CardEntity("TVBroadcast"),
        RegistryItemType.NEWS_ARTICLE: CardEntity("NewsArticle"),
        RegistryItemType.FILM: CardEntity("Film"),
        RegistryItemType.SERIES: CardEntity("TVSeries"),
    }
)


def card_kind(value: object) -> RegistryItemType | None:
    """A card's kind, whether the card is a model or its serialized form.

    Args:
        value: A ``RegistryItemType``, or its value as a serialized card spells it.

    Returns:
        The kind, or None for anything else.
    """
    if isinstance(value, RegistryItemType):
        return value
    try:
        return RegistryItemType(value)
    except ValueError:
        return None


def card_entity(kind: object) -> str | None:
    """The ontology entity a card of ``kind`` is, or None.

    Args:
        kind: A ``RegistryItemType``, or its value as a serialized card spells it.

    Returns:
        The entity name, or None for a kind without entity or an unknown kind.
    """
    known = card_kind(kind)
    declared = CARD_ENTITIES.get(known) if known is not None else None
    return declared.entity if declared is not None else None


def evidence_entity_by_domain() -> dict[str, str]:
    """Evidence domain → ontology entity, derived from the one table."""
    return {
        declared.evidence_domain: declared.entity
        for declared in CARD_ENTITIES.values()
        if declared is not None and declared.evidence_domain is not None
    }


def assert_card_entities_complete(registry: TypeRegistry) -> None:
    """Refuse to boot on a card kind without a declaration or an entity the ontology lacks.

    Args:
        registry: The loaded ontology.

    Raises:
        RuntimeError: Listing every inconsistency found.
    """
    problems = list(_declaration_problems())
    for kind, declared in CARD_ENTITIES.items():
        if declared is not None:
            problems.extend(_entity_problems(kind, declared, registry))
    domains = [
        declared.evidence_domain
        for declared in CARD_ENTITIES.values()
        if declared is not None and declared.evidence_domain is not None
    ]
    shared = sorted({domain for domain in domains if domains.count(domain) > 1})
    if shared:
        problems.append(f"evidence domain(s) declared twice: {', '.join(shared)}")
    if problems:
        raise RuntimeError("Card entity table incomplete: " + "; ".join(problems))


def _declaration_problems() -> Iterator[str]:
    """Every card kind declared, with an entity or with its written reason, never both."""
    for kind in RegistryItemType:
        declared = CARD_ENTITIES.get(kind)
        if kind not in CARD_ENTITIES:
            yield f"card kind '{kind.value}' declares no entity (declare None explicitly)"
        elif declared is None and kind not in UNDECLARED_CARD_KINDS:
            yield (
                f"card kind '{kind.value}' has no entity: declare its ontology class in "
                "card_entity_types.py, or its reason in UNDECLARED_CARD_KINDS"
            )
        elif declared is not None and kind in UNDECLARED_CARD_KINDS:
            yield f"card kind '{kind.value}' is declared both with an entity and without one"


def _entity_problems(
    kind: RegistryItemType, declared: CardEntity, registry: TypeRegistry
) -> Iterator[str]:
    """What one declared card entity lacks: properties, a known domain, its source domains."""
    definition = registry.get(declared.entity)
    if definition is None or not definition.properties:
        yield f"card kind '{kind.value}': entity '{declared.entity}' has no ontology properties"
    if declared.evidence_domain is None:
        return
    if declared.evidence_domain not in DOMAIN_REGISTRY:
        yield f"card kind '{kind.value}': evidence domain '{declared.evidence_domain}' is unknown"
    if definition is not None and not definition.source_domains:
        yield f"card kind '{kind.value}': entity '{declared.entity}' has no source_domains"
