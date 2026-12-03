"""Behavioral witnesses for semantic drift, including schema-hidden fields."""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from src.domains.agents.registry import semantic_inventory
from src.domains.agents.registry.agent_registry import AgentRegistry
from src.domains.agents.registry.catalogue import (
    CostProfile,
    ParameterSchema,
    PermissionProfile,
    ToolManifest,
)
from src.domains.agents.registry.native_call_contracts import native_contract_errors
from src.domains.agents.registry.semantic_field_inventory import manifest_fields, semantic_debt
from src.domains.agents.registry.value_contracts import SemanticFieldRole

pytestmark = pytest.mark.unit


def _audit_module() -> ModuleType:
    path = Path(__file__).resolve().parents[7] / "scripts/audit/semantic_contracts.py"
    spec = importlib.util.spec_from_file_location("semantic_audit_probe", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _manifest(schema: dict[str, object]) -> ToolManifest:
    return ToolManifest(
        name="get_fixture_tool",
        agent="fixture_agent",
        description="Fixture",
        parameters=[ParameterSchema("query", "object", True, "Query", schema=schema)],
        outputs=[],
        cost=CostProfile(),
        permissions=PermissionProfile(),
    )


def test_audit_refuses_unknown_annotation_hidden_behind_local_reference(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest = _manifest(
        {
            "type": "object",
            "properties": {"person": {"$ref": "#/$defs/Person"}},
            "$defs": {"Person": {"type": "string", "x-semantic-type": "NotARegisteredType"}},
        }
    )
    monkeypatch.setattr(semantic_inventory, "collect_static_manifests", lambda: [manifest])
    report = _audit_module().inventory()
    assert report["unknown_annotations"], "A local reference must not hide an unknown type"


def test_updater_refuses_new_debt_without_modifying_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audit = _audit_module()
    rows = manifest_fields([_manifest({"type": "string"})])
    monkeypatch.setattr(audit, "contract_inventory", lambda: (rows, ()))
    baseline = tmp_path / "debt.json"
    baseline.write_text(json.dumps({"version": 1, "fields": {}}), encoding="utf-8")
    before = baseline.read_bytes()
    assert audit.check_contracts(baseline, update=True)["errors"]
    assert baseline.read_bytes() == before


@pytest.mark.parametrize("predicate", ["not_a_property", "birthday"])
def test_audit_refuses_a_known_entity_with_an_absent_or_incompatible_property(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, predicate: str
) -> None:
    manifest = _manifest({"type": "string"})
    manifest.parameters[0] = ParameterSchema(
        "query",
        "string",
        True,
        "Address",
        semantic_type="physical_address",
        semantic_role=SemanticFieldRole(
            "location",
            entity_types=("Contact",),
            predicates=(predicate,),
            entity_predicates=(("Contact", predicate),),
        ),
    )
    audit = _audit_module()
    monkeypatch.setattr(audit, "contract_inventory", lambda: (manifest_fields([manifest]), ()))
    baseline = tmp_path / "debt.json"
    baseline.write_text(json.dumps({"version": 1, "fields": {}}), encoding="utf-8")
    assert audit.check_contracts(baseline)["errors"], "Known types do not prove a valid relation"


@pytest.mark.parametrize("maximum", [3, 20])
def test_classified_contract_mismatch_cannot_be_tolerated_by_the_debt_updater(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, maximum: int
) -> None:
    async def body(value: int = 1) -> int:
        raise AssertionError("An audit never executes the provider")

    manifest = ToolManifest(
        name="get_bounds_probe_tool",
        agent="query_agent",
        description="Fixture",
        parameters=[
            ParameterSchema(
                "value",
                "integer",
                False,
                "Value",
                schema={"type": "integer", "maximum": 10},
                semantic_type="QuantitativeValue",
            )
        ],
        outputs=[],
        cost=CostProfile(),
        permissions=PermissionProfile(),
        mutation_policy="read",
    )
    registry = AgentRegistry()
    registry.register_tool_manifest(manifest)
    registry.register_tool_instance(
        manifest.name,
        StructuredTool.from_function(
            coroutine=body,
            name=manifest.name,
            description=manifest.description,
            args_schema={
                "type": "object",
                "properties": {"value": {"type": "integer", "maximum": maximum}},
            },
        ),
    )
    rows = manifest_fields([manifest])
    assert semantic_debt(rows) == {}
    audit = _audit_module()
    monkeypatch.setattr(
        audit, "contract_inventory", lambda: (rows, native_contract_errors(registry, [manifest]))
    )
    baseline = tmp_path / "debt.json"
    baseline.write_text(json.dumps({"version": 1, "fields": {}}), encoding="utf-8")
    before = baseline.read_bytes()
    report = audit.check_contracts(baseline, update=True)
    assert bool(report["errors"]) is (maximum < 10)
    if maximum < 10:
        assert baseline.read_bytes() == before


def test_updater_removes_resolved_debt_and_refuses_concurrent_writer(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    audit = _audit_module()
    from scripts.audit import semantic_debt as storage

    rows = manifest_fields([_manifest({"type": "string"})])
    current = semantic_debt(rows)
    stale = json.dumps(["old_tool", "input", "request", "old", []], separators=(",", ":"))
    baseline = tmp_path / "debt.json"
    baseline.write_text(
        json.dumps({"version": 1, "fields": {**current, stale: "0" * 64}}), encoding="utf-8"
    )
    monkeypatch.setattr(audit, "contract_inventory", lambda: (rows, ()))
    original_write = storage.write_debt
    nested_results: list[bool] = []

    def write_with_second_actor(path: Path, fields: dict[str, str]) -> None:
        monkeypatch.setattr(storage, "write_debt", original_write)
        try:
            audit.check_contracts(path, update=True)
        except FileExistsError:
            nested_results.append(True)
        else:
            nested_results.append(False)
        original_write(path, fields)

    monkeypatch.setattr(storage, "write_debt", write_with_second_actor)
    result = audit.check_contracts(baseline, update=True)
    assert nested_results == [
        True
    ], "A second updater must not publish during the first one's verdict"
    assert result["removed"] == 1
    assert storage.read_debt(baseline) == current
    assert list(tmp_path.iterdir()) == [baseline]


def test_operation_witness_inputs_and_action_outputs_never_enter_public_census(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from src.domains.agents.application.operation_spec import (
        ApplicationOperationSpec,
        OperationKind,
    )
    from src.domains.agents.application.registry import APPLICATION_OPERATIONS
    from src.domains.agents.registry import semantic_callable_inventory
    from src.domains.agents.registry.agent_registry import AgentRegistry

    _audit_module()
    import scripts.audit.semantic_bootstrap as semantic_bootstrap

    monkeypatch.setattr(semantic_bootstrap, "native_registry", AgentRegistry)
    monkeypatch.setattr(
        semantic_callable_inventory, "collect_callable_fields", lambda registry, manifests: ()
    )

    class PrivateWitness(BaseModel):
        server_witness: str = Field(description="Server-owned witness")

    class PublicRead(BaseModel):
        visible: str = Field(description="Public fact")

    action = ApplicationOperationSpec(
        "fixture.act",
        "act_tool",
        ("fixture",),
        PrivateWitness,
        PrivateWitness,
        OperationKind.ACTION,
    )
    read = ApplicationOperationSpec(
        "fixture.read", "read_tool", ("fixture",), PrivateWitness, PublicRead, OperationKind.READ
    )
    monkeypatch.setattr(APPLICATION_OPERATIONS, "all", lambda: (action, read))
    monkeypatch.setattr(
        semantic_inventory, "collect_static_manifests", lambda: [_manifest({"type": "string"})]
    )
    rows = _audit_module().contract_fields(AgentRegistry(), [_manifest({"type": "string"})])
    assert {row.field.path for row in rows} == {"query", "visible"}


def test_cli_reports_safe_contract_identity_and_sanitizes_bootstrap_failure(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    audit = _audit_module()
    import scripts.audit.semantic_bootstrap as semantic_bootstrap

    from src.domains.agents.registry.value_contracts import SemanticContractError

    monkeypatch.setattr(sys, "argv", ["semantic_contracts.py", "--check"])
    monkeypatch.setattr(semantic_bootstrap, "canonicalize_settings", lambda: None)

    def conflicting_contracts(path: Path, *, update: bool = False) -> dict[str, object]:
        raise SemanticContractError(
            "Conflicting public semantic annotations: get_probe_tool:query.value"
        )

    monkeypatch.setattr(audit, "check_contracts", conflicting_contracts)
    assert audit.main() == 1
    assert "get_probe_tool:query.value" in capsys.readouterr().out

    def bad_bootstrap() -> None:
        raise ValueError("synthetic-secret-do-not-report")

    monkeypatch.setattr(semantic_bootstrap, "canonicalize_settings", bad_bootstrap)
    assert audit.main() == 1
    assert "synthetic-secret-do-not-report" not in capsys.readouterr().out


def test_update_lock_does_not_delete_successor_and_cleans_up_cancellation(tmp_path: Path) -> None:
    _audit_module()
    from scripts.audit.semantic_debt import update_lock

    baseline = tmp_path / "debt.json"
    lock = tmp_path / "debt.json.lock"
    with update_lock(baseline):
        lock.write_text("successor-owner", encoding="utf-8")
    assert lock.read_text(encoding="utf-8") == "successor-owner"
    lock.unlink()
    with pytest.raises(KeyboardInterrupt), update_lock(baseline):
        raise KeyboardInterrupt
    assert not lock.exists()
