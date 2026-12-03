"""A contact group is named, and its name travels from the groups listed to the writes.

Review 2026-11-25 §17 and plan lot 5c: ``add_to_groups`` and ``remove_from_groups`` name a
group of the person's ACTIVE contacts provider, resolved there by name (a new name makes the
group); no id is forced on them, and each provider keeps its own resolution. A listed group's
name now feeds them and ``get_contact_group_members_tool``; a mail label or a person's name,
words of the same shape, is never offered in its place.
"""

import pytest

from src.domains.agents.emails.label_manifests import list_labels_catalogue_manifest
from src.domains.agents.google_contacts.catalogue_manifests import (
    create_contact_catalogue_manifest,
    get_contacts_catalogue_manifest,
    update_contact_catalogue_manifest,
)
from src.domains.agents.google_contacts.group_manifests import (
    get_contact_group_members_catalogue_manifest,
    list_contact_groups_catalogue_manifest,
)
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.semantic.core_types import load_core_types
from src.domains.agents.semantic.type_registry import TypeRegistry
from tests.helpers.semantic_links import suggested

pytestmark = pytest.mark.unit

LISTED = "$steps.source.groups[0].name"
GROUP_NAME = "contact_group_name"


WRITES = [
    (create_contact_catalogue_manifest, "add_to_groups[]"),
    (update_contact_catalogue_manifest, "add_to_groups[]"),
    (update_contact_catalogue_manifest, "remove_from_groups[]"),
    (get_contact_group_members_catalogue_manifest, "group_name"),
]


def test_a_group_name_is_a_name_never_an_identifier() -> None:
    registry = TypeRegistry()
    load_core_types(registry)
    declared = registry.get(GROUP_NAME)
    assert declared is not None
    assert declared.parent == "Text"
    ancestors: list[str] = []
    parent: str | None = declared.parent
    while parent:
        ancestors.append(parent)
        found = registry.get(parent)
        parent = found.parent if found is not None else None
    assert "Identifier" not in ancestors


@pytest.mark.parametrize(("consumer", "leaf"), WRITES)
def test_a_listed_group_feeds_every_door_that_names_a_group(
    consumer: ToolManifest, leaf: str
) -> None:
    assert suggested(list_contact_groups_catalogue_manifest, consumer, leaf) == [LISTED]


def test_the_group_a_members_read_resolved_names_itself_again() -> None:
    assert suggested(
        get_contact_group_members_catalogue_manifest,
        update_contact_catalogue_manifest,
        "remove_from_groups[]",
    ) == ["$steps.source.group.name"]


@pytest.mark.parametrize(("consumer", "leaf"), WRITES)
@pytest.mark.parametrize(
    "source",
    [list_labels_catalogue_manifest, get_contacts_catalogue_manifest],
    ids=["mail-label", "person-name"],
)
def test_words_of_the_same_shape_are_never_offered_as_a_group(
    source: ToolManifest, consumer: ToolManifest, leaf: str
) -> None:
    assert suggested(source, consumer, leaf) == []


@pytest.mark.parametrize(("consumer", "leaf"), WRITES)
def test_a_group_stays_a_name_the_provider_resolves(consumer: ToolManifest, leaf: str) -> None:
    name = leaf.removesuffix("[]")
    parameter = next(p for p in consumer.parameters if p.name == name)
    value = (parameter.schema or {}).get("items", {}) if leaf.endswith("[]") else {}
    assert parameter.type in {"array", "string"}
    assert "pattern" not in value and "format" not in value
    assert not any(c.kind in {"pattern", "enum"} for c in parameter.constraints)
