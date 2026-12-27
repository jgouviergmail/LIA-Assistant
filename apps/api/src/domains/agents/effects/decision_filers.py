"""Who files each accounted run in the decision register — declared, never inferred.

The decision register holds one row per turn: the spine the ledger, the actions
and the consultations hang off, all filed under a ``run_id``. A surface that
calls a model outside the conversation graph opens an accounting of its own —
a ``TrackingContext``, or ``out_of_turn_spend`` around a whole act — and its
run reaches the register only if something files it. Joining the ledger to the
register by run on dev (2026-09-27, twelve days) found runs nobody filed: 47
radio sessions, 5 article translations, 84 journal consolidations — plus a
reflection billed twice and a heartbeat's skip filed apart from the sweep that
read for it (ADR-263 amendment 2026-09-27). Each was found by reading one family of run
ids at a time, which is not a method.

So every module that opens an accounting is listed here: with the modules that
file its run's row — each one checked by the guard to call a decision door
(``record_decision``, ``record_decision_once``, ``decision_recorder``) — or, in
``NOT_A_TURN``, with the reason its run is no turn. The guard walks the AST of
``src/``, so a new accounting cannot ship without answering the question, and a
declaration for a module that opens none fails too.

The register's own rule still holds: no model spend, no turn. A proactive sweep
that concluded without calling a model files nothing (its reads are in the
consultation register); a surface filed here files its run once a model was
called.

What that list cannot see is a model the PERSON pays for: a voice connection on
their own Live key opens no accounting, so no module of it is an opener, and the
list stayed complete while the run was absent (found 2026-11-25 on the private
rehearsals' voice connections). Such a run has its own opener — the door that
mints the provider's credential on the person's key — so it has its own list,
``VOICE_CONNECTION_FILERS``, held by the same guard: a new surface that opens a
voice connection cannot ship without naming who files its run.
"""

from __future__ import annotations

from typing import Final

_CHAT_TURN: Final[str] = "domains/agents/api/service.py"
_OUT_OF_TURN_FUNNEL: Final[str] = "infrastructure/proactive/tracking.py"
_VOICE_SESSION: Final[str] = "infrastructure/scheduler/voice_session_closing.py"
_BRIEFING_ACT: Final[str] = "domains/briefing/act_decision.py"

#: Each module opening an accounting, and the modules that file its run's row.
DECISION_FILERS: Final[dict[str, tuple[str, ...]]] = {
    "infrastructure/scheduler/news_model.py": ("infrastructure/scheduler/news_decisions.py",),
    "domains/training/runner.py": ("domains/training/decision.py",),
    "domains/focus/runner.py": ("domains/focus/coach_register.py",),
    "domains/writing/assist_runner.py": ("domains/writing/assist_runner.py",),
    "domains/writing/figure_runner.py": ("domains/writing/figure_runner.py",),
    # The chat turn: ``decision_recorder`` wraps the stream it accounts for.
    "domains/agents/api/service.py": (_CHAT_TURN,),
    "domains/agents/services/conversation_orchestrator.py": (_CHAT_TURN,),
    # The learning passes bill under their caller's run — a turn, or a voice
    # session whose closing files it.
    "domains/agents/services/memory_extractor.py": (_CHAT_TURN, _VOICE_SESSION),
    "domains/interests/services/extraction_service.py": (_CHAT_TURN, _VOICE_SESSION),
    # A turn's journal extraction, or a consolidation (its own run, filed there).
    "domains/journals/billing.py": (
        _CHAT_TURN,
        "domains/journals/consolidation_service.py",
    ),
    # A voice lookup, under the phone call's or the live session's run.
    "domains/agents/telephony/live_tools.py": (_VOICE_SESSION,),
    "infrastructure/scheduler/voice_learning.py": (_VOICE_SESSION,),
    # A billed image, joined to the act that showed it — a turn, or the cards.
    "domains/connectors/media_attribution.py": (_CHAT_TURN, _BRIEFING_ACT),
    "domains/briefing/service.py": (_BRIEFING_ACT, _OUT_OF_TURN_FUNNEL),
    # The progressive dashboard: one act across its section requests (D2), filed once.
    "domains/briefing/progressive.py": (_BRIEFING_ACT, _OUT_OF_TURN_FUNNEL),
    # The weather page (2026-11-20): one act per request, filed like the cards.
    "domains/briefing/weather_page_service.py": (_BRIEFING_ACT, _OUT_OF_TURN_FUNNEL),
    # The weather alerts (2026-11-20): the sweep and the preview file their own act.
    "infrastructure/scheduler/weather_alerts_runs.py": (
        "infrastructure/scheduler/weather_alerts_runs.py",
        _OUT_OF_TURN_FUNNEL,
    ),
    # The inbox analysis (2026-11-24): a run's model calls are recorded on its own
    # accounting, never through the funnel, and the run files its act ONCE.
    "infrastructure/scheduler/mail_analysis_runs.py": (
        "infrastructure/scheduler/mail_analysis_runs.py",
    ),
    # A ticket's contract check (lot 29b) bills under the TICKET's run: that run's
    # turn, driven through the chat's own door, filed its decision, and the check
    # joins it rather than filing a second act.
    "infrastructure/scheduler/workboard_contract.py": (_CHAT_TURN,),
    # A lived-in account's session (2026-12-24): its own loop, filed once by the module
    # that runs it. Each turn it starts with LIA is a chat turn, filed as one.
    "domains/agents/api/resident_mind.py": ("domains/agents/api/resident_mind.py",),
    # The out-of-turn funnel files what it bills, and the surfaces that open an
    # accounting around a whole act bill their model calls through it.
    "infrastructure/proactive/tracking.py": (_OUT_OF_TURN_FUNNEL,),
    "infrastructure/proactive/runner.py": (_OUT_OF_TURN_FUNNEL,),
    "infrastructure/proactive/discussion_runner.py": (_OUT_OF_TURN_FUNNEL,),
    "domains/meetings/enrichment.py": (_OUT_OF_TURN_FUNNEL,),
    # Native selection shares the meeting run. Its finalizer also files failed
    # synthesis attempts that never reached the normal completion funnel.
    "infrastructure/llm/jev_runtime.py": (
        _OUT_OF_TURN_FUNNEL,
        "domains/meetings/native_spend.py",
        # A News labelling pass: one run per account, filed once it was billed.
        "infrastructure/scheduler/news_decisions.py",
    ),
    # The personal radio: a session, and each article translated on opening.
    "domains/radio/adapters.py": ("domains/radio/register.py",),
    "domains/radio/articles.py": ("domains/radio/register.py",),
    # Literal human correspondence: the act and payer, never its text or
    # a conversation pointer, like native article translation.
    "domains/world/translation.py": ("domains/world/translation_register.py",),
}

#: Each module minting a Live credential on the person's OWN key (a call of
#: ``LiveService._mint``, the one door a provider's voice credential leaves by),
#: and the modules that file the run of the connection it opens. The platform
#: bills none of it, so ``DECISION_FILERS`` never sees these runs.
VOICE_CONNECTION_FILERS: Final[dict[str, tuple[str, ...]]] = {
    # An ordinary Live session — its start, a reconnection, each wake from standby:
    # one run, filed when the session ends (``live/session_end`` → the carrier-neutral
    # closing).
    "domains/live/service.py": (_VOICE_SESSION,),
    "domains/live/session_start.py": (_VOICE_SESSION,),
    "domains/live/standby.py": (_VOICE_SESSION,),
    # A private rehearsal's voice connection: no session, card or learning — filed
    # when the person closes it (``training/live_routes.close_live``).
    "domains/training/live_runtime.py": ("domains/training/decision.py",),
}

#: Modules opening an accounting whose run is no turn, and why.
NOT_A_TURN: Final[dict[str, str]] = {
    "infrastructure/scheduler/usage_batch_recovery.py": (
        "Re-ingests already received native usage under its original run; no model or new decision runs."
    ),
    "domains/connectors/place_route_service.py": (
        "An explicit display request computes a route for an already acquired place, with no "
        "agent turn or model decision; its paid API request is attributed to the authenticated account."
    ),
    "domains/connectors/map_load_metering.py": (
        "Records browser-observed Maps JavaScript construction under an idempotent "
        "account-owned run: provider display spend, with no model or decision."
    ),
    "domains/users/geocoding.py": (
        "Geocodes the address the person saved in their profile: a billed Maps "
        "lookup with no model in it, whose euros are traced under a run of their "
        "own like every other family the ledger holds."
    ),
    "domains/voice/samples.py": (
        "Plays a fixed sample sentence in a voice the person is choosing: a "
        "speech synthesis of words the server owns, with no model deciding "
        "anything, billed under a run of its own."
    ),
    "domains/voice/text_readout.py": (
        "Reads aloud a text the person chose to hear: a speech synthesis of words "
        "already written, with no model deciding anything, billed under a run of "
        "its own."
    ),
    "infrastructure/llm/embedding_context.py": (
        "Bills an embedding under the run its caller declared — a turn, a "
        "consolidation, a session — and under a run of its own only for an "
        "indexing batch no act encloses (a knowledge-space document being "
        "processed), which is processing, not a decision."
    ),
    "infrastructure/scheduler/condition_evaluators.py": (
        "Checks whether a routine's condition is met: it reads the source the "
        "condition names and calls no model; the run it may trigger is a routine "
        "turn of its own, filed by the conversation it runs in."
    ),
}


__all__ = ["DECISION_FILERS", "NOT_A_TURN", "VOICE_CONNECTION_FILERS"]
