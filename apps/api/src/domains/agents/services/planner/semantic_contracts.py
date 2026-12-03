"""Compact published field roles and presence constraints for planning."""

from collections.abc import Sequence

from src.domains.agents.registry.catalogue import OutputFieldSchema
from src.domains.agents.registry.value_contracts import semantic_role_dict as semantic_role_dict


def output_contracts(outputs: Sequence[OutputFieldSchema]) -> list[dict[str, object]]:
    contracts: list[dict[str, object]] = []
    for output in outputs:
        contract: dict[str, object] = {"path": output.path}
        if output.nullable:
            contract["nullable"] = True
        if output.semantic_role is not None:
            contract["semantic_role"] = semantic_role_dict(output.semantic_role)
        if len(contract) > 1:
            contracts.append(contract)
    return contracts
