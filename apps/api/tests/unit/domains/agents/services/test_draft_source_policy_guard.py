"""Executor declarations must classify every native draft's source authority."""

from collections.abc import Iterator
from unittest.mock import patch

import pytest

from src.domains.agents.drafts.models import DraftType
from src.domains.agents.services import draft_executor_registry as registry
from src.domains.agents.services import draft_executor_types as types
from src.infrastructure.startup import agents as startup
from src.infrastructure.startup.errors import StartupCompletenessError

pytestmark = pytest.mark.unit


@pytest.fixture
def loaded() -> Iterator[dict[str, types.ExecutorFn]]:
    entries: dict[str, types.ExecutorFn] = {}
    with (
        patch.object(types, "EXECUTOR_REGISTRY", entries),
        patch.object(registry, "EXECUTOR_REGISTRY", entries),
    ):
        registry.ensure_executors_registered()
        yield entries


def test_every_canonical_executor_has_a_source_policy(loaded: dict[str, types.ExecutorFn]) -> None:
    assert set(loaded) == {kind.value for kind in DraftType if kind is not DraftType.SANDBOX_EGRESS}
    for executor in loaded.values():
        assert getattr(executor, "_lia_draft_source_policy", None) is not None


@pytest.mark.parametrize("damage", ["missing", "unknown", "new_draft", "reason", "policy"])
def test_guard_rejects_incomplete_or_invalid_declarations(
    loaded: dict[str, types.ExecutorFn], damage: str
) -> None:
    assert hasattr(registry, "assert_executor_source_policies")
    expected = set(loaded)
    sample = loaded[DraftType.EMAIL.value]
    if damage == "missing":
        loaded.pop(DraftType.EMAIL.value)
    elif damage == "unknown":
        loaded["undeclared"] = sample
    elif damage == "new_draft":
        expected.add("future_draft")
    elif damage == "reason":
        setattr(
            sample,
            types.SOURCE_POLICY_ATTRIBUTE,
            types.DraftSourcePolicy(types.DraftSourceKind.DESTINATION, ""),
        )
    else:
        setattr(sample, types.SOURCE_POLICY_ATTRIBUTE, object())
    with pytest.raises(AssertionError):
        registry.assert_executor_source_policies(loaded, expected)


def test_the_real_startup_guard_stops_boot_on_missing_source_authority(
    loaded: dict[str, types.ExecutorFn],
) -> None:
    loaded.pop(DraftType.EMAIL.value)
    with patch(
        "src.domains.agents.effects.runtime.assert_effect_gate_completeness", return_value=None
    ):
        with pytest.raises(StartupCompletenessError, match="Draft source authority"):
            startup._assert_effect_completeness(object())
