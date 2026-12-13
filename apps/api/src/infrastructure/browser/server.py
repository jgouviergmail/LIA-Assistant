"""LIA's browser service: ONE sandboxed Chromium, bound for every API worker (ADR-059 (h)).

``python -m src.infrastructure.browser.server`` is the ``browser`` service's command, run from
the API's own image: the Playwright the workers ``connect()`` with and the engine they drive
are the API's by construction, and ``connect()`` requires the same major and minor version.

It launches Chromium inside its own sandbox (the service's seccomp profile lets it build its
user namespaces), its traffic through the egress proxy, binds it on the internal network, and
publishes the bound address in a file the API reads. The address's path is a random token,
the capability to drive the browser, read only by the containers that mount that file. A
browser that goes away ends the process with a failure: the restart policy starts another,
which publishes another address, and the workers reconnect (``pool._ensure_browser_locked``).

It reads none of the API's configuration — a renderer that escaped would otherwise find the
API's secrets in its environment — only its own variables, which compose sets:

- ``BROWSER_SERVER_ENDPOINT_FILE``: where it publishes its address;
- ``BROWSER_SERVER_HOST`` / ``BROWSER_SERVER_PORT``: the name and port the API reaches it by;
- ``BROWSER_CHROMIUM_SANDBOX``: ``false`` only on a host without user namespaces;
- ``BROWSER_EGRESS_PROXY``: the proxy every request leaves through;
- ``BROWSER_CHROMIUM_EXECUTABLE`` (set by the image) and ``LOG_LEVEL``.

Measured on Playwright 1.63 (2026-12-06): ``bind`` serves several clients at once, each in
its own contexts (their cookies apart); routes run in the client; CDP passes. Every client
SEES every context of the browser: the pool never lists them.
"""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import structlog

from src.core.constants import (
    BROWSER_CHROMIUM_SANDBOX_DEFAULT,
    BROWSER_EGRESS_PROXY_DEFAULT,
    BROWSER_SERVER_HOST_DEFAULT,
    BROWSER_SERVER_PORT_DEFAULT,
)
from src.infrastructure.browser.launch import launch_chromium

logger = structlog.get_logger(__name__)

#: The session name the bound browser takes.
_SESSION_NAME = "lia"
#: Every interface of the container: the service's only network is the internal one.
_ALL_INTERFACES = "0.0.0.0"  # noqa: S104 — the service's network is internal
_TRUE = frozenset({"1", "true", "yes", "on"})
_FALSE = frozenset({"0", "false", "no", "off"})


@dataclass(frozen=True, slots=True)
class ServiceConfig:
    """What the service needs, read from its own environment.

    Attributes:
        endpoint_file: Where the address is published.
        host: The name the API reaches the service by.
        port: The port the browser is bound on (0: any free one).
        sandbox: Whether Chromium builds its own sandbox.
        proxy: The egress proxy; None reaches out directly.
        executable: The engine's binary; None starts Playwright's bundled build.
    """

    endpoint_file: Path
    host: str
    port: int
    sandbox: bool
    proxy: str | None
    executable: str | None

    @classmethod
    def from_environ(cls, environ: Mapping[str, str]) -> ServiceConfig:
        """Read the service's variables, each validated, each with its default.

        Args:
            environ: The process environment.

        Returns:
            The configuration.

        Raises:
            SystemExit: A variable is missing or unreadable: the service says which.
        """
        endpoint = environ.get("BROWSER_SERVER_ENDPOINT_FILE", "").strip()
        if not endpoint:
            raise SystemExit("BROWSER_SERVER_ENDPOINT_FILE names no file: no worker could find it")
        return cls(
            endpoint_file=Path(endpoint),
            host=environ.get("BROWSER_SERVER_HOST", "").strip() or BROWSER_SERVER_HOST_DEFAULT,
            port=_port(environ.get("BROWSER_SERVER_PORT", "")),
            sandbox=_flag(environ.get("BROWSER_CHROMIUM_SANDBOX", "")),
            proxy=environ.get("BROWSER_EGRESS_PROXY", BROWSER_EGRESS_PROXY_DEFAULT).strip() or None,
            executable=environ.get("BROWSER_CHROMIUM_EXECUTABLE", "").strip() or None,
        )


def _port(raw: str) -> int:
    """``BROWSER_SERVER_PORT``: its default when unset, a port number otherwise."""
    if not raw.strip():
        return BROWSER_SERVER_PORT_DEFAULT
    if raw.strip().isdigit() and int(raw) <= 65535:
        return int(raw)
    raise SystemExit("BROWSER_SERVER_PORT is no port number")


def _flag(raw: str) -> bool:
    """``BROWSER_CHROMIUM_SANDBOX``: its default when unset, a boolean word otherwise."""
    word = raw.strip().lower()
    if not word:
        return BROWSER_CHROMIUM_SANDBOX_DEFAULT
    if word in _TRUE or word in _FALSE:
        return word in _TRUE
    raise SystemExit("BROWSER_CHROMIUM_SANDBOX is no boolean (true or false)")


def published_address(bound: str, host: str) -> str:
    """The address the API reaches the bound browser by: its port and token kept, its host ours.

    Args:
        bound: The address ``bind`` answered (``ws://0.0.0.0:<port>/<token>``).
        host: The name the API reaches the service by.

    Returns:
        ``ws://<host>:<port>/<token>``.
    """
    parts = urlsplit(bound)
    return urlunsplit(parts._replace(netloc=f"{host}:{parts.port}"))


def publish(address: str, path: Path) -> None:
    """Write the address whole or not at all: a worker never reads half of one.

    Args:
        address: The address to publish.
        path: The file the API reads it from.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f".{path.name}.partial")
    partial.write_text(address, encoding="utf-8")
    os.replace(partial, path)


async def serve(config: ServiceConfig) -> None:
    """Launch, bind and publish the browser, then wait for a stop or for its end.

    Args:
        config: The service's configuration.

    Raises:
        SystemExit: The browser went away unasked: a failure, so the restart policy starts
            a new one.
    """
    from playwright.async_api import async_playwright

    async with async_playwright() as playwright:
        browser = await launch_chromium(
            playwright, executable=config.executable, sandbox=config.sandbox, proxy=config.proxy
        )
        ended = asyncio.Event()
        stop_asked = asyncio.Event()
        browser.on("disconnected", lambda _browser: ended.set())

        def stop() -> None:
            stop_asked.set()
            ended.set()

        loop = asyncio.get_running_loop()
        for signum in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(signum, stop)
        try:
            bound = await browser.bind(_SESSION_NAME, host=_ALL_INTERFACES, port=config.port)
            address = published_address(str(bound["endpoint"]), config.host)
            await asyncio.to_thread(publish, address, config.endpoint_file)
            logger.info(
                "browser_server_ready",
                chromium=browser.version,
                sandbox=config.sandbox,
                proxied=config.proxy is not None,
            )
            await ended.wait()
        finally:
            for signum in (signal.SIGTERM, signal.SIGINT):
                loop.remove_signal_handler(signum)
            # A stale address would send the workers to a browser that is gone.
            with suppress(FileNotFoundError):
                await asyncio.to_thread(config.endpoint_file.unlink)
            if browser.is_connected():
                await browser.close()
    if not stop_asked.is_set():
        logger.warning("browser_server_browser_lost")
        raise SystemExit(1)
    logger.info("browser_server_stopped")


def _configure_logging(level_name: str) -> None:
    """JSON lines on stdout, the API's shape, without the API's configuration."""
    level = logging.getLevelNamesMapping().get(level_name.strip().upper(), logging.INFO)
    structlog.configure(
        processors=[
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stdout),
    )


def main() -> None:
    """Run the browser service until it is stopped or its browser ends."""
    _configure_logging(os.environ.get("LOG_LEVEL", "INFO"))
    asyncio.run(serve(ServiceConfig.from_environ(os.environ)))


if __name__ == "__main__":
    main()
