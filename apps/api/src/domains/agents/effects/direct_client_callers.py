"""Which modules reach an external service WITHOUT going through a tool.

The consultation register is filled by one place — the tool gate. A module that
imports a client from ``domains/connectors/clients`` and calls it directly
bypasses that gate entirely, so the capability it used is recorded nowhere.

The consequence is not abstract, and it is not a corner case: **the same Brave
search is recorded when a person asks for it in a conversation and silent when
LIA runs it alone** (owner correction, 2026-09-07, on the interest sweep).

Finding those one at a time is what this whole programme keeps failing at. The
briefing, the relationship debrief, the heartbeat sweep and the interest sweep
were each discovered by someone noticing an absence — four times, the same
family. So the family is enumerated instead: every module outside the tool
layer that imports a client declares which of three things it is.

- :data:`CLIENT_CALL_RECORDERS` — it reads, and it records; the value names the
  surface that does.
- :data:`NOT_A_CAPABILITY_READ` — it touches a client without reading anyone's
  data (a registry object, a teardown, a subscription renewal), with the
  reason written out.
- :data:`AWAITING_RECORDING` — it DOES read and does NOT record yet. This is a
  declared debt, not an exemption: the register is knowingly incomplete here,
  and the guard counts it rather than letting it hide. Emptying this table is
  the point.

``AWAITING_RECORDING`` is deliberately uncomfortable. A silent gap reads as
« nobody thought about it »; a named one reads as « we know, and it is
measured » — which is the only honest state between finding a defect and
fixing it.
"""

from __future__ import annotations

from typing import Final

#: Reads, and records. The value is the surface key of
#: :data:`CONSULTATION_SURFACES`, or ``"in-turn"`` for an explicitly recorded
#: capability within a turn. Tool-layer implementations meet the gate directly.
CLIENT_CALL_RECORDERS: Final[dict[str, str]] = {
    "domains/training/research.py": "training",
    # The feed's update reads the coming hours of the person's calendars (ADR-422): filed by the
    # update, under the feed's surface (``feed.service._record``), once per update.
    "domains/feed/sources/calendar.py": "feed",
    # The public search an explanation of a News article reads (owner, 2026-12-01).
    "domains/news/ai/web_context.py": "news_manual",
    # « Why watch it » researches the specialised sites (owner, 2026-12-05): the search and the
    # pages read are filed by the click, under its run (``media/ai/door.MediaAIClick.note``).
    "domains/media/ai/why_research.py": "media_ai",
    # In a TURN, through ``record_treatment``: the authorship is whatever set
    # the turn in motion, so these declare a capability rather than a surface
    # (``IN_TURN_CAPABILITIES``).
    "domains/agents/services/knowledge_enrichment_service.py": "in-turn",
    "domains/agents/services/planner/hue_discovery.py": "in-turn",
    # The sent folder, read to learn how the person writes at their request (ADR-383): in
    # the assistant's turn as ``writing_style:email``; at their click in the settings,
    # filed by the assists' door that runs it (``tool_assists/style_learning``).
    "domains/agents/emails/writing_style.py": "in-turn",
    "domains/briefing/fetchers.py": "briefing",
    # The mail a routine awaits (ADR-322): the mailbox opened by the card's own door, the
    # read filed by the check that asked for it (``condition_evaluators``).
    "domains/briefing/awaited_mail.py": "routine_condition",
    # The weather alerts (2026-11-20): a place's weather, read through the client
    # their runner opened and recorded by it — under ``weather_alerts`` for the
    # sweep, ``weather_alert_preview`` for a preview the person asked for.
    "domains/weather_alerts/place_weather.py": "weather_alerts",
    "domains/weather_alerts/evaluation.py": "weather_alerts",
    "infrastructure/scheduler/weather_alerts_runs.py": "weather_alerts",
    # The inbox analysis (2026-11-24): the mailbox read through the door (ADR-304) by
    # ``sync``, its ids, new headers and reply states by ``inbox``, each mail due read whole by
    # ``executor``, a mail's first document by ``attachment``, what a brief reads around it —
    # the address book, the calendar's days, the tasks (``context``), the sender's overview
    # (``sender``), the conversation (``thread``) — all inside the run the runner opened and
    # recorded under ``mail_analysis``.
    "domains/mail_analysis/attachment.py": "mail_analysis",
    "domains/mail_analysis/context.py": "mail_analysis",
    "domains/mail_analysis/executor.py": "mail_analysis",
    "domains/mail_analysis/inbox.py": "mail_analysis",
    "domains/mail_analysis/sender.py": "mail_analysis",
    "domains/mail_analysis/sync.py": "mail_analysis",
    "domains/mail_analysis/thread.py": "mail_analysis",
    # What a click on a tool asked LIA to read (ADR-372): through the Tools' own door,
    # filed by the assists' door, which the hand-made reads of the Tools never are.
    "domains/tool_assists/actions.py": "tool_assist",
    "domains/tool_assists/contact_card.py": "tool_assist",
    "domains/tool_assists/files.py": "tool_assist",
    "domains/tool_assists/mail.py": "tool_assist",
    "domains/tool_assists/mail_triage.py": "tool_assist",
    "domains/tool_assists/selection_research.py": "tool_assist",
    # The push-driven drain of the Drive changes feed (ADR-304 moved it out
    # of ``drive_ingest``), under ``space_read``.
    "domains/rag_spaces/drive_provider.py": "space",
    "domains/rag_spaces/drive_push.py": "space",
    "domains/rag_spaces/drive_sync.py": "space",
    "domains/rag_spaces/mail_source_service.py": "space",
    # A label source's history and threads: the full sync and the push-driven
    # pass each file ONE read under ``space_read`` (the push one since 2026-11-15,
    # when the shared history reader brought the module into this count).
    "domains/rag_spaces/mail_sync.py": "space",
    "domains/users/geocoding.py": "profile",
    # The recipient suggestions open the contacts connector through the
    # door (ADR-304) and file a LIVE read of the book; a cache hit opens
    # nothing and files nothing (ADR-321 amendment).
    "domains/email_share/recipients.py": "email_share",
    # SMS identity records actual live contact reads; cache hits record none.
    "domains/sms/identity_directory.py": "sms_identity",
    # Reads the person's CALENDAR (free/busy) before a call is dialled;
    # recorded by the dial path in ``telephony/service.py``. It was filed as
    # « not a read » until 2026-09-16 on the strength of a wrong reading of
    # what the module opens.
    "domains/telephony/availability.py": "phone_call",
    "infrastructure/scheduler/heartbeat_wake_sweep.py": "wake",
    # The wake's Gmail preview, read under the sweep's ``_wake_read``.
    "domains/heartbeat/wake_context.py": "wake",
    "domains/heartbeat/context_aggregator.py": "heartbeat",
    # The pass's calendar read, filed by the aggregator and, when the person is
    # writing, by the departure question (``departure_due``), on the heartbeat surface.
    "domains/heartbeat/calendar_context.py": "heartbeat",
    # The tick's Gmail history delta, read inside the mail section the
    # aggregator files on the heartbeat surface.
    "domains/heartbeat/gmail_delta.py": "heartbeat",
    # The Routes call of the departure advice, filed by the aggregator's
    # second pass under the ``departure`` section of the heartbeat surface.
    "domains/heartbeat/departure.py": "heartbeat",
    # The pending tasks of every list of the account (owner rule, 2026-11-10).
    "domains/heartbeat/tasks_context.py": "heartbeat",
    # Through the door (ADR-304): the calendar verdict of a tick — a cache hit
    # records nothing, a live read is filed on the heartbeat surface.
    "domains/moments/busy_gate.py": "heartbeat",
    # The one calendar read of a moment pass, shared by every kind, and the
    # re-read of a moment's event: filed by the moment sweep, per kind.
    "domains/moments/detection.py": "moment",
    # Reads the person's own answer of an event the pass already read.
    "domains/moments/detectors/invitation_pending.py": "moment",
    # Every section an owner call opens is filed on the phone_call surface.
    "domains/telephony/self_call_context.py": "phone_call",
    # The calendar event a recording overlaps, filed on the meeting surface.
    "domains/meetings/enrichment.py": "meeting",
    # The 360° calendar section, filed by the assembly that asked for it.
    "domains/relations/providers/events.py": "relation_debrief",
    # The same section searched by name for a person with no address, filed alike.
    "domains/relations/overview/fallback.py": "relation_debrief",
    "domains/interests/services/content_sources/brave_source.py": "interest",
    "domains/interests/services/content_sources/perplexity_source.py": "interest",
    # The listener's interests searched with their own key when a radio session
    # starts, each search filed on the radio surface (ADR-324 decision 40).
    "domains/radio/interest_search.py": "radio",
    # The journal's done/ahead reads, recorded once per source by ListenerDay.
    "domains/radio/readers/agenda.py": "radio",
    "domains/radio/readers/sent_mail.py": "radio",
    "domains/radio/readers/tasks.py": "radio",
}

#: Touches a client without reading anyone's data. Each entry is an argument,
#: never a convenience: it must say what the module does with the client.
#: The Media section's AI (lot H) names TMDB's error type and nothing else of its client.
_MEDIA_AI_TMDB_ERROR_ONLY: Final = (
    "Imports only TMDB's error type, to refuse a click of the Media section's AI in the page's "
    "own words when TMDB did not answer; it opens no client and reads nothing (the reads are "
    "the cinema service's, of a public catalogue)."
)

NOT_A_CAPABILITY_READ: Final[dict[str, str]] = {
    "domains/voice_sessions/vendor_timing.py": (
        "Imports the route labeller only, to name a voice vendor request it times; "
        "it reads nobody's data and calls no client of its own."
    ),
    "domains/media/stream_admission.py": "Imports the transport admission protocol only; public background capacity, no capability read.",
    "domains/media/stream_build.py": "Builds the bounded public catalogue through the caller-owned admitted client; no personal connector data.",
    "domains/media/stream_catalogue.py": (
        "Reads one platform's public TMDB listing through the job owner's admitted client; "
        "the page that asks for it is hand-operated, and the assistant's tools keep the "
        "bounded selection, so no capability read starts here."
    ),
    "domains/media/stream_discovery.py": "Public discovery cohorts, admitted by the Stream job owner; assistant use is recorded at its tools.",
    "domains/media/stream_regions.py": "Reads the public provider coverage reference through the owned job client.",
    "domains/media/api_access.py": "Imports the typed provider error only; detached public metadata through the Media source door.",
    "domains/media/stream_router.py": "Imports typed source errors only; serves public Media facts, no personal provider data.",
    "domains/media/stream_references.py": "Reads small public regional provider metadata references; no private connector data or availability inference.",
    "domains/media/stream_runner.py": "Owns public TMDB background transports; no private connector access, user queries stay encrypted in owner-scoped cache.",
    "domains/media/stream_service.py": "Imports the admission failure type only; serves public cached catalogue facts behind the capability gate.",
    "domains/media/stream_title_jobs.py": "Searches public TMDB titles with an admitted job; an assistant's consultation is filed at its tool gate.",
    "domains/media/stream_offers.py": (
        "Reads public TMDB regional offers for the page and assistant tools; no personal "
        "data is read, and an assistant consultation is recorded at its tool gate."
    ),
    "domains/media/worklist_offers.py": (
        "Reads public TMDB regional offers of the works the person keeps, on their own page "
        "(« My list » by platform); hand-operated, bounded per request, no private connector data."
    ),
    "domains/media/stream_details.py": (
        "Reads public TMDB movie/series metadata and offers through Media's doors; the "
        "person's page is hand-operated and the assistant's use meets its tool gate."
    ),
    "domains/media/stream_search.py": (
        "An explicit public title lookup on the Media page, also served to the assistant "
        "through recorded tools; no private connector data is read."
    ),
    "domains/media/stream_origins.py": (
        "Names the TMDB client type for a caller-owned public origin-reading job; it opens "
        "no client, and shares the public Cinema origin door."
    ),
    "domains/media/stream_projection.py": (
        "Imports TMDB's error type and bounded unreadable reason only; pure projection "
        "of supplied public catalogue facts, no external read."
    ),
    "domains/media/tmdb_cache.py": (
        "Imports TMDB's error type only to preserve a failed build's explicit outcome; "
        "reads the public object cache, opens no connector."
    ),
    # The Media section (2026-11-26): TMDB and the guides' image hosts serve PUBLIC
    # catalogues — films, broadcasts, posters — nobody's data. The assistant's reads of
    # them pass through its tools, recorded by the tool gate like any capability.
    "domains/media/cinema_service.py": (
        "Reads TMDB's public film catalogue (lists, details, genres, a title search) for the "
        "page and the assistant's tools; it reads nobody's data, and the assistant's use is "
        "recorded by the tool gate."
    ),
    "domains/media/images.py": (
        "Fetches a public poster or a guide's still for the page through the image proxy; "
        "no person's data is read."
    ),
    "domains/media/router.py": (
        "The person's own Media page, read BY HAND: TMDB's public catalogue through the "
        "cinema service, no capability of LIA runs here."
    ),
    "domains/media/title_match_pass.py": (
        "Matches the guides' public film titles to TMDB's public catalogue between refreshes; "
        "it reads nobody's data."
    ),
    # The Media section's AI (lot H): its reads are the section's own doors.
    "domains/media/ai/works.py": _MEDIA_AI_TMDB_ERROR_ONLY,
    "domains/media/ai/why_people.py": (
        "Imports only TMDB's error type, to tell a maker whose page could not be read from one "
        "with no career; the pages are read through « media/people.py », and the click files the "
        "catalogue it read beside its decision."
    ),
    # A work's makers (2026-12-17): « Why watch it » and « Films by the director » read ONE door.
    "domains/media/people.py": (
        "Reads TMDB's public page of a work's directors (or a series' creators): their biography "
        "and their works; it reads nobody's data. The page's reads are the person's own, the "
        "assistant's are recorded by its tools' gate, and the AI click files what it read."
    ),
    "domains/media/makers.py": (
        "Imports only TMDB's error type, to say a maker whose works could not be read rather than "
        "one with none; its reads are the people door's and the cinema service's, of a public "
        "catalogue."
    ),
    "domains/media/ai/search.py": _MEDIA_AI_TMDB_ERROR_ONLY,
    # Tonight's picks (lot I), read by the AI's click and by the home card.
    "domains/media/tonight.py": (
        "Imports only TMDB's error type, to say the cinema's best-rated pick « could not be "
        "looked at » when TMDB did not answer; it opens no client and reads nothing (the read is "
        "the cinema service's, of a public catalogue)."
    ),
    "domains/agents/media/tool_support.py": (
        "Imports only TMDB's error type and its reason names, to say a failed read of the "
        "Media tools by its kind; it opens no client and reads nothing (the tools' reads are "
        "the cinema service's, recorded by the tool gate)."
    ),
    "domains/mail_analysis/panel.py": (
        "The person's own analysis panel above the Tools' mailbox, read BY HAND (ADR-369): "
        "its rows are the analysis' own record, and the door it opens only asks whether the "
        "page's mails were answered, for the person's view — no capability of LIA runs here."
    ),
    "domains/mail_analysis/source.py": (
        "Imports only the type of an opened client to name the mailbox it reads (its provider "
        "and the binding of its account); it opens and reads nothing."
    ),
    "domains/feed/sources/mail.py": (
        "Opens the mailbox's door at a feed update only to name which mailbox the analysis' "
        "rows are of (the open client's provider and account binding); no request reaches the "
        "provider. The rows it then shows are LIA's own record, filed under the feed's surface."
    ),
    "domains/feed/sources/cinema.py": (
        "Imports TMDB's error type alone, to tell a genre reference Media could not read from a "
        "film list; every read goes through Media's own cinema door (the instance's public "
        "catalogue, no person's data), and the update that runs it files the feed's consultation."
    ),
    "domains/writing/export_runner.py": (
        "An explicit document copy uploads the person's saved bytes to the chosen drive. "
        "It reads no drive contents into the assistant."
    ),
    "domains/writing/export_router.py": (
        "The export picker checks the connected provider identity, without reading drive files or folders."
    ),
    "domains/sms/identity_resolution.py": (
        "Imports only the contacts cache invalidator for an explicit SMS name refresh; "
        "it opens no provider. Actual contact reads remain in sms/identity_directory.py, "
        "recorded under sms_identity; persisted matches record no new consultation."
    ),
    "domains/agents/api/service.py": (
        "The contacts cache WARM-UP: before a turn it lists the person's "
        "contacts into the Redis cache the contacts tools read, and hands them "
        "to nobody. What is consulted is recorded by the tool gate, at the "
        "contacts tool that reads the cache — a prefetch nobody reads is not a "
        "consultation. (Corrected 2026-09-22: this entry used to say the module "
        "opens no connector; the warm-up always did.)"
    ),
    "domains/relations/providers/client.py": (
        "The 360° assembly's own client factory. What it fetches is recorded "
        "by the relation_debrief surface, at the assembly that asked for it."
    ),
    "domains/briefing/daily_strip.py": (
        "Imports only the weather normalization's condition ranking "
        "(``dominant_condition``) to pick each day's glyph from summaries the "
        "briefing fetcher already read; it opens no connector."
    ),
    "domains/briefing/schemas.py": (
        "Imports only the official alerts' severity vocabulary "
        "(``PublicAlertSeverity``) for the card's payload model; it calls nothing."
    ),
    "domains/briefing/weather_page.py": (
        "Imports only the weather projection's pure ``today_summary`` and the "
        "condition ranking to state readings the page's fetcher already made; it "
        "opens no connector. The read is recorded by the briefing surface, "
        "``briefing/weather_page_service``."
    ),
    "domains/briefing/weather_section.py": (
        "Imports only the weather projection's pure ``today_summary`` to pick "
        "the place's today among summaries the briefing fetcher already read; "
        "it opens no connector. The fetcher's read is recorded by the briefing surface."
    ),
    "domains/briefing/companion.py": (
        "Imports only the weather client's pure condition-code normalizer. "
        "It projects weather already fetched by the briefing into a passive "
        "snapshot; it opens no connector and reads no additional user data. "
        "The briefing fetcher's read is recorded by the briefing surface."
    ),
    "domains/push_channels/sync.py": (
        "Registers and renews Google push WATCH subscriptions. It tells "
        "Google where to send change notices; it fetches no content, and the "
        "read those notices trigger is recorded by whoever performs it."
    ),
    "domains/rag_spaces/drive_changes.py": (
        "Imports the changes feed's timeout factory and the connector loop's request "
        "bound for its boot guard (``assert_drain_fits_a_wake``, 2026-10-29); it calls "
        "no client — the feed is read through the client its caller hands it, by "
        "``drive_push``, which records the read."
    ),
    "domains/rag_spaces/mail_render.py": (
        "Borrows two STATIC parsers from the Gmail client to turn a thread "
        "resource it was handed into a document. Its own docstring says it: "
        "« Pure: no session, no client, no clock ». Verified 2026-09-07, not "
        "one call leaves the process — listed as a read on the strength of its "
        "import alone, like the e-mail enricher before it (deleted 2026-10-22)."
    ),
    "domains/agents/python_sandbox/egress/connectors.py": (
        "Reads three API-key client CLASSES for their declared host and auth "
        "shape (``api_base_url``, ``auth_method``, header or query name) to "
        "render the egress proxy's rules (ADR-298). No instance is built and "
        "no call leaves the process; the network run those rules serve is "
        "recorded as an EFFECT (``python_sandbox_network``) by the tool, and "
        "the sandbox's own reads are the person's script's, through the proxy."
    ),
    "domains/agents/emails/attachment_content.py": (
        "Imports the attachment VOCABULARY of the clients (EmailAttachmentContent, a "
        "dataclass of bytes) to read what the tool already downloaded: it opens no "
        "connection. The download is made by get_email_attachment_tool, which the "
        "tool gate records."
    ),
    "domains/agents/emails/previous_reply.py": (
        "A helper of the reply act (ADR-379): through the client its CALLER hands it, it "
        "reads the conversation of the message being answered and the person's own "
        "earlier answer. It opens no connector and is no surface of its own: the read "
        "belongs to the act that asked — the reply tools, which the tool gate records, "
        "and the Tools' reply assist, filed on the tool_assist surface."
    ),
    "domains/email_share/service.py": (
        "SENDS, and reads nothing: at the person's explicit click it hands one of "
        "their own generated files, or an answer they are looking at, to their own "
        "mailbox (ADR-321). It opens the mailbox through the door only to call "
        "``send_email``, and reads the client CLASS for its published file ceiling; "
        "no message, folder or contact of the provider is fetched."
    ),
    "domains/sms/sending_transport.py": (
        "SENDS, and reads nothing of anyone's data: at the person's explicit click, or "
        "the assistant's confirmed card (recorded at the tool gate), it hands a command "
        "e-mail to the person's own mailbox for their iPhone (spec 2026-11-18). It opens "
        "the mailbox through the door to read the address the mailbox states for itself "
        "(where the e-mail goes) and to call ``send_email`` once; no message, folder or "
        "contact of the provider is fetched."
    ),
    "infrastructure/security/web_risk.py": (
        "Imports the Google API COUNTER, not a client: it accounts for calls " "someone else made."
    ),
    "infrastructure/startup/shutdown.py": (
        "Closes the shared geocoding client at teardown. Opening nothing is "
        "the whole point of this module."
    ),
    "domains/agents/drafts/preview_renderer.py": (
        "Imports only the pure reading of a birthday, to show it on a draft's card: it opens no "
        "connection and reads nothing (ADR-369, lot 9)."
    ),
    # ADR-369, owner decision D5 (2026-10-30): the « Tools » section is the
    # PERSON acting by hand on their own services, with no model in the path.
    # The registers answer « which capability did LIA use »; a person clicking
    # in their own mailbox used none, so nothing of the workbench is recorded.
    "domains/workbench/calendar_management.py": (
        "Moves an event and manages calendars by hand, the person's own act: no capability "
        "of LIA reads anything here (D5, ADR-369, lot 5)."
    ),
    "domains/workbench/calendar_service.py": (
        "The person's own calendars and events, read and changed BY HAND in the Tools "
        "section (ADR-369, D5): an act of the person, not of LIA. It imports the "
        "calendar client PROTOCOL to type the client its door opened."
    ),
    "domains/workbench/calendar_series.py": (
        "Reads a repeating event's rule from what the person typed, through the pure helpers of "
        "the clients: it opens no connection and reads nothing (ADR-369, lot 10)."
    ),
    "domains/workbench/features.py": (
        "Reads the declared calendar occurrence-identity policy to publish provider features. "
        "It opens no connector and reads no account data."
    ),
    "domains/workbench/contacts_groups.py": (
        "The person's own contact groups, read and changed BY HAND in the Tools section "
        "(ADR-369, D5): an act of the person, not of LIA. It imports the contacts client "
        "PROTOCOL to type the client its door opened."
    ),
    "domains/workbench/contacts_history.py": (
        "What a contact and the person exchanged, read BY HAND in the Tools section "
        "(ADR-369, D5): an act of the person, not of LIA. It imports the protocols to type the "
        "clients its door opened."
    ),
    "domains/workbench/contacts_photos.py": (
        "A contact's photo, shown and changed BY HAND in the Tools section (ADR-369, D5): an "
        "act of the person, not of LIA. It imports the contacts client PROTOCOL to type the "
        "client its door opened."
    ),
    "domains/workbench/contacts_service.py": (
        "The person's own contacts, read and changed BY HAND in the Tools section "
        "(ADR-369, D5): an act of the person, not of LIA. It imports the contacts "
        "client PROTOCOL and the typed-values contract to type what it hands the "
        "client its door opened."
    ),
    "domains/workbench/contacts_transfer.py": (
        "The person's own contacts, exported and imported BY HAND in the Tools section (ADR-369, "
        "D5): an act of the person, not of LIA. It imports the contacts client PROTOCOL to type "
        "the client its door opened."
    ),
    "domains/workbench/selection_acts.py": (
        "Imports the name-taken exception to answer one file of a selection: it opens no "
        "connection and reads nothing (ADR-369, lot 6)."
    ),
    "domains/workbench/files_organize.py": (
        "The person's own files organised BY HAND in the Tools section (ADR-369, D5): an act "
        "of the person, not of LIA. It imports the files PROTOCOL to type the client."
    ),
    "domains/workbench/files_sharing.py": (
        "Who a file is shared with, read and changed BY HAND in the Tools section (ADR-369, D5): "
        "an act of the person, not of LIA. It imports the files PROTOCOL to type the client."
    ),
    "domains/workbench/files_text.py": (
        "the person's own hand on the Tools screen: a text they read and wrote, no capability "
        "(ADR-369, D5)"
    ),
    "domains/workbench/previews.py": (
        "parses bytes the person asked to see, on the Tools screen: it reaches no provider "
        "(ADR-369, D5)"
    ),
    "domains/workbench/files_service.py": (
        "The person's own Drive files, browsed, downloaded and trashed BY HAND in "
        "the Tools section (ADR-369, D5): an act of the person, not of LIA. It "
        "imports the Drive client class to type the client its door opened."
    ),
    "domains/workbench/clients.py": (
        "Opens the person's own provider through the door so that THEY read or act "
        "by hand in the Tools section (ADR-369, D5): an act of the person, not of "
        "LIA — the registers record what LIA used, and LIA used nothing here."
    ),
    "domains/workbench/card_source.py": (
        "Imports only ActiveClient to check the acquired client's provider and credential-source "
        "fingerprint before a source-bound Tools request. It opens no client and fetches no "
        "content; the guarded reads and acts are the person's own hand (ADR-369, D5)."
    ),
    "domains/workbench/lights_service.py": (
        "The person's own lights, read and changed BY HAND in the Tools section (ADR-369, D5): "
        "an act of the person, not of LIA. It imports the pure reading of who the bridge "
        "reaches and of what a recall asks."
    ),
    "domains/workbench/mail_acts.py": (
        "The person's own messages marked read or moved to the trash BY HAND in the Tools "
        "section (ADR-369, D5): an act of the person, not of LIA. It imports the mail "
        "client PROTOCOL to type the client its door opened, and the read-state vocabulary."
    ),
    "domains/workbench/mail_attachments.py": (
        "The person's own mail attachment downloaded BY HAND in the Tools section "
        "(ADR-369, D5): an act of the person, not of LIA. It imports the mail client "
        "PROTOCOL to type the client its door opened, and the attachment's shape."
    ),
    "domains/workbench/mail_compose.py": (
        "The person's own messages written and sent BY HAND in the Tools section "
        "(ADR-369, D5): an act of the person, not of LIA — « Send » is their "
        "confirmation. It imports the mail client PROTOCOL to type the client its door opened."
    ),
    "domains/workbench/record_sources.py": (
        "The mail a record of the Tools came from, found again BY HAND when the person "
        "follows its « Source » badge (ADR-369, D5; owner, 2026-11-25): an act of the "
        "person, not of LIA. It imports the mail client PROTOCOL to type the client its "
        "door opened, and the pure reading of a Message-ID header."
    ),
    "domains/workbench/mail_drafts.py": (
        "The person's own drafts saved, sent and trashed BY HAND in the Tools section "
        "(ADR-369, D5): an act of the person, not of LIA. It imports the mail client "
        "PROTOCOL to type the client its door opened, and the drafts' revision check."
    ),
    "domains/workbench/mail_folders.py": (
        "The person's own mail folders and Gmail labels, read and changed BY HAND in the "
        "Tools section (ADR-369, D5): an act of the person, not of LIA. It imports the "
        "mail clients to type the client its door opened, and iCloud's role folder names."
    ),
    "domains/workbench/mail_leaving.py": (
        "the person's own hand: the way out of a mailing list, read from the message they "
        "opened and followed at their click, with no model and no register row (ADR-369, D5)"
    ),
    "domains/workbench/schemas/calendar.py": (
        "Imports the vocabulary of an invitation's answers, a Literal: it opens no connection "
        "and reads nothing (ADR-369, lot 5)."
    ),
    "domains/agents/calendar/event_options.py": (
        "Imports the vocabulary of an event's options to publish and read it: it opens no "
        "connection and reads nothing (ADR-369, lot 5)."
    ),
    "domains/agents/calendar/draft_target.py": (
        "Resolves a calendar through the client supplied by the registered calendar tool. "
        "It opens no client or independent read surface; its caller's tool gate records the read."
    ),
    "domains/agents/calendar/answer_manifest.py": (
        "Imports the vocabulary of an invitation's answers to publish it to the planner: a "
        "manifest opens no connection and reads nothing (ADR-369, lot 5)."
    ),
    "domains/workbench/mail_projection.py": (
        "Imports Gmail's part SCAN, a pure function over a message already read, and "
        "its system label set, to list a message's attachments and the person's own "
        "labels for the Tools section (ADR-369, D5): it opens no connection and reads "
        "nothing."
    ),
    "domains/workbench/mail_settings.py": (
        "The person's own Gmail vacation responder and filters read and set BY HAND in "
        "the Tools section (ADR-369, D5): an act of the person, not of LIA. It builds "
        "Gmail's settings client on the token the door opened."
    ),
    "domains/workbench/mail_reading.py": (
        "The person's own mailbox listed and read BY HAND in the Tools section (ADR-369, "
        "D5): an act of the person, not of LIA. It imports the mail clients to type the "
        "client its door opened."
    ),
    "domains/workbench/tasks_organize.py": (
        "The person's own task lists and tasks, organised BY HAND in the Tools section "
        "(ADR-369, D5): an act of the person, not of LIA. It imports the tasks client "
        "PROTOCOLS to type the client its door opened."
    ),
    "domains/workbench/tasks_service.py": (
        "The person's own task lists and tasks, read and changed BY HAND in the Tools "
        "section (ADR-369, D5): an act of the person, not of LIA. It imports the "
        "tasks client PROTOCOL to type the client its door opened."
    ),
    # ADR-413: the person administers their OWN Composio project BY HAND in the
    # settings (catalogue, connection, tools picker), with no model in the path — or
    # through the assistant's Composio application tools, which the tool gate records
    # (the read as a consultation, each act in the command register); the tools those
    # servers offer are reached through MCP, at the tool gate too.
    "domains/user_mcp/composio/catalogue.py": (
        "Reads the vendor's public toolkit catalogue for the person browsing it BY HAND "
        "in the settings, or for the assistant's catalogue tool, recorded at its gate "
        "(ADR-413): nobody's data read outside a recorded door."
    ),
    "domains/user_mcp/composio/connection.py": (
        "Connects, verifies, repairs and disconnects the person's Composio toolkits BY "
        "HAND in the settings, or for the assistant's confirmed acts, recorded in the "
        "command register (ADR-413); what those servers offer is reached through MCP, at "
        "the tool gate."
    ),
    "domains/user_mcp/composio/answers.py": (
        "Imports only a tool's typed description, to keep what the vendor's listing "
        "declares of its answers: pure, it opens no connection (ADR-390 amendment "
        "2026-12-12)."
    ),
    "domains/user_mcp/composio/assistant_port.py": (
        "The assistant's Composio port: reached only by its application tools, whose gate "
        "records each call; it imports the vendor's failure type to translate a refusal "
        "(ADR-413)."
    ),
    "domains/user_mcp/composio/erasure.py": (
        "Deletes, for an erased account, what LIA created at Composio in its name: a "
        "teardown, nothing read (ADR-413)."
    ),
    "domains/user_mcp/composio/errors.py": (
        "Imports only the vendor's failure vocabulary, to word a refusal: it opens no "
        "connection (ADR-413)."
    ),
    "domains/user_mcp/composio/identity.py": (
        "Builds the client on the person's key for the settings' own Composio acts; it "
        "reads nothing itself (ADR-413)."
    ),
    "domains/user_mcp/composio/router.py": (
        "Imports only the vendor's failure type, to word a refusal; the acts are "
        "catalogue.py's and connection.py's (ADR-413)."
    ),
    "domains/user_mcp/composio/rows.py": (
        "Imports only a toolkit's typed description, to name the server it claims: it "
        "opens no connection (ADR-413)."
    ),
    "domains/user_mcp/composio/selection.py": (
        "Imports only a tool's typed description, to choose a server's tools: pure, it "
        "opens no connection (ADR-413)."
    ),
    "domains/user_mcp/composio/setup.py": (
        "Reads which values a toolkit's auth scheme asks for, then creates the auth config "
        "of the person's own Composio project, BY HAND in the settings: the assistant "
        "never reaches it, and nobody's data is read (ADR-413 amendment 2026-12-09)."
    ),
    # LIA's own mailbox (spec 2026-12-23): a Gmail account the person created FOR LIA,
    # not one of their services. What arrives in it is addressed to LIA.
    "domains/lia_mailbox/mailbox.py": (
        "Reads LIA's OWN mailbox through the client its sweep opened: which messages "
        "arrived and their headers, to say who wrote each. No service of the person's is "
        "consulted; an e-mail of theirs found there is the message of the turn that follows."
    ),
    "infrastructure/scheduler/lia_mailbox_sweep.py": (
        "Opens the client of LIA's OWN mailbox to record its arrivals and move other "
        "senders' mail to its trash: it carries the person's words to LIA as a chat message "
        "does, and reads none of the services the consultation register is about."
    ),
    "infrastructure/scheduler/lia_mailbox_answers.py": (
        "Reads, in LIA's OWN mailbox, the e-mail the person wrote to LIA and the e-mail of "
        "LIA's it replies to: the words of the turn it then runs, as a chat message is. "
        "What that turn consults is recorded by the turn's own tool gate."
    ),
    "domains/lia_mailbox/sending.py": (
        "Sends an e-mail from LIA's OWN mailbox to the account's verified address, and "
        "reads back the Message-ID of what it just sent: an act, filed in the mailbox's "
        "ledger of sent e-mails, that reads nobody's data."
    ),
    "domains/lia_mailbox/disconnection.py": (
        "Once LIA's OWN mailbox is unlinked, lists its label NAMES to find the one this "
        "instance wrote there, and deletes that label: no message is read, and no service "
        "of the person's is consulted."
    ),
}

#: Reads the person's data and does NOT record it yet. Measured 2026-09-07.
#: Each entry says WHAT is read, so the debt is legible rather than a name on
#: a list. Emptying this table is the work; hiding it would be the defect.
AWAITING_RECORDING: Final[dict[str, str]] = {}


__all__ = [
    "AWAITING_RECORDING",
    "CLIENT_CALL_RECORDERS",
    "NOT_A_CAPABILITY_READ",
]
