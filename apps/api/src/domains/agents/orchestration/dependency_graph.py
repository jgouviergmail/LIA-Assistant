"""
Dependency Graph Analysis for Parallel Execution.

Implements topological sort to calculate execution waves from ExecutionPlan.
Each wave contains steps that can execute in parallel (no mutual dependencies).

Phase 5.2B: Core algorithm for Map-Reduce orchestration.
Phase 5.3: Will extend for HITL coordination in parallel branches.

Architecture:
- DependencyGraph: Main class for dependency analysis
- CyclicDependencyError: Exception for cycle detection
- Algorithms: Topological sort, cycle detection via DFS

Best Practices (2025):
- Immutable analysis (no side effects)
- Clear separation of concerns (validation vs execution)
- Extensive logging for debugging
- Generic design (works with any ExecutionPlan)

Example:
    >>> plan = ExecutionPlan(steps=[
    ...     Step(id="A", tool="tool1"),
    ...     Step(id="B", tool="tool2"),
    ...     Step(id="C", tool="tool3", depends_on=["A", "B"]),
    ... ])
    >>> graph = DependencyGraph(plan)
    >>> waves = graph.compute_all_waves()
    >>> print(waves)
    [{"A", "B"}, {"C"}]  # Wave 0: parallel, Wave 1: sequential
"""

import json
from collections import defaultdict
from collections.abc import Collection, Mapping
from copy import deepcopy
from typing import Any

import structlog

from src.core.constants import FOR_EACH_ITEM_INDEX_REF, FOR_EACH_ITEM_REF
from src.core.field_names import (
    FIELD_CORRELATION_PARENT_ID,
    FIELD_REGISTRY_ID,
    FIELD_WAVE_ID,
)
from src.domains.agents.orchestration.for_each_utils import (
    PATTERN_ITEM_INDEX_IN_TEXT,
    PATTERN_ITEM_REF,
    PATTERN_PATH_SPLIT,
    get_for_each_provider_step_id,
    item_reference_parameters,
    items_walked,
    steps_read_by,
)
from src.domains.agents.orchestration.plan_schemas import ExecutionPlan, ExecutionStep, StepType
from src.domains.agents.semantic.manifest_semantics import available_manifest
from src.infrastructure.observability.profiling import profile_performance

logger = structlog.get_logger(__name__)

# FOR_EACH substitution works on the parameters THEMSELVES, never on their JSON
# text: splicing a value into the serialized parameters put a string item's own
# quotes inside the quotes the parameter already had (`""Musée du Louvre""`), the
# parse failed, and the step ran with the literal "$item" (Docker dev 2026-10-16:
# three walking routes sent to Google with destination "$item"). An object or a
# list met the same fate.

#: An exact reference whose value is absent: the parameter is LEFT OUT so the tool
#: applies its own default — never the string "null", which every `if not value`
#: guard accepts (prod 2026-07-23: a weather call received location="null",
#: geocoded a city by that name and answered for Cappaghnanool, IE).
_ABSENT = object()


def _item_value(item: object, reference: str) -> object:
    """Read an item path, distinguishing an absent segment from an explicit null."""
    value = item
    for part in PATTERN_PATH_SPLIT.split(reference[len(FOR_EACH_ITEM_REF) :]):
        if value is None:
            break
        if not part:
            continue
        if isinstance(value, dict):
            value = value.get(part, _ABSENT)
        elif isinstance(value, list):
            index = int(part) if part.isdecimal() else -1
            value = value[index] if 0 <= index < len(value) else _ABSENT
        else:
            value = getattr(value, part, _ABSENT)
    return value


def _as_whole_value(value: object, *, native: bool = False) -> object:
    """The parameter a reference that IS the whole value becomes.

    Native values keep their JSON kind, including explicit null. MCP retains its
    historical numeric/boolean text and null omission. Containers are copied.
    """
    if value is _ABSENT:
        return _ABSENT
    if native:
        return deepcopy(value) if isinstance(value, dict | list) else value
    if value is None:
        return _ABSENT
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    return deepcopy(value) if isinstance(value, dict | list) else value


def _as_text(value: object) -> str:
    """How a referenced value reads inside a longer text; an absent one leaves a blank."""
    if value is None or value is _ABSENT:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, bool | int | float):
        return str(_as_whole_value(value))
    return json.dumps(value, ensure_ascii=False, default=str)


def _substitute_text(text: str, item: object, item_index: int, *, native: bool) -> object:
    """One text parameter: an exact reference becomes its value, embedded ones its text."""
    if text == FOR_EACH_ITEM_INDEX_REF:
        return item_index
    if PATTERN_ITEM_REF.fullmatch(text):
        return _as_whole_value(_item_value(item, text), native=native)
    text = PATTERN_ITEM_INDEX_IN_TEXT.sub(str(item_index), text)
    return PATTERN_ITEM_REF.sub(lambda match: _as_text(_item_value(item, match.group(0))), text)


def _substitute_item(value: object, item: object, item_index: int, *, native: bool) -> object:
    """`value` with every `$item` reference resolved for one FOR_EACH item.

    An absent mapping value is omitted. An absent list cell keeps its position
    as null for native validation; MCP retains its historical empty string.
    """
    if isinstance(value, str):
        return _substitute_text(value, item, item_index, native=native)
    if isinstance(value, list):
        resolved = [_substitute_item(element, item, item_index, native=native) for element in value]
        absent_cell = None if native else ""
        return [absent_cell if element is _ABSENT else element for element in resolved]
    if not isinstance(value, dict):
        return value
    substituted: dict[str, object] = {}
    for key, entry in value.items():
        resolved_entry = _substitute_item(entry, item, item_index, native=native)
        if resolved_entry is _ABSENT:
            logger.info("for_each_param_dropped_missing_field", item_index=item_index)
            continue
        substituted[key] = resolved_entry
    return substituted


def _native_item_values(tool_name: str) -> bool:
    """Read the offered contract once per expansion, never infer ownership from a name."""
    manifest = available_manifest(tool_name)
    return manifest is not None and manifest.mcp_origin is None


def _waits_for(graph: Mapping[str, set[str]], step_id: str, other: str) -> bool:
    """Whether a step waits for another one, directly or through the steps between them."""
    waited: set[str] = set()
    frontier = {step_id}
    while frontier:
        waited |= frontier
        frontier = {dep for step in frontier for dep in graph.get(step, ())} - waited
    return other in waited


def _reordered(step: ExecutionStep, replaced: Mapping[str, list[str]]) -> ExecutionStep:
    """A step ordered after what replaced the steps it was ordered after.

    Args:
        step: A step of the plan.
        replaced: The steps that left the plan, each with those that took its place.

    Returns:
        The step itself when it was ordered after none of them.
    """
    if not any(dep in replaced for dep in step.depends_on):
        return step
    depends_on = [new for dep in step.depends_on for new in replaced.get(dep, [dep])]
    return step.model_copy(update={"depends_on": depends_on})


class CyclicDependencyError(Exception):
    """
    Raised when dependency graph contains a cycle.

    Cycles make execution impossible (deadlock).
    This should be caught during plan validation (validator.py).

    Attributes:
        cycle: List of step_ids forming the cycle.

    Example:
        >>> raise CyclicDependencyError(["A", "B", "C", "A"])
        CyclicDependencyError: Cyclic dependency detected: A → B → C → A
    """

    def __init__(self, cycle: list[str]):
        self.cycle = cycle
        cycle_path = " → ".join(cycle)
        super().__init__(f"Cyclic dependency detected: {cycle_path}")


class DependencyGraph:
    """
    Analyzes ExecutionPlan dependencies and computes execution waves.

    Features:
    - Cycle detection via DFS (Depth-First Search)
    - Topological sort for wave calculation
    - Supports TOOL and CONDITIONAL steps
    - Handles dynamic branching (CONDITIONAL on_success/on_fail)

    Algorithm (Topological Sort):
        1. Build adjacency list (step_id → dependencies)
        2. Find Wave 0: All steps with no dependencies
        3. Mark Wave 0 as completed
        4. Find Wave N: All steps whose deps are in waves 0..N-1
        5. Repeat until all steps assigned to waves

    Example Execution:
        Steps: A, B (no deps), C (depends on A,B), D (depends on C)

        Wave 0: [A, B]  ← parallel execution
        Wave 1: [C]     ← after A,B complete
        Wave 2: [D]     ← after C completes

    Phase 5.3 Extension:
        - HITL steps will create synchronization points
        - CONDITIONAL branches evaluated at runtime determine next wave dynamically
        - May need wave recomputation after CONDITIONAL evaluation

    Performance:
        - O(V + E) where V = steps, E = dependencies
        - Cycle detection: O(V + E) via DFS
        - Suitable for plans with hundreds of steps
    """

    def __init__(self, plan: ExecutionPlan):
        """
        Initialize dependency graph from ExecutionPlan.

        Args:
            plan: Validated ExecutionPlan with steps and dependencies.

        Raises:
            CyclicDependencyError: If graph contains cycles.

        Note:
            This constructor validates the graph structure.
            Cycles are detected early to fail fast.
        """
        self.plan = plan
        self.steps_by_id = {s.step_id: s for s in plan.steps}

        # Build adjacency list: step_id → set of step_ids it depends on
        self.dependencies: dict[str, set[str]] = self._build_dependency_graph()

        # Reverse graph: step_id → set of step_ids that depend on it
        self.dependents: dict[str, set[str]] = self._build_reverse_graph()

        # Detect cycles early (fail fast)
        self._validate_no_cycles()

        logger.debug(
            "dependency_graph_built",
            step_count=len(self.steps_by_id),
            dependencies={k: list(v) for k, v in self.dependencies.items()},
        )

    def _build_dependency_graph(self) -> dict[str, set[str]]:
        """
        Build forward dependency graph from ExecutionPlan steps.

        Returns:
            Dict mapping step_id to set of step_ids it depends on.

        Dependencies come from:
        1. Explicit depends_on field
        2. The steps whose result it reads: parameters, condition, the list it iterates over
        3. Implicit CONDITIONAL branching (on_success/on_fail steps depend on CONDITIONAL)
        4. The order of the list, in a sequential plan, for a step nothing connects
        """
        graph: dict[str, set[str]] = {}
        for step in self.plan.steps:
            named = steps_read_by(step) | set(step.depends_on)
            known = named & self.steps_by_id.keys()
            self._log_obsolete_refs_if_any(step.step_id, named, known)
            # Never itself: a step that reads its own result runs when its turn comes and
            # fails there, alone, where a cycle would bring the whole plan down.
            graph[step.step_id] = known - {step.step_id}

        for step in self.plan.steps:
            if step.step_type == StepType.CONDITIONAL:
                for branch in (step.on_success, step.on_fail):
                    if branch in graph:
                        graph[branch].add(step.step_id)

        if self.plan.execution_mode == "sequential":
            self._chain_unconnected_steps(graph)
        return graph

    def _chain_unconnected_steps(self, graph: dict[str, set[str]]) -> None:
        """Order each step nothing connects after the one written before it, in place.

        A sequential plan runs in the order of its list, even where the planner forgot a
        ``depends_on`` (a query over what an earlier search put in the registry). The step it
        follows is the closest one before it that does not itself wait for it: a plan written
        out of order runs in the order it needs instead of closing a cycle.

        Args:
            graph: Each step's dependencies, as built so far.
        """
        written = [step.step_id for step in self.plan.steps]
        for position, step_id in enumerate(written):
            if graph[step_id]:
                continue
            before = reversed(written[:position])
            previous = next(
                (other for other in before if not _waits_for(graph, other, step_id)), None
            )
            if previous is not None:
                graph[step_id].add(previous)
                logger.debug(
                    "sequential_implicit_dependency_added",
                    step_id=step_id,
                    depends_on=previous,
                    reason="execution_mode=sequential, no explicit deps",
                )

    @profile_performance(func_name="dependency_graph_reverse", log_threshold_ms=50.0)
    def _build_reverse_graph(self) -> dict[str, set[str]]:
        """
        Build reverse graph (who depends on me).

        Returns:
            Dict mapping step_id to set of step_ids that depend on it.

        Use case:
            When a step completes, we need to know which steps
            are now eligible for execution (deps satisfied).
        """
        reverse: dict[str, set[str]] = defaultdict(set)

        for step_id, deps in self.dependencies.items():
            for dep in deps:
                reverse[dep].add(step_id)
            # Ensure all steps exist in reverse graph
            if step_id not in reverse:
                reverse[step_id] = set()

        return dict(reverse)

    def _log_obsolete_refs_if_any(
        self,
        step_id: str,
        referenced_steps: set[str],
        valid_refs: set[str],
    ) -> None:
        """
        Log the steps a step names and the plan does not have: it waits for none of them.

        This occurs after FOR_EACH expansion: original step_id (e.g., step_2)
        is replaced by expanded IDs (step_2_item_0, step_2_item_1, etc.).
        Parameters may still reference the original step_id which no longer exists.
        It also occurs when the planner names a step it did not write: an order after
        nothing is no order, and a read of it fails in the step that reads.

        These references are safely filtered because:
        1. FOR_EACH results are aggregated under the original step_id
        2. Parameter resolution will find data at $steps.step_2.places

        Args:
            step_id: The step whose dependencies are being analyzed.
            referenced_steps: Every step it names: what it reads and what it is ordered after.
            valid_refs: Those that exist in the current plan (after filtering).

        See also:
            - for_each_aggregation.aggregate_for_each_results() for aggregation logic
            - docs/plan_planner.md Section 6.2 for FOR_EACH expansion
        """
        if valid_refs != referenced_steps:
            obsolete_refs = referenced_steps - valid_refs
            logger.debug(
                "implicit_dependency_obsolete_refs_filtered",
                step_id=step_id,
                obsolete_refs=list(obsolete_refs),
                valid_refs=list(valid_refs),
                note="FOR_EACH expansion creates step_id_item_N; results aggregated under original",
            )

    def _validate_no_cycles(self) -> None:
        """
        Detect cycles using DFS (Depth-First Search).

        Raises:
            CyclicDependencyError: If cycle detected.

        Algorithm:
            - White-Gray-Black coloring
            - White: Not visited
            - Gray: Being visited (in current DFS path)
            - Black: Fully visited
            - Back edge (Gray → Gray) = Cycle found

        Complexity: O(V + E) where V = steps, E = dependencies
        """
        WHITE, GRAY, BLACK = 0, 1, 2
        color = dict.fromkeys(self.steps_by_id, WHITE)

        def dfs(node: str, path: list[str]) -> list[str] | None:
            """
            DFS with cycle detection.

            Args:
                node: Current step_id being visited.
                path: Current DFS path (for cycle reconstruction).

            Returns:
                Cycle path if found, None otherwise.
            """
            if color[node] == GRAY:
                # Back edge found → cycle detected
                # Reconstruct cycle from path
                cycle_start = path.index(node)
                return path[cycle_start:] + [node]

            if color[node] == BLACK:
                return None  # Already fully explored

            # Mark as being visited (gray)
            color[node] = GRAY
            path.append(node)

            # Visit all dependencies
            for neighbor in self.dependencies.get(node, []):
                cycle = dfs(neighbor, path)
                if cycle:
                    return cycle

            # Mark as fully visited (black)
            path.pop()
            color[node] = BLACK
            return None

        # Run DFS from all unvisited nodes
        for step_id in self.steps_by_id:
            if color[step_id] == WHITE:
                cycle = dfs(step_id, [])
                if cycle:
                    logger.error(
                        "cyclic_dependency_detected",
                        cycle=cycle,
                        dependencies=self.dependencies,
                    )
                    raise CyclicDependencyError(cycle)

    def get_next_wave(self, completed: set[str], excluded: set[str] | None = None) -> set[str]:
        """
        Calculate next wave of steps that can execute.

        Args:
            completed: Set of step_ids that have completed execution.
            excluded: Set of step_ids to exclude (e.g., skipped CONDITIONAL branches).

        Returns:
            Set of step_ids whose dependencies are all satisfied.
            Empty set if no more steps can execute.

        Algorithm:
            For each uncompleted, non-excluded step:
                If all its dependencies are in completed set:
                    Add to next wave

        Example:
            >>> completed = {"A", "B"}
            >>> graph.get_next_wave(completed)
            {"C", "D"}  # All steps depending only on A,B

            >>> graph.get_next_wave(completed, excluded={"D"})
            {"C"}  # D is excluded (e.g., CONDITIONAL on_fail branch)

        Use Case:
            - Called by wave_aggregator_node after each wave completes
            - Enables dynamic wave calculation (CONDITIONAL can change flow)
            - excluded param added for CONDITIONAL branch skipping
        """
        next_wave = set()
        excluded = excluded or set()

        for step_id, deps in self.dependencies.items():
            # Skip if already completed or explicitly excluded
            if step_id in completed or step_id in excluded:
                continue

            # Check if all dependencies satisfied
            if deps <= completed:  # deps is subset of completed
                next_wave.add(step_id)

        return next_wave

    def compute_all_waves(self) -> list[set[str]]:
        """
        Compute complete wave schedule for entire plan.

        Returns:
            List of waves, each wave is a set of step_ids.

        Example:
            >>> graph.compute_all_waves()
            [
                {"A", "B"},      # Wave 0: no dependencies
                {"C"},           # Wave 1: depends on A,B
                {"D", "E"},      # Wave 2: depends on C
            ]

        Note:
            This is for planning/visualization ONLY.
            Actual execution uses get_next_wave() dynamically.

            Why? CONDITIONAL steps can change flow at runtime:
            - If condition true → follow on_success path
            - If condition false → follow on_fail path
            - Cannot predict which path before execution

        Use Cases:
            - Plan validation (detect deadlocks)
            - Metrics (estimate parallelism)
            - Grafana dashboards (visualize wave structure)
        """
        waves = []
        completed = set()

        while len(completed) < len(self.steps_by_id):
            wave = self.get_next_wave(completed)

            if not wave:
                # No more steps can execute but graph not complete
                # This should never happen if _validate_no_cycles passed
                remaining = set(self.steps_by_id.keys()) - completed
                logger.error(
                    "dependency_graph_deadlock",
                    completed=list(completed),
                    remaining=list(remaining),
                    dependencies={
                        k: list(v) for k, v in self.dependencies.items() if k in remaining
                    },
                )
                raise RuntimeError(
                    f"Dependency deadlock: cannot execute {remaining}. "
                    f"This indicates a bug in dependency analysis or validation."
                )

            waves.append(wave)
            completed.update(wave)

        logger.info(
            "dependency_waves_computed",
            wave_count=len(waves),
            waves=[list(w) for w in waves],
            max_parallelism=max(len(w) for w in waves) if waves else 0,
            critical_path_length=len(waves),
        )

        return waves

    def get_max_parallelism(self) -> int:
        """
        Calculate maximum number of steps that can execute in parallel.

        Returns:
            Max size of any wave in complete schedule.

        Use Cases:
            - Resource allocation (DB connections, API rate limits)
            - Performance estimation
            - Prometheus metric thresholds

        Example:
            >>> graph.get_max_parallelism()
            5  # Wave 2 has 5 parallel steps

        Caveat:
            Returns 0 if graph is empty (no steps).
        """
        waves = self.compute_all_waves()
        return max(len(w) for w in waves) if waves else 0

    def estimate_critical_path_length(self) -> int:
        """
        Estimate minimum number of sequential steps (critical path).

        Returns:
            Number of waves = minimum execution time in "steps".

        Note:
            Actual wall-clock time depends on step durations.
            This gives lower bound on latency.

        Example:
            >>> graph.estimate_critical_path_length()
            3  # At least 3 sequential waves

        Use Cases:
            - Performance estimation
            - SLA calculations
            - Bottleneck identification
        """
        return len(self.compute_all_waves())

    def get_all_dependencies(self, step_id: str) -> set[str]:
        """
        Get all dependencies (direct and transitive) for a step.

        Traverses the dependency graph recursively to find all steps
        that must complete before the given step can execute.

        Args:
            step_id: The step to get dependencies for.

        Returns:
            Set of step_ids that must complete before step_id.

        Example:
            >>> # Given: A → B → C (C depends on B, B depends on A)
            >>> graph.get_all_dependencies("C")
            {"A", "B"}

        Use Cases:
            - FOR_EACH HITL pre-execution: Find all steps needed before provider
            - Debugging dependency chains
            - Critical path analysis
        """
        all_deps: set[str] = set()
        to_process: list[str] = list(self.dependencies.get(step_id, set()))

        # Safety limit to prevent infinite loops (even though cycles are validated at init)
        max_iterations = len(self.steps_by_id) * 2
        iterations = 0

        while to_process and iterations < max_iterations:
            iterations += 1
            dep_id = to_process.pop()
            if dep_id not in all_deps:
                all_deps.add(dep_id)
                # Add transitive dependencies
                to_process.extend(self.dependencies.get(dep_id, set()))

        if iterations >= max_iterations:
            logger.warning(
                "get_all_dependencies_hit_safety_limit",
                step_id=step_id,
                iterations=iterations,
                deps_found=len(all_deps),
            )

        return all_deps

    def get_wave_info(self) -> dict[str, Any]:
        """
        Get detailed wave information for observability.

        Returns:
            Dict with wave structure, parallelism, and metrics.

        Example:
            >>> graph.get_wave_info()
            {
                "total_waves": 3,
                "max_parallelism": 5,
                "critical_path_length": 3,
                "waves": [
                    {FIELD_WAVE_ID: 0, "steps": ["A", "B"], "size": 2},
                    {FIELD_WAVE_ID: 1, "steps": ["C"], "size": 1},
                    {FIELD_WAVE_ID: 2, "steps": ["D", "E", "F"], "size": 3}
                ],
                "average_parallelism": 2.0
            }

        Use Cases:
            - Logging and debugging
            - Prometheus metrics
            - Grafana dashboards
        """
        waves = self.compute_all_waves()

        return {
            "total_waves": len(waves),
            "max_parallelism": max(len(w) for w in waves) if waves else 0,
            "critical_path_length": len(waves),
            "waves": [
                {
                    FIELD_WAVE_ID: idx,
                    "steps": sorted(wave),  # Sort for deterministic output
                    "size": len(wave),
                }
                for idx, wave in enumerate(waves)
            ],
            "average_parallelism": sum(len(w) for w in waves) / len(waves) if waves else 0,
        }

    # =========================================================================
    # FOR_EACH EXPANSION (plan_planner.md Section 6.2)
    # =========================================================================

    def expand_for_each_steps(
        self,
        step_results: dict[str, Any],
        loops: Collection[str] | None = None,
    ) -> tuple[list[ExecutionStep], dict[str, list[str]]]:
        """
        Unfold loops of the plan into one step per item.

        Args:
            step_results: Results from completed steps, keyed by step_id.
                          Contains the arrays to iterate over.
            loops: The loops to unfold, whose list is there to read; None for every one. A
                   loop left out stays a loop: its source has not run, or it waits for an
                   answer. A loop over one that found nothing to walk is unfolded with it,
                   into nothing: its own list will never come.

        Returns:
            Tuple of:
            - The plan's steps, each unfolded loop replaced by its items' steps
            - Dict mapping each unfolded loop's step_id to its items' step_ids

        Example:
            Original: step_2 with for_each="$steps.step_1.places"
            step_1.places = [place_a, place_b, place_c]

            Expanded:
            - step_2_item_0: parameters with $item → place_a
            - step_2_item_1: parameters with $item → place_b
            - step_2_item_2: parameters with $item → place_c

            Downstream steps depending on step_2 now depend on ALL expanded steps.

        Notes:
            - Respects for_each_max limit (default 10, max 100)
            - An empty list leaves no step: no items to iterate means no execution
        """
        expansion_map: dict[str, list[str]] = {}
        steps: list[ExecutionStep] = []
        for step in self.plan.steps:
            source = get_for_each_provider_step_id(step.for_each or "")
            asked = loops is None or step.step_id in loops or expansion_map.get(source or "") == []
            if not step.for_each or not asked:
                steps.append(step)
                continue
            items = self._item_steps(step, items_walked(step.for_each, step_results) or [])
            expansion_map[step.step_id] = [item.step_id for item in items]
            steps.extend(items)
        return [_reordered(step, expansion_map) for step in steps], expansion_map

    def _item_steps(self, loop: ExecutionStep, items: list[Any]) -> list[ExecutionStep]:
        """The steps a loop becomes: one per item, up to the most it was allowed."""
        if len(items) > loop.for_each_max:
            logger.warning(
                "for_each_max_applied",
                step_id=loop.step_id,
                original_count=len(items),
                capped_count=loop.for_each_max,
                for_each_max=loop.for_each_max,
            )
        native = _native_item_values(loop.tool_name)
        steps = [
            self._item_step(loop, item, index, native=native)
            for index, item in enumerate(items[: loop.for_each_max])
        ]
        logger.info(
            "for_each_step_expanded",
            original_step_id=loop.step_id,
            expanded_count=len(steps),
            expanded_ids=[step.step_id for step in steps],
            for_each_max=loop.for_each_max,
        )
        return steps

    def _item_step(
        self, loop: ExecutionStep, item: Any, index: int, *, native: bool
    ) -> ExecutionStep:
        """One item's step: the loop's own, its time and its settings kept, on that item.

        Args:
            loop: The loop.
            item: The item, as its source returned it.
            index: The item's position in the list.
            native: Preserve the native consumer's selected JSON values.

        Returns:
            A concrete step, which iterates over nothing.
        """
        step_id = loop.item_step_id(index)
        parameters = self._substitute_item_in_params(
            params=loop.parameters, item=item, item_index=index, native=native
        )
        # Propagate parent registry_id for correlated display
        # The FIELD_REGISTRY_ID is added to items in structured_data by parallel_executor
        if isinstance(item, dict) and FIELD_REGISTRY_ID in item:
            parameters[FIELD_CORRELATION_PARENT_ID] = item[FIELD_REGISTRY_ID]
            logger.info(
                "for_each_correlation_parent_propagated",
                step_id=loop.step_id,
                expanded_id=step_id,
                parent_registry_id=item[FIELD_REGISTRY_ID],
            )
        elif isinstance(item, dict):
            logger.warning(
                "for_each_item_missing_registry_id",
                step_id=loop.step_id,
                expanded_id=step_id,
                item_key_count=len(item),
            )
        step = loop.model_copy(
            update={
                "step_id": step_id,
                "parameters": parameters,
                "depends_on": list(loop.depends_on),
                "for_each": None,
            }
        )
        # The guard reads the item it chains, not only its value (ADR-335).
        step.attach_item_references(
            item_reference_parameters(loop.parameters, loop.for_each, index)
        )
        return step

    def _substitute_item_in_params(
        self,
        params: dict[str, Any] | None,
        item: Any,
        item_index: int,
        *,
        native: bool = False,
    ) -> dict[str, Any]:
        """
        Substitute $item references in parameters with actual item value.

        Args:
            params: Original parameters dict
            item: Current item from iteration
            item_index: Index of current item (for $item_index)
            native: Preserve the native consumer's selected JSON values.

        Returns:
            New parameters dict with $item substituted

        Substitution rules (on the parameters themselves — see `_substitute_item`):
            - "$item" → the entire item, copied if mutable; native values keep
              their kind, while MCP retains numeric/boolean text and null omission
            - an absent field leaves the parameter out; an explicit native null stays null
            - "$item.field" → the same, for item["field"] or item.field
            - "$item_index" → item_index (0-based), an integer
            - a reference inside a longer text reads as text: a string as itself,
              an object or a list as its JSON, an absent value as a blank

        Example:
            params = {"email": "$item.emailAddresses[0].value", "name": "$item.displayName"}
            item = {"displayName": "John", "emailAddresses": [{"value": "john@x.com"}]}

            Result: {"email": "john@x.com", "name": "John"}
        """
        if not params:
            return {}
        substituted = _substitute_item(params, item, item_index, native=native)
        return substituted if isinstance(substituted, dict) else {}
