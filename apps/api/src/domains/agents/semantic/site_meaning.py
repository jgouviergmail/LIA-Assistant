"""What a chained value means, whatever path it is read through (ADR-335 amendment 2026-12-06).

``reference_sites`` says WHERE a value is read; this module judges it with the one
rule of ``source_grounding``: a step's result by its producer's declarations, a card
of the conversation (``$context``) and a registry item by position (``items[N]``) by
every declaration of that card path. The pre-execution check judges here before a
plan runs; at execution, the guard judges here every chained value no card
selection puts to proof (a structured copy, a card of an earlier turn).
"""

from collections.abc import Iterable, Mapping

from src.domains.agents.data_registry.card_keys import REGISTRY_TYPE_TO_KEY
from src.domains.agents.data_registry.positions import registry_items_in_order
from src.domains.agents.registry.catalogue import ParameterSchema, ToolManifest
from src.domains.agents.semantic.argument_values import semantic_argument_values
from src.domains.agents.semantic.card_entities import card_kind
from src.domains.agents.semantic.manifest_semantics import available_manifest, available_manifests
from src.domains.agents.semantic.reference_sites import ReferenceSite, reference_site_leaves
from src.domains.agents.semantic.source_grounding import (
    card_field_path,
    card_path_admitted,
    chained_field_admitted,
    chained_output_admitted,
)


def _registry_key(registry: Mapping[str, object] | None, index: int | None) -> str | None:
    """The card key of the registry item ``items[index]`` reads, or None."""
    items = registry_items_in_order(registry) if registry is not None else []
    if index is None or index >= len(items):
        return None
    kind = card_kind(items[index].get("type"))
    return REGISTRY_TYPE_TO_KEY.get(kind) if kind is not None else None


def site_admitted(
    parameter: ParameterSchema,
    site: ReferenceSite,
    *,
    step_tools: Mapping[str, str],
    registry: Mapping[str, object] | None = None,
) -> bool | None:
    """The meaning verdict on a chained value read at ``site``.

    Args:
        parameter: The consuming parameter (leaf).
        site: Where the value is read.
        step_tools: Each step's tool, by step id.
        registry: The turn's registry, to know which card ``items[N]`` reads; None
            before execution.

    Returns:
        True or False; None when what the site reads cannot be known yet (an
        ``items[N]`` before execution, a step of no known tool).
    """
    if parameter.semantic_role is None:
        return True
    if site.origin == "steps":
        tool = step_tools.get(site.head)
        manifest = available_manifest(tool) if tool else None
        if manifest is None:
            return None
        return chained_field_admitted(parameter, manifest, site.path)
    key = site.head if site.origin == "context" else _registry_key(registry, site.index)
    if key is None:
        return None
    return card_path_admitted(parameter, key, site.path, available_manifests())


def card_alternatives(
    parameter: ParameterSchema,
    site: ReferenceSite,
    manifests: Iterable[ToolManifest],
    limit: int,
) -> tuple[str, ...]:
    """The fields of the same card of the conversation the parameter would accept.

    Args:
        parameter: The consuming parameter.
        site: A ``context`` site (``$context.contacts[0].name``).
        manifests: The manifests declaring card fields.
        limit: How many to name at most.

    Returns:
        References to the same card (``$context.contacts[0].addresses[0].city``).
    """
    found: list[str] = []
    for manifest in manifests:
        for output in manifest.outputs:
            located = card_field_path(output)
            if located is None or REGISTRY_TYPE_TO_KEY.get(located[0]) != site.head:
                continue
            if not chained_output_admitted(parameter, output, manifest):
                continue
            field = ".".join(located[1]).replace("[]", "[0]")
            reference = f"$context.{site.head}[{site.index}].{field}"
            if reference not in found:
                found.append(reference)
    return tuple(found[:limit])


def written_leaves(
    consumer: ToolManifest, arguments: Mapping[str, object]
) -> dict[str, ParameterSchema]:
    """The parameter that judges each path of a call's arguments AS WRITTEN.

    A reference stands where its value will be — a text in place of an array — so
    the shape check that places resolved values cannot place it: a root parameter
    judges its own path, its annotation describing its value or its items.

    Args:
        consumer: The tool about to be called.
        arguments: Its arguments, references unresolved.

    Returns:
        Path → the parameter whose role judges a value read there.
    """
    leaves = {parameter.name: parameter for parameter in consumer.parameters}
    leaves.update(
        {item.path: item.parameter for item in semantic_argument_values(consumer, arguments)}
    )
    return leaves


def unadmitted_sources(
    consumer: ToolManifest,
    arguments: Mapping[str, object],
    selected: Mapping[str, str],
    *,
    step_tools: Mapping[str, str],
    registry: Mapping[str, object] | None,
) -> dict[str, str]:
    """The paths of a call whose chained value no selection judges and the role refuses.

    A card a step read in this turn is SELECTED and judged on its observation; every
    other chained value (a structured copy, a card of an earlier turn, a registry
    item by position) is judged here by its declared meaning.

    Args:
        consumer: The native tool about to be called.
        arguments: Its arguments as written, references unresolved.
        selected: The paths whose card the runtime selection already holds.
        step_tools: Each step's tool, by step id.
        registry: The turn's registry.

    Returns:
        Path → reference, for each chained value refused for its meaning.
    """
    leaves = written_leaves(consumer, arguments)
    refused: dict[str, str] = {}
    for path, site in reference_site_leaves(arguments):
        leaf = leaves.get(path)
        if path in selected or leaf is None or leaf.semantic_role is None:
            continue
        if site_admitted(leaf, site, step_tools=step_tools, registry=registry) is False:
            refused[path] = site.reference
    return refused
