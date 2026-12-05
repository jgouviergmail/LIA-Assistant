"""The production image's stop budget must fit inside ``stop_grace_period``.

Uvicorn shuts down in two SEQUENTIAL phases (``uvicorn.server.Server.shutdown``):
it first waits for in-flight connections, bounded by ``--timeout-graceful-shutdown``,
and only THEN runs the lifespan shutdown, where ADR-117 drains chat producers and
generic background tasks. The two budgets ADD UP, and Docker SIGKILLs the container
once ``stop_grace_period`` elapses.

Without ``--timeout-graceful-shutdown`` the first phase has NO bound, and an open
SSE stream never completes on its own: the wait is infinite, the lifespan shutdown
never runs, and the drain ADR-117 pays for is never reached. Measured on production
over 7 days (2026-07-29 → 2026-08-05): 31 of ~42 stops ended in
``Container failed to exit within 1m30s of signal 15 - using the force``.

Reproduced in an isolated container (2026-08-05), uvicorn as PID 1, one open SSE
stream:

* without the flag  → ``Waiting for connections to close``, then SIGKILL at the
  Docker timeout;
* with the flag     → ``Task cancelled, timeout graceful shutdown exceeded`` and
  a clean exit.

The flag only works when uvicorn IS the signalled process: the entrypoint's
``exec "$@"`` is what makes that true, so this guard checks it too — a plain
``"$@"`` would leave the shell holding PID 1 and swallow SIGTERM, which is
precisely how the first de-risking run of this fix measured a false negative.

Every compose service running that image is summed: production, and the
demonstrator, which runs it unmodified — and declared no period at all, so
Docker's 10 s default would have SIGKILLed its drain midway (review 12 of
the ADR-323 lot). The dev API is summed too, from its own compose command: it
held 90 s against a 110 s sum until the drain learned to close what it stops
(ADR-117 amendment 2026-12-04).
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest
import yaml

from src.core.constants import (
    DEFAULT_BACKGROUND_RUNS_DRAIN_TIMEOUT_SECONDS,
    DEFAULT_SHUTDOWN_BACKGROUND_TASKS_TIMEOUT_SECONDS,
    EXECUTION_REPORT_TIMEOUT_SECONDS,
    EXECUTION_STOP_JOIN_SECONDS,
)
from src.domains.radio.constants import LOOP_STOP_TIMEOUT_S
from src.infrastructure.async_utils import BACKGROUND_TASKS_CANCEL_JOIN_TIMEOUT_S
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

REPO_ROOT = repo_root_or_skip()
API_DOCKERFILE = REPO_ROOT / "apps" / "api" / "Dockerfile.prod"
API_ENTRYPOINT = REPO_ROOT / "apps" / "api" / "docker-entrypoint.sh"
COMPOSE_PROD = REPO_ROOT / "docker-compose.prod.yml"
COMPOSE_DEMO = REPO_ROOT / "docker-compose.demo-instance.yml"
COMPOSE_DEV = REPO_ROOT / "docker-compose.dev.yml"

# Every compose service that runs the production image — its CMD, hence its
# connection wait, and its lifespan drains.
PRODUCTION_IMAGE_SERVICES = [
    pytest.param(COMPOSE_PROD, "api", id="prod-api"),
    pytest.param(COMPOSE_DEMO, "demo-instance-api", id="demo-instance-api"),
]

# Seconds kept between the summed shutdown budget and the SIGKILL deadline, to
# cover interpreter teardown and the 0.1s poll granularity of uvicorn's loop.
SIGKILL_SAFETY_MARGIN_SECONDS = 5


def _api_cmd() -> list[str]:
    """The production CMD, as a token list (JSON exec form)."""
    text = API_DOCKERFILE.read_text(encoding="utf-8")
    match = re.search(r"^CMD\s+(\[.+?\])\s*$", text, re.MULTILINE | re.DOTALL)
    assert match, "Dockerfile.prod must declare CMD in JSON exec form"
    import json

    tokens: list[str] = json.loads(match.group(1))
    return tokens


def _flag_value(tokens: list[str], flag: str) -> str | None:
    """Value of ``--flag value`` in an exec-form CMD, or None when absent."""
    for index, token in enumerate(tokens):
        if token == flag:
            return tokens[index + 1] if index + 1 < len(tokens) else None
        if token.startswith(f"{flag}="):
            return token.split("=", 1)[1]
    return None


def _service(compose_path: Path, service: str) -> dict[str, object]:
    """The definition of ``service`` in ``compose_path``."""
    compose = yaml.safe_load(compose_path.read_text(encoding="utf-8"))
    definition = (compose.get("services") or {}).get(service)
    assert isinstance(definition, dict), f"{compose_path.name} has no {service} service"
    return definition


def _lifespan_drain_seconds() -> float:
    """Every bounded wait of the lifespan shutdown, in the order it runs.

    The drain of the executions a worker holds — the wait for their own end, then
    the stop and join of those still running (ADR-117 amendment 2026-12-04) —,
    generic tasks and the join of those it cancelled (A05), the radio's session
    loops (ADR-324), and the last read of what the worker leaves open.
    """
    return (
        DEFAULT_BACKGROUND_RUNS_DRAIN_TIMEOUT_SECONDS
        + EXECUTION_STOP_JOIN_SECONDS
        + DEFAULT_SHUTDOWN_BACKGROUND_TASKS_TIMEOUT_SECONDS
        + BACKGROUND_TASKS_CANCEL_JOIN_TIMEOUT_S
        + LOOP_STOP_TIMEOUT_S
        + EXECUTION_REPORT_TIMEOUT_SECONDS
    )


def _stop_grace_period_seconds(compose_path: Path, service: str) -> int:
    """``stop_grace_period`` of ``service`` in ``compose_path``, in seconds."""
    raw = _service(compose_path, service).get("stop_grace_period")
    assert raw is not None, f"{service} in {compose_path.name} must declare stop_grace_period"
    text = str(raw).strip()
    match = re.fullmatch(r"(?P<value>\d+)(?P<unit>[smh]?)", text)
    assert match, f"unsupported stop_grace_period format: {text!r}"
    factor = {"": 1, "s": 1, "m": 60, "h": 3600}[match.group("unit")]
    return int(match.group("value")) * factor


class TestGracefulShutdownBudget:
    """The connection-wait phase must be bounded, and the total must fit."""

    def test_cmd_bounds_the_connection_wait_phase(self) -> None:
        """An unbounded wait never reaches the lifespan drain (prod: 31 SIGKILLs)."""
        value = _flag_value(_api_cmd(), "--timeout-graceful-shutdown")

        assert value is not None, (
            "uvicorn must run with --timeout-graceful-shutdown: without it an open "
            "SSE stream blocks shutdown forever and Docker SIGKILLs the container "
            "before the ADR-117 drain ever runs."
        )
        assert (
            value.isdigit() and int(value) > 0
        ), f"--timeout-graceful-shutdown must be a positive number of seconds, got {value!r}"

    @pytest.mark.parametrize(("compose_path", "service"), PRODUCTION_IMAGE_SERVICES)
    def test_the_service_runs_the_command_this_guard_reads(
        self, compose_path: Path, service: str
    ) -> None:
        """The connection wait is read from ``Dockerfile.prod``: a service that
        builds another file, or overrides the command, would escape the sum."""
        definition = _service(compose_path, service)
        build = definition.get("build")

        assert isinstance(build, dict) and build.get("dockerfile") == "Dockerfile.prod"
        assert "command" not in definition and "entrypoint" not in definition

    @pytest.mark.parametrize(("compose_path", "service"), PRODUCTION_IMAGE_SERVICES)
    def test_summed_budget_fits_within_stop_grace_period(
        self, compose_path: Path, service: str
    ) -> None:
        """Connection wait + lifespan drain + margin must precede SIGKILL."""
        value = _flag_value(_api_cmd(), "--timeout-graceful-shutdown")
        assert value is not None  # covered by the test above
        connection_wait = int(value)

        lifespan_drain = _lifespan_drain_seconds()
        total = connection_wait + lifespan_drain + SIGKILL_SAFETY_MARGIN_SECONDS
        grace = _stop_grace_period_seconds(compose_path, service)

        assert total <= grace, (
            f"{service}: shutdown budget {total}s (connection wait {connection_wait}s + lifespan "
            f"drain {lifespan_drain}s + {SIGKILL_SAFETY_MARGIN_SECONDS}s margin) exceeds "
            f"stop_grace_period {grace}s: the phases are SEQUENTIAL in "
            f"uvicorn.server.Server.shutdown, so raising one means lowering the other "
            f"or raising stop_grace_period."
        )

    def test_the_dev_service_fits_the_same_budget(self) -> None:
        """The dev API stops like production; its compose command carries the wait.

        A ``docker compose up`` that recreates the API during a turn is a stop like
        any other: a grace period shorter than the sum SIGKILLs the drain, and the
        execution it was about to close stays occupied (ADR-117 amendment 2026-12-04).
        """
        command = _service(COMPOSE_DEV, "api").get("command")
        assert isinstance(command, str), "the dev api service must declare its command"
        value = _flag_value(shlex.split(command), "--timeout-graceful-shutdown")
        assert (
            value is not None and value.isdigit() and int(value) > 0
        ), "the dev uvicorn must bound its connection wait, or the drain is never reached"
        total = int(value) + _lifespan_drain_seconds() + SIGKILL_SAFETY_MARGIN_SECONDS
        grace = _stop_grace_period_seconds(COMPOSE_DEV, "api")

        assert total <= grace, (
            f"dev api: shutdown budget {total}s exceeds stop_grace_period {grace}s: "
            f"docker would SIGKILL the drain of the executions the worker holds."
        )


class TestUvicornReceivesTheSignal:
    """--timeout-graceful-shutdown is inert unless uvicorn is the signalled process."""

    def test_entrypoint_execs_the_command(self) -> None:
        """``exec`` replaces the shell, so uvicorn keeps PID 1 and gets SIGTERM."""
        body = API_ENTRYPOINT.read_text(encoding="utf-8")

        assert re.search(r'^\s*exec\s+"\$@"', body, re.MULTILINE), (
            'docker-entrypoint.sh must end with `exec "$@"`: without exec the shell '
            "stays PID 1, receives SIGTERM itself and uvicorn never starts its "
            "graceful shutdown — the flag then measures as a no-op."
        )
