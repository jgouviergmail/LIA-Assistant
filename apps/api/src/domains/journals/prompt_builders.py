"""Prompt assembly for the journal extraction and consolidation LLM calls.

Extracted from ``extraction_service`` / ``consolidation_service`` so the exact
prompt sent at runtime has a single, importable definition. Two layers:

- ``render_*`` — pure functions taking the templates as arguments. No I/O, no
  settings, no DB. This is what the measurement harness
  (``scripts/measure_journal_themes.py``) replays against candidate prompt
  files, which guarantees the harness can never drift from production.
- ``build_*`` — thin wrappers that load the shipped templates via
  ``load_prompt`` and delegate to the ``render_*`` layer.

Both prompts carry the analyst persona (it is independent of the
conversational personality, which only defines how the assistant *talks*). The
extraction prompt places it at ``{analyst_persona}``, above its dynamic-context
boundary, because the extraction runs on every turn and its fixed part is read
again from a provider's prompt cache (ADR-309); the nightly consolidation
appends it.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache

from src.core.config import settings
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.journals.consolidation_output import (
    PORTRAIT_CLAIM_SUPPORTS_MAX,
    PORTRAIT_CLAIMS_MAX,
)
from src.domains.journals.constants import (
    JOURNAL_COLD_REVIEW_REFS_MAX,
    JOURNAL_PROMOTION_EVIDENCE_MIN,
    JOURNAL_RECURRENCE_REFS_MAX,
)
from src.domains.journals.portrait_catalogue import render_catalogue_sections
from src.domains.shared.portrait_sources import PORTRAIT_SOURCE_KEYS
from src.infrastructure.owner_identity import OwnerIdentity, owner_identity_block

# The persona is appended after the consolidation template, separated by a blank line.
_PERSONA_SEPARATOR = "\n\n"
# A step the consolidation template places conditionally ends on a blank line: the
# next step's rule follows it as it follows every other step.
_STEP_SEPARATOR = "\n\n"
# Where the extraction template places the persona: in its fixed part.
_PERSONA_SLOT = "{analyst_persona}"


@lru_cache(maxsize=1)
def consolidation_lines() -> dict[str, str]:
    """The consolidation prompt's one-line scaffolds, read once from the store.

    Returns:
        The lines of ``journal_consolidation_lines`` by key: the size-management
        lines the service picks from, and the clause naming an observation's ground.
    """
    return dict(parse_prompt_sections(read_prompt_file("journal_consolidation_lines"), 2))


def _render_persona(persona_template: str, personality_code: str | None) -> str:
    """Render the analyst persona block.

    Args:
        persona_template: Raw ``journal_analyst_persona`` template.
        personality_code: Active conversational personality code, or None.

    Returns:
        The rendered persona block.
    """
    return persona_template.format(personality_code=personality_code or "none")


def render_introspection_prompt(
    template: str,
    persona_template: str,
    *,
    conversation: str,
    existing_entries: str,
    current_chars: int,
    max_chars: int,
    size_warning: str,
    language_name: str,
    max_entry_chars: int,
    health_context: str,
    inner_state_section: str,
    previous_turn_directives_section: str,
    personality_code: str | None,
) -> str:
    """Render the post-conversation extraction prompt from explicit templates.

    Pure function — the caller supplies both templates, so a candidate prompt
    file can be rendered exactly the way production renders the shipped one.

    Args:
        template: Raw ``journal_introspection_prompt`` template; it must place
            the persona with ``{analyst_persona}``.
        persona_template: Raw ``journal_analyst_persona`` template.
        conversation: Formatted conversation excerpt.
        existing_entries: Formatted pre-filtered existing entries.
        current_chars: Total characters currently used by active entries.
        max_chars: The user's configured total-size ceiling.
        size_warning: Pre-computed size warning (may be empty).
        language_name: The NAME of the language to write in (``get_language_name``).
        max_entry_chars: Per-entry character ceiling.
        health_context: Optional health-metrics block (may be empty).
        inner_state_section: Optional psyche block (may be empty).
        previous_turn_directives_section: Optional deferred self-evaluation
            block listing the directives injected at turn T-1 (may be empty).
        personality_code: Active conversational personality code, or None.

    Returns:
        The complete prompt string sent to the extraction LLM.

    Raises:
        ValueError: When the template does not place the persona — ``str.format``
            would silently drop it, and a measurement would run without it.
    """
    if _PERSONA_SLOT not in template:
        raise ValueError(f"the extraction template must place the persona with {_PERSONA_SLOT}")
    return template.format(
        analyst_persona=_render_persona(persona_template, personality_code),
        conversation=conversation,
        existing_entries=existing_entries,
        current_chars=current_chars,
        max_chars=max_chars,
        size_warning=size_warning,
        user_language=language_name,
        max_entry_chars=max_entry_chars,
        health_context=health_context,
        inner_state_section=inner_state_section,
        previous_turn_directives_section=previous_turn_directives_section,
    )


def build_introspection_prompt(
    *,
    conversation: str,
    existing_entries: str,
    current_chars: int,
    max_chars: int,
    size_warning: str,
    language_name: str,
    max_entry_chars: int,
    health_context: str,
    inner_state_section: str,
    previous_turn_directives_section: str,
    personality_code: str | None,
    identity: OwnerIdentity | None = None,
) -> str:
    """Load the shipped templates and render the extraction prompt.

    Args:
        conversation: Formatted conversation excerpt.
        existing_entries: Formatted pre-filtered existing entries.
        current_chars: Total characters currently used by active entries.
        max_chars: The user's configured total-size ceiling.
        size_warning: Pre-computed size warning (may be empty).
        language_name: The NAME of the language to write in (``get_language_name``).
        max_entry_chars: Per-entry character ceiling.
        health_context: Optional health-metrics block (may be empty).
        inner_state_section: Optional psyche block (may be empty).
        previous_turn_directives_section: Optional deferred self-evaluation
            block (may be empty).
        personality_code: Active conversational personality code, or None.
        identity: Who the person is (ADR-412), stated last; None states nothing.

    Returns:
        The complete prompt string sent to the extraction LLM.
    """
    rendered = render_introspection_prompt(
        str(load_prompt("journal_introspection_prompt")),
        str(load_prompt("journal_analyst_persona")),
        conversation=conversation,
        existing_entries=existing_entries,
        current_chars=current_chars,
        max_chars=max_chars,
        size_warning=size_warning,
        language_name=language_name,
        max_entry_chars=max_entry_chars,
        health_context=health_context,
        inner_state_section=inner_state_section,
        previous_turn_directives_section=previous_turn_directives_section,
        personality_code=personality_code,
    )
    return _with_identity(rendered, identity)


def render_consolidation_prompt(
    template: str,
    persona_template: str,
    *,
    all_entries: str,
    current_chars: int,
    max_chars: int,
    size_warning: str,
    current_datetime: str,
    conversation_history_section: str,
    usage_patterns_section: str,
    language_name: str,
    max_entry_chars: int,
    size_management_instruction: str,
    health_signals_section: str,
    personality_code: str | None,
    portrait_sources: Mapping[str, str],
    portrait_full_tokens: int,
    portrait_brief_tokens: int,
    portrait_claims_max: int = PORTRAIT_CLAIMS_MAX,
    portrait_supports_max: int = PORTRAIT_CLAIM_SUPPORTS_MAX,
    recurrence_refs_max: int = JOURNAL_RECURRENCE_REFS_MAX,
    cold_review_template: str = "",
    creation_grounds_observed: str = "",
    cold_review_observations_max: int = 0,
    cold_review_refs_max: int = JOURNAL_COLD_REVIEW_REFS_MAX,
    promotion_evidence_min: int = JOURNAL_PROMOTION_EVIDENCE_MIN,
) -> str:
    """Render the periodic consolidation prompt from explicit templates.

    Pure function — see :func:`render_introspection_prompt`.

    The cold review's step, and the second ground of a creation it opens, are rendered
    only when the pass may note what was said (``cold_review_observations_max`` above
    zero): a prompt promises only what the pass can do (ADR-284).

    Args:
        template: Raw ``journal_consolidation_prompt`` template.
        persona_template: Raw ``journal_analyst_persona`` template.
        all_entries: Formatted working set (every active entry).
        current_chars: Total characters currently used by active entries.
        max_chars: The user's configured total-size ceiling.
        size_warning: Pre-computed size warning (may be empty).
        current_datetime: The present on the person's clock (``present_label``).
        conversation_history_section: Optional recent-history block.
        usage_patterns_section: Optional usage-pattern block.
        language_name: The NAME of the language to write in (``get_language_name``).
        max_entry_chars: Per-entry character ceiling.
        size_management_instruction: Pre-computed size directive.
        health_signals_section: Optional health-metrics block.
        personality_code: Active conversational personality code, or None.
        portrait_sources: The source sections by key (``""`` when absent), in
            any order — the prompt renders them in the declared one.
        portrait_full_tokens: Budget the prompt states for the full portrait.
        portrait_brief_tokens: Budget the prompt states for the brief portrait.
        portrait_claims_max: The claims cap the parser enforces (published, ADR-184).
        portrait_supports_max: The supports cap the parser enforces (published).
        recurrence_refs_max: The references one recurrence may cite (published, J7).
        cold_review_template: Raw ``journal_cold_review_step`` template.
        creation_grounds_observed: The clause naming an observation's ground, from
            ``journal_consolidation_lines``.
        cold_review_observations_max: The observations this pass may write (published);
            zero when it may write none — the step is then left out.
        cold_review_refs_max: The lines one observation may cite (published).
        promotion_evidence_min: The recorded confirmations an observation holds before
            it may be promoted to a directive (published; the admission enforces it).

    Returns:
        The complete prompt string sent to the consolidation LLM.
    """
    rendered = render_catalogue_sections(
        {key: portrait_sources.get(key, "") for key in PORTRAIT_SOURCE_KEYS}
    )
    sources = "\n\n".join(rendered[key] for key in PORTRAIT_SOURCE_KEYS if rendered[key])
    reviews = cold_review_observations_max > 0
    cold_review_section = (
        cold_review_template.format(
            cold_review_observations_max=cold_review_observations_max,
            cold_review_refs_max=cold_review_refs_max,
            max_entry_chars=max_entry_chars,
        ).strip()
        + _STEP_SEPARATOR
        if reviews
        else ""
    )
    prompt = template.format(
        all_entries=all_entries,
        current_chars=current_chars,
        max_chars=max_chars,
        size_warning=size_warning,
        current_datetime=current_datetime,
        conversation_history_section=conversation_history_section,
        usage_patterns_section=usage_patterns_section,
        user_language=language_name,
        max_entry_chars=max_entry_chars,
        size_management_instruction=size_management_instruction,
        health_signals_section=health_signals_section,
        portrait_sources=sources,
        portrait_full_tokens=portrait_full_tokens,
        portrait_brief_tokens=portrait_brief_tokens,
        portrait_claims_max=portrait_claims_max,
        portrait_supports_max=portrait_supports_max,
        recurrence_refs_max=recurrence_refs_max,
        cold_review_section=cold_review_section,
        creation_grounds=creation_grounds_observed if reviews else "",
        promotion_evidence_min=promotion_evidence_min,
    )
    return prompt + _PERSONA_SEPARATOR + _render_persona(persona_template, personality_code)


def build_consolidation_prompt(
    *,
    all_entries: str,
    current_chars: int,
    max_chars: int,
    size_warning: str,
    current_datetime: str,
    conversation_history_section: str,
    usage_patterns_section: str,
    language_name: str,
    max_entry_chars: int,
    size_management_instruction: str,
    health_signals_section: str,
    personality_code: str | None,
    portrait_sources: Mapping[str, str],
    identity: OwnerIdentity | None = None,
    cold_review_observations_max: int = 0,
) -> str:
    """Load the shipped templates and render the consolidation prompt.

    The portrait budgets are read HERE from the settings (ADR-184): the pure
    renderer takes them as arguments so the harness can render a candidate
    with any figure.

    Args:
        all_entries: Formatted working set (every active entry).
        current_chars: Total characters currently used by active entries.
        max_chars: The user's configured total-size ceiling.
        size_warning: Pre-computed size warning (may be empty).
        current_datetime: The present on the person's clock (``present_label``).
        conversation_history_section: Optional recent-history block.
        usage_patterns_section: Optional usage-pattern block.
        language_name: The NAME of the language to write in (``get_language_name``).
        max_entry_chars: Per-entry character ceiling.
        size_management_instruction: Pre-computed size directive.
        health_signals_section: Optional health-metrics block.
        personality_code: Active conversational personality code, or None.
        portrait_sources: The source sections by key (part B, nine since 2026-10-12).

        identity: Who the person is (ADR-412), stated last; None states nothing.
        cold_review_observations_max: The observations this pass may write from what
            was said; zero (the default) when it may write none — its step is left out.

    Returns:
        The complete prompt string sent to the consolidation LLM.
    """
    rendered = render_consolidation_prompt(
        str(load_prompt("journal_consolidation_prompt")),
        str(load_prompt("journal_analyst_persona")),
        all_entries=all_entries,
        current_chars=current_chars,
        max_chars=max_chars,
        size_warning=size_warning,
        current_datetime=current_datetime,
        conversation_history_section=conversation_history_section,
        usage_patterns_section=usage_patterns_section,
        language_name=language_name,
        max_entry_chars=max_entry_chars,
        size_management_instruction=size_management_instruction,
        health_signals_section=health_signals_section,
        personality_code=personality_code,
        portrait_sources=portrait_sources,
        portrait_full_tokens=settings.journal_portrait_full_max_tokens,
        portrait_brief_tokens=settings.journal_portrait_brief_max_tokens,
        cold_review_template=str(load_prompt("journal_cold_review_step")),
        creation_grounds_observed=consolidation_lines()["creation_grounds_observed"],
        cold_review_observations_max=cold_review_observations_max,
    )
    return _with_identity(rendered, identity)


def _with_identity(prompt: str, identity: OwnerIdentity | None) -> str:
    """The prompt, then who the person is (ADR-412): the journal reflects on them, and
    their own name, address or number is never a third party's."""
    told = owner_identity_block(identity) if identity else ""
    return f"{prompt}\n\n{told}" if told else prompt
