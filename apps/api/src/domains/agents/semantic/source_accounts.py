"""Revalidate selected external source accounts without opening provider clients."""

from collections.abc import Mapping
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from src.core.content_source import ContentSourceIdentity
from src.core.exceptions import AuthorizationError
from src.domains.agents.semantic.manifest_semantics import available_manifest
from src.domains.agents.semantic.proof_state import SemanticReadProof
from src.domains.agents.semantic.value_bindings import BindingScope
from src.domains.connectors import discussion_authority
from src.domains.connectors.models import ConnectorType


async def _identity_current(identity: ContentSourceIdentity, account: str | None) -> bool:
    if not identity.binding or identity.owner != account:
        return False
    try:
        scope = await discussion_authority.read_connector_scope(
            UUID(identity.owner),
            ConnectorType(identity.provider),
            category=identity.category,
            require_entitlements=True,
        )
    except AuthorizationError, SQLAlchemyError, OSError, TimeoutError, ValueError:
        return False
    return scope.split(":")[1] == identity.binding


async def invalid_source_accounts(
    refs: set[str], proofs: Mapping[str, object], scope: BindingScope
) -> set[str]:
    """Check each unique native account once; a required but absent identity is refused."""
    invalid: set[str] = set()
    checked: dict[ContentSourceIdentity, bool] = {}
    for ref in refs:
        source = scope[2].get(ref)
        if source is None or source.status != "present":
            continue
        try:
            proof = SemanticReadProof.model_validate(proofs.get(source.entity_ref or ""))
        except ValidationError:
            invalid.add(ref)
            continue
        manifest = available_manifest(proof.source_tool)
        if (
            manifest is None
            or manifest.mcp_origin is not None
            or not manifest.permissions.required_scopes
        ):
            continue
        if not proof.connector_sources:
            invalid.add(ref)
        for identity in proof.connector_sources:
            if identity not in checked:
                checked[identity] = await _identity_current(identity, scope[1])
            if not checked[identity]:
                invalid.add(ref)
    return invalid
