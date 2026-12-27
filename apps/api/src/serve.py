"""Production launcher: uvicorn's supervisor without the application inside it.

``uvicorn.main.run`` (0.48) imports the ASGI application in the SUPERVISOR
before it spawns the workers — ``config.load_app()`` exists for an early
"Error loading ASGI app" message and its result is discarded. The supervisor
then keeps every module of the application resident for the life of the
container while serving no request. Measured on the production Raspberry Pi on
2026-09-12: 437 MB (389 MB anonymous, grpc / PyMuPDF / numpy mapped) for the
supervisor of ``lia-api-prod``, 407 MB for the demonstrator's.

This module drives the very chain the CLI drives — ``Config`` → ``Server`` →
``Multiprocess`` with the listening socket bound once in the parent — and
never calls ``load_app``. What it gives up is the early import error: a worker
that cannot import the application dies at startup, the supervisor restarts
it, and the container's health check turns red, which is the verdict the
deploy reads (ADR-250). Flags are the CLI's, one to one, so the image's
``CMD`` keeps reading like a uvicorn command line and the graceful-shutdown
guard keeps finding ``--timeout-graceful-shutdown`` where it looks for it.

The module imports NOTHING from ``src`` at module level, by construction and
under an AST guard (``tests/unit/test_serve_launcher.py``): the whole point is
that the supervisor never pays the application's import.

Its server is uvicorn's with one addition, ``DrainingServer``: the moment uvicorn
decides to stop a worker — a signal, or ``--limit-max-requests``, which sends none —
the hooks the application registered through :func:`on_shutdown` run, BEFORE uvicorn
waits for the open connections. The dependency points from the application to this
module, never back (``startup/draining``).

Usage (the production image's ``CMD``)::

    python -m src.serve src.main:app --host 0.0.0.0 --port 8000 \\
        --limit-max-requests 10000 --limit-max-requests-jitter 1000 \\
        --proxy-headers --forwarded-allow-ips '*' --timeout-graceful-shutdown 20 \\
        --ws websockets-sansio

The worker count follows ``WEB_CONCURRENCY`` exactly as uvicorn's ``Config``
reads it; ``--workers`` overrides it. Reload is deliberately not offered:
development runs the uvicorn CLI (``Dockerfile.dev``), where the supervisor's
import is the reloader's job.
"""

from __future__ import annotations

import argparse
import socket
import sys
from collections.abc import Callable, Sequence

import structlog
from uvicorn import Config, Server
from uvicorn.config import WS_PROTOCOLS
from uvicorn.main import STARTUP_FAILURE
from uvicorn.supervisors import Multiprocess

__all__ = ["STARTUP_FAILURE", "DrainingServer", "build_config", "main", "on_shutdown"]

DEFAULT_APP = "src.main:app"

logger = structlog.get_logger(__name__)

#: What runs, in a worker, the moment uvicorn decides to stop it — before it waits for the
#: open connections. Filled by the application in the worker (``startup/draining``); this
#: module never imports it, the application registers itself here.
_SHUTDOWN_HOOKS: list[Callable[[], None]] = []

# ``python -m src.serve`` runs this file as ``__main__``, and uvicorn SPAWNS its workers, which
# load it again as ``__mp_main__`` to unpickle the server: the application's
# ``from src.serve import on_shutdown`` would then import a second copy, whose hooks this
# server never reads (measured 2026-12-26 in a real spawn: a hook registered in the worker,
# none run). Under its canonical name too, in ``sys.modules`` and on its package (or
# ``import src.serve`` then ``src.serve.x`` would not find it), this module is the one copy
# both sides reach. Nothing is imported here: the package is the one runpy already loaded.
if __name__ in ("__main__", "__mp_main__"):
    _canonical = sys.modules.setdefault("src.serve", sys.modules[__name__])
    if (_package := sys.modules.get("src")) is not None:
        vars(_package).setdefault("serve", _canonical)


def on_shutdown(hook: Callable[[], None]) -> None:
    """Have ``hook`` run when this worker starts to stop, whatever stops it.

    A stop signal reaches the application through its own handler; a worker recycled by
    ``--limit-max-requests`` receives none, and only the server knows: this is where it
    says so. Registering the same hook twice registers it once.

    Args:
        hook: A synchronous function; its failure is logged, never raised.
    """
    if hook not in _SHUTDOWN_HOOKS:
        _SHUTDOWN_HOOKS.append(hook)


class DrainingServer(Server):
    """uvicorn's server, saying the stop began before waiting for the open connections."""

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        """Run the stop hooks, then uvicorn's own shutdown, unchanged.

        Args:
            sockets: The listening sockets, as uvicorn passes them.
        """
        for hook in tuple(_SHUTDOWN_HOOKS):
            try:
                hook()
            except Exception as error:
                logger.warning(
                    "server_shutdown_hook_failed",
                    hook=getattr(hook, "__qualname__", type(hook).__name__),
                    error_type=type(error).__name__,
                )
        await super().shutdown(sockets=sockets)


def _parser() -> argparse.ArgumentParser:
    """The subset of uvicorn's command line the production image uses."""
    parser = argparse.ArgumentParser(
        prog="python -m src.serve",
        description="Serve the LIA API under uvicorn's multiprocess supervisor "
        "without importing the application in the supervisor.",
    )
    parser.add_argument("app", nargs="?", default=DEFAULT_APP, help="ASGI import string")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument(
        "--workers",
        type=int,
        default=None,
        help="Worker processes; defaults to WEB_CONCURRENCY, then 1 (uvicorn's rule).",
    )
    parser.add_argument("--limit-max-requests", type=int, default=None)
    parser.add_argument("--limit-max-requests-jitter", type=int, default=0)
    parser.add_argument(
        "--proxy-headers",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Trust X-Forwarded-* headers (uvicorn's default: on).",
    )
    parser.add_argument("--forwarded-allow-ips", default=None)
    parser.add_argument("--timeout-graceful-shutdown", type=int, default=None)
    parser.add_argument(
        "--ws",
        default="auto",
        choices=sorted(WS_PROTOCOLS),
        help="WebSocket implementation (uvicorn's --ws).",
    )
    return parser


def build_config(argv: Sequence[str] | None = None) -> Config:
    """Translate the command line into a uvicorn ``Config``, flag for flag.

    Args:
        argv: Arguments without the program name; ``None`` reads ``sys.argv``.

    Returns:
        The configuration uvicorn's CLI would have built for the same flags.
    """
    args = _parser().parse_args(argv)
    return Config(
        args.app,
        host=args.host,
        port=args.port,
        workers=args.workers,
        limit_max_requests=args.limit_max_requests,
        limit_max_requests_jitter=args.limit_max_requests_jitter,
        proxy_headers=args.proxy_headers,
        forwarded_allow_ips=args.forwarded_allow_ips,
        timeout_graceful_shutdown=args.timeout_graceful_shutdown,
        ws=args.ws,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the server; the supervisor binds the socket and never imports the app.

    Args:
        argv: Arguments without the program name; ``None`` reads ``sys.argv``.

    Returns:
        The process exit code: ``0``, or uvicorn's ``STARTUP_FAILURE`` when a
        single in-process server never reached the started state.
    """
    config = build_config(argv)
    server = DrainingServer(config=config)
    try:
        if config.workers > 1:
            sock = config.bind_socket()
            Multiprocess(config, target=server.run, sockets=[sock]).run()
            return 0
        server.run()
    except KeyboardInterrupt:  # pragma: no cover - operator interrupt
        return 0
    return 0 if server.started else STARTUP_FAILURE


if __name__ == "__main__":  # pragma: no cover - process entry point
    sys.exit(main())
