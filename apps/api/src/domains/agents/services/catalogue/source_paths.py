"""Finite, constructive read-only source paths for catalogue semantic requirements."""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace

from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.input_contracts import InputAlternative
from src.domains.agents.registry.input_requirements import input_alternatives_for
from src.domains.agents.registry.tool_read_policy import is_pure_read_tool
from src.domains.agents.semantic.manifest_semantics import required_parameter_type_options
from src.domains.agents.semantic.semantic_type import is_semantic_pivot


def required_type_groups(
    manifest: ToolManifest, seeded_parameters: Collection[str] = ()
) -> tuple[frozenset[str], ...]:
    """Only exact, independently validated parameter seeds remove prerequisites."""
    return tuple(
        admitted
        for parameter in getattr(manifest, "parameters", ())
        if parameter.name not in seeded_parameters
        for options in required_parameter_type_options(parameter)
        if (admitted := frozenset(name for name in options if is_semantic_pivot(name)))
    )


def produced_types(manifest: ToolManifest) -> set[str]:
    return {
        output.semantic_type
        for output in getattr(manifest, "outputs", ())
        if output.semantic_type and is_semantic_pivot(output.semantic_type)
    }


@dataclass
class SourcePaths:
    """Paths admitted by the requested input policy, with prerequisite tools in order."""

    paths: dict[str, tuple[str, ...]] = field(default_factory=dict)
    providers: dict[str, set[str]] = field(default_factory=dict)
    blocked: set[str] = field(default_factory=set)


def _best_ancestor(
    options: frozenset[str], index: SourcePaths, scores: Mapping[str, float]
) -> tuple[str, ...]:
    candidates = set().union(*(index.providers.get(name, set()) for name in options))
    name = min(candidates, key=lambda item: (len(index.paths[item]), -scores.get(item, 0.0), item))
    return index.paths[name]


def _source_path(
    manifest: ToolManifest,
    requirements: tuple[frozenset[str], ...],
    index: SourcePaths,
    scores: Mapping[str, float],
) -> tuple[str, ...]:
    ancestors: list[str] = []
    for options in requirements:
        ancestors.extend(_best_ancestor(options, index, scores))
    return tuple(dict.fromkeys([*ancestors, manifest.name]))


def _add_ready_sources(
    ready: Sequence[ToolManifest],
    index: SourcePaths,
    requirements: Mapping[str, tuple[frozenset[str], ...]],
    scores: Mapping[str, float],
) -> None:
    # Compute every path against the previous frontier. A sibling output must
    # not appear to precede its own prerequisite within the same frontier.
    paths = {
        manifest.name: _source_path(manifest, requirements[manifest.name], index, scores)
        for manifest in ready
    }
    index.paths.update(paths)
    for manifest in ready:
        for type_name in produced_types(manifest):
            index.providers.setdefault(type_name, set()).add(manifest.name)


def _input_groups(manifest: ToolManifest, name: str) -> tuple[frozenset[str], ...]:
    """A selected optional input has the same semantic prerequisites as a required one."""
    parameter = next((item for item in manifest.parameters if item.name == name), None)
    if parameter is None:
        raise ValueError(f"{manifest.name}: undeclared input alternative {name}")
    return tuple(
        admitted
        for options in required_parameter_type_options(
            parameter if parameter.required else replace(parameter, required=True)
        )
        if (admitted := frozenset(value for value in options if is_semantic_pivot(value)))
    )


def _alternative_groups(
    manifest: ToolManifest,
    alternative: InputAlternative,
    seeds: Collection[str],
    index: SourcePaths,
    allow_missing_inputs: bool,
) -> tuple[frozenset[str], ...] | None:
    """Unknown free criteria may propose a lookup, never prove it can start."""
    if alternative.context and not allow_missing_inputs:
        return None
    groups: list[frozenset[str]] = []
    for name in alternative.parameters:
        if name in seeds:
            continue
        inputs = _input_groups(manifest, name)
        if not inputs and not allow_missing_inputs:
            return None
        if not all(options & index.providers.keys() for options in inputs):
            return None
        groups.extend(inputs)
    return tuple(groups)


def _ready_requirements(
    manifest: ToolManifest,
    seeds: Collection[str],
    index: SourcePaths,
    allow_missing_inputs: bool,
) -> tuple[frozenset[str], ...] | None:
    required = required_type_groups(manifest, seeds)
    if not all(options & index.providers.keys() for options in required):
        return None
    alternatives = input_alternatives_for(manifest.name)
    if not alternatives:
        names = tuple(parameter.name for parameter in manifest.parameters if parameter.required)
        alternatives = (InputAlternative(names),) if names else ()
    if not alternatives:
        return required
    for alternative in alternatives:
        groups = _alternative_groups(manifest, alternative, seeds, index, allow_missing_inputs)
        if groups is not None:
            return (*required, *groups)
    return None


def construct_source_paths(
    manifests: Sequence[ToolManifest],
    scores: Mapping[str, float],
    seeded_parameters: Mapping[str, Collection[str]],
    *,
    allow_missing_inputs: bool = False,
) -> SourcePaths:
    """Bounded paths; conditional proposals never become proof or bootstrap a cycle."""
    pending = {
        manifest.name: manifest
        for manifest in manifests
        if is_pure_read_tool(manifest) and manifest.unserved_category is None
    }
    index = SourcePaths()
    for _ in range(len(pending)):
        requirements = {
            name: groups
            for name in sorted(pending)
            if (
                groups := _ready_requirements(
                    pending[name], seeded_parameters.get(name, ()), index, allow_missing_inputs
                )
            )
            is not None
        }
        ready = [pending[name] for name in requirements]
        if not ready:
            break
        _add_ready_sources(ready, index, requirements, scores)
        for manifest in ready:
            del pending[manifest.name]
    index.blocked = set(pending)
    return index
