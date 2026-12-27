"""The request surface each Claude generation accepts, pinned to what the API answered.

Every expectation below is a literal read on the Claude API on 2026-09-23 (the
Models API for the thinking shape, then near-free validation requests — count
tokens, ``max_tokens=0`` — for the rest; ADR-306). A wrong row is not a style
problem: each column is an HTTP 400 when it is got wrong, on every call.
"""

from __future__ import annotations

import pytest

from src.core.claude_surface import claude_surface

pytestmark = pytest.mark.unit

#: model -> (thinking, accepts_sampling, accepts_forced_tool_choice, binds_thinking)
MEASURED: dict[str, tuple[str, bool, bool, bool]] = {
    # ``adaptive`` refused (400) on the 4.5 generation: thinking is a token budget.
    "claude-haiku-4-5": ("budget", True, True, False),
    "claude-haiku-4-5-20251001": ("budget", True, True, False),
    "claude-sonnet-4-5": ("budget", True, True, False),
    "claude-sonnet-4-5-20250929": ("budget", True, True, False),
    "claude-opus-4-5": ("budget", True, True, False),
    "claude-opus-4-5-20251101": ("budget", True, True, False),
    # Adaptive, off unless asked; sampling still accepted.
    "claude-opus-4-6": ("adaptive", True, True, False),
    "claude-sonnet-4-6": ("adaptive", True, True, False),
    # « `temperature` is deprecated for this model » from Opus 4.7 on.
    "claude-opus-4-7": ("opt_in", False, True, False),
    "claude-opus-4-8": ("opt_in", False, True, False),
    # Thinks when the request says nothing; ``disabled`` still accepted.
    "claude-opus-5": ("default_on", False, True, False),
    "claude-sonnet-5": ("default_on", False, True, False),
    # ``thinking.type.disabled`` refused: thinking cannot be switched off.
    "claude-fable-5": ("always_on", False, True, False),
    # « tool_choice: type "tool" and "any" are not supported for this model »,
    # and a replayed thinking block is bound to the conversation that made it.
    "claude-fable-5-1": ("always_on", False, False, True),
    "claude-opus-5-5": ("always_on", False, False, True),
    # Measured 2026-11-11 (the Models API, then validation requests): Fable 5.1's
    # surface. ``thinking.type.disabled``, a non-default ``temperature`` and a
    # forced ``tool_choice`` are 400s; a thinking block replayed after the
    # ``system`` prompt changed is a 400 (« The block is bound to a different
    # conversation ») and is dropped under the binding control, while the same
    # block on an unchanged prefix is accepted.
    "claude-fable-5-2": ("always_on", False, False, True),
    # Read on the vendor's migration guide (2026-09-30), NOT measured -- no
    # Anthropic credit was left for a probe: ``disabled`` refused, its lowest
    # setting is ``between_tools``, forced tool choice refused, thinking bound.
    "claude-sonnet-5-5": ("between_tools", False, False, True),
    # Read on the vendor's overview, migration guide and thinking reference
    # (2026-10-08), NOT measured -- no spend on the Anthropic account: thinks
    # unasked, ``disabled`` accepted at ``high`` effort or below, sampling refused,
    # a replayed thinking block bound to its conversation -- and yet a forced
    # ``tool_choice`` ACCEPTED (the response then opens on the tool call).
    "claude-haiku-5-5": ("default_on", False, True, True),
    # Read on the vendor's migration guides and pricing page (2026-12-21); what LIA
    # sends them was accepted on 2026-12-22 (ADR-306, ADR-404). Both keep Opus 5.5's
    # surface, the Sonnet included (``between_tools`` stays Sonnet 5.5's alone).
    "claude-opus-5-6": ("always_on", False, False, True),
    "claude-sonnet-5-6": ("always_on", False, False, True),
}


@pytest.mark.parametrize(("model", "expected"), sorted(MEASURED.items()))
def test_each_served_model_resolves_to_its_measured_surface(
    model: str, expected: tuple[str, bool, bool, bool]
) -> None:
    surface = claude_surface(model)
    assert (
        surface.thinking,
        surface.accepts_sampling,
        surface.accepts_forced_tool_choice,
        surface.binds_thinking_to_conversation,
    ) == expected


def test_a_newer_name_is_never_captured_by_its_older_prefix() -> None:
    """``claude-opus-5`` is a prefix of ``claude-opus-5-5``, ``claude-opus-4`` of
    ``claude-opus-4-8``: an order mistake gives a model its predecessor's surface —
    the budget form Opus 4.8 refuses, or the forced tool call Opus 5.5 refuses."""
    assert claude_surface("claude-opus-5-5").accepts_forced_tool_choice is False
    assert claude_surface("claude-opus-5").accepts_forced_tool_choice is True
    assert claude_surface("claude-fable-5-1").binds_thinking_to_conversation is True
    assert claude_surface("claude-fable-5").binds_thinking_to_conversation is False
    # ``claude-fable-5`` is a prefix of ``claude-fable-5-2`` as well: matched
    # there it would be forced a tool it refuses, and sent back a thinking block
    # its prefix check rejects on every account.
    assert claude_surface("claude-fable-5-2").accepts_forced_tool_choice is False
    assert claude_surface("claude-fable-5-2").binds_thinking_to_conversation is True
    assert claude_surface("claude-fable-5").accepts_forced_tool_choice is True
    assert claude_surface("claude-opus-4-8").thinking == "opt_in"
    assert claude_surface("claude-opus-4-7").thinking == "opt_in"
    # ``claude-sonnet-5`` is a prefix of ``claude-sonnet-5-5``: matched there it
    # would send ``disabled`` and force the structured-output tool, two 400s.
    assert claude_surface("claude-sonnet-5-5").thinking == "between_tools"
    assert claude_surface("claude-sonnet-5").thinking == "default_on"
    # The same two prefixes start ``claude-opus-5-6`` and ``claude-sonnet-5-6``:
    # matched there, ``none`` would send ``disabled`` and the structured-output
    # door would force its tool, two 400s on each of them.
    assert claude_surface("claude-opus-5-6").thinking == "always_on"
    assert claude_surface("claude-sonnet-5-6").thinking == "always_on"


def _facts(model: str) -> tuple[object, ...]:
    surface = claude_surface(model)
    return (
        surface.thinking,
        surface.implicit_effort,
        surface.accepts_sampling,
        surface.accepts_forced_tool_choice,
        surface.binds_thinking_to_conversation,
    )


def test_the_mythos_models_share_the_fable_surface() -> None:
    """Glasswing's Mythos is the same model as Fable under another name (not
    reachable from an ordinary organisation, so not offered by the catalogue)."""
    assert _facts("claude-mythos-5-2") == _facts("claude-fable-5-2")
    assert _facts("claude-mythos-5-1") == _facts("claude-fable-5-1")
    assert _facts("claude-mythos-5") == _facts("claude-fable-5")


def test_fable_5_2_keeps_the_surface_of_fable_5_1() -> None:
    """« Neither is a change if you come from Claude Fable 5.1 » (What's new in
    Claude Fable 5.2, 2026-11-11): what differs is who the prefix check applies
    to, which no column of the surface says."""
    assert _facts("claude-fable-5-2") == _facts("claude-fable-5-1")
    assert _facts("claude-fable-5-2") != _facts("claude-fable-5")


def test_the_5_6_pair_keeps_the_surface_of_opus_5_5() -> None:
    """One row for the three names: Sonnet 5.6 left its predecessor's off switch."""
    assert _facts("claude-opus-5-6") == _facts("claude-opus-5-5")
    assert _facts("claude-sonnet-5-6") == _facts("claude-opus-5-5")
    assert _facts("claude-sonnet-5-6") != _facts("claude-sonnet-5-5")


def test_the_implicit_effort_is_the_one_the_api_applies_unasked() -> None:
    """Opus 5.5 defaults to ``medium``, every other thinking-by-default model to
    ``high`` (models overview, 2026-09-23); a model that does not think unasked
    has none."""
    assert claude_surface("claude-opus-5-5").implicit_effort == "medium"
    assert claude_surface("claude-fable-5-1").implicit_effort == "high"
    # « The API default is high » (What's new in Claude Fable 5.2, 2026-11-11).
    assert claude_surface("claude-fable-5-2").implicit_effort == "high"
    assert claude_surface("claude-opus-5").implicit_effort == "high"
    assert claude_surface("claude-sonnet-5").implicit_effort == "high"
    assert claude_surface("claude-sonnet-5-5").implicit_effort == "high"
    # Haiku 5.5's default is ``medium`` too (effort reference, 2026-10-08).
    assert claude_surface("claude-haiku-5-5").implicit_effort == "medium"
    # So is the 5.6 pair's, the Sonnet included (migration guides, 2026-12-21).
    assert claude_surface("claude-opus-5-6").implicit_effort == "medium"
    assert claude_surface("claude-sonnet-5-6").implicit_effort == "medium"
    assert claude_surface("claude-opus-4-8").implicit_effort is None
    assert claude_surface("claude-opus-4-6").implicit_effort is None


def test_an_undeclared_claude_model_gets_the_strictest_surface() -> None:
    """A generation released after this table is sent what every generation
    accepts: no sampling parameter (the API default applies), no forced tool
    call (the auto-tool path works everywhere), no binding beta (it requires a
    thinking form an unknown model may refuse)."""
    surface = claude_surface("claude-opus-6")
    assert surface.thinking is None
    assert surface.accepts_sampling is False
    assert surface.accepts_forced_tool_choice is False
    assert surface.binds_thinking_to_conversation is False
    assert surface.implicit_effort is None
    # A prompt that asks for no written reasoning is accepted by every generation.
    assert surface.refuses_written_reasoning is True


#: model -> whether the API keeps a previous turn's thinking in the model's
#: context. Read on the prompt-caching page (2026-10-22): « Opus 4.5 and later,
#: Sonnet 4.6 and later, Haiku 5.5, Fable and Mythos » keep it; the earlier
#: Opus, Sonnet and Haiku models strip it themselves. Measured the same day on
#: ``claude-sonnet-5``: a replayed block, in LIA's two-assistant history shape,
#: is accepted and billed as input (ADR-362).
PRESERVES_PRIOR_TURN_THINKING: dict[str, bool] = {
    "claude-3-5-sonnet": False,
    "claude-sonnet-4": False,
    "claude-opus-4-1": False,
    "claude-haiku-4-5": False,
    "claude-sonnet-4-5": False,
    "claude-sonnet-4-5-20250929": False,
    "claude-opus-4-5": True,
    "claude-opus-4-5-20251101": True,
    "claude-opus-4-6": True,
    "claude-sonnet-4-6": True,
    "claude-opus-4-7": True,
    "claude-opus-4-8": True,
    "claude-opus-5": True,
    "claude-sonnet-5": True,
    "claude-fable-5": True,
    "claude-mythos-5": True,
    "claude-fable-5-1": True,
    "claude-fable-5-2": True,
    "claude-mythos-5-2": True,
    "claude-opus-5-5": True,
    "claude-sonnet-5-5": True,
    "claude-haiku-5-5": True,
    "claude-opus-5-6": True,
    "claude-sonnet-5-6": True,
}


@pytest.mark.parametrize(("model", "expected"), sorted(PRESERVES_PRIOR_TURN_THINKING.items()))
def test_each_generation_says_whether_it_keeps_prior_turn_thinking(
    model: str, expected: bool
) -> None:
    assert claude_surface(model).preserves_prior_turn_thinking is expected


def test_opus_4_5_is_not_captured_by_the_older_opus_4_prefix() -> None:
    """The 4.5 generation shares its request surface but not its thinking
    retention: Opus 4.5 keeps prior thinking, Sonnet and Haiku 4.5 do not."""
    assert _facts("claude-opus-4-5") == _facts("claude-sonnet-4-5")
    assert claude_surface("claude-opus-4-5").preserves_prior_turn_thinking is True
    assert claude_surface("claude-opus-4-1").preserves_prior_turn_thinking is False


def test_an_undeclared_claude_model_keeps_no_prior_thinking() -> None:
    """Unknown retention reads as none: the history is sent without it."""
    assert claude_surface("claude-opus-6").preserves_prior_turn_thinking is False


#: model -> whether the provider may decline a request whose PROMPT asks the model
#: to write its reasoning in the answer (HTTP 200, ``stop_reason: refusal``, category
#: ``reasoning_extraction``). Read on the vendor's refusal pages (2026-12-22): Opus 5
#: is listed, Sonnet 5 is not. Seen on three of them with the ReAct loop's own
#: ``<thought>`` instruction: Opus 5.6 declined 3 calls of 3 with it and none of 2
#: without (2026-12-22); in service since 2026-12-07, Haiku 5.5 answered nothing to 24
#: calls of 869 and Sonnet 5.5 to 2 of 20.
REFUSES_WRITTEN_REASONING: dict[str, bool] = {
    "claude-3-5-sonnet": False,
    "claude-opus-4-1": False,
    "claude-haiku-4-5": False,
    "claude-sonnet-4-5-20250929": False,
    "claude-opus-4-5": False,
    "claude-opus-4-6": False,
    "claude-sonnet-4-6": False,
    "claude-opus-4-7": False,
    "claude-opus-4-8": False,
    "claude-sonnet-5": False,
    "claude-opus-5": True,
    "claude-fable-5": True,
    "claude-mythos-5": True,
    "claude-fable-5-1": True,
    "claude-mythos-5-1": True,
    "claude-fable-5-2": True,
    "claude-mythos-5-2": True,
    "claude-opus-5-5": True,
    "claude-sonnet-5-5": True,
    "claude-haiku-5-5": True,
    "claude-opus-5-6": True,
    "claude-sonnet-5-6": True,
}


@pytest.mark.parametrize(("model", "expected"), sorted(REFUSES_WRITTEN_REASONING.items()))
def test_each_generation_says_whether_it_declines_to_write_its_reasoning(
    model: str, expected: bool
) -> None:
    assert claude_surface(model).refuses_written_reasoning is expected


def test_opus_5_and_sonnet_5_share_every_other_fact() -> None:
    """Two rows for one request surface: only the safeguards tell them apart."""
    assert _facts("claude-opus-5") == _facts("claude-sonnet-5")
    assert claude_surface("claude-opus-5-20260401").refuses_written_reasoning is True
    assert claude_surface("claude-sonnet-5-20260401").refuses_written_reasoning is False
