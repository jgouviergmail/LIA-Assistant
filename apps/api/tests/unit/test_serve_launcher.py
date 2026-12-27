"""The production launcher supervises the workers without importing the app.

``uvicorn.main.run`` (0.48) calls ``config.load_app()`` in the SUPERVISOR before
spawning the workers, for an early "Error loading ASGI app" message, and throws
the result away. Measured on the production Raspberry Pi on 2026-09-12: the
supervisor held 437 MB (389 MB anonymous, every native library of the
application mapped) while serving no request; the demonstrator's held 407 MB.
``src.serve`` drives the same ``Config`` → ``Server`` → ``Multiprocess`` chain
minus that one call. These tests pin what the launcher must keep from the CLI
(every flag the image passes, the worker count from ``WEB_CONCURRENCY``, the
startup-failure exit code) and the one thing it must never do.
"""

from __future__ import annotations

import ast
import importlib
import re
import runpy
import sys
from pathlib import Path
from typing import Any

import pytest

from src import serve
from tests._repo_paths import repo_root_or_skip

pytestmark = pytest.mark.unit

SERVE_MODULE = Path(serve.__file__)
IMAGE_ARGV = [
    "src.main:app",
    "--host",
    "0.0.0.0",
    "--port",
    "8000",
    "--limit-max-requests",
    "10000",
    "--limit-max-requests-jitter",
    "1000",
    "--proxy-headers",
    "--forwarded-allow-ips",
    "*",
    "--timeout-graceful-shutdown",
    "20",
    "--ws",
    "websockets-sansio",
]


class _NeverImported:
    """Stands in for ``import_from_string``: the supervisor must not reach it."""

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError(f"the supervisor imported the application: {args} {kwargs}")


class _FakeMultiprocess:
    instances: list[_FakeMultiprocess] = []

    def __init__(self, config: Any, target: Any, sockets: list[Any]) -> None:
        self.config = config
        self.target = target
        self.sockets = sockets
        self.ran = False
        _FakeMultiprocess.instances.append(self)

    def run(self) -> None:
        self.ran = True


class _FakeServer:
    started = True

    def __init__(self, config: Any) -> None:
        self.config = config
        self.runs = 0

    def run(self, sockets: list[Any] | None = None) -> None:
        self.runs += 1


class TestTheFlagsTheImagePasses:
    def test_every_flag_of_the_image_maps_onto_uvicorn_config(self) -> None:
        config = serve.build_config(IMAGE_ARGV)

        assert config.app == "src.main:app"
        assert config.host == "0.0.0.0"
        assert config.port == 8000
        assert config.limit_max_requests == 10000
        assert config.limit_max_requests_jitter == 1000
        assert config.proxy_headers is True
        assert config.forwarded_allow_ips == "*"
        assert config.timeout_graceful_shutdown == 20
        assert config.ws == "websockets-sansio"

    def test_the_websocket_implementation_defaults_like_the_cli(self) -> None:
        assert serve.build_config(["src.main:app"]).ws == "auto"

    def test_workers_follow_web_concurrency_like_the_cli(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("WEB_CONCURRENCY", "4")
        assert serve.build_config(IMAGE_ARGV).workers == 4

        monkeypatch.delenv("WEB_CONCURRENCY")
        assert serve.build_config(IMAGE_ARGV).workers == 1

    def test_an_explicit_worker_count_wins_over_the_environment(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("WEB_CONCURRENCY", "4")
        assert serve.build_config([*IMAGE_ARGV, "--workers", "2"]).workers == 2

    def test_proxy_headers_default_on_like_the_cli_and_can_be_switched_off(self) -> None:
        without_flag = [flag for flag in IMAGE_ARGV if flag != "--proxy-headers"]
        assert serve.build_config(without_flag).proxy_headers is True
        assert serve.build_config([*without_flag, "--no-proxy-headers"]).proxy_headers is False


class TestTheSupervisorNeverImportsTheApplication:
    @pytest.fixture(autouse=True)
    def _fakes(self, monkeypatch: pytest.MonkeyPatch) -> None:
        _FakeMultiprocess.instances.clear()
        monkeypatch.setattr("uvicorn.config.import_from_string", _NeverImported())
        monkeypatch.setattr(serve, "Multiprocess", _FakeMultiprocess)
        monkeypatch.setattr(serve, "DrainingServer", _FakeServer)
        monkeypatch.setattr(serve.Config, "bind_socket", lambda self: "the-socket")

    def test_multi_worker_mode_binds_once_and_hands_the_workers_to_multiprocess(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("WEB_CONCURRENCY", "4")

        code = serve.main(["a.module.that.must.not.be.imported:app", "--port", "0"])

        assert code == 0
        (supervisor,) = _FakeMultiprocess.instances
        assert supervisor.ran is True
        assert supervisor.sockets == ["the-socket"]
        assert supervisor.config.workers == 4
        assert supervisor.target.__self__.config is supervisor.config
        assert supervisor.target.__func__ is _FakeServer.run

    def test_single_worker_mode_serves_in_process(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("WEB_CONCURRENCY", raising=False)

        code = serve.main(["a.module.that.must.not.be.imported:app", "--port", "0"])

        assert code == 0
        assert _FakeMultiprocess.instances == []

    def test_single_worker_startup_failure_keeps_uvicorn_exit_code(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("WEB_CONCURRENCY", raising=False)
        monkeypatch.setattr(_FakeServer, "started", False)

        assert serve.main(["a.module:app", "--port", "0"]) == serve.STARTUP_FAILURE


class TestTheServerSaysTheStopBeganBeforeWaiting:
    """A worker that starts to stop says so before uvicorn waits for its connections.

    A notification stream never ends on its own: uvicorn waited its whole graceful bound
    for it, and the scheduler's election ran meanwhile in a worker already stopping
    (production, 2026-12-26). A recycled worker (``--limit-max-requests``) receives no
    signal: only the server knows, so the server says it.
    """

    @pytest.fixture(autouse=True)
    def _no_hooks(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(serve, "_SHUTDOWN_HOOKS", [])

    async def test_the_hooks_run_before_uvicorns_own_shutdown(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        order: list[str] = []

        async def uvicorn_shutdown(self: Any, sockets: list[Any] | None = None) -> None:
            order.append("uvicorn")

        monkeypatch.setattr(serve.Server, "shutdown", uvicorn_shutdown)
        serve.on_shutdown(lambda: order.append("hook"))

        await serve.DrainingServer(config=serve.build_config(["src.main:app"])).shutdown()

        assert order == ["hook", "uvicorn"]

    async def test_a_failing_hook_never_stops_the_shutdown_nor_the_other_hooks(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        order: list[str] = []

        async def uvicorn_shutdown(self: Any, sockets: list[Any] | None = None) -> None:
            order.append("uvicorn")

        def broken() -> None:
            raise RuntimeError("boom")

        monkeypatch.setattr(serve.Server, "shutdown", uvicorn_shutdown)
        serve.on_shutdown(broken)
        serve.on_shutdown(lambda: order.append("second"))

        await serve.DrainingServer(config=serve.build_config(["src.main:app"])).shutdown()

        assert order == ["second", "uvicorn"]

    def test_a_hook_registered_twice_runs_once(self) -> None:
        def hook() -> None:
            return None

        serve.on_shutdown(hook)
        serve.on_shutdown(hook)

        assert serve._SHUTDOWN_HOOKS == [hook]

    async def test_a_spawned_worker_registers_where_its_server_reads(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """uvicorn spawns its workers, which load the launcher as ``__mp_main__`` to unpickle
        the server, while the application imports ``src.serve``: two copies, and a hook
        registered on one was never run by the server of the other (measured 2026-12-26).
        This replays multiprocessing's load (``spawn._fixup_main_from_name``)."""
        order: list[str] = []

        async def uvicorn_shutdown(self: Any, sockets: list[Any] | None = None) -> None:
            order.append("uvicorn")

        monkeypatch.setattr(serve.Server, "shutdown", uvicorn_shutdown)
        # A spawned worker holds neither the canonical module nor the package's attribute.
        package = importlib.import_module("src")
        monkeypatch.delitem(sys.modules, "src.serve")
        monkeypatch.delattr(package, "serve")
        monkeypatch.delitem(sys.modules, "__mp_main__", raising=False)
        worker_main = runpy.run_module("src.serve", run_name="__mp_main__", alter_sys=True)

        application_side = importlib.import_module("src.serve")  # what draining imports
        application_side.on_shutdown(lambda: order.append("from-import"))
        package.serve.on_shutdown(lambda: order.append("attribute"))  # ``import src.serve``
        server = worker_main["DrainingServer"](config=serve.build_config(["src.main:app"]))
        await server.shutdown()

        assert order == ["from-import", "attribute", "uvicorn"]

    def test_it_is_uvicorns_server_and_nothing_else(self) -> None:
        # main() serving through it is proven by the supervisor tests above, which
        # replace DrainingServer and find their fake as the workers' target.
        assert serve.DrainingServer.__mro__[1] is serve.Server
        assert {name for name in vars(serve.DrainingServer) if not name.startswith("__")} == {
            "shutdown"
        }


class TestTheLauncherStaysLight:
    """A launcher that imports ``src.*`` at module level pays what it exists to avoid."""

    def test_module_level_imports_never_reach_the_application(self) -> None:
        tree = ast.parse(SERVE_MODULE.read_text(encoding="utf-8"))
        offenders: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                offenders.extend(a.name for a in node.names if a.name.split(".")[0] == "src")
            elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "src":
                offenders.append(node.module or "")
        assert offenders == [], f"src.serve imports the application: {offenders}"

    def test_module_never_asks_uvicorn_to_load_the_app(self) -> None:
        tree = ast.parse(SERVE_MODULE.read_text(encoding="utf-8"))
        calls = [
            node.attr if isinstance(node, ast.Attribute) else node.id
            for node in ast.walk(tree)
            if (isinstance(node, ast.Attribute) and node.attr == "load_app")
            or (isinstance(node, ast.Name) and node.id == "import_from_string")
        ]
        assert calls == [], f"src.serve reaches the app import: {calls}"


class TestTheImageUsesIt:
    def test_dockerfile_prod_launches_through_the_light_supervisor(self) -> None:
        dockerfile = repo_root_or_skip() / "apps" / "api" / "Dockerfile.prod"
        if not dockerfile.is_file():
            pytest.skip("guard needs the full repository checkout (Dockerfile.prod).")
        text = dockerfile.read_text(encoding="utf-8")
        match = re.search(r"^CMD\s+(\[.+?\])\s*$", text, re.MULTILINE | re.DOTALL)
        assert match, "Dockerfile.prod must declare CMD in JSON exec form"
        tokens = re.findall(r'"([^"]*)"', match.group(1))

        assert tokens[:3] == ["python", "-m", "src.serve"], tokens
        assert tokens[3] == "src.main:app"
        assert "--workers" not in tokens, "WEB_CONCURRENCY governs the worker count"
        assert "--timeout-graceful-shutdown" in tokens


class TestEveryLaunchServesWebSocketsSansIO:
    """One WebSocket implementation for every way the API is launched.

    The legacy ``websockets`` implementation's keepalive ping awaits a SHIELDED
    pong future; when a peer vanishes nobody retrieves its exception, and a
    normal Live-session close was logged at ERROR as « keepalive ping timeout »
    (production, 2026-09-22). A launch left on the old implementation would
    bring the noise back for that environment alone.
    """

    @staticmethod
    def _read(*parts: str) -> str:
        path = repo_root_or_skip().joinpath(*parts)
        if not path.is_file():
            pytest.skip(f"guard needs the full repository checkout ({path.name}).")
        return path.read_text(encoding="utf-8")

    def test_the_production_image(self) -> None:
        text = self._read("apps", "api", "Dockerfile.prod")
        match = re.search(r"^CMD\s+(\[.+?\])\s*$", text, re.MULTILINE | re.DOTALL)
        assert match
        tokens = re.findall(r'"([^"]*)"', match.group(1))
        assert tokens[tokens.index("--ws") + 1] == "websockets-sansio", tokens

    def test_the_development_image(self) -> None:
        text = self._read("apps", "api", "Dockerfile.dev")
        match = re.search(r"^CMD\s+(\[.+?\])\s*$", text, re.MULTILINE)
        assert match
        tokens = re.findall(r'"([^"]*)"', match.group(1))
        assert tokens[tokens.index("--ws") + 1] == "websockets-sansio", tokens

    def test_the_development_compose_command(self) -> None:
        text = self._read("docker-compose.dev.yml")
        commands = [
            line
            for line in text.splitlines()
            if "uvicorn src.main:app" in line and "command:" in line
        ]
        assert commands, "the dev API command was not found"
        assert all("--ws websockets-sansio" in line for line in commands), commands
