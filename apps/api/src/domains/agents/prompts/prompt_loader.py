"""Load versioned prompt files with integrity validation and bounded caching.

Prompt text comes from one file; missing names/versions are errors (ADR-284).
Available versions are discovered from the on-disk version directories.
"""

import hashlib
import re
from contextlib import suppress
from functools import lru_cache
from pathlib import Path
from typing import Literal

import structlog

logger = structlog.get_logger(__name__)

# Base directory for prompts
PROMPTS_DIR = Path(__file__).parent  # holds the version directories (v1/, ...)


def _get_available_versions() -> set[str]:
    """
    Dynamically detect available prompt versions from filesystem.

    Returns:
        Set of version strings (e.g., {"v1", "v2", "v3", ...})

    Note:
        - Scans PROMPTS_DIR for subdirectories matching pattern "v[0-9]+"
        - Called once at module import to populate PromptVersion type
        - Prevents critical bug where Literal["v1", "v2", "v3"] blocks v4+
    """
    if not PROMPTS_DIR.exists():
        logger.warning("prompts_directory_not_found", path=str(PROMPTS_DIR))
        return {"v1"}  # Fallback to v1 only

    versions = set()
    version_pattern = re.compile(r"^v\d+$")

    for item in PROMPTS_DIR.iterdir():
        if item.is_dir() and version_pattern.match(item.name):
            versions.add(item.name)

    if not versions:
        logger.warning("no_version_directories_found", fallback="v1")
        return {"v1"}

    logger.debug("detected_prompt_versions", versions=sorted(versions))
    return versions


# Dynamically detect available versions (populated at module import)
_AVAILABLE_VERSIONS = _get_available_versions()

# Version type alias - DYNAMIC to prevent v4+ blocking bug
# Before fix: Literal["v1", "v2", "v3"] blocked v8 from loading
# After fix: Automatically includes all versions found in filesystem
PromptVersion = str  # Accept any version string, validated at runtime

# Prompt name type alias.
# Kept in sync with the actual v1/*.txt files by the completeness test
# tests/unit/domains/agents/prompts/test_prompt_name_literal_sync.py —
# an entry without a file (or a file without an entry) fails CI.
PromptName = Literal[
    "devops_inspect_task_prompt",
    "devops_act_task_prompt",
    "structured_output_json_directive",
    "language_partner_prompt",
    "language_coach_prompt",
    "language_help_prompt",
    "language_live_prompt",
    "language_situations",
    "language_levels",
    "language_variants",
    "language_cast",
    "language_card_prompt",
    "language_drill_prompt",
    "language_drill_grading_prompt",
    "language_session_rules",
    "language_acoustic_terms",
    "theatre_actor_prompt",
    "theatre_research_prompt",
    "theatre_live_prompt",
    "theatre_opening_signal",
    "theatre_feedback_prompt",
    "theatre_scenarios",
    "training_history_lines",
    "world_message_translator_prompt",
    "world_companion_remarks_prompt",
    "world_companion_places",
    "focus_coach_prompt",
    "writing_assist_prompt",
    "news_translation_prompt",
    "news_assist_prompt",
    "news_assist_forms",
    "news_factcheck_claims_prompt",
    "news_factcheck_verdicts_prompt",
    "news_factcheck_sources",
    "news_factcheck_reflexes",
    "jev_news_conditions",
    "jev_news_condition_rules",
    "writing_assist_lines",
    "writing_operation_lines",
    "writing_chart_prompt",
    "world_public_translator_prompt",
    "application_draft_modifier_prompt",
    "card_composition_context",
    "jev_consultation_question",
    "jev_consultation_steering_question",
    "jev_hitl_exclusion_question",
    "jev_hitl_reference_scope_question",
    "jev_memory_reference_presence_question",
    "jev_memory_pin_question",
    "jev_memory_in_mind_question",
    "jev_story_repeat_question",
    "jev_psyche_appraisal_questions",
    "jev_passage_answers_question",
    "jev_passage_useful_question",
    "jev_parameter_kind_question",
    "jev_email_category_question",
    "jev_email_priority_question",
    "jev_email_reply_expected_question",
    "jev_event_category_question",
    "jev_execution_mode_computed_question",
    "jev_execution_mode_cross_check_question",
    "jev_execution_mode_open_ended_question",
    "jev_execution_mode_named_in_text_question",
    "jev_hitl_rejection_question",
    "jev_radio_question",
    "response_system_prompt_base",
    "response_plan_rejection_notice",
    "response_context_sections",
    "answer_media_lines",
    "response_prompt_lines",
    "hitl_item_filter_prompt",
    "smart_planner_prompt_lines",
    "smart_planner_mcp_format_reference_prompt",
    "heartbeat_decision_user_prompt",
    "heartbeat_decision_work_user_prompt",
    "heartbeat_work_task_prompt",
    "heartbeat_verified_facts_prompt",
    "heartbeat_prompt_lines",
    "perplexity_tool_lines",
    "journal_consolidation_lines",
    "journal_portrait_source_lines",
    # The journal block a turn reads: its header and what its labels mean (J4).
    "journal_context_lines",
    "semantic_validator_lines",
    "hitl_draft_modifier_lines",
    # What the modifier is told of a draft held to its own tool's rules (ADR-132, 2026-12-10).
    "hitl_draft_edit_contexts",
    "interest_extraction_lines",
    "rag_context_format",
    "react_truncation_directive",
    "react_computation_prompt",
    # ADR-298: the network section of <Computation>, rendered only under an
    # offer, and its one-line scaffolds (hosts, carriers, the unknown-host rule).
    "react_computation_network_prompt",
    "react_computation_lines",
    # ADR-367: context blocks only the ReAct loop reads (the designated items).
    "react_context_lines",
    # External access (spec 2026-11-29 §8): how an answer reaches a person's own device.
    "answer_surface_lines",
    # ADR-335 / ADR-284: the <ApplicationSettings> rules, rendered only when a
    # tool of the settings catalogue is bound for the turn.
    "react_settings_prompt",
    # ADR-327 lot 3: the skill runner's network line (offline, or the reachable hosts).
    "skill_command_network_lines",
    # ADR-310: what a recovery pass tells the model after its draft declared gaps.
    "react_recovery_directive",
    # ADR-385: the person's note, read by the loop while it works on the answer.
    "react_turn_note_lines",
    # ADR-386: what a routine started by signed calls is shown of those calls.
    "routine_webhook_lines",
    # ADR-387: what a routine watching a web page is shown of that page.
    "page_watch_lines",
    # ADR-387 amendment 2026-11-30: what every run started by its routine's own
    # trigger reads before the note (its watch already runs).
    "routine_trigger_lines",
    "requested_outcome_directive",
    "requested_outcomes_directive",
    "psyche_efficacy_directive",
    "runtime_failures_directive",
    "diagnostician_prompt",
    "response_directive_plan_rejection",
    "response_directive_draft_cancelled",
    "response_directive_plan_blocked",
    # ADR-263 §23: what a ReAct turn DID, read from the effect register.
    "response_directive_performed_actions",
    "hitl_classifier_prompt",
    "hitl_classifier_examples",
    # ADR-418 C4: whether the person's own message dispenses THIS act from its card.
    "act_message_waiver_prompt",
    "act_message_waiver_acts",
    "reminder_prompt",
    "reminder_origin_once",
    "reminder_origin_recurring",
    # A copy the person postponed when it rang (ADR-268 amendment 2026-11-16)
    "reminder_origin_postponed",
    # Live mode (ADR-299)
    "live_system_prompt",
    "live_lines",
    "live_tone_lines",
    "live_direct_system_prompt",
    "live_direct_lines",
    # Voice sessions (ADR-301): the delegation block every voice mandate composes
    "voice_delegation_block",
    # ... and the personality block, its order of precedence (ADR-373)
    "voice_personality_block",
    # Email content generation
    "email_content_generation_prompt",
    "email_subject_generation_prompt",
    # The reply a mailbox draft holds, written from the received e-mail (ADR-344)
    "mailbox_reply_draft_prompt",
    "sms_content_prompt",
    # How the person writes, learned from their sent mail, and the block the writers read (ADR-383)
    "writing_style_profile_prompt",
    "writing_style_lines",
    # A text the agent drafted itself, handed to the writer as what to say (ADR-383)
    "email_authorship_lines",
    # Fallback and HITL
    "fallback_response_prompt",
    "hitl_draft_critique_fallback_prompt",
    "hitl_draft_critique_prompt",
    "hitl_question_generator_prompt",
    "hitl_plan_approval_question_prompt",
    "draft_modifier_prompt",
    # Context instructions
    "context_reference_instructions_prompt",
    # Default personality
    "default_personality_prompt",
    # Interest learning system
    "interest_extraction_prompt",
    "interest_content_prompt",
    # Scaffolds of the notification's material (ADR-407): `key|template` lines
    "interest_content_lines",
    # The conversation a proactive notification opens from, as every writer reads it
    # (ADR-407, the interest and heartbeat notifications): `key|template` lines
    "recent_exchanges_lines",
    "interest_subject_clustering_prompt",
    # Browser control (evolution F7 — Playwright)
    "browser_agent_prompt",
    "browser_scratchpad_rule",
    "browser_scratchpad_example",
    # Heartbeat autonome (proactive notifications)
    "heartbeat_decision_prompt",
    "heartbeat_message_prompt",
    # The heartbeat's work (2026-12-26): the decision that knows a work follows, and the
    # loop that works and writes (Heartbeat Message (ReAct))
    "heartbeat_decision_work_prompt",
    "heartbeat_work_prompt",
    "discussion_context_prompt",
    "discussion_decision_prompt",
    "discussion_message_prompt",
    "discussion_rules_prompt",
    "discussion_control_lines",
    # The source adapters' evidence frames and usage nuances (ADR-284)
    "discussion_evidence_lines",
    # Who the person is, as every model call about them is told (ADR-412)
    "owner_identity_lines",
    # What a person did in their private workspaces (Focus, Theatre): how many, how
    # long, under which titles — ONE rendering for every surface (ADR-392 amendment)
    "private_sessions_lines",
    # The FRESH line a push-driven wake opens its decision context with (ADR-261)
    "heartbeat_wake_fresh_prompt",
    "moment_fresh_prompt",
    # What each kind of moment says it is and how it is treated (ADR-281, 2026-12-12)
    "moment_kind_lines",
    "peer_message_delivery_prompt",
    "peer_message_delivery_request",
    "effect_gate_messages",
    # MCP domain description generation
    "mcp_description_prompt",
    # Admin broadcast translation
    "broadcast_translation_prompt",
    # Personality title/description translation (admin UI)
    "personality_translation_prompt",
    # The person's message as the turn reads it: a reply's quoted message after the
    # words (orchestration/person_message, ADR-381 amendment 2026-12-11)
    "person_message_lines",
    # Skills system
    "skill_catalogue_lines",
    "skill_description_translation_prompt",
    "skill_react_agent_prompt",
    "skill_runner_lines",
    "skill_contract_prefix_prompt",
    # Context compaction (F4)
    "compaction_prompt",
    "compaction_identifier_lines",
    # App self-knowledge (System RAG Spaces)
    "app_identity_prompt",
    # Personal Journals (Carnets de Bord)
    "journal_introspection_prompt",
    "journal_consolidation_prompt",
    # The consolidation's cold review of what was said: placed in the prompt above only
    # when the pass may note something (ADR-079 amendment 2026-12-22).
    "journal_cold_review_step",
    "journal_analyst_persona",
    "journal_self_eval_directives_section",
    # ADR-062: Initiative Phase + MCP ReAct
    "initiative_prompt",
    # ADR-062 amendment 2026-12-26: the follow-up chips, written beside the answer
    "initiative_followups_prompt",
    # ADR-062 amendment 2026-12-26 (b): asked only in a turn some provider category is unserved
    "initiative_suggestion_category",
    # Response-node system-prompt scaffolding (proactive suggestions / ReAct findings)
    "initiative_suggestion_directive",
    "proactive_findings_directive",
    "mcp_react_agent_prompt",
    # An iterative MCP task's confirmation line and code-written record (spec D5, D6).
    "mcp_sub_loop_lines",
    # A browsing task that goes on after the person's answer (ADR-059 amendment (k)).
    "browser_handover_lines",
    "browser_journey_lines",
    # What a call the person's answer did not resume tells the model (ADR-059 (k)).
    "call_resume_lines",
    # The plan's steps left unrun because an act they needed did not happen (spec D7).
    "response_directive_held_not_run",
    # A page the browser handed to the person: the card under the answer (ADR-403).
    # ADR-070: ReAct Execution Mode
    "react_agent_prompt",
    # The written reasoning of the two tool loops, asked for where the slot's
    # model may be asked (ADR-310 amendment 2026-12-22)
    "react_scratchpad_rule",
    "react_scratchpad_example",
    "scratchpad_lines",
    # ADR-083: Sub-Agent Delegation as Parameterized ReAct Loop
    # (the legacy "subagent_synthesis_prompt" was removed in Phase 2 cleanup
    # along with the bespoke SubAgentExecutor pipeline.)
    "subagent_react_prompt",
    # The closing pass every ReAct sub-loop ends on when its budget runs out.
    "react_runner_closing_prompt",
    "react_runner_closing_lines",
    # Long-term Memory (psychological profiling)
    "memory_extraction_prompt",
    "memory_extraction_personality_addon",
    "open_loop_extraction_prompt",
    "open_loop_extraction_input",
    "memory_reference_extraction_prompt",
    "memory_reference_resolution_prompt",
    # Memory injection scaffolding (psychological-profile behavioral directives).
    # The danger directive's header is a SENTINEL matched literally by
    # response_system_prompt_base.txt — kept in sync by a dedicated test.
    "memory_danger_directive",
    "memory_continuity_directive",
    "memory_normal_directive",
    "memory_profile_template",
    "memory_profile_section_headers",
    # Mentioned-peer context injection (local CRM facts about a connected user
    # named in the turn). Scoped by the user's own 360° selection.
    "peer_context_template",
    "peer_context_section_headers",
    "relation_debrief_prompt",
    "relation_debrief_context_template",
    "relation_debrief_context_sections",
    # Pipeline intelligence (analysis, planning, validation)
    "query_analyzer_prompt",
    "smart_planner_prompt",
    "smart_planner_subagent_delegation_prompt",
    "planner_multi_domain_section",
    "for_each_directive_prompt",
    "semantic_validator_prompt",
    "semantic_pivot_prompt",
    # Per-turn expressivity annotation (ADR-253)
    "expressivity_tone_instruction",
    # A routine told to notify only when something is new (ADR-265 amendment c)
    "routine_nothing_new_instruction",
    # Where every declaration an answer appends goes (ADR-253 amendment 2026-12-13)
    "answer_declarations_placement",
    # Psyche Engine (self-report, summary, usage directive)
    "psyche_self_report_instruction",
    "psyche_summary_prompt",
    "psyche_usage_directive",
    "psyche_usage_directive_light",
    "psyche_embodied_frame",
    "psyche_embodied_lines",
    "psyche_legacy_compact_prompt",
    "psyche_embodied_faint",
    "psyche_embodied_proactive",
    # Rich HTML response formatting, optionally followed by selected data cards.
    "html_response_directive",
    "html_cards_response_directive",
    # Health Metrics — assistant agent (v1.17.2)
    # Agentic telephony (ADR-127) — LIA-side domain agent prompt, plus the
    # ElevenLabs voice-agent and return-synthesis prompts. The two vendor-side
    # prompts are LOADED by telephony/prompts/loader.py (path-based read of
    # this store — no agents import, so the T2 cycle stays broken).
    "telephony_agent_system_prompt",
    "telephony_synthesis_prompt",
    # Owner and verification mandates (lot 2): rendered server-side by
    # telephony/mandates.py into the per-call override.
    "telephony_self_call_system_prompt",
    # The owner mandate in Live mode (ADR-301): the same frame around the
    # voice sessions' shared delegation block.
    "telephony_self_live_system_prompt",
    "telephony_verification_prompt",
    "telephony_self_call_relay_prompt",
    "telephony_self_call_lines",
    # What the four phone prompts say of the SYSTEM tools the vendor's agent
    # holds (ADR-393), rendered by telephony/agent_toolbox.py.
    "telephony_agent_toolbox_lines",
    "voice_relay_lines",
    # Live read-only tools during an owner call (lot 7): the vendor-facing
    # description of each tool, and what a lookup answers besides its data.
    "telephony_live_tools",
    "telephony_live_tool_lines",
    # Today Dashboard — Briefing (greeting + synthesis)
    "briefing_greeting_prompt",
    "briefing_synthesis_prompt",
    # Agentic telephony prompts moved to the telephony domain (telephony/prompts/,
    # loaded via telephony.prompts.loader) to break the agents↔telephony cycle (T2).
    # Voice comment (TTS post-response narrative aside)
    "voice_comment_prompt",
    # What a tool turn's comment is told about its results: the line saying they
    # are the written answer's selection, read by agents/services/streaming/voice_scope.py.
    "voice_comment_context_lines",
    # The expressive-cue block a speaking engine plays (ADR-345): its one-line
    # scaffolds, read by voice/cue_prompt.py through parse_prompt_sections.
    "voice_expressive_cues_lines",
    # Document generation — dedicated whole-document writer (ADR-226): the common
    # rules, one file per content family, and the one-line scaffolds, read by path
    # in `document_generation/prompts.py`.
    "document_generation_prompt",
    "document_generation_tabular_prompt",
    "document_generation_sectioned_prompt",
    "document_generation_slides_prompt",
    "document_generation_lines",
    "document_generation_data_prompt",
    # Interactive pages (ADR-370), read by path in `interactive_pages/prompts.py`:
    # the writer's prompt, and the one-line scaffolds of its map sources.
    "interactive_page_prompt",
    "interactive_page_lines",
    "interactive_page_data_prompt",
    "interactive_page_run_lines",
    "email_digest_prompt",
    # What LIA writes from the Tools (ADR-372): the words stay data below the marker.
    "tool_assist_rewrite_prompt",
    "tool_assist_translate_prompt",
    "tool_assist_write_prompt",
    "tool_assist_event_prompt",
    "tool_assist_task_prompt",
    "tool_assist_steps_prompt",
    "tool_assist_file_prompt",
    "tool_assist_conversation_prompt",
    "tool_assist_search_prompt",
    "tool_assist_filter_prompt",
    "tool_assist_contact_prompt",
    "tool_assist_card_prompt",
    "tool_assist_contact_words_prompt",
    "tool_assist_passage_prompt",
    "tool_assist_memory_prompt",
    "tool_assist_research_prompt",
    "tool_assist_record_prompt",
    "tool_assist_lines",
    # Image prompt enhancement — an optional rewrite before the image model (ADR-315)
    "image_prompt_enhancement_prompt",
    # One mail attachment read by the vision slot (image, scanned PDF).
    "email_attachment_vision_prompt",
    "email_attachment_vision_lines",
    # A page of a document whose words are pictures, transcribed by the document_ocr slot, and the
    # lines the reading door writes where words could not be read (ADR-400) — READ through the
    # central store (`core.prompt_store`) by document_ocr/ and rag_spaces/.
    "document_ocr_prompt",
    "document_reading_lines",
    # A set of documents transcribed into ONE record type by the document_extraction slot:
    # the decision of the type, the transcription of one document, the rule a repair adds
    # and their one-line scaffolds — READ through the central store by rag_spaces/datasets/.
    "document_dataset_type_prompt",
    "document_dataset_transcription_prompt",
    "document_dataset_repair_note",
    "document_dataset_lines",
    # The inbox analysis of the Tools — LOADED by mail_analysis/ through a path-based read
    # of this store (no agents import: the assistant's tools read the analysis).
    "mail_analysis_sort",
    "mail_analysis_brief",
    "mail_analysis_lines",
    # The Media section's AI (lot H) — LOADED by media/ai/ through a path-based read of this
    # store (no agents import: the assistant's Media tools import the media domain).
    "media_tonight",
    "media_search",
    "media_why",
    "media_why_sites",
    "media_translate",
    # Meeting minutes synthesis (ADR-258) — LOADED by meetings/prompts.py (path-based
    # read of this store, no agents import — same cycle break as telephony/documents).
    "meeting_synthesis_prompt",
    "meeting_condense_prompt",
    # Template library (ADR-259): automatic template choice and part-by-part rewrite.
    "meeting_template_selection_prompt",
    "meeting_template_selection_context",
    "meeting_jev_selection_prompt",
    "meeting_transcript_rewrite_prompt",
    # Workboard (ADR-276): the brief a ticket becomes when LIA runs it alone,
    # plus the fragments the ticket's own shape switches on. READ BY PATH from
    # `workboard/brief.py` (`core.prompt_store`), never through this loader:
    # lot 3 makes `agents` import `workboard`, so the edge back would be a
    # cycle — the same break as meetings, telephony and documents.
    "workboard_ticket_brief_prompt",
    "workboard_brief_description",
    "workboard_brief_notes",
    "workboard_brief_approved_action",
    "workboard_brief_parent_step",
    "workboard_brief_substeps",
    "workboard_brief_handoff",
    "workboard_brief_contract",
    "workboard_brief_contract_review",
    "workboard_brief_contract_lines",
    # The check of a ticket's contract after a run (lot 29b): read by path from
    # `workboard/contract_judge.py`, like the brief.
    "workboard_contract_judge_prompt",
    "workboard_contract_judge_lines",
    # What a model reads of a notice told to an administrator about another account's
    # ticket (ADR-276 amendment 2026-12-24): read by path from `workboard/notifications.py`.
    "workboard_notice_lines",
    # Personal radio (ADR-324): READ BY PATH from `radio/prompting.py` and
    # `radio/delivery.py` (`core.prompt_store`), like every domain outside agents.
    "radio_writer_prompt",
    "radio_analyst_prompt",
    "radio_verifier_prompt",
    "radio_editorial_policy",
    "radio_translator_prompt",
    "radio_delivery_lines",
    # The writer's rule on a vocal reaction opening a line (ADR-324 decision 45),
    # read by radio/prompting.py through parse_prompt_sections.
    "radio_reaction_lines",
    # A lived-in account's holder (spec 2026-12-22): its charter, loaded here by the
    # sub-loop that runs it and READ BY PATH from `resident/charter.py` with the lines
    # of its gestures and of what they answer (`core.prompt_store`).
    "resident_charter",
    "resident_gesture_lines",
    "resident_result_lines",
    "resident_wake_lines",
]


class PromptLoadError(Exception):
    """Raised when prompt loading fails."""

    pass


class PromptIntegrityError(Exception):
    """Raised when prompt hash validation fails."""

    pass


def calculate_prompt_hash(content: str) -> str:
    """
    Calculate SHA256 hash of prompt content for integrity validation.

    Args:
        content: Prompt text content

    Returns:
        Hexadecimal SHA256 hash string

    Example:
        >>> content = "You are an agent..."
        >>> hash_value = calculate_prompt_hash(content)
        >>> len(hash_value)
        64
    """
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


# 256, not 32: `prompts/v1/` holds well over a hundred files and a single turn touches the
# router, the analyzer, the planner, the validator, the response scaffolding and
# every injected block. Below the working set the LRU evicts, and the next miss
# is a SYNCHRONOUS `read_text` inside a coroutine — disk I/O on the event loop
# that carries the SSE stream. Prompts are immutable at runtime and weigh a few
# KB each, so the whole corpus costs under a megabyte to never re-read.
@lru_cache(maxsize=256)
def load_prompt(
    name: PromptName,
    version: PromptVersion = "v1",
    validate_hash: bool = False,
    expected_hash: str | None = None,
) -> str:
    """
    Load a versioned prompt from file with optional hash validation.

    Optimizations (Phase 3.2.9):
    - LRU cache (maxsize=256, sized above the corpus) for prompt reuse across requests
    - Reduces disk I/O from ~1000s reads/min to ~10 reads at startup
    - Cache key: (name, version, validate_hash, expected_hash)

    Args:
        name: Prompt filename (without .txt extension)
        version: Prompt version (default: "v1")
        validate_hash: Whether to validate prompt integrity with hash (default: False)
        expected_hash: Expected SHA256 hash for validation (required if validate_hash=True)

    Returns:
        Prompt content as string

    Raises:
        PromptLoadError: If prompt file not found or cannot be read
        PromptIntegrityError: If hash validation fails
        ValueError: If version is not available in filesystem

    Example:
        >>> # Basic loading (cached after first call)
        >>> prompt = load_prompt("router_system_prompt")
        >>> print(prompt[:50])
        Tu es un routeur intelligent...

        >>> # With hash validation
        >>> prompt = load_prompt(
        ...     "router_system_prompt",
        ...     validate_hash=True,
        ...     expected_hash="abc123..."
        ... )

    Note:
        - Hash validation is recommended in production to detect unauthorized modifications
        - Cache is in-memory and cleared on process restart (prompts reloaded from disk)
        - maxsize=256 covers all prompts × versions with room for growth
        - Version is validated at runtime against available versions in filesystem
    """
    # Validate version exists (runtime check to prevent silent fallback bugs)
    if version not in _AVAILABLE_VERSIONS:
        available_list = ", ".join(sorted(_AVAILABLE_VERSIONS))
        msg = (
            f"Prompt version '{version}' not found in filesystem. "
            f"Available versions: {available_list}. "
            f"Check PROMPTS_DIR has subdirectory: {PROMPTS_DIR / version}"
        )
        logger.error(msg)
        raise ValueError(msg)

    # Construct file path
    prompt_file = PROMPTS_DIR / version / f"{name}.txt"

    # Check if file exists
    if not prompt_file.exists():
        msg = f"Prompt file not found: {prompt_file}"
        logger.error(msg)
        raise PromptLoadError(msg)

    try:
        # Load prompt content
        content = prompt_file.read_text(encoding="utf-8")
    except Exception as e:
        msg = f"Failed to read prompt file {prompt_file}: {e}"
        logger.error(msg)
        raise PromptLoadError(msg) from e

    # Validate hash if requested
    if validate_hash:
        if expected_hash is None:
            msg = "validate_hash=True requires expected_hash parameter"
            logger.error(msg)
            raise ValueError(msg)

        actual_hash = calculate_prompt_hash(content)
        if actual_hash != expected_hash:
            msg = (
                f"Prompt integrity validation failed for {name} v{version}\n"
                f"Expected: {expected_hash}\n"
                f"Actual:   {actual_hash}\n"
                f"This may indicate unauthorized modification or version mismatch."
            )
            logger.error(msg)
            raise PromptIntegrityError(msg)

        logger.info(
            "prompt_integrity_validated",
            prompt_name=name,
            version=version,
            hash=actual_hash[:8],
        )

    # Dashboard 15: prompt version usage counter (Langfuse-adjacent analytics)
    with suppress(Exception):
        from src.infrastructure.observability.metrics_langfuse import (
            langfuse_prompt_version_usage,
        )

        langfuse_prompt_version_usage.labels(prompt_id=name, version=version).inc()

    logger.debug("loaded_prompt", name=name, version=version, chars=len(content))
    return content


def get_available_versions() -> list[str]:
    """
    Get list of all available prompt versions.

    Returns:
        Sorted list of version strings (e.g., ["v1", "v2", "v3", ...])

    Example:
        >>> versions = get_available_versions()
        >>> print(versions)
        ['v1', 'v2', 'v3', 'v4', 'v5', 'v6', 'v7', 'v8']

    Note:
        This is useful for debugging and configuration validation.
        Called automatically at module import to populate _AVAILABLE_VERSIONS.
    """
    return sorted(_AVAILABLE_VERSIONS, key=lambda v: int(v[1:]) if v[1:].isdigit() else 0)


def list_available_prompts(version: PromptVersion = "v1") -> list[str]:
    """
    List all available prompts for a given version.

    Args:
        version: Prompt version (default: "v1")

    Returns:
        List of prompt names (without .txt extension)

    Raises:
        ValueError: If version is not available

    Example:
        >>> prompts = list_available_prompts("v1")
        >>> print(prompts)
        ['router_system_prompt', 'response_system_prompt', 'browser_agent_prompt']
    """
    # Validate version exists
    if version not in _AVAILABLE_VERSIONS:
        available_list = ", ".join(sorted(_AVAILABLE_VERSIONS))
        raise ValueError(f"Version '{version}' not found. Available versions: {available_list}")

    version_dir = PROMPTS_DIR / version

    if not version_dir.exists():
        logger.warning("version_directory_not_found", path=str(version_dir))
        return []

    prompt_files = version_dir.glob("*.txt")
    return sorted([f.stem for f in prompt_files])


def validate_all_prompts(
    version: PromptVersion = "v1", expected_hashes: dict[str, str] | None = None
) -> dict[str, str]:
    """
    Validate integrity of all prompts for a given version.

    Args:
        version: Prompt version (default: "v1")
        expected_hashes: Optional dict mapping prompt names to expected hashes

    Returns:
        Dictionary mapping prompt names to their actual hashes

    Raises:
        PromptIntegrityError: If any hash validation fails

    Example:
        >>> expected = {
        ...     "router_system_prompt": "abc123...",
        ...     "response_system_prompt_base": "def456...",
        ... }
        >>> actual = validate_all_prompts("v1", expected)
        >>> print(actual)
        {'router_system_prompt': 'abc123...', 'response_system_prompt_base': 'def456...'}
    """
    prompts = list_available_prompts(version)
    actual_hashes = {}

    for prompt_name in prompts:
        try:
            # Type assertion: prompt_name comes from list_available_prompts which scans actual files
            content = load_prompt(prompt_name, version)
            actual_hash = calculate_prompt_hash(content)
            actual_hashes[prompt_name] = actual_hash

            # Validate if expected hash provided
            if expected_hashes and prompt_name in expected_hashes:
                expected = expected_hashes[prompt_name]
                if actual_hash != expected:
                    raise PromptIntegrityError(
                        f"Hash mismatch for {prompt_name}: expected {expected}, got {actual_hash}"
                    )
        except PromptLoadError as e:
            logger.error("failed_to_load_prompt", prompt_name=prompt_name, error=str(e))
            raise

    return actual_hashes


def get_prompt_metadata(name: PromptName, version: PromptVersion = "v1") -> dict[str, str | int]:
    """
    Get metadata about a prompt (size, hash, etc.).

    Args:
        name: Prompt filename (without .txt extension)
        version: Prompt version (default: "v1")

    Returns:
        Dictionary with metadata: name, version, size, hash, file_path

    Example:
        >>> metadata = get_prompt_metadata("router_system_prompt")
        >>> print(metadata)
        {
            'name': 'router_system_prompt',
            'version': 'v1',
            'size': 5421,
            'hash': 'abc123...',
            'file_path': '/path/to/prompts/v1/router_system_prompt.txt'
        }
    """
    content = load_prompt(name, version)
    prompt_hash = calculate_prompt_hash(content)
    prompt_file = PROMPTS_DIR / version / f"{name}.txt"

    return {
        "name": name,
        "version": version,
        "size": len(content),
        "hash": prompt_hash,
        "file_path": str(prompt_file),
    }


# Export public API
__all__ = [
    "PromptIntegrityError",
    "PromptLoadError",
    "PromptName",
    "PromptVersion",
    "calculate_prompt_hash",
    "get_available_versions",
    "get_prompt_metadata",
    "list_available_prompts",
    "load_prompt",
    "validate_all_prompts",
]


#: The marker the response prompt ends with. Whatever it says has to be the
#: last thing the model reads, so every optional block goes BEFORE it.
FINAL_REMINDER_MARKER = "### FINAL REMINDER ###"


def inject_before_final_reminder(prompt: str, block: str) -> str:
    """Place an optional instruction block ahead of the final reminder.

    Two callers had written this placement out by hand — the psyche self-report
    and, one commit later, the expressivity tone tag — and a third would have
    written it again. The rule is small but it is a rule: a block appended
    AFTER the final reminder silently demotes the reminder, and a prompt that
    happens to carry no reminder must still receive the block.

    Args:
        prompt: The assembled system prompt.
        block: The instruction block to insert.

    Returns:
        A new prompt with the block before the reminder, or appended when the
        prompt carries no reminder.
    """
    if FINAL_REMINDER_MARKER in prompt:
        return prompt.replace(FINAL_REMINDER_MARKER, block + "\n\n" + FINAL_REMINDER_MARKER)
    return prompt + "\n\n" + block
