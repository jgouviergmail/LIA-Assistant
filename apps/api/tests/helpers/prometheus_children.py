"""Clear every labelled Prometheus series for one test, and give them back afterwards.

A module asserting exact counter values wants a registry holding no series left by an
earlier test. Clearing the children of every collector does that, but it also removes
the series the application exports at zero when it is imported (``export_at_zero``,
ADR-119): left cleared, every later test of the same worker reads a registry no boot
would produce. The children are therefore put back as they were once the test ends,
whatever its outcome, and what the test counted leaves with it.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from prometheus_client import REGISTRY

__all__ = ["cleared_prometheus_children"]


@contextmanager
def cleared_prometheus_children() -> Iterator[None]:
    """Run a block with no labelled series in the global registry, then restore them.

    Yields:
        Nothing: inside the block every labelled collector starts with no child.
    """
    held: list[tuple[dict[object, object], dict[object, object]]] = []
    # The registry keeps no public list of its collectors: this is the same private
    # map the modules read before this helper, in ONE place now.
    for collector in list(REGISTRY._collector_to_names):
        children = getattr(collector, "_metrics", None)
        if isinstance(children, dict):
            held.append((children, dict(children)))
            children.clear()
    try:
        yield
    finally:
        for children, before in held:
            children.clear()
            children.update(before)
