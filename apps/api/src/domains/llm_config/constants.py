"""
LLM Configuration Constants — Single source of truth for LLM types and defaults.

LLM_TYPES_REGISTRY: Metadata for each LLM type (display name, category, capabilities, power tier).
LLM_DEFAULTS: Production's configuration read on 2026-12-05 (code = source of truth).

Resolution flow: LLM_DEFAULTS (code) → DB override (if exists) → Effective config.
The Reset button restores these defaults, and a fresh install starts from them.

Created: 2026-03-08
"""

from dataclasses import dataclass

from src.core.constants import (
    MAIL_ANALYSIS_BRIEF_LLM_TYPE,
    MAIL_ANALYSIS_SORT_LLM_TYPE,
    MEDIA_CURATOR_LLM_TYPE,
    MEDIA_TRANSLATION_LLM_TYPE,
    NEWS_ARTICLE_SLOT,
    NEWS_CURATOR_SLOT,
    NEWS_TRANSLATION_SLOT,
    RESIDENT_MIND_LLM_TYPE,
    WORKBOARD_CONTRACT_JUDGE_LLM_TYPE,
    WRITING_ASSIST_OUTPUT_TOKENS,
    WRITING_ASSIST_SLOT,
)
from src.core.llm_agent_config import LLMAgentConfig
from src.core.reasoning_intent import ReasoningIntent
from src.domains.llm.models import LLMModelKindEnum

# --- LLM Type Metadata ---


# Power tier — the weight of the model an LLM slot needs, shown as a pale tint on its card
# in the admin screen. Declared per LLM type (never read from the model configured), so the
# colour says what the slot NEEDS whatever an administrator points it at. Calibrated on
# 2026-12-05 from production's configuration, which the owner holds representative, with
# his table: Haiku 5.5 up to a medium effort is low, Sonnet 5.5 with no effort or a low one
# is medium, Sonnet 5.5 from a medium effort and every DeepSeek model are high.
POWER_TIER_HIGH = "high"  # Red pastel
POWER_TIER_MEDIUM = "medium"  # Blue pastel
POWER_TIER_LOW = "low"  # Green pastel
POWER_TIERS: tuple[str, ...] = (POWER_TIER_LOW, POWER_TIER_MEDIUM, POWER_TIER_HIGH)
# None → no tint (a slot the table does not classify: decisions, voices, images)


@dataclass(frozen=True)
class LLMTypeMetadata:
    """Metadata for a single LLM type."""

    llm_type: str
    display_name: str
    description_key: str
    required_capabilities: list[str]
    power_tier: str | None = None
    # The kind of model this LLM type expects. Drives the
    # ``GET /llm-config/metadata?kinds=`` query param sent by the frontend
    # when populating the model dropdown for this type. Defaults to ``chat``
    # (overwhelming majority); ``image_generation`` overrides to ``image``.
    required_kind: LLMModelKindEnum = LLMModelKindEnum.chat

    @property
    def category(self) -> str:
        """The rubric the admin screen files this type under (``LLM_CATEGORY_LAYOUT``)."""
        return llm_category_of(self.llm_type)


# Rubrics of the admin screen (owner, 2026-12-01). Each names something a person
# knows of the application: the two catch-alls this list held (« background » and
# « specialized ») said nothing of what a slot serves. WHICH rubric a slot stands in,
# and in what order, is declared once, in ``LLM_CATEGORY_LAYOUT`` below the registry.
CATEGORY_PIPELINE = "pipeline"
CATEGORY_QUERY_RESPONSE = "query_response"
CATEGORY_DOMAIN_AGENTS = "domain_agents"
CATEGORY_HITL = "hitl"
CATEGORY_MEMORY = "memory"
CATEGORY_PROACTIVITY = "proactivity"
CATEGORY_BRIEFING = "briefing"
CATEGORY_TOOLS = "tools"
CATEGORY_INFORM = "inform"
CATEGORY_DOCUMENT = "document"
CATEGORY_TRAINING = "training"
CATEGORY_CREATION = "creation"
CATEGORY_VOICE = "voice"
CATEGORY_RADIO = "radio"
CATEGORY_WORLD = "world"
CATEGORY_PLATFORM = "platform"
CATEGORY_JEV = "jev"


LLM_TYPES_REGISTRY: dict[str, LLMTypeMetadata] = {
    "theatre_research": LLMTypeMetadata(
        llm_type="theatre_research",
        display_name="Theatre Research",
        description_key="settings.admin.llmConfig.types.theatre_research",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "language_partner": LLMTypeMetadata(
        llm_type="language_partner",
        display_name="Language Partner",
        description_key="settings.admin.llmConfig.types.language_partner",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    "theatre_actor": LLMTypeMetadata(
        llm_type="theatre_actor",
        display_name="Theatre Actor",
        description_key="settings.admin.llmConfig.types.theatre_actor",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    "language_coach": LLMTypeMetadata(
        llm_type="language_coach",
        display_name="Language Coach",
        description_key="settings.admin.llmConfig.types.language_coach",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    "theatre_feedback": LLMTypeMetadata(
        llm_type="theatre_feedback",
        display_name="Theatre Coach",
        description_key="settings.admin.llmConfig.types.theatre_feedback",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    "focus_coach": LLMTypeMetadata(
        llm_type="focus_coach",
        display_name="Focus Coach",
        description_key="settings.admin.llmConfig.types.focus_coach",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    NEWS_TRANSLATION_SLOT: LLMTypeMetadata(
        llm_type=NEWS_TRANSLATION_SLOT,
        display_name="News Translation",
        description_key="settings.admin.llmConfig.types.news_translation",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    NEWS_ARTICLE_SLOT: LLMTypeMetadata(
        llm_type=NEWS_ARTICLE_SLOT,
        display_name="News Article",
        description_key="settings.admin.llmConfig.types.news_article",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    NEWS_CURATOR_SLOT: LLMTypeMetadata(
        llm_type=NEWS_CURATOR_SLOT,
        display_name="News Curator",
        description_key="settings.admin.llmConfig.types.news_curator",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    WRITING_ASSIST_SLOT: LLMTypeMetadata(
        llm_type=WRITING_ASSIST_SLOT,
        display_name="Writing Assistant",
        description_key="settings.admin.llmConfig.types.writing_assist",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    "world_message_translator": LLMTypeMetadata(
        llm_type="world_message_translator",
        display_name="World Message Translator",
        description_key="settings.admin.llmConfig.types.world_message_translator",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "world_companion_remarks": LLMTypeMetadata(
        llm_type="world_companion_remarks",
        display_name="World Companion Remarks",
        description_key="settings.admin.llmConfig.types.world_companion_remarks",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    # --- Pipeline (execution order) ---
    "semantic_pivot": LLMTypeMetadata(
        llm_type="semantic_pivot",
        display_name="Semantic Pivot",
        description_key="settings.admin.llmConfig.types.semantic_pivot",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "query_analyzer": LLMTypeMetadata(
        llm_type="query_analyzer",
        display_name="Query Analyzer",
        description_key="settings.admin.llmConfig.types.query_analyzer",
        # Verified at the call site: this slot asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
    ),
    "planner": LLMTypeMetadata(
        llm_type="planner",
        display_name="Planner",
        description_key="settings.admin.llmConfig.types.planner",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
    ),
    "semantic_validator": LLMTypeMetadata(
        llm_type="semantic_validator",
        display_name="Semantic Validator",
        description_key="settings.admin.llmConfig.types.semantic_validator",
        # Verified at the call site: this slot asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
    ),
    # --- Domain Agents ---
    "emails_agent": LLMTypeMetadata(
        llm_type="emails_agent",
        display_name="Emails Agent",
        description_key="settings.admin.llmConfig.types.emails_agent",
        required_capabilities=["tools"],
        power_tier=POWER_TIER_HIGH,
    ),
    "browser_agent": LLMTypeMetadata(
        llm_type="browser_agent",
        display_name="Browser Agent (ReAct)",
        description_key="settings.admin.llmConfig.types.browser_agent",
        required_capabilities=["tools"],
        power_tier=POWER_TIER_HIGH,
    ),
    # --- Response ---
    "response": LLMTypeMetadata(
        llm_type="response",
        display_name="Response",
        description_key="settings.admin.llmConfig.types.response",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    # --- HITL ---
    "hitl_classifier": LLMTypeMetadata(
        llm_type="hitl_classifier",
        display_name="HITL Classifier",
        description_key="settings.admin.llmConfig.types.hitl_classifier",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
    ),
    "hitl_question_generator": LLMTypeMetadata(
        llm_type="hitl_question_generator",
        display_name="HITL Question Generator",
        description_key="settings.admin.llmConfig.types.hitl_question_generator",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "hitl_plan_approval_question_generator": LLMTypeMetadata(
        llm_type="hitl_plan_approval_question_generator",
        display_name="HITL Plan Approval",
        description_key="settings.admin.llmConfig.types.hitl_plan_approval_question_generator",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    # --- Memory ---
    "memory_extraction": LLMTypeMetadata(
        llm_type="memory_extraction",
        display_name="Memory Extraction",
        description_key="settings.admin.llmConfig.types.memory_extraction",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "memory_reference_extraction": LLMTypeMetadata(
        llm_type="memory_reference_extraction",
        display_name="Memory Reference Extraction",
        description_key="settings.admin.llmConfig.types.memory_reference_extraction",
        # Verified at the call site: this slot asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
    ),
    "open_loop_extraction": LLMTypeMetadata(
        llm_type="open_loop_extraction",
        display_name="Open Loop Extraction",
        description_key="settings.admin.llmConfig.types.open_loop_extraction",
        # Verified at the call site: this slot asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
    ),
    "memory_reference_resolution": LLMTypeMetadata(
        llm_type="memory_reference_resolution",
        display_name="Memory Reference Resolution",
        description_key="settings.admin.llmConfig.types.memory_reference_resolution",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    # --- Background ---
    "interest_extraction": LLMTypeMetadata(
        llm_type="interest_extraction",
        display_name="Interest Extraction",
        description_key="settings.admin.llmConfig.types.interest_extraction",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "interest_content": LLMTypeMetadata(
        llm_type="interest_content",
        display_name="Interest Content",
        description_key="settings.admin.llmConfig.types.interest_content",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "heartbeat_decision": LLMTypeMetadata(
        llm_type="heartbeat_decision",
        display_name="Heartbeat Decision",
        description_key="settings.admin.llmConfig.types.heartbeat_decision",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
    ),
    # The id stays for the stored rows: the slot became a loop with LIA's reading tools
    # (2026-12-26), so its model must call tools.
    "heartbeat_message": LLMTypeMetadata(
        llm_type="heartbeat_message",
        display_name="Heartbeat Message (ReAct)",
        description_key="settings.admin.llmConfig.types.heartbeat_message",
        required_capabilities=["tools"],
        power_tier=POWER_TIER_LOW,
    ),
    "broadcast_translator": LLMTypeMetadata(
        llm_type="broadcast_translator",
        display_name="Broadcast Translator",
        description_key="settings.admin.llmConfig.types.broadcast_translator",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "personality_translation": LLMTypeMetadata(
        llm_type="personality_translation",
        display_name="Personality Translator",
        description_key="settings.admin.llmConfig.types.personality_translation",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    # --- Briefing (Today dashboard) ---
    "briefing": LLMTypeMetadata(
        llm_type="briefing",
        display_name="Briefing (Greeting + Synthesis)",
        description_key="settings.admin.llmConfig.types.briefing",
        required_capabilities=[],
        power_tier=POWER_TIER_MEDIUM,
    ),
    "telephony_synthesis": LLMTypeMetadata(
        llm_type="telephony_synthesis",
        display_name="Telephony Return Synthesis",
        description_key="settings.admin.llmConfig.types.telephony_synthesis",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    # --- Relations (personal CRM) ---
    "relation_debrief": LLMTypeMetadata(
        llm_type="relation_debrief",
        display_name="Relationship Debrief",
        description_key="settings.admin.llmConfig.types.relation_debrief",
        # Structured output: the debrief is rendered as fields, not prose, so a
        # model that cannot answer a schema cannot serve this slot.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
    ),
    # --- Specialized ---
    "voice_comment": LLMTypeMetadata(
        llm_type="voice_comment",
        display_name="Voice Comment",
        description_key="settings.admin.llmConfig.types.voice_comment",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "mcp_description": LLMTypeMetadata(
        llm_type="mcp_description",
        display_name="MCP Description",
        description_key="settings.admin.llmConfig.types.mcp_description",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "mcp_app_react_agent": LLMTypeMetadata(
        llm_type="mcp_app_react_agent",
        display_name="MCP App (ReAct)",
        description_key="settings.admin.llmConfig.types.mcp_app_react_agent",
        required_capabilities=["tools"],
        power_tier=POWER_TIER_HIGH,
    ),
    "vision_analysis": LLMTypeMetadata(
        llm_type="vision_analysis",
        display_name="Vision Analysis",
        description_key="settings.admin.llmConfig.types.vision_analysis",
        required_capabilities=["vision"],
        power_tier=POWER_TIER_HIGH,
    ),
    # Documents whose words are pictures, read one page per call (owner request 2026-11-26).
    "document_ocr": LLMTypeMetadata(
        llm_type="document_ocr",
        display_name="Document OCR",
        description_key="settings.admin.llmConfig.types.document_ocr",
        required_capabilities=["vision"],
        power_tier=POWER_TIER_HIGH,
    ),
    # A set of documents transcribed into ONE record type, a document per call: what an
    # artefact made from whole documents reads instead of excerpts (2026-12-24).
    "document_extraction": LLMTypeMetadata(
        llm_type="document_extraction",
        display_name="Document Extraction",
        description_key="settings.admin.llmConfig.types.document_extraction",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    "skill_description_translator": LLMTypeMetadata(
        llm_type="skill_description_translator",
        display_name="Skill Description Translator",
        description_key="settings.admin.llmConfig.types.skill_description_translator",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "diagnostician": LLMTypeMetadata(
        llm_type="diagnostician",
        display_name="Platform Diagnostician",
        description_key="settings.admin.llmConfig.types.diagnostician",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    # The model that lives in an account an administrator declared lived in (spec
    # 2026-12-22): its own loop, whose gestures are tools.
    RESIDENT_MIND_LLM_TYPE: LLMTypeMetadata(
        llm_type=RESIDENT_MIND_LLM_TYPE,
        display_name="Autonomous Account",
        description_key="settings.admin.llmConfig.types.resident_mind",
        required_capabilities=["tools"],
        power_tier=POWER_TIER_HIGH,
    ),
    "compaction": LLMTypeMetadata(
        llm_type="compaction",
        display_name="Context Compaction",
        description_key="settings.admin.llmConfig.types.compaction",
        required_capabilities=[],
        power_tier=POWER_TIER_MEDIUM,
    ),
    "subagent": LLMTypeMetadata(
        llm_type="subagent",
        # ADR-083: drives a scoped ReAct loop (read-only tools, tight iteration
        # budget) — mirrors the "MCP Iterative (ReAct)" naming of mcp_react_agent.
        # llm_type id stays "subagent" — DB rows, config overrides, code refs
        # (get_llm("subagent")) are unaffected by this display change.
        display_name="Sub-Agent (ReAct)",
        description_key="settings.admin.llmConfig.types.subagent",
        required_capabilities=["tools"],
        power_tier=POWER_TIER_HIGH,
    ),
    "journal_extraction": LLMTypeMetadata(
        llm_type="journal_extraction",
        display_name="Journal Extraction",
        description_key="settings.admin.llmConfig.types.journal_extraction",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "journal_consolidation": LLMTypeMetadata(
        llm_type="journal_consolidation",
        display_name="Journal Consolidation",
        description_key="settings.admin.llmConfig.types.journal_consolidation",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    # ADR-062: Initiative Phase + MCP ReAct
    "initiative": LLMTypeMetadata(
        llm_type="initiative",
        display_name="Initiative Node",
        description_key="settings.admin.llmConfig.types.initiative",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    "mcp_react_agent": LLMTypeMetadata(
        llm_type="mcp_react_agent",
        display_name="MCP Iterative (ReAct)",
        description_key="settings.admin.llmConfig.types.mcp_react_agent",
        required_capabilities=["tools"],
        power_tier=POWER_TIER_HIGH,
    ),
    # ADR-070: ReAct Execution Mode
    "react_agent": LLMTypeMetadata(
        llm_type="react_agent",
        display_name="ReAct Agent",
        description_key="settings.admin.llmConfig.types.react_agent",
        required_capabilities=["tools"],
        power_tier=POWER_TIER_HIGH,
    ),
    # Psyche Engine (evolution)
    "psyche_summary": LLMTypeMetadata(
        llm_type="psyche_summary",
        display_name="Psyche Summary",
        description_key="settings.admin.llmConfig.types.psyche_summary",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    # AI Image Generation (evolution)
    "image_generation": LLMTypeMetadata(
        llm_type="image_generation",
        display_name="Image Generation",
        description_key="settings.admin.llmConfig.types.image_generation",
        required_capabilities=[],  # Images API, not chat completions
        required_kind=LLMModelKindEnum.image,
    ),
    # Image prompt enhancement (ADR-315): an optional rewrite of an image prompt
    # with recognised prompting techniques, before the image model is called --
    # only for the accounts that turned it on.
    "image_prompt_enhancement": LLMTypeMetadata(
        llm_type="image_prompt_enhancement",
        display_name="Image Prompt Enhancement",
        description_key="settings.admin.llmConfig.types.image_prompt_enhancement",
        # Verified at the call site: this slot asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
    ),
    # E-mail digest (ADR-287): one short structured call per NEW message, then
    # cached -- what "summarise my unread e-mails" and a morning routine reason over.
    "email_digest": LLMTypeMetadata(
        llm_type="email_digest",
        display_name="Email Digest",
        description_key="settings.admin.llmConfig.types.email_digest",
        # Verified at the call site: this slot asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    # What LIA does from the Tools (ADR-372): one short structured call a click asks
    # for: a rewrite, a translation, a date read from a sentence. A row of its own, so an
    # administrator can size it apart from what the assistant writes.
    "tool_assist": LLMTypeMetadata(
        llm_type="tool_assist",
        display_name="Tool Assist",
        description_key="settings.admin.llmConfig.types.tool_assist",
        # Verified at the call site: this slot asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    # The inbox analysis of the Tools (2026-11-24): two short structured calls about one
    # mail, out of any turn. A slot each, so an administrator sizes the sort, asked for every
    # mail, apart from the brief, asked for a mail worth reading about which something is known.
    MAIL_ANALYSIS_SORT_LLM_TYPE: LLMTypeMetadata(
        llm_type=MAIL_ANALYSIS_SORT_LLM_TYPE,
        display_name="Mail Analysis Sort",
        description_key=f"settings.admin.llmConfig.types.{MAIL_ANALYSIS_SORT_LLM_TYPE}",
        # The call asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    MAIL_ANALYSIS_BRIEF_LLM_TYPE: LLMTypeMetadata(
        llm_type=MAIL_ANALYSIS_BRIEF_LLM_TYPE,
        display_name="Mail Analysis Brief",
        description_key=f"settings.admin.llmConfig.types.{MAIL_ANALYSIS_BRIEF_LLM_TYPE}",
        # The call asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    # The Media section's AI (lot H): what a click asks about tonight's programmes and films —
    # the reasons of tonight's picks, a search's filters, why watch a work — and, apart, the
    # translation of a synopsis in another language than the reader's. A row each, so an
    # administrator sizes the curator apart from the translation.
    MEDIA_CURATOR_LLM_TYPE: LLMTypeMetadata(
        llm_type=MEDIA_CURATOR_LLM_TYPE,
        display_name="Media Curator",
        description_key=f"settings.admin.llmConfig.types.{MEDIA_CURATOR_LLM_TYPE}",
        # The call asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
    ),
    MEDIA_TRANSLATION_LLM_TYPE: LLMTypeMetadata(
        llm_type=MEDIA_TRANSLATION_LLM_TYPE,
        display_name="Media Translation",
        description_key=f"settings.admin.llmConfig.types.{MEDIA_TRANSLATION_LLM_TYPE}",
        # The call asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
    ),
    # The contract « Terminé quand… » of a ticket (lot 29b): after a run that ran to its end,
    # one short structured call judges each point the owner wrote against the answer and the
    # acts the register holds. A row of its own: it decides whether LIA runs again.
    WORKBOARD_CONTRACT_JUDGE_LLM_TYPE: LLMTypeMetadata(
        llm_type=WORKBOARD_CONTRACT_JUDGE_LLM_TYPE,
        display_name="Workboard Contract Judge",
        description_key=f"settings.admin.llmConfig.types.{WORKBOARD_CONTRACT_JUDGE_LLM_TYPE}",
        # The call asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    "document_generation": LLMTypeMetadata(
        llm_type="document_generation",
        display_name="Document Generation",
        description_key="settings.admin.llmConfig.types.document_generation",
        # Verified at the call site: this slot asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    # Interactive pages (ADR-370): writes one whole page in one structured-output
    # call, several times a document's length: a row of its own, so tuning one
    # never moves the other.
    "interactive_page": LLMTypeMetadata(
        llm_type="interactive_page",
        display_name="Interactive Page",
        description_key="settings.admin.llmConfig.types.interactive_page",
        # Verified at the call site: this slot asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    "meeting_template_selection": LLMTypeMetadata(
        llm_type="meeting_template_selection",
        display_name="Meeting template selection (Jev)",
        description_key="settings.admin.llmConfig.types.meeting_template_selection",
        required_capabilities=[],
        required_kind=LLMModelKindEnum.decision,
    ),
    # Meeting minutes (ADR-258): one structured-output call over a whole
    # transcript (an hour of speech is ~12-15k tokens) filling the user's template.
    "meeting_synthesis": LLMTypeMetadata(
        llm_type="meeting_synthesis",
        display_name="Meeting Minutes Synthesis",
        description_key="settings.admin.llmConfig.types.meeting_synthesis",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    # Voice STT (when user opts into the remote provider for the voice mode).
    # Token-based sampling caps don't apply (STT is audio-billed); the
    # admin form should hide them for kind=audio rows.
    "voice_transcription": LLMTypeMetadata(
        llm_type="voice_transcription",
        display_name="Voice Transcription (STT)",
        description_key="settings.admin.llmConfig.types.voice_transcription",
        required_capabilities=[],  # Audio API, not chat completions
        required_kind=LLMModelKindEnum.audio,
    ),
    # Voice TTS — provider/model selection for the voice comments synthesis.
    # The voice (male + female) and the provider-specific tuning (speed,
    # response_format, rate, pitch, volume, voice_settings, …) live inside
    # ``provider_config`` JSONB so the admin form can render the right
    # inputs per provider (cf. ADR-081).
    "voice_tts": LLMTypeMetadata(
        llm_type="voice_tts",
        display_name="Voice Synthesis (TTS)",
        description_key="settings.admin.llmConfig.types.voice_tts",
        required_capabilities=[],  # TTS API, not chat completions
        required_kind=LLMModelKindEnum.tts,
    ),
    # Personal radio (ADR-324): a segment is written, checked and voiced by
    # the radio's OWN slots, so an administrator tunes the station apart from
    # the chat. The three model slots ask for a schema (verified at the call
    # site); the voice slot names the engine a session is cast from.
    "radio_writer": LLMTypeMetadata(
        llm_type="radio_writer",
        display_name="Radio Script Writer",
        description_key="settings.admin.llmConfig.types.radio_writer",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    "radio_analyst": LLMTypeMetadata(
        llm_type="radio_analyst",
        display_name="Radio Expert Analyst",
        description_key="settings.admin.llmConfig.types.radio_analyst",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    "radio_verifier": LLMTypeMetadata(
        llm_type="radio_verifier",
        display_name="Radio Fact Verifier",
        description_key="settings.admin.llmConfig.types.radio_verifier",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    # The radio page's article, translated when the listener opens it: one
    # schema-bound answer per article, billed to that listener (ADR-324).
    "radio_translator": LLMTypeMetadata(
        llm_type="radio_translator",
        display_name="Radio Article Translator",
        description_key="settings.admin.llmConfig.types.radio_translator",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
    ),
    "radio_voice": LLMTypeMetadata(
        llm_type="radio_voice",
        display_name="Radio Voices (TTS)",
        description_key="settings.admin.llmConfig.types.radio_voice",
        required_capabilities=[],  # TTS API, not chat completions
        required_kind=LLMModelKindEnum.tts,
    ),
}


#: The decision model every JEV slot runs by default: the version every gate of
#: ``jev_gates.py`` was last read on (2026-12-18). A slot's model and its thresholds are
#: one qualified pair, moved in ONE change (ADR-325 amendment 2026-12-18), and a
#: migration carries the version's catalogue row to upgraded instances
#: (``test_jev_gates.py`` holds the three together).
JEV_DECISION_MODEL = "jev-1.16.0"

# --- Defaults: production's configuration ---
# The configuration production ran on 2026-12-05 (owner's decision; read with a
# read-only session), every field of every slot except the voices of the speech
# slots: a voice belongs to the account that chose it, and a fresh install speaks
# with the defaults its provider ships (``voice/factory.py``). This is what a slot
# with no row in ``llm_config_overrides`` runs, what the admin screen's Reset button
# restores, and what a fresh install starts from: the installer seeds no LLM row
# (``llm_config_seed.sql``, ADR-215 amendment 2026-12-05). The Writing slot's budgets
# stay environment-backed (``llm_defaults_for_slot``). The sampling fields of a speech
# or decision slot are placeholders its client never sends, and a provider that
# refuses a sampling value while it thinks has it omitted at call time.
LLM_DEFAULTS: dict[str, LLMAgentConfig] = {
    # --- Pipeline ---
    "semantic_pivot": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="none", exclude_from_output=True),
    ),
    "query_analyzer": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=1.7,
        max_tokens=10_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="none", exclude_from_output=True),
    ),
    "planner": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=1.6,
        max_tokens=100_000,
        timeout_seconds=600.0,
        reasoning_effort=ReasoningIntent(level="none", exclude_from_output=True),
    ),
    "semantic_validator": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="none", exclude_from_output=True),
    ),
    "initiative": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "react_agent": LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=600.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    "compaction": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=300.0,
        reasoning_effort=ReasoningIntent(level="low", exclude_from_output=True),
    ),
    # --- Response ---
    "response": LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.1,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    # --- Domain agents ---
    "emails_agent": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "browser_agent": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.2,
        top_p=0.9,
        frequency_penalty=0.0,
        presence_penalty=2.0,
        max_tokens=100_000,
        timeout_seconds=300.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "subagent": LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=300.0,
        reasoning_effort=ReasoningIntent(level="high"),
    ),
    "mcp_react_agent": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "mcp_app_react_agent": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=300.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    # --- HITL (human in the loop) ---
    "hitl_classifier": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "hitl_question_generator": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.7,
        presence_penalty=0.3,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "hitl_plan_approval_question_generator": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.7,
        presence_penalty=0.3,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    # --- Memory & journals ---
    "memory_extraction": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "memory_reference_extraction": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "memory_reference_resolution": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "open_loop_extraction": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "journal_extraction": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "journal_consolidation": LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=600.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    "psyche_summary": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.7,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "relation_debrief": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.4,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    # --- Proactivity ---
    "interest_extraction": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "interest_content": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "heartbeat_decision": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "heartbeat_message": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "discussion_context": LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=900.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    "discussion_decision": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.3,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "discussion_message": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.7,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    # --- Briefing ---
    "briefing": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.7,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="none", exclude_from_output=True),
    ),
    # --- Tools & e-mails ---
    "tool_assist": LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    "email_digest": LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    MAIL_ANALYSIS_SORT_LLM_TYPE: LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="high"),
    ),
    MAIL_ANALYSIS_BRIEF_LLM_TYPE: LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="high"),
    ),
    # --- Stay informed (News, Media) ---
    NEWS_TRANSLATION_SLOT: LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    NEWS_ARTICLE_SLOT: LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    NEWS_CURATOR_SLOT: LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    MEDIA_CURATOR_LLM_TYPE: LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    MEDIA_TRANSLATION_LLM_TYPE: LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    # --- Document (meetings, workboard, writing) ---
    "meeting_synthesis": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=600.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    WORKBOARD_CONTRACT_JUDGE_LLM_TYPE: LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    WRITING_ASSIST_SLOT: LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=WRITING_ASSIST_OUTPUT_TOKENS,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    # --- Practise (focus, theatre, languages) ---
    "focus_coach": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "theatre_research": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "theatre_actor": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "theatre_feedback": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "language_partner": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium"),
    ),
    "language_coach": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    # --- Documents & images ---
    "document_generation": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=300.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "interactive_page": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=300.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "document_ocr": LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=300.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    # Starts as the answer's own slot, the one the measurements ran on, with the call time of
    # the document slots (a transcription writes about as much as it reads) and no penalty
    # on repetition: every record repeats its field names, and a value is copied as written.
    "document_extraction": LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=300.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    "vision_analysis": LLMAgentConfig(
        provider="deepseek",
        model="deepseek-flash",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=300.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    "image_generation": LLMAgentConfig(
        provider="openai",
        model="gpt-image-2.6-flare",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=20_000,
        timeout_seconds=240.0,
    ),
    "image_prompt_enhancement": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.4,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    # --- Voice & telephony ---
    "voice_transcription": LLMAgentConfig(
        provider="elevenlabs",
        model="scribe_v2",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,
        timeout_seconds=60.0,
    ),
    "voice_tts": LLMAgentConfig(
        provider="fishaudio",
        # Fish Audio's free model, which « replaces s2.1-pro-free » (changelog
        # 2026-12-02); `latency: "low"` « is not available » on it (pricing page,
        # read 2026-12-17), so the default stays "balanced".
        model="s3-pro-free",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=60.0,
        provider_config='{"latency":"balanced","output_format":"pcm_44100"}',
    ),
    "voice_comment": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="none", exclude_from_output=True),
    ),
    "telephony_synthesis": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.4,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    # --- Personal radio ---
    "radio_writer": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.6,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "radio_analyst": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.3,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "radio_verifier": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "radio_translator": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "radio_voice": LLMAgentConfig(
        provider="fishaudio",
        model="s3-pro-free",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,
        timeout_seconds=60.0,
        provider_config='{"output_format":"pcm_44100","transport":"http"}',
    ),
    # --- LIA World ---
    "world_message_translator": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50_000,
        timeout_seconds=10.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "world_companion_remarks": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10_000,
        timeout_seconds=15.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    # --- Platform ---
    "mcp_description": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.3,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "skill_description_translator": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "broadcast_translator": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.3,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "personality_translation": LLMAgentConfig(
        provider="anthropic",
        model="claude-haiku-5-5",
        temperature=0.3,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    "diagnostician": LLMAgentConfig(
        provider="anthropic",
        model="claude-sonnet-5-5",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=100_000,
        timeout_seconds=300.0,
        reasoning_effort=ReasoningIntent(level="medium", exclude_from_output=True),
    ),
    # --- Native decisions (JEV) ---
    # Every slot names ``JEV_DECISION_MODEL``: the version the gates were read on.
    "jev_execution_mode": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=5.0,
    ),
    "jev_parameter_kind": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=5.0,
    ),
    "jev_hitl_exclusion": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
    "jev_hitl_rejection": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
    "jev_memory_reference_presence": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
    "jev_consultation_path": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
    "jev_consultation_bounded": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
    "jev_email_classification": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=5.0,
    ),
    "jev_event_classification": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=5.0,
    ),
    "jev_radio_verification": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
    "jev_news_categories": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
    "jev_memory_pin": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
    "jev_psyche_appraisal": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
    "jev_story_repeat": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
    # One request for a search's candidates (up to JEV_PASSAGE_RERANK_MAX_PASSAGES): median
    # 171-197 ms, p95 258-393 ms from the development host (2026-12-18).
    "jev_passage_rerank": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
    # One request for the facts of a person nearest to a message (up to
    # JEV_MEMORY_SELECTION_MAX_FACTS_CEILING): at 200 facts, median 309 ms, p95 469 ms,
    # largest 498 ms of 60 requests from the development host (2026-12-22). The timeout
    # is one and a half times that, rounded up to the half second: the call sits on
    # the turn's path, and a provider that is down costs it once a turn.
    "jev_memory_selection": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=1.0,
    ),
    "meeting_template_selection": LLMAgentConfig(
        provider="typesafe",
        model=JEV_DECISION_MODEL,
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
}

# A lived-in account's holder runs the loop's own default until an administrator chooses
# otherwise (spec 2026-12-22): mirrored from that slot, never typed a second time.
LLM_DEFAULTS[RESIDENT_MIND_LLM_TYPE] = LLM_DEFAULTS["react_agent"].model_copy()

# NOTE: The legacy ``IMAGE_GENERATION_MODELS`` constant was removed in the
# v1.x DB-source-of-truth release. The list of image-generation models now
# comes from ``ImageOptionsCache.get_models_grouped_by_provider()`` (DISTINCT
# on ``image_generation_pricing``). To declare a new image model an admin
# adds its 9 (model, quality, size) pricing rows in Tarification LLM Image —
# the model becomes immediately selectable in Configuration LLM and in the
# user-facing Preferences via ``GET /image-generation/options``.


# Native decisions share transport capabilities, while each owns its saved
# configuration and hot switch (its default is declared in ``LLM_DEFAULTS``).
for _slot, _name in (
    ("jev_radio_verification", "Radio verification (Jev)"),
    ("jev_consultation_path", "Known consultation paths (Jev)"),
    ("jev_consultation_bounded", "Bounded consultations (Jev)"),
    ("jev_hitl_exclusion", "HITL item exclusions (Jev)"),
    ("jev_memory_reference_presence", "Memory reference presence (Jev)"),
    ("jev_hitl_rejection", "Complete HITL rejection (Jev)"),
    ("jev_parameter_kind", "Guarded parameter values (Jev)"),
    ("jev_email_classification", "Email category, priority and expected reply (Jev)"),
    ("jev_event_classification", "Appointment category (Jev)"),
    ("jev_execution_mode", "Automatic execution engine (Jev)"),
    ("jev_news_categories", "News categories and advertising (Jev)"),
    ("jev_memory_pin", "Lasting or passing memory (Jev)"),
    ("jev_story_repeat", "Story already told, observation (Jev)"),
    ("jev_psyche_appraisal", "Exchange appraisal beside the self-report, observation (Jev)"),
    ("jev_passage_rerank", "Knowledge space passages, reranked or observed (Jev)"),
    ("jev_memory_selection", "Memories to have in mind, added (Jev)"),
):
    LLM_TYPES_REGISTRY[_slot] = LLMTypeMetadata(
        llm_type=_slot,
        display_name=_name,
        description_key=f"settings.admin.llmConfig.types.{_slot}",
        required_capabilities=[],
        required_kind=LLMModelKindEnum.decision,
    )

# Independent discussion stages: each owns its slot (its default is declared in ``LLM_DEFAULTS``).
for _discussion_slot, _discussion_name, _discussion_capabilities, _discussion_tier in (
    ("discussion_context", "Discussion Context", ["structured_output"], POWER_TIER_HIGH),
    ("discussion_decision", "Discussion Decision", ["structured_output"], POWER_TIER_LOW),
    ("discussion_message", "Discussion Message", [], POWER_TIER_LOW),
):
    LLM_TYPES_REGISTRY[_discussion_slot] = LLMTypeMetadata(
        llm_type=_discussion_slot,
        display_name=_discussion_name,
        description_key=f"settings.admin.llmConfig.types.{_discussion_slot}",
        required_capabilities=_discussion_capabilities,
        power_tier=_discussion_tier,
    )

# Validate that REGISTRY and DEFAULTS are synchronized
assert set(LLM_TYPES_REGISTRY.keys()) == set(LLM_DEFAULTS.keys()), (
    f"LLM_TYPES_REGISTRY and LLM_DEFAULTS keys mismatch: "
    f"registry_only={set(LLM_TYPES_REGISTRY.keys()) - set(LLM_DEFAULTS.keys())}, "
    f"defaults_only={set(LLM_DEFAULTS.keys()) - set(LLM_TYPES_REGISTRY.keys())}"
)


# ============================================================================
# THE ADMIN SCREEN'S RUBRICS (owner, 2026-12-01)
# ============================================================================
# ONE declaration of the rubric each slot stands in and of the order the screen
# draws them in: the slots of one feature follow each other, and every native
# decision (Jev) stands under its own rubric, whatever it decides about. A slot
# missing here, or filed twice, stops the import (ADR-085: a registry keyed by a
# domain value is held complete where it is declared).
LLM_CATEGORY_LAYOUT: dict[str, tuple[str, ...]] = {
    CATEGORY_PIPELINE: (
        "semantic_pivot",
        "query_analyzer",
        "planner",
        "semantic_validator",
        "initiative",
        "react_agent",
        "compaction",
    ),
    CATEGORY_QUERY_RESPONSE: ("response",),
    CATEGORY_DOMAIN_AGENTS: (
        "emails_agent",
        "browser_agent",
        "subagent",
        "mcp_react_agent",
        "mcp_app_react_agent",
    ),
    CATEGORY_HITL: (
        "hitl_classifier",
        "hitl_question_generator",
        "hitl_plan_approval_question_generator",
    ),
    CATEGORY_MEMORY: (
        "memory_extraction",
        "memory_reference_extraction",
        "memory_reference_resolution",
        "open_loop_extraction",
        "journal_extraction",
        "journal_consolidation",
        "psyche_summary",
        "relation_debrief",
    ),
    CATEGORY_PROACTIVITY: (
        "interest_extraction",
        "interest_content",
        "heartbeat_decision",
        "heartbeat_message",
        "discussion_context",
        "discussion_decision",
        "discussion_message",
    ),
    CATEGORY_BRIEFING: ("briefing",),
    CATEGORY_TOOLS: (
        "tool_assist",
        "email_digest",
        MAIL_ANALYSIS_SORT_LLM_TYPE,
        MAIL_ANALYSIS_BRIEF_LLM_TYPE,
    ),
    CATEGORY_INFORM: (
        NEWS_TRANSLATION_SLOT,
        NEWS_ARTICLE_SLOT,
        NEWS_CURATOR_SLOT,
        MEDIA_CURATOR_LLM_TYPE,
        MEDIA_TRANSLATION_LLM_TYPE,
    ),
    CATEGORY_DOCUMENT: (
        "meeting_synthesis",
        WORKBOARD_CONTRACT_JUDGE_LLM_TYPE,
        WRITING_ASSIST_SLOT,
    ),
    CATEGORY_TRAINING: (
        "focus_coach",
        "theatre_research",
        "theatre_actor",
        "theatre_feedback",
        "language_partner",
        "language_coach",
    ),
    CATEGORY_CREATION: (
        "document_generation",
        "interactive_page",
        "document_ocr",
        "document_extraction",
        "vision_analysis",
        "image_generation",
        "image_prompt_enhancement",
    ),
    CATEGORY_VOICE: (
        "voice_transcription",
        "voice_tts",
        "voice_comment",
        "telephony_synthesis",
    ),
    CATEGORY_RADIO: (
        "radio_writer",
        "radio_analyst",
        "radio_verifier",
        "radio_translator",
        "radio_voice",
    ),
    CATEGORY_WORLD: ("world_message_translator", "world_companion_remarks"),
    CATEGORY_PLATFORM: (
        "mcp_description",
        "skill_description_translator",
        "broadcast_translator",
        "personality_translation",
        "diagnostician",
        RESIDENT_MIND_LLM_TYPE,
    ),
    CATEGORY_JEV: (
        "jev_execution_mode",
        "jev_parameter_kind",
        "jev_hitl_exclusion",
        "jev_hitl_rejection",
        "jev_memory_reference_presence",
        "jev_memory_pin",
        "jev_story_repeat",
        "jev_psyche_appraisal",
        "jev_passage_rerank",
        "jev_memory_selection",
        "jev_consultation_path",
        "jev_consultation_bounded",
        "jev_email_classification",
        "jev_event_classification",
        "jev_radio_verification",
        "jev_news_categories",
        "meeting_template_selection",
    ),
}

# Ordered category list for UI display
LLM_CATEGORIES_ORDER = list(LLM_CATEGORY_LAYOUT)

#: Every slot in the order the admin screen lists them: rubric by rubric.
LLM_DISPLAY_ORDER: tuple[str, ...] = tuple(
    slot for slots in LLM_CATEGORY_LAYOUT.values() for slot in slots
)

_CATEGORY_OF: dict[str, str] = {
    slot: category for category, slots in LLM_CATEGORY_LAYOUT.items() for slot in slots
}

assert len(LLM_DISPLAY_ORDER) == len(_CATEGORY_OF) and set(_CATEGORY_OF) == set(
    LLM_TYPES_REGISTRY
), (
    "LLM_CATEGORY_LAYOUT must file every registered slot once: "
    f"unfiled={sorted(set(LLM_TYPES_REGISTRY) - set(_CATEGORY_OF))}, "
    f"unknown={sorted(set(_CATEGORY_OF) - set(LLM_TYPES_REGISTRY))}, "
    f"filed_twice={sorted({s for s in LLM_DISPLAY_ORDER if LLM_DISPLAY_ORDER.count(s) > 1})}"
)


def llm_category_of(llm_type: str) -> str:
    """Return the rubric the admin screen files a slot under.

    Args:
        llm_type: A registered LLM type.

    Returns:
        The rubric's identifier (a key of ``LLM_CATEGORY_LAYOUT``).

    Raises:
        KeyError: The type is not registered.
    """
    return _CATEGORY_OF[llm_type]


# Known LLM providers with display names
LLM_PROVIDERS: dict[str, str] = {
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "deepseek": "DeepSeek",
    "perplexity": "Perplexity",
    "ollama": "Ollama",
    "gemini": "Google Gemini",
    "qwen": "Qwen",
    "elevenlabs": "ElevenLabs",
    "edge": "Edge TTS (Microsoft)",
    "typesafe": "TypeSafe (Jev)",
    "fishaudio": "Fish Audio",
}

# How each CHAT provider gets its token usage accounted on streamed calls
# (ADR-220). An OpenAI-compatible provider only emits the ``usage`` object on
# a streamed response when the request asks for it — a provider capable of
# serving a streamed slot without an entry here is a silent accounting hole
# (that is exactly how the deepseek branch shipped without the flag while the
# seed put all three streamed slots on it). The adapter's behavior is pinned
# to this declaration by ``test_provider_usage_options.py`` and completeness
# is enforced at boot (``validate_provider_usage_capabilities``, ADR-085).
#
# - ``stream_usage_flag``: BaseChatOpenAI client — the adapter sets
#   ``stream_usage=True`` (applied per-request, streamed requests only, so
#   DashScope's rejection of ``stream_options`` on ``stream=false`` cannot
#   recur).
# - ``native``: the SDK carries usage without being asked (Anthropic
#   message_delta events, Gemini usage_metadata).
# - ``excluded``: deliberately NOT requested. Perplexity runs on the end
#   user's own key — requesting usage there would bill LIA for spend it does
#   not carry. Do NOT "complete" this entry.
#
# Ollama LEFT the excluded group on 2026-09-05 (ADR-220 amendment, ADR-267).
# It runs locally and its price rows are 0, but a streamed call whose usage
# never arrives completes WITHOUT usage, and ``LLMCallsWithoutUsage``
# (threshold zero, by design) fired on every turn of a streamed slot
# configured on Ollama — a false alert for a spend that exists and is simply
# free. The native client (``langchain-ollama``) carries ``prompt_eval_count``
# / ``eval_count`` on every response, streamed or not, so the ledger receives
# exact token counts at 0 EUR instead of a hole.
PROVIDER_USAGE_CAPABILITIES: dict[str, str] = {
    "openai": "stream_usage_flag",
    "qwen": "stream_usage_flag",
    "deepseek": "stream_usage_flag",
    "anthropic": "native",
    "gemini": "native",
    "ollama": "native",
    "perplexity": "excluded",
}

# ============================================================================
# EMBEDDING MODEL CAPABILITIES (ADR-242)
# ============================================================================
# Retrieval quality in LIA rests on two properties of the embedding model that
# no API response ever reports back, so they are declared here and checked at
# boot (ADR-085: a registry keyed by a domain value gets a completeness assert,
# because a silent fallback on an unknown key is how a feature dies invisibly).
#
# ``supports_task_type`` is the load-bearing one. GeminiRetrievalEmbeddings
# always sends ``task_type=RETRIEVAL_QUERY`` / ``RETRIEVAL_DOCUMENT``, and every
# retrieval threshold in the codebase is calibrated on the asymmetric encodings
# that produces. Verified against the live API on 2026-08-22:
# ``gemini-embedding-001`` genuinely honours it — cos(QUERY, DOCUMENT) = 0.871
# for the same text — while ``gemini-embedding-2`` validates the parameter and
# then returns bit-identical vectors for every task type. Switching to a model
# that ignores it is a legitimate choice, but it silently flattens the asymmetry
# and invalidates the calibration, so it must be a *loud* one.
#
# Keys are the pricing-table ids, i.e. the model without its ``models/`` prefix.


@dataclass(frozen=True)
class EmbeddingModelCapability:
    """What an embedding model can do, as far as LIA's retrieval depends on it.

    Attributes:
        supports_task_type: Whether ``task_type`` changes the returned vector.
            False means query and document land in the same symmetric space.
        max_input_tokens: Input ceiling. Gemini truncates silently past it —
            no error, no warning, just a vector for the truncated prefix.
        dimensions: Output widths the model accepts.
    """

    supports_task_type: bool
    max_input_tokens: int
    dimensions: tuple[int, ...]


EMBEDDING_MODEL_CAPABILITIES: dict[str, EmbeddingModelCapability] = {
    "gemini-embedding-001": EmbeddingModelCapability(
        supports_task_type=True,
        max_input_tokens=2048,
        dimensions=(768, 1536, 3072),
    ),
    "gemini-embedding-2": EmbeddingModelCapability(
        supports_task_type=False,
        max_input_tokens=8192,
        dimensions=(768, 1536, 3072),
    ),
    "gemini-embedding-2-preview": EmbeddingModelCapability(
        supports_task_type=False,
        max_input_tokens=8192,
        dimensions=(768, 1536, 3072),
    ),
}
