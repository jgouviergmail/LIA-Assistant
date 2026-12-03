"""
LLM Configuration Constants — Single source of truth for LLM types and defaults.

LLM_TYPES_REGISTRY: Metadata for each LLM type (display name, category, capabilities).
LLM_DEFAULTS: Proven default values extracted from production .env (code = source of truth).

Resolution flow: LLM_DEFAULTS (code) → DB override (if exists) → Effective config.
Reset button restores these proven defaults.

Created: 2026-03-08
"""

from dataclasses import dataclass

from src.core.constants import (
    EMAIL_DIGEST_MAX_OUTPUT_TOKENS,
    FOCUS_COACH_MAX_OUTPUT_TOKENS,
    IMAGE_PROMPT_ENHANCEMENT_MAX_OUTPUT_TOKENS,
    LANGUAGE_COACH_MAX_OUTPUT_TOKENS,
    MAIL_ANALYSIS_BRIEF_LLM_TYPE,
    MAIL_ANALYSIS_BRIEF_MAX_OUTPUT_TOKENS,
    MAIL_ANALYSIS_SORT_LLM_TYPE,
    MAIL_ANALYSIS_SORT_MAX_OUTPUT_TOKENS,
    MEDIA_CURATOR_LLM_TYPE,
    MEDIA_CURATOR_MAX_OUTPUT_TOKENS,
    MEDIA_TRANSLATION_LLM_TYPE,
    MEDIA_TRANSLATION_MAX_OUTPUT_TOKENS,
    NEWS_AI_OUTPUT_TOKENS,
    NEWS_ARTICLE_SLOT,
    NEWS_CURATOR_SLOT,
    NEWS_TRANSLATION_OUTPUT_TOKENS,
    NEWS_TRANSLATION_SLOT,
    TOOL_ASSIST_MAX_OUTPUT_TOKENS,
    TRAINING_ACTOR_MAX_OUTPUT_TOKENS,
    TRAINING_FEEDBACK_MAX_OUTPUT_TOKENS,
    TRAINING_MODEL_TIMEOUT_SECONDS,
    TRAINING_RESEARCH_MAX_OUTPUT_TOKENS,
    TRAINING_RESEARCH_TIMEOUT_SECONDS,
    WORKBOARD_CONTRACT_JUDGE_LLM_TYPE,
    WORKBOARD_CONTRACT_JUDGE_MAX_OUTPUT_TOKENS,
    WRITING_ASSIST_OUTPUT_TOKENS,
    WRITING_ASSIST_SLOT,
)
from src.core.llm_agent_config import LLMAgentConfig
from src.core.reasoning_intent import ReasoningIntent
from src.domains.llm.models import LLMModelKindEnum

# --- LLM Type Metadata ---


# Power tier constants — visual indicator of the computational weight of an LLM slot.
# Assigned per LLM type (not per model) so admins can see at a glance which slots
# require expensive models vs. lightweight ones.
POWER_TIER_CRITICAL = "critical"  # Red pastel — needs the most powerful model available
POWER_TIER_HIGH = "high"  # Orange pastel — needs a strong reasoning model
POWER_TIER_MEDIUM = "medium"  # Blue pastel — moderate capability sufficient
POWER_TIER_LOW = "low"  # Green pastel — lightweight model sufficient
# None → no visual indicator (special-purpose slots like image_generation)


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
        power_tier=POWER_TIER_LOW,
    ),
    "theatre_actor": LLMTypeMetadata(
        llm_type="theatre_actor",
        display_name="Theatre Actor",
        description_key="settings.admin.llmConfig.types.theatre_actor",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "language_coach": LLMTypeMetadata(
        llm_type="language_coach",
        display_name="Language Coach",
        description_key="settings.admin.llmConfig.types.language_coach",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "theatre_feedback": LLMTypeMetadata(
        llm_type="theatre_feedback",
        display_name="Theatre Coach",
        description_key="settings.admin.llmConfig.types.theatre_feedback",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
    ),
    "focus_coach": LLMTypeMetadata(
        llm_type="focus_coach",
        display_name="Focus Coach",
        description_key="settings.admin.llmConfig.types.focus_coach",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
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
        power_tier=POWER_TIER_LOW,
    ),
    WRITING_ASSIST_SLOT: LLMTypeMetadata(
        llm_type=WRITING_ASSIST_SLOT,
        display_name="Writing Assistant",
        description_key="settings.admin.llmConfig.types.writing_assist",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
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
        power_tier=POWER_TIER_LOW,
    ),
    # --- Pipeline (execution order) ---
    "semantic_pivot": LLMTypeMetadata(
        llm_type="semantic_pivot",
        display_name="Semantic Pivot",
        description_key="settings.admin.llmConfig.types.semantic_pivot",
        required_capabilities=[],
        power_tier=POWER_TIER_MEDIUM,
    ),
    "query_analyzer": LLMTypeMetadata(
        llm_type="query_analyzer",
        display_name="Query Analyzer",
        description_key="settings.admin.llmConfig.types.query_analyzer",
        # Verified at the call site: this slot asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    "planner": LLMTypeMetadata(
        llm_type="planner",
        display_name="Planner",
        description_key="settings.admin.llmConfig.types.planner",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    "semantic_validator": LLMTypeMetadata(
        llm_type="semantic_validator",
        display_name="Semantic Validator",
        description_key="settings.admin.llmConfig.types.semantic_validator",
        # Verified at the call site: this slot asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_MEDIUM,
    ),
    # --- Domain Agents ---
    "emails_agent": LLMTypeMetadata(
        llm_type="emails_agent",
        display_name="Emails Agent",
        description_key="settings.admin.llmConfig.types.emails_agent",
        required_capabilities=["tools"],
        power_tier=POWER_TIER_LOW,
    ),
    "browser_agent": LLMTypeMetadata(
        llm_type="browser_agent",
        display_name="Browser Agent (ReAct)",
        description_key="settings.admin.llmConfig.types.browser_agent",
        required_capabilities=["tools"],
        power_tier=POWER_TIER_HIGH,
    ),
    # --- Query & Response ---
    "query_agent": LLMTypeMetadata(
        llm_type="query_agent",
        display_name="Query Agent",
        description_key="settings.admin.llmConfig.types.query_agent",
        required_capabilities=["tools"],
        power_tier=POWER_TIER_HIGH,
    ),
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
        power_tier=POWER_TIER_HIGH,
    ),
    "hitl_plan_approval_question_generator": LLMTypeMetadata(
        llm_type="hitl_plan_approval_question_generator",
        display_name="HITL Plan Approval",
        description_key="settings.admin.llmConfig.types.hitl_plan_approval_question_generator",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    # --- Memory ---
    "memory_extraction": LLMTypeMetadata(
        llm_type="memory_extraction",
        display_name="Memory Extraction",
        description_key="settings.admin.llmConfig.types.memory_extraction",
        required_capabilities=[],
        power_tier=POWER_TIER_MEDIUM,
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
        power_tier=POWER_TIER_MEDIUM,
    ),
    # --- Background ---
    "interest_extraction": LLMTypeMetadata(
        llm_type="interest_extraction",
        display_name="Interest Extraction",
        description_key="settings.admin.llmConfig.types.interest_extraction",
        required_capabilities=[],
        power_tier=POWER_TIER_MEDIUM,
    ),
    "interest_content": LLMTypeMetadata(
        llm_type="interest_content",
        display_name="Interest Content",
        description_key="settings.admin.llmConfig.types.interest_content",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    "heartbeat_decision": LLMTypeMetadata(
        llm_type="heartbeat_decision",
        display_name="Heartbeat Decision",
        description_key="settings.admin.llmConfig.types.heartbeat_decision",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_HIGH,
    ),
    "heartbeat_message": LLMTypeMetadata(
        llm_type="heartbeat_message",
        display_name="Heartbeat Message",
        description_key="settings.admin.llmConfig.types.heartbeat_message",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
    ),
    "broadcast_translator": LLMTypeMetadata(
        llm_type="broadcast_translator",
        display_name="Broadcast Translator",
        description_key="settings.admin.llmConfig.types.broadcast_translator",
        required_capabilities=[],
        power_tier=POWER_TIER_MEDIUM,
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
        power_tier=POWER_TIER_LOW,
    ),
    "telephony_synthesis": LLMTypeMetadata(
        llm_type="telephony_synthesis",
        display_name="Telephony Return Synthesis",
        description_key="settings.admin.llmConfig.types.telephony_synthesis",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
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
        power_tier=POWER_TIER_MEDIUM,
    ),
    "mcp_description": LLMTypeMetadata(
        llm_type="mcp_description",
        display_name="MCP Description",
        description_key="settings.admin.llmConfig.types.mcp_description",
        required_capabilities=[],
        power_tier=POWER_TIER_MEDIUM,
    ),
    "mcp_app_react_agent": LLMTypeMetadata(
        llm_type="mcp_app_react_agent",
        display_name="MCP App (ReAct)",
        description_key="settings.admin.llmConfig.types.mcp_app_react_agent",
        required_capabilities=["tools"],
        power_tier=POWER_TIER_CRITICAL,
    ),
    "vision_analysis": LLMTypeMetadata(
        llm_type="vision_analysis",
        display_name="Vision Analysis",
        description_key="settings.admin.llmConfig.types.vision_analysis",
        required_capabilities=["vision"],
        power_tier=POWER_TIER_MEDIUM,
    ),
    # Documents whose words are pictures, read one page per call (owner request 2026-11-26).
    "document_ocr": LLMTypeMetadata(
        llm_type="document_ocr",
        display_name="Document OCR",
        description_key="settings.admin.llmConfig.types.document_ocr",
        required_capabilities=["vision"],
        power_tier=POWER_TIER_MEDIUM,
    ),
    "skill_description_translator": LLMTypeMetadata(
        llm_type="skill_description_translator",
        display_name="Skill Description Translator",
        description_key="settings.admin.llmConfig.types.skill_description_translator",
        required_capabilities=[],
        power_tier=POWER_TIER_MEDIUM,
    ),
    "evaluator": LLMTypeMetadata(
        llm_type="evaluator",
        display_name="Evaluator (LLM-as-Judge)",
        description_key="settings.admin.llmConfig.types.evaluator",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_MEDIUM,
    ),
    "diagnostician": LLMTypeMetadata(
        llm_type="diagnostician",
        display_name="Platform Diagnostician",
        description_key="settings.admin.llmConfig.types.diagnostician",
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_MEDIUM,
    ),
    "compaction": LLMTypeMetadata(
        llm_type="compaction",
        display_name="Context Compaction",
        description_key="settings.admin.llmConfig.types.compaction",
        required_capabilities=[],
        power_tier=POWER_TIER_HIGH,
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
        power_tier=POWER_TIER_MEDIUM,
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
        power_tier=POWER_TIER_MEDIUM,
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
        power_tier=POWER_TIER_LOW,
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
        power_tier=POWER_TIER_LOW,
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
        power_tier=POWER_TIER_LOW,
    ),
    MAIL_ANALYSIS_BRIEF_LLM_TYPE: LLMTypeMetadata(
        llm_type=MAIL_ANALYSIS_BRIEF_LLM_TYPE,
        display_name="Mail Analysis Brief",
        description_key=f"settings.admin.llmConfig.types.{MAIL_ANALYSIS_BRIEF_LLM_TYPE}",
        # The call asks the model for a schema.
        required_capabilities=["structured_output"],
        power_tier=POWER_TIER_LOW,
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
        power_tier=POWER_TIER_MEDIUM,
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
        power_tier=POWER_TIER_LOW,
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
        power_tier=POWER_TIER_MEDIUM,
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
        power_tier=POWER_TIER_MEDIUM,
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


# --- Proven Defaults (extracted from production configuration) ---
# These values are the optimized baseline for the application.
# The "Reset" button in the admin UI restores these values.
# Updated: 2026-04-08 — Merged from DEV admin UI overrides into code defaults.
# Strategy:
#   - Pipeline fast (routing, validation, resolution): openai/gpt-5-mini (reasoning_effort=minimal)
#   - Pipeline heavy (planning, analysis, initiative): qwen/qwen3.5-plus (reasoning_effort=none)
#   - Domain agents (simple): openai/gpt-4.1-nano (no reasoning)
#   - Domain agents (advanced): qwen/qwen3.5-plus (reasoning_effort=none)
#   - Query & Response: qwen/qwen3.5-plus (reasoning_effort=none)
#   - HITL & Memory: qwen/qwen3.5-plus (reasoning_effort=none)
#   - Background: qwen/qwen3.5-plus (reasoning_effort=none)
#   - Specialized: openai/gpt-5-mini (reasoning_effort=minimal) or provider-specific


LLM_DEFAULTS: dict[str, LLMAgentConfig] = {
    "theatre_research": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=TRAINING_RESEARCH_MAX_OUTPUT_TOKENS,
        timeout_seconds=TRAINING_RESEARCH_TIMEOUT_SECONDS,
    ),
    "language_partner": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=TRAINING_ACTOR_MAX_OUTPUT_TOKENS,
        timeout_seconds=TRAINING_MODEL_TIMEOUT_SECONDS,
    ),
    "theatre_actor": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=TRAINING_ACTOR_MAX_OUTPUT_TOKENS,
        timeout_seconds=TRAINING_MODEL_TIMEOUT_SECONDS,
    ),
    "language_coach": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=LANGUAGE_COACH_MAX_OUTPUT_TOKENS,
        timeout_seconds=TRAINING_MODEL_TIMEOUT_SECONDS,
    ),
    "theatre_feedback": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=TRAINING_FEEDBACK_MAX_OUTPUT_TOKENS,
        timeout_seconds=TRAINING_MODEL_TIMEOUT_SECONDS,
    ),
    "focus_coach": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=FOCUS_COACH_MAX_OUTPUT_TOKENS,
        timeout_seconds=60.0,
    ),
    NEWS_TRANSLATION_SLOT: LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=NEWS_TRANSLATION_OUTPUT_TOKENS,
        timeout_seconds=60.0,
    ),
    NEWS_ARTICLE_SLOT: LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=NEWS_AI_OUTPUT_TOKENS,
        timeout_seconds=60.0,
    ),
    NEWS_CURATOR_SLOT: LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=NEWS_AI_OUTPUT_TOKENS,
        timeout_seconds=60.0,
    ),
    WRITING_ASSIST_SLOT: LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=WRITING_ASSIST_OUTPUT_TOKENS,
        timeout_seconds=60.0,
    ),
    "world_message_translator": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=2048,
        timeout_seconds=8.0,
    ),
    # A handful of one-line remarks in the companion's voice: the slot's own
    # ``max_tokens`` is the cap of the whole lot (``short_answer_config``).
    "world_companion_remarks": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,
        timeout_seconds=15.0,
    ),
    # --- Pipeline ---
    "compaction": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10000,
        timeout_seconds=180.0,
        reasoning_effort=ReasoningIntent(budget_tokens=4096),
    ),
    "initiative": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    "planner": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10000,
        # ADR-221: p99 44.7s measured on 30d of production — 60s left 34% margin.
        timeout_seconds=90.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    "query_analyzer": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    "semantic_pivot": LLMAgentConfig(
        provider="openai",
        model="gpt-5-mini",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="minimal"),
    ),
    "semantic_validator": LLMAgentConfig(
        provider="openai",
        model="gpt-5-mini",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="minimal"),
    ),
    # --- Domain Agents ---
    "browser_agent": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.2,
        top_p=0.9,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50000,
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    "emails_agent": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=2000,
        timeout_seconds=30.0,
    ),
    "mcp_react_agent": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50000,
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(budget_tokens=16384),
    ),
    # ADR-070: ReAct Execution Mode — autonomous reasoning loop (pipeline alternative)
    "react_agent": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50000,
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(budget_tokens=16384),
    ),
    "subagent": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    # Telephony agent: a single draft-producing tool call (place_phone_call) —
    # small deterministic model, same profile as the other domain agents.
    # --- Query & Response ---
    "query_agent": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    "response": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.1,
        presence_penalty=0.0,
        max_tokens=10000,
        # ADR-221: p99 47.4s measured on 30d of production — 60s left 27% margin.
        # The chat path keeps its tighter 60s wait_for barrier (UX bound); this
        # value also covers the slot's barrier-less callers (reminders).
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    # --- HITL ---
    "hitl_classifier": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=300,
        timeout_seconds=30.0,
    ),
    "hitl_plan_approval_question_generator": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.7,
        presence_penalty=0.3,
        max_tokens=1000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    "hitl_question_generator": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.7,
        presence_penalty=0.3,
        max_tokens=1000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    # --- Memory ---
    "memory_extraction": LLMAgentConfig(
        provider="openai",
        model="gpt-5.4-mini",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    "open_loop_extraction": LLMAgentConfig(
        provider="openai",
        model="gpt-5.4-mini",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=800,
        # ADR-221: p99 35.1s measured on 30d of production — 45s left 28% margin.
        timeout_seconds=90.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    "memory_reference_extraction": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=500,
        # ADR-221: p99 15.3s measured on 30d of production — 30s left 96% margin only.
        timeout_seconds=45.0,
        # was "minimal" — invalid for non-reasoning gpt-4.1-nano (option-(a) drop).
        reasoning_effort=None,
    ),
    "memory_reference_resolution": LLMAgentConfig(
        provider="openai",
        model="gpt-5-mini",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="minimal"),
    ),
    # --- Background ---
    "briefing": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.7,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=500,
        timeout_seconds=20.0,
    ),
    # Telephony return synthesis: a single tool-less call summarizing a finished
    # call + proposing a follow-up. Low temperature (factual). The budget must
    # fit the FULL debrief-era output (ADR-174: summary + proposal_text + 6
    # debrief fields) PLUS reasoning tokens when the admin routes the type to a
    # thinking model — measured 2026-07-29 on deepseek-v4-flash effort=high: a
    # 600-token cap was consumed entirely by reasoning (empty/truncated JSON on
    # every call). Calibrated like heartbeat_decision (same shape of task).
    "telephony_synthesis": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.4,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=60.0,
    ),
    # Relationship debrief: ONE structured call over an evidence payload bounded
    # by the reader's own scope (max_items per section), so the input is small
    # and the output is five short fields. The budget is nonetheless sized for a
    # thinking model: an admin routing this slot to one would otherwise spend the
    # whole cap on reasoning and return an empty body — the defect measured on
    # telephony_synthesis, whose comment above says so.
    "relation_debrief": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.4,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=60.0,
    ),
    "broadcast_translator": LLMAgentConfig(
        provider="openai",
        model="gpt-5-mini",
        temperature=0.3,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="minimal"),
    ),
    # Personality title/description translation — preserves the previous
    # hardcoded behavior (gpt-4.1-nano, temp 0.3, 500 tokens) as code default;
    # now overridable from the admin LLM Configuration UI (N-219.1).
    "personality_translation": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.3,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=500,
        timeout_seconds=20.0,
    ),
    "heartbeat_decision": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        # ADR-221: p99 59.7s AND 2 calls beyond 60s measured on 30d of
        # production — the old 60s would have cut calls that succeed today.
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(budget_tokens=4096),
    ),
    "heartbeat_message": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    "interest_content": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10000,
        # ADR-221: p99 at the 60s bucket edge AND 1 call beyond 60s measured on
        # 30d of production — the old 60s would have cut calls that succeed.
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    "interest_extraction": LLMAgentConfig(
        provider="openai",
        model="gpt-5.4-mini",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=500,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    "journal_consolidation": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=10000,
        timeout_seconds=180.0,
        reasoning_effort=ReasoningIntent(budget_tokens=4096),
    ),
    "journal_extraction": LLMAgentConfig(
        provider="openai",
        model="gpt-5.4-mini",
        temperature=0.5,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="low"),
    ),
    "psyche_summary": LLMAgentConfig(
        provider="openai",
        model="gpt-5-mini",
        temperature=0.7,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="minimal"),
    ),
    # --- Specialized ---
    "evaluator": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,
        timeout_seconds=30.0,
    ),
    # Self-diagnostics incident diagnosis (spec 2026-08-27): cheap, factual,
    # structured-output; budget-capped by DIAGNOSTICS_DIAGNOSIS_DAILY_COST_CAP_USD.
    "diagnostician": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1200,
        timeout_seconds=45.0,
    ),
    # gpt-image-1 retires 2026-10-23; gpt-image-2 is what the reference seed
    # already pins for this slot (its llm_models row was missing until ADR-244).
    "image_generation": LLMAgentConfig(
        provider="openai",
        model="gpt-image-2",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50000,
        # What the client waited before the slot reached it: a high-quality
        # render measured 138.3 s (ADR-221 amendment 2026-11-05).
        timeout_seconds=300.0,
    ),
    # Document Generation (ADR-226) — writes whole documents in one
    # structured-output call. gpt-4.1: active pricing rows in the llm_pricing
    # seed (cost tracking stays non-zero) and a 32k output cap >= max_tokens.
    "document_generation": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=16000,
        # The transport's bound: a whole document outlasts the generic 120 s, and
        # the client must not cut what its step still waits for (ADR-226).
        timeout_seconds=300.0,
    ),
    # Interactive pages (ADR-370): a document's default, so that a page runs as it
    # did on that slot until someone tunes this one.
    "interactive_page": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=16000,
        timeout_seconds=300.0,
    ),
    # Image prompt enhancement (ADR-315): one short schema-bound rewrite per
    # generated image. No reasoning is declared here; `short_answer_config`
    # declares `none` at the call site where the resolved profile can (ADR-285).
    "image_prompt_enhancement": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.4,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=IMAGE_PROMPT_ENHANCEMENT_MAX_OUTPUT_TOKENS,
        timeout_seconds=30.0,
    ),
    # E-mail digest (ADR-287): a short, schema-bound answer with no reasoning.
    # `short_answer_config` declares `none` at the call site where the resolved
    # profile can (ADR-285); this row is the seed's twin.
    "email_digest": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=EMAIL_DIGEST_MAX_OUTPUT_TOKENS,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    # What LIA does from the Tools (ADR-372): the digest's default, reached only by an
    # instance with no row for this slot: the seed and the migration both give it one,
    # because this default needs a key the installer never asks for. Someone is waiting
    # on the page.
    "tool_assist": LLMAgentConfig(
        provider="qwen",
        model="qwen3.5-plus",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=TOOL_ASSIST_MAX_OUTPUT_TOKENS,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="none"),
    ),
    # Meeting minutes (ADR-258) — gpt-4.1 like document generation: a 1M-token
    # window swallows a three-hour transcript, the pricing rows are active, and
    # structured output is native. Low temperature: minutes report, never invent.
    "meeting_template_selection": LLMAgentConfig(
        provider="typesafe",
        # Every JEV threshold is tuned per model version; they were re-measured on
        # 1.14 (2026-10-26, docs/superpowers/qualification/jev-audit-2026-10-25).
        model="jev-1.14.0",
        # Native decisions have no sampling or output-budget parameters.
        # Shared configuration placeholders are never sent to the provider.
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1,
        timeout_seconds=2.0,
    ),
    "meeting_synthesis": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=8000,
        timeout_seconds=180.0,
    ),
    # Voice STT — ElevenLabs Scribe v2 by default ($0.22/hour). The sampling
    # parameters are not consumed by the STT API (no token sampling); they
    # carry safe placeholders so the LLMAgentConfig validation passes.
    "voice_transcription": LLMAgentConfig(
        provider="elevenlabs",
        model="scribe_v2",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,  # placeholder; STT does not produce token output
        timeout_seconds=60.0,
    ),
    # Voice TTS — Edge (Microsoft) by default, free. Voice + provider-
    # specific tuning live in ``provider_config`` (JSONB string) so the
    # admin can switch providers without losing the per-model defaults.
    # The default carries Edge's standard French voices and rate.
    "voice_tts": LLMAgentConfig(
        provider="edge",
        model="edge-tts",
        provider_config=(
            "{"
            '"voice_male": "fr-FR-RemyMultilingualNeural",'
            '"voice_female": "fr-FR-VivienneMultilingualNeural",'
            '"rate": "+10%",'
            '"pitch": "+0Hz",'
            '"volume": "+0%"'
            "}"
        ),
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,  # placeholder; TTS does not produce token output
        timeout_seconds=60.0,
    ),
    "mcp_description": LLMAgentConfig(
        provider="openai",
        model="gpt-5-mini",
        temperature=0.3,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="minimal"),
    ),
    "mcp_app_react_agent": LLMAgentConfig(
        provider="anthropic",
        model="claude-opus-4-6",
        # Reasoning (adaptive thinking) is enabled → Anthropic forbids a custom
        # temperature; the factory omits it at call time. We keep 1.0 here (the
        # only value Anthropic accepts with thinking) for a coherent default.
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=50000,
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(level="medium"),
    ),
    "skill_description_translator": LLMAgentConfig(
        provider="openai",
        model="gpt-5-mini",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,
        timeout_seconds=30.0,
        reasoning_effort=ReasoningIntent(level="minimal"),
    ),
    "vision_analysis": LLMAgentConfig(
        provider="openai",
        model="gpt-5-mini",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=5000,
        timeout_seconds=60.0,
        reasoning_effort=ReasoningIntent(level="minimal"),
    ),
    # One page per call: a dense page of small print runs to a few thousand tokens.
    "document_ocr": LLMAgentConfig(
        provider="openai",
        model="gpt-5-mini",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=8000,
        timeout_seconds=120.0,
        reasoning_effort=ReasoningIntent(level="minimal"),
    ),
    "voice_comment": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=1.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,
        timeout_seconds=30.0,
    ),
    # Personal radio (ADR-324). Each call is ONE schema-bound answer; the output
    # caps are sized for a model that bills its thinking inside them (the
    # telephony_synthesis measurement above), so a slot routed to one still
    # returns a whole script rather than a truncated refusal (ADR-275). The
    # verifier's verdict grows with the lines it reads, an analysis the most:
    # measured 2026-09-26 on dev, a verifier slot left at its provider's default
    # reasoning stopped at exactly 4 000 tokens on three analyses of six, and
    # each refusal threw away the paid script, analysis and voices before it —
    # it now has the writer's room. The verifier judges and the analyst
    # explains: both run cool; the writer writes for the ear, a little warmer.
    # The writer's room is sized for its LONGEST programmes, thinking included:
    # measured 2026-09-27 on dev (a writer slot reasoning « low »), a dossier, a
    # debate or a discussion is a script of 1 to 2 k tokens, yet their calls used
    # 3.6 to 8 k — and 7 of 12 were cut at exactly the former 8 000. A cap is
    # billed only as far as it is used.
    "radio_writer": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.6,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=16000,
        timeout_seconds=90.0,
    ),
    "radio_analyst": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.3,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=6000,
        timeout_seconds=90.0,
    ),
    "radio_verifier": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=16000,
        timeout_seconds=60.0,
    ),
    # The radio page's article translator: a whole article in, a whole article
    # out — the cap leaves room for the longest text the newsroom keeps
    # (``newsroom.fulltext.ARTICLE_MAX_CHARS``) and for a model that bills its
    # thinking inside it.
    # The reader WAITS for this call (a plain request, no stream), so it ends
    # under the edge proxy's documented 100 s read timeout: past it the page
    # would receive the edge's error, never the original said as such.
    "radio_translator": LLMAgentConfig(
        provider="openai",
        model="gpt-4.1-mini",
        temperature=0.2,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=16000,
        timeout_seconds=90.0,
    ),
    # The radio's voices: the free engine by default, like the chat's. A session
    # is cast from the engine's own catalogue in the listener's language, so no
    # voice is fixed here (``provider_config`` stays empty).
    "radio_voice": LLMAgentConfig(
        provider="edge",
        model="edge-tts",
        temperature=0.0,
        top_p=1.0,
        frequency_penalty=0.0,
        presence_penalty=0.0,
        max_tokens=1000,  # placeholder; TTS does not produce token output
        timeout_seconds=60.0,
    ),
}

# NOTE: The legacy ``IMAGE_GENERATION_MODELS`` constant was removed in the
# v1.x DB-source-of-truth release. The list of image-generation models now
# comes from ``ImageOptionsCache.get_models_grouped_by_provider()`` (DISTINCT
# on ``image_generation_pricing``). To declare a new image model an admin
# adds its 9 (model, quality, size) pricing rows in Tarification LLM Image —
# the model becomes immediately selectable in Configuration LLM and in the
# user-facing Preferences via ``GET /image-generation/options``.


# Native decisions share transport capabilities, while each owns its saved
# configuration and hot switch. The meeting slot supplies the same pinned
# provider defaults; copies prevent one slot's configuration mutating another.
for _slot, _name in (
    ("jev_radio_verification", "Radio verification (Jev)"),
    ("jev_consultation_path", "Known consultation paths (Jev)"),
    ("jev_consultation_bounded", "Bounded consultations (Jev)"),
    ("jev_observe_memory", "Memory extraction observation (Jev)"),
    ("jev_observe_interests", "Interest extraction observation (Jev)"),
    ("jev_observe_journal", "Journal extraction observation (Jev)"),
    ("jev_observe_open_loops", "Open-loop extraction observation (Jev)"),
    ("jev_hitl_exclusion", "HITL item exclusions (Jev)"),
    ("jev_memory_reference_presence", "Memory reference presence (Jev)"),
    ("jev_hitl_rejection", "Complete HITL rejection (Jev)"),
    ("jev_parameter_kind", "Guarded parameter values (Jev)"),
    ("jev_email_classification", "Email category, priority and expected reply (Jev)"),
    ("jev_event_classification", "Appointment category (Jev)"),
    ("jev_execution_mode", "Automatic execution engine (Jev)"),
    ("jev_news_categories", "News categories and advertising (Jev)"),
):
    LLM_TYPES_REGISTRY[_slot] = LLMTypeMetadata(
        llm_type=_slot,
        display_name=_name,
        description_key=f"settings.admin.llmConfig.types.{_slot}",
        required_capabilities=[],
        power_tier=POWER_TIER_LOW,
        required_kind=LLMModelKindEnum.decision,
    )
    LLM_DEFAULTS[_slot] = LLM_DEFAULTS["meeting_template_selection"].model_copy(deep=True)

# Independent discussion stages reuse native model defaults, never runtime heartbeat overrides.
for _discussion_slot, _discussion_name, _discussion_capabilities, _discussion_output in (
    ("discussion_context", "Discussion Context", ["structured_output"], 1200),
    ("discussion_decision", "Discussion Decision", ["structured_output"], 600),
    ("discussion_message", "Discussion Message", [], 250),
):
    LLM_TYPES_REGISTRY[_discussion_slot] = LLMTypeMetadata(
        llm_type=_discussion_slot,
        display_name=_discussion_name,
        description_key=f"settings.admin.llmConfig.types.{_discussion_slot}",
        required_capabilities=_discussion_capabilities,
        power_tier=POWER_TIER_HIGH,
    )
    LLM_DEFAULTS[_discussion_slot] = LLM_DEFAULTS["heartbeat_decision"].model_copy(
        deep=True,
        update={
            "max_tokens": _discussion_output,
            "temperature": 0.7 if _discussion_slot == "discussion_message" else 0.3,
            "reasoning_effort": ReasoningIntent(level="none"),
        },
    )

# The inbox analysis (2026-11-24) starts on the e-mail digest's default — the slot the bench
# measured it on. Reached only by an instance with no row for these slots: the seed and the
# migration both give one, because this default needs a key the installer never asks for.
# Only the output cap is its own. A copy, so one slot's configuration never mutates another's.
for _mail_slot, _mail_output in (
    (MAIL_ANALYSIS_SORT_LLM_TYPE, MAIL_ANALYSIS_SORT_MAX_OUTPUT_TOKENS),
    (MAIL_ANALYSIS_BRIEF_LLM_TYPE, MAIL_ANALYSIS_BRIEF_MAX_OUTPUT_TOKENS),
):
    LLM_DEFAULTS[_mail_slot] = LLM_DEFAULTS["email_digest"].model_copy(
        deep=True, update={"max_tokens": _mail_output}
    )

# The Media section's AI (lot H) starts on the Tools' assists' default: the same class of call,
# a short structured answer someone waits for on a page. Reached only by an instance with no row
# for these slots: the seed and the migration both give one. Only the output cap is its own; a
# copy, so one slot's configuration never mutates another's.
for _media_slot, _media_output in (
    (MEDIA_CURATOR_LLM_TYPE, MEDIA_CURATOR_MAX_OUTPUT_TOKENS),
    (MEDIA_TRANSLATION_LLM_TYPE, MEDIA_TRANSLATION_MAX_OUTPUT_TOKENS),
):
    LLM_DEFAULTS[_media_slot] = LLM_DEFAULTS["tool_assist"].model_copy(
        deep=True, update={"max_tokens": _media_output}
    )

# The contract check of a ticket (lot 29b) judges what a run produced against what was asked: it
# starts on the slot that already does that (``semantic_validator``), its output cap its own.
# Reached only by an instance with no row for it: the seed and the migration give one, copied from
# that slot — the one every turn runs, so one the instance surely pays for, which the unused
# ``evaluator`` slot (no row of its own, a code default no installer asks a key for) is not.
LLM_DEFAULTS[WORKBOARD_CONTRACT_JUDGE_LLM_TYPE] = LLM_DEFAULTS["semantic_validator"].model_copy(
    deep=True, update={"max_tokens": WORKBOARD_CONTRACT_JUDGE_MAX_OUTPUT_TOKENS}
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
    CATEGORY_QUERY_RESPONSE: ("query_agent", "response"),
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
        "evaluator",
        "diagnostician",
    ),
    CATEGORY_JEV: (
        "jev_execution_mode",
        "jev_parameter_kind",
        "jev_hitl_exclusion",
        "jev_hitl_rejection",
        "jev_memory_reference_presence",
        "jev_observe_memory",
        "jev_observe_interests",
        "jev_observe_journal",
        "jev_observe_open_loops",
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
