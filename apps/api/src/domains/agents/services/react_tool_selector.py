"""Tool selection and wrapping for ReAct execution mode (ADR-293).

The loop binds the AVAILABLE tools (filtered by active connectors) by
RELEVANCE, from the global order the router computed with the query embedding
it already paid for: the detected domains' tools, then every other family's
``CATALOGUE_DOMAIN_COVERAGE_TOP_N`` best-ranked tools — plus the delegation
door of an expanded iterative MCP server — then the first ``react_tool_semantic_top_k``
of the order; the rest is dropped by relevance and the eager ceiling
(``react_agent_max_tools``, lowered to the model's own — ADR-404) stays the
safety net, trimming by the same tiers. Without a ranking, or with
K = 0, every available tool is bound in registration order and only the cap
trims it. A blind positional truncation here used to drop the SAME families
on every turn whatever the question, the user's own MCP tools among them.

A BINDING UNIT is bound whole or not at all (2026-09-20). Tools declaring the
same ``binding_unit`` on their manifest are one affordance — a skill is
activated, its script run, its resources read — and each alone is a dead end:
measured on dev, the ranking placed ``activate_skill_tool`` and dropped
``run_skill_script``, so the loop activated the skill, could not run its
script and answered in prose (the production motif on both skills). A unit
ranks as its best member, takes ONE coverage seat, rides the semantic tail
whole, and the cap drops it whole rather than cutting inside it.

A BINDING UNIT BINDS THROUGH ITS DOMAIN (2026-10-12). The coverage ``N`` and
the tail ``K`` count TOOLS, not seats: measured on production, the settings
catalogue's forty units (180 tools in one family) each took one seat and one
rank whatever their size, so a question about the agenda bound 71 settings
tools through twelve units — 45 % of its 156 tools, about 26K tokens on every
model call — while the loop called one settings tool in 125 turns; on dev the
family's best section (18 tools) rode the coverage seat on every turn and its
other sections rode the tail. A unit never rides the tail. A family holding at
most ONE unit keeps the rule of 2026-09-20: its unit is ONE seat among the
``N``, whatever its size — one affordance, one door: the skills, the case that
amendment measured. A family of SEVERAL units is a catalogue of sections,
reachable through its domain: its coverage seats count TOOLS, so a section only
rides one when it fits the count; when the router names the family, its loose
tools are all bound and its units by rank under ``K`` tools, the first whole;
when it does not, no section wider than the count is bound. Every walk stops at
the first seat that does not fit, never binding a lower-ranked seat in place of
a higher-ranked one.

Filtering chain (same as pipeline):
1. Global registry tools
2. Minus admin-disabled MCP servers (per user)
3. Plus user-enabled MCP tools
4. Only tools whose manifest is in the per-request available set
   (respects active connectors)

Also builds a hitl_map (tool_name → bool) for the execute_tools node to know
which tools require HITL approval via interrupt() — the effect gate's own rule,
``requires_confirmation`` (spec 2026-10-29 D8), so the loop asks first every
call the gate would otherwise refuse into a draft that ends the loop.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING, Any, NamedTuple, Protocol

import structlog

from src.core.config import settings
from src.core.constants import (
    CATALOGUE_DOMAIN_COVERAGE_TOP_N,
    EXECUTION_MODE_REACT,
)
from src.core.context import get_request_tool_manifests, user_mcp_tools_ctx
from src.core.tool_capacity import (
    eager_tool_ceiling,
    every_tool_token_budget,
    slot_tool_capacity,
)
from src.domains.agents.registry.catalogue import manifests_for_mode
from src.domains.agents.registry.confirmation_rule import requires_confirmation
from src.domains.agents.registry.reactive_manifests import reactive_manifests_of
from src.domains.agents.tools.react_tool_wrapper import ReactToolWrapper
from src.domains.agents.tools.tool_resolution import resolve_tool_instance
from src.infrastructure.mcp.catalogue_fingerprint import canonical_fingerprint
from src.infrastructure.mcp.confirmation import react_drives_tools_directly
from src.infrastructure.mcp.iterative_identity import iterative_user_instances
from src.infrastructure.observability.metrics_react import (
    react_cross_turn_cache_fallback_total,
    react_tool_binding_total,
    react_tool_selector_capped_total,
    react_tools_bound,
    react_tools_resolved,
)

if TYPE_CHECKING:
    from langchain_core.tools import BaseTool

    from src.domains.agents.registry.catalogue import ToolManifest

logger = structlog.get_logger(__name__)


class DetectedDomains(Protocol):
    """What the selector reads of a turn's intelligence: the detected domains."""

    @property
    def domains(self) -> Sequence[str]: ...


class _Resolved(NamedTuple):
    """One tool a manifest binds: its name, instance, HITL flag, and whether it is
    the delegation door (task tool) of an expanded iterative MCP server.
    """

    name: str
    instance: BaseTool
    hitl: bool
    door: bool = False


class _Row(NamedTuple):
    """A resolved tool with what the composition reads about it."""

    tool: ReactToolWrapper
    priority: bool
    name: str
    family: str
    door: bool
    unit: str | None = None


#: Token cost by the canonical serialized declaration, bounded per process.
#: Changed schemas cannot reuse a count that also governs the window fallback.
_schema_tokens_by_name: dict[str, int] = {}


def bound_tool_tokens(tools: Sequence[BaseTool]) -> int:
    """Tokens the bound schemas add to EVERY model call of the turn.

    Measured 2026-09-17: 331 tokens per native schema on average, 26 155 for
    the 80 the cap kept — 95 % of the first call's prompt. The number the
    ``react_delivered_context_tokens`` histogram never saw, since it counts
    messages.

    Args:
        tools: The tools bound to the loop.

    Returns:
        The token count of their OpenAI-format schemas, 0 when it cannot be measured.
    """
    total = 0
    for tool in tools:
        try:
            from langchain_core.utils.function_calling import convert_to_openai_tool

            from src.domains.agents.utils.token_utils import count_tokens

            schema = convert_to_openai_tool(tool)
            fingerprint = canonical_fingerprint(schema)
            cached = _schema_tokens_by_name.get(fingerprint)
            if cached is None:
                cached = count_tokens(json.dumps(schema, ensure_ascii=False))
                if len(_schema_tokens_by_name) >= 2048:
                    _schema_tokens_by_name.clear()
                _schema_tokens_by_name[fingerprint] = cached
        except Exception as exc:  # noqa: BLE001 — accounting must not break the turn
            logger.debug("react_tool_schema_tokens_unmeasured", tool=tool.name, error=str(exc))
            cached = 0
        total += cached
    return total


def react_catalogue_size(manifests: Sequence[Any]) -> tuple[int, int]:
    """How many tools the ReAct loop could be offered on this instance, and their tokens.

    Every ReAct-mode manifest the registry holds, resolved to its tool and wrapped
    as the loop wraps it (its published schema): the instance's ceiling, which a
    per-account catalogue can only stay under (ADR-404).

    Args:
        manifests: The global registry's manifests.

    Returns:
        ``(tools, schema_tokens)``.
    """
    tools = wrap_react_tools(manifests)
    return len(tools), bound_tool_tokens(tools)


def wrap_react_tools(manifests: Sequence[Any]) -> list[ReactToolWrapper]:
    """Every ReAct-mode manifest resolved to its tool, wrapped as the loop wraps it.

    A loop that offers a whole catalogue of native tools (the instance's measure, a
    proactive work) binds exactly these: a manifest whose tool is not registered is
    left out, a pipeline-only tool never reaches a loop.

    Args:
        manifests: The manifests on offer, in their order.

    Returns:
        The wrapped tools, in the same order.
    """
    tools: list[ReactToolWrapper] = []
    for manifest in manifests_for_mode(manifests, EXECUTION_MODE_REACT):
        instance = resolve_tool_instance(manifest.name)
        if instance is not None:
            tools.append(
                ReactToolWrapper(original_tool=instance, hitl_required=False, manifest=manifest)
            )
    return tools


class ReactToolSelector:
    """Select and wrap the tools the ReAct loop binds for a turn.

    Resolves every available manifest to its tool instances (registry, then
    the per-request user MCP context), composes them by relevance when the
    router ranked the turn, and applies the cap as a safety net.
    """

    def select(
        self,
        intelligence: DetectedDomains | None,
        ranking: Sequence[str] | None = None,
        *,
        every_tool: bool = False,
        deferred: bool = False,
    ) -> tuple[list[ReactToolWrapper], dict[str, bool]]:
        """Select the tools the ReAct agent binds this turn.

        Uses the same per-request manifest filtering as the pipeline (respects
        active connectors, admin-disabled MCP servers, user MCP tools), then
        maps manifest names to actual BaseTool instances from the registry.

        With a ``ranking`` (the turn's global relevance order, computed by the
        router from the query embedding it already paid for) and a positive
        ``react_tool_semantic_top_k``, the loop binds the detected domains'
        tools, the best-ranked tools of EVERY other family (so no family is
        out of reach when the router under-detected) and the first K of the
        ranking — the rest is dropped by relevance, and the cap stays the
        safety net (ADR-293). Without a ranking, or with K = 0, every
        available tool is bound in registration order; only the cap trims it,
        the detected domains' tools first, then one family coverage, then
        the rest.

        For frequent exchanges (``every_tool``, ADR-308/ADR-311) every
        available tool is bound in registration order, the same bytes on every
        turn, unless the model's ceiling, the cap or the slot's window forbids
        it — then the turn keeps the relevance selection and the fallback is
        counted. When the slot's model defers tool loading (``deferred``,
        ADR-404) every tool is DECLARED and only the ones the model searches
        enter its context: neither the counts nor the window bound it.

        Args:
            intelligence: Query intelligence. Its detected domains give their
                agents' tools priority: bound first, and first to SURVIVE the
                max_tools cap.
            ranking: Manifest names, most relevant first, for the whole turn.
            every_tool: The turn's rhythm is frequent — bind every tool. The
                setup node reads it from the turn's state; the selector never
                reads the instance setting.
            deferred: Every tool is declared deferred (ADR-404) — the setup
                node reads it from the slot's model (``deferred_tool_loading``).

        Returns:
            Tuple of (wrapped_tools, hitl_map).
            - wrapped_tools: List of ReactToolWrapper instances.
            - hitl_map: Dict mapping tool_name → hitl_required (for execute_tools HITL logic).
        """
        # The turn's catalogue (build_turn_catalogue) — the one the pipeline
        # planner reads, already without a switched-off capability's tools.
        available_manifests = manifests_for_mode(get_request_tool_manifests(), EXECUTION_MODE_REACT)

        priority_agents = self._domain_priority_agents(intelligence)
        rows, hitl_map = self._resolve_rows(available_manifests, priority_agents)

        # The cap is measured on the RESOLVED tool count, not the manifest count:
        # iterative expansion can emit more tools than there are manifests (one
        # task manifest → N individual tools), so it is evaluated (and reported)
        # on what is actually bound.
        resolved_count = len(rows)
        # ADR-256: observed on EVERY turn, not only when the cap bites. A counter
        # of cap events fires once capabilities are already lost; this
        # distribution is what shows a deployment creeping towards its ceiling.
        react_tools_resolved.observe(resolved_count)
        shape, wrapped_tools, hitl_map = self._bind(
            rows, hitl_map, ranking, priority_agents, every_tool=every_tool, deferred=deferred
        )

        react_tools_bound.observe(len(wrapped_tools))
        react_tool_binding_total.labels(shape=shape).inc()
        logger.info(
            "react_tool_selector_complete",
            available_manifests=len(available_manifests),
            resolved_count=resolved_count,
            tool_count=len(wrapped_tools),
            hitl_count=sum(1 for v in hitl_map.values() if v),
            capped=shape != "deferred" and resolved_count > eager_tool_ceiling(),
            # Requested by the turn's rhythm; applied unless a fallback kept the
            # relevance selection — the two differ on every capped frequent turn.
            every_tool_requested=every_tool,
            every_tool=shape != "relevance",
            deferred=deferred,
        )

        return wrapped_tools, hitl_map

    def _resolve_rows(
        self, manifests: Sequence[Any], priority_agents: set[str]
    ) -> tuple[list[_Row], dict[str, bool]]:
        """Every tool the turn's manifests resolve to, in registration order.

        Args:
            manifests: The turn's ReAct manifests.
            priority_agents: The detected domains' agents.

        Returns:
            The resolved rows and their HITL map (tool name → HITL required).
        """
        rows: list[_Row] = []
        hitl_map: dict[str, bool] = {}
        skipped: list[str] = []
        for manifest in manifests:
            family = str(getattr(manifest, "agent", "") or "")
            unit = getattr(manifest, "binding_unit", None) or None
            resolved = self._manifest_tools(manifest)
            if resolved is None:
                skipped.append(manifest.name)
                continue
            for item in resolved:
                wrapper = ReactToolWrapper(
                    original_tool=item.instance,
                    hitl_required=item.hitl,
                    manifest=manifest if item.name == manifest.name else None,
                )
                rows.append(
                    _Row(wrapper, family in priority_agents, item.name, family, item.door, unit)
                )
                hitl_map[item.name] = item.hitl
        if skipped:
            logger.debug(
                "react_tool_selector_skipped",
                skipped=skipped,
                reason="manifest_without_registered_tool",
            )
        return rows, hitl_map

    def _bind(
        self,
        rows: list[_Row],
        hitl_map: dict[str, bool],
        ranking: Sequence[str] | None,
        priority_agents: set[str],
        *,
        every_tool: bool,
        deferred: bool,
    ) -> tuple[str, list[ReactToolWrapper], dict[str, bool]]:
        """How the turn offers its tools — ``deferred``, ``every`` or ``relevance`` — and which.

        ADR-404: declared deferred, every tool is offered and none weighs.
        ADR-308: otherwise a frequent turn binds the same tools, in the same
        order, on every turn — or, when they cannot all be bound, keeps the
        relevance selection of a known-good turn.

        Args:
            rows: The resolved tools, in registration order.
            hitl_map: Tool name → HITL required, for every resolved tool.
            ranking: The turn's global relevance order, or None.
            priority_agents: The detected domains' agents.
            every_tool: The turn's rhythm is frequent.
            deferred: The slot's model defers tool loading (whatever the rhythm).

        Returns:
            The binding shape, the bound tools and their HITL map.
        """
        if deferred:
            return "deferred", [row.tool for row in rows], hitl_map
        if every_tool:
            whole = self._every_tool(rows)
            if whole is not None:
                return "every", whole, hitl_map
        wrapped_tools, kept = self._by_relevance(rows, hitl_map, ranking, priority_agents)
        return "relevance", wrapped_tools, kept

    def _by_relevance(
        self,
        rows: list[_Row],
        hitl_map: dict[str, bool],
        ranking: Sequence[str] | None,
        priority_agents: set[str],
    ) -> tuple[list[ReactToolWrapper], dict[str, bool]]:
        """The relevance composition of ADR-293, then the cap.

        Args:
            rows: The resolved tools, in registration order.
            hitl_map: Tool name → HITL required, for every resolved tool.
            ranking: The turn's global relevance order, or None.
            priority_agents: The detected domains' agents.

        Returns:
            The bound tools and their HITL map.
        """
        max_tools = eager_tool_ceiling()
        resolved_count = len(rows)
        top_k = settings.react_tool_semantic_top_k
        relevance_on = bool(ranking) and top_k > 0
        wrapped_tools, tiers, units, kept_names, dropped_by_relevance = self._compose(
            rows, ranking if relevance_on else None, top_k
        )
        if relevance_on:
            hitl_map = {k: v for k, v in hitl_map.items() if k in kept_names}
            logger.info(
                "react_tool_selector_relevance",
                resolved_count=resolved_count,
                bound_count=len(wrapped_tools),
                top_k=top_k,
                priority_agents=sorted(priority_agents),
                dropped_by_relevance=len(dropped_by_relevance),
                # The composition, tier by tier, so a bound set reads back from
                # the log: the units it holds whole, and how many tools they weigh.
                priority_count=tiers.count(0),
                coverage_count=tiers.count(1),
                tail_count=tiers.count(2),
                unit_count=len({unit for unit in units if unit}),
                unit_tool_count=sum(1 for unit in units if unit),
            )
            logger.debug(
                "react_tool_selector_relevance_dropped", dropped_tools=dropped_by_relevance
            )
        return self._apply_cap(
            wrapped_tools, tiers, units, hitl_map, max_tools, priority_agents, resolved_count
        )

    @staticmethod
    def _every_tool(rows: list[_Row]) -> list[ReactToolWrapper] | None:
        """Every resolved tool in registration order, or None when they cannot all be bound.

        None sends the turn back to the relevance selection (ADR-308): above the
        model's measured ceiling the request fails (ADR-404 — an error, or an
        empty answer with no error at all); above the operator's cap a cut would
        have to choose, and a cut that follows the question is exactly the
        changing prefix the flag exists to avoid; beyond the allowed share of the
        slot's window the schemas would crowd out the conversation. Each
        fallback is counted by reason.

        Args:
            rows: The resolved tools, in registration order.

        Returns:
            The tools to bind, or None.
        """
        tools = [row.tool for row in rows]
        ceiling = slot_tool_capacity().max_tools
        reason: str | None = None
        if ceiling is not None and len(tools) > ceiling:
            reason = "model"
        elif len(tools) > settings.react_agent_max_tools:
            reason = "cap"
        else:
            budget = every_tool_token_budget()
            if budget is not None and bound_tool_tokens(tools) > budget:
                reason = "window"
        if reason is None:
            return tools
        react_cross_turn_cache_fallback_total.labels(reason=reason).inc()
        logger.warning(
            "react_cross_turn_cache_fallback",
            reason=reason,
            resolved_count=len(tools),
            max_tools=settings.react_agent_max_tools,
            model_max_tools=ceiling,
        )
        return None

    def _manifest_tools(self, manifest: Any) -> list[_Resolved] | None:
        """The tools one manifest binds, or None when unresolvable.

        ReAct already IS an iterative loop, so the per-server "task tool"
        indirection (designed for the single-shot pipeline planner) only
        hides the descriptive individual tools from the LLM, which then
        falls back to generic web search. For iterative MCP servers — the
        person's and the administrator's — expose the individual tools
        directly so the model can recognise and pick them by description —
        EXCEPT MCP App servers, which keep the task tool (they need the
        dedicated MCP-app prompt + model).

        The task tool is bound AS WELL, never replaced: it is the only
        delegation affordance for identity- or multi-step asks the
        individual tools cannot express (measured 2026-09-02 on a public
        code-hosting toolset: "list MY repos" has no individual tool, so
        a model shown only per-repo tools rationally asked the user for
        their username — while the pipeline, which keeps the task tool,
        delegated to the sub-agent and answered).

        Whether a call is asked first is the gate's own rule
        (``requires_confirmation``, spec D8), read from the in-hand manifest:
        the agent_registry does not know user MCP tools, so looking it up
        there would silently disable approval gates on user MCP mutation tools.

        Args:
            manifest: The candidate tool manifest.

        Returns:
            The tools to bind, or None when no instance resolves (skipped).
        """
        tool_name = manifest.name
        manifest_hitl = requires_confirmation(manifest)
        expanded = self._expand_iterative_mcp(manifest)
        if expanded is not None:
            tools = [_Resolved(name, instance, hitl) for name, instance, hitl in expanded]
            task_instance = resolve_tool_instance(tool_name)
            if task_instance is not None:
                tools.append(_Resolved(tool_name, task_instance, manifest_hitl, door=True))
            return tools
        # Resolve across the global registry AND the per-request user MCP
        # ContextVar — same two-step lookup as the pipeline executor, so user
        # MCP tools (instances live only in the ContextVar) are not dropped.
        base_tool = resolve_tool_instance(tool_name)
        if base_tool is None:
            return None
        return [_Resolved(tool_name, base_tool, manifest_hitl)]

    @staticmethod
    def _apply_cap(
        wrapped_tools: list[ReactToolWrapper],
        tiers: list[int],
        units: list[str | None],
        hitl_map: dict[str, bool],
        max_tools: int,
        priority_agents: set[str],
        resolved_count: int,
    ) -> tuple[list[ReactToolWrapper], dict[str, bool]]:
        """The safety net: a stable sort on tiers, then the truncation.

        The detected domains' tools first, then one coverage per family, then
        the rest — so the truncation sacrifices generic tools instead of the
        very tools the query needs, and never a whole family. Order is
        untouched when the count fits the cap. A cut that falls inside a
        binding unit drops the unit whole: a partial affordance is worth less
        than the seats it holds, and the cap is a bound, never a target.

        Args:
            wrapped_tools: The bound tools, in binding order.
            tiers: A tier per tool (0 priority, 1 coverage, 2 the rest).
            units: The binding unit of each tool, None for a tool on its own.
            hitl_map: Tool name → HITL required.
            max_tools: The cap.
            priority_agents: The detected domains' agents (for the log).
            resolved_count: How many tools resolved before any selection.

        Returns:
            The tools that survive and their HITL map.
        """
        if len(wrapped_tools) <= max_tools:
            return wrapped_tools, hitl_map
        react_tool_selector_capped_total.inc()
        ordered = sorted(zip(wrapped_tools, tiers, units, strict=True), key=lambda i: i[1])
        kept = ReactToolSelector._whole_units(ordered[:max_tools], ordered[max_tools:])
        kept_tools = [w for w, _tier, _unit in kept]
        kept_names = {t.name for t in kept_tools}
        dropped = [w.name for w, _tier, _unit in ordered if w.name not in kept_names]
        logger.warning(
            "react_tool_selector_capped",
            resolved_count=resolved_count,
            max_tools=max_tools,
            priority_agents=sorted(priority_agents),
            dropped_tools=dropped,
        )
        return kept_tools, {k: v for k, v in hitl_map.items() if k in kept_names}

    @staticmethod
    def _whole_units(
        kept: list[tuple[ReactToolWrapper, int, str | None]],
        cut: list[tuple[ReactToolWrapper, int, str | None]],
    ) -> list[tuple[ReactToolWrapper, int, str | None]]:
        """``kept`` without a binding unit the cut split — the unit goes whole.

        The members of a unit are adjacent in the order (same tier, same rank,
        registered together), so popping from the end removes it whole.
        """
        cut_unit = kept[-1][2] if kept else None
        if cut_unit is None or all(unit != cut_unit for _w, _t, unit in cut):
            return kept
        while kept and kept[-1][2] == cut_unit:
            kept.pop()
        return kept

    @staticmethod
    def _compose(
        rows: list[_Row],
        ranking: Sequence[str] | None,
        top_k: int,
    ) -> tuple[list[ReactToolWrapper], list[int], list[str | None], set[str], list[str]]:
        """Order the resolved tools: priority, family coverage, semantic top-K, the rest.

        Priority tools (the detected domains' agents) come first, in
        registration order. Then every OTHER family keeps its
        ``CATALOGUE_DOMAIN_COVERAGE_TOP_N`` best-ranked tools — registration
        order when no ranking exists — so a family the router did not name
        stays reachable through its most relevant doors; an expanded iterative
        MCP server keeps its delegation door beside them, on no seat of its own and
        ranked as its best tool, because it is the one affordance for what its
        individual tools cannot express. Then, with a ranking, the first
        ``top_k`` of it; what remains
        is dropped by relevance. Without a ranking nothing is dropped and the
        registration order stands: the tiers alone decide who survives the cap.
        A binding unit ranks as its best member and lands whole through its
        family's priority or coverage, never through the tail.

        Args:
            rows: The resolved tools, in registration order.
            ranking: Manifest names, most relevant first — None when relevance is off.
            top_k: How many of the ranking to bind.

        Returns:
            ``(kept, tiers, units, kept_manifest_names, dropped_names)`` — a
            tier per kept tool (0 priority, 1 coverage, 2 the rest) so the
            cap's stable sort keeps this order whatever the binding order, and
            the binding unit of each so the cap never cuts inside one.
        """
        rank = ReactToolSelector._ranker(rows, ranking)
        priority, coverage = ReactToolSelector._tiered(
            rows, rank, unit_budget=None if ranking is None else top_k
        )
        tier_of = {id(row.tool): 0 for row in priority}
        tier_of.update({id(row.tool): 1 for row in coverage})
        if ranking is None:
            return (
                [row.tool for row in rows],
                [tier_of.get(id(row.tool), 2) for row in rows],
                [row.unit for row in rows],
                {row.name for row in rows},
                [],
            )
        tail, dropped = ReactToolSelector._semantic_tail(rows, set(tier_of), rank, top_k)
        kept = priority + coverage + tail
        tiers = [0] * len(priority) + [1] * len(coverage) + [2] * len(tail)
        units = [row.unit for row in kept]
        return [row.tool for row in kept], tiers, units, {row.name for row in kept}, dropped

    @staticmethod
    def _ranker(rows: list[_Row], ranking: Sequence[str] | None) -> Callable[[_Row], int]:
        """The rank of a row in the turn's order — unranked rows beyond every ranked one.

        A delegation door has no vector of its own: it ranks as the best tool
        behind it, so it sits beside its family in every order — the coverage
        sort and the cap's — rather than last among the unscored. A binding
        unit's members all rank as the unit's best member, for the same reason:
        one affordance, one place in every order.
        """
        rank_of = {name: index for index, name in enumerate(ranking or ())}
        beyond = len(rows) + len(rank_of)
        family_best: dict[str, int] = {}
        unit_best: dict[str, int] = {}
        for row in rows:
            if not row.door:
                own = rank_of.get(row.name, beyond)
                family_best[row.family] = min(own, family_best.get(row.family, beyond))
                if row.unit is not None:
                    unit_best[row.unit] = min(own, unit_best.get(row.unit, beyond))

        def rank(row: _Row) -> int:
            if row.door:
                return family_best.get(row.family, beyond)
            if row.unit is not None:
                return unit_best.get(row.unit, beyond)
            return rank_of.get(row.name, beyond)

        return rank

    @staticmethod
    def _tiered(
        rows: list[_Row], rank: Callable[[_Row], int], unit_budget: int | None
    ) -> tuple[list[_Row], list[_Row]]:
        """The priority rows (registration order) and the family coverage (by rank).

        Priority binds every loose tool and door of the detected domains'
        families, and their binding units by rank under ``unit_budget`` tools,
        the first whole: the question IS about the family, but a catalogue of
        sections (the settings: forty units, 180 tools) is not bound whole for
        it. ``None`` binds every unit — no ranking, the cap alone trims.

        Coverage keeps, per family outside the detected domains, its best-ranked
        seats and, beside them, its delegation door when the family is an
        expanded iterative MCP server. A family holding at most one unit keeps the
        rule of 2026-09-20: ``CATALOGUE_DOMAIN_COVERAGE_TOP_N`` SEATS, its unit
        one of them whatever its size (one affordance, one door: the skills). A
        family of several units is a catalogue of sections reachable through its
        domain: its seats count TOOLS, a section rides one only when it fits, and
        the walk stops at the first seat that does not fit (``_fitting``).
        """
        by_family: dict[str, list[_Row]] = {}
        for row in rows:
            by_family.setdefault(row.family, []).append(row)
        kept: set[int] = set()
        coverage: list[_Row] = []
        for members in by_family.values():
            if members[0].priority:
                kept.update(ReactToolSelector._priority_seats(members, rank, unit_budget))
                continue
            coverage.extend(row for row in members if row.door)
            units = {row.unit for row in members if row.unit is not None}
            seats = ReactToolSelector._seats(members, rank)
            chosen = (
                seats[:CATALOGUE_DOMAIN_COVERAGE_TOP_N]
                if len(units) <= 1
                else ReactToolSelector._fitting(
                    seats, CATALOGUE_DOMAIN_COVERAGE_TOP_N, first_whole=False
                )
            )
            for seat in chosen:
                coverage.extend(seat)
        priority = [row for row in rows if id(row.tool) in kept]
        coverage.sort(key=rank)
        return priority, coverage

    @staticmethod
    def _priority_seats(
        members: list[_Row], rank: Callable[[_Row], int], unit_budget: int | None
    ) -> set[int]:
        """``id()`` of the tools a detected family binds.

        Every loose tool and door of the family; its binding units by rank
        under ``unit_budget`` tools, the first whole; every unit when the budget
        is None.

        Args:
            members: The family's rows, in registration order.
            rank: The turn's rank of a row.
            unit_budget: Tools the family's units may hold together, or None.

        Returns:
            The identities of the bound tools.
        """
        kept = {id(row.tool) for row in members if row.unit is None}
        unit_seats = [
            seat for seat in ReactToolSelector._seats(members, rank) if seat[0].unit is not None
        ]
        chosen = (
            unit_seats
            if unit_budget is None
            else ReactToolSelector._fitting(unit_seats, unit_budget, first_whole=True)
        )
        for seat in chosen:
            kept.update(id(row.tool) for row in seat)
        return kept

    @staticmethod
    def _fitting(seats: list[list[_Row]], budget: int, *, first_whole: bool) -> list[list[_Row]]:
        """The leading seats whose tools fit ``budget`` together, in order.

        The walk STOPS at the first seat that does not fit: a seat ranked lower
        is never bound in place of one ranked higher (ADR-286's doctrine for
        the paging of a tool result, applied to the binding).

        Args:
            seats: Seats in rank order; a unit's members on one seat.
            budget: Tools the kept seats may hold together.
            first_whole: Whether the first seat passes whole even past the
                budget — a detected family owes its best section; the coverage
                of a family of several units and the semantic tail owe nothing
                past the count.

        Returns:
            The kept seats, a prefix of ``seats``.
        """
        kept: list[list[_Row]] = []
        count = 0
        for seat in seats:
            if count + len(seat) > budget and not (first_whole and not kept):
                break
            kept.append(seat)
            count += len(seat)
        return kept

    @staticmethod
    def _seats(members: list[_Row], rank: Callable[[_Row], int]) -> list[list[_Row]]:
        """The seats a family competes with, by rank: a unit's members on one seat."""
        seats: list[list[_Row]] = []
        seat_of_unit: dict[str, list[_Row]] = {}
        for row in members:
            if row.door:
                continue
            if row.unit is None:
                seats.append([row])
                continue
            seat = seat_of_unit.get(row.unit)
            if seat is None:
                seat = seat_of_unit[row.unit] = []
                seats.append(seat)
            seat.append(row)
        return sorted(seats, key=lambda seat: rank(seat[0]))

    @staticmethod
    def _semantic_tail(
        rows: list[_Row], placed: set[int], rank: Callable[[_Row], int], top_k: int
    ) -> tuple[list[_Row], list[str]]:
        """The loose tools the first ``top_k`` ranks reach among those not yet placed, under ``top_k`` TOOLS.

        A binding unit never rides the tail: it lands whole through its family's
        priority or coverage, or not at all — forty settings sections rode the
        tail on the rank of their best member (2026-10-12). The walk stops at
        the first seat that does not fit and no seat is forced: the tail is what
        the ranking adds beyond the priority and the coverage, and it owes
        nothing.

        Args:
            rows: The resolved tools, in registration order.
            placed: ``id()`` of the tools the priority and the coverage hold.
            rank: The turn's rank of a row.
            top_k: The ranks the tail may reach, and the tools it may hold.

        Returns:
            The tail rows, in rank order, and the names dropped by relevance.
        """
        unplaced = [row for row in rows if id(row.tool) not in placed]
        loose = [row for row in unplaced if row.unit is None]
        seats = [seat for seat in ReactToolSelector._seats(loose, rank) if rank(seat[0]) < top_k]
        tail = [
            row
            for seat in ReactToolSelector._fitting(seats, top_k, first_whole=False)
            for row in seat
        ]
        kept = {id(row.tool) for row in tail}
        dropped = [row.name for row in unplaced if id(row.tool) not in kept]
        return tail, dropped

    @staticmethod
    def _domain_priority_agents(intelligence: DetectedDomains | None) -> set[str]:
        """Resolve the agents owning the detected domains via DOMAIN_REGISTRY.

        Their tools get priority to survive the ``react_agent_max_tools`` cap.
        Unknown domains resolve to no agents (no priority), never an error.

        Args:
            intelligence: Query intelligence carrying the detected domains.

        Returns:
            Set of agent names (e.g. ``{"event_agent"}``); empty when there is
            no intelligence or no detected domain.
        """
        if intelligence is None or not getattr(intelligence, "domains", None):
            return set()

        from src.domains.agents.registry.domain_taxonomy import get_domain_config

        agents: set[str] = set()
        for domain in intelligence.domains:
            config = get_domain_config(domain)
            if config is not None:
                agents.update(config.agent_names)
        return agents

    @staticmethod
    def _expand_iterative_mcp(
        manifest: Any,
    ) -> list[tuple[str, BaseTool, bool]] | None:
        """Expand an iterative MCP task manifest into its individual tools (spec D8).

        An iterative server — the person's or the administrator's — offers the
        planner ONE task manifest; its individual tools stay out of the
        catalogue: the person's on the request (``user_mcp_tools_ctx``), the
        administrator's in the process store (``reactive_manifests``). In ReAct
        mode the individual tools are surfaced directly (their descriptions let
        the LLM pick them), except for MCP App servers, which keep the task tool
        for the dedicated app workflow (spec D5).

        Each individual is asked on its OWN manifest: the server setting is per
        SERVER, a destructive tool a per-TOOL fact — read from the server's
        setting alone, turning confirmation off for a mostly read-only server
        turned it off for the few tools that delete something.

        Args:
            manifest: The candidate tool manifest being processed by ``select``.

        Returns:
            A list of ``(tool_name, instance, asked_first)`` for the server's
            individual tools, or ``None`` when the manifest is not an iterative
            MCP task tool, when its server keeps its dedicated agent in ReAct
            (``react_expand``, resolved once by the manifest's builder — spec
            2026-10-30 D4), when the server is an MCP App, or when no individual
            tool resolves (all of which fall back to normal single-manifest
            resolution).
        """
        if not getattr(manifest, "delegates_execution", False):
            return None
        individuals = _iterative_individuals(manifest)
        # The ONE decision the page's synthesis reads too: return None routes back
        # to the normal single-manifest resolution (the task tool).
        if not react_drives_tools_directly(
            react_expand=getattr(manifest, "react_expand", False) is True,
            has_individuals=bool(individuals),
            is_mcp_app=any(
                getattr(instance, "app_resource_uri", None) for _, instance, _ in individuals
            ),
        ):
            return None
        # An individual without a manifest is one the gate cannot police: ask.
        return [
            (name, instance, own is None or requires_confirmation(own))
            for name, instance, own in individuals
        ]


def _iterative_individuals(manifest: Any) -> list[tuple[str, BaseTool, ToolManifest | None]]:
    """An iterative MCP task's individual tools, each with its own manifest.

    Args:
        manifest: An iterative task manifest (``delegates_execution``).

    Returns:
        ``(name, instance, manifest)`` per individual — the person's server's
        from the request, the administrator's from the process store; empty for
        any other delegating manifest.
    """
    origin = getattr(manifest, "mcp_origin", None)
    server_key = getattr(manifest, "mcp_server_key", None)
    if origin == "user":
        user_ctx = user_mcp_tools_ctx.get()
        if user_ctx is None:
            return []
        pairs = iterative_user_instances(manifest.name, server_key, user_ctx.tool_instances)
        return [(name, tool, user_ctx.reactive_tool_manifests.get(name)) for name, tool in pairs]
    if origin == "admin" and isinstance(server_key, str):
        found = [
            (m.name, resolve_tool_instance(m.name), m) for m in reactive_manifests_of(server_key)
        ]
        return [(name, tool, own) for name, tool, own in found if tool is not None]
    return []
