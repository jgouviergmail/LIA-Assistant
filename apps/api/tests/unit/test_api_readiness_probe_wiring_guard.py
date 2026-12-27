"""Guard: ApiNotReady reads a probe that exists, in every stack that loads the rule.

Prometheus scrapes the API's metrics on a port of their own (``api:9091``), so
``up`` stays at 1 while every worker refuses requests: ServiceDown says « the
process answers », never « LIA serves ». ApiNotReady asks the API itself, through
``GET /ready`` (ADR-115), and the question crosses four files — the scrape job,
the blackbox module, the two compose files that name the address, the API's route
— each of which can drift alone and leave the alert silent with every test green
(ADR-119 amendment 2026-12-26).
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import pytest
import yaml

from src.api.health import health_router
from tests._repo_paths import repo_root_or_skip
from tests._routes import served_routes

pytestmark = pytest.mark.unit

REPO_ROOT = repo_root_or_skip()
JOB = "blackbox-api"
URL_VARIABLE = "BLACKBOX_API_READY_URL"
TARGETS_FILE = "/etc/prometheus/file_sd/api_ready.yml"
PROMETHEUS = "infrastructure/observability/prometheus/prometheus.yml"
BLACKBOX = "infrastructure/observability/blackbox/blackbox.yml"
RULES = "infrastructure/observability/prometheus/alerts-core.yml"


def _yaml(path: str) -> dict[str, Any]:
    document: dict[str, Any] = yaml.safe_load((REPO_ROOT / path).read_text(encoding="utf-8"))
    return document


def _jobs() -> dict[str, dict[str, Any]]:
    return {job["job_name"]: job for job in _yaml(PROMETHEUS)["scrape_configs"]}


def test_the_rule_reads_the_job_this_guard_follows() -> None:
    (rule,) = [
        rule
        for group in _yaml(RULES)["groups"]
        for rule in group["rules"]
        if rule.get("alert") == "ApiNotReady"
    ]

    assert JOB in rule["expr"]


def test_the_job_goes_through_a_module_the_exporter_knows() -> None:
    job = _jobs()[JOB]
    (module,) = job["params"]["module"]

    assert job["metrics_path"] == "/probe"
    assert job["file_sd_configs"] == [{"files": [TARGETS_FILE]}]
    assert any(r.get("replacement") == "blackbox-exporter:9115" for r in job["relabel_configs"])
    # The development API serves HTTPS with a self-signed certificate: a probe
    # that checked it would call a healthy API not ready.
    assert _yaml(BLACKBOX)["modules"][module]["http"]["tls_config"] == {
        "insecure_skip_verify": True
    }


def test_no_other_probe_stops_checking_certificates() -> None:
    """The public probe must stay strict: people's browsers are."""
    unchecked = {
        name
        for name, module in _yaml(BLACKBOX)["modules"].items()
        if module["http"].get("tls_config", {}).get("insecure_skip_verify")
    }
    readers = [
        name
        for name, job in _jobs().items()
        if unchecked.intersection(job.get("params", {}).get("module", []))
    ]

    assert readers == [JOB]


@pytest.mark.parametrize("compose", ["docker-compose.prod.yml", "docker-compose.dev.yml"])
def test_the_stack_names_the_route_the_api_serves(compose: str) -> None:
    services = _yaml(compose)["services"]
    url = urlparse(services["prometheus"]["environment"][URL_VARIABLE])
    (script,) = services["prometheus"]["command"]
    served_over_tls = "--ssl-certfile" in str(services["api"].get("command", ""))

    assert (url.hostname, url.port, url.path) == ("api", 8000, "/ready")
    assert url.scheme == ("https" if served_over_tls else "http")
    assert url.path in {route.path for route in served_routes(health_router)}
    assert URL_VARIABLE in script
    assert TARGETS_FILE in script
