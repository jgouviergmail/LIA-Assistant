"""Every bound an answer schema holds a model to is stated to it, tolerated, or out of reach.

24 Nov 2026: a situation card's ``partner_brief`` bound (1 200 characters) lived in the JSON
schema alone; the model wrote 1 724 to 1 904 and five paid cards were refused. A schema's
``maxLength`` is not read by every model. A bound is therefore declared here, one of three ways:

- **stated**: the prompt that asks for the answer renders ``{placeholder}``, and a ``.format``
  call passes that placeholder a constant or a setting equal to the bound (ADR-184, ADR-284);
- **tolerated**: a part past its bound is dropped or cut, never the whole answer;
- **unreachable**: the bound sits far above any answer the field can hold, with the reason.

The schemas are found, not listed: the training prompts' ``response_schema``, every call to the
structured-output door and to the tool assists' ``ask_slot`` whose schema is a name, and the
wrappers that pass a schema through (declared below). A bound with no declaration, a stale
declaration, or a door call nobody declared fails here.

Placeholder names are read across every prompt: give each meaning its own name, or a value
rendered for one prompt would vouch for another.
"""

from __future__ import annotations

import ast
import importlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, Field, TypeAdapter

from src.core.config import settings

pytestmark = pytest.mark.unit

API = Path(__file__).resolve().parents[2]
SRC = API / "src"
PROMPTS = SRC / "domains" / "agents" / "prompts" / "v1"


@dataclass(frozen=True)
class Stated:
    prompt: str
    placeholder: str


@dataclass(frozen=True)
class Tolerated:
    reason: str


@dataclass(frozen=True)
class Unreachable:
    reason: str


@dataclass(frozen=True)
class StatedTighter:
    """The prompt states a smaller bound than the schema's, computed (the reason says how)."""

    prompt: str
    placeholder: str
    reason: str


Declaration = Stated | StatedTighter | Tolerated | Unreachable
Bound = tuple[str, str, str]  # (schema, field path, "maxLength" | "maxItems")

#: Door functions and the position of their schema argument (the ``schema`` keyword also).
DOORS = {
    "get_structured_output": 2,
    "get_structured_output_with_retry": 2,
    "ask_slot": 2,
    "ask_slot_on_image": 3,
}

#: Door calls whose schema is a variable: what each module passes through, declared.
WRAPPERS: dict[str, tuple[str, ...]] = {
    # ``ask_slot`` itself: its callers are door calls, found above.
    "domains/tool_assists/llm.py": (),
    "domains/writing/assist_model.py": (
        "src.domains.writing.assist_schemas:ModelSummary",
        "src.domains.writing.assist_schemas:WordPassageProposal",
        "src.domains.writing.assist_schemas:ModelProposal",
    ),
    "domains/document_generation/service.py": (
        "src.domains.document_generation.schemas:TabularContent",
        "src.domains.document_generation.schemas:SectionedContent",
        "src.domains.document_generation.schemas:SlideContent",
    ),
    "domains/radio/adapters.py": (
        "src.domains.radio.articles:ArticleTranslation",
        "src.domains.radio.script:ScriptDraft",
        "src.domains.radio.analysis:AnalysisDraft",
        "src.domains.radio.checking:CheckDraft",
    ),
    "domains/media/ai/llm.py": (
        "src.domains.media.ai.answers:TonightReasons",
        "src.domains.media.ai.answers:SearchFilters",
        "src.domains.media.ai.answers:WorkWhy",
        "src.domains.media.ai.answers:TranslatedText",
    ),
    # The record type by name, a transcription in a schema built from it on this base:
    # neither holds a bound (a built field is a text with no limit).
    "domains/rag_spaces/datasets/transcription.py": (
        "src.domains.rag_spaces.datasets.record_type:RecordType",
        "src.domains.rag_spaces.datasets.record_type:TranscriptAnswer",
    ),
    # The initiative's decision, with its suggestion's provider category only in a turn in
    # which some category is unserved (ADR-062 amendment 2026-12-26 (b)): no bound in either.
    "domains/agents/nodes/initiative_node.py": (
        "src.domains.agents.nodes.initiative_schemas:InitiativeDecision",
        "src.domains.agents.nodes.initiative_schemas:InitiativeDecisionWithCategory",
    ),
    "infrastructure/proactive/discussion_llm.py": (
        "src.domains.proactive_discussions.llm_contracts:ContextInterpretation",
        "src.domains.proactive_discussions.rule_controls:RuleCompilation",
        "src.domains.proactive_discussions.schemas:DiscussionDecision",
    ),
}

_ID = "an identifier copied from what the call was given"
_TERM = "a word or an expression"
_TURN = "a quotation of one turn, itself held to TRAINING_MESSAGE_MAX_CHARS"


DECLARED: dict[Bound, Declaration] = {
    ("NewsAIAnswer", "points", "maxItems"): Stated("news_assist_prompt", "news_ai_points_max"),
    ("NewsAIAnswer", "points[].text", "maxLength"): Stated(
        "news_assist_prompt", "news_ai_point_chars"
    ),
    ("NewsAIAnswer", "points[].quotes", "maxItems"): Stated(
        "news_assist_prompt", "news_ai_quotes_per_point"
    ),
    ("NewsAIAnswer", "points[].quotes[].quote", "maxLength"): Stated(
        "news_assist_prompt", "news_ai_quote_chars"
    ),
    ("NewsAIAnswer", "groups", "maxItems"): Stated("news_assist_prompt", "news_ai_selection_max"),
    ("NewsAIAnswer", "groups[].title", "maxLength"): Stated(
        "news_assist_prompt", "news_ai_title_chars"
    ),
    ("NewsAIAnswer", "groups[].articles", "maxItems"): Stated(
        "news_assist_prompt", "news_ai_selection_max"
    ),
    ("NewsAIAnswer", "groups[].quotes", "maxItems"): Stated(
        "news_assist_prompt", "news_ai_selection_max"
    ),
    ("NewsAIAnswer", "groups[].quotes[].quote", "maxLength"): Stated(
        "news_assist_prompt", "news_ai_quote_chars"
    ),
    ("NewsAIAnswer", "insights", "maxItems"): Stated("news_assist_prompt", "news_ai_insights_max"),
    ("NewsAIAnswer", "insights[].text", "maxLength"): Stated(
        "news_assist_prompt", "news_ai_point_chars"
    ),
    ("NewsAIAnswer", "matches", "maxItems"): Stated("news_assist_prompt", "news_ai_matches_max"),
    ("NewsAIAnswer", "matches[].reason", "maxLength"): Stated(
        "news_assist_prompt", "news_ai_point_chars"
    ),
    ("NewsAIAnswer", "matches[].quotes", "maxItems"): Stated(
        "news_assist_prompt", "news_ai_quotes_per_point"
    ),
    ("NewsAIAnswer", "matches[].quotes[].quote", "maxLength"): Stated(
        "news_assist_prompt", "news_ai_quote_chars"
    ),
    # News fact-check: the claims of an article, then their verdicts.
    ("NewsClaimsAnswer", "claims", "maxItems"): Stated(
        "news_factcheck_claims_prompt", "claims_listed_max"
    ),
    ("NewsClaimsAnswer", "claims[].statement", "maxLength"): Stated(
        "news_factcheck_claims_prompt", "statement_chars"
    ),
    ("NewsClaimsAnswer", "claims[].quote", "maxLength"): Stated(
        "news_factcheck_claims_prompt", "quote_chars"
    ),
    ("NewsClaimsAnswer", "claims[].domains", "maxItems"): Stated(
        "news_factcheck_claims_prompt", "domains_per_claim"
    ),
    ("NewsClaimsAnswer", "claims[].sources", "maxItems"): Stated(
        "news_factcheck_claims_prompt", "sources_max"
    ),
    ("NewsClaimsAnswer", "claims[].queries", "maxItems"): Stated(
        "news_factcheck_claims_prompt", "queries_per_claim"
    ),
    ("NewsClaimsAnswer", "claims[].queries[]", "maxLength"): Stated(
        "news_factcheck_claims_prompt", "query_chars"
    ),
    ("NewsFactCheckAnswer", "verdicts", "maxItems"): Stated(
        "news_factcheck_verdicts_prompt", "verdicts_max"
    ),
    ("NewsFactCheckAnswer", "verdicts[].evidence", "maxItems"): Stated(
        "news_factcheck_verdicts_prompt", "evidence_per_claim"
    ),
    ("NewsFactCheckAnswer", "verdicts[].evidence[].quote", "maxLength"): Stated(
        "news_factcheck_verdicts_prompt", "quote_chars"
    ),
    ("NewsFactCheckAnswer", "verdicts[].evidence[].fact", "maxLength"): Stated(
        "news_factcheck_verdicts_prompt", "field_chars"
    ),
    ("NewsFactCheckAnswer", "verdicts[].evidence[].value", "maxLength"): Stated(
        "news_factcheck_verdicts_prompt", "value_chars"
    ),
    ("NewsFactCheckAnswer", "verdicts[].evidence[].date", "maxLength"): Stated(
        "news_factcheck_verdicts_prompt", "value_chars"
    ),
    ("NewsFactCheckAnswer", "verdicts[].context", "maxLength"): Stated(
        "news_factcheck_verdicts_prompt", "text_chars"
    ),
    ("NewsFactCheckAnswer", "verdicts[].confidence_reason", "maxLength"): Stated(
        "news_factcheck_verdicts_prompt", "field_chars"
    ),
    ("NewsFactCheckAnswer", "verdicts[].unverified", "maxLength"): Stated(
        "news_factcheck_verdicts_prompt", "text_chars"
    ),
    # Theatre
    ("ActorReply", "text", "maxLength"): Stated("theatre_actor_prompt", "reply_max_chars"),
    ("GeneratedFeedback", "overall_assessment", "maxLength"): Stated(
        "theatre_feedback_prompt", "feedback_max_chars"
    ),
    ("GeneratedFeedback", "alternative", "maxLength"): Unreachable(
        "one alternative wording of a turn, itself held to TRAINING_MESSAGE_MAX_CHARS"
    ),
    ("GeneratedFeedback", "next_goal", "maxLength"): Stated(
        "theatre_feedback_prompt", "goal_max_chars"
    ),
    ("GeneratedFeedback", "observations", "maxItems"): Stated(
        "theatre_feedback_prompt", "observations_max"
    ),
    ("GeneratedFeedback", "observations[].quote", "maxLength"): Unreachable(_TURN),
    ("GeneratedFeedback", "observations[].comment", "maxLength"): Stated(
        "theatre_feedback_prompt", "feedback_max_chars"
    ),
    ("SearchIntent", "query", "maxLength"): Stated("theatre_research_prompt", "max_query_chars"),
    # Language Quarter: the partner
    ("PartnerReply", "text", "maxLength"): Stated("language_partner_prompt", "reply_max_chars"),
    ("PartnerReply", "note.quote", "maxLength"): Stated("language_session_rules", "line_max_chars"),
    ("PartnerReply", "note.correction", "maxLength"): Stated(
        "language_session_rules", "line_max_chars"
    ),
    ("PartnerReply", "note.explanation", "maxLength"): Stated(
        "language_session_rules", "line_max_chars"
    ),
    # the card
    ("SituationCard", "partner_name", "maxLength"): Unreachable("a first name"),
    ("SituationCard", "partner_role", "maxLength"): Unreachable("a role in a few words"),
    ("SituationCard", "setting", "maxLength"): Stated("language_card_prompt", "setting_max_chars"),
    ("SituationCard", "objectives", "maxItems"): Stated("language_card_prompt", "objectives_max"),
    ("SituationCard", "vocabulary", "maxItems"): Stated("language_card_prompt", "vocabulary_max"),
    ("SituationCard", "vocabulary[].term", "maxLength"): Unreachable(_TERM),
    ("SituationCard", "vocabulary[].gloss", "maxLength"): Tolerated(
        "an entry past its bound is dropped (items_within), never the card"
    ),
    ("SituationCard", "culture", "maxItems"): Stated("language_card_prompt", "culture_max"),
    ("SituationCard", "starter", "maxLength"): Stated("language_card_prompt", "starter_max_chars"),
    ("SituationCard", "partner_brief", "maxLength"): Stated(
        "language_card_prompt", "brief_max_chars"
    ),
    # the exercise set
    ("DrillSet", "title", "maxLength"): Stated("language_drill_prompt", "title_max_chars"),
    ("DrillSet", "focus", "maxLength"): Stated("language_drill_prompt", "focus_max_chars"),
    ("DrillSet", "items", "maxItems"): Stated("language_drill_prompt", "items_max"),
    ("DrillSet", "items[].prompt", "maxLength"): Stated(
        "language_drill_prompt", "prompt_max_chars"
    ),
    ("DrillSet", "items[].text", "maxLength"): Stated("language_drill_prompt", "line_max_chars"),
    ("DrillSet", "items[].choices", "maxItems"): Stated("language_drill_prompt", "choices_max"),
    ("DrillSet", "items[].answers", "maxItems"): Stated("language_drill_prompt", "answers_max"),
    ("DrillSet", "items[].explanation", "maxLength"): Stated(
        "language_drill_prompt", "line_max_chars"
    ),
    # the help
    ("LanguageHelp", "answer", "maxLength"): Stated("language_help_prompt", "answer_max_chars"),
    ("LanguageHelp", "examples", "maxItems"): Stated("language_session_rules", "examples_max"),
    ("LanguageHelp", "examples[]", "maxLength"): Stated(
        "language_help_prompt", "example_max_chars"
    ),
    # the debrief
    ("LanguageDebrief", "summary", "maxLength"): Stated(
        "language_coach_prompt", "summary_max_chars"
    ),
    ("LanguageDebrief", "objectives", "maxItems"): Tolerated(
        "one verdict per card objective; items past the bound are dropped (items_within)"
    ),
    ("LanguageDebrief", "strengths", "maxItems"): Stated("language_coach_prompt", "strengths_max"),
    ("LanguageDebrief", "corrections", "maxItems"): Stated(
        "language_coach_prompt", "corrections_max"
    ),
    ("LanguageDebrief", "upgrades", "maxItems"): Stated("language_coach_prompt", "upgrades_max"),
    ("LanguageDebrief", "vocabulary", "maxItems"): Stated(
        "language_coach_prompt", "vocabulary_max"
    ),
    ("LanguageDebrief", "vocabulary[].term", "maxLength"): Unreachable(_TERM),
    ("LanguageDebrief", "vocabulary[].note", "maxLength"): Stated(
        "language_coach_prompt", "note_max_chars"
    ),
    ("LanguageDebrief", "grammar_focus.title", "maxLength"): Tolerated(
        "an invalid grammar point is dropped (optional_part), never the debrief"
    ),
    ("LanguageDebrief", "grammar_focus.explanation", "maxLength"): Stated(
        "language_coach_prompt", "grammar_explanation_max_chars"
    ),
    ("LanguageDebrief", "grammar_focus.examples", "maxItems"): Stated(
        "language_coach_prompt", "grammar_examples_max"
    ),
    ("LanguageDebrief", "culture_note", "maxLength"): Stated(
        "language_coach_prompt", "note_max_chars"
    ),
    ("LanguageDebrief", "reuse", "maxItems"): Tolerated(
        "one verdict per reviewed notebook entry; items past the bound are dropped"
    ),
    ("LanguageDebrief", "next_steps", "maxItems"): Stated(
        "language_coach_prompt", "next_steps_max"
    ),
    ("DrillGrading", "items", "maxItems"): Tolerated(
        "one grade per answered item; items past the bound are dropped (items_within)"
    ),
    # Writing
    ("ModelProposal", "note", "maxLength"): Stated("writing_assist_lines", "review_note_max_chars"),
    ("WordPassageProposal", "note", "maxLength"): Stated(
        "writing_assist_lines", "review_note_max_chars"
    ),
    ("ModelProposal", "citation_keys", "maxItems"): Stated("writing_assist_prompt", "sources_max"),
    ("ModelSummary", "citation_keys", "maxItems"): Stated("writing_assist_prompt", "sources_max"),
    ("WordPassageProposal", "citation_keys", "maxItems"): Stated(
        "writing_assist_prompt", "sources_max"
    ),
    ("ModelProposal", "replacement", "maxLength"): Unreachable(
        "the selection rewritten, which the request itself holds to that size"
    ),
    ("ModelSummary", "note", "maxLength"): Unreachable(
        "a summary of the selection, which the request itself holds to that size"
    ),
    ("WordPassageProposal", "edits", "maxItems"): Unreachable(
        "disjoint ranges of the passage, which holds at most WRITING_WORD_MAX_BLOCKS paragraphs"
    ),
    ("WordPassageProposal", "edits[].paragraphs[].text", "maxLength"): Stated(
        "writing_assist_prompt", "paragraph_max_chars"
    ),
    ("WordPassageProposal", "edits[].paragraphs", "maxItems"): Stated(
        "writing_assist_prompt", "edit_paragraphs_max"
    ),
    # Writing: a chart read in a selection
    ("ModelChartReading", "title", "maxLength"): Stated(
        "writing_chart_prompt", "chart_title_max_chars"
    ),
    ("ModelChartReading", "category", "maxLength"): Stated(
        "writing_chart_prompt", "chart_label_max_chars"
    ),
    ("ModelChartReading", "series", "maxItems"): Stated("writing_chart_prompt", "chart_series_max"),
    ("ModelChartReading", "series[].name", "maxLength"): Stated(
        "writing_chart_prompt", "chart_label_max_chars"
    ),
    ("ModelChartReading", "series[].unit", "maxLength"): Stated(
        "writing_chart_prompt", "chart_unit_max_chars"
    ),
    ("ModelChartReading", "points", "maxItems"): Stated("writing_chart_prompt", "chart_points_max"),
    ("ModelChartReading", "points[].label", "maxLength"): Stated(
        "writing_chart_prompt", "chart_label_max_chars"
    ),
    ("ModelChartReading", "points[].values", "maxItems"): Stated(
        "writing_chart_prompt", "chart_series_max"
    ),
    # Tool assists
    ("EventDraft", "summary", "maxLength"): Unreachable("an event title"),
    ("EventDraft", "location", "maxLength"): Unreachable("a place"),
    ("EventDraft", "description", "maxLength"): Stated(
        "tool_assist_event_prompt", "description_max_chars"
    ),
    ("EventDraft", "attendees", "maxItems"): Unreachable("the addresses the text names"),
    ("TaskDraft", "title", "maxLength"): Unreachable("a task title"),
    ("TaskDraft", "notes", "maxLength"): Stated("tool_assist_task_prompt", "notes_max_chars"),
    ("MemoryProposalDraft", "content", "maxLength"): StatedTighter(
        "tool_assist_memory_prompt",
        "content_max_chars",
        "the content is quoted afterwards: the prompt states the room the quotation leaves",
    ),
    ("MemoryProposalDraft", "trigger_topic", "maxLength"): Stated(
        "tool_assist_memory_prompt", "trigger_topic_max_chars"
    ),
    ("MemoryProposalDraft", "usage_nuance", "maxLength"): Stated(
        "tool_assist_memory_prompt", "usage_nuance_max_chars"
    ),
    ("MemoryProposalDraft", "evidence", "maxLength"): Unreachable(
        "a quotation of the selection, which the request itself holds to that size"
    ),
    ("ProposedReminder", "content", "maxLength"): Stated(
        "tool_assist_record_prompt", "content_max"
    ),
    ("ProposedReminder", "recurrence.nth_weekday", "maxItems"): Unreachable(
        "at most two ordinals of a weekday, a closed shape"
    ),
    ("ProposedTicket", "title", "maxLength"): Stated("tool_assist_record_prompt", "title_max"),
    ("ProposedTicket", "description", "maxLength"): Stated(
        "tool_assist_record_prompt", "description_max"
    ),
    ("SearchQuery", "query", "maxLength"): Stated("tool_assist_research_prompt", "max_query_chars"),
    # Proactive discussions
    ("ContextInterpretation", "classifications", "maxItems"): Stated(
        "discussion_context_prompt", "classifications_max"
    ),
    ("ContextInterpretation", "classifications[].reference", "maxLength"): Unreachable(_ID),
    ("ContextInterpretation", "classifications[].sensitive_topics", "maxItems"): Unreachable(
        "a closed vocabulary of five topics"
    ),
    ("ContextInterpretation", "proposals", "maxItems"): Stated(
        "discussion_context_prompt", "proposals_max"
    ),
    ("ContextInterpretation", "proposals[].summary", "maxLength"): Stated(
        "discussion_context_prompt", "proposal_summary_max_chars"
    ),
    ("ContextInterpretation", "proposals[].anchor", "maxLength"): Unreachable(_ID),
    ("ContextInterpretation", "proposals[].references", "maxItems"): Stated(
        "discussion_context_prompt", "proposal_references_max"
    ),
    ("ContextInterpretation", "proposals[].references[]", "maxLength"): Unreachable(_ID),
    ("ContextInterpretation", "proposals[].declaration_quote", "maxLength"): Stated(
        "discussion_context_prompt", "declaration_quote_max_chars"
    ),
    ("ContextInterpretation", "resolution.references", "maxItems"): Stated(
        "discussion_context_prompt", "ready_references_max"
    ),
    ("ContextInterpretation", "resolution.references[]", "maxLength"): Unreachable(_ID),
    ("ContextInterpretation", "resolution.requests", "maxItems"): Stated(
        "discussion_context_prompt", "research_requests_max"
    ),
    ("ContextInterpretation", "resolution.requests[].query", "maxLength"): Stated(
        "discussion_context_prompt", "research_query_max_chars"
    ),
    ("ContextInterpretation", "resolution.requests[].cursor", "maxLength"): Unreachable(_ID),
    ("ContextInterpretation", "resolution.reason", "maxLength"): Stated(
        "discussion_context_prompt", "insufficient_reason_max_chars"
    ),
    ("RuleCompilation", "denied", "maxItems"): Unreachable(
        "at most one per source a support can deny (len(SourceKey))"
    ),
    ("RuleCompilation", "denied[].support_id", "maxLength"): Unreachable(_ID),
    ("RuleCompilation", "denied[].quote", "maxLength"): Stated(
        "discussion_rules_prompt", "denied_quote_max_chars"
    ),
    ("DiscussionDecision", "reason", "maxLength"): Stated(
        "discussion_decision_prompt", "decision_reason_max_chars"
    ),
    ("DiscussionDecision", "topic", "maxLength"): Stated(
        "discussion_decision_prompt", "decision_topic_max_chars"
    ),
    ("DiscussionDecision", "references", "maxItems"): Stated(
        "discussion_decision_prompt", "decision_references_max"
    ),
    ("DiscussionDecision", "references[]", "maxLength"): Unreachable(_ID),
    # Query analysis
    ("QueryAnalysisOutput", "efficacy_analysis.domains", "maxItems"): Unreachable(
        "at most two domains, a pair the analysis names"
    ),
}

# Lines repeated in every LanguageDebrief entry are bound to the coach's one line bound.
for _path in (
    "objectives[].quote",
    "objectives[].comment",
    "strengths[].quote",
    "strengths[].comment",
    "corrections[].quote",
    "corrections[].corrected",
    "corrections[].explanation",
    "upgrades[].quote",
    "upgrades[].better",
    "upgrades[].why",
    "vocabulary[].gloss",
    "vocabulary[].example",
    "grammar_focus.examples[]",
    "reuse[].quote",
):
    DECLARED[("LanguageDebrief", _path, "maxLength")] = Stated(
        "language_coach_prompt", "line_max_chars"
    )
for _path in ("items[].correction", "items[].explanation"):
    DECLARED[("DrillGrading", _path, "maxLength")] = Stated(
        "language_drill_grading_prompt", "line_max_chars"
    )


def _module(path: Path) -> str:
    return ".".join(path.relative_to(API).with_suffix("").parts)


def _relative(path: Path) -> str:
    return path.relative_to(SRC).as_posix()


def _resolve(target: str) -> Any:
    module_name, name = target.split(":")
    return getattr(importlib.import_module(module_name), name)


def _trees() -> dict[Path, ast.Module]:
    return {path: ast.parse(path.read_text(encoding="utf-8")) for path in SRC.rglob("*.py")}


def _schema_name_in(node: ast.expr) -> str | None:
    """``_schema(X)``, ``json.dumps(X.model_json_schema())`` or ``X``: the class name, if any."""
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Call):
        if node.args and isinstance(node.args[0], ast.Name) and not node.keywords:
            return node.args[0].id
        if node.args and isinstance(node.args[0], ast.Call):
            inner = node.args[0].func
            if isinstance(inner, ast.Attribute) and isinstance(inner.value, ast.Name):
                return inner.value.id
    return None


def answer_schemas() -> tuple[dict[str, Any], list[str]]:
    """Every schema a model answers in, by name, and the door calls nobody declared."""
    found: dict[str, Any] = {}
    undeclared: list[str] = []
    for path, tree in _trees().items():
        relative = _relative(path)
        names: list[str] = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and func.attr == "format"
                and relative.startswith("domains/training/")
            ):
                for keyword in node.keywords:
                    if keyword.arg == "response_schema":
                        name = _schema_name_in(keyword.value)
                        if name:
                            names.append(name)
                continue
            called = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
            if called not in DOORS or relative == "infrastructure/llm/structured_output.py":
                continue
            argument = next((k.value for k in node.keywords if k.arg == "schema"), None)
            if argument is None and len(node.args) > DOORS[called]:
                argument = node.args[DOORS[called]]
            if isinstance(argument, ast.Name) and relative not in WRAPPERS:
                names.append(argument.id)
            elif relative not in WRAPPERS:
                undeclared.append(f"{relative}:{node.lineno}")
        if names:
            module = importlib.import_module(_module(path))
            for name in names:
                found[name] = getattr(module, name)
    for targets in WRAPPERS.values():
        for target in targets:
            found[target.rsplit(":", 1)[1]] = _resolve(target)
    return found, undeclared


def _walk(
    schema: dict[str, Any],
    node: dict[str, Any],
    path: str,
    out: set[tuple[str, str, int]],
    seen: frozenset[str],
) -> None:
    if "$ref" in node:
        reference = node["$ref"].rsplit("/", 1)[-1]
        if reference in seen:
            return
        node, seen = schema.get("$defs", {}).get(reference, {}), seen | {reference}
    for key in ("maxLength", "maxItems"):
        if key in node:
            out.add((path or "<root>", key, node[key]))
    for name, child in node.get("properties", {}).items():
        _walk(schema, child, f"{path}.{name}" if path else name, out, seen)
    if isinstance(node.get("items"), dict):
        _walk(schema, node["items"], f"{path}[]", out, seen)
    for combination in ("anyOf", "oneOf", "allOf"):
        for child in node.get(combination, []):
            _walk(schema, child, path, out, seen)


def bounds_of(schemas: dict[str, Any]) -> dict[Bound, int]:
    """Every maxLength and maxItems of every schema, by (schema, path, key)."""
    bounds: dict[Bound, int] = {}
    for name, schema_type in schemas.items():
        schema = TypeAdapter(schema_type).json_schema()
        walked: set[tuple[str, str, int]] = set()
        _walk(schema, schema, "", walked, frozenset())
        for path, key, value in walked:
            bounds[(name, path, key)] = value
    return bounds


def _rendered_values() -> dict[str, set[object]]:
    """What every ``.format`` keyword passes: placeholder -> the constants' or settings' values."""
    values: dict[str, set[object]] = {}
    for path, tree in _trees().items():
        module = None
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr != "format":
                continue
            for keyword in node.keywords:
                value = keyword.value
                if keyword.arg is None:
                    continue
                values.setdefault(keyword.arg, set())
                if isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name):
                    if value.value.id == "settings":
                        values.setdefault(keyword.arg, set()).add(
                            getattr(settings, value.attr, None)
                        )
                elif isinstance(value, ast.Name):
                    module = module or importlib.import_module(_module(path))
                    values.setdefault(keyword.arg, set()).add(getattr(module, value.id, None))
    return values


def undeclared_bounds(bounds: dict[Bound, int]) -> set[Bound]:
    """The bounds no declaration covers."""
    return set(bounds) - set(DECLARED)


def test_the_schemas_are_found_and_every_door_call_is_resolved_or_declared() -> None:
    schemas, undeclared = answer_schemas()
    assert undeclared == [], "declare these door calls in WRAPPERS: " + ", ".join(undeclared)
    for expected in ("SituationCard", "LanguageDebrief", "ActorReply", "ModelProposal"):
        assert expected in schemas
    assert {"MemoryProposalDraft", "ContextInterpretation", "SearchQuery"} <= set(schemas)


def test_every_bound_a_model_is_held_to_is_declared_and_no_declaration_is_stale() -> None:
    bounds = bounds_of(answer_schemas()[0])
    assert sorted(undeclared_bounds(bounds)) == []
    assert sorted(set(DECLARED) - set(bounds)) == []


def test_a_stated_bound_reaches_its_prompt_with_the_value_it_is_held_to() -> None:
    bounds = bounds_of(answer_schemas()[0])
    rendered = _rendered_values()
    wrong = []
    for bound, declaration in DECLARED.items():
        if not isinstance(declaration, Stated | StatedTighter) or bound not in bounds:
            continue
        text = (PROMPTS / f"{declaration.prompt}.txt").read_text(encoding="utf-8")
        if "{" + declaration.placeholder + "}" not in text:
            wrong.append(f"{bound}: {{{declaration.placeholder}}} not in {declaration.prompt}")
        elif declaration.placeholder not in rendered:
            wrong.append(f"{bound}: no .format({declaration.placeholder}=…) renders it")
        elif (
            isinstance(declaration, Stated)
            and bounds[bound] not in rendered[declaration.placeholder]
        ):
            wrong.append(f"{bound}: no .format({declaration.placeholder}=…) passes {bounds[bound]}")
    assert wrong == []


def test_a_bounded_field_nobody_declared_is_caught() -> None:
    # The guard is proven on a failing fixture: a new bounded field fails until declared.
    class NewAnswer(BaseModel):
        summary: str = Field(max_length=321)
        steps: list[str] = Field(max_length=7)

    assert undeclared_bounds(bounds_of({"NewAnswer": NewAnswer})) == {
        ("NewAnswer", "summary", "maxLength"),
        ("NewAnswer", "steps", "maxItems"),
    }
