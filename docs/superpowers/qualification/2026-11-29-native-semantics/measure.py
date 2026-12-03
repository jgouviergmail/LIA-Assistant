"""Reproduce the native catalogue census. Run from the LIA root with the API interpreter.

The only writes are to the output directory. The two flag profiles must run in separate
processes, because tool registration is process-local and sticky. No tool is invoked.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import logging
import os
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

import structlog
from dotenv import load_dotenv
from pydantic.json_schema import JsonSchemaValue

if TYPE_CHECKING:
    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.agents.registry.catalogue import (
        OutputFieldSchema,
        ParameterSchema,
        ToolManifest,
    )

ROOT = Path(__file__).resolve().parents[4]
API = ROOT / "apps/api"
FLAGS = (
    "skills_enabled",
    "document_generation_enabled",
    "interactive_page_enabled",
    "sms_enabled",
    "health_metrics_enabled",
    "sub_agents_enabled",
    "image_generation_enabled",
    "devops_enabled",
    "diagnostics_enabled",
    "python_sandbox_tool_enabled",
    "telephony_enabled",
    "peers_enabled",
    "journals_enabled",
    "workboard_enabled",
    "mail_analysis_enabled",
    "media_enabled",
)


def offline(event: str, args: tuple[object, ...]) -> None:
    """Refuse network access if an imported library attempts to open a connection."""
    if event in {"socket.connect", "socket.getaddrinfo"}:
        raise RuntimeError("Network disabled in the semantic census")


def schema_children(
    schema: JsonSchemaValue, path: str, branch: str
) -> Iterator[tuple[JsonSchemaValue, str, str]]:
    """Keep the access path and branch of each declared object or sequence member."""
    for keyword in ("anyOf", "oneOf", "allOf", "prefixItems"):
        for i, child in enumerate(schema.get(keyword, [])):
            child_path = f"{path}[{i}]" if keyword == "prefixItems" else path
            yield child, child_path, f"{branch}/{keyword}[{i}]"
    for name, child in schema.get("properties", {}).items():
        yield child, f"{path}.{name}", branch
    if isinstance(schema.get("items"), dict):
        yield schema["items"], path + "[]", branch


def nested_rows(
    schema: JsonSchemaValue, root: JsonSchemaValue, path: str, branch: str, seen: set[str]
) -> Iterator[tuple[str, str, str, str, str]]:
    """Enumerate structural nodes. Preserve branches, local references and open dictionaries."""
    entry = schema.get("$ref")
    if entry:
        if not entry.startswith("#/") or entry in seen:
            yield path, branch, "recursive-or-external-ref", "", ""
            return
        target = root
        for part in entry[2:].split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
        yield from nested_rows(target, root, path, branch, seen | {entry})
    if any(k in schema for k in ("type", "enum", "const", "x-semantic-type", "format")):
        yield (
            path,
            branch,
            schema.get("type") or "unspecified",
            schema.get("format", ""),
            schema.get("x-semantic-type", ""),
        )
    for child, child_path, child_branch in schema_children(schema, path, branch):
        yield from nested_rows(child, root, child_path, child_branch, seen)
    extras = schema.get("additionalProperties")
    if isinstance(extras, dict) and extras:
        yield from nested_rows(extras, root, path + ".*", branch, seen)
    elif extras is True or extras == {}:
        yield path + ".*", branch, "open", "", ""


def save_json(out: Path, name: str, value: object) -> None:
    (out / name).write_text(
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )


def schema_details(
    tool_name: str,
    domain: str,
    parameter: ParameterSchema,
    owner: Counter[str],
    nested: dict[str, set[tuple[str, str]]],
) -> Iterator[tuple[str, ...]]:
    """Yield input schema rows and count distinct paths across alternative branches."""
    schema = parameter.schema
    if not schema:
        return
    owner["input_with_schema"] += 1
    if '"$ref"' in json.dumps(schema):
        owner["input_with_ref"] += 1
    for child, branch, shape, fmt, sem in nested_rows(schema, schema, parameter.name, "", set()):
        if child == parameter.name and not (branch or sem):
            continue
        yield (domain, tool_name, "input_schema", child, shape, fmt, sem, "", "", branch)
        if child == parameter.name:
            continue
        key = (tool_name, child)
        nested["path"].add(key)
        if domain == "setting":
            nested["setting_path"].add(key)
        if shape in {"boolean", "integer", "number", "string"}:
            nested["scalar"].add(key)
            if domain == "setting":
                nested["setting_scalar"].add(key)
        if sem:
            nested["annotated"].add(key)


def declared_fields(
    manifest: ToolManifest,
) -> Iterator[tuple[str, str, str, ParameterSchema | OutputFieldSchema]]:
    """Name each field exactly as its owning side of the native tool contract."""
    for parameter in manifest.parameters:
        yield "input", parameter.name, "required" if parameter.required else "optional", parameter
    for output in manifest.outputs:
        yield "output", output.path, "nullable" if output.nullable else "", output


def count_contracts(manifests: Sequence[ToolManifest], fields_path: Path) -> dict[str, object]:
    """Write native manifest fields and collect declared producer and consumer endpoints."""
    from src.domains.agents.registry.catalogue import ParameterSchema
    from src.domains.agents.semantic.manifest_semantics import parameter_semantic_types

    counts: defaultdict[str, Counter[str]] = defaultdict(Counter)
    roles = []
    nested: defaultdict[str, set[tuple[str, str]]] = defaultdict(set)
    producer: defaultdict[str, set[str]] = defaultdict(set)
    consumer: defaultdict[str, set[str]] = defaultdict(set)
    with fields_path.open("w", newline="", encoding="utf-8") as handle:
        rows = csv.writer(handle)
        rows.writerow(
            (
                "domain",
                "tool",
                "surface",
                "path",
                "json_type",
                "format",
                "semantic_type",
                "role",
                "required_or_nullable",
                "branch",
            )
        )
        for manifest in manifests:
            domain = manifest.agent.removesuffix("_agent")
            owner = counts[domain]
            owner["tools"] += 1
            for kind, path, mode, field in declared_fields(manifest):
                if isinstance(field, ParameterSchema):
                    for name in parameter_semantic_types(field):
                        consumer[name].add(f"{manifest.name}.{path}")
                elif field.semantic_type:
                    producer[field.semantic_type].add(f"{manifest.name}.{path}")
                annotation = field.semantic_type or ""
                role = field.semantic_role
                rows.writerow(
                    (
                        domain,
                        manifest.name,
                        kind,
                        path,
                        field.type,
                        "",
                        annotation,
                        role.role if role else "",
                        mode,
                        "",
                    )
                )
                owner[kind] += 1
                if annotation:
                    owner[kind + "_typed"] += 1
                if role:
                    roles.append(
                        [
                            manifest.name,
                            kind,
                            path,
                            role.role,
                            list(role.predicates),
                            list(role.entity_types),
                            list(role.entity_predicates),
                        ]
                    )
                if isinstance(field, ParameterSchema):
                    rows.writerows(schema_details(manifest.name, domain, field, owner, nested))
    return {
        "domains": counts,
        "roles": roles,
        "nested_unique": {k: len(v) for k, v in nested.items()},
        "type_io": {
            n: {"producers": sorted(producer[n]), "consumers": sorted(consumer[n])}
            for n in sorted(producer.keys() | consumer.keys())
        },
    }


def public_reads(manifests: Sequence[ToolManifest], out: Path) -> dict[str, object]:
    """Compare the declared fields with the owned read model. An open dict remains opaque."""
    from src.domains.agents.application.operation_spec import OperationKind
    from src.domains.agents.application.registry import APPLICATION_OPERATIONS

    stats: Counter[str] = Counter()
    with (out / "read-projections.csv").open("w", newline="", encoding="utf-8") as handle:
        rows = csv.writer(handle)
        rows.writerow(
            (
                "tool",
                "operation",
                "model",
                "path",
                "shape",
                "format",
                "branch",
                "exact_manifest_path",
                "manifest_semantic_type",
            )
        )
        for m in manifests:
            spec = APPLICATION_OPERATIONS.get_by_tool_name(m.name)
            if spec is None or spec.kind != OperationKind.READ:
                continue
            stats["read_models"] += 1
            paths = {f.path: f for f in m.outputs}
            schema = spec.output_model.model_json_schema(mode="serialization")
            scalar: set[str] = set()
            for path, branch, shape, fmt, _ in nested_rows(schema, schema, "", "", set()):
                path = path.lstrip(".")
                if not path:
                    continue
                field = paths.get(path)
                rows.writerow(
                    (
                        m.name,
                        spec.operation_id,
                        spec.output_model.__name__,
                        path,
                        shape,
                        fmt,
                        branch,
                        field is not None,
                        field.semantic_type if field else "",
                    )
                )
                if shape in {"boolean", "string", "integer", "number"}:
                    scalar.add(path)
            stats["scalar_paths"] += len(scalar)
            stats["scalar_exact_in_manifest"] += len(scalar & paths.keys())
    return dict(stats)


def tool_surfaces(manifests: Sequence[ToolManifest], loaded: set[str], out: Path) -> None:
    """Index every native declaration and distinguish operation models from tool results."""
    from src.domains.agents.application.registry import APPLICATION_OPERATIONS
    from src.domains.agents.registry.catalogue import get_tool_category

    with (out / "tool-surfaces.csv").open("w", newline="", encoding="utf-8") as handle:
        rows = csv.writer(handle)
        rows.writerow(
            (
                "tool",
                "agent",
                "registered_in_on_profile",
                "execution_modes",
                "category",
                "mutation_policy",
                "delegates_execution",
                "pipeline_data_channel",
                "context_key",
                "operation",
                "operation_kind",
                "input_model",
                "operation_output_model",
            )
        )
        for manifest in manifests:
            operation = APPLICATION_OPERATIONS.get_by_tool_name(manifest.name)
            rows.writerow(
                (
                    manifest.name,
                    manifest.agent,
                    manifest.name in loaded,
                    "|".join(sorted(manifest.execution_modes)),
                    get_tool_category(manifest),
                    manifest.mutation_policy,
                    manifest.delegates_execution,
                    manifest.pipeline_data_channel,
                    manifest.context_key,
                    operation.operation_id if operation else "",
                    operation.kind.value if operation else "",
                    operation.input_model.__name__ if operation else "",
                    operation.output_model.__name__ if operation else "",
                )
            )


def read_policies(
    offered: list[ToolManifest], by_name: dict[str, ToolManifest]
) -> dict[str, object]:
    """Compare discovered read paths with explicit action policies and proof clocks."""
    from src.domains.agents.registry.catalogue import ACTING_POLICIES, is_read_only_tool
    from src.domains.agents.semantic.plan_proof_scope import (
        effective_source_cutoff,
        mark_plan_mutation_attempt,
        plan_proof_config,
    )
    from src.domains.agents.services.catalogue.source_paths import construct_source_paths

    result: dict[str, object] = {}
    kind_policy = [
        m for m in offered if m.mutation_policy in ACTING_POLICIES and is_read_only_tool(m)
    ]
    index = construct_source_paths(offered, {}, {})
    result["category_read_with_acting_policy"] = {
        "by_policy": dict(Counter(m.mutation_policy for m in kind_policy)),
        "with_pivot_and_constructed_path": [
            m.name
            for m in kind_policy
            if m.name in index.paths
            and any(m.name in providers for providers in index.providers.values())
        ],
        "names": sorted(m.name for m in kind_policy),
    }
    clocks = {}
    for name in ("update_lia_generated_asset_retention_tool", "update_contact_tool"):
        clock = plan_proof_config({})
        mark_plan_mutation_attempt(clock, name)
        clocks[name] = {
            "policy": by_name[name].mutation_policy,
            "advances_at_attempt": effective_source_cutoff(clock) is not None,
        }
    result["proof_clock"] = clocks

    return result


def prompt_counts(
    registry: AgentRegistry, offered: list[ToolManifest], by_name: dict[str, ToolManifest]
) -> dict[str, object]:
    """Measure the same dependency renderer over a full snapshot and a selected catalogue."""
    from dataclasses import replace

    import tiktoken
    from src.core.config import settings
    from src.domains.agents.registry.value_contracts import SemanticFieldRole
    from src.domains.agents.semantic.expansion_service import (
        generate_semantic_dependencies_for_prompt,
    )
    from src.domains.agents.services.smart_catalogue_service import SmartCatalogueService

    result: dict[str, object] = {}
    os.environ.setdefault("TIKTOKEN_CACHE_DIR", str(ROOT / ".tmp/tiktoken"))
    encoding = tiktoken.get_encoding(settings.token_encoding_name)

    def tokens(value: str) -> int:
        return len(encoding.encode(value, disallowed_special=()))

    result["encoding"] = encoding.name
    service = SmartCatalogueService(registry)
    menu = {
        "contact_mail": (["contact", "email"], ["get_contacts_tool", "send_email_tool"]),
        "event_weather": (
            ["event", "weather"],
            ["get_events_tool", "get_weather_forecast_tool"],
        ),
        "gallery": (
            ["setting"],
            ["get_lia_generated_gallery_tool", "update_lia_generated_asset_retention_tool"],
        ),
        "sms": (["sms"], ["search_sms_tool", "get_sms_tool", "reply_sms_tool"]),
    }
    prompts = {}
    for case, (domains, names) in menu.items():
        subset = [by_name[n] for n in names]
        wide = generate_semantic_dependencies_for_prompt(domains)
        narrow = generate_semantic_dependencies_for_prompt(domains, manifests=subset)
        react = generate_semantic_dependencies_for_prompt(domains, False, manifests=subset)
        compact = json.dumps(
            [service._manifest_to_dict(m) for m in subset],
            ensure_ascii=False,
            separators=(",", ":"),
        )
        prompts[case] = {
            "domains": domains,
            "tools": names,
            "pipeline_wide_section": tokens(wide),
            "pipeline_selected_section": tokens(narrow),
            "react_selected_section": tokens(react),
            "compact_manifest_json": tokens(compact),
            "outside_selection_mentioned_in_wide_section": sorted(
                m.name
                for m in offered
                if m.name not in names
                and re.search(r"(?<!\w)" + re.escape(m.name) + r"(?!\w)", wide)
            ),
        }
    result["section_tokens"] = prompts
    # A counterfactual changes one private copy of a declaration; the original stays intact.
    event = by_name["get_events_tool"]
    event_role = SemanticFieldRole(
        role="location", entity_types=("CalendarEvent",), predicates=("location",)
    )
    variant = replace(
        event,
        outputs=[
            replace(f, semantic_role=event_role) if f.path == "events[].location" else f
            for f in event.outputs
        ],
    )

    def manifest_tokens(m: ToolManifest) -> int:
        return tokens(
            json.dumps(service._manifest_to_dict(m), ensure_ascii=False, separators=(",", ":"))
        )

    result["single_event_role_compact_tokens"] = [
        manifest_tokens(event),
        manifest_tokens(variant),
    ]
    return result


async def scenarios(
    registry: AgentRegistry, manifests: Sequence[ToolManifest]
) -> dict[str, object]:
    """Exercise real readers with public schemas and synthetic identities, without invoking actions."""
    from dataclasses import replace

    from src.core.config import settings
    from src.core.context import request_tool_manifests_ctx
    from src.domains.agents.semantic.expansion_service import (
        generate_jinja2_suggestions,
        get_expansion_service,
    )
    from src.domains.agents.semantic.manifest_semantics import (
        parameter_semantic_types,
        required_parameter_type_options,
    )
    from src.domains.agents.semantic.registry_value_bindings import registry_source_observations
    from src.domains.agents.semantic.semantic_type import SemanticType, TypeCategory
    from src.domains.agents.semantic.type_registry import TypeRegistry
    from src.domains.agents.services.analysis.semantic_expansion import _required_semantic_types
    from src.domains.agents.services.catalogue.closure import catalogue_source_gaps
    from src.domains.agents.services.planner.semantic_contracts import semantic_role_dict
    from src.domains.agents.tools.connector_requirements import unserved_category_tools

    by_name = {m.name: m for m in manifests}
    offered = registry.list_tool_manifests()
    result: dict[str, object] = {}
    token = request_tool_manifests_ctx.set(offered)
    try:
        result.update(read_policies(offered, by_name))

        reminder = by_name["list_reminders_tool"]
        snapshot = request_tool_manifests_ctx.set([reminder])
        try:
            potential = _required_semantic_types(["reminder"])
            result["optional_expansion"] = {
                "required_inputs": [p.name for p in reminder.parameters if p.required],
                "types_read_for_expansion": sorted(potential),
                "with_event_evidence": await get_expansion_service().expand_domains_evidence_driven(
                    domains=["reminder"],
                    evidence_entities={"CalendarEvent"},
                    required_semantic_types=potential,
                    max_added_domains=settings.semantic_expansion_max_added_domains,
                    query="",
                ),
            }
        finally:
            request_tool_manifests_ctx.reset(snapshot)

        consumer = by_name["get_email_attachment_tool"]
        mail = by_name["get_emails_tool"]
        category = unserved_category_tools([])[mail.name]
        unavailable = replace(mail, unserved_category=category)
        pools = {"absent": [], "available": [mail], "known_unserved": [unavailable]}
        result["mail_source_gaps"] = {
            label: {k: sorted(v) for k, v in catalogue_source_gaps([consumer, *pool], pool).items()}
            for label, pool in pools.items()
        }
        get_sms = by_name["get_sms_tool"]
        req = get_sms.parameters[0]
        source = {"source": "search_sms_tool"}
        result["sms_nested_id"] = {
            "consumed": sorted(parameter_semantic_types(req)),
            "required_groups": [sorted(group) for group in required_parameter_type_options(req)],
            "object_hints": generate_jinja2_suggestions(
                get_sms.name, "request", ["source"], step_tool_mapping=source
            ),
            "leaf_hints": generate_jinja2_suggestions(
                get_sms.name, "request.message_id", ["source"], step_tool_mapping=source
            ),
            "flat_reply_hints": generate_jinja2_suggestions(
                "reply_sms_tool", "message_id", ["source"], step_tool_mapping=source
            ),
        }
        items = {
            "event_a": {
                "type": "EVENT",
                "id": "event_a",
                "payload": {"location": "Nancy"},
                "meta": {"tool_name": "get_events_tool"},
            },
            "contact_a": {
                "type": "CONTACT",
                "id": "contact_a",
                "payload": {"addresses": [{"formattedValue": "Nancy"}]},
                "meta": {"tool_name": "get_contacts_tool"},
            },
        }
        target = by_name["get_current_weather_tool"].parameters[0]
        assert target.semantic_role is not None, "Fixture requires the native weather location role"
        result["observations"] = {
            "admitted_pairs": target.semantic_role.entity_predicates,
            "planner_role_keys": sorted(semantic_role_dict(target.semantic_role)),
            "canonical_paths": sorted(registry_source_observations(items, "fixture")),
            "event_suggestions": generate_jinja2_suggestions(
                "get_current_weather_tool",
                "location",
                ["event"],
                step_tool_mapping={"event": "get_events_tool"},
            ),
        }
        isolated = TypeRegistry()
        t = SemanticType("fixture", TypeCategory.CONTENT, source_domains=["before"])
        isolated.register(t)
        stored_type = isolated.get("fixture")
        assert stored_type is not None, "Registration must make the fixture readable"
        stored_type.source_domains.append("after")
        result["isolated_ontology"] = {
            "domain_in_get_all": "after" in isolated.get_all()[0].source_domains,
            "indexed_for_domain": "fixture" in isolated.get_by_domain("after"),
        }
        result.update(prompt_counts(registry, offered, by_name))
    finally:
        request_tool_manifests_ctx.reset(token)
    return result


def signature_differences(
    registry: AgentRegistry,
    manifests: Sequence[ToolManifest],
    callables: set[str],
) -> dict[str, dict[str, list[str]]]:
    """Compare parameter names and requiredness at the planner and callable boundaries."""
    from langchain_core.utils.function_calling import convert_to_openai_tool

    deltas = {}
    for m in manifests:
        if m.name not in callables:
            continue
        instance = registry.get_tool_instance(m.name)
        assert instance is not None, f"Registered callable missing for {m.name}"
        schema = convert_to_openai_tool(instance)["function"]["parameters"]
        declared = {p.name for p in m.parameters}
        actual = set(schema.get("properties", {}))
        req_actual = set(schema.get("required", []))
        req_manifest = {p.name for p in m.parameters if p.required}
        differences = {
            "manifest_only": sorted(declared - actual),
            "callable_only": sorted(actual - declared),
            "required_only_in_manifest": sorted((req_manifest - req_actual) & actual),
            "required_only_in_callable": sorted((req_actual - req_manifest) & declared),
        }
        if any(differences.values()):
            deltas[m.name] = differences
    return deltas


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", choices=("on", "off"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(exist_ok=True, parents=True)
    sys.path.insert(0, str(API))
    sys.addaudithook(offline)
    load_dotenv(API / ".env.test", override=True)
    os.environ["OTEL_SDK_DISABLED"] = "true"
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.CRITICAL))

    from src.core.config import settings

    for flag in FLAGS:
        setattr(settings, flag, args.profile == "on")

    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.agents.registry.catalogue_loader import initialize_catalogue
    from src.domains.agents.registry.semantic_inventory import collect_static_manifests

    registry = AgentRegistry()
    # Boot before the offline scanner imports modules. The latter can register
    # decorated tools through imports, even when the boot flags are off.
    initialize_catalogue(registry)
    loaded = {m.name for m in registry.list_tool_manifests()}
    callables = set(registry.list_tool_instances())
    static = collect_static_manifests()
    names = {m.name for m in static}
    summary = {
        "profile": args.profile,
        "flags": FLAGS,
        "static": len(names),
        "boot": len(loaded),
        "instances": len(callables),
        "boot_only": sorted(loaded - names),
        "static_only": sorted(names - loaded),
        "manifest_without_instance": sorted(loaded - callables),
        "instance_without_manifest": sorted(callables - loaded),
    }
    if args.profile == "off":
        save_json(out, "registration-off.json", summary)
        return

    from src.domains.agents.context.registry import ContextTypeRegistry
    from src.domains.agents.data_registry.models import RegistryItemType
    from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
    from src.domains.agents.semantic.expansion_service import (
        EVIDENCE_ENTITY_TYPE_BY_DOMAIN,
        collect_manifest_output_providers,
        collect_manifest_param_consumers,
        get_expansion_service,
    )
    from src.domains.agents.semantic.registry_value_bindings import _ENTITY_TYPES

    summary["parameter_name_or_required_differences"] = signature_differences(
        registry, static, callables
    )
    save_json(out, "registration-on.json", summary)
    census = count_contracts(static, out / "fields.csv")
    tool_surfaces(static, loaded, out)
    census["application_read_projections"] = public_reads(static, out)
    ontology = get_expansion_service().registry
    provider_domains = collect_manifest_output_providers(static)
    consumer_tools = collect_manifest_param_consumers(static)
    census["ontology"] = {
        t.name: {
            "parent": t.parent,
            "category": t.category.value,
            "properties": t.properties,
            "related": t.related_types,
            "broader": t.broader_types,
            "narrower": t.narrower_types,
            "children": t.children,
            "source_domains": t.source_domains,
            "used_in_tools": t.used_in_tools,
            "declared_producer_domains_outside_source_domains": sorted(
                provider_domains.get(t.name, set()).difference(t.source_domains)
            ),
            "declared_consumers_outside_used_in_tools": sorted(
                consumer_tools.get(t.name, set()).difference(t.used_in_tools)
            ),
            "editorial_tool_names_outside_inventory": sorted(set(t.used_in_tools) - names),
            "uri": t.uri,
            "format_pattern": t.format_pattern,
            "validation_rules": t.validation_rules,
        }
        for t in ontology.get_all()
    }
    census["ontology_errors"] = ontology.validate_hierarchy()
    census["taxonomy"] = {
        domain: {
            "related_domains": cfg.related_domains,
            "result_key": cfg.result_key,
            "agent_names": cfg.agent_names,
            "routable": cfg.is_routable,
        }
        for domain, cfg in DOMAIN_REGISTRY.items()
    }
    contexts = {}
    for key in sorted(ContextTypeRegistry.list_all()):
        d = ContextTypeRegistry.get_definition(key)
        contexts[key] = {
            "primary": d.primary_id_field,
            "display": d.display_name_field,
            "references": d.reference_fields,
            "content_references": d.content_reference_fields,
            "candidate_fields": d.candidate_fields,
            "guarded": d.read_guard is not None,
            "model": d.item_schema.__name__ if d.item_schema else None,
            "model_fields": sorted(d.item_schema.model_fields) if d.item_schema else [],
        }
    census["contexts"] = contexts
    census["evidence_by_domain"] = EVIDENCE_ENTITY_TYPE_BY_DOMAIN
    census["observation_entity_by_item_kind"] = _ENTITY_TYPES
    web = (ROOT / "apps/web/src/types/chat.ts").read_text(encoding="utf-8")
    web_union = web.split("export type RegistryItemType =", 1)[1].split(";", 1)[0]
    census["backend_item_kinds"] = sorted(x.value for x in RegistryItemType)
    census["web_item_kinds"] = sorted(re.findall(r"'([A-Z_]+)'", web_union))
    save_json(out, "contracts.json", census)
    save_json(out, "scenarios.json", await scenarios(registry, static))


if __name__ == "__main__":
    asyncio.run(main())
