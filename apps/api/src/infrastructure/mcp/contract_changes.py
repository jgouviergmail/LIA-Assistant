"""What changed in an MCP server's contract between two catalogues.

The contract is what each tool declares and accepts: its name, its input schema and its
annotations — ``declaration_fingerprint``, the identity a « never ask » choice is bound
to. A description is left out (servers reword it for cosmetic reasons), and so is the
listing order. Both sides are fingerprinted NOW, by the current code: changing how LIA
fingerprints a declaration never reads as a change of every server. A change in how the
pool normalises a tool before it is stored would — weigh it for that.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from src.infrastructure.mcp.catalogue_fingerprint import canonical_fingerprint
from src.infrastructure.mcp.confirmation import declaration_fingerprint


@dataclass(frozen=True, slots=True)
class ContractChange:
    """The tools a new catalogue added, removed and changed, each sorted by name.

    Attributes:
        added: Tools the new catalogue lists and the old one did not.
        removed: Tools the old catalogue listed and the new one does not.
        changed: Tools both list whose schema or annotations differ.
    """

    added: tuple[str, ...]
    removed: tuple[str, ...]
    changed: tuple[str, ...]

    @property
    def empty(self) -> bool:
        """Whether nothing in the contract changed."""
        return not (self.added or self.removed or self.changed)


def _declarations(tools: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """Each tool's declaration fingerprint, by name (a nameless entry is no tool)."""
    return {
        str(tool["name"]): declaration_fingerprint(tool)
        for tool in tools
        if isinstance(tool.get("name"), str) and tool["name"]
    }


def contract_change(
    previous: Sequence[Mapping[str, Any]], current: Sequence[Mapping[str, Any]]
) -> ContractChange:
    """What the current catalogue changed in the previous one's contract.

    Args:
        previous: The tools LIA knew.
        current: The tools the server now lists.

    Returns:
        The added, removed and changed tool names.
    """
    before, after = _declarations(previous), _declarations(current)
    return ContractChange(
        added=tuple(sorted(after.keys() - before.keys())),
        removed=tuple(sorted(before.keys() - after.keys())),
        changed=tuple(sorted(n for n in before.keys() & after.keys() if before[n] != after[n])),
    )


def contract_fingerprint(tools: Sequence[Mapping[str, Any]]) -> str:
    """One identity for a whole contract (descriptions and order left out).

    Args:
        tools: A catalogue's tools.

    Returns:
        A stable hexadecimal digest.
    """
    return canonical_fingerprint(sorted(_declarations(tools).items()))
