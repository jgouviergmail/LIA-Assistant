"""Program-added domain configs (single taxonomy extension point).

``domain_taxonomy`` is frozen at its size cap, so program-delivered domains
register through this ONE aggregator (net-zero taxonomy cost per new domain
— the ``program_manifests`` pattern applied to the DOMAIN_REGISTRY).
"""

from __future__ import annotations

from src.core.constants import SETTING_AGENT_NAME
from src.domains.agents.registry.domain_taxonomy import DomainConfig

PROGRAM_DOMAIN_CONFIGS: dict[str, DomainConfig] = {
    "news_article": DomainConfig(
        name="news_article",
        display_name="Personal News",
        description="Search the user's collected News and read already prepared articles or saved copies.",
        agent_names=["news_article_agent"],
        result_key="news_articles",
        related_domains=[],
        metadata={
            "provider": "internal",
            "requires_oauth": False,
            "requires_api_key": False,
            "feature_flag": "news_enabled",
        },
    ),
    "setting": DomainConfig(
        name="setting",
        display_name="Application settings",
        description=(
            "The user's own LIA application settings: saved font size, theme, language, timezone, "
            "personality and feature preferences, voice and Live, LIA's mood, briefing layout and "
            "shortcuts, notifications and the devices that receive them, LIA's own initiatives "
            "(messages it sends, discussions it opens), changing the user's own address or phone "
            "number, mail signature, default calendar, connected services, messaging channels, MCP "
            "servers, plugins, weather alerts, security, open sessions, account export. Also "
            "managing what LIA keeps for them: correct, pin, delete or export memories, journal "
            "entries, learned habits, interests, writing style, commitments, relations, saved "
            "answers, generated files, document spaces, recorded meetings and their reports, SMS, "
            "call history and health data; connection requests and what is shared with connected "
            "users; changing or deleting a routine or a reminder, running a routine now. Also which "
            "skills are installed and active: installing a skill that is ready (from the skill "
            "library, or one LIA proposed that waits to be installed), enabling, disabling, "
            "deleting or listing skills. Such a request leaves skill_name null, even when it names "
            "a skill. NOT for writing a skill or changing what one does."
        ),
        agent_names=[SETTING_AGENT_NAME],
        result_key="preferences",
        metadata={
            "provider": "internal",
            "requires_oauth": False,
            "feature_flag": "application_tools_enabled",
        },
    ),
    # Peers program: connections between USERS of this instance (relay
    # messages assistant-to-assistant, read shared calendars/tasks).
    "peer": DomainConfig(
        name="peer",
        display_name="User Connections",
        description=(
            "Connections with OTHER USERS of this LIA instance: relay a message to a connected user "
            "through their assistant, read the messages relayed with one, list connections, check a "
            "connected user's shared availability or tasks. NOT for connection requests or choosing "
            "what is shared (use setting), the user's own address book (use contact) or their own "
            "calendar (use event)."
        ),
        agent_names=["peer_agent"],
        result_key="peers",  # $steps.step_N.peers
        # NOT related to "contact": peer names resolve against the user's
        # ACCEPTED connections, never the address book — listing contact as
        # related pulled Google contact tools into every peer plan, and a
        # missing contacts scope then invalidated the WHOLE plan (runtime
        # defect 2026-07-30: availability question answered "nothing is
        # configured"). "event" stays: shared-calendar reads are adjacent.
        related_domains=["event"],
        metadata={"requires_oauth": False, "feature_flag": "peers_enabled"},
    ),
    # AI Document Generation (ADR-226): downloadable files written by a
    # dedicated LLM slot, rendered locally, stored as TTL attachments.
    "document_generation": DomainConfig(
        name="document_generation",
        display_name="Document Generation",
        description=(
            "Create downloadable documents (CSV, Excel, Word, PowerPoint, PDF, "
            "Markdown, text) from instructions and optional data. "
            "Use when the user asks for a file, an export, a report document, "
            "a spreadsheet or a presentation. NOT for images, NOT for a game or a "
            "page to use (interactive_page)."
        ),
        agent_names=["document_generation_agent"],
        result_key="document_generations",  # $steps.step_N.document_generations
        related_domains=[],
        is_routable=True,
        # requires_api_key False: uses the admin LLM Config slot.
        metadata={"provider": "internal", "requires_oauth": False, "requires_api_key": False},
    ),
    # Interactive pages (ADR-370): a page the model writes, shown live in the
    # conversation. A domain of its own so that a switched-off capability leaves
    # the analyzer's menu, and so that one sentence can tell a thing from its code.
    "interactive_page": DomainConfig(
        name="interactive_page",
        display_name="Interactive pages",
        description=(
            "Create a self-contained interactive web page the user can use right away "
            "in the conversation: a game, a quiz, a calculator, a timer, a simulation, "
            "an animation, a small tool, including when they say 'in HTML'. Also change "
            "such a page, display HTML code as a working page, or show a page's source. "
            "NOT when the user asks to see, get or explain source code they did not "
            "already receive as a page (answer directly), NOT to use as it is what an "
            "available skill offers (play a game, roll dice: the skill, with no domain), "
            "NOT for documents (document_generation), NOT for images (image_generation)."
        ),
        agent_names=["interactive_page_agent"],
        result_key="interactive_pages",  # $steps.step_N.interactive_pages
        related_domains=[],
        is_routable=True,
        # requires_api_key False: uses the admin LLM Config slot.
        metadata={"provider": "internal", "requires_oauth": False, "requires_api_key": False},
    ),
    # Long-term memory as an active lookup (ADR-313): what LIA remembers about
    # the person, searched on demand for a subject the turn discovers. The
    # passive per-turn injection (memory_injection) is unchanged. The voice offers
    # the domain for what was SAID (the exchange search) and keeps its own door to
    # the memories: the native ``recall_memories`` lookup stands for the memory
    # search, which a voice is never offered beside it (``shared/domain_surfaces``).
    "memory": DomainConfig(
        name="memory",
        display_name="Long-term memory",
        description=(
            "What LIA REMEMBERS about the user (preferences, people in their life, significant "
            "events, standing instructions), and what was SAID in their past discussions with LIA, "
            "word for word. For a fact about them or something said before that the request does "
            "not settle. Search only: remembering something new needs no tool. NOT for correcting, "
            "pinning or erasing one, nor the habits, interests or writing style LIA learned (use "
            "setting), the address book (use contact) or their documents (use document)."
        ),
        agent_names=["memory_agent"],
        result_key="memories",  # $steps.step_N.memories
        related_domains=[],
        metadata={"provider": "internal", "requires_oauth": False},
    ),
    # LIA's own journal as an active lookup (ADR-318). The passive per-turn
    # injection is unchanged; the lookup serves a subject the turn discovers.
    "journal": DomainConfig(
        name="journal",
        display_name="LIA's journal",
        description=(
            "LIA's OWN journal: what LIA noted for itself from past conversations with the user — "
            "how to work with them (directives), patterns it observed, facets of its portrait of "
            "the user. Use when the user asks what LIA noticed, learned or noted about them, or to "
            "recall how LIA should handle a subject. NOT for changing or erasing an entry (use "
            "setting), the user's memories (use memory) or their documents (use document)."
        ),
        agent_names=["journal_agent"],
        result_key="journals",  # $steps.step_N.journals
        related_domains=[],
        metadata={
            "provider": "internal",
            "requires_oauth": False,
            "feature_flag": "journals_enabled",
        },
    ),
    # Exact computations (ADR-318): arithmetic, dates and currency — what a model
    # must not do in its head. Internal, no OAuth, no personal data.
    "calculation": DomainConfig(
        name="calculation",
        display_name="Calculation",
        description=(
            "Exact computations the model must NOT do in its head: arithmetic "
            "(totals, percentages, VAT, unit prices, splits, averages, interest), "
            "date and time arithmetic (days until a date, ages, weekdays, adding "
            "days or business days, time zone conversion) and currency conversion "
            "at the published reference rate. Use it whenever an answer states a "
            "computed figure, a computed date or a converted amount. NOT for "
            "looking data up (use the domain that holds it)."
        ),
        agent_names=["calculation_agent"],
        result_key="calculations",  # $steps.step_N.calculations
        related_domains=[],
        metadata={"provider": "internal", "requires_oauth": False},
    ),
    # What LIA did and read for the person (ADR-318), from its own registers
    # (ADR-263). Read-only; the registers exist on every deployment.
    "activity": DomainConfig(
        name="activity",
        display_name="LIA's activity",
        description=(
            "What LIA itself DID and CONSULTED for the user, from its transparency "
            "registers: the actions it performed (messages sent, events created, "
            "notifications) with their outcome, and the data it read, over a "
            "period. Use for 'what did you do for me', 'did you send it', 'what "
            "did you do on your own'. NOT the user's own calendar or tasks (use "
            "event, task)."
        ),
        agent_names=["activity_agent"],
        result_key="activities",  # $steps.step_N.activities
        related_domains=[],
        metadata={"provider": "internal", "requires_oauth": False},
    ),
    # The files LIA produced, found again and shown (ADR-318) — the gallery of
    # ADR-279 as a lookup. Deliberately absent from PHONE_DOMAINS: what it finds
    # is shown as chat cards, which no voice surface draws.
    "generated_file": DomainConfig(
        name="generated_file",
        display_name="Files LIA produced",
        description=(
            "The files LIA PRODUCED for the user — generated images and documents, browser "
            "screenshots, images a connection shared — found again and shown in the chat. NOT for "
            "deleting one (use setting), the user's Drive files (use file) or creating a new image "
            "or document (use image_generation, document_generation)."
        ),
        agent_names=["generated_file_agent"],
        result_key="generated_files",  # $steps.step_N.generated_files
        related_domains=[],
        metadata={"provider": "internal", "requires_oauth": False},
    ),
    # Workboard (ADR-276): the person's own board of tickets, which LIA can
    # also run alone. Singular noun, like every other domain — `result_key` is
    # DERIVED here and never re-listed anywhere else.
    "ticket": DomainConfig(
        name="ticket",
        display_name="Workboard",
        description=(
            "The user's own WORKBOARD of tickets: create a ticket, move it between columns (idea, "
            "to do, in progress, waiting, validating, done, cancelled), change its priority, dates "
            "or category, comment on it, read one in full, list what is on the board or overdue and "
            "its categories, hand one to LIA or to a connected user, delete one. Words that point "
            "here: workboard, board, ticket, kanban, column. NOT a to-do in the user's provider "
            "account (use task), NOT a push notification at a given time (use reminder), and NOT a "
            "recurring job the scheduler runs (use automation)."
        ),
        agent_names=["ticket_agent"],
        result_key="tickets",  # $steps.step_N.tickets
        # A ticket can be handed to a connected user, so a peer name in the
        # sentence must keep the peer directory in play. Nothing else: listing
        # `contact` here would pull the address book into every board plan,
        # the exact defect the peer domain records above.
        related_domains=["peer"],
        metadata={
            "provider": "internal",
            "requires_oauth": False,
            "feature_flag": "workboard_enabled",
        },
    ),
    # The Media section (lot F, 2026-11-27): the TV guide of the person's country and the
    # films at its cinema, read by LIA as by the page. The operator's switch removes both
    # agents from the turn's catalogue (`CapabilitySpec(MEDIA).agents`).
    "broadcast": DomainConfig(
        name="broadcast",
        display_name="TV guide",
        description=(
            "The TV guide of the person's country: what airs now, tonight (prime time and "
            "late evening), tomorrow or on a given day, by channel, genre or part of the day; "
            "one broadcast in full (synopsis, cast), and the TMDB rating of a film on TV."
        ),
        agent_names=["broadcast_agent"],
        result_key="broadcasts",
        related_domains=["film"],
        metadata={
            "provider": "internal",
            "requires_oauth": False,
            "requires_api_key": False,
            "feature_flag": "media_enabled",
        },
    ),
    "film": DomainConfig(
        name="film",
        display_name="Films",
        description=(
            "Films at the cinema in the person's country (now showing, this week's releases, still "
            "showing, coming soon, best rated, hidden gems) and any film TMDB knows: its synopsis, "
            "runtime, cast, rating and trailer, what else its directors made; the person's watch "
            "list; streaming films and dated regional offers in Media Stream."
        ),
        agent_names=["film_agent"],
        result_key="films",
        # Film and series IDs are distinct namespaces, with no cross-domain binding.
        related_domains=[],
        metadata={
            "provider": "tmdb",
            "requires_oauth": False,
            "requires_api_key": False,
            "feature_flag": "media_enabled",
        },
    ),
    "series": DomainConfig(
        name="series",
        display_name="Series",
        description=(
            "Television series: streaming selection, title search, synopsis, cast, creators and "
            "what else they made, seasons, episode durations, dated regional offers and the "
            "person's watch list."
        ),
        agent_names=["series_agent"],
        result_key="series",
        related_domains=[],
        metadata={
            "provider": "tmdb",
            "requires_oauth": False,
            "requires_api_key": False,
            "feature_flag": "media_enabled",
        },
    ),
}
