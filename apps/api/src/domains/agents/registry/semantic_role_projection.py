"""Publish native roles from the explicitly offered manifest, without replacing models."""

from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.registry.schema_projection import model_schema
from src.domains.agents.registry.semantic_field_inventory import manifest_fields
from src.domains.agents.registry.semantic_schema_inventory import (
    object_mapping,
    schema_fields,
    with_semantic_annotations,
)
from src.domains.agents.registry.value_contracts import (
    SemanticContractError,
    semantic_role_dict,
    semantic_role_from_value,
)


def native_role_schema(
    schema: dict[str, object], manifest: ToolManifest | None
) -> dict[str, object]:
    """Project an actual public schema with the manifest's explicit root-field roles.

    Nested callable annotations remain in their native schema positions. The
    catalogue guard refuses any manifest-only nested role this projection cannot
    publish exactly. No alias, branch, private field or model class is invented.
    """
    result = model_schema(schema)
    if manifest is None or manifest.mcp_origin is not None:
        return result
    properties = object_mapping(result.get("properties", {}))
    for parameter in manifest.parameters:
        if parameter.semantic_role is None:
            continue
        if parameter.name not in properties:
            raise SemanticContractError(
                f"Unpublished native role position: {manifest.name}:input:{parameter.name}"
            )
        properties[parameter.name] = with_semantic_annotations(
            object_mapping(properties[parameter.name]),
            {"x-semantic-role": semantic_role_dict(parameter.semantic_role)},
        )
    if properties:
        result["properties"] = properties
    return result


def role_publication_errors(manifest: ToolManifest, published: dict[str, object]) -> list[str]:
    """Refuse a declaration whose exact schema position loses its role at publication."""
    actual = {
        (field.path, field.branch): semantic_role_from_value(field.contract["x-semantic-role"])
        for field in schema_fields(published)
        if "x-semantic-role" in field.contract
    }
    return [
        f"Unpublished native role: {manifest.name}:input:{row.field.path}:{row.field.branch}"
        for row in manifest_fields([manifest])
        if row.direction == "input"
        and "x-semantic-role" in row.field.contract
        and actual.get((row.field.path, row.field.branch))
        != semantic_role_from_value(row.field.contract["x-semantic-role"])
    ]
