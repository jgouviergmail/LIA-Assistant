"""Guard: a domain's sentence says every tool of the domain.

``DomainConfig.description`` is all the query analyzer reads before it routes a request, and
the first thing a model that defers its tools reads of them (ADR-404 amendment 2026-12-25). A
tool the sentence leaves out is a tool LIA is taken to lack, and nothing else fails: ``sms``
said « No sending » weeks after it could send, ``email`` never said the auto-reply.

``SAID`` is the other half of each sentence: words copied from it, and the tools they announce.
A tool that joins a domain reds here until the sentence says it, and so do words that leave a
sentence. The settings are said by binding unit, which binds whole: no sentence can name two
hundred tools.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Mapping

import pytest

from src.core.constants import SETTING_AGENT_NAME
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue_loader import initialize_catalogue
from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY, domain_of_agent
from tests.unit.domains.agents.registry.catalogue_flags import enable_every_catalogue_flag

pytestmark = [pytest.mark.unit]

#: Domain → words of its sentence → the tools they say (binding units for the settings).
SAID: dict[str, dict[str, tuple[str, ...]]] = {
    "activity": {"What LIA itself DID and CONSULTED": ("get_my_activity_tool",)},
    "automation": {
        "Create, list, enable or disable recurring automations": (
            "create_scheduled_action_tool",
            "list_scheduled_actions_tool",
            "toggle_scheduled_action_tool",
        ),
    },
    "brave": {"Web and news search": ("brave_search_tool", "brave_news_tool")},
    "broadcast": {
        "The TV guide of the person's country": ("get_tv_guide_tool",),
        "one broadcast in full": ("get_tv_broadcast_tool",),
    },
    "browser": {"Interactive web browsing": ("browser_task_tool",)},
    "calculation": {
        "arithmetic (totals": ("calculate_tool",),
        "date and time arithmetic": ("date_time_tool",),
        "currency conversion": ("convert_currency_tool",),
    },
    "contact": {
        "search contacts by name, email or phone": ("get_contacts_tool",),
        "create, update or delete": (
            "create_contact_tool",
            "update_contact_tool",
            "delete_contact_tool",
        ),
        "contact groups and who is in one": (
            "list_contact_groups_tool",
            "get_contact_group_members_tool",
        ),
        "exchanged with but never saved": ("search_other_contacts_tool",),
        "everything known about ONE person": ("get_person_overview_tool",),
    },
    "context": {
        "managing conversation context": ("get_context_list", "set_current_item"),
        "resolving references": ("resolve_reference",),
        "tracking state": ("get_context_state", "list_active_domains"),
    },
    "devops": {
        "Server infrastructure and DevOps administration": (
            "claude_server_inspect_tool",
            "claude_server_act_tool",
        ),
        "container logs": ("platform_logs_tool",),
        "server health checks": ("platform_health_tool",),
        "disk/memory/CPU monitoring": ("platform_metrics_tool",),
        "production error analysis": ("platform_incidents_tool",),
    },
    "document": {
        "search them by meaning": ("search_user_documents_tool",),
        "list the documents of a space": ("list_user_documents_tool",),
        "read documents whole": ("read_user_document_tool",),
        "gather the data of a whole set": ("extract_documents_data_tool",),
    },
    "document_generation": {"Create downloadable documents": ("generate_document",)},
    "email": {
        "Read, search, send, reply and forward emails": (
            "get_emails_tool",
            "send_email_tool",
            "reply_email_tool",
            "forward_email_tool",
        ),
        "read an attachment": ("get_email_attachment_tool",),
        "mail something to the user themselves": ("send_email_to_me_tool",),
        "what is urgent or needs an answer": ("get_inbox_analysis_tool",),
        "Mark read or unread": ("set_email_read_state_tool",),
        "star, archive, move, report spam": ("organize_emails_tool",),
        "trash": ("delete_email_tool",),
        "labels and folders": (
            "list_labels_tool",
            "create_label_tool",
            "update_label_tool",
            "delete_label_tool",
            "apply_labels_tool",
            "remove_labels_tool",
            "manage_mail_folder_tool",
        ),
        "sorting rules": (
            "create_email_filter_tool",
            "delete_email_filter_tool",
            "get_mailbox_settings_tool",
        ),
        "the auto-reply": ("set_vacation_responder_tool", "get_mailbox_settings_tool"),
        "Prepare, list, edit, delete and send the user's own mailbox drafts": (
            "create_mailbox_draft_tool",
            "create_mailbox_reply_draft_tool",
            "create_mailbox_forward_draft_tool",
            "list_mailbox_drafts_tool",
            "update_mailbox_draft_tool",
            "delete_mailbox_drafts_tool",
            "send_mailbox_draft_tool",
        ),
    },
    "event": {
        "search, create, update, cancel meetings": (
            "get_events_tool",
            "create_event_tool",
            "update_event_tool",
            "delete_event_tool",
        ),
        "answer an invitation": ("respond_to_event_tool",),
        "when the user is free": ("find_availability_tool",),
        "list their calendars": ("list_calendars_tool",),
    },
    "file": {
        "search and browse": ("get_files_tool",),
        "read one": ("read_document_tool", "read_spreadsheet_tool"),
        "add to it": ("append_document_text_tool", "write_spreadsheet_tool"),
        "correct it": ("replace_document_text_tool", "write_spreadsheet_tool"),
        "create a folder, upload, rename, move, copy": ("manage_files_tool",),
        "trash": ("delete_file_tool",),
        "share": ("share_file_tool",),
    },
    "film": {
        "Films at the cinema in the person's country": ("list_cinema_films_tool",),
        "any film TMDB knows": ("search_films_tool", "get_film_details_tool"),
        "what else its directors made": ("get_film_directors_works_tool",),
        "the person's watch list": ("get_watchlist_tool", "update_watchlist_tool"),
        "streaming films": ("list_stream_films_tool",),
    },
    "generated_file": {"The files LIA PRODUCED": ("find_generated_files_tool",)},
    "health": {
        "Summaries": (
            "get_health_overview_tool",
            "get_steps_summary_tool",
            "get_heart_rate_summary_tool",
        ),
        "per-day breakdowns": ("get_steps_daily_breakdown_tool",),
        "comparison to a rolling 28-day baseline": (
            "compare_steps_to_baseline_tool",
            "compare_heart_rate_to_baseline_tool",
        ),
        "notable recent variations": ("detect_health_changes_tool",),
    },
    "hue": {
        "list lights": ("list_hue_lights_tool",),
        "turn on/off, adjust brightness and color": ("control_hue_light_tool",),
        "control rooms": ("control_hue_room_tool", "list_hue_rooms_tool"),
        "list and activate scenes": ("list_hue_scenes_tool", "activate_hue_scene_tool"),
    },
    "image_generation": {
        "Generate images": ("generate_image",),
        "Edit existing images": ("edit_image",),
    },
    "interactive_page": {
        "Create a self-contained interactive web page": ("generate_interactive_page",)
    },
    "journal": {"what LIA noted for itself": ("search_journal_tool",)},
    "memory": {
        "What LIA REMEMBERS about the user": ("search_memories_tool",),
        "what was SAID in their past discussions": ("search_conversations_tool",),
    },
    "news_article": {
        "Search the user's collected News": ("search_news_tool",),
        "read already prepared articles": ("get_news_article_tool",),
    },
    "peer": {
        "relay a message to a connected user": ("send_peer_message_tool",),
        "read the messages relayed with one": ("get_peer_messages_tool",),
        "list connections": ("list_peer_connections_tool",),
        "shared availability or tasks": ("get_peer_availability_tool", "get_peer_tasks_tool"),
    },
    "perplexity": {
        "web search with synthesized answers": ("perplexity_search_tool",),
        "Deep explanations": ("perplexity_ask_tool",),
    },
    "place": {
        "Find nearby businesses": ("get_places_tool",),
        "user geolocation (where am I)": ("get_current_location_tool",),
    },
    "query": {
        "load the instructions of one": ("activate_skill_tool",),
        "read its resources": ("read_skill_resource",),
        "run its scripts and commands": ("run_skill_script", "run_skill_command"),
        "propose a new one to install": ("import_user_skill",),
    },
    "reminder": {
        "Set one": ("create_reminder_tool",),
        "list the pending ones": ("list_reminders_tool",),
        "cancel one": ("cancel_reminder_tool",),
    },
    "route": {
        "directions between two locations": ("get_route_tool",),
        "distance matrix": ("get_route_matrix_tool",),
    },
    "series": {
        "streaming selection": ("list_stream_series_tool",),
        "title search": ("search_series_tool",),
        "synopsis, cast": ("get_series_details_tool",),
        "creators and what else they made": ("get_series_creators_works_tool",),
        "the person's watch list": ("get_series_watchlist_tool", "update_series_watchlist_tool"),
    },
    "setting": {
        "saved font size, theme, language, timezone, personality": (
            "lia_preferences",
            "lia_personality",
        ),
        "feature preferences": ("lia_assistant_preferences",),
        "voice and Live": ("lia_live_connectors", "lia_live_preferences"),
        "LIA's mood": ("lia_psyche",),
        "briefing layout and shortcuts": ("lia_layout_preferences",),
        "notifications and the devices that receive them": (
            "lia_notification_preferences",
            "lia_notification_devices",
        ),
        "messages it sends": ("lia_heartbeat_preferences",),
        "discussions it opens": ("lia_proactive_discussions",),
        "the user's own address": ("lia_locations",),
        "phone number": ("lia_phone_identity",),
        "mail signature, default calendar": ("lia_connector_preferences",),
        "connected services": ("lia_connections",),
        "messaging channels": ("lia_channels",),
        "MCP servers": ("lia_personal_mcp", "lia_shared_mcp_preferences"),
        "plugins": ("lia_plugins",),
        "weather alerts": ("lia_weather_alerts",),
        "security": ("lia_security",),
        "open sessions": ("lia_device_sessions",),
        "account export": ("lia_account_export",),
        "memories": ("lia_memories",),
        "journal entries": ("lia_journals",),
        "learned habits": ("lia_habits",),
        "interests": ("lia_interests",),
        "writing style": ("lia_writing_style",),
        "commitments": ("lia_open_loops",),
        "relations": ("lia_relations", "lia_relation_settings"),
        "saved answers": ("lia_saved_answers",),
        "generated files": ("lia_generated_assets",),
        "document spaces": ("lia_knowledge_spaces",),
        "recorded meetings and their reports": ("lia_meetings",),
        "SMS": ("lia_sms",),
        "call history": ("lia_phone_history",),
        "health data": ("lia_health_metrics",),
        "connection requests and what is shared with connected users": ("lia_peers",),
        "changing or deleting a routine or a reminder": ("lia_routines", "lia_reminders"),
        "running a routine now": ("lia_routines",),
        "installing a skill": ("lia_skill_library",),
        "enabling, disabling, deleting or listing skills": ("lia_skills",),
    },
    "sms": {
        "Read, list and search the user's SMS": (
            "get_sms_tool",
            "list_sms_tool",
            "search_sms_tool",
        ),
        "send an SMS": ("send_sms_tool",),
        "answer one": ("reply_sms_tool",),
    },
    "sub_agent": {"Delegate complex tasks": ("delegate_to_sub_agent_tool",)},
    "task": {
        "search, create, update, complete or delete tasks": (
            "get_tasks_tool",
            "create_task_tool",
            "update_task_tool",
            "complete_task_tool",
            "delete_task_tool",
        ),
        "Organize into task lists": (
            "list_task_lists_tool",
            "move_task_tool",
            "rename_task_list_tool",
        ),
        "owe each other (open commitments)": ("get_open_loops_tool",),
    },
    "telephony": {
        "Place a real outbound phone call": ("place_phone_call_tool",),
        "call the user themselves now": ("call_me_tool",),
        "read what past calls with a person gave": ("get_calls_tool",),
    },
    "ticket": {
        "create a ticket": ("create_ticket_tool",),
        "change its priority, dates or category": ("update_ticket_tool",),
        "comment on it": ("comment_ticket_tool",),
        "read one in full": ("get_ticket_tool",),
        "list what is on the board or overdue": ("list_tickets_tool",),
        "its categories": ("list_ticket_categories_tool",),
        "delete one": ("delete_ticket_tool",),
    },
    "weather": {
        "current weather": ("get_current_weather_tool",),
        "multi-day forecasts": ("get_weather_forecast_tool",),
        "hourly predictions": ("get_hourly_forecast_tool",),
        "air quality": ("get_air_quality_tool",),
        "pollen": ("get_pollen_forecast_tool",),
    },
    "web_fetch": {"Read full content of a web page": ("fetch_web_page_tool",)},
    "web_search": {"Comprehensive web search": ("unified_web_search_tool",)},
    "wikipedia": {
        "search articles": ("search_wikipedia_tool",),
        "read summaries or full content": (
            "get_wikipedia_summary_tool",
            "get_wikipedia_article_tool",
        ),
        "find related articles": ("get_wikipedia_related_tool",),
    },
}

#: Where a sentence turns to what it is NOT for: words found after that announce no tool
#: (``telephony`` said « NOT for […] reading past call history » once it could read it).
_NOT_FOR = re.compile(r"\bNOT (?:for|an?|the)\b")

#: What a sentence leaves out on purpose, and who answers instead.
ANSWERED_ELSEWHERE: dict[str, dict[str, str]] = {
    "setting": {
        "lia_email_share": "`email` sends a produced file or an answer: its tools attach both",
        "lia_workboard": "`ticket` says the board",
    },
}


def silences(
    sentences: Mapping[str, str],
    offered: Mapping[str, set[str]],
    said: Mapping[str, Mapping[str, tuple[str, ...]]],
    elsewhere: Mapping[str, Mapping[str, str]],
) -> list[str]:
    """What the sentences leave out, or say no longer.

    Args:
        sentences: Domain → the sentence it shows.
        offered: Domain → the tools (or units) it opens.
        said: Domain → words of the sentence → what they announce.
        elsewhere: Domain → what is left out on purpose → who answers.

    Returns:
        One line per fault, empty when each sentence says its whole domain.
    """
    faults: list[str] = []
    for domain in sorted({*offered, *said, *elsewhere}):
        words = said.get(domain, {})
        declared = {name for names in words.values() for name in names}
        declared.update(elsewhere.get(domain, {}))
        there = offered.get(domain, set())
        sentence = _NOT_FOR.split(sentences.get(domain, ""))[0]
        faults += [
            f"{domain}: the sentence does not say « {phrase} »"
            for phrase in words
            if phrase not in sentence
        ]
        faults += [f"{domain}: nothing says {name}" for name in sorted(there - declared)]
        faults += [f"{domain}: {name} is not there" for name in sorted(declared - there)]
    return faults


def _offered(registry: AgentRegistry) -> dict[str, set[str]]:
    """What each sentence has to say: its domain's tools, one that no reader can reach aside."""
    offered: dict[str, set[str]] = defaultdict(set)
    for manifest in registry.list_tool_manifests():
        domain = domain_of_agent(manifest.agent)
        if domain is None:  # announced by what it is for, never by a domain
            continue
        if not DOMAIN_REGISTRY[domain].is_routable and "react" not in manifest.execution_modes:
            continue
        unit = manifest.binding_unit if manifest.agent == SETTING_AGENT_NAME else None
        offered[domain].add(unit or manifest.name)
    return offered


def test_a_domain_says_every_tool_it_opens(monkeypatch: pytest.MonkeyPatch) -> None:
    enable_every_catalogue_flag(monkeypatch)
    registry = AgentRegistry()
    initialize_catalogue(registry)
    sentences = {name: config.description for name, config in DOMAIN_REGISTRY.items()}

    faults = silences(sentences, _offered(registry), SAID, ANSWERED_ELSEWHERE)

    assert not faults, (
        "a request reaches a tool only if its domain's sentence says it. Re-read the sentence "
        "in registry/domain_taxonomy.py or registry/program_domain_configs.py, give the tool "
        "its words there, then copy them into SAID:\n  " + "\n  ".join(faults)
    )


@pytest.mark.parametrize(
    ("sentence", "tools", "expected"),
    [
        ("Read and send.", {"read", "send"}, []),
        ("Read and send.", {"read", "send", "archive"}, ["mail: nothing says archive"]),
        ("Read.", {"read", "send"}, ["mail: the sentence does not say « send »"]),
        ("Read. NOT for: send.", {"read", "send"}, ["mail: the sentence does not say « send »"]),
        ("Read and send.", {"read"}, ["mail: send is not there"]),
    ],
    ids=["whole", "a tool joined", "words left", "said not to be", "a tool left"],
)
def test_the_guard_names_what_a_sentence_leaves_out(
    sentence: str, tools: set[str], expected: list[str]
) -> None:
    said = {"mail": {"Read": ("read",), "send": ("send",)}}
    assert silences({"mail": sentence}, {"mail": tools}, said, {}) == expected


def test_what_is_answered_elsewhere_must_still_exist() -> None:
    elsewhere = {"mail": {"share": "`file` shares", "gone": "nobody"}}
    assert silences({"mail": ""}, {"mail": {"share"}}, {}, elsewhere) == ["mail: gone is not there"]
