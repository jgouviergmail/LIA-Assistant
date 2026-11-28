"""The deploy recreates the stack ONE way, the collectors last (ADR-211 amendment 2026-11-25).

Measured: ``up --force-recreate`` recreated Loki before stopping Alloy, which drained its last
batch to nobody and was killed at 10 s on 33 deployments out of 33. The order lives in one
function of the shipped gate library (``recreate_services_collectors_last``), called by the
deploy's step 7 and by the rollback. Two silent regressions are held here: a collector the
compose file no longer names (recreated with the others again, the function sees no error) and
a second recreation of the whole stack beside the function.
"""

import re
from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[4]
GATE = REPO / "scripts/deploy/lib/deploy_readiness_gate.sh"
PREPARE = REPO / "scripts/deploy/prepare-prod.ps1"
COMPOSE = REPO / "docker-compose.prod.yml"
_FUNCTION = re.compile(r"^recreate_services_collectors_last\(\) \{.*?^\}", re.S | re.M)
_BARE_RECREATION = re.compile(r"^[^#\n]*\bup -d --force-recreate\b", re.M)


def _declared_collectors(gate: str) -> list[str]:
    match = re.search(r'^: "\$\{DEPLOY_COLLECTOR_SERVICES:=([^}]*)\}"', gate, re.M)
    return match.group(1).split() if match else []


def _unknown_collectors(gate: str, services: set[str]) -> list[str]:
    return [name for name in _declared_collectors(gate) if name not in services]


def _recreations_outside_the_function(text: str) -> list[str]:
    function = _FUNCTION.search(text)
    rest = text.replace(function.group(0), "") if function else text
    return _BARE_RECREATION.findall(rest)


def _dependents_left_behind(last: list[str], services: dict[str, dict[str, object]]) -> list[str]:
    """Services depending on a last-wave service without being in the last wave themselves."""
    behind = []
    for name, service in services.items():
        depends = service.get("depends_on") or []
        if name not in last and any(dependency in last for dependency in depends):
            behind.append(name)
    return behind


def test_every_collector_is_a_service_of_the_production_stack() -> None:
    gate = GATE.read_text(encoding="utf-8")
    services = set(yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"])

    assert _declared_collectors(gate) == ["promtail", "tempo", "grafana"]
    assert _unknown_collectors(gate, services) == []


def test_whatever_depends_on_a_collector_goes_last_too() -> None:
    gate = GATE.read_text(encoding="utf-8")
    services = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))["services"]

    assert _dependents_left_behind(_declared_collectors(gate), services) == []


def test_the_guard_sees_a_dependent_left_in_the_first_wave() -> None:
    services: dict[str, dict[str, object]] = {
        "tempo": {},
        "grafana": {"depends_on": ["tempo", "loki"]},
        "loki": {},
    }

    assert _dependents_left_behind(["tempo"], services) == ["grafana"]


def test_the_deploy_and_the_rollback_recreate_through_the_one_function() -> None:
    gate = GATE.read_text(encoding="utf-8")
    deploy = PREPARE.read_text(encoding="utf-8")

    assert "recreate_services_collectors_last --wait" in deploy
    assert "recreate_services_collectors_last --no-build" in gate
    assert _recreations_outside_the_function(gate) == []
    assert _recreations_outside_the_function(deploy) == []


def test_the_guard_sees_a_renamed_collector() -> None:
    gate = ': "${DEPLOY_COLLECTOR_SERVICES:=alloy}"\n'

    assert _unknown_collectors(gate, {"promtail", "loki"}) == ["alloy"]


def test_the_guard_sees_a_second_recreation() -> None:
    text = (
        "recreate_services_collectors_last() {\n"
        "    _dc up -d --force-recreate --wait api\n"
        "}\n"
        "docker compose -f docker-compose.prod.yml up -d --force-recreate --wait\n"
        "# a comment may say up -d --force-recreate\n"
    )

    assert len(_recreations_outside_the_function(text)) == 1
