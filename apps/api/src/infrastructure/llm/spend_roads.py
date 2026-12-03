"""Where each module's model spend is recorded — declared, never inferred.

Accounting in this codebase is **ambient**: a node inside a turn spends through
a ``TrackingContext`` an ancestor published, so the node's own file mentions no
tracker at all. Reading a file therefore proves nothing in either direction,
and an audit conducted that way produced nine wrong conclusions in a single
session before this module existed.

What proved things was production. Joining ``token_usage_logs`` to the
registers on 2026-09-07 showed a clean line: everything travelling through the
agent graph was recorded, everything calling the model directly was not. And
one family was recorded nowhere at all — 84 personality translations ran
between 2025-12-11 and 2026-02-05 while the ledger was demonstrably working,
recording 5 976 rows across 17 other surfaces over the same window.

So the road is written down, and :mod:`tests.unit.infrastructure.llm.
test_llm_spend_road_completeness` refuses both an omission and a stale entry.
Four roads, and the fourth is not an escape hatch:

- :attr:`SpendRoad.TURN` — inside an agent turn; the ambient tracker records it.
- :attr:`SpendRoad.ACCOUNTED` — out of turn, opening its own accounting against
  the account (``track_proactive_tokens``, or its own ``TrackingContext``).
- :attr:`SpendRoad.CALLER` — spends through a caller that is itself on a road,
  which :data:`CALLER_ROAD_ACCOUNTANTS` must NAME, so the graph terminates.
- :attr:`SpendRoad.INSTANCE` — nobody owns this euro; only the instance's daily
  ledger receives it, and :data:`INSTANCE_ROAD_REASONS` says why.
"""

from __future__ import annotations

from enum import Enum


class SpendRoad(str, Enum):
    """Which ledger receives what a module spends on a model."""

    TURN = "turn"
    ACCOUNTED = "accounted"
    CALLER = "caller"
    INSTANCE = "instance"


#: Every module of ``src`` that calls ``get_llm``, and the road its euros take.
#: Keys are posix paths relative to ``src``. Adding a spend site without adding
#: it here fails the build; leaving one here after deleting the call fails too.
LLM_SPEND_ROADS: dict[str, SpendRoad] = {
    "infrastructure/scheduler/news_model.py": SpendRoad.ACCOUNTED,
    "domains/training/invoke.py": SpendRoad.CALLER,
    "domains/world/translation.py": SpendRoad.ACCOUNTED,
    "domains/focus/coach.py": SpendRoad.CALLER,
    "domains/writing/assist_model.py": SpendRoad.CALLER,
    "infrastructure/proactive/discussion_llm.py": SpendRoad.CALLER,
    "infrastructure/llm/jev_runtime.py": SpendRoad.ACCOUNTED,
    # --- Inside the agent turn: the ambient TrackingContext records these ----
    "domains/agents/graphs/base_agent_builder.py": SpendRoad.TURN,
    # The history summarizer those agents carry: it writes with the compaction slot,
    # inside the run of the agent that carries it.
    "infrastructure/llm/slot_summarization.py": SpendRoad.TURN,
    "domains/agents/nodes/initiative_node.py": SpendRoad.TURN,
    "domains/agents/nodes/react_nodes.py": SpendRoad.TURN,
    "domains/agents/nodes/response_node.py": SpendRoad.TURN,
    "domains/agents/orchestration/semantic_validator.py": SpendRoad.TURN,
    "domains/agents/services/analysis/memory_resolver.py": SpendRoad.TURN,
    "domains/agents/services/compaction_service.py": SpendRoad.TURN,
    "domains/agents/services/fallback_response.py": SpendRoad.TURN,
    "domains/agents/services/hitl/draft_modifier.py": SpendRoad.TURN,
    "domains/agents/services/hitl/item_filter.py": SpendRoad.TURN,
    "domains/agents/services/hitl/question_generator.py": SpendRoad.TURN,
    "domains/agents/services/hitl_classifier.py": SpendRoad.TURN,
    "domains/agents/services/memory_extractor.py": SpendRoad.TURN,
    "domains/agents/services/memory_reference_resolution_service.py": SpendRoad.TURN,
    "domains/agents/services/planner/strategies/multi_domain.py": SpendRoad.TURN,
    "domains/agents/services/planner/strategies/single_domain.py": SpendRoad.TURN,
    "domains/agents/services/query_analyzer_service.py": SpendRoad.TURN,
    "domains/agents/services/semantic_pivot_service.py": SpendRoad.TURN,
    "domains/agents/services/smart_planner_service.py": SpendRoad.TURN,
    # The send tools' content generation, moved out of emails_tools (ADR-314). This one and
    # the three below it are also asked from the Tools (ADR-372): their door hands them its
    # own accounted config, which reaches the ledger as the turn's tracker would.
    "domains/agents/emails/content_generation.py": SpendRoad.TURN,
    # The reply a mailbox draft holds, written in the turn (ADR-344).
    "domains/agents/emails/reply_drafting.py": SpendRoad.TURN,
    # The SMS writer: a tool's call (the turn) or an assist's (its run), as the mail writer.
    "domains/agents/sms/writing.py": SpendRoad.TURN,
    # How the person writes, learned at their request — the assistant's turn, or their
    # click through the assists' door — on the config it is handed (ADR-383).
    "domains/agents/emails/writing_style.py": SpendRoad.TURN,
    "domains/agents/emails/digest.py": SpendRoad.TURN,
    "domains/agents/emails/attachment_content.py": SpendRoad.TURN,
    # OCR rides its caller's config: in a turn, the turn's tracker; out of turn, the capture
    # ``rag_spaces/ocr_accounting.py`` opens and bills through the out-of-turn funnel (a space's
    # indexing, an attachment's upload), as the turn's tracker would.
    "domains/document_ocr/transcription.py": SpendRoad.TURN,
    # The optional image prompt rewrite, inside the image tool's turn (ADR-315).
    "domains/agents/image_generation/prompt_enhancement.py": SpendRoad.TURN,
    "domains/agents/tools/react_runner.py": SpendRoad.TURN,
    "domains/document_generation/service.py": SpendRoad.TURN,
    # The page writer, inside the tool's turn, on the document slot (ADR-370).
    "domains/interactive_pages/service.py": SpendRoad.TURN,
    "domains/interests/services/extraction_service.py": SpendRoad.TURN,
    "domains/voice/service.py": SpendRoad.TURN,
    # --- Out of turn, billed to the account that benefits ------------------
    "domains/agents/services/open_loop_extractor.py": SpendRoad.ACCOUNTED,
    "domains/briefing/llm.py": SpendRoad.ACCOUNTED,
    # The personal radio (ADR-324): a session's own TrackingContext, committed
    # after every production — the run's row is the live cost the player shows.
    # ``bound_call`` also serves the radio page's article translation
    # (``radio/articles.py``), which opens a TrackingContext of its own per reading.
    "domains/radio/adapters.py": SpendRoad.ACCOUNTED,
    # The two telephony syntheses spend through ONE usage record whose
    # tracking door lives in ``telephony/synthesis_usage.py`` (extracted in
    # lot 4 so the owner path never imports the third-party one).
    "domains/telephony/return_synthesis.py": SpendRoad.CALLER,
    # The relay synthesis of a DIRECT voice session (phone or browser, ADR-301)
    # spends through the same telephony usage door.
    "infrastructure/scheduler/voice_relay.py": SpendRoad.CALLER,
    "domains/user_mcp/description_generation.py": SpendRoad.ACCOUNTED,
    "infrastructure/scheduler/interest_subject_clustering.py": SpendRoad.ACCOUNTED,
    "infrastructure/scheduler/peer_message_delivery.py": SpendRoad.ACCOUNTED,
    # --- Spends through a caller that accounts for it ----------------------
    "domains/heartbeat/prompts.py": SpendRoad.CALLER,
    "domains/psyche/service.py": SpendRoad.CALLER,
    "infrastructure/scheduler/reminder_notification.py": SpendRoad.CALLER,
    "domains/interests/proactive_task.py": SpendRoad.CALLER,
    # A reflection's tokens travel with its content to the sweep that asked for
    # it — the interest sweep or the heartbeat's enrichment — and are billed
    # there, once: billed here as well, every reflection was charged twice
    # (ADR-263 amendment 2026-09-27).
    "domains/interests/services/content_sources/llm_reflection_source.py": SpendRoad.CALLER,
    "domains/journals/consolidation_service.py": SpendRoad.CALLER,
    "domains/journals/extraction_service.py": SpendRoad.CALLER,
    "domains/meetings/synthesis.py": SpendRoad.CALLER,
    "domains/meetings/template_resolution.py": SpendRoad.CALLER,
    "domains/meetings/transcript_rewrite.py": SpendRoad.CALLER,
    "domains/relations/debrief/llm.py": SpendRoad.CALLER,
    # What a click on a tool asks (ADR-372): one door bills every assist.
    "domains/tool_assists/llm.py": SpendRoad.CALLER,
    # The inbox analysis' sort and brief, their tokens recorded on the run's own accounting
    # (``out_of_turn_spend``, a ``TokenTrackingCallback`` the executor hands each call).
    "domains/mail_analysis/sort.py": SpendRoad.CALLER,
    "domains/mail_analysis/brief.py": SpendRoad.CALLER,
    # What a click of the Media section's AI asks (lot H): one door bills every click.
    "domains/media/ai/llm.py": SpendRoad.CALLER,
    # A ticket's contract check (lot 29b), its tokens recorded on the ticket's own run
    # (``out_of_turn_spend`` under the run id, a ``TokenTrackingCallback`` handed to the call).
    "domains/workboard/contract_judge.py": SpendRoad.CALLER,
    # --- The instance pays; no account may be charged for it ---------------
    "domains/diagnostics/diagnosis.py": SpendRoad.INSTANCE,
    "domains/notifications/broadcast_service.py": SpendRoad.INSTANCE,
    "domains/personalities/translation_service.py": SpendRoad.INSTANCE,
    "domains/skills/description_translation.py": SpendRoad.INSTANCE,
    "infrastructure/llm/evaluation_pipeline.py": SpendRoad.INSTANCE,
}

#: Why each instance-road module has no account to bill. Choosing this road
#: skips per-account accounting entirely, so it must be argued rather than
#: defaulted to: a module placed here by mistake spends a person's quota
#: allowance without ever touching their counters.
INSTANCE_ROAD_REASONS: dict[str, str] = {
    "domains/diagnostics/diagnosis.py": (
        "Self-diagnosis reads the instance's own incidents from a scheduler "
        "tick. It serves the operator, runs for no account, and would bill an "
        "arbitrary user if it were attached to one."
    ),
    "domains/notifications/broadcast_service.py": (
        "A broadcast is translated ONCE for a message sent to everyone. "
        "Charging the translation to a recipient would pick a payer at random "
        "among people who did not ask for it."
    ),
    "domains/personalities/translation_service.py": (
        "Personalities are instance-wide catalogue content an administrator "
        "edits; their translations belong to the deployment, not to whoever "
        "happens to select one afterwards."
    ),
    "domains/skills/description_translation.py": (
        "A skill description is translated when the skill is created or "
        "edited, for every future reader in every language — the same "
        "catalogue argument as personalities."
    ),
    "infrastructure/llm/evaluation_pipeline.py": (
        "The retrieval-evaluation harness measures the deployment's own "
        "quality on demand; its runs answer an operator's question and belong "
        "to no account's usage."
    ),
}

#: ``INSTANCE`` modules that record their spend but do NOT ask the ceiling
#: first, and the reason. Four of the five ask (``is_instance_spend_blocked``);
#: the fifth was simply an omission until this table made the asymmetry
#: visible — a road that records without asking spends past an exhausted
#: ceiling, which is half a ledger.
#:
#: An entry here is an argument, never a convenience: it must say why the
#: caller cannot skip its call.
INSTANCE_GATE_EXEMPT: dict[str, str] = {
    "infrastructure/llm/evaluation_pipeline.py": (
        "An evaluator must produce a measurement or fail; it has no empty "
        "answer to return. Skipping the call would hand back a fabricated "
        "score an operator would then read as real — worse than the spend it "
        "saves. It records what it costs, so the ledger stays exact and the "
        "next run is refused by whoever reads it."
    ),
}

#: For each ``CALLER`` module, the module that actually accounts for its spend.
#: Named rather than implied, so the road graph terminates on a real road: a
#: caller nobody names is indistinguishable from a spend nobody records.
CALLER_ROAD_ACCOUNTANTS: dict[str, str] = {
    "domains/training/invoke.py": "domains/training/runner.py",
    "domains/focus/coach.py": "domains/focus/runner.py",
    "domains/writing/assist_model.py": "domains/writing/assist_runner.py",
    "infrastructure/proactive/discussion_llm.py": "infrastructure/proactive/tracking.py",
    "domains/heartbeat/prompts.py": "domains/heartbeat/billing.py",
    "domains/psyche/service.py": "domains/psyche/billing.py",
    "infrastructure/scheduler/reminder_notification.py": (
        "infrastructure/scheduler/reminder_billing.py"
    ),
    "domains/interests/proactive_task.py": "infrastructure/proactive/runner.py",
    "domains/interests/services/content_sources/llm_reflection_source.py": (
        "infrastructure/proactive/runner.py"
    ),
    "domains/journals/consolidation_service.py": "domains/journals/billing.py",
    "domains/journals/extraction_service.py": "domains/journals/billing.py",
    "domains/meetings/synthesis.py": "infrastructure/proactive/tracking.py",
    "domains/meetings/template_resolution.py": "infrastructure/proactive/tracking.py",
    "domains/meetings/transcript_rewrite.py": "infrastructure/proactive/tracking.py",
    "domains/relations/debrief/llm.py": "domains/relations/debrief/service.py",
    "domains/tool_assists/llm.py": "infrastructure/proactive/tracking.py",
    "domains/media/ai/llm.py": "infrastructure/proactive/tracking.py",
    "domains/mail_analysis/sort.py": "infrastructure/scheduler/mail_analysis_runs.py",
    "domains/mail_analysis/brief.py": "infrastructure/scheduler/mail_analysis_runs.py",
    "domains/workboard/contract_judge.py": "infrastructure/scheduler/workboard_contract.py",
    "domains/telephony/return_synthesis.py": "domains/telephony/synthesis_usage.py",
    "infrastructure/scheduler/voice_relay.py": "domains/telephony/synthesis_usage.py",
}


__all__ = [
    "CALLER_ROAD_ACCOUNTANTS",
    "INSTANCE_GATE_EXEMPT",
    "INSTANCE_ROAD_REASONS",
    "LLM_SPEND_ROADS",
    "SpendRoad",
]
