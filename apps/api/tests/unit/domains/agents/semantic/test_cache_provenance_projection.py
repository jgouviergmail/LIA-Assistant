"""Mixed cache provenance follows real registry identity projection without leaking."""

import json
from copy import deepcopy
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.domains.agents.data_registry.cache_provenance import REGISTRY_CACHE_FLAGS
from src.domains.agents.data_registry.state import serialize_registry_for_sse
from src.domains.agents.orchestration.step_results import project_tool_result
from src.domains.agents.semantic.plan_proof_scope import ProofWindow, record_registry_proofs
from src.domains.agents.semantic.proof_state import ProofClock
from src.domains.agents.tools.contact_groups_tools import GetContactGroupMembersTool
from src.domains.agents.tools.google_contacts_tools import GetContactDetailsTool
from src.domains.agents.tools.react_tool_wrapper import compose_tool_message_and_block
from src.domains.connectors.clients.apple_contacts_client import AppleContactsClient
from tests.unit.domains.agents.semantic.test_native_cache_provenance import (
    USER,
    _person,
    _produce,
)
from tests.unit.domains.agents.semantic.test_native_cache_provenance import (
    offline_places as offline_places,
)
from tests.unit.domains.agents.semantic.test_native_cache_provenance import (
    turn as turn,
)

pytestmark = [pytest.mark.unit, pytest.mark.usefixtures("turn", "offline_places")]


def _window() -> ProofWindow:
    return ProofWindow(
        ProofClock(valid_after=None, revision="after", active=0, proofs={}),
        "account",
        revision="after",
        read=True,
    )


@pytest.mark.parametrize("family", ["contacts", "place_batch"])
async def test_mixed_item_provenance_survives_real_correlated_projection(family: str) -> None:
    output = await _produce(
        "contacts" if family == "contacts" else "place_batch", "candidate", True
    )
    original = deepcopy(output.model_dump(mode="json"))
    projected = project_tool_result(
        output,
        tool_name="probe",
        step_id="step",
        turn_id=2,
        correlation_parent_id="parent",
        manifest=None,
        data_share=1,
    )
    assert projected.registry_updates is not None
    assert set(projected.registry_updates).isdisjoint(output.registry_updates)
    assert set(projected.registry_source_ids) == set(projected.registry_updates)
    assert set(projected.registry_source_ids.values()) == set(output.registry_updates)
    proofs = record_registry_proofs(
        _window(),
        projected.registry_updates,
        result=output,
        source_ids=projected.registry_source_ids,
    )
    flags = output.metadata[REGISTRY_CACHE_FLAGS]
    assert all(
        proof["usable"] is (flags[projected.registry_source_ids[item_id]] is False)
        for item_id, proof in proofs.items()
    )
    dumped = projected.model_dump(mode="json")
    assert "registry_source_ids" not in dumped
    assert REGISTRY_CACHE_FLAGS not in json.dumps(dumped)
    assert output.model_dump(mode="json") == original


async def test_internal_provenance_never_reaches_rendered_data_or_cards() -> None:
    output = await _produce("contacts", "candidate", True)
    original = deepcopy(output.model_dump(mode="json"))
    body, block = compose_tool_message_and_block(output, tool_name="probe", budget_tokens=2000)
    assert REGISTRY_CACHE_FLAGS not in body
    assert block is not None
    assert REGISTRY_CACHE_FLAGS not in json.dumps(output.structured_data)
    assert REGISTRY_CACHE_FLAGS not in json.dumps(
        serialize_registry_for_sse(output.registry_updates)
    )
    assert REGISTRY_CACHE_FLAGS not in json.dumps(
        {key: item.model_dump(mode="json") for key, item in output.registry_updates.items()}
    )
    assert output.model_dump(mode="json") == original


@pytest.mark.parametrize("entry", ["missing", None, 0, "false", True, False])
@pytest.mark.parametrize("failed", [False, True])
async def test_item_verdict_is_exact_and_failed_result_cannot_be_overridden(
    entry: object, failed: bool
) -> None:
    output = await _produce("contacts", "candidate", True)
    first, sibling = tuple(output.registry_updates)
    flags: dict[str, object] = {sibling: False}
    if entry != "missing":
        flags[first] = entry
    output.metadata[REGISTRY_CACHE_FLAGS] = flags
    if failed:
        output = output.model_copy(update={"success": False, "error_code": "EXTERNAL_API_ERROR"})
    proofs = record_registry_proofs(_window(), output.registry_updates, result=output)
    assert proofs[first]["usable"] is (entry is False and not failed)
    assert proofs[sibling]["usable"] is (not failed)


@pytest.mark.parametrize("flags", [None, [], "false", {}])
async def test_malformed_item_map_cannot_fall_back_to_uncached(flags: object) -> None:
    output = await _produce("contacts", "candidate", False)
    output.metadata[REGISTRY_CACHE_FLAGS] = flags
    proofs = record_registry_proofs(_window(), output.registry_updates, result=output)
    assert proofs and not any(proof["usable"] for proof in proofs.values())


@pytest.mark.parametrize("cached", [False, True])
async def test_contact_fallback_keeps_the_selected_search_provenance(cached: bool) -> None:
    client = MagicMock()
    client.get_person = AsyncMock(side_effect=ValueError("missing"))
    client.search_contacts = AsyncMock(
        return_value={
            "results": [{"person": _person("candidate", False)}],
            "from_cache": cached,
        }
    )
    tool = GetContactDetailsTool()
    raw = await tool._execute_batch(client, USER, ["candidate"], ["names"], False, ["names"], False)
    output = tool.format_registry_response(raw)
    proofs = record_registry_proofs(_window(), output.registry_updates, result=output)
    assert proofs and all(proof["usable"] is (not cached) for proof in proofs.values())
    assert client.get_person.await_count == client.search_contacts.await_count == 1


@pytest.mark.parametrize("cached", [False, True])
async def test_apple_group_cache_provenance_reaches_real_formatter(
    cached: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    person = {**_person("candidate", False), "uid": "candidate"}
    group = {
        "resourceName": "group",
        "isGroup": True,
        "names": [{"displayName": "Family"}],
        "groupMembers": ["candidate"],
    }
    client = AppleContactsClient.__new__(AppleContactsClient)
    monkeypatch.setattr(
        client, "_get_all_contacts_cached", AsyncMock(return_value=([group, person], cached, None))
    )

    # Keep the actual reader; retries only delegate the operation unchanged.
    async def run_operation(name: str, function: object) -> object:
        return await client._groups_and_people()

    monkeypatch.setattr(client, "_execute_with_retry", AsyncMock(side_effect=run_operation))
    found = await client.group_people("group", 10)
    assert found["from_cache"] is cached
    tool = GetContactGroupMembersTool()
    provider = MagicMock()
    provider.list_contact_groups = AsyncMock(
        return_value={
            "contactGroups": [
                {"resourceName": "group", "name": "Family", "groupType": "USER_CONTACT_GROUP"}
            ]
        }
    )
    provider.group_people = AsyncMock(return_value=found)
    raw = await tool.execute_api_call(provider, USER, group_name="Family")
    output = tool.format_registry_response(raw)
    proofs = record_registry_proofs(_window(), output.registry_updates, result=output)
    assert proofs and all(proof["usable"] is (not cached) for proof in proofs.values())
