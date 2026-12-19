"""Which out-of-turn surfaces read the person's data, and where they say so.

``record_treatment`` fires from exactly one place — the tool gate. A capability
that is not a tool therefore records nothing, and three surfaces were found
that way, one after another, each by a person noticing something missing rather
than by a test:

- the **briefing**, nine sources through direct fetchers;
- the **relationship debrief**, seven, whose absence made a reader take a
  neighbouring row for their own (reported 2026-09-07);
- the **heartbeat sweep**, sixteen — 824 runs over thirty days, not one row,
  and the one case where nobody can reconstruct what was read.

Finding them one at a time is not a method. This registry is: every surface
that spends out of turn declares whether it opens the person's data and, when
it does, the module that records it. The guard reads the funnel's call sites —
an enumerable, complete list — so a fourteenth surface cannot be added without
answering the question.

``NOT_A_READER`` is not an escape hatch: it carries a written reason, and it
means « this surface writes, translates or summarises what it was handed », not
« nobody checked ».
"""

from __future__ import annotations

from typing import Final

#: Surfaces that open the person's sources, and the module that records it.
#: The guard asserts each named module actually calls the recording function —
#: a pointer to a module that records nothing would certify a gap.
CONSULTATION_RECORDERS: Final[dict[str, str]] = {
    "news_manual": "infrastructure/scheduler/news_model.py",
    # A labelling pass's read of the articles is filed on the same surface, beside its
    # decision, by ``infrastructure/scheduler/news_decisions.py`` (2026-12-03).
    "news_scheduled": "infrastructure/scheduler/news_model.py",
    "training": "domains/training/context.py",
    "focus_coach": "domains/focus/context.py",
    "writing_assist": "domains/writing/assist_runner.py",
    "proactive_discussions": "domains/proactive_discussions/consultations.py",
    "proactive_discussion_rebuild": "domains/proactive_discussions/consultations.py",
    "sms_identity": "domains/sms/identity_directory.py",
    "briefing": "domains/briefing/service.py",
    # The feed (ADR-422): each update files what it read, once.
    "feed": "domains/feed/service.py",
    "relation_debrief": "domains/relations/overview/consultations.py",
    # The sweep's sources; the conversation's last exchanges a notification that is not
    # urgent opens from are filed on the same surface by the door both notifications
    # share (``domains/shared/conversation_opening.py``).
    "heartbeat": "domains/heartbeat/consultations.py",
    # The search of an interest's stories; the conversation's last exchanges the writer
    # opens from are filed on the same surface by that same door.
    "interest": "domains/interests/services/content_sources/story_finder.py",
    "space": "domains/rag_spaces/consultations.py",
    "wake": "infrastructure/scheduler/heartbeat_wake_sweep.py",
    "profile": "domains/users/geocoding.py",
    # The recipient suggestions of « Send by e-mail » read the contacts
    # connector's address book (ADR-321 amendment) — a live read only.
    "email_share": "domains/email_share/recipients.py",
    # The dial path opens the calendar for the free/busy projection (and, for
    # an owner call, the context sections of lot 4); the return synthesis that
    # spends under the same task type reads nothing of its own. A live lookup
    # DURING the call (lot 7, ``agents/telephony/live_tools.py``) files on the
    # same surface through the same door.
    "phone_call": "domains/telephony/service.py",
    # A DIRECT live session (ADR-300 wave 4) reads through the phone's own
    # door: the context block at the start and every lookup during the
    # session are filed on the ``live_session`` surface by the shared runner.
    "live_session": "domains/agents/telephony/live_tools.py",
    "moment": "infrastructure/scheduler/moment_sweep.py",
    # The calendar lookup that hints the minutes (the upload itself is the
    # person's own; the calendar is a source LIA opened).
    "meeting": "domains/meetings/enrichment.py",
    # Every check of a condition routine opens the source its condition reads
    # (ADR-322), through the briefing's fetchers but never through the
    # briefing's own recorder.
    "routine_condition": "infrastructure/scheduler/condition_evaluators.py",
    # The weather alerts (2026-11-20): the sweep and the preview read the places'
    # weather through one runner, each run in its own collector.
    "weather_alerts": "infrastructure/scheduler/weather_alerts_runs.py",
    "weather_alert_preview": "infrastructure/scheduler/weather_alerts_runs.py",
    # The airing alerts (Media, lot I): each tick reads the TV guide for the person's kept
    # films, in its own collector.
    "media_airing_alerts": "infrastructure/scheduler/media_airing_alerts_runs.py",
    # The Media section's AI (lot H): what a click read of the catalogues, once a model was
    # asked about it, under the click's run (2026-12-03; a non-reader before).
    "media_ai": "domains/media/ai/door.py",
    # The inbox analysis (2026-11-24): each read of the mailbox that opened new mail, in
    # the collector of its own run.
    "mail_analysis": "infrastructure/scheduler/mail_analysis_runs.py",
    # The personal radio (ADR-324): shared source reads, its own readers and taste,
    # each gathering in a collector of the session's run.
    "radio": "domains/radio/consultations.py",
    # What a click on a tool asked LIA to read (ADR-372): one door files them all.
    "tool_assist": "domains/tool_assists/door.py",
}

#: Surfaces that spend out of turn WITHOUT opening the person's sources, and
#: why. Each writes, translates or summarises material it was handed by the
#: turn or the caller that already recorded the read.
NOT_A_READER: Final[dict[str, str]] = {
    "interest_subject_clustering": (
        "Re-labels interests already in hand — a maintenance pass over rows "
        "the interest surface fetched, not a new read."
    ),
    "open_loop_extraction": (
        "Reads the conversation that has just happened, inside the turn that "
        "produced it; the turn's own tools recorded what they consulted."
    ),
    "psyche_summary": (
        "Summarises the psychological profile the assistant already keeps; it "
        "opens no connector and no mailbox."
    ),
    "peer_message": (
        "Composes the wording of a message the sender already asked to send; "
        "the recipient's data is never opened."
    ),
    "reminder": (
        "Writes the notification text for a reminder the person created. The "
        "reminder is their own instruction, held by us."
    ),
    "mcp_description": (
        "Describes a server from the tool list that server published — the "
        "third party's own metadata, not the person's data."
    ),
    # OCR (owner request 2026-11-26): the document is already in hand, and its source read, if
    # any, was filed by its own surface (``space``/``drive`` for a synced file).
    "space_ocr": (
        "Transcribes the pictures of a document a knowledge space holds — the person's upload, "
        "or a file the space's own source read brought in; it opens no connector."
    ),
    "attachment_ocr": (
        "Transcribes the pictures of a document the person just joined to a message; it opens "
        "no connector."
    ),
}


__all__ = ["CONSULTATION_RECORDERS", "NOT_A_READER"]
