"""Join native manifests and independently declared public application schemas."""

import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Literal

from pydantic import BaseModel

from src.domains.agents.registry.catalogue import ParameterConstraint, ParameterSchema, ToolManifest
from src.domains.agents.registry.semantic_schema_inventory import (
    SchemaField,
    fingerprint,
    schema_fields,
    with_semantic_annotations,
)
from src.domains.agents.registry.value_contracts import (
    SemanticContractError,
    SemanticDisposition,
    SemanticFieldRole,
    semantic_role_from_value,
)


@dataclass(frozen=True)
class PublicModelContract:
    """An independently declared public input or READ projection."""

    tool: str
    direction: Literal["input", "output"]
    model: type[BaseModel]
    prefix: str = ""
    bind_manifest: bool = False


@dataclass(frozen=True)
class SemanticField:
    """A value's identity includes the public phase and schema alternative."""

    tool: str
    direction: str
    phase: str
    field: SchemaField

    @property
    def key(self) -> str:
        # JSON avoids collisions between user-controlled punctuation in paths.
        return json.dumps(
            [self.tool, self.direction, self.phase, self.field.path, self.field.branch],
            separators=(",", ":"),
        )

    @property
    def fingerprint(self) -> str:
        return fingerprint({"phase": self.phase, "field": self.field.fingerprint})


def _parameter_schema(parameter: ParameterSchema, tool: str) -> dict[str, object]:
    schema = dict(parameter.schema or {"type": parameter.type})
    schema["manifest_required"] = parameter.required
    schema["manifest_type"] = parameter.type
    schema["manifest_constraints"] = sorted(
        (_constraint_contract(item) for item in parameter.constraints), key=fingerprint
    )
    try:
        _annotations(
            schema, parameter.semantic_type, parameter.semantic_disposition, parameter.semantic_role
        )
    except SemanticContractError as exc:
        raise SemanticContractError(f"{tool}:input:request:{parameter.name}: {exc}") from exc
    return schema


def _constraint_contract(constraint: ParameterConstraint) -> dict[str, object]:
    value: object = constraint.value
    if constraint.kind == "enum" and isinstance(value, (list, tuple)):
        value = sorted(value, key=fingerprint)
    return {"kind": constraint.kind, "value": value}


def _annotations(
    schema: dict[str, object],
    annotation: str | None,
    disposition: SemanticDisposition | None,
    role: SemanticFieldRole | None,
) -> None:
    declared: dict[str, object] = {}
    if annotation:
        declared["x-semantic-type"] = annotation
    # Dataclasses are serialized at the boundary without importing semantic services.
    if disposition is not None:
        declared["x-semantic-disposition"] = asdict(disposition)
    if role is not None:
        declared["x-semantic-role"] = asdict(role)
    schema.update(with_semantic_annotations(schema, declared))


def manifest_fields(manifests: Iterable[ToolManifest]) -> tuple[SemanticField, ...]:
    """Inventory manifests without granting a parent annotation to a child."""
    rows: list[SemanticField] = []
    for manifest in manifests:
        for parameter in manifest.parameters:
            rows.extend(
                SemanticField(manifest.name, "input", "request", field)
                for field in _fields_at(
                    _parameter_schema(parameter, manifest.name),
                    parameter.name,
                    manifest.name,
                    "input",
                    "request",
                )
            )
        for output in manifest.outputs:
            schema: dict[str, object] = {
                "type": output.type,
                "nullable": output.nullable,
            }
            _annotations(
                schema,
                output.semantic_type,
                output.semantic_disposition,
                output.semantic_role,
            )
            rows.extend(
                SemanticField(manifest.name, "output", "public", field)
                for field in _fields_at(schema, output.path, manifest.name, "output", "public")
            )
    return tuple(rows)


def _fields_at(
    schema: object, path: str, tool: str, direction: str, phase: str
) -> tuple[SchemaField, ...]:
    try:
        return schema_fields(schema, path=path)
    except SemanticContractError as exc:
        raise SemanticContractError(f"{tool}:{direction}:{phase}:{path or '$'}: {exc}") from exc


def public_model_fields(
    contracts: Iterable[PublicModelContract], manifests: Iterable[ToolManifest]
) -> tuple[SemanticField, ...]:
    """Read whole public models; ACTION outcome models are never passed here."""
    declarations = {
        (row.tool, row.direction, row.field.path, row.field.branch): row.field
        for row in manifest_fields(manifests)
    }
    rows: list[SemanticField] = []
    for contract in contracts:
        mode: Literal["validation", "serialization"] = (
            "validation" if contract.direction == "input" else "serialization"
        )
        schema = contract.model.model_json_schema(mode=mode)
        phase = "read_projection" if contract.direction == "output" else "input_model"
        for field in _fields_at(schema, contract.prefix, contract.tool, contract.direction, phase):
            declaration = None
            if contract.bind_manifest:
                identity = (contract.tool, contract.direction, field.path, field.branch)
                declaration = declarations.get(identity) or declarations.get((*identity[:3], ()))
            combined = dict(field.contract)
            if declaration:
                for key in (
                    "x-semantic-type",
                    "x-semantic-disposition",
                    "x-semantic-role",
                ):
                    if key in declaration.contract:
                        if key in combined and fingerprint(combined[key]) != fingerprint(
                            declaration.contract[key]
                        ):
                            raise SemanticContractError(
                                f"Conflicting public semantic annotations: {contract.tool}:{field.path}"
                            )
                        combined.setdefault(key, declaration.contract[key])
            public_field = SchemaField(field.path, field.branch, combined, field.ancestry)
            rows.append(SemanticField(contract.tool, contract.direction, phase, public_field))
    return tuple(rows)


def unknown_annotations(rows: Iterable[SemanticField], known_types: set[str]) -> list[str]:
    """Reject unknown nested annotations even when a sibling is registered."""
    errors: list[str] = []
    for row in rows:
        annotation = row.field.semantic_type
        if annotation and annotation not in known_types:
            errors.append(f"{row.key}: {annotation}")
        try:
            role_types = _role_types(row.field.contract.get("x-semantic-role"))
        except SemanticContractError as exc:
            raise SemanticContractError(f"{row.key}: {exc}") from exc
        errors.extend(f"{row.key}: {name}" for name in role_types - known_types)
    return sorted(set(errors))


def _role_types(value: object) -> set[str]:
    role = semantic_role_from_value(value)
    if role is None:
        return set()
    return {
        *role.entity_types,
        *role.accepted_types,
        *(entity for entity, _ in role.entity_predicates),
    }


def semantic_debt(rows: Iterable[SemanticField]) -> dict[str, str]:
    """Freeze only unclassified positions, never a count or a name wildcard."""
    debt: dict[str, str] = {}
    seen: dict[str, str] = {}
    for row in rows:
        digest = row.fingerprint
        if row.key in seen and seen[row.key] != digest:
            raise SemanticContractError("Conflicting semantic field identity")
        seen[row.key] = digest
        if not row.field.classified:
            debt[row.key] = digest
    return dict(sorted(debt.items()))


def compare_debt(
    current: dict[str, str], baseline: dict[str, str], *, update: bool = False
) -> list[str]:
    """Refuse new/changed debt, and require obsolete exemptions to be removed."""
    errors = [f"new: {key}" for key in current.keys() - baseline.keys()]
    errors.extend(
        f"changed: {key}"
        for key in current.keys() & baseline.keys()
        if current[key] != baseline[key]
    )
    if not update:
        errors.extend(f"stale: {key}" for key in baseline.keys() - current.keys())
    return sorted(errors)
