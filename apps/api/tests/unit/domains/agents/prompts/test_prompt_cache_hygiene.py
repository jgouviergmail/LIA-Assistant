"""Prompt-cache hygiene guards for the versioned prompt templates.

The provider-agnostic caching contract (see docs and ``factory.py`` /
``responses_adapter.py``) rests on ONE convention: every system prompt that
embeds per-request dynamic content separates its static prefix from the
dynamic tail with the canonical ``DYNAMIC_CONTEXT_MARKER``. The infra layers
then handle provider specifics (Anthropic ``cache_control`` split, OpenAI
``prompt_cache_key``); implicit prefix caches (DeepSeek, Qwen, Gemini) benefit
from the stable prefix with no provider-specific code at all.

These guards are SHRINK-ONLY:
- a prompt listed in ``MARKER_REQUIRED`` must keep its marker (and every
  prompt carrying the marker must be listed — ``test_every_marked_prompt_is_required``);
- a prompt with a marker must not grow a new active placeholder before it
  (unless listed in ``ALLOWED_BEFORE_MARKER`` with a justification).
Add entries when adding prompts; never remove one to absorb a regression.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.core.constants import DYNAMIC_CONTEXT_MARKER
from src.domains.agents.prompts import get_smart_planner_prompt

pytestmark = [pytest.mark.unit]

PROMPTS_V1 = Path(__file__).parents[5] / "src" / "domains" / "agents" / "prompts" / "v1"

# str.format()-style active placeholder: single braces around an identifier.
# {{escaped}} braces and [[SENTINEL]] tokens do not match.
_PLACEHOLDER_RE = re.compile(r"(?<!\{)\{([a-zA-Z_][a-zA-Z0-9_]*)\}(?!\})")

# System prompts that embed per-request dynamic content and therefore MUST
# carry the canonical marker. Shrink-only: only ever add entries.
MARKER_REQUIRED: tuple[str, ...] = (
    # Pipeline core
    "smart_planner_prompt",
    "query_analyzer_prompt",
    "response_system_prompt_base",
    "semantic_validator_prompt",
    "compaction_prompt",
    # ReAct loops
    "react_agent_prompt",
    "subagent_react_prompt",
    "skill_react_agent_prompt",
    "mcp_react_agent_prompt",
    # HITL
    "hitl_classifier_prompt",
    # The waiver reader (ADR-418, C4): its rules first, the act and the message in the tail.
    "act_message_waiver_prompt",
    "hitl_draft_critique_prompt",
    "hitl_plan_approval_question_prompt",
    "hitl_question_generator_prompt",
    # Documents (ADR-274): the static craft rules first, the request in the tail
    "document_generation_prompt",
    # Interactive pages (ADR-370): the sandbox's rules first, the request in the tail
    "interactive_page_prompt",
    # Images (ADR-315): the prompting techniques first, the request in the tail
    "image_prompt_enhancement_prompt",
    # A set of documents transcribed into records: the rules first, the set's request and
    # extracts, then each document, in the tail
    "document_dataset_type_prompt",
    "document_dataset_transcription_prompt",
    # Mailbox drafts (ADR-344): the reply's rules first, the received e-mail in the tail
    "mailbox_reply_draft_prompt",
    "sms_content_prompt",
    # Writing style (ADR-383): the request first, the person's sent e-mails in the tail
    "writing_style_profile_prompt",
    # The Tools (ADR-372): the rules first, the person's words in the tail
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
    # Background intelligence
    "memory_extraction_prompt",
    "interest_extraction_prompt",
    # ADR-309: the rules and the analyst persona above, the turn's data below
    "journal_introspection_prompt",
    "initiative_prompt",
    # ADR-062 amendment 2026-12-26: the chips' rules above, the turn's data below
    "initiative_followups_prompt",
    "heartbeat_decision_prompt",
    "heartbeat_message_prompt",
    # The heartbeat's work (2026-12-26): the decision that knows a work follows, and the
    # loop's rules above, the person and the moment below.
    "heartbeat_decision_work_prompt",
    "heartbeat_work_prompt",
    # ADR-407: the writer's rules and examples above, the person and the
    # articles of this call below
    "interest_content_prompt",
    # The browser sub-agent (the <Context> tail pattern)
    "browser_agent_prompt",
    # Personal radio (ADR-324): the station, its contract and bounds first — one
    # prefix for every segment of a listener — the segment's data below.
    "radio_writer_prompt",
    "radio_analyst_prompt",
    "radio_verifier_prompt",
    "radio_translator_prompt",
    # The inbox analysis: one prefix for every mail of every reader, the mail below.
    "mail_analysis_sort",
    "mail_analysis_brief",
    # The Media section's AI (lot H): one prefix for every click of a deployment, the picks,
    # the work, the words or the text below.
    "media_tonight",
    "media_search",
    "media_why",
    "media_translate",
    # A ticket's contract check (lot 29b): one prefix for every check of a deployment,
    # the points, the acts and the answer below.
    "workboard_contract_judge_prompt",
    # Training (owner decision 2026-11-25): the calls a session repeats keep their
    # instructions and the session's scene above the marker, the conversation below.
    "theatre_actor_prompt",
    "language_partner_prompt",
    "language_help_prompt",
)

# Placeholders deliberately allowed BEFORE the marker, per prompt.
# Each entry fragments the cache prefix by that value — acceptable only when
# the value is stable across a user's consecutive requests (identity blocks).
ALLOWED_BEFORE_MARKER: dict[str, frozenset[str]] = {
    # Personality opens the prompt (identity-first design); stable per user.
    "response_system_prompt_base": frozenset({"personnalite", "user_language"}),
    # ``computation_block``: present iff the sandbox tool is bound AND switched
    # on — two values per deployment, both stable for the life of the switch.
    # ``settings_block``: present iff a tool of the settings catalogue is bound
    # (ADR-293 amendment 2026-10-12) — the same contract as ``computation_block``.
    # ``scratchpad_*``: whether the slot's model is asked to write its reasoning
    # (ADR-310 amendment 2026-12-22) — it changes only with the model an administrator
    # chooses, and no cached prefix is shared between two models anyway.
    "react_agent_prompt": frozenset(
        {
            "personnalite",
            "user_language",
            "computation_block",
            "settings_block",
            "scratchpad_rule",
            "scratchpad_example",
            "scratchpad_output",
        }
    ),
    # Brave API maxima — constants, invariant for a deployment (ADR-184: the
    # bound the tool enforces is the one the prompt publishes).
    "brave_agent_prompt": frozenset({"brave_web_max_count", "brave_news_max_count"}),
    # The browser loop's own budget (``tool_rounds_for`` of BROWSER_REACT_MAX_ITERATIONS):
    # one value per deployment, the bound the loop enforces (ADR-284), never per request.
    # ``scratchpad_*``: as in the ReAct loop's prompt, one text per model of the slot.
    # ``handover_*``: two texts, never one per request: the chat's, where a page can be handed
    # to the person and the takeover tool is bound, and the one of the surfaces where none can
    # (``browser_handover_policy``, ADR-284); the chat's prefix is the text it always read.
    "browser_agent_prompt": frozenset(
        {
            "browser_tool_rounds",
            "browser_consolidation_round",
            "scratchpad_rule",
            "scratchpad_example",
            "scratchpad_output",
            "handover_boundary",
            "handover_after_sign_in",
            "handover_tool",
            "handover_security",
            "handover_report",
        }
    ),
    # The bounds the parser holds a memory to: one value per deployment, read at
    # startup, never per request (ADR-184 amendment 2026-11-06).
    "memory_extraction_prompt": frozenset(
        {
            "memory_content_min_chars",
            "memory_content_max_chars",
            "memory_trigger_topic_max_chars",
            "memory_usage_nuance_max_chars",
        }
    ),
    # The count the assist cuts to: a constant, the same in every request (ADR-184).
    "tool_assist_steps_prompt": frozenset({"steps_max"}),
    # The bounds each draft is held to: constants, the same in every request (ADR-184; the
    # model-output bounds guard holds each to the validator's value).
    "tool_assist_event_prompt": frozenset({"description_max_chars"}),
    "tool_assist_task_prompt": frozenset({"notes_max_chars"}),
    "tool_assist_memory_prompt": frozenset({"trigger_topic_max_chars", "usage_nuance_max_chars"}),
    # The urgent window, the summary's bound and the things a mail may bring that the sort is
    # held to: constants, identical for every mail of a deployment (ADR-184: the bound
    # enforced is the bound published).
    "mail_analysis_sort": frozenset({"urgent_days", "summary_max_chars", "items_max"}),
    # The brief's bounds: constants too, identical for every mail of a deployment.
    "mail_analysis_brief": frozenset({"brief_max_chars", "actions_max"}),
    # The Media section's AI (lot H): each bound a constant, and the moments their start
    # times from the guide's own table — identical for every click of a deployment. The
    # origins (lot O) are the cinema's closed vocabulary, listed from its enum: the same
    # line for every request, so the file never holds a list the code could outgrow.
    "media_tonight": frozenset({"reason_max_chars"}),
    # « Why watch it » v2 (2026-12-05): its seven bounds, constants as well.
    "media_why": frozenset(
        {
            "why_pitch_chars",
            "why_points_max",
            "why_point_chars",
            "why_quote_chars",
            "why_career_chars",
            "why_tips_max",
            "why_tip_chars",
        }
    ),
    # Stream views and brands are registry vocabularies, identical across users and clicks.
    "media_search": frozenset(
        {"title_words_max_chars", "moments", "origins", "stream_views", "stream_platforms"}
    ),
    # The lengths a contract check's notes and question are cut to: constants, the same for
    # every check of a deployment (ADR-184: the bound the verdict enforces is the one stated).
    "workboard_contract_judge_prompt": frozenset({"evidence_max_chars", "question_max_chars"}),
    # Expert identity must be established up front; stable per delegated task type.
    # The bound tools and the round budget (ADR-083 amendment 2026-10-13 b) come
    # from the whitelist and a setting: identical for every request of a deployment.
    "subagent_react_prompt": frozenset({"expertise", "research_tools", "max_tool_rounds"}),
    # What the sandbox image holds (ADR-327 lot 2): rendered from a constant
    # declaration, identical for every request of a deployment.
    "skill_react_agent_prompt": frozenset({"sandbox_toolbox"}),
    # Server identity; low cardinality, stable per MCP server.
    "mcp_react_agent_prompt": frozenset({"server_name"}),
    # Personality block in the static header; stable per user.
    "hitl_draft_critique_prompt": frozenset({"personnalite"}),
    # Registry-derived, invariant at runtime for a given deployment.
    # `semantic_broad_batch` is settings-driven and equally invariant: it
    # replaced a hardcoded "20–50" that no tool bound could contradict
    # (production 2026-07-31). One value per deployment fragments nothing.
    # `choice_candidates_max` likewise (ADR-367 amendment): the settings' cap
    # on the options « which one? » offers, the count a lookup asks for.
    "smart_planner_prompt": frozenset(
        {"result_keys_list", "semantic_broad_batch", "choice_candidates_max"}
    ),
    # Settings-driven cap, invariant at runtime for a given deployment.
    "initiative_prompt": frozenset({"max_actions"}),
    # ``max_entry_chars``: the settings cap the output format publishes next to its
    # example, invariant for a deployment. ``analyst_persona``: a fixed text whose
    # only variable is the personality code, stable per user (ADR-309).
    "journal_introspection_prompt": frozenset({"max_entry_chars", "analyst_persona"}),
    # What the RENDERER enforces, the prompt publishes (ADR-184, ADR-274):
    # three settings and one value derived from the slot's max_tokens. All four
    # are invariant for a deployment — they change when an administrator edits
    # a setting, not between two requests — and they must sit NEXT TO the rules
    # they quantify, or a writer reads a rule whose number lives elsewhere.
    # The same rule for a page's ceiling (ADR-370): the setting read through the
    # slot's output budget, invariant for a deployment, beside the rule it bounds.
    # ``map_tile_sources``: the map sources the frame's policy allows, one setting
    # (``INTERACTIVE_PAGE_MAP_PROVIDERS``) read by the policy and by this list, so
    # it changes with a deployment and never between two requests.
    "interactive_page_prompt": frozenset({"max_page_kb", "map_tile_sources"}),
    # The family budgets moved to one file per family (2026-11-13), inserted
    # before the marker by ``document_generation/prompts.py`` and checked there.
    # ``chart_max_series``: the palette's size (``typography.CHART_MAX_SERIES``), a
    # constant of the code — invariant for every deployment — beside the rule it bounds.
    "document_generation_prompt": frozenset({"length_budget_words", "chart_max_series"}),
    # Personality block in the static header; stable per user.
    "heartbeat_message_prompt": frozenset({"personality_instruction"}),
    "heartbeat_work_prompt": frozenset({"personality_instruction"}),
    # The length the writer aims at (``INTEREST_MESSAGE_TARGET_WORDS``): a
    # setting, invariant for a deployment, beside the rule it quantifies
    # (ADR-184, ADR-407).
    "interest_content_prompt": frozenset({"target_words"}),
    # The bound the enhancement checks enforce, published next to the rule it
    # quantifies (ADR-184); a setting, invariant for a deployment (ADR-315).
    "image_prompt_enhancement_prompt": frozenset({"max_chars"}),
    # The record type and what the records serve are one SET's: every document of the
    # set is transcribed under the same prefix, which is what the cache is for.
    # ``repair_note`` has two values, a first pass and a repair: two prefixes per set.
    "document_dataset_transcription_prompt": frozenset({"record_type", "purpose", "repair_note"}),
    # The station's identity (name, language, personality) is one session's; the
    # listener's taste too, in two renderings (shown to a programme that chooses
    # news, withheld from the others); the bounds the verifier enforces are a
    # deployment's constants and settings (ADR-184). So a session's segments
    # share two prefixes — measured 2026-09-26, the taste below the marker was
    # re-sent uncached with every segment (ADR-324, decision 13).
    # ``editorial_policy`` is one versioned file read from a constant name,
    # cached per process: identical for every request of a deployment. The
    # writer, analyst and verifier share these rules in their cached prefix.
    # ``reaction_rule`` (ADR-324 decision 45) depends on the session's voice and a
    # setting alone — one value per session; the PROGRAMME's own allowance is a
    # CONTEXT line below the marker, so every programme keeps the shared prefix.
    "radio_writer_prompt": frozenset(
        {
            "editorial_policy",
            "reaction_rule",
            "station_name",
            "language_name",
            "personality",
            "listener",
            "title_max_chars",
            "intro_outro_max_lines",
            "transition_free_integer_max",
            "quote_max_chars",
            "line_max_chars",
            "headlines_stories_max",
            "bulletin_stories_max",
        }
    ),
    # The station and the analysis bounds (settings): one prefix per session.
    "radio_analyst_prompt": frozenset(
        {"station_name", "language_name", "min_points", "max_points", "editorial_policy"}
    ),
    "radio_verifier_prompt": frozenset({"editorial_policy"}),
    # A training session's repeated calls (a counterpart's or a partner's reply, a language
    # help): the scene (preparation, documents, card, research) and what the session froze at
    # its start (scenario, languages, level, correction and help rules) are one value per
    # session; the bounds and the answer's schema are constants. Every turn of a session thus
    # sends one prefix — the conversation, the only thing that grows, is below the marker.
    # A help's rule depends on the kind of help asked: one prefix per kind and session.
    "theatre_actor_prompt": frozenset({"scenario", "reply_max_chars", "response_schema", "scene"}),
    "language_partner_prompt": frozenset(
        {
            "target_language",
            "variant_name",
            "level",
            "level_guidance",
            "correction_rule",
            "reply_max_chars",
            "response_schema",
            "scene",
        }
    ),
    "language_help_prompt": frozenset(
        {
            "target_language",
            "variant_name",
            "level",
            "explanation_language",
            "help_rule",
            "answer_max_chars",
            "example_max_chars",
            "response_schema",
            "scene",
        }
    ),
}


def _read(name: str) -> str:
    return (PROMPTS_V1 / f"{name}.txt").read_text(encoding="utf-8")


def _all_versions(name: str) -> list[Path]:
    """Every versioned copy of a prompt (v1, v2, ...).

    Lot E (2026-09) introduced the first v2 prompt; a guard that scanned v1
    only would leave every later version UNGUARDED — the exact hole this
    module exists to close.
    """
    prompts_root = PROMPTS_V1.parent
    return sorted(prompts_root.glob(f"v[0-9]*/{name}.txt"))


@pytest.mark.parametrize("name", MARKER_REQUIRED)
def test_marker_present(name: str) -> None:
    """Every dynamic system prompt separates static prefix from dynamic tail.

    Checked in EVERY version directory carrying the prompt, not just v1."""
    paths = _all_versions(name)
    assert paths, f"{name}.txt not found in any version directory"
    for path in paths:
        text = path.read_text(encoding="utf-8")
        assert DYNAMIC_CONTEXT_MARKER in text, (
            f"{path.parent.name}/{name}.txt lost its '{DYNAMIC_CONTEXT_MARKER}' marker — "
            "without it the static prefix is not cacheable (and Anthropic would "
            "skip cache_control)."
        )


@pytest.mark.parametrize("name", MARKER_REQUIRED)
def test_no_unexpected_placeholder_before_marker(name: str) -> None:
    """No per-request placeholder may sneak into the static (cached) prefix."""
    text = _read(name)
    static = text[: text.find(DYNAMIC_CONTEXT_MARKER)]
    found = set(_PLACEHOLDER_RE.findall(static))
    allowed = ALLOWED_BEFORE_MARKER.get(name, frozenset())
    unexpected = found - allowed
    assert not unexpected, (
        f"{name}.txt has placeholder(s) {sorted(unexpected)} BEFORE the dynamic "
        "marker: every request gets a different cache prefix (systematic cache "
        "miss). Move them below the marker, or justify an ALLOWED_BEFORE_MARKER "
        "entry if the value is stable per user."
    )


def test_every_marked_prompt_is_required() -> None:
    """A prompt that carries the marker is a cacheable prompt: it must be guarded.

    One prompt carried the marker and sat outside this list (prompt audit
    2026-09-12): a placeholder sneaking before its marker would have gone
    unnoticed.
    """
    marked = {
        path.stem
        for path in PROMPTS_V1.glob("*.txt")
        if DYNAMIC_CONTEXT_MARKER in path.read_text(encoding="utf-8")
    }
    assert marked <= set(MARKER_REQUIRED), sorted(marked - set(MARKER_REQUIRED))


def test_planner_static_prefix_stable_across_requests() -> None:
    """Two different requests must produce a byte-identical static prefix."""

    def build(query: str, terms: list[str]) -> str:
        return get_smart_planner_prompt(
            user_goal="find_information",
            intent="search",
            domains="email",
            anticipated_needs="none",
            catalogue='{"tools": []}',
            original_query=query,
            context="",
            references="",
            user_language="fr",
            semantic_filter_terms=terms,
        )

    p1 = build("mes 3 mails urgents", ["urgent"])
    p2 = build("agenda de demain", [])
    pos1, pos2 = p1.find(DYNAMIC_CONTEXT_MARKER), p2.find(DYNAMIC_CONTEXT_MARKER)
    assert pos1 > 0 and pos2 > 0
    assert p1[:pos1] == p2[:pos2], "planner static prefix varies across requests"
    # The static prefix must not leak any per-request value. (Needles must be
    # distinctive: plain words like "urgent" legitimately appear in the static
    # INDEXABLE vs SEMANTIC examples.)
    for needle in ("mes 3 mails urgents", "agenda de demain", '{"tools": []}'):
        assert needle not in p1[:pos1]
