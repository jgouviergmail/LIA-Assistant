"""What each direct-read surface consults, declared once for every reader.

``record_treatment`` fires from exactly one place — the tool gate — so a
capability that is not a tool records nothing. Three surfaces read the person's
sources through direct calls (the briefing, the relationship debrief, the
heartbeat sweep), and each was given the same three pieces BY HAND: a prefix, a
section-to-domain table, and a recording loop.

Three copies of one shape is how they drifted, and the drift was measured
2026-09-07, on this codebase, after the fix that created them:

- the register kept a THIRD copy of all thirty-one names, hand-transcribed into
  ``TREATMENT_DOMAIN_OVERRIDES``;
- two tables written to bridge that gap — ``HEARTBEAT_DOMAIN_OVERRIDES`` and
  ``DEBRIEF_DOMAIN_OVERRIDES`` — were exported and read by NOBODY;
- the boot guard walked ``get_all_tools()`` only, so not one of the thirty-one
  was checked where every other completeness rule is checked;
- one surface guarded its capabilities against orphans, the other two did not;
- one wrapped its recording, the other two did not;
- and the authorship each row carries was a free string typed at three call
  sites, checked by a guard that only ever read two other doors.

So the vocabulary is declared HERE, once, and everyone reads it: each surface
for its own names, the register for its domain table, one recorder for the
writing, and one guard for all of them. A fourth surface adds an entry and
inherits the whole net.

**This module imports nothing outside its own package**, and that is the same
rule :mod:`src.domains.shared.consultation_sink` follows: the register lives in
``domains/agents/effects``, ``agents`` already imports ``relations``
(ADR-269), and the coupling ratchet counts LOCAL imports too — so a feature
domain reaching either way would close a cycle that hiding the import inside a
function would only make harder to see. ``source`` is therefore a plain string
here and the guard, which may import both sides, is what refuses a value
:class:`~src.domains.agents.effects.models.EffectSource` cannot emit.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

import structlog

from src.domains.shared.consultation_sink import record_consultation
from src.domains.shared.discussion_catalogue import SOURCE_REGISTRY
from src.domains.shared.phone_domains import PHONE_DOMAINS

logger = structlog.get_logger(__name__)


class SourceNotOpened(Exception):
    """A reader's own gate closed once its read was planned: nothing was opened.

    A surface that plans its reads ahead (the heartbeat's gather, the radio's desk) files
    what it PLANNED, and a capability the operator switched off is asked by the reader
    itself, at call time (ADR-280). A reader that finds it closed raises this: its surface
    files no consultation for it — a switched-off capability is not a read (ADR-263) — and
    no failure either, which is what any other exception of a reader means.
    """


@dataclass(frozen=True, slots=True)
class ConsultationSurface:
    """One surface that opens the person's sources without going through a tool.

    Attributes:
        key: How the surface names itself out of turn — the same key
            ``user_data_readers.CONSULTATION_RECORDERS`` uses, so the registry
            of readers and the registry of vocabularies cannot name two
            different sets.
        prefix: What every capability of this surface starts with, so the
            register tells them apart from tool names without matching each.
        source: The authorship every row of this surface carries. Declared once
            rather than typed at each call site: it is a property of the
            surface (nobody schedules a briefing; nobody asks for a sweep), not
            a decision the recording loop gets to make.
        domains: Each section, and the taxonomy noun the register headlines it
            with.
    """

    key: str
    prefix: str
    source: str
    domains: Mapping[str, str]

    def __post_init__(self) -> None:
        """Freeze the table for real.

        ``frozen=True`` protects the ATTRIBUTE, never what it points at: a
        plain dict here stays writable, and this one is a module-level global
        the register reads. One stray write and the register's table says
        something the surface never declared — the exact silence this module
        exists to end.
        """
        object.__setattr__(self, "domains", MappingProxyType(dict(self.domains)))

    def capability(self, section: str) -> str:
        """The register name of one section.

        Args:
            section: Section key, as this surface names it.

        Returns:
            The bounded capability name, e.g. ``briefing:mails``.
        """
        return f"{self.prefix}{section}"

    def capabilities(self) -> dict[str, str]:
        """This surface's capability-to-domain table.

        Returns:
            ``{"briefing:mails": "email", ...}``.
        """
        return {self.capability(section): domain for section, domain in self.domains.items()}


#: Every surface that reads through direct calls, and the vocabulary it uses.
#: Keys match ``user_data_readers.CONSULTATION_RECORDERS`` exactly; the guard
#: refuses a surface declared in one and absent from the other.
CONSULTATION_SURFACES: Final[Mapping[str, ConsultationSurface]] = {
    # An explanation also searches the public web around its article (owner, 2026-12-01):
    # the person's own Brave key, else the instance's search — filed as the capability used.
    # A fact-check then reads the closest pages through the public fetcher (2026-12-03): the
    # web-fetch capability, as the assistant's own tool and a watched page are filed.
    "news_manual": ConsultationSurface(
        key="news_manual",
        prefix="news_manual:",
        source="user",
        domains={
            "article": "news_article",
            "brave": "brave",
            "searxng": "web_search",
            "page": "web_fetch",
        },
    ),
    "news_scheduled": ConsultationSurface(
        key="news_scheduled",
        prefix="news_scheduled:",
        source="scheduled",
        domains={"article": "news_article"},
    ),
    "training": ConsultationSurface(
        key="training",
        prefix="training:",
        source="user",
        domains={"ticket": "ticket", "brave": "brave", "searxng": "web_search"},
    ),
    "focus_coach": ConsultationSurface(
        key="focus_coach", prefix="focus:", source="user", domains={"ticket": "ticket"}
    ),
    "writing_assist": ConsultationSurface(
        key="writing_assist",
        prefix="writing:",
        source="user",
        domains={
            "document": "document",
            "knowledge": "document",
            "brave": "brave",
            "searxng": "web_search",
            "perplexity": "perplexity",
            "wikipedia": "wikipedia",
        },
    ),
    "proactive_discussions": ConsultationSurface(
        key="proactive_discussions",
        prefix="discussion:",
        source="proactive",
        domains={key.value: definition.domain for key, definition in SOURCE_REGISTRY.items()},
    ),
    # A rebuild the person asked for reads the same sources at THEIR request, so its
    # rows carry their authorship, like its spend (ADR-359 amendment 2026-10-21).
    "proactive_discussion_rebuild": ConsultationSurface(
        key="proactive_discussion_rebuild",
        prefix="discussion_rebuild:",
        source="user",
        domains={key.value: definition.domain for key, definition in SOURCE_REGISTRY.items()},
    ),
    # The briefing answers a REQUEST: nothing schedules it — verified on the
    # call graph 2026-09-07, it is reached only from ``GET /briefing/*`` and
    # from chat suggestions. Filing it as an initiative would credit LIA with
    # page loads it never chose to make.
    #
    # Each section reads as the domain of the source it opened — owner
    # arbitration 2026-09-07, on a real screen: « Météo » for the weather card
    # is what the reader expects, because the detail line already says
    # ``briefing:weather`` and the two together say « the briefing opened your
    # weather ». ``for_you`` gathers open loops and automation runs, which is
    # what ``automation`` names.
    "briefing": ConsultationSurface(
        key="briefing",
        prefix="briefing:",
        source="user",
        domains={
            "weather": "weather",
            "agenda": "event",
            "mails": "email",
            "birthdays": "contact",
            "reminders": "reminder",
            "health": "health",
            "sms": "sms",
            "for_you": "automation",
            "tasks": "task",
            "documents": "document",
            # The person's own board, read the way the heartbeat reads it.
            "workboard": "ticket",
            # Tonight on the person's screens (Media, lot I): the guide's picks, the cinema's
            # best rated and the airings of their kept films.
            "media": "broadcast",
            "news": "news_article",
            # The week in the private workspaces: counts, time, titles (2026-11-18).
            "focus": "focus",
            "theatre": "theatre",
        },
    ),
    # The feed (ADR-422): an update the person's page asked for reads each offered source
    # once; the display that follows re-draws what the update consulted and files nothing.
    # The weather is absent: its doors (the weather page's) file their own reading.
    "feed": ConsultationSurface(
        key="feed",
        prefix="feed:",
        source="user",
        domains={
            "email": "email",
            "event": "event",
            "task": "task",
            "sms": "sms",
            "reminder": "reminder",
            "birthday": "contact",
            "tv": "broadcast",
            "cinema": "film",
            "stream": "film",
            "news": "news_article",
            "meeting": "document",
            "workboard": "ticket",
            "health": "health",
            "initiative": "automation",
            "discussion": "automation",
            "interest": "interest",
            "routine": "automation",
            "peer_message": "peer",
            "peer_share": "peer",
        },
    ),
    # The reader opened the card; the debrief answers that view — the same
    # authorship as the briefing, and the reason both stay in the two main
    # lists rather than moving to a tab their owner never opens.
    #
    # ``open_loops`` and ``peer_messages`` both read as ``peer``, which is what
    # ``get_open_loops_tool`` already resolves to: one vocabulary, not two.
    "relation_debrief": ConsultationSurface(
        key="relation_debrief",
        prefix="relation:",
        source="user",
        domains={
            "contact": "contact",
            "emails": "email",
            "events": "event",
            "calls": "telephony",
            "memories": "context",
            "open_loops": "peer",
            "peer_messages": "peer",
            "sms": "sms",
        },
    ),
    # A documentary space is a STANDING INSTRUCTION: « keep this Drive folder
    # indexed », « follow this Gmail label » (ADR-262). Every read of it
    # happens because of that instruction — whether the person just clicked
    # « add this folder » or a Google push triggered a reindex at four in the
    # morning — which is exactly what ``scheduled`` names in this codebase:
    # the person's own deferred instruction, never LIA's own idea.
    "space": ConsultationSurface(
        key="space",
        prefix="space:",
        source="scheduled",
        domains={
            "drive": "document",
            "mail": "email",
        },
    ),
    # A condition routine is the person's own standing instruction too:
    # « tell me when Marie replies ». The system checks it on its own cadence
    # (every ten minutes by default), day and night (ADR-322), and each check
    # that OPENS a source is one row — nobody asked at that minute, but nobody
    # else decided either.
    # Checked twice a day before ADR-322, those reads were filed nowhere.
    # The weather alerts (2026-11-20): the sweep reads the places' weather of a
    # person who set it up (their instruction, deferred), the preview at their
    # request. One section each: the places' weather.
    "weather_alerts": ConsultationSurface(
        key="weather_alerts",
        prefix="weather_alerts:",
        source="scheduled",
        domains={"weather": "weather"},
    ),
    "weather_alert_preview": ConsultationSurface(
        key="weather_alert_preview",
        prefix="weather_alert_preview:",
        source="user",
        domains={"weather": "weather"},
    ),
    # The airing alerts (Media, lot I): the sweep reads the TV guide for the films a person
    # keeps, who turned the alert on (their instruction, deferred) - the read the home card
    # files on request as ``briefing:media``.
    "media_airing_alerts": ConsultationSurface(
        key="media_airing_alerts",
        prefix="media_airing_alerts:",
        source="scheduled",
        domains={"guide": "broadcast"},
    ),
    # The Media section's AI (lot H): a click has a model write about what the click read of
    # the public catalogues, as the News AI's model writes about an article — tonight's picks
    # (the evening the home card files as ``briefing:media``), a broadcast in the guide, a
    # film or a series on TMDB, the guide's channels or the catalogue's genres words are read
    # against. Filed when a model was asked, beside the click's decision; a kept answer asked
    # none and files nothing. Declared a non-reader until 2026-12-03, on WHOSE data it read.
    "media_ai": ConsultationSurface(
        key="media_ai",
        prefix="media_ai:",
        source="user",
        domains={
            "tonight": "broadcast",
            "guide": "broadcast",
            "film": "film",
            "series": "series",
            # « Why watch it » searches the specialised sites (2026-12-05): the person's own
            # Brave key, else the instance's search, then the closest pages read.
            "brave": "brave",
            "searxng": "web_search",
            "page": "web_fetch",
        },
    ),
    # The inbox analysis (2026-11-24): a read of the mailbox that opened new mail, for a
    # person who turned the analysis on (their instruction, deferred), and what a brief read
    # around a mail: the address book, the calendar's days, the tasks, the reminders, and the
    # sender's relationship overview section by section, named as ``relation_debrief`` names
    # them (``mail_analysis.context``).
    "mail_analysis": ConsultationSurface(
        key="mail_analysis",
        prefix="mail_analysis:",
        source="scheduled",
        domains={
            "mail": "email",
            "address_book": "contact",
            "calendar": "event",
            "tasks": "task",
            "reminders": "reminder",
            "open_loops": "peer",
            "calls": "telephony",
            "peer_messages": "peer",
            "memories": "context",
            "contact": "contact",
            "events": "event",
        },
    ),
    "routine_condition": ConsultationSurface(
        key="routine_condition",
        prefix="routine_condition:",
        source="scheduled",
        domains={
            "tasks": "task",
            "weather": "weather",
            "mails": "email",
            "documents": "document",
            "agenda": "event",
            # A public page a person watches, read as the web-fetch tool reads one (ADR-387).
            "page": "web_fetch",
            # LIA's own records of the person, and their contact book (ADR-322
            # amendment 2026-12-04).
            "news": "news_article",
            "sms": "sms",
            "health": "health",
            "workboard": "ticket",
            "birthdays": "contact",
        },
    ),
    # The push-driven wake reads the METADATA of new mail and calendar changes
    # to decide whether waking the person is worth it (ADR-261). Nobody asked;
    # it runs on a scheduler, on their mailbox, and — unlike a sweep that then
    # writes to them — it usually decides NOT to, so there is nothing else
    # they could ever consult about it.
    #
    # ONE row per wake and per source probed, never one per message: the
    # register records the capability, never the mail (owner arbitration,
    # 2026-09-07, « fais au plus simple »).
    "wake": ConsultationSurface(
        key="wake",
        prefix="wake:",
        source="proactive",
        domains={
            "emails": "email",
            "calendar": "event",
        },
    ),
    # Nobody asked, and nobody was watching: the sweep reads the calendars on
    # LIA's own schedule, to find a meeting that ended, an invitation still
    # unanswered, a first day back. Every kind shares ONE read per pass
    # (``moments/detection.py``), so the section names that read, filed once:
    # three rows for one read would be a count that lies (2026-12-12).
    "moment": ConsultationSurface(
        key="moment",
        prefix="moment:",
        source="proactive",
        domains={
            "calendar": "event",
        },
    ),
    # A meeting the person RECORDED is matched to their calendar — the event
    # that overlaps the recording, its title and attendees — to hint the
    # minutes. Filed as « not a read » until 2026-09-22 (ADR-304 found it by
    # making the calendar door count as a client import): the geocoding half
    # was the only one anybody had looked at.
    "meeting": ConsultationSurface(
        key="meeting",
        prefix="meeting:",
        source="user",
        domains={
            "calendar": "event",
        },
    ),
    # A phone call the person asked for opens their CALENDAR before dialling
    # — the free/busy projection the voice agent may share — from the draft
    # executor, through a client, never through a tool: the gate never saw it,
    # and ``direct_client_callers`` had filed the module as « not a read »
    # (found 2026-09-16, the fifth surface found by someone noticing). An
    # owner call (lot 4) reads more sections; each is declared here as it is
    # added.
    "phone_call": ConsultationSurface(
        key="phone_call",
        prefix="phone_call:",
        source="user",
        domains={
            "availability": "event",
            # The owner mandate (lot 4) carries what the chat would know, each
            # section read through the reader the chat already uses.
            "memories": "context",
            "agenda": "event",
            "reminders": "reminder",
            "open_loops": "peer",
            "focus": "focus",
            "theatre": "theatre",
            "recent_exchanges": "automation",
            # A live lookup during the call (lot 7) files under the section of
            # what it read; the tasks list is the one the context block does
            # not carry.
            "tasks": "task",
            # Lot 8: every read-only tool of a phone domain may be looked up
            # live, and files under the section NAMED AFTER its domain — one
            # entry per domain the phone offers, from the shared vocabulary
            # both halves read.
            **{domain: domain for domain in PHONE_DOMAINS},
        },
    ),
    # A DIRECT live session (ADR-300 wave 4): the phone's own line in the
    # browser. The voice model reads the phone's context block at the start
    # and looks things up through the phone's derived read-only tools during
    # the session — the same sections, the same domains, filed under this
    # surface and the session's run id rather than a call's.
    "live_session": ConsultationSurface(
        key="live_session",
        prefix="live_session:",
        source="user",
        domains={
            "memories": "context",
            "agenda": "event",
            "reminders": "reminder",
            "open_loops": "peer",
            "focus": "focus",
            "theatre": "theatre",
            "recent_exchanges": "automation",
            "tasks": "task",
            **{domain: domain for domain in PHONE_DOMAINS},
        },
    ),
    # The personal radio (ADR-324): the listener STARTED the session, so every
    # read serves their request — the briefing's authorship. The sections the
    # Today Briefing carries reuse ITS cache and readers: only a live fetch is a
    # consultation. One row per source a gathering opened (including the radio's
    # own readers and the listener's taste), filed under the session's run.
    "radio": ConsultationSurface(
        key="radio",
        prefix="radio:",
        source="user",
        domains={
            "sms": "sms",
            "news": "web_search",
            "tickets": "ticket",
            "meetings": "document",
            # LIA's own past notifications: « I checked what I had told you ».
            "notifications": "automation",
            "relations": "contact",
            "spaces": "document",
            "bookmarks": "context",
            "conversation": "context",
            "interests": "interest",
            "memories": "context",
            # The listener's interests searched with their OWN key, their stories filed
            # as the station's material (ADR-324 decision 40).
            "brave": "brave",
            "perplexity": "perplexity",
            # The journal's « done » and « ahead » parts (decision 41): live reads of the
            # calendar, the tasks, the sent mail, the reminders that rang and LIA's own
            # register, plus the day's own sources when their shared cache is cold.
            "agenda": "event",
            "tasks": "task",
            "mails": "email",
            # The sent mail has a switch of its own, so a name of its own: left
            # undeclared, its read recorded nothing (found 2026-12-15, no row since).
            "sent_mails": "email",
            "reminders": "reminder",
            "actions": "automation",
            "weather": "weather",
            "birthdays": "contact",
            "health": "health",
            "commitments": "automation",
            # Counts, time and titles only (owner rule 2026-11-18).
            "focus": "focus",
            "theatre": "theatre",
            # Tonight on the listener's screens — the briefing's Media card, filed as it
            # files it — and their own News, as a count (never ``news``: the newsroom's).
            "media": "broadcast",
            "news_feed": "news_article",
        },
    ),
    # What LIA does from the Tools (ADR-372): a click asked it to read the thing open,
    # so the read is at the person's request, and filed as theirs. What was already held
    # opened nothing and files nothing; the hand-made reads of the Tools file nothing at all.
    "tool_assist": ConsultationSurface(
        key="tool_assist",
        prefix="tool_assist:",
        source="user",
        domains={
            "mail": "email",
            "files": "file",
            "contacts": "contact",
            "brave": "brave",
            "perplexity": "perplexity",
            # The instance's web search, for a person with no search key (lot 18).
            "searxng": "web_search",
            "wikipedia": "wikipedia",
            # « Suggest a reply » reads the SMS answered and its thread (spec 2026-11-18, § 5.9).
            "sms": "sms",
        },
    ),
    # Geocoding the address the person is setting: their own action, their own
    # data, and a paid Maps call on the deployment's key.
    "profile": ConsultationSurface(
        key="profile",
        prefix="profile:",
        source="user",
        domains={"geocoding": "place"},
    ),
    # The person typing a recipient in « Send by e-mail »: their own action,
    # and the address book of their contacts connector read to suggest from
    # (ADR-321 amendment). Filed on a live read only — a cached book opened
    # nothing.
    "sms_identity": ConsultationSurface(
        key="sms_identity", prefix="sms_identity:", source="user", domains={"contacts": "contact"}
    ),
    "email_share": ConsultationSurface(
        key="email_share",
        prefix="email_share:",
        source="user",
        domains={"contacts": "contact"},
    ),
    # An interest sweep does NOT only write text: it queries Brave, Perplexity
    # and Wikipedia through their clients directly, bypassing the tool layer
    # entirely. The same Brave search is therefore recorded when a person asks
    # for it in a conversation — the tool gate sees it — and invisible when LIA
    # runs it alone (owner correction, 2026-09-07). This surface was first
    # declared NOT_A_READER on the argument that it "explores public content";
    # that argument was about WHOSE data, and the register answers a different
    # question: which capability did LIA use.
    "interest": ConsultationSurface(
        key="interest",
        prefix="interest:",
        source="proactive",
        domains={
            "brave": "brave",
            "perplexity": "perplexity",
            # The instance's web search, for a person with no Brave key (lot 18).
            "searxng": "web_search",
            # The in-meeting guard reads the calendar before the sweep speaks
            # (A11, 2026-09-11) — a live read, filed like the heartbeat's.
            "calendar": "event",
            # The writer opens from the conversation's last exchanges (ADR-407):
            # filed like the owner call's, by the door every opening notification
            # shares (``shared/conversation_opening.read_opening_exchanges``).
            "recent_exchanges": "automation",
            # Filed before ADR-407, by sources it removed: kept to name those rows.
            "wikipedia": "wikipedia",
            "llm_reflection": "interest",
        },
    ),
    # Nobody asked. The sweep runs on its own schedule, which is exactly why it
    # belongs in the initiative reading — and why its absence mattered most:
    # 824 runs over thirty days without a single row (measured 2026-09-07). A
    # conversation can be re-read; a sweep that opened someone's mail at four
    # in the morning leaves them nothing to consult.
    #
    # The three anti-redundancy windows read LIA's OWN past notifications
    # rather than the person's data, and read as ``automation`` for that
    # reason — still recorded, because « I checked what I had already sent » is
    # part of what the sweep did.
    "heartbeat": ConsultationSurface(
        key="heartbeat",
        prefix="heartbeat:",
        source="proactive",
        domains={
            "calendar": "event",
            "tasks": "task",
            "emails": "email",
            "weather": "weather",
            "interests": "interest",
            "activity": "automation",
            "recent_heartbeats": "automation",
            "recent_interests": "automation",
            "recent_other": "automation",
            "health_signals": "health",
            "sms": "sms",
            "birthdays": "contact",
            "open_loops": "peer",
            "workboard": "ticket",
            # Counts, time and Focus titles only (owner rule 2026-11-18).
            "focus": "focus",
            "theatre": "theatre",
            "habits": "automation",
            # Tonight's picks of the Media section and what is unread and new in the
            # person's News (2026-12-15), filed as the home card and the radio file them.
            "media": "broadcast",
            "news": "news_article",
            # Second pass — a dynamic query rather than the static one the
            # historical implementation anchored on (ADR-135).
            "journals": "journal",
            # Departure advice reads the person's HOME LOCATION and calls the
            # Routes API with it. Consuming calendar events the first pass
            # already fetched made it look like a computation rather than a
            # read, and it was missed when the other fifteen were declared
            # (found by a cold review, 2026-09-07) — the sixteenth source, and
            # the only one that leaves the deployment to a paid provider.
            "departure": "route",
            "memories": "context",
            # A notification that is not urgent opens from the conversation it lands
            # in (owner decision 2026-12-08): its last exchanges, read once the message
            # is about to be written and filed by the door the interest notification
            # shares (``shared/conversation_opening.read_opening_exchanges``).
            "recent_exchanges": "automation",
        },
    ),
}


#: Capabilities a node reaches DIRECTLY during a turn, through a client rather
#: than a tool — so the gate never sees them, and the same read is registered
#: when the person asks for it and silent when a node decides it.
#:
#: These are NOT surfaces: a surface fixes its authorship (nobody schedules a
#: briefing, nobody asks for a sweep), whereas a turn's authorship is whatever
#: set that turn in motion — the person, one of their routines, a sub-agent.
#: ``record_treatment`` resolves it from the runtime context, so all that is
#: needed here is the name and the noun it reads as.
IN_TURN_CAPABILITIES: Final[dict[str, str]] = {
    # The planner reads the NAMES of the person's lights and rooms so its plan
    # can cite them exactly. The Hue WRITES go through gated tools and were
    # never at risk; only this discovery read escaped.
    "planner:hue": "hue",
    # A Brave search a node decided to run, never asked for as a tool.
    "enrichment:brave": "brave",
    # The same enrichment through the instance's SearXNG, for a person with no
    # Brave key (lot 18, ``connectors/instance_search``).
    "enrichment:searxng": "web_search",
    # The person's own mail, fetched to resolve a reference in their message.
    "enrichment:email": "email",
    # Their SENT mail, read to learn how they write before LIA writes for them
    # (ADR-383, ``agents/emails/writing_style``).
    "writing_style:email": "email",
}


def capability_domains() -> dict[str, str]:
    """Every direct-read capability, and the domain it reads as.

    This is what the register merges into its own table. Transcribing it by
    hand is what produced two dead tables and thirty-one duplicated entries.

    Returns:
        ``{"briefing:mails": "email", "heartbeat:emails": "email", ...}``.
    """
    merged: dict[str, str] = dict(IN_TURN_CAPABILITIES)
    for surface in CONSULTATION_SURFACES.values():
        merged.update(surface.capabilities())
    return merged


def surface_of(capability: str) -> ConsultationSurface | None:
    """Which surface a capability belongs to, if any.

    Args:
        capability: A capability name, possibly a tool's.

    Returns:
        The surface, or None when no declared prefix matches.
    """
    for surface in CONSULTATION_SURFACES.values():
        if capability.startswith(surface.prefix):
            return surface
    return None


def record_surface_consultations(
    *,
    surface: str,
    user_id: object,
    opened: Iterable[str],
    failed: Iterable[str] = (),
    duration_ms: int,
    run_id: str | None = None,
) -> None:
    """Record what one direct-read surface actually opened.

    The single implementation of a loop that existed three times, with three
    different spellings of its error handling. Best-effort IN FULL: this runs
    after the work is already done, and a register that can take the home page
    or the heartbeat down is worse than the gap it closes.

    Three rules the loop inherits, and each of them is a decision:

    - **what was not opened records nothing.** A cached section (Redis
      answered, the mailbox was never opened), a section the person silenced,
      and a scope that deliberately excluded a source are all « not opened » —
      the caller decides, and passes only what it read.
    - **unreadable is not empty.** A source that could not be read reads as
      ``failed``, never as a silent success. « Nothing to report » is not
      « I could not look ».
    - **an unknown section records nothing**, because a consultation with no
      readable domain would headline as « Unknown », which ADR-263 refuses.
      The guard keeps that branch unreachable.

    Args:
        surface: Which surface read — a key of :data:`CONSULTATION_SURFACES`.
        user_id: Whose data was read.
        opened: Section keys that were actually read.
        failed: Section keys among them that could not be read; the rest
            answered.
        duration_ms: Wall-clock duration of the read. Sources gathered
            concurrently carry the same figure on each row rather than an
            invented per-source split.
        run_id: The run, or None to take the collector's own — a fetcher deep
            in an aggregation has no other use for an identifier.
    """
    # Batch-level, deliberately. The sink is ALREADY per-row best-effort
    # (``record_out_of_turn_consultation`` swallows its own write), so the only
    # failures that reach here are ones that make continuing meaningless: an
    # unknown surface, or an ``opened`` iterable that raises mid-iteration.
    try:
        declared = CONSULTATION_SURFACES.get(surface)
        if declared is None:
            logger.debug("consultation_surface_unknown", surface=surface)
            return
        refused = set(failed)
        for section in opened:
            if section not in declared.domains:
                continue
            record_consultation(
                user_id=user_id,
                run_id=run_id,
                capability=declared.capability(section),
                source=declared.source,
                succeeded=section not in refused,
                duration_ms=duration_ms,
            )
    except Exception as exc:  # noqa: BLE001 - observing never breaks the observed
        logger.debug(
            "consultation_not_recorded",
            surface=surface,
            error_type=type(exc).__name__,
        )


__all__ = [
    "CONSULTATION_SURFACES",
    "IN_TURN_CAPABILITIES",
    "ConsultationSurface",
    "SourceNotOpened",
    "capability_domains",
    "record_surface_consultations",
    "surface_of",
]
