"""One vendor agent, three mandates — what each call says and knows (lot 2).

The agent is provisioned once with the THIRD-PARTY mandate baked in (read-only,
free/busy only, a stated objective). The owner's own call and the number-
verification call speak under a DIFFERENT mandate, sent as a per-call override
the vendor accepts once the agent allows it (measured 2026-09-16 on the
production ElevenLabs workspace: prompt and first message). What is rendered
here is the mandate's own two fields (:class:`MandateOverride`); the vendor
whose agent phones writes them on its wire (``telephony/vendor.py``).
One agent, so the voice, language, model and duration cap stay in one place —
the vendor's portal (owner decision, 2026-09-16); one override per call, so
nothing of the owner's context is ever baked into an agent that also phones
strangers. The live tools of an owner call are attached to the AGENT by the
dial path and named here for the prompt: the vendor refuses ``tool_ids``
inside an override (measured on a real call, 2026-09-16 — the call died at
pickup on « Tool IDs not attached to this agent »).

The override is rendered HERE, server-side, with ``str.format`` — never left to
the vendor's ``{{...}}`` substitution. Two reasons: the guard on placeholders
can then prove every key is produced, and a ``{{x}}`` inside the person's own
data (an e-mail subject) would otherwise become a vendor variable the call
cannot resolve, so every value is neutralised before it is formatted in.

A kind without a mandate refuses the boot (ADR-085): the dial path indexes
this table without a fallback, and a silent default would run the owner's
call under the stranger's rules.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Final

from src.core.i18n import get_language_name
from src.core.i18n_telephony import (
    get_availability_phrases,
    get_greeting_first_message,
    get_self_greeting,
    get_verification_greeting,
)
from src.core.i18n_treatments import render_treatment_domain
from src.core.prompt_store import parse_prompt_sections, read_prompt_file
from src.core.time_utils import format_datetime_for_display
from src.domains.telephony.agent_toolbox import AgentToolbox, toolbox_words
from src.domains.telephony.models import CallKind
from src.domains.telephony.prompts.loader import TelephonyPromptName, load_telephony_prompt
from src.domains.voice.cue_prompt import live_cues_block
from src.domains.voice.expressive_cues import NO_CUES, CueDialect
from src.domains.voice_sessions.expression import PERSON_CUES
from src.domains.voice_sessions.mandate import (
    DelegationBlockInputs,
    neutralise_vendor_syntax,
    personality_block,
    render_delegation_block,
)
from src.domains.voice_sessions.session import VoiceSessionMode

#: The language the prompt files are written in.
PROMPT_LANGUAGE: Final = "en"

#: The two greetings, keyed by kind. The third-party greeting keeps the vendor
#: syntax (it is baked into the agent and the vendor fills ``{{user_name}}``);
#: the other two are rendered here.
_GREETINGS: Final[Mapping[CallKind, Callable[[str, str], str]]] = {
    CallKind.THIRD_PARTY: lambda language, _name: get_greeting_first_message(language),
    CallKind.SELF: lambda language, name: get_self_greeting(language, name=name),
    CallKind.VERIFICATION: lambda language, name: get_verification_greeting(language, name=name),
}


@dataclass(frozen=True)
class CallMandate:
    """What one kind of call needs, declared once.

    Attributes:
        kind: The call kind.
        overrides_agent: True when the call sends a per-call override (prompt
            and greeting) instead of the baked agent.
        prompt_name: The versioned prompt the override renders; None for the
            baked mandate.
        prefetch_availability: Whether the free/busy projection is read and
            given to the agent.
        rich_context: Whether the chat's context block is rendered into the
            prompt (subject to the person's own switch).
    """

    kind: CallKind
    overrides_agent: bool
    prompt_name: TelephonyPromptName | None
    prefetch_availability: bool
    rich_context: bool


@dataclass(frozen=True, slots=True)
class MandateOverride:
    """What a mandate replaces on the provisioned agent, for ONE call.

    The two fields every vendor lets a call override; each vendor writes them
    on its own wire.

    Attributes:
        prompt: The rendered system prompt.
        first_message: The greeting spoken the instant the call connects.
    """

    prompt: str
    first_message: str


@dataclass(frozen=True)
class MandateInputs:
    """Everything a rendered override can draw on for one call.

    Attributes:
        language: Backend-canonical language code.
        user_name: What the assistant calls the person.
        objective: The purpose of the call, in the person's words.
        user_context: The rendered context block (lot 4), or "" when none.
        availability_summary: The free/busy projection, or "" when not read.
        now: The instant of the dial.
        timezone: The person's IANA zone, for the spoken clock.
        toolbox: The system tools the vendor's agent holds on the call — what
            a frame names when it tells the voice to hang up or to handle a
            voicemail (ADR-393).
        verification_code: The digits to read aloud (verification only).
        live_tool_domains: The domains the live lookups of an owner call may
            read (lot 8), for the prompt — named in words, never fifty tool
            names; empty when none.
        personality: The instruction the person configured for LIA's
            personality (lot 9) — the same the chat and the voice flow weave
            in; "" when none could be read.
        result_budget_tokens: The published bound of a delegated answer
            (Live mode, ADR-301) — what the delegation block states.
        cue_dialect: What the agent's speaking engine performs (ADR-373):
            an owner frame lists the cues the voice may write, and only then.
    """

    language: str
    user_name: str
    objective: str
    user_context: str
    availability_summary: str
    now: datetime
    timezone: str
    toolbox: AgentToolbox
    verification_code: str = ""
    live_tool_domains: tuple[str, ...] = ()
    personality: str = ""
    result_budget_tokens: int = 0
    cue_dialect: CueDialect = NO_CUES


MANDATES: Final[Mapping[CallKind, CallMandate]] = {
    CallKind.THIRD_PARTY: CallMandate(
        kind=CallKind.THIRD_PARTY,
        overrides_agent=False,
        prompt_name=None,
        prefetch_availability=True,
        rich_context=False,
    ),
    CallKind.SELF: CallMandate(
        kind=CallKind.SELF,
        overrides_agent=True,
        prompt_name="telephony_self_call_system_prompt",
        prefetch_availability=True,
        rich_context=True,
    ),
    CallKind.VERIFICATION: CallMandate(
        kind=CallKind.VERIFICATION,
        overrides_agent=True,
        prompt_name="telephony_verification_prompt",
        prefetch_availability=False,
        rich_context=False,
    ),
}

#: The owner mandate in LIVE mode (ADR-301): the voice holds no context and no
#: lookup of its own — every request goes through the one delegation function
#: and LIA acts in the person's conversation — so nothing is prefetched and
#: nothing of the chat's context is rendered. Same kind, another shape; the
#: MODE picks it (``mandate_for``), never a second call kind.
LIVE_SELF_MANDATE: Final = CallMandate(
    kind=CallKind.SELF,
    overrides_agent=True,
    prompt_name="telephony_self_live_system_prompt",
    prefetch_availability=False,
    rich_context=False,
)


def assert_mandate_completeness() -> None:
    """Refuse to boot on a call kind without a mandate (ADR-085).

    Raises:
        RuntimeError: naming the kinds that have none.
    """
    missing = [kind.value for kind in CallKind if kind not in MANDATES]
    if missing:
        raise RuntimeError(f"CallKind without a mandate in telephony/mandates.py: {missing}")


def mandate_for(kind: CallKind, *, mode: VoiceSessionMode = "direct") -> CallMandate:
    """The mandate of a kind — and, for the owner's call, of its mode.

    Args:
        kind: The call kind.
        mode: How the owner's call runs (ADR-301); ignored for every other kind.

    Returns:
        Its mandate; the boot assert guarantees one exists.
    """
    if kind is CallKind.SELF and mode == "delegated":
        return LIVE_SELF_MANDATE
    return MANDATES[kind]


def spoken_digits(code: str) -> str:
    """Space the digits of a code so a TTS reads them one by one.

    Args:
        code: The digits.

    Returns:
        ``"4 7 1 9"`` for ``"4719"``.
    """
    return " ".join(code)


def _scaffold_lines() -> dict[str, str]:
    """The one-line scaffolds of the owner prompt, from their lines file."""
    return dict(parse_prompt_sections(read_prompt_file("telephony_self_call_lines"), 2))


def _self_prompt(inputs: MandateInputs) -> str:
    template = load_telephony_prompt("telephony_self_call_system_prompt", "v1")
    phrases = get_availability_phrases(inputs.language)
    lines = _scaffold_lines()
    context_block = neutralise_vendor_syntax(inputs.user_context.strip()) or lines["no_context"]
    availability_block = (
        neutralise_vendor_syntax(inputs.availability_summary.strip()) or phrases["unavailable"]
    )
    # The domains in the prompt's own language (English): the vendor's model
    # reads each tool's description beside them.
    domains = ", ".join(
        render_treatment_domain(domain, PROMPT_LANGUAGE) for domain in inputs.live_tool_domains
    )
    live_tools_block = (
        lines["live_tools"].format(live_tool_domains=domains)
        if inputs.live_tool_domains
        else lines["no_live_tools"]
    )
    tools = toolbox_words(inputs.toolbox)
    # The placeholders stay EXPLICIT in both owner frames: the AST guard on
    # placeholders reads keyword arguments, and a spread ``**fields`` would
    # blind it to the whole frame.
    return template.format(
        hang_up_tool=tools.hang_up_tool,
        voicemail_handling=tools.voicemail_handling,
        voicemail_tool_line=tools.voicemail_tool_line,
        current_datetime=format_datetime_for_display(inputs.now, inputs.timezone, inputs.language),
        user_name=neutralise_vendor_syntax(inputs.user_name),
        language_name=get_language_name(inputs.language),
        objective=_objective(inputs, lines),
        user_context_block=context_block,
        availability_block=availability_block,
        live_tools_block=live_tools_block,
        personality_block=neutralise_vendor_syntax(
            personality_block(inputs.personality, user_name=inputs.user_name)
        ),
        expression_block=_expression_block(inputs),
    )


def third_party_manner() -> str:
    """The manner a STRANGER hears (owner, 2026-11-07): cordial, never the personality.

    The baked agent reads it in its ``<personality_profile>`` slot, as a
    dynamic variable, on every call that is not the person's own.
    """
    return _scaffold_lines()["third_party_manner"]


def _expression_block(inputs: MandateInputs) -> str:
    """The cues an owner call's voice may write: the person's whole vocabulary (ADR-373)."""
    return live_cues_block(inputs.cue_dialect, PERSON_CUES)


def _objective(inputs: MandateInputs, lines: dict[str, str]) -> str:
    """The call's purpose, neutralised, or the lines file's catch-up when none was stated."""
    return neutralise_vendor_syntax(inputs.objective.strip() or lines["no_objective"])


def _self_live_prompt(inputs: MandateInputs) -> str:
    """The owner mandate in Live mode: the direct frame around the shared delegation block.

    The block is the browser mandate's own (``voice_sessions/mandate.py``),
    rendered for an ASYNCHRONOUS delegation — the vendor tool is async, so the
    voice announces the call and keeps talking (lot 0). No context, no
    availability, no lookup: the voice holds nothing, LIA does.
    """
    template = load_telephony_prompt("telephony_self_live_system_prompt", "v1")
    lines = _scaffold_lines()
    # The whole block is neutralised once, the person's name inside it included.
    delegation_block = neutralise_vendor_syntax(
        render_delegation_block(
            DelegationBlockInputs(
                user_name=inputs.user_name,
                result_budget_tokens=inputs.result_budget_tokens,
                async_delegation=True,
            )
        )
    )
    tools = toolbox_words(inputs.toolbox)
    return template.format(
        hang_up_tool=tools.hang_up_tool,
        voicemail_handling=tools.voicemail_handling,
        voicemail_tool_line=tools.voicemail_tool_line,
        current_datetime=format_datetime_for_display(inputs.now, inputs.timezone, inputs.language),
        user_name=neutralise_vendor_syntax(inputs.user_name),
        language_name=get_language_name(inputs.language),
        objective=_objective(inputs, lines),
        personality_block=neutralise_vendor_syntax(
            personality_block(inputs.personality, user_name=inputs.user_name)
        ),
        delegation_block=delegation_block,
        expression_block=_expression_block(inputs),
    )


def _verification_prompt(inputs: MandateInputs) -> str:
    template = load_telephony_prompt("telephony_verification_prompt", "v1")
    tools = toolbox_words(inputs.toolbox)
    return template.format(
        hang_up_tool=tools.hang_up_tool,
        voicemail_handling=tools.voicemail_handling,
        voicemail_tool_line=tools.voicemail_tool_line,
        voicemail_example=tools.voicemail_example,
        user_name=neutralise_vendor_syntax(inputs.user_name),
        language_name=get_language_name(inputs.language),
        code_spoken=spoken_digits(inputs.verification_code),
    )


#: Which renderer draws each override prompt — ONE table, so a prompt name
#: without a renderer is a boot-time omission rather than a silent fallback.
_RENDERERS: Final[Mapping[TelephonyPromptName, Callable[[MandateInputs], str]]] = {
    "telephony_self_call_system_prompt": _self_prompt,
    "telephony_self_live_system_prompt": _self_live_prompt,
    "telephony_verification_prompt": _verification_prompt,
}


def build_override(
    kind: CallKind, inputs: MandateInputs, *, mode: VoiceSessionMode = "direct"
) -> MandateOverride | None:
    """The per-call override of a kind, fully rendered.

    Args:
        kind: The call kind.
        inputs: What the render can draw on.
        mode: How the owner's call runs (ADR-301).

    Returns:
        What the call replaces on the agent, or None for the baked mandate.
    """
    mandate = mandate_for(kind, mode=mode)
    if not mandate.overrides_agent or mandate.prompt_name is None:
        return None
    return MandateOverride(
        prompt=_RENDERERS[mandate.prompt_name](inputs),
        first_message=_GREETINGS[kind](inputs.language, inputs.user_name),
    )


async def append_owner_portrait(
    override: MandateOverride | None,
    *,
    user: Any,
    kind: CallKind,
    user_context: str,
    rich_context_allowed: bool,
) -> MandateOverride | None:
    """Add a current portrait only to an owner's private per-call override.

    The compiled block is retained whole within the existing dynamic-context
    budget. Third-party and verification calls never open the journal.

    Returns:
        The override, its prompt followed by the portrait when one is read —
        a NEW value, the one handed in is never changed.
    """
    if override is None or kind is not CallKind.SELF or user is None:
        return override
    if not rich_context_allowed or not getattr(user, "phone_rich_context_enabled", False):
        return override
    if "journal" in (user.phone_disabled_domains or ()):
        return override
    from src.core.config import settings
    from src.domains.journals.portrait_builder import build_journal_user_model_block

    portrait = await build_journal_user_model_block(
        user.id,
        format="brief",
        flow="phone",
        max_tokens=settings.telephony_self_context_max_tokens,
        budget_prefix=user_context,
        require_phone_context=True,
    )
    if not portrait:
        return override
    return replace(override, prompt=f"{override.prompt}\n\n{neutralise_vendor_syntax(portrait)}")


__all__ = [
    "MANDATES",
    "CallMandate",
    "MandateInputs",
    "MandateOverride",
    "assert_mandate_completeness",
    "build_override",
    "append_owner_portrait",
    "mandate_for",
    "spoken_digits",
]
