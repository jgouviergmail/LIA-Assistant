"""What the planner's link generator proposes between two real offered manifests.

The relation proofs of the native semantics (lot 5c) ask one question of the production
generator (``expansion_service.generate_jinja2_suggestions``): with exactly these two tools
offered in the turn, which earlier output does it propose for one consumer leaf? A positive
path names the producer's reference; a refused neighbour proposes nothing.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from src.core.context import request_tool_manifests_ctx
from src.domains.agents.registry.catalogue import ToolManifest
from src.domains.agents.semantic.expansion_service import generate_jinja2_suggestions


@contextmanager
def offered(*manifests: ToolManifest) -> Iterator[None]:
    """Offer exactly ``manifests`` for the duration of the block, as a turn does."""
    token = request_tool_manifests_ctx.set(list(manifests))
    try:
        yield
    finally:
        request_tool_manifests_ctx.reset(token)


def suggested(source: ToolManifest, consumer: ToolManifest, leaf: str) -> list[str]:
    """The references proposed for ``consumer``'s ``leaf`` from a step named ``source``.

    Args:
        source: The earlier step's tool.
        consumer: The tool whose leaf is to be filled.
        leaf: The consumer's parameter path (``request.after[]``, ``add_to_groups[]``...).

    Returns:
        The proposed references, in the generator's own order.
    """
    with offered(source, consumer):
        return generate_jinja2_suggestions(
            consumer.name, leaf, ["source"], step_tool_mapping={"source": source.name}
        )
