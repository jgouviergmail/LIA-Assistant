"""Checkpointed bindings cannot outlive the read window that justified them."""

from copy import deepcopy

import pytest

from src.domains.agents.semantic.param_guard import config_with_binding_evidence
from tests.unit.domains.agents.semantic.test_semantic_value_bindings import (
    ACCOUNT,
    CONFIG,
    _contracts,
    _selected_config,
    _violation,
)

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "proof_kind", ["absent", "old", "wrong_account", "malformed", "overlap", "current"]
)
def test_checkpointed_selected_source_needs_current_owner_provenance(proof_kind: str) -> None:
    with _contracts():
        previous = _selected_config()
        state: dict[str, object] = dict(previous["configurable"])
        state["semantic_source_valid_after"] = "2026-11-29T12:00:00+00:00"
        state["semantic_source_revision"] = "after-effect"
        proof: dict[str, object] = {
            **previous["configurable"]["semantic_registry_proofs"]["location_nancy"],
            "revision": "before-effect" if proof_kind == "old" else "after-effect",
            "account_id": "another-account" if proof_kind == "wrong_account" else ACCOUNT,
            "usable": proof_kind != "overlap",
        }
        if proof_kind == "malformed":
            proof["usable"] = "true"
        state["semantic_registry_proofs"] = (
            {} if proof_kind == "absent" else {"location_nancy": proof}
        )
        original = deepcopy(state)
        hydrated = config_with_binding_evidence(CONFIG, state)
        assert (_violation(hydrated) is None) is (proof_kind == "current")
        assert state == original


def test_old_checkpoint_without_revision_cannot_restore_pre_effect_proof() -> None:
    with _contracts():
        previous = _selected_config()
        state: dict[str, object] = dict(previous["configurable"])
        state["semantic_source_valid_after"] = "2026-11-29T12:00:00+00:00"
        assert _violation(config_with_binding_evidence(CONFIG, state)) is not None


@pytest.mark.parametrize(
    "private_clock",
    [
        {},
        {"active": 0, "proofs": {}},
        {"active": "0", "proofs": {}, "revision": None, "valid_after": None},
    ],
)
def test_malformed_private_clock_cannot_hide_persisted_effect_revision(
    private_clock: object,
) -> None:
    with _contracts():
        config = _selected_config()
        config["configurable"].update(
            semantic_source_revision="completed-effect",
            semantic_source_valid_after="2026-11-29T12:00:00+00:00",
            _semantic_plan_proof_clock=private_clock,
        )
        assert _violation(config) is not None
