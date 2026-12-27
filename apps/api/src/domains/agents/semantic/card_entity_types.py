"""The ontology entity of every card kind the evidence entities do not cover.

Also the classes of results that are no card but whose fields a role may take
(a route matrix, a forecast's days) or whose identifiers they return (a mail filter,
a routine), named by ``ToolManifest.result_class`` or by the class-typed container
of a structured copy.

ADR-335 amendment 2026-12-06. A card field's meaning is the relation the ontology
gives from the card's entity to the field's declared type: a card kind without an
entity gave its fields no meaning, and a role-bearing consumer refused them all
(a weather report's locality, a route's destination). Every native card kind now
names its entity (``card_entities.CARD_ENTITIES``), and the boot refuses a typed
card field its entity does not relate (``registry_integrity``).

Properties name the values a card holds, by their exact declared types (ADR-233:
no subsumption, composition of declared relations only). Nested classes are
walked: a route's destination is a postal address, which holds the written
address and the locality.
"""

from src.domains.agents.semantic.semantic_type import SemanticType, TypeCategory
from src.domains.agents.semantic.type_registry import TypeRegistry

TASK = SemanticType(
    name="Task",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A to-do item in a task list, or the task list itself filed with the tasks",
    properties={
        "identifier": "task_id",
        "task_list": "task_list_id",
        "title": "Text",
        "notes": "Text",
        "due": "datetime",
        "updated": "datetime",
        "status": "task_status",
        "link": "URL",
    },
)

DIGITAL_DOCUMENT = SemanticType(
    name="DigitalDocument",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A file of a drive or an attachment kept by LIA",
    uri="http://schema.org/DigitalDocument",
    properties={
        "identifier": "file_id",
        "name": "file_name",
        "content": "file_content",
        "mime_type": "file_mime_type",
        "size": "file_size",
        "created": "datetime",
        "expires": "datetime",
        "modified": "modification_timestamp",
        "owner_email": "email_address",
        "shared": "shared_status",
        "shared_by": "person_name",
    },
)

EMAIL_ATTACHMENT = SemanticType(
    name="EmailAttachment",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A file attached to an email message",
    properties={
        "identifier": "email_attachment_id",
        "name": "file_name",
        "content": "file_content",
        "mime_type": "file_mime_type",
        "size": "file_size",
    },
)

CALENDAR = SemanticType(
    name="Calendar",
    parent="Intangible",
    category=TypeCategory.TEMPORAL,
    description="A calendar of the person's account",
    properties={"identifier": "calendar_id", "name": "Text", "access_role": "access_role"},
)

TIME_SLOT = SemanticType(
    name="TimeSlot",
    parent="Intangible",
    category=TypeCategory.TEMPORAL,
    description="A free or busy span of time in the person's calendars",
    properties={"start": "datetime", "end": "datetime"},
)

ROUTE = SemanticType(
    name="Route",
    parent="Intangible",
    category=TypeCategory.LOCATION,
    description="A computed route between two places, with its timing and traffic",
    properties={
        "origin": "PostalAddress",
        "destination": "PostalAddress",
        "travel_mode": "travel_mode",
        "distance": "distance",
        "duration": "duration_minutes",
        "duration_label": "formatted_time",
        "departure": "datetime",
        "departure_label": "formatted_time",
        "arrival": "datetime",
        "arrival_label": "formatted_time",
        "traffic": "traffic_condition",
        "steps": "navigation_steps",
        "maps_url": "google_maps_url",
    },
)

HOURLY_WEATHER = SemanticType(
    name="HourlyWeather",
    parent="Intangible",
    category=TypeCategory.MEASUREMENT,
    description="The weather expected at one hour",
    properties={
        "time": "unix_timestamp",
        "time_label": "formatted_time",
        "temperature": "temperature",
    },
)

WEATHER_REPORT = SemanticType(
    name="WeatherReport",
    parent="Intangible",
    category=TypeCategory.MEASUREMENT,
    description="The weather at a place: current conditions and the hours to come",
    properties={
        "location": "Place",
        "temperature": "temperature",
        "feels_like": "temperature",
        "humidity": "humidity",
        "wind_speed": "wind_speed",
        "hourly": "HourlyWeather",
    },
)

WIKIPEDIA_ARTICLE = SemanticType(
    name="WikipediaArticle",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A Wikipedia article",
    properties={
        "identifier": "wikipedia_page_id",
        "url": "URL",
        "title": "Text",
        "summary": "Text",
    },
)

SEARCH_ANSWER = SemanticType(
    name="SearchAnswer",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="An answer composed by a web answer engine, with its citations",
    properties={"answer": "Text", "citation": "citation_url"},
)

WEB_SEARCH_RESULT = SemanticType(
    name="WebSearchResult",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A page a web search returned",
    properties={"url": "URL", "title": "Text", "snippet": "Text"},
)

WEB_PAGE = SemanticType(
    name="WebPage",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A public web page read by LIA",
    uri="http://schema.org/WebPage",
    properties={"url": "URL", "title": "Text", "content": "Text", "language": "language_code"},
)

BROWSER_PAGE = SemanticType(
    name="BrowserPage",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A page the browser agent visited",
    properties={"url": "URL", "title": "Text", "content": "Text"},
)

LIGHT = SemanticType(
    name="Light",
    parent="Thing",
    category=TypeCategory.STATUS,
    description="A connected light of the person's home",
    properties={"identifier": "hue_light_id", "name": "Text"},
)

REMINDER = SemanticType(
    name="Reminder",
    parent="Intangible",
    category=TypeCategory.TEMPORAL,
    description="A reminder LIA rings at a given instant",
    properties={
        "identifier": "reminder_id",
        "content": "Text",
        "trigger": "trigger_datetime",
        "trigger_label": "formatted_time",
        "created": "datetime",
    },
)

TICKET = SemanticType(
    name="Ticket",
    parent="Intangible",
    category=TypeCategory.STATUS,
    description="A ticket of the workboard",
    properties={
        "identifier": "ticket_id",
        "title": "Text",
        "start": "datetime",
        "due": "datetime",
        "priority": "ticket_priority",
        "status": "ticket_status",
    },
)

FILM = SemanticType(
    name="Film",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A film",
    uri="http://schema.org/Movie",
    properties={"identifier": "tmdb_film_id", "title": "Text"},
)

TV_SERIES = SemanticType(
    name="TVSeries",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A television series",
    uri="http://schema.org/TVSeries",
    properties={"identifier": "tmdb_series_id", "title": "Text"},
)

TV_BROADCAST = SemanticType(
    name="TVBroadcast",
    parent="Event",
    category=TypeCategory.TEMPORAL,
    description="A programme broadcast on a television channel, possibly a film",
    properties={"title": "Text", "channel": "Text", "start": "datetime", "film": "Film"},
)

NEWS_ARTICLE = SemanticType(
    name="NewsArticle",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A news article kept by LIA",
    uri="http://schema.org/NewsArticle",
    properties={
        "identifier": "news_article_reference",
        "title": "Text",
        "url": "URL",
        "published": "datetime",
    },
)

NOTE = SemanticType(
    name="Note",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A note the person keeps",
    properties={"title": "Text", "content": "Text"},
)

DRAFT = SemanticType(
    name="Draft",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="An act LIA prepared and asks the person to confirm",
    properties={"summary": "Text", "content": "Text", "created": "datetime"},
)

CHART = SemanticType(
    name="Chart",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A chart LIA drew from data",
    properties={"title": "Text"},
)

SKILL_APP = SemanticType(
    name="SkillApp",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="A rich output a skill produced (a frame or an image)",
    properties={"title": "Text"},
)

INTERACTIVE_PAGE = SemanticType(
    name="InteractivePage",
    parent="CreativeWork",
    category=TypeCategory.CONTENT,
    description="An interactive page LIA wrote (ADR-370)",
    properties={"title": "Text", "content": "Text"},
)

# Classes of results that are no card, when their fields carry values a role may
# take: the root fields of a route matrix, the days of a forecast.
ROUTE_MATRIX = SemanticType(
    name="RouteMatrix",
    parent="Intangible",
    category=TypeCategory.LOCATION,
    description="Travel times between several origins and destinations, and their best order",
    properties={
        "origin": "PostalAddress",
        "destination": "PostalAddress",
        "matrix": "route_matrix",
        "optimal_order": "optimal_order",
        "travel_mode": "travel_mode",
        # What each cell of the matrix holds.
        "distance": "distance",
        "duration": "duration_minutes",
        "duration_label": "formatted_time",
        "condition": "route_condition",
    },
)

DAILY_WEATHER = SemanticType(
    name="DailyWeather",
    parent="Intangible",
    category=TypeCategory.MEASUREMENT,
    description="The weather expected on one day",
    properties={
        "date": "Date",
        "temp_max": "temperature",
        "temp_min": "temperature",
        "wind_speed": "wind_speed",
    },
)

# An address a mailbox can send as: what a send-as alias of the mailbox settings is,
# its own or one the person shares — an address the e-mail role may take.
MAILBOX_IDENTITY = SemanticType(
    name="MailboxIdentity",
    parent="Intangible",
    category=TypeCategory.IDENTITY,
    description="An address the person's mailbox can send as: their own, or one they share",
    properties={"email": "email_address", "display_name": "Text"},
)

# What the identifiers some tools return designate, when no card holds them: typed by
# its class, a result says which entity each identifier names. No role judges an
# identifier: it keeps its structural admission (ADR-335 amendments 2026-11-30, 2026-12-06).
EMAIL_FILTER = SemanticType(
    name="EmailFilter",
    parent="Intangible",
    category=TypeCategory.CONTENT,
    description="A rule the person's mailbox applies to the mail it receives",
    properties={"identifier": "email_filter_id"},
)

DEVOPS_SESSION = SemanticType(
    name="DevopsSession",
    parent="Intangible",
    category=TypeCategory.CONTENT,
    description="A conversation the operator's DevOps assistant holds on the server",
    properties={"identifier": "devops_session_id"},
)

PLATFORM_INCIDENT = SemanticType(
    name="PlatformIncident",
    parent="Intangible",
    category=TypeCategory.CONTENT,
    description="An incident the platform's monitoring opened",
    properties={"identifier": "incident_id"},
)

ROUTINE = SemanticType(
    name="Routine",
    parent="Intangible",
    category=TypeCategory.TEMPORAL,
    description="A routine LIA runs for the person, on a schedule or a condition",
    properties={"identifier": "automation_id"},
)

KNOWLEDGE_DOCUMENT = SemanticType(
    name="KnowledgeDocument",
    parent="Intangible",
    category=TypeCategory.CONTENT,
    description="A document in one of the person's knowledge spaces",
    properties={"identifier": "knowledge_document_id"},
)

DOCUMENT_DATASET = SemanticType(
    name="DocumentDataset",
    parent="Intangible",
    category=TypeCategory.CONTENT,
    description=(
        "What a set of the person's documents gives, transcribed into records and kept "
        "under a reference for the artefacts built on it"
    ),
    properties={"identifier": "document_dataset_id"},
)

#: Every class this module adds, in registration order (a class before its user).
CARD_ENTITY_TYPES: tuple[SemanticType, ...] = (
    TASK,
    DIGITAL_DOCUMENT,
    EMAIL_ATTACHMENT,
    CALENDAR,
    TIME_SLOT,
    ROUTE,
    HOURLY_WEATHER,
    WEATHER_REPORT,
    WIKIPEDIA_ARTICLE,
    SEARCH_ANSWER,
    WEB_SEARCH_RESULT,
    WEB_PAGE,
    BROWSER_PAGE,
    LIGHT,
    REMINDER,
    TICKET,
    FILM,
    TV_SERIES,
    TV_BROADCAST,
    NEWS_ARTICLE,
    NOTE,
    DRAFT,
    CHART,
    SKILL_APP,
    INTERACTIVE_PAGE,
    ROUTE_MATRIX,
    DAILY_WEATHER,
    MAILBOX_IDENTITY,
    EMAIL_FILTER,
    DEVOPS_SESSION,
    PLATFORM_INCIDENT,
    ROUTINE,
    KNOWLEDGE_DOCUMENT,
    DOCUMENT_DATASET,
)


def load_card_entity_types(registry: TypeRegistry) -> None:
    """Register the card entities into the ontology.

    Args:
        registry: The ontology being loaded (after the core value types).
    """
    for definition in CARD_ENTITY_TYPES:
        registry.register(definition)
