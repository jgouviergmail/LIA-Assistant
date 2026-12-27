"""The provider source shown by a draft, immutable across editing and confirmation."""

from collections.abc import Mapping
from copy import deepcopy
from typing import Final

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from src.core.content_source import content_source_binding
from src.domains.connectors.models import ConnectorType

SOURCE_TARGET_FIELD: Final = "source_target"
SOURCE_DEPENDENCIES_FIELD: Final = "source_dependencies"


class SourceTargetChangedError(ValueError):
    """The source shown cannot be proven: a new preview is required before acting."""


def require_source_record(record: Mapping[str, object], identity_field: str, item_id: str) -> None:
    """Require a read to identify the exact record requested before approving or acting.

    Args:
        record: The normalized response of the provider read.
        identity_field: The canonical identity field in that response.
        item_id: The exact record the read requested.

    Raises:
        SourceTargetChangedError: The response does not prove that record's identity.
    """
    if not item_id or record.get(identity_field) != item_id:
        raise SourceTargetChangedError("The source record cannot be verified.")


class SourceDestination(BaseModel):
    """A real account/container destination, without an invented existing item."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: ConnectorType = Field(description="The provider that answered the preview")
    source_binding: str = Field(
        pattern=r"^[0-9a-f]{64}$", strict=True, description="Opaque credential scope"
    )
    container_id: str | None = Field(
        default=None, min_length=1, strict=True, description="Its resolved container"
    )


class SourceTarget(SourceDestination):
    """An existing record within the server-captured source the person was shown."""

    item_id: str = Field(min_length=1, strict=True, description="The record read at preview time")


_SOURCE_PROOF: Final = TypeAdapter(SourceTarget | SourceDestination)


def captured_source_provider(content: Mapping[str, object]) -> ConnectorType:
    """Name an unavailable connection only from a valid stored preview proof.

    Args:
        content: The server-stored draft whose source is no longer available.

    Returns:
        The provider that was actually captured, solely for a refusal's identity.

    Raises:
        SourceTargetChangedError: A historical or invalid proof requires a new preview.
    """
    try:
        return _SOURCE_PROOF.validate_python(content.get(SOURCE_TARGET_FIELD)).provider
    except ValidationError as error:
        raise SourceTargetChangedError("Preview this source again before confirming.") from error


class SourceDestinationFields(BaseModel):
    """Historical creation cards remain readable; execution requires their real destination."""

    source_target: SourceDestination | None = Field(
        default=None,
        description="Server-captured destination; absent historical proof requires preview",
    )


class SourceTargetFields(BaseModel):
    """Historical cards remain readable; mutation requires a proven source."""

    source_target: SourceTarget | None = Field(
        default=None, description="Server-captured source; a legacy card must be previewed again"
    )


class SourceDependenciesFields(BaseModel):
    """Additional external records an act reaches besides its primary destination."""

    source_dependencies: list[SourceTarget] = Field(
        default_factory=list, description="Server-captured sources of additional selected records"
    )


def capture_source_destination(
    client: object, provider: ConnectorType, *, container_id: str | None = None
) -> SourceDestination:
    """Capture the actual destination without manufacturing a record identity."""
    try:
        return SourceDestination(
            provider=provider,
            source_binding=content_source_binding(client),
            container_id=container_id,
        )
    except ValidationError as error:
        raise SourceTargetChangedError("The preview source cannot be verified.") from error


def capture_source_target(
    client: object,
    provider: ConnectorType,
    *,
    item_id: str,
    container_id: str | None = None,
) -> SourceTarget:
    """Use the canonical credential fingerprint, without retaining credentials or user text."""
    try:
        return SourceTarget(
            provider=provider,
            source_binding=content_source_binding(client),
            item_id=item_id,
            container_id=container_id,
        )
    except ValidationError as error:
        raise SourceTargetChangedError("The preview source cannot be verified.") from error


def _require_same_source(
    target: SourceDestination,
    client: object,
    provider: ConnectorType,
    container_id: object,
) -> None:
    if (
        target.provider != provider
        or target.source_binding != content_source_binding(client)
        or target.container_id != container_id
    ):
        raise SourceTargetChangedError("The source changed. Read this item again.")


def confirmed_source_destination(
    content: Mapping[str, object],
    client: object,
    provider: ConnectorType,
    *,
    container_id: object = None,
) -> SourceDestination:
    """Require the same account and real destination before creating or changing settings."""
    try:
        target = SourceDestination.model_validate(content.get(SOURCE_TARGET_FIELD))
    except ValidationError as error:
        raise SourceTargetChangedError(
            "Preview this destination again before confirming."
        ) from error
    _require_same_source(target, client, provider, container_id)
    return target


def confirmed_source_target(
    content: Mapping[str, object],
    client: object,
    provider: ConnectorType,
    *,
    item_id: object,
    container_id: object = None,
) -> SourceTarget:
    """Require the preview's exact source and address before any confirmed mutation."""
    try:
        target = SourceTarget.model_validate(content.get(SOURCE_TARGET_FIELD))
    except ValidationError as error:
        raise SourceTargetChangedError(
            "Read this item again before confirming a change."
        ) from error
    _require_same_source(target, client, provider, container_id)
    if target.item_id != item_id:
        raise SourceTargetChangedError("The source changed. Read this item again.")
    return target


def confirmed_source_dependency(
    content: Mapping[str, object],
    client: object,
    provider: ConnectorType,
    *,
    item_id: str,
    container_id: str | None = None,
) -> SourceTarget:
    """Require one exact captured dependency, checked against the client reading its bytes."""
    values = content.get(SOURCE_DEPENDENCIES_FIELD)
    if not isinstance(values, list):
        raise SourceTargetChangedError("Preview the selected files again before confirming.")
    try:
        targets = [SourceTarget.model_validate(value) for value in values]
    except ValidationError as error:
        raise SourceTargetChangedError(
            "Preview the selected files again before confirming."
        ) from error
    selected = [
        target
        for target in targets
        if target.item_id == item_id and target.container_id == container_id
    ]
    if len(selected) != 1:
        raise SourceTargetChangedError("Preview the selected files again before confirming.")
    target = selected[0]
    _require_same_source(target, client, provider, container_id)
    return target


#: The server-captured source proof: kept with the draft, never published with it.
_SOURCE_FIELDS: Final = (SOURCE_TARGET_FIELD, SOURCE_DEPENDENCIES_FIELD)


def preserve_source_target(
    original: Mapping[str, object], edited: Mapping[str, object]
) -> dict[str, object]:
    """An editor cannot replace or invent the source captured by the server."""
    result = dict(edited)
    for field in _SOURCE_FIELDS:
        result.pop(field, None)
        if field in original:
            result[field] = deepcopy(original[field])
    return result


def redirected_destination(
    content: Mapping[str, object], container_id: str
) -> dict[str, object] | None:
    """The same account's proof for another of ITS containers, which the server itself read.

    Args:
        content: The draft whose destination the person changes.
        container_id: An address the server listed on that account, never one somebody wrote.

    Returns:
        The proof as a draft stores it; None when the draft holds none that can be read, and
        nothing may then be redirected.
    """
    try:
        proof = SourceDestination.model_validate(content.get(SOURCE_TARGET_FIELD))
    except ValidationError:
        return None
    return {**proof.model_dump(mode="json"), "container_id": container_id}


def published_draft_content(content: Mapping[str, object]) -> dict[str, object]:
    """A draft's content as it may leave the server: its source proof stays private.

    The browser edits the other fields; ``preserve_source_target`` re-imposes the
    server's own proof on whatever comes back, so nothing outside needs it.

    Args:
        content: The stored draft content.

    Returns:
        A shallow copy without the captured source and dependencies.
    """
    return {key: value for key, value in content.items() if key not in _SOURCE_FIELDS}
