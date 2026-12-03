"""Creation binds a real destination, and each external attachment keeps its source."""

from dataclasses import dataclass

import pytest

from src.domains.agents import draft_source as source
from src.domains.connectors.models import ConnectorType
from src.domains.connectors.schemas import ConnectorCredentials

pytestmark = pytest.mark.unit


@dataclass
class _Client:
    credentials: ConnectorCredentials


def _client(binding: str | None = "account-a") -> _Client:
    return _Client(ConnectorCredentials(access_token="unused", account_binding=binding))


@pytest.mark.parametrize("container", [None, "concrete-calendar"])
def test_creation_proof_has_no_fabricated_item_and_survives_json(container: str | None) -> None:
    captured = source.capture_source_destination(
        _client(), ConnectorType.GOOGLE_CALENDAR, container_id=container
    )
    content = {source.SOURCE_TARGET_FIELD: captured.model_dump(mode="json")}
    assert "item_id" not in content[source.SOURCE_TARGET_FIELD]
    restored = source.SourceDestination.model_validate_json(captured.model_dump_json())
    assert restored == captured
    assert (
        source.confirmed_source_destination(
            content, _client(), ConnectorType.GOOGLE_CALENDAR, container_id=container
        )
        == captured
    )
    with pytest.raises(source.SourceTargetChangedError):
        source.confirmed_source_target(
            content,
            _client(),
            ConnectorType.GOOGLE_CALENDAR,
            item_id="not-a-real-record",
            container_id=container,
        )


@pytest.mark.parametrize("change", ["account", "provider", "container", "missing"])
def test_creation_cannot_be_rebound_at_confirmation(change: str) -> None:
    captured = source.capture_source_destination(
        _client(), ConnectorType.GOOGLE_CALENDAR, container_id="selected-calendar"
    )
    content = {} if change == "missing" else {source.SOURCE_TARGET_FIELD: captured.model_dump()}
    with pytest.raises(source.SourceTargetChangedError):
        source.confirmed_source_destination(
            content,
            _client("account-b" if change == "account" else "account-a"),
            (
                ConnectorType.MICROSOFT_CALENDAR
                if change == "provider"
                else ConnectorType.GOOGLE_CALENDAR
            ),
            container_id="another-calendar" if change == "container" else "selected-calendar",
        )


def test_missing_credentials_do_not_become_destination_identity() -> None:
    with pytest.raises(source.SourceTargetChangedError):
        source.capture_source_destination(_client(None), ConnectorType.GOOGLE_GMAIL)


def test_attachment_proofs_are_private_immutable_edit_state() -> None:
    target = source.capture_source_target(_client(), ConnectorType.GOOGLE_DRIVE, item_id="file-a")
    original = {source.SOURCE_DEPENDENCIES_FIELD: [target.model_dump(mode="json")]}
    forged = {source.SOURCE_DEPENDENCIES_FIELD: [{"item_id": "file-b"}], "body": "Updated"}
    edited = source.preserve_source_target(original, forged)
    assert edited[source.SOURCE_DEPENDENCIES_FIELD] == original[source.SOURCE_DEPENDENCIES_FIELD]
    assert source.preserve_source_target({}, forged) == {"body": "Updated"}
    dependencies = edited[source.SOURCE_DEPENDENCIES_FIELD]
    assert isinstance(dependencies, list)
    dependencies.clear()
    assert len(original[source.SOURCE_DEPENDENCIES_FIELD]) == 1


@pytest.mark.parametrize("selection", ["first", "second"])
def test_each_attachment_is_verified_against_its_actual_reader(selection: str) -> None:
    captured = [
        source.capture_source_target(_client(), ConnectorType.GOOGLE_DRIVE, item_id=name)
        for name in ("first", "second")
    ]
    content = {source.SOURCE_DEPENDENCIES_FIELD: [item.model_dump() for item in captured]}
    assert (
        source.confirmed_source_dependency(
            content, _client(), ConnectorType.GOOGLE_DRIVE, item_id=selection
        ).item_id
        == selection
    )
    for client, provider, item_id in (
        (_client("account-b"), ConnectorType.GOOGLE_DRIVE, selection),
        (_client(), ConnectorType.MICROSOFT_ONEDRIVE, selection),
        (_client(), ConnectorType.GOOGLE_DRIVE, "new-file"),
    ):
        with pytest.raises(source.SourceTargetChangedError):
            source.confirmed_source_dependency(content, client, provider, item_id=item_id)


@pytest.mark.parametrize("proofs", [None, [], [{"item_id": "file"}], "malformed"])
def test_unknown_attachment_proof_fails_closed(proofs: object) -> None:
    with pytest.raises(source.SourceTargetChangedError):
        source.confirmed_source_dependency(
            {source.SOURCE_DEPENDENCIES_FIELD: proofs},
            _client(),
            ConnectorType.GOOGLE_DRIVE,
            item_id="file",
        )


def test_duplicate_attachment_addresses_cannot_choose_an_arbitrary_proof() -> None:
    target = source.capture_source_target(_client(), ConnectorType.GOOGLE_DRIVE, item_id="file")
    with pytest.raises(source.SourceTargetChangedError):
        source.confirmed_source_dependency(
            {source.SOURCE_DEPENDENCIES_FIELD: [target.model_dump(), target.model_dump()]},
            _client(),
            ConnectorType.GOOGLE_DRIVE,
            item_id="file",
        )
