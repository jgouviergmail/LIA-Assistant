#!/usr/bin/env python3
"""Measure native semantic contracts without a database, network or MCP call.

Run with the API interpreter from the repository root:
    apps/api/.venv/Scripts/python.exe scripts/audit/semantic_contracts.py --output report.json

The report includes every optional/split native manifest, untyped fields and
producer/consumer paths. Dynamic MCP coverage depends on each server's declared
schema and is verified separately by the MCP contract tests.
"""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import nullcontext
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.domains.agents.registry.agent_registry import AgentRegistry
    from src.domains.agents.registry.catalogue import ToolManifest
    from src.domains.agents.registry.semantic_field_inventory import SemanticField
    from src.domains.agents.semantic.type_registry import TypeRegistry

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "apps" / "api"))
sys.path.insert(0, str(REPO_ROOT))

DEBT_PATH = Path(__file__).with_name("semantic_debt.json")


def contract_fields(
    registry: AgentRegistry, manifests: list[ToolManifest]
) -> tuple[SemanticField, ...]:
    """Read public application contracts independently from manifest outputs."""
    from src.domains.agents.application.operation_spec import OperationKind
    from src.domains.agents.application.registry import APPLICATION_OPERATIONS
    from src.domains.agents.registry.semantic_callable_inventory import (
        collect_callable_fields,
    )
    from src.domains.agents.registry.semantic_field_inventory import (
        PublicModelContract,
        manifest_fields,
        public_model_fields,
    )

    contracts = []
    for operation in APPLICATION_OPERATIONS.all():
        if operation.kind == OperationKind.READ:
            contracts.append(
                PublicModelContract(
                    operation.tool_name, "output", operation.output_model
                )
            )
    return (
        *manifest_fields(manifests),
        *public_model_fields(contracts, manifests),
        *collect_callable_fields(registry, manifests),
    )


def contract_inventory() -> tuple[tuple[SemanticField, ...], tuple[str, ...]]:
    """Share one canonical registration snapshot across semantic and native guards."""
    from scripts.audit.semantic_bootstrap import native_registry

    registry = native_registry()
    from src.domains.agents.registry.domain_taxonomy import DOMAIN_REGISTRY
    from src.domains.agents.registry.native_call_contracts import native_contract_errors
    from src.domains.agents.registry.semantic_inventory import collect_static_manifests
    from src.domains.agents.semantic.core_types import load_core_types
    from src.domains.agents.semantic.registry_integrity import registry_reference_errors
    from src.domains.agents.semantic.type_registry import TypeRegistry

    manifests = collect_static_manifests()
    ontology = TypeRegistry()
    load_core_types(ontology)
    errors = registry_reference_errors(
        ontology, DOMAIN_REGISTRY, {manifest.name for manifest in manifests}
    )
    return contract_fields(registry, manifests), (
        *native_contract_errors(registry, manifests),
        *errors,
    )


def check_contracts(baseline_path: Path, *, update: bool = False) -> dict[str, object]:
    """Check or shrink exact debt; a changed/new gap always refuses the write."""
    from scripts.audit.semantic_debt import read_debt, update_lock, write_debt

    from src.domains.agents.registry.semantic_field_inventory import (
        compare_debt,
        semantic_debt,
    )
    from src.domains.agents.semantic.core_types import load_core_types
    from src.domains.agents.semantic.registry_integrity import role_relation_errors
    from src.domains.agents.semantic.type_registry import TypeRegistry

    rows, native_errors = contract_inventory()
    if not rows:
        raise ValueError("Semantic inventory is empty")
    registry = TypeRegistry()
    load_core_types(registry)
    current = semantic_debt(rows)
    errors = role_relation_errors(registry, rows)
    errors.extend(native_errors)
    errors.extend(registry.validate_hierarchy())
    with update_lock(baseline_path) if update else nullcontext() as owner:
        baseline = read_debt(baseline_path)
        errors.extend(compare_debt(current, baseline, update=update))
        if update and not errors:
            if owner is not None:
                owner.assert_current()
            write_debt(baseline_path, current)
    return {
        "fields": len(rows),
        "debt": len(current),
        "removed": (
            len(baseline.keys() - current.keys()) if update and not errors else 0
        ),
        "errors": errors,
    }


def ontology_stats(registry: TypeRegistry, used_types: set[str]) -> dict[str, int]:
    """Measure ontology declarations independently from tool-field coverage."""
    registered = {type_def.name for type_def in registry.get_all()}
    return {
        "ontology_types": len(registry),
        "ontology_properties": sum(
            len(type_def.properties) for type_def in registry.get_all()
        ),
        "annotated_ontology_types": len(used_types & registered),
    }


def inventory() -> dict[str, object]:
    """Return counts plus reviewable field-level provenance, never guessed types."""
    from src.domains.agents.registry.domain_taxonomy import home_domain
    from src.domains.agents.registry.semantic_field_inventory import (
        manifest_fields,
        unknown_annotations,
    )
    from src.domains.agents.registry.semantic_inventory import collect_static_manifests
    from src.domains.agents.semantic.core_types import load_core_types
    from src.domains.agents.semantic.manifest_semantics import parameter_semantic_types
    from src.domains.agents.semantic.type_registry import TypeRegistry

    manifests = collect_static_manifests()
    registry = TypeRegistry()
    load_core_types(registry)
    rows: list[dict[str, object]] = []
    domains: dict[str, dict[str, int]] = {}
    producers: dict[str, list[str]] = {}
    consumers: dict[str, list[str]] = {}
    unknown: list[str] = []
    for manifest in manifests:
        domain = home_domain(manifest.agent)
        counts = domains.setdefault(
            domain,
            {
                "tools": 0,
                "parameters": 0,
                "typed_parameters": 0,
                "outputs": 0,
                "typed_outputs": 0,
            },
        )
        counts["tools"] += 1
        entries = [
            (
                "parameter",
                field.name,
                field.type,
                field.semantic_type,
                parameter_semantic_types(field),
            )
            for field in manifest.parameters
        ] + [
            (
                "output",
                field.path,
                field.type,
                field.semantic_type,
                {field.semantic_type} if field.semantic_type else set(),
            )
            for field in manifest.outputs
        ]
        for kind, name, json_type, semantic_type, types in entries:
            plural = "parameters" if kind == "parameter" else "outputs"
            counts[plural] += 1
            counts[f"typed_{plural}"] += bool(semantic_type)
            reference = f"{manifest.name}:{name}"
            for type_name in sorted(types):
                index = consumers if kind == "parameter" else producers
                index.setdefault(type_name, []).append(reference)
                if type_name not in registry:
                    unknown.append(f"{reference}: {type_name}")
            rows.append(
                {
                    "tool": manifest.name,
                    "domain": domain,
                    "kind": kind,
                    "field": name,
                    "json_type": json_type,
                    "semantic_type": semantic_type,
                    "nested_types": sorted(types),
                }
            )
    totals = {
        key: sum(counts[key] for counts in domains.values())
        for key in (
            "tools",
            "parameters",
            "typed_parameters",
            "outputs",
            "typed_outputs",
        )
    }
    return {
        "scope": "all declared native manifests; MCP is discovered per request",
        "totals": totals,
        "domains": dict(sorted(domains.items())),
        **ontology_stats(registry, producers.keys() | consumers.keys()),
        "ontology_errors": registry.validate_hierarchy(),
        "unknown_annotations": sorted(
            set(unknown)
            | set(
                unknown_annotations(
                    manifest_fields(manifests),
                    {item.name for item in registry.get_all()},
                )
            )
        ),
        "types": {
            name: {
                "producers": producers.get(name, []),
                "consumers": consumers.get(name, []),
            }
            for name in sorted(producers.keys() | consumers.keys())
        },
        "fields": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Save the full JSON inventory")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Refuse new, changed or stale semantic debt",
    )
    parser.add_argument(
        "--update-debt",
        action="store_true",
        help="Remove resolved debt only; refuse additions",
    )
    parser.add_argument(
        "--baseline", type=Path, default=DEBT_PATH, help="Exact inherited debt file"
    )
    args = parser.parse_args()
    from scripts.audit.semantic_bootstrap import canonicalize_settings

    try:
        canonicalize_settings()
    except (ValueError, RuntimeError, OSError):
        print(
            json.dumps(
                {
                    "error": "bootstrap_failed",
                    "message": "Canonical semantic configuration could not be initialized",
                }
            )
        )
        return 1
    from src.domains.agents.registry.value_contracts import SemanticContractError

    if args.check or args.update_debt:
        try:
            checked = check_contracts(args.baseline, update=args.update_debt)
        except SemanticContractError as exc:
            print(json.dumps({"error": "invalid_contract", "message": str(exc)}))
            return 1
        except FileExistsError:
            print(
                json.dumps(
                    {
                        "error": "update_locked",
                        "message": "Another updater owns the debt lock; verify its process before removing a crashed owner's lock",
                    }
                )
            )
            return 1
        except (ValueError, RuntimeError, OSError) as exc:
            # Code-owned diagnostics (an empty inventory, a malformed debt file): the
            # audit reads no account data, so CI may print what stopped it.
            print(
                json.dumps(
                    {
                        "error": type(exc).__name__,
                        "message": f"Semantic contract check could not complete: {exc}",
                    }
                )
            )
            return 1
        print(json.dumps(checked, indent=2))
        return int(bool(checked["errors"]))
    report = inventory()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(
            json.dumps(
                {
                    key: report[key]
                    for key in (
                        "totals",
                        "ontology_types",
                        "ontology_properties",
                        "annotated_ontology_types",
                        "ontology_errors",
                        "unknown_annotations",
                    )
                },
                indent=2,
            )
        )
    else:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(bool(report["ontology_errors"] or report["unknown_annotations"]))


if __name__ == "__main__":
    raise SystemExit(main())
