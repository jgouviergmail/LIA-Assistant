"""What the Claude Messages API accepts from each model generation, declared once.

Three things change between Claude generations, and each one is an HTTP 400 on
every call when it is got wrong — measured on the Claude API on 2026-09-23
(ADR-306: the Models API for the thinking shape, then near-free validation
requests for the rest):

* **sampling** — a ``temperature`` or ``top_p`` other than its default is
  refused from Opus 4.7 on (« `temperature` is deprecated for this model »);
* **forced tool choice** — ``tool_choice`` ``any``/``tool`` is refused by
  Fable 5.1, Fable 5.2, Opus 5.5, Sonnet 5.5 and the 5.6 pair; Haiku 5.5 binds
  its thinking like them and still accepts it (the response then opens on the
  tool call, no thinking);
* **thinking** — seven shapes: none (the retired 3.5 models), a token budget
  (the 4.5 generation, where ``adaptive`` and ``effort`` are refused), adaptive
  and off unless asked (4.6, then 4.7/4.8 with a visibility control), adaptive
  and ON unless disabled (Opus 5, Sonnet 5, Haiku 5.5 — ``disabled`` accepted
  at ``high`` effort or below), ON unless ``between_tools`` is asked
  (Sonnet 5.5 — ``disabled`` is refused, and its lowest setting only turns the
  up-front thinking off), always on (Fable, Opus 5.5, Opus 5.6, Sonnet 5.6 —
  ``disabled`` and ``between_tools`` are refused). The Sonnet 5.5 facts
  (2026-09-30), the Haiku 5.5 ones (2026-10-08) and those of the 5.6 pair
  (2026-12-21) were read on the vendor's migration guides and thinking
  reference, not measured; the requests LIA builds from the 5.6 row were then
  accepted (2026-12-22: every structured schema and every tool, ADR-306,
  ADR-404). The Fable 5.2 ones were measured like the first rows (2026-11-11,
  the Models API then validation requests), its implicit effort read on the
  vendor's page.

A fourth fact is not a 400 today but becomes one on every account created from
2026-08-31 — and on every account, whatever its age, on Fable 5.2 and the 5.6 pair: a
generation that binds a thinking block to the conversation that produced it
refuses that block once the history before it changed (the ``system`` prompt
LIA rebuilds every turn is enough — measured on Opus 5.5). A fifth says
whether a generation keeps a previous turn's thinking in context at all: from
Opus 4.5 and Sonnet 4.6 on it does (prompt-caching page), and LIA replays it to
the model that wrote it when that model does not bind it (``anthropic_thinking``,
ADR-362).

A sixth fact is about the PROMPT, and its answer is an HTTP 200: a generation may
decline a request that asks it to write its reasoning in its answer
(``stop_reason: refusal``, category ``reasoning_extraction``). The vendor's remedy
is to stop asking (« Change the prompt. No fallback model is recommended »,
refusal categories page, 2026-12-22), and these generations think on their own:
``llm_config_helper.may_write_its_reasoning`` says when a prompt still asks
(ADR-310 amendment 2026-12-22).

The reasoning ladder is derived from the thinking shape by
:mod:`src.core.reasoning_profiles`; this module holds the facts and nothing
else, so it imports nothing and every reader — the provider adapter, the
structured-output door, the reasoning resolution — reads the same row.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

#: How a generation reasons (see the module docstring); the reasoning family and
#: ladder are derived from it in ``reasoning_profiles``.
ClaudeThinking = Literal[
    "none", "budget", "adaptive", "opt_in", "default_on", "between_tools", "always_on"
]


@dataclass(frozen=True)
class ClaudeSurface:
    """The request surface of one Claude generation.

    Attributes:
        prefixes: The model names this row covers (a dated snapshot shares its
            alias's row). Rows are ORDERED: a newer name is tested before the
            older name it starts with.
        thinking: How the generation reasons, or ``None`` for a model this table
            does not declare.
        implicit_effort: The effort the API applies when a thinking-by-default
            generation is sent no ``effort`` (``medium`` on Opus 5.5, Haiku 5.5
            and the 5.6 pair, ``high`` elsewhere); ``None`` when the generation
            does not think unasked.
        accepts_sampling: Whether a non-default ``temperature``/``top_p`` is
            accepted.
        accepts_forced_tool_choice: Whether ``tool_choice`` may force a tool.
        accepts_json_schema: Whether native JSON output is available. Structured
            extraction can then retain thinking without optional tool use.
        binds_thinking_to_conversation: Whether a thinking block is refused
            once the history that produced it changed (« preserved thinking »).
        preserves_prior_turn_thinking: Whether the API keeps a previous turn's
            thinking in the model's context (the earlier generations strip it
            themselves, and the messages cache after it).
        refuses_written_reasoning: Whether the provider may decline a request
            whose prompt asks the model to write its reasoning in its answer.
    """

    prefixes: tuple[str, ...]
    thinking: ClaudeThinking | None
    implicit_effort: str | None
    accepts_sampling: bool
    accepts_forced_tool_choice: bool
    accepts_json_schema: bool
    binds_thinking_to_conversation: bool
    preserves_prior_turn_thinking: bool
    refuses_written_reasoning: bool


#: ORDERED: the first row whose prefix starts the model name wins. The Mythos
#: names are Glasswing's Fable under another name — declared so a manually added
#: row behaves, never offered by the catalogue (unreachable from an ordinary
#: organisation, measured on the Models API).
CLAUDE_SURFACES: tuple[ClaudeSurface, ...] = (
    ClaudeSurface(
        prefixes=("claude-3-5",),
        thinking="none",
        implicit_effort=None,
        accepts_sampling=True,
        accepts_forced_tool_choice=True,
        accepts_json_schema=False,
        binds_thinking_to_conversation=False,
        preserves_prior_turn_thinking=False,
        refuses_written_reasoning=False,
    ),
    # Fable 5.2 keeps Fable 5.1's surface (measured 2026-11-11). Named here,
    # before the Fable 5 row whose ``claude-fable-5`` prefix starts its name:
    # matched there, the structured-output door would force a tool it refuses
    # (a 400) and the binding control would not ride its thinking, on a
    # generation whose prefix check refuses a stale block on every account.
    ClaudeSurface(
        prefixes=(
            "claude-fable-5-1",
            "claude-mythos-5-1",
            "claude-fable-5-2",
            "claude-mythos-5-2",
        ),
        thinking="always_on",
        implicit_effort="high",
        accepts_sampling=False,
        accepts_forced_tool_choice=False,
        accepts_json_schema=True,
        binds_thinking_to_conversation=True,
        preserves_prior_turn_thinking=True,
        refuses_written_reasoning=True,
    ),
    # The 5.6 pair keeps Opus 5.5's surface, the Sonnet included: it left the off
    # switch of the Sonnet before it (read 2026-12-21). Named here,
    # before the Opus 5 / Sonnet 5 row whose prefixes start both names: matched
    # there, ``none`` would send ``disabled`` and the structured-output door would
    # force its tool (two 400s), and the binding control would not ride their
    # thinking, on generations that check the prefix on every account.
    ClaudeSurface(
        prefixes=("claude-opus-5-5", "claude-opus-5-6", "claude-sonnet-5-6"),
        thinking="always_on",
        implicit_effort="medium",
        accepts_sampling=False,
        accepts_forced_tool_choice=False,
        accepts_json_schema=True,
        binds_thinking_to_conversation=True,
        preserves_prior_turn_thinking=True,
        refuses_written_reasoning=True,
    ),
    # Before the Opus 5 / Sonnet 5 row, whose ``claude-sonnet-5`` prefix starts
    # this name: matched there, ``none`` would send ``disabled`` (a 400) and the
    # structured-output door would force its tool (another 400).
    ClaudeSurface(
        prefixes=("claude-sonnet-5-5",),
        thinking="between_tools",
        implicit_effort="high",
        accepts_sampling=False,
        accepts_forced_tool_choice=False,
        accepts_json_schema=True,
        binds_thinking_to_conversation=True,
        preserves_prior_turn_thinking=True,
        refuses_written_reasoning=True,
    ),
    # The first generation that binds its thinking to the conversation AND still
    # accepts a forced tool: the two columns are independent facts.
    ClaudeSurface(
        prefixes=("claude-haiku-5-5",),
        thinking="default_on",
        implicit_effort="medium",
        accepts_sampling=False,
        accepts_forced_tool_choice=True,
        accepts_json_schema=True,
        binds_thinking_to_conversation=True,
        preserves_prior_turn_thinking=True,
        refuses_written_reasoning=True,
    ),
    ClaudeSurface(
        prefixes=("claude-fable-5", "claude-mythos-5"),
        thinking="always_on",
        implicit_effort="high",
        accepts_sampling=False,
        accepts_forced_tool_choice=True,
        accepts_json_schema=True,
        binds_thinking_to_conversation=False,
        preserves_prior_turn_thinking=True,
        refuses_written_reasoning=True,
    ),
    ClaudeSurface(
        prefixes=("claude-opus-5",),
        thinking="default_on",
        implicit_effort="high",
        accepts_sampling=False,
        accepts_forced_tool_choice=True,
        accepts_json_schema=True,
        binds_thinking_to_conversation=False,
        preserves_prior_turn_thinking=True,
        refuses_written_reasoning=True,
    ),
    # Opus 5's request surface, without its safeguards: the refusal pages do not
    # list this model (read 2026-12-22).
    ClaudeSurface(
        prefixes=("claude-sonnet-5",),
        thinking="default_on",
        implicit_effort="high",
        accepts_sampling=False,
        accepts_forced_tool_choice=True,
        accepts_json_schema=True,
        binds_thinking_to_conversation=False,
        preserves_prior_turn_thinking=True,
        refuses_written_reasoning=False,
    ),
    ClaudeSurface(
        prefixes=("claude-opus-4-7", "claude-opus-4-8"),
        thinking="opt_in",
        implicit_effort=None,
        accepts_sampling=False,
        accepts_forced_tool_choice=True,
        accepts_json_schema=True,
        binds_thinking_to_conversation=False,
        preserves_prior_turn_thinking=True,
        refuses_written_reasoning=False,
    ),
    ClaudeSurface(
        prefixes=("claude-opus-4-6", "claude-sonnet-4-6"),
        thinking="adaptive",
        implicit_effort=None,
        accepts_sampling=True,
        accepts_forced_tool_choice=True,
        accepts_json_schema=True,
        binds_thinking_to_conversation=False,
        preserves_prior_turn_thinking=True,
        refuses_written_reasoning=False,
    ),
    # The 4.5 generation, plus the retired 4.0/4.1 names still found in the
    # registries (``claude-opus-4-20250514``, ``claude-sonnet-4-0``...). One
    # thinking shape, different JSON availability and thinking retention:
    # Opus 4.5 keeps a prior turn's thinking, the others strip it. The 4.5
    # rows precede the legacy prefixes and alone admit native JSON.
    ClaudeSurface(
        prefixes=("claude-opus-4-5",),
        thinking="budget",
        implicit_effort=None,
        accepts_sampling=True,
        accepts_forced_tool_choice=True,
        accepts_json_schema=True,
        binds_thinking_to_conversation=False,
        preserves_prior_turn_thinking=True,
        refuses_written_reasoning=False,
    ),
    ClaudeSurface(
        prefixes=("claude-haiku-4-5", "claude-sonnet-4-5"),
        thinking="budget",
        implicit_effort=None,
        accepts_sampling=True,
        accepts_forced_tool_choice=True,
        accepts_json_schema=True,
        binds_thinking_to_conversation=False,
        preserves_prior_turn_thinking=False,
        refuses_written_reasoning=False,
    ),
    ClaudeSurface(
        prefixes=("claude-opus-4", "claude-sonnet-4"),
        thinking="budget",
        implicit_effort=None,
        accepts_sampling=True,
        accepts_forced_tool_choice=True,
        accepts_json_schema=False,
        binds_thinking_to_conversation=False,
        preserves_prior_turn_thinking=False,
        refuses_written_reasoning=False,
    ),
)

#: A generation released after this table: sent what EVERY generation accepts —
#: no sampling parameter (the API default applies), no forced tool call (the
#: auto-tool path works everywhere), no binding control (it requires a thinking
#: form an unknown model may refuse), no prior-turn thinking (a history without
#: it is accepted by every generation), no request to write its reasoning (a prompt
#: without one too). Its reasoning stays unknown.
UNDECLARED_CLAUDE = ClaudeSurface(
    prefixes=(),
    thinking=None,
    implicit_effort=None,
    accepts_sampling=False,
    accepts_forced_tool_choice=False,
    accepts_json_schema=False,
    binds_thinking_to_conversation=False,
    preserves_prior_turn_thinking=False,
    refuses_written_reasoning=True,
)


def claude_surface(model: str) -> ClaudeSurface:
    """The declared surface of a Claude model.

    Args:
        model: The Claude model name as configured (alias or dated snapshot).

    Returns:
        The first matching row, or :data:`UNDECLARED_CLAUDE`. Never raises.
    """
    for surface in CLAUDE_SURFACES:
        if model.startswith(surface.prefixes):
            return surface
    return UNDECLARED_CLAUDE


def requests_thinking(thinking: object) -> bool:
    """Whether a ``thinking`` request field switches thinking ON.

    The shape is the Claude API's: ``enabled`` (a budget) and ``adaptive`` think,
    ``disabled`` does not, and neither does ``between_tools`` (Sonnet 5.5's off
    switch: no up-front thinking, only the notes it writes between tool calls
    come back as thinking blocks). Reading the key's mere presence instead -- the rule
    before ADR-306 -- stopped being the same question the day ``disabled`` had
    to be spelled out for Opus 5 and Sonnet 5.

    Args:
        thinking: The field as it will be sent, or anything else.

    Returns:
        True only for a mapping whose ``type`` asks for thinking.
    """
    return isinstance(thinking, Mapping) and thinking.get("type") in ("enabled", "adaptive")


def sampling_omitted(model: str, thinking: object) -> bool:
    """Whether ``temperature`` and ``top_p`` must stay out of a request.

    Two causes, both 400s: thinking switched on (« temperature may only be set
    to 1 when thinking is enabled »), and a generation that refuses a
    non-default sampling parameter outright (Opus 4.7 on). The provider adapter
    and the configuration write path read this one rule, so what an
    administrator can store is what a request can carry.

    Args:
        model: The Claude model name.
        thinking: The ``thinking`` field the request carries (or would).

    Returns:
        True when neither parameter may be sent.
    """
    return requests_thinking(thinking) or not claude_surface(model).accepts_sampling


__all__ = [
    "CLAUDE_SURFACES",
    "UNDECLARED_CLAUDE",
    "ClaudeSurface",
    "ClaudeThinking",
    "claude_surface",
    "requests_thinking",
    "sampling_omitted",
]
