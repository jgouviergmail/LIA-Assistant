"""A ReAct turn is judged on its result: a declared gap buys a recovery pass (ADR-310).

The loop ends when the model calls no tool. Until ADR-310 that was the whole
rule, so a fact the model could not get — a tool that served another day, an
error, an empty result — ended the turn as a stated gap the moment the model
chose to stop, however many sources it still had. Measured on 2026-09-23: a
forecast came back for the wrong day, the loop saw it, and answered « I could
not get it » after 4 iterations of the 70 its budget allowed, with a web search
it never tried.

The protocol, in one module:

- the model closes its final message with an ``<unresolved>`` block, one line
  per fact the answer needs but could not obtain (:func:`declared_unresolved`);
- ONE predicate says whether the turn may take a pass (:func:`should_recover`):
  a declared gap, a pass left under ``REACT_RECOVERY_PASSES_MAX``, and no stop
  condition — it CALLS ``react_exit_reason``, the one stop predicate, never a copy;
- :func:`react_recovery_node` calls no model: it removes the draft from the thread
  AT the pass — so every exit of the loop leaves it clean, the draft hand-off to
  the HITL dispatch included — and records the pass;
- every later model call of the turn is shown, right after the draft's place,
  the draft again and a directive naming the gaps (:func:`with_recovery_directives`).
  Both are composed per call and never written to ``messages``: no later turn
  reads the directive as something the person said, and the roles keep
  alternating on every provider;
- the finalize node merges what the passes achieved, counted once, into its
  result (:func:`recovery_report`, over :func:`recovery_outcome`).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

import structlog
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    RemoveMessage,
)
from langchain_core.runnables import RunnableConfig

from src.domains.agents.nodes.react_final_message import UNRESOLVED_BLOCK, without_scratchpad
from src.domains.agents.nodes.react_observed_gaps import observed_gaps, observed_recovery_outcome
from src.domains.agents.nodes.react_shown import Shown, recovery_order, with_shown
from src.domains.agents.prompts.prompt_loader import load_prompt
from src.domains.agents.utils.react_budget import react_exit_reason
from src.infrastructure.llm.message_text import coerce_content_to_text
from src.infrastructure.observability.decorators import track_metrics
from src.infrastructure.observability.metrics_agents import agent_node_duration_seconds
from src.infrastructure.observability.metrics_react import react_recovery_turns_total
from src.infrastructure.observability.tracing import trace_node

if TYPE_CHECKING:
    from src.domains.agents.models import MessagesState

logger = structlog.get_logger(__name__)

__all__ = [
    "EMPTY_DECLARATIONS",
    "declared_unresolved",
    "react_recovery_node",
    "recovery_outcome",
    "recovery_report",
    "should_recover",
    "with_recovery_directives",
]

_BULLET = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s*")
#: Stripped before the lookup, so the « ... » the prompt shows declares nothing
#: and a Chinese « 无。 » reads as the « 无 » it is.
_TRAILING = ".!…。．"

#: Lines that declare nothing. The prompt says to OMIT the block when nothing is
#: missing; a model that writes it anyway writes one of these, in the person's
#: language (the loop's final message is written in it). Six languages,
#: lower-cased, trailing punctuation stripped before the lookup.
EMPTY_DECLARATIONS: frozenset[str] = frozenset(
    {
        "",
        "-",
        "–",
        "—",
        "none",
        "n/a",
        "nothing",
        "aucun",
        "aucune",
        "rien",
        "keine",
        "keiner",
        "keines",
        "keins",
        "nichts",
        "nada",
        "ninguno",
        "ninguna",
        "nessuno",
        "nessuna",
        "niente",
        "无",
        "没有",
    }
)

#: Where the first sentence of a line ends, and its first clause: what follows explains it.
_SENTENCE_END = re.compile(r"[.!…](?=\s|$)|[。．！]")
_CLAUSE_END = re.compile(r"[.!?…:;,(。．！？：；，（]|\s[-–—]\s")

#: What makes a line a gap again, wherever it says it: « nothing missing, EXCEPT April ».
_EXCEPTION = re.compile(
    r"\b(?:except|but|only|however|besides|apart from"
    r"|sauf|hormis|excepté|hors|mais|seule?s?|toutefois|cependant|à part"
    r"|außer|ausgenommen|nur|aber|jedoch"
    r"|salvo|excepto|menos|pero|s[oó]lo"
    r"|tranne|eccetto|ma|però)\b|[除但只仅]",
    re.IGNORECASE,
)


def _nothing_is_missing(
    *, no: str, missing: str, inverted: str, introduces: str, complement: str
) -> re.Pattern[str]:
    """How a language says it: « no », at most three plain words, « missing », a complement.

    A word that introduces another thing (« no access TO THE missing statement ») or says
    what was done (« no missing statement WAS FOUND ») leaves the line a gap.

    Args:
        no: What the sentence opens on.
        missing: « Missing » and its synonyms, with the noun they may stand before.
        inverted: The sentences that say « missing » first.
        introduces: The words refused between ``no`` and ``missing``.
        complement: What a complement opens on.

    Returns:
        The pattern a whole clause is held to.
    """
    plain = rf"(?!(?:{introduces})\b)[\w'’-]+\s+"
    said = rf"(?:{no})\s+(?:{plain}){{0,3}}?(?:{missing})|{inverted}"
    return re.compile(rf"(?:{said})(?:\s+(?:{complement})\b.*)?", re.IGNORECASE)


#: « Nothing is missing », said as a sentence where the protocol asks for no block at all.
#: Measured on 33 blocks of real turns (2026-12-24): 12 were one of these, read as a gap
#: worth a pass that had nothing to find. A line that does not fit stays a gap: a pass for
#: nothing costs less than a gap nobody looked for again.
_NOTHING_IS_MISSING: Mapping[str, re.Pattern[str]] = {
    "en": _nothing_is_missing(
        no=r"(?:there\s+(?:is|are)\s+)?(?:no|nothing)",
        missing=r"(?:missing|unresolved|outstanding)(?:\s+\w+)?(?:\s+remains?)?",
        inverted=r"there\s+is\s+nothing\s+missing",
        introduces="the|a|an|this|that|to|of|for|from|in|on|at|by|with|because|since|as|due",
        complement="for|from|in|on|about|among",
    ),
    "fr": _nothing_is_missing(
        no="aucune?|rien",
        missing=r"manquante?s?|manque|(?:non\s+|ir)résolue?s?|en\s+suspens",
        inverted=r"il\s+ne\s+manque\s+(?:rien|aucune?\s+\w+)",
        introduces="le|la|les|l|ce|cet|cette|un|une|du|des|de|d|au|aux|à|pour|dans|sur|par"
        "|avec|car|parce|puisque|faute",
        complement="pour|dans|sur|parmi|concernant|à|au|aux|de|du|des",
    ),
    "de": _nothing_is_missing(
        no=r"kein\w{0,2}|nichts",
        missing=r"fehlt|fehlen"
        r"|(?:fehlend|offen|ungelöst|ungeklärt|ausstehend)\w{0,2}(?:\s+\w+)?",
        inverted=r"es\s+fehlt\s+nichts|es\s+fehl(?:t|en)\s+kein\w{0,2}\s+\w+",
        introduces="der|die|das|den|dem|des|ein|eine|einen|auf|für|von|vom|zu|zum|zur|in|im"
        "|aus|bei|mit|weil|da|denn|wegen",
        complement="für|in|im|zu|zum|zur|bei|aus|von|unter",
    ),
    "es": _nothing_is_missing(
        no=r"ning[uú]n[oa]?|nada|no\s+(?:hay|quedan?)",
        missing=r"faltan?|faltantes?|pendientes?|sin\s+resolver|no\s+resuelt[oa]s?",
        inverted=r"no\s+falta\s+(?:nada|ning[uú]n[oa]?\s+\w+)",
        introduces="el|la|los|las|un|una|este|esta|del|al|de|a|para|por|en|con|porque|ya",
        complement="para|en|de|del|entre|sobre",
    ),
    "it": _nothing_is_missing(
        no=r"nessun(?:[oa]|['’]\w+)?|niente|nulla|non\s+(?:ci\s+sono|c['’]è)",
        missing=r"manca|mancano|mancant[ei]|irrisolt[oaie]|non\s+risolt[oaie]|in\s+sospeso",
        inverted=r"non\s+manca\s+(?:nulla|niente|nessun[oa]?\s+\w+)",
        introduces=r"il|lo|la|i|gli|le|l|un|una|di|d|del\w*|a|al\w*|per|in|nel\w*|su|con"
        "|perché|poiché",
        complement=r"per|in|nel\w*|di|del\w*|tra|fra|su\w*",
    ),
    "zh-CN": re.compile(
        "(?:没有|并?无)(?:任何)?(?:缺失|缺少|遗漏|未解决|未获得)的?"
        "(?:信息|事实|内容|数据|资料|项目|事项|问题|部分)?"
    ),
}


def _declares_nothing(fact: str) -> bool:
    """Whether a line says that nothing is missing instead of naming what is."""
    if fact.rstrip(_TRAILING).lower() in EMPTY_DECLARATIONS:
        return True
    if _EXCEPTION.search(fact):
        return False
    sentence = _SENTENCE_END.split(fact, maxsplit=1)[0].strip().lower()
    if sentence and sentence in EMPTY_DECLARATIONS:
        return True
    clause = _CLAUSE_END.split(fact, maxsplit=1)[0].strip()
    return any(form.fullmatch(clause) for form in _NOTHING_IS_MISSING.values())


def declared_unresolved(message: BaseMessage | None) -> tuple[str, ...]:
    """The facts a message declares unresolved, in order, without duplicates.

    Every ``<unresolved>`` block counts, wherever the model put it (inside its
    ``<thought>`` too): the declaration matters, not its place.

    Args:
        message: The message to read, or None.

    Returns:
        One entry per declared fact; empty when the message declares none.
    """
    if message is None:
        return ()
    facts: list[str] = []
    for block in UNRESOLVED_BLOCK.findall(coerce_content_to_text(message.content)):
        for raw in block.splitlines():
            fact = _BULLET.sub("", raw).strip()
            if _declares_nothing(fact) or fact in facts:
                continue
            facts.append(fact)
    return tuple(facts)


def should_recover(state: MessagesState) -> bool:
    """Whether the turn takes a recovery pass instead of finalizing.

    Guard clauses, cheapest first: the routing tests patch the settings with a
    mock, which no clean answer ever reaches.

    Args:
        state: Current graph state.

    Returns:
        True when the last message is a final answer that declares a gap, a pass
        is left, and no budget stops the loop.
    """
    messages = state.get("messages") or []
    if len(messages) < 2:
        return False
    draft, previous = messages[-1], messages[-2]
    if not isinstance(draft, AIMessage) or draft.tool_calls:
        return False
    if not draft.id or not previous.id:
        return False
    if not (declared_unresolved(draft) or observed_gaps(state)):
        return False
    # Late import: the routing tests patch ``src.core.config.settings``.
    from src.core.config import settings as _settings

    passes = state.get("react_recovery_passes") or []
    if len(passes) >= int(_settings.react_recovery_passes_max):
        return False
    return react_exit_reason(state) is None


@trace_node("react_recovery")
@track_metrics(node_name="react_recovery", duration_metric=agent_node_duration_seconds)
async def react_recovery_node(state: MessagesState, config: RunnableConfig) -> dict[str, Any]:
    """Take a recovery pass: the draft leaves the thread, the pass is recorded.

    Args:
        state: Current graph state; its last message is the draft that declared gaps.
        config: RunnableConfig (unused: this node calls no model).

    Returns:
        The draft's removal and the turn's passes with this one appended.
    """
    messages = state["messages"]
    draft, previous = messages[-1], messages[-2]
    declared = declared_unresolved(draft)
    observed = observed_gaps(state)
    unresolved = list(dict.fromkeys((*declared, *observed)))
    record: dict[str, Any] = {
        "anchor_id": previous.id,
        # Shown to every later call of the turn as an assistant message: without the
        # reasoning it carried (ADR-310 amendment 2026-11-24); its declarations stay.
        "draft": without_scratchpad(coerce_content_to_text(draft.content)),
        "unresolved": unresolved,
    }
    passes = [*(state.get("react_recovery_passes") or []), record]
    # Declared by the model and observed by the code are counted APART: one
    # count let a pass the code forced read like one the model asked for.
    logger.info(
        "react_recovery_pass_started",
        pass_number=len(passes),
        unresolved_count=len(unresolved),
        declared_count=len(declared),
        observed_count=len(observed),
        iteration=state.get("react_iteration", 0),
    )
    return {"messages": [RemoveMessage(id=str(draft.id))], "react_recovery_passes": passes}


def recovery_shown(passes: Sequence[Mapping[str, Any]]) -> list[Shown]:
    """What each pass shows a call: its draft as an assistant message, then the directive.

    Each sits after its anchor (the draft's predecessor). Passes sharing an anchor (a
    pass whose reply called no tool leaves the next draft the same predecessor) come in
    the order they were taken, and a note the person added comes where it was read
    (``react_shown``, ADR-385).

    Args:
        passes: The turn's recovery records.

    Returns:
        One item per pass.
    """
    return [
        Shown(
            anchor_id=str(record["anchor_id"]),
            order=recovery_order(index),
            messages=(
                AIMessage(content=record["draft"]),
                HumanMessage(content=_directive_text(record["unresolved"])),
            ),
        )
        for index, record in enumerate(passes)
    ]


def with_recovery_directives(
    messages: Sequence[BaseMessage], passes: Sequence[Mapping[str, Any]]
) -> list[BaseMessage]:
    """The messages of one call, with each pass's draft and directive shown in place.

    Args:
        messages: The composed messages of the call.
        passes: The turn's recovery records.

    Returns:
        A new list; the given one is never modified.
    """
    return with_shown(messages, recovery_shown(passes))


def _directive_text(unresolved: Sequence[str]) -> str:
    """The versioned directive, naming the facts — declared by the model or observed."""
    return load_prompt("react_recovery_directive").format(
        unresolved="\n".join(f"- {fact}" for fact in unresolved),
    )


def _has_answer(message: BaseMessage | None) -> bool:
    """Whether the loop's last message carries an answer at all — its reasoning is none."""
    return isinstance(message, AIMessage) and bool(
        without_scratchpad(coerce_content_to_text(message.content)).strip()
    )


def recovery_outcome(
    passes: Sequence[Mapping[str, Any]], final: BaseMessage | None, *, cut: bool
) -> str | None:
    """What the passes achieved, for the metric and the debug panel.

    Args:
        passes: The turn's recovery records.
        final: The loop's last message.
        cut: Whether the loop stopped short (``react_budget.loop_cut_reason``).

    Returns:
        ``resolved``, ``partial``, ``still_unresolved`` or ``cut``; None when the
        turn took no pass. A pass that brought back no answer resolved nothing:
        the draft's gaps stand.
    """
    if not passes:
        return None
    if cut:
        return "cut"
    if not _has_answer(final):
        return "still_unresolved"
    remaining = len(declared_unresolved(final))
    if remaining == 0:
        return "resolved"
    return "partial" if remaining < len(passes[0]["unresolved"]) else "still_unresolved"


def recovery_report(
    state: MessagesState, final: BaseMessage | None, *, cut: bool
) -> dict[str, Any]:
    """What the finalize node merges into ``react_agent_result``, counted once.

    A mapping to merge, never None, so the finalize node takes no branch of its
    own for it (its complexity is frozen by the ratchet). The draft left the
    thread AT the pass, so a pass that ends with no usable answer — an empty
    reply, or a budget that stopped it with calls pending — hands back the last
    draft as the final message: a complete answer the turn already had is never
    traded for nothing.

    Args:
        state: Current graph state.
        final: The loop's last message.
        cut: Whether the loop stopped short (``react_budget.loop_cut_reason``).

    Returns:
        ``{"recovery": {"passes": n, "outcome": ...}}`` when the turn took a pass,
        with ``final_message`` when the last draft stands for the answer; else an
        empty mapping.
    """
    passes = state.get("react_recovery_passes") or []
    outcome = observed_recovery_outcome(state, recovery_outcome(passes, final, cut=cut))
    if outcome is None:
        return {}
    restored = cut or not _has_answer(final)
    react_recovery_turns_total.labels(outcome=outcome).inc()
    logger.info(
        "react_recovery_settled", passes=len(passes), outcome=outcome, draft_restored=restored
    )
    report: dict[str, Any] = {"recovery": {"passes": len(passes), "outcome": outcome}}
    if restored:
        report["final_message"] = passes[-1]["draft"]
    return report
