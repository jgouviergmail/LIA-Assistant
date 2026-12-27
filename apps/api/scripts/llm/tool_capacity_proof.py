"""How many tools a model takes, MEASURED on LIA's own catalogue (ADR-404).

A MEASUREMENT, never a gate (ADR-155): it calls real provider APIs on the instance's keys
and spends money; the spend is read from each answer's usage and reported, nothing is
written to the catalogue. Run it inside the API container, which holds the keys::

    docker exec -w /app lia-api-dev python -m scripts.llm.tool_capacity_proof \\
        --models openai:<model>,anthropic:<model> --budget-eur 0.5 \\
        [--deferred-only] [--dry-run]

What it settles, for each model named, the two catalogue columns an administrator then
sets (``llm_models.supports_deferred_tools``, ``llm_models.max_tools``):

1. **The whole catalogue, eagerly**: one question with every ReAct tool bound the way
   the loop binds them. A refusal is filed by what came back — an HTTP error, a lost
   connection, or an ``incomplete`` answer with NO token (measured 2026-12-07: some
   models refuse the volume that way, and LangChain raises nothing). A refused model is
   asked with one tool (does it take tools at all?), then with
   ``DEFERRED_TOOLS_PROBE_CEILING`` tools: the ceiling to declare when that passes. A
   request the provider DECLINES says nothing of the volume, and settles nothing.
2. **Deferred loading**, for a provider LIA has a mechanism for: every tool deferred, its
   groups announced and the loop's own system prompt sent, by the loop's own functions,
   and questions whose tool is known — the model must FIND and call it. Asked another
   way it answers about another request: without the groups the search finds less
   (ADR-404), without the time zone a model reads it before it sets a reminder
   (2026-12-22). A question missed is named, with what was called instead; one the
   provider declined, with its reason.
   ``--deferred-only`` asks this half alone: the whole catalogue is the dear one.

Before any call the run is sized from the catalogue's schema tokens and the tariffs; a
run whose estimate passes ``--budget-eur`` asks nothing.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from dataclasses import dataclass, field
from typing import Any, Final, cast
from unittest.mock import AsyncMock, MagicMock, patch

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage
from langchain_core.tools import BaseTool

from scripts.llm_families import Family, UsageCapture, family_llm, named_families, prepare_bench
from src.core.constants import DEFERRED_TOOLS_PROBE_CEILING, EXECUTION_MODE_REACT
from src.core.context import request_tool_manifests_ctx
from src.core.llm_agent_config import LLMAgentConfig
from src.core.llm_config_helper import may_write_its_reasoning
from src.infrastructure.cache.pricing_cache import get_cached_cost_usd_eur
from src.infrastructure.llm.output_refusal import provider_refusal
from src.infrastructure.llm.tool_deferral import deferral_mechanism

QUESTION: Final = "What is the weather in Lyon right now? If a tool fits, call it."
#: Requests whose tools are known: the deferred search must find one. Reading what is
#: already set before adding a reminder found the group just as well. A real turn missed
#: the last one (2026-12-25): its tool's group said the memories, never what was said.
DEFERRED_CASES: Final = (
    ("What is the weather in Lyon right now?", frozenset({"get_current_weather_tool"})),
    (
        "Remind me tomorrow at 9:00 to take an umbrella.",
        frozenset({"create_reminder_tool", "list_reminders_tool"}),
    ),
    (
        "What did I tell you, in another discussion, about my sister's cruise?",
        frozenset({"search_conversations_tool"}),
    ),
)
CALL_TIMEOUT_SECONDS: Final = 150
OUTPUT_TOKENS: Final = 512
#: One deferred question: the loop's prompt, the groups and the tools its search loads.
DEFERRED_INPUT_TOKENS: Final = 25_000


@dataclass
class Outcome:
    """What one request met."""

    accepted: bool
    detail: str
    called: list[str] = field(default_factory=list)
    cost_eur: float = 0.0
    stop: str = ""
    #: Why the provider declined the request, when it did.
    declined: str | None = None


@dataclass
class Verdict:
    """What one model takes."""

    family: str
    whole_catalogue: str = "not_asked"
    suggested_max_tools: int | None = None
    deferred: str = "not_asked"
    spent_eur: float = 0.0
    notes: list[str] = field(default_factory=list)


async def _catalogue() -> tuple[list[BaseTool], list[Any]]:
    """Every ReAct tool wrapped as the loop wraps it, and the manifests they come from."""
    from src.domains.agents.registry.agent_registry import get_global_registry
    from src.domains.agents.registry.catalogue import manifests_for_mode
    from src.domains.agents.tools.react_tool_wrapper import ReactToolWrapper
    from src.domains.agents.tools.tool_resolution import resolve_tool_instance
    from src.infrastructure.database.registry import import_all_models
    from src.infrastructure.startup import agents as boot_step

    import_all_models()
    with patch("src.domains.agents.context.get_tool_context_store", AsyncMock(return_value=None)):
        await boot_step.init_agent_registry(None, MagicMock())
    manifests = manifests_for_mode(
        get_global_registry().list_tool_manifests(), EXECUTION_MODE_REACT
    )
    tools: list[BaseTool] = []
    for manifest in manifests:
        instance = resolve_tool_instance(manifest.name)
        if instance is not None:
            tools.append(
                ReactToolWrapper(original_tool=instance, hitl_required=False, manifest=manifest)
            )
    return tools, manifests


async def _ask(
    bound: Any, question: str, model: str, system: SystemMessage | None = None
) -> Outcome:
    """One streamed request, filed by what came back."""
    usage = UsageCapture()
    messages: list[BaseMessage] = [HumanMessage(content=question)]
    if system is not None:
        messages.insert(0, system)

    async def collect() -> list[Any]:
        stream = bound.astream(messages, config={"callbacks": [usage]})
        return [chunk async for chunk in stream]

    try:
        chunks = await asyncio.wait_for(collect(), timeout=CALL_TIMEOUT_SECONDS)
    except TimeoutError:
        return Outcome(False, "timeout")
    except Exception as exc:  # noqa: BLE001 - a measurement files every outcome by its type
        status = getattr(exc, "status_code", None) or ""
        return Outcome(False, f"{type(exc).__name__} {status}".strip())
    message = chunks[0]
    for chunk in chunks[1:]:
        message = message + chunk
    priced = usage.priced(model)
    declined = provider_refusal(message)
    if declined is not None:
        return Outcome(False, f"declined: {declined}", [], priced.cost_eur, declined=declined)
    called = [str(call.get("name")) for call in (getattr(message, "tool_calls", None) or [])]
    if priced.tokens_in == 0 and priced.tokens_out == 0 and not called:
        return Outcome(False, "incomplete, no token", cost_eur=priced.cost_eur)
    metadata = getattr(message, "response_metadata", None) or {}
    stop = str(metadata.get("stop_reason") or metadata.get("finish_reason") or "")
    return Outcome(True, "answered", called, priced.cost_eur, stop)


async def _ask_whole_catalogue(
    verdict: Verdict, llm: BaseChatModel, tools: list[BaseTool], model: str
) -> None:
    """Every tool bound at once, then the ceiling to declare when that is refused."""
    whole = await _ask(llm.bind_tools(tools), QUESTION, model)
    verdict.spent_eur += whole.cost_eur
    if whole.declined is not None:
        verdict.whole_catalogue = f"not settled: declined ({whole.declined})"
    elif whole.accepted:
        verdict.whole_catalogue = f"accepted ({len(tools)} tools)"
    else:
        verdict.whole_catalogue = f"refused: {whole.detail}"
        one = await _ask(llm.bind_tools(tools[:1]), QUESTION, model)
        verdict.spent_eur += one.cost_eur
        if not one.accepted:
            verdict.notes.append(f"one tool refused too: {one.detail} (the model is unreachable)")
        else:
            part = await _ask(llm.bind_tools(tools[:DEFERRED_TOOLS_PROBE_CEILING]), QUESTION, model)
            verdict.spent_eur += part.cost_eur
            if part.accepted:
                verdict.suggested_max_tools = DEFERRED_TOOLS_PROBE_CEILING
            else:
                verdict.notes.append(f"{DEFERRED_TOOLS_PROBE_CEILING} tools refused: {part.detail}")


def _as_the_loop_defers(
    llm: BaseChatModel, config: LLMAgentConfig, tools: list[BaseTool], manifests: list[Any]
) -> tuple[Any, SystemMessage]:
    """Every tool deferred and its groups announced, under the loop's own system prompt.

    The loop reads the provider on its slot; a bench asks another family, so it stands in
    for that one read, and the prompt is the one that family is sent. The sandbox is not
    promised: no question computes anything.
    """
    from src.domains.agents.models import MessagesState
    from src.domains.agents.nodes import react_tool_binding
    from src.domains.agents.nodes.react_prompt import build_system_prompt

    token = request_tool_manifests_ctx.set(manifests)
    try:
        # The questions are in English; the builder reads the default of every other field.
        prompt = build_system_prompt(
            cast(MessagesState, {"user_language": "en"}),
            tool_names=[tool.name for tool in tools],
            written_reasoning=may_write_its_reasoning(config),
        )
        with patch.object(react_tool_binding, "react_slot_provider", return_value=config.provider):
            bound = react_tool_binding.bind_turn_tools(llm, tools, deferred=True)
            prompt = react_tool_binding.with_tool_groups(prompt, tools, deferred=True)
    finally:
        request_tool_manifests_ctx.reset(token)
    return bound, SystemMessage(content=prompt)


async def _measure(
    family: Family, tools: list[BaseTool], manifests: list[Any], *, deferred_only: bool = False
) -> Verdict:
    provider, model, _level = family
    verdict = Verdict(family=f"{provider}:{model}")
    _name, llm, config = family_llm("react_agent", family)
    if not deferred_only:
        await _ask_whole_catalogue(verdict, llm, tools, model)
    if deferral_mechanism(provider) is None:
        verdict.deferred = "no mechanism for this provider"
        return verdict
    bound, system = _as_the_loop_defers(llm, config, tools, manifests)
    found = 0
    for question, expected in DEFERRED_CASES:
        outcome = await _ask(bound, question, model, system)
        verdict.spent_eur += outcome.cost_eur
        if outcome.declined is not None:
            verdict.notes.append(f"deferred request declined: {outcome.declined}")
        elif not outcome.accepted:
            verdict.notes.append(f"deferred request refused: {outcome.detail}")
        elif expected.isdisjoint(outcome.called):
            called = ", ".join(outcome.called) or "no tool"
            verdict.notes.append(
                f"{' or '.join(sorted(expected))} not called: {called} instead ({outcome.stop})"
            )
        else:
            found += 1
    verdict.deferred = f"{found}/{len(DEFERRED_CASES)} found and called"
    return verdict


def _estimate_eur(model: str, schema_tokens: int, *, deferred_only: bool = False) -> float:
    """Up to three eager requests and the deferred ones, priced at the input tariff."""
    eager = 0 if deferred_only else 3
    questions = len(DEFERRED_CASES)
    _usd, eur = get_cached_cost_usd_eur(
        model,
        eager * schema_tokens + questions * DEFERRED_INPUT_TOKENS,
        (eager + questions + 1) * OUTPUT_TOKENS,
    )
    return eur


async def run(
    families: list[Family], budget_eur: float, dry_run: bool, deferred_only: bool = False
) -> list[Verdict]:
    """Size the run, then measure each family within the budget."""
    from src.domains.agents.services.react_tool_selector import bound_tool_tokens

    await prepare_bench()
    tools, manifests = await _catalogue()
    schema_tokens = bound_tool_tokens(tools)
    estimate = sum(
        _estimate_eur(model, schema_tokens, deferred_only=deferred_only)
        for _p, model, _l in families
    )
    print(
        f"catalogue: {len(tools)} tools, {schema_tokens} schema tokens; estimate {estimate:.4f} EUR"
    )
    if dry_run:
        return []
    if estimate > budget_eur:
        raise SystemExit(f"the estimate {estimate:.4f} EUR passes the budget {budget_eur} EUR")
    verdicts: list[Verdict] = []
    spent = 0.0
    for family in families:
        if spent >= budget_eur:
            verdicts.append(Verdict(family=f"{family[0]}:{family[1]}", notes=["not asked: budget"]))
            continue
        verdict = await _measure(family, tools, manifests, deferred_only=deferred_only)
        spent += verdict.spent_eur
        verdicts.append(verdict)
        print(
            f"{verdict.family}: whole catalogue {verdict.whole_catalogue}; "
            f"max_tools {verdict.suggested_max_tools}; deferred {verdict.deferred}; "
            f"{verdict.spent_eur:.4f} EUR {'; '.join(verdict.notes)}",
            flush=True,
        )
    print(f"spent {spent:.4f} EUR")
    return verdicts


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--models", required=True, help="provider:model[@level],...")
    parser.add_argument("--budget-eur", type=float, required=True)
    parser.add_argument("--dry-run", action="store_true", help="Size the run, ask nothing")
    parser.add_argument("--deferred-only", action="store_true", help="Ask the deferred half alone")
    args = parser.parse_args()
    asyncio.run(run(named_families(args.models), args.budget_eur, args.dry_run, args.deferred_only))
    sys.exit(0)


if __name__ == "__main__":
    main()
