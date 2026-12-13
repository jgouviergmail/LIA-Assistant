"""
Agent system prompts with versioned loading.

All prompt text lives in versioned files under ``prompts/{version}/*.txt``
(loaded via ``load_prompt``); this module holds the formatting functions that
inject runtime context into those templates, plus the temporal-context and
language helpers they share. The ``PromptName`` Literal in ``prompt_loader``
is kept in sync with the actual files by a CI completeness test.

Prompt versions are configurable via environment variables (e.g.
``RESPONSE_PROMPT_VERSION``); default is v1 for all prompts.

Cache convention: templates separate their static prefix from per-request
dynamic content with ``DYNAMIC_CONTEXT_MARKER`` ("--- DYNAMIC CONTEXT");
provider adapters split on it (Anthropic cache_control, OpenAI
prompt_cache_key). Guarded by tests/unit/domains/agents/prompts/.

Compliance: LangGraph v1.0 + LangChain v1.0 best practices
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from functools import cache
from zoneinfo import ZoneInfo

import structlog

from src.core.constants import DEFAULT_USER_DISPLAY_TIMEZONE
from src.core.i18n import get_language_name, resolve_language
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.agents.analysis.resolved_references import (
    ResolvedReferenceEntry,
    render_reference_lines,
)
from src.domains.agents.prompts.answer_surface import answer_surface_line
from src.domains.agents.prompts.prompt_loader import (
    PromptIntegrityError,
    PromptLoadError,
    PromptName,
    PromptVersion,
    calculate_prompt_hash,
    get_available_versions,
    get_prompt_metadata,
    list_available_prompts,
    load_prompt,
    validate_all_prompts,
)
from src.infrastructure.owner_identity import OwnerIdentity, owner_identity_block

logger = structlog.get_logger(__name__)

# ============================
# TIMEZONE AND TEMPORAL CONTEXT
# ============================
# NOTE: prompt user_timezone defaults use the centralized display timezone.
# A local ``DEFAULT_TIMEZONE = "Europe/Paris"`` used to live here — a
# dangerous homonym of core/constants.DEFAULT_TIMEZONE (= "UTC", internal
# storage semantics) with a diverging value.

# ============================
# PROMPT HELPERS
# ============================


def escape_braces(s: str) -> str:
    """Escape curly braces in dynamic content injected into ChatPromptTemplate.

    Must be applied to values that end up inside a ChatPromptTemplate format string
    (e.g., formatted_system_prompt in get_response_prompt(), or values passed to
    chain.ainvoke() for {placeholder} variables). ChatPromptTemplate re-processes
    the string, so {text} in values is interpreted as a template variable.

    Do NOT use for plain str.format() values — str.format() does not re-process
    substituted values, so {{text}} would appear literally in the output.

    Introduced for langchain-core 1.2.17 stricter template variable validation.
    """
    return s.replace("{", "{{").replace("}", "}}")


def format_with_current_datetime(
    prompt: str,
    user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
    user_language: str | None = None,
) -> str:
    """
    Inject current_datetime placeholder into a prompt if present.

    Uses str.replace() for partial substitution to avoid KeyError when
    prompts contain other placeholders like {user_query}, {detected_domains}.
    """
    user_language = resolve_language(user_language)
    if "{current_datetime}" not in prompt:
        return prompt
    try:
        datetime_context = get_current_datetime_context(user_timezone, user_language)
        return prompt.replace("{current_datetime}", datetime_context)
    except Exception as e:
        # Log warning for debugging - should not happen in production
        logger.warning(
            "format_with_current_datetime_failed",
            error=str(e),
            error_type=type(e).__name__,
            user_timezone=user_timezone,
            user_language=user_language,
            prompt_length=len(prompt),
        )
        # Fail-safe: return original prompt if formatting fails
        return prompt


# Period of day translations (i18n - 6 languages)
_PERIOD_OF_DAY = {
    "fr": ["Nuit", "Matin", "Midi", "Après-midi", "Soirée"],
    "en": ["Night", "Morning", "Midday", "Afternoon", "Evening"],
    "es": ["Noche", "Mañana", "Mediodía", "Tarde", "Noche"],
    "de": ["Nacht", "Morgen", "Mittag", "Nachmittag", "Abend"],
    "it": ["Notte", "Mattina", "Mezzogiorno", "Pomeriggio", "Sera"],
    "zh-CN": ["夜间", "上午", "中午", "下午", "晚上"],
}


def get_period_of_day(hour: int, language: str | None = None) -> str:
    """
    Get period of day name based on hour (24h format).

    Args:
        hour: Hour in 24h format (0-23).
        language: Language code or raw locale (normalized via the central chokepoint).

    Returns:
        Period name in the specified language.
    """
    lang = resolve_language(language)
    periods = _PERIOD_OF_DAY[lang]

    if 5 <= hour < 12:
        return periods[1]  # Morning
    elif 12 <= hour < 14:
        return periods[2]  # Midday
    elif 14 <= hour < 18:
        return periods[3]  # Afternoon
    elif 18 <= hour < 22:
        return periods[4]  # Evening
    else:
        return periods[0]  # Night


# Season translations (i18n - 6 languages)
_SEASONS = {
    "fr": ["Hiver", "Printemps", "Été", "Automne"],
    "en": ["Winter", "Spring", "Summer", "Autumn"],
    "es": ["Invierno", "Primavera", "Verano", "Otoño"],
    "de": ["Winter", "Frühling", "Sommer", "Herbst"],
    "it": ["Inverno", "Primavera", "Estate", "Autunno"],
    "zh-CN": ["冬季", "春季", "夏季", "秋季"],
}


def get_season(month: int, language: str | None = None) -> str:
    """Get season name based on month (Northern Hemisphere)."""
    lang = resolve_language(language)
    seasons = _SEASONS[lang]

    if month in [12, 1, 2]:
        return seasons[0]  # Winter
    elif month in [3, 4, 5]:
        return seasons[1]  # Spring
    elif month in [6, 7, 8]:
        return seasons[2]  # Summer
    else:
        return seasons[3]  # Autumn


def is_weekend(weekday: int) -> bool:
    """Check if day is weekend (Saturday or Sunday)."""
    return weekday >= 5


# Day names translations (i18n - 6 languages)
_DAY_NAMES = {
    "fr": ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
    "es": ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"],
    "de": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
    "it": ["Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato", "Domenica"],
    "zh-CN": ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"],
}

# Month names translations (i18n - 6 languages)
_MONTH_NAMES = {
    "fr": [
        "janvier",
        "février",
        "mars",
        "avril",
        "mai",
        "juin",
        "juillet",
        "août",
        "septembre",
        "octobre",
        "novembre",
        "décembre",
    ],
    "en": [
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    ],
    "es": [
        "enero",
        "febrero",
        "marzo",
        "abril",
        "mayo",
        "junio",
        "julio",
        "agosto",
        "septiembre",
        "octubre",
        "noviembre",
        "diciembre",
    ],
    "de": [
        "Januar",
        "Februar",
        "März",
        "April",
        "Mai",
        "Juni",
        "Juli",
        "August",
        "September",
        "Oktober",
        "November",
        "Dezember",
    ],
    "it": [
        "gennaio",
        "febbraio",
        "marzo",
        "aprile",
        "maggio",
        "giugno",
        "luglio",
        "agosto",
        "settembre",
        "ottobre",
        "novembre",
        "dicembre",
    ],
    "zh-CN": [
        "一月",
        "二月",
        "三月",
        "四月",
        "五月",
        "六月",
        "七月",
        "八月",
        "九月",
        "十月",
        "十一月",
        "十二月",
    ],
}

# Weekend status translations
_WEEK_STATUS = {
    "fr": ["Semaine", "Week-end"],
    "en": ["Weekday", "Weekend"],
    "es": ["Día laborable", "Fin de semana"],
    "de": ["Wochentag", "Wochenende"],
    "it": ["Giorno feriale", "Fine settimana"],
    "zh-CN": ["工作日", "周末"],
}


def get_current_datetime_context(
    user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE, language: str | None = None
) -> str:
    """
    Get rich temporal context for LLM prompts with user's timezone.

    Generates a comprehensive datetime context string with:
    - Full date in user's timezone
    - Time with period indicator
    - Day of week
    - Season
    - Weekend indicator
    """
    lang = resolve_language(language)
    try:

        utc_now = datetime.now(UTC)
        user_tz = ZoneInfo(user_timezone)
        user_now = utc_now.astimezone(user_tz)

        hour = user_now.hour
        weekday = user_now.weekday()
        month = user_now.month

        period = get_period_of_day(hour, lang)
        season = get_season(month, lang)
        is_weekend_day = is_weekend(weekday)

        day_name = _DAY_NAMES[lang][weekday]
        month_name = _MONTH_NAMES[lang][month - 1]
        week_status = _WEEK_STATUS[lang][1] if is_weekend_day else _WEEK_STATUS[lang][0]

        if lang == "en":
            date_format = f"{day_name} {month_name} {user_now.day}, {user_now.year}"
            time_format = user_now.strftime("%I:%M %p")
        elif lang == "zh-CN":
            date_format = f"{user_now.year}年{month_name}{user_now.day}日 {day_name}"
            time_format = user_now.strftime("%H:%M")
        else:
            date_format = f"{day_name} {user_now.day} {month_name} {user_now.year}"
            time_format = user_now.strftime("%H:%M")

        # Add ISO format WITH timezone offset for time-sensitive operations
        # CRITICAL: The offset is required so the planner generates correct times
        # When user says "21h", planner should generate "2026-01-18T21:00:00+01:00" not "...Z"
        iso_format = user_now.isoformat()

        return f"📅 {date_format}, {time_format} ({period}) - {week_status} - {season} | ISO: {iso_format} | Timezone: {user_timezone}"

    except Exception as e:
        utc_now = datetime.now(UTC)
        return f"📅 {utc_now.strftime('%Y-%m-%d %H:%M:%S')} UTC (timezone conversion failed: {e})"


# ============================
# RESPONSE NODE PROMPT
# ============================


def _render_context_sections(
    values: dict[str, str], sections: PromptName = "response_context_sections"
) -> str:
    """Render the dynamic context blocks declared in a sections file.

    One ``<Tag>`` per section, in the file's order, emitted ONLY when its content
    is non-empty — an empty wrapper under an instruction is noise the model is
    asked to act on. A section declared with no tag (the psyche block, which
    arrives already wrapped) is passed through as is.

    Args:
        values: Section key → content, as produced by ``get_response_prompt``.
        sections: The sections file: the response's, or the ReAct loop's own
            (``react_context_lines``, ADR-367).

    Returns:
        The blocks joined by a blank line; empty when nothing was provided.
    """
    blocks: list[str] = []
    for key, tag, description in parse_prompt_sections(load_prompt(sections), 3):
        content = values.get(key, "")
        if not content:
            continue
        if not tag:
            blocks.append(content)
            continue
        opening = f"<{tag}>\n{description}" if description else f"<{tag}>"
        blocks.append(f"{opening}\n{content}\n</{tag}>")
    return "\n\n".join(blocks)


def render_context_section(
    key: str, content: str, sections: PromptName = "response_context_sections"
) -> str:
    """Render ONE declared context section with its tag and directive.

    The ReAct setup wraps the pipeline's ``rag_context`` with the pipeline's
    own instruction (knowledge parity, 2026-09-17): one instruction per
    context, in the file, never a second wording in a ``.py``.

    Args:
        key: A key of the sections file.
        content: The section's content; empty renders nothing.
        sections: ``response_context_sections`` (shared with the response) or
            ``react_context_lines`` (the loop's own, ADR-367).

    Returns:
        The wrapped block, or an empty string.
    """
    return _render_context_sections({key: content}, sections)


def get_response_prompt(
    user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
    user_language: str | None = None,
    personality_instruction: str | None = None,
    window_size: int = 20,
    psychological_profile: str | None = None,
    knowledge_context: str = "",
    user_query: str = "",
    enriched_query: str | None = None,
    data_for_filtering: str = "",
    resolved_references: Sequence[ResolvedReferenceEntry] | None = None,
    anticipated_needs: list[str] | None = None,
    skills_context: str = "",
    rag_context: str = "",
    app_knowledge_context: str = "",
    journal_context: str = "",
    psyche_context: str = "",
    peer_context: str = "",
    recent_entities: str = "",
    answered_mail: str = "",
    owner_identity: OwnerIdentity | None = None,
    past_exchanges: str = "",
    answer_surface: str | None = None,
    answer_media: str = "",
) -> str:
    """Get the formatted system prompt for the response node.

    Returns a PLAIN string: the caller (response_node) escapes it once as a
    whole before building its ChatPromptTemplate, which is why nothing is
    escaped here — escaping a value here AND the whole prompt there sent every
    ``{x}`` of a user query to the model as ``{{x}}`` (prompt audit 2026-09-12).

    The dynamic tail is made of the sections declared in
    ``response_context_sections.txt`` (key, tag, ONE instruction each), rendered
    only when their content is non-empty — see ``_render_context_sections``.
    The conversation is not one of them: it reaches the model once, as the
    conversation's own messages after this prompt (ADR-309).

    V3 Architecture: LLM generates conversational response only.
    Data formatting is handled by HTML components (ContactCard, EmailCard, etc.)
    and injected post-LLM via HtmlRenderer.

    Intelligent Filtering (2025-01): When data_for_filtering is provided,
    the LLM analyzes user_query criteria and returns relevant item IDs
    in <relevant_ids> tags for post-filtering before HTML rendering.

    Args:
        user_timezone: User's IANA timezone for temporal context.
        user_language: User's language code (fr, en, etc.); the model reads its name.
        personality_instruction: LLM personality prompt instruction.
        window_size: Number of turns in conversation window.
        psychological_profile: User's psychological profile for memory injection.
        knowledge_context: Brave Search enrichment context for encyclopedic knowledge.
            Injected from KnowledgeEnrichmentService (Web or News search results).
        user_query: Current user query (original, in user's language).
        enriched_query: Enriched query with context resolved (in English).
            Example: "I want the details" + history "where do the Duponds live"
            → enriched_query: "get contact details for the dupond family"
        data_for_filtering: Enriched data with IDs for LLM filtering analysis.
        resolved_references: The turn's resolved references, each with what its value is
            (ADR-120 amendment 2026-10-11).
        anticipated_needs: List of anticipated user needs for proactive suggestions.
            Example: ["may want reminder", "may want to reschedule"]
            Used by LIA to provide proactive suggestions in response.
        skills_context: Kept in the signature for call-site compatibility; the
            response node injects skills as a dedicated system message instead.
        rag_context: RAG Spaces context from user's knowledge documents.
            Injected from RAG retrieval service (hybrid semantic + BM25 search).
        app_knowledge_context: System RAG context (FAQ, app help).
            Injected only when is_app_help_query=True (lazy loading).
            Combined with app_identity_prompt for complete self-knowledge.
        journal_context: Behavioral directives from the user's journal.
        psyche_context: The psyche block, already wrapped by the psyche service.
        peer_context: Local CRM facts about a CONNECTED user named in this turn,
            labelled database-exact so they outrank recollection and explicitly
            bounded by the user's 360° scope.
        past_exchanges: Earlier exchanges recalled from the history of what was
            said, each line dated and attributed, already wrapped as external
            content (built by services/past_exchanges.py, ADR-417).
        recent_entities: Entities still in context from earlier turns, injected
            only when the current turn produced no structured data of its own
            (built by context/recent_entities.py). Non-authoritative by contract:
            current turn data always wins.
        answered_mail: The turn's mails the person already answered, one line each
            (``emails/answered_mail.py``); stated LAST, after the person's question —
            the sections file holds its place, which is measured (ADR-379).
        owner_identity: Who the person is (ADR-412), stated first; None states nothing.
        answer_surface: How the answer reaches a person's own device (external access);
            None reads it from the run itself (``prompts/answer_surface``), empty in the chat
            and on Telegram.
        answer_media: The pictures and videos of the turn's results the model may place,
            by ID, with the marker to use (``display/answer_media.media_section``); empty
            when the turn carries none.

    Returns:
        Formatted system prompt string ready for ChatPromptTemplate construction.
    """
    user_language = resolve_language(user_language)
    from src.core.config import get_settings

    settings = get_settings()

    response_system_prompt_template = load_prompt(
        "response_system_prompt_base", version=settings.response_prompt_version
    )

    default_personality = load_prompt("default_personality_prompt")

    # skills_context is NOT injected in the base prompt — the response node wraps
    # it in a dedicated, priority-higher "SKILL INSTRUCTIONS CONTRACT" system
    # message. Kept in the signature for backwards-compatible call sites.
    _ = skills_context  # noqa: F841

    resolved_refs_str = render_reference_lines(resolved_references or ())
    # Example: ["may want reminder", "may want to reschedule"] → "- …\n- …" (max 4)
    anticipated_needs_str = "\n".join(f"- {need}" for need in (anticipated_needs or [])[:4])

    # App knowledge: the identity prompt, plus the system-RAG results when the
    # caller passed more than the bare "this is an app-help query" sentinel.
    app_knowledge = ""
    if app_knowledge_context:
        app_knowledge = load_prompt("app_identity_prompt")
        if app_knowledge_context not in ("APP_HELP_QUERY",):
            app_knowledge += "\n\n" + app_knowledge_context

    # The model is told the language's NAME (« Simplified Chinese »), never a code;
    # get_language_name normalises first, so a frontend « zh » cannot leak either.
    user_language_name = get_language_name(user_language)

    logger.info(
        "response_prompt_language_conversion",
        user_language_code=user_language,
        user_language_name=user_language_name,
    )

    context_sections = _render_context_sections(
        {
            "owner_identity": owner_identity_block(owner_identity) if owner_identity else "",
            "user_query": user_query,
            "enriched_query": enriched_query or "",
            "data_for_filtering": data_for_filtering,
            "answer_media": answer_media,
            "answered_mail": answered_mail,
            "psychological_profile": psychological_profile or "",
            "journal_context": journal_context,
            "psyche_context": psyche_context,
            "knowledge_context": knowledge_context,
            "rag_context": rag_context,
            "app_knowledge_context": app_knowledge,
            "resolved_references": resolved_refs_str,
            "anticipated_needs": anticipated_needs_str,
            "recent_entities": recent_entities,
            "peer_context": peer_context,
            "past_exchanges": past_exchanges,
            "answer_surface": (
                answer_surface if answer_surface is not None else answer_surface_line()
            ),
        }
    )

    return response_system_prompt_template.format(
        user_language=user_language_name,
        current_datetime=get_current_datetime_context(user_timezone, user_language),
        personnalite=personality_instruction or default_personality,
        window_size=window_size,
        context_sections=context_sections,
    )


# ============================
# PLANNER NODE PROMPT
# ============================


def _get_semantic_deps_fallback() -> str:
    """Get fallback message for semantic dependencies from centralized constants."""
    from src.core.constants import SEMANTIC_DEPS_NO_DEPENDENCIES

    return SEMANTIC_DEPS_NO_DEPENDENCIES


@cache
def _planner_lines() -> dict[str, str]:
    """The planner prompt's one-line scaffolds, by key (ADR-284: never in a .py)."""
    return dict(parse_prompt_sections(read_prompt_file("smart_planner_prompt_lines"), 2))


def _multi_domain_section(primary_domain: str, *, is_multi_domain: bool) -> str:
    """What a multi-domain plan reads after its request: the primary domain and the doctrine.

    Args:
        primary_domain: The analyzer's primary domain.
        is_multi_domain: Whether the request spans several domains.

    Returns:
        The section, opening on a line break as the template places it, or
        ``""`` for a single-domain request.
    """
    if not is_multi_domain:
        return ""
    section = load_prompt("planner_multi_domain_section").strip()
    return "\n" + section.format(primary_domain=primary_domain)


def _build_for_each_directive(
    for_each_detected: bool,
    for_each_collection_key: str | None,
    cardinality_magnitude: int | None,
) -> str:
    """
    Build FOR_EACH directive for planner prompt injection.

    When for_each_detected=True, generates a CRITICAL directive that instructs
    the LLM to use the for_each pattern in its plan.

    Args:
        for_each_detected: True if user wants action for EACH item
        for_each_collection_key: Collection key to iterate over (contacts, events, etc.)
        cardinality_magnitude: Expected number of items (None=unknown, 999=all, N=specific)

    Returns:
        Formatted directive string, empty if for_each not detected
    """
    from src.core.config import get_settings
    from src.core.constants import (
        CARDINALITY_ALL,
        FOR_EACH_COLLECTION_DEFAULT,
    )

    if not for_each_detected:
        return ""

    settings = get_settings()
    collection = for_each_collection_key or FOR_EACH_COLLECTION_DEFAULT
    lines = _planner_lines()

    # Build cardinality hint for LLM understanding
    if cardinality_magnitude is None:
        cardinality_hint = lines["for_each_cardinality_unknown"]
        for_each_max_value = settings.for_each_max_default
    elif cardinality_magnitude == CARDINALITY_ALL:
        cardinality_hint = lines["for_each_cardinality_all"]
        for_each_max_value = (
            settings.for_each_max_default
        )  # Safety: use config default even for "all"
    else:
        cardinality_hint = lines["for_each_cardinality_count"].format(count=cardinality_magnitude)
        # Cap at hard limit to ensure LLM generates valid schema
        for_each_max_value = min(cardinality_magnitude, settings.for_each_max_hard_limit)

    logger.debug(
        "for_each_directive_generated",
        collection=collection,
        cardinality_magnitude=cardinality_magnitude,
        cardinality_hint=cardinality_hint,
        for_each_max_value=for_each_max_value,
    )

    # Load directive from versioned prompt file
    directive_template = load_prompt(
        "for_each_directive_prompt",
        version=settings.planner_prompt_version,
    )

    return directive_template.format(
        collection=collection,
        cardinality_hint=cardinality_hint,
        for_each_max_value=for_each_max_value,
    )


def get_smart_planner_prompt(
    user_goal: str,
    intent: str,
    domains: str,
    anticipated_needs: str,
    catalogue: str,
    original_query: str,
    context: str = "",
    references: str = "",
    user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
    user_language: str | None = None,
    validation_feedback: str | None = None,
    semantic_dependencies: str = "",
    learned_patterns: str = "",
    mcp_reference: str = "",
    # FOR_EACH detection from QueryIntelligence
    for_each_detected: bool = False,
    for_each_collection_key: str | None = None,
    cardinality_magnitude: int | None = None,
    # Skills catalogue (agentskills.io standard)
    skills_catalog: str = "",
    # Sub-agents delegation section (F6)
    sub_agents_section: str = "",
    # Personal journal context
    journal_context: str = "",
    # Multi-domain support (unified prompt)
    primary_domain: str = "",
    is_multi_domain: bool = False,
    # Indexable vs Semantic — probabilistic hint from query analyzer
    semantic_filter_terms: list[str] | tuple[str, ...] = (),
    # Who the person is (ADR-412)
    owner_identity: OwnerIdentity | None = None,
) -> str:
    """Get formatted smart planner prompt (unified single + multi-domain).

    Architecture v3 - Uses filtered catalogue for token efficiency.
    Unified prompt replaces separate single/multi-domain templates.

    Args:
        user_goal: User's high-level goal enum value.
        intent: Detected intent from query intelligence.
        domains: Comma-separated list of detected domains.
        anticipated_needs: Anticipated user needs from intelligence.
        catalogue: Filtered tool catalogue JSON (compact).
        original_query: Original user query in user's language.
        context: Pre-resolved values from previous pipeline stages.
        references: Resolved memory references (entity IDs).
        user_timezone: User's IANA timezone for temporal context.
        user_language: User's language code (fr, en, etc.).
        semantic_dependencies: Dynamic cross-domain type dependencies.
        for_each_detected: True if user wants action for EACH item.
        for_each_collection_key: Collection key to iterate over.
        cardinality_magnitude: Expected item count (None/999/N).
        skills_catalog: XML skills catalogue.
        sub_agents_section: Sub-agent delegation instructions.
        journal_context: Personal journal behavioral directives.
        primary_domain: Primary domain (used in multi-domain context).
        is_multi_domain: True to inject cross-domain planning section.
        owner_identity: Who the person is (ADR-412): « me », « my work address » and
            the person's own number fill parameters from it.

    Returns:
        Formatted prompt string ready for LLM.
    """
    user_language = resolve_language(user_language)
    from src.core.config import get_settings

    _settings = get_settings()

    template = load_prompt(
        "smart_planner_prompt",
        version=_settings.planner_prompt_version,
    )

    # Build FOR_EACH directive if detected
    for_each_directive = _build_for_each_directive(
        for_each_detected, for_each_collection_key, cardinality_magnitude
    )

    # Build result_keys_list from centralized source of truth
    from src.domains.agents.utils.type_domain_mapping import ALL_RESULT_KEYS

    result_keys_list = ", ".join(sorted(ALL_RESULT_KEYS))

    # Build multi-domain section (empty for single-domain)
    multi_domain_section = _multi_domain_section(primary_domain, is_multi_domain=is_multi_domain)

    # Format the semantic filter hint for the planner.
    # Empty list/tuple → "(none)" placeholder makes the prompt cache-friendly
    # (stable string length) and tells the model to apply the principle itself.
    semantic_filter_terms_hint = (
        ", ".join(semantic_filter_terms) if semantic_filter_terms else "(none)"
    )

    return template.format(
        user_goal=user_goal,
        intent=intent,
        domains=domains,
        anticipated_needs=anticipated_needs,
        catalogue=catalogue,
        original_query=original_query,
        context=context or "(no context)",
        references=references or "(no resolved references)",
        current_datetime=get_current_datetime_context(user_timezone, user_language),
        # Human-readable name ("French") — clearer language directive for the
        # LLM than a raw code ("fr"); same convention as get_response_prompt.
        user_language=get_language_name(user_language),
        validation_feedback=validation_feedback or "",
        semantic_dependencies=semantic_dependencies or _get_semantic_deps_fallback(),
        learned_patterns=learned_patterns,
        mcp_reference=mcp_reference,
        for_each_directive=for_each_directive,
        skills_catalog=skills_catalog,
        result_keys_list=result_keys_list,
        sub_agents_section=sub_agents_section,
        journal_context=escape_braces(journal_context) if journal_context else "",
        owner_identity=(
            escape_braces(owner_identity_block(owner_identity)) if owner_identity else ""
        ),
        multi_domain_section=multi_domain_section,
        primary_domain=primary_domain or domains.split(",")[0].strip() if domains else "",
        semantic_filter_terms_hint=semantic_filter_terms_hint,
        # Single source of truth with the validator's semantic-leak autocorrect:
        # the prompt used to carry a hardcoded "20–50" that no tool bound could
        # contradict, since the catalogue published none (production 2026-07-31).
        semantic_broad_batch=_settings.planner_semantic_broad_batch,
        # ADR-367 amendment: how many items the question « which one? » offers —
        # a lookup an act reads the first result of asks for that many.
        choice_candidates_max=_settings.entity_resolution_max_candidates,
    )


# ============================
# HITL CLASSIFIER PROMPT
# ============================


def get_hitl_classifier_prompt(
    action_desc: str,
    response: str,
    user_timezone: str = DEFAULT_USER_DISPLAY_TIMEZONE,
    user_language: str | None = None,
) -> str:
    """Get formatted HITL response classifier prompt from versioned file."""
    from src.core.config import get_settings

    settings = get_settings()

    hitl_prompt_template = load_prompt(
        "hitl_classifier_prompt", version=settings.hitl_classifier_prompt_version
    )

    return hitl_prompt_template.format(
        action_desc=action_desc,
        response=response,
        current_datetime=get_current_datetime_context(
            user_timezone, resolve_language(user_language)
        ),
    )


# ============================
# HITL ERROR & CLARIFICATION MESSAGES
# ============================

_HITL_CLARIFICATION_GENERIC_MESSAGES = {
    "fr": "Je ne suis pas sûr de comprendre. Confirmes-tu l'action (oui/non) ?",
    "en": "I'm not sure I understand. Do you confirm the action (yes/no)?",
    "es": "No estoy seguro de entender. ¿Confirmas la acción (sí/no)?",
    "de": "Ich bin mir nicht sicher, ob ich verstehe. Bestätigst du die Aktion (ja/nein)?",
    "it": "Non sono sicuro di aver capito. Confermi l'azione (sì/no)?",
    "zh-CN": "我不确定是否理解正确。请确认操作（是/否）？",
}


def get_hitl_clarification_generic_message(language: str | None = None) -> str:
    """Get HITL clarification generic message in user's language."""
    lang = resolve_language(language)
    return _HITL_CLARIFICATION_GENERIC_MESSAGES[lang]


# ============================
# ERROR MESSAGES
# ============================

_ERROR_FALLBACK_MESSAGES = {
    "fr": {
        "with_node": "Désolé, une erreur s'est produite dans le nœud {node_name}. Peux-tu reformuler ta question ? (Error: {error_type})",
        "generic": "Désolé, une erreur s'est produite. Peux-tu reformuler ta question ? (Error: {error_type})",
    },
    "en": {
        "with_node": "Sorry, an error occurred in node {node_name}. Could you rephrase your question? (Error: {error_type})",
        "generic": "Sorry, an error occurred. Could you rephrase your question? (Error: {error_type})",
    },
    "es": {
        "with_node": "Lo siento, ocurrió un error en el nodo {node_name}. ¿Podrías reformular tu pregunta? (Error: {error_type})",
        "generic": "Lo siento, ocurrió un error. ¿Podrías reformular tu pregunta? (Error: {error_type})",
    },
    "de": {
        "with_node": "Entschuldigung, ein Fehler ist im Knoten {node_name} aufgetreten. Kannst du deine Frage umformulieren? (Error: {error_type})",
        "generic": "Entschuldigung, ein Fehler ist aufgetreten. Kannst du deine Frage umformulieren? (Error: {error_type})",
    },
    "it": {
        "with_node": "Scusa, si è verificato un errore nel nodo {node_name}. Puoi riformulare la tua domanda? (Error: {error_type})",
        "generic": "Scusa, si è verificato un errore. Puoi riformulare la tua domanda? (Error: {error_type})",
    },
    "zh-CN": {
        "with_node": "抱歉，节点 {node_name} 发生错误。请重新表述你的问题。(Error: {error_type})",
        "generic": "抱歉，发生了错误。请重新表述你的问题。(Error: {error_type})",
    },
}


def get_error_fallback_message(
    error_type: str, node_name: str | None = None, language: str | None = None
) -> str:
    """Get standardized error message for node failures (i18n)."""
    # Single chokepoint: raw "zh"/"zh_CN" spellings reach the backend canonical
    # key, and a language nobody passed is the declared one (ADR-323).
    lang = resolve_language(language)
    messages = _ERROR_FALLBACK_MESSAGES[lang]

    if node_name:
        return messages["with_node"].format(node_name=node_name, error_type=error_type)
    return messages["generic"].format(error_type=error_type)


# ============================
# EXPORTS
# ============================

__all__ = [
    # From prompt_loader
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
    # Helpers
    "escape_braces",
    # Temporal context
    "format_with_current_datetime",
    "get_current_datetime_context",
    "get_period_of_day",
    "get_season",
    "is_weekend",
    # Prompt builders
    "get_response_prompt",
    "get_smart_planner_prompt",
    "get_hitl_classifier_prompt",
    # HITL messages
    "get_hitl_clarification_generic_message",
    # Error messages
    "get_error_fallback_message",
]
