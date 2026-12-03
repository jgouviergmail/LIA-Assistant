"""The canonical native census has no undeclared or incompatible callable (G3)."""

import functools
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.domains.sub_agents.skill_resolver import resolve_tools_for_subagent

pytestmark = pytest.mark.unit

_MEASURE = """
import json
from scripts.audit.semantic_bootstrap import canonicalize_settings, native_registry
canonicalize_settings()
registry = native_registry()
from src.domains.agents.registry.native_call_contracts import native_contract_errors
from src.domains.agents.registry.semantic_inventory import collect_static_manifests
from src.domains.agents.registry.semantic_callable_inventory import registered_native_callable
from src.domains.agents.registry.catalogue import ParameterSchema
from src.domains.agents.registry.value_contracts import SemanticContractError
from src.domains.agents.semantic.schema_paths import resolve_local_schema
from dataclasses import replace

def unreadable(manifests):
    errors = []
    for manifest in manifests:
        schemas = [(p.name, p.schema or {"type":p.type}) for p in manifest.parameters]
        schemas.append(("public", registered_native_callable(registry, manifest.name).public_schema))
        for path, schema in schemas:
            try:
                resolve_local_schema(schema)
            except SemanticContractError:
                errors.append(manifest.name + ":" + path)
    return errors

manifests = collect_static_manifests()
errors = native_contract_errors(registry, manifests)
print(json.dumps({'errors': errors, 'registered': len(registry.list_tool_instances()),
                   'declared': len(manifests), 'unreadable': unreadable(manifests),
                  'good_fixtures': [unreadable([replace(manifests[0], parameters=[
                    ParameterSchema("probe", "object", True, "Fixture", schema=schema)
                  ])]) for schema in (
                    {"type":"object", "additionalProperties":{"type":"integer"}},
                    {"if":{"properties":{"action":{"const":"set"}}},
                     "then":{"required":["id"],"properties":{"id":{"type":"string","x-semantic-type":"sms_message_id"}}},
                     "else":{"not":{"required":["id"]}}},
                    {"type":"object", "default":{"contains":{"x-semantic-type":"literal data"}}},
                  )],
                  'bad_fixtures': [unreadable([replace(manifests[0], parameters=[
                    ParameterSchema("probe", "object", True, "Fixture", schema=schema)
                  ])]) for schema in (
                    {"type":"object", "patternProperties":{"^x":{"type":"integer"}}},
                    {"$defs":{"Flag":False}, "$ref":"#/$defs/Flag"},
                    {"if":{"minimum":5}, "then":{"type":"integer"}},
                    {"not":{"minimum":5}},
                    {"dependentSchemas":{"read":{"required":["id"]}}},
                    {"dependentRequired":{"read":["id"]}},
                    {"dependencies":{"read":{"required":["id"]}}},
                    {"contains":{"type":"string","x-semantic-type":"sms_message_id"}},
                    {"unevaluatedProperties":{"x-semantic-type":"sms_message_id"}},
                    {"unevaluatedItems":{"x-semantic-type":"sms_message_id"}},
                    {"propertyNames":{"x-semantic-type":"sms_message_id"}},
                    {"contentSchema":{"x-semantic-type":"sms_message_id"}},
                    {"additionalItems":{"x-semantic-type":"sms_message_id"}},
                    {"additionalProperties":{"x-semantic-type":"sms_message_id"}},
                  )]}))
"""


@functools.lru_cache(maxsize=1)
def _measured() -> dict[str, object]:
    """Read all enabled families in a fresh offline process, independent of test order."""
    completed = subprocess.run(
        [sys.executable, "-B", "-c", _MEASURE],
        cwd=Path(__file__).resolve().parents[6],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=180,
        check=False,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
    assert not completed.stderr
    measured: dict[str, object] = json.loads(completed.stdout)
    return measured


def test_every_native_callable_is_declared_and_accepts_its_published_contract() -> None:
    assert _measured()["errors"] == []


def test_every_native_schema_is_readable_before_it_can_enter_the_catalogue() -> None:
    measured = _measured()
    assert measured["unreadable"] == []
    bad_fixtures = measured["bad_fixtures"]
    assert isinstance(bad_fixtures, list) and bad_fixtures
    assert all(bad_fixtures), "The same census must refuse unsupported public contracts"
    good_fixtures = measured["good_fixtures"]
    assert isinstance(good_fixtures, list) and good_fixtures
    assert not any(good_fixtures), "The reader must preserve supported native conditions"


def test_the_census_is_not_vacuous() -> None:
    measured = _measured()
    registered, declared = measured["registered"], measured["declared"]
    assert isinstance(registered, int) and registered > 100
    assert isinstance(declared, int) and registered == declared


def test_a_sub_agent_refuses_an_undeclared_tool() -> None:
    kept = resolve_tools_for_subagent(
        allowed_tools=[],
        blocked_tools=[],
        all_tools=[SimpleNamespace(name="undeclared_probe_tool")],
        policy_of=lambda _name: None,
    )
    assert kept == []
