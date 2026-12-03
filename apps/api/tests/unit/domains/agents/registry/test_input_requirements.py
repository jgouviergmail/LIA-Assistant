"""An alternative cannot silently outlive its public owner or parameter."""

from collections.abc import Mapping

import pytest

from src.domains.agents.registry.input_contracts import InputAlternative, is_param_empty
from src.domains.agents.registry.input_requirements import (
    REQUIRED_PARAMS_BY_TOOL,
    assert_input_alternatives_exist,
    validate_required_params,
)
from src.domains.agents.registry.semantic_inventory import collect_static_manifests

pytestmark = pytest.mark.unit


def _assert_declared_owners(parameters: Mapping[str, set[str]]) -> None:
    declarations = {
        name for name, spec in REQUIRED_PARAMS_BY_TOOL.items() if isinstance(spec, tuple)
    }
    assert declarations <= parameters.keys(), "Input-alternative owner is missing"
    for name in declarations:
        assert_input_alternatives_exist(name, parameters[name])


def test_declared_alternatives_match_every_static_native_owner() -> None:
    _assert_declared_owners(
        {
            manifest.name: {item.name for item in manifest.parameters}
            for manifest in collect_static_manifests()
        }
    )


def test_missing_owner_is_a_failing_guard_fixture() -> None:
    with pytest.raises(AssertionError, match="owner is missing"):
        _assert_declared_owners({})


def test_renamed_parameter_does_not_leave_a_stale_alternative() -> None:
    with pytest.raises(AssertionError, match="unknown input parameters"):
        assert_input_alternatives_exist(
            "get_places_tool", {"place_id", "place_ids", "location", "place_type", "renamed_query"}
        )


def test_duplicate_alternatives_are_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    option = InputAlternative(("query",))
    monkeypatch.setitem(REQUIRED_PARAMS_BY_TOOL, "probe", (option, option))
    with pytest.raises(AssertionError, match="duplicate"):
        assert_input_alternatives_exist("probe", {"query"})


@pytest.mark.parametrize("names", [(), ("",), ("query", "query")])
def test_malformed_conjunction_is_rejected(names: tuple[str, ...]) -> None:
    with pytest.raises(ValueError):
        InputAlternative(names)


def test_or_of_conjunctions_uses_values_not_truthiness(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(
        REQUIRED_PARAMS_BY_TOOL,
        "probe",
        (InputAlternative(("query", "limit")), InputAlternative(("id",))),
    )
    assert validate_required_params("probe", {"query": "x"})[0] is False
    assert validate_required_params("probe", {"query": "x", "limit": 0}) == (True, None)
    assert validate_required_params("probe", {"id": "present"}) == (True, None)
    assert validate_required_params("probe", {"id": [" ", None]})[0] is False
    assert not is_param_empty(False)
