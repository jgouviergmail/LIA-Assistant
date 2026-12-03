"""Small explicit input alternatives, shared by execution and source discovery."""

from dataclasses import dataclass
from typing import Literal

InputContext = Literal["position"]


@dataclass(frozen=True)
class InputAlternative:
    """One conjunction of meaningful parameters and independently resolved context.

    Parameters are public callable names; context is never an invented parameter
    or a claim that a request already contains it. Alternatives are disjunctive.
    """

    parameters: tuple[str, ...]
    context: tuple[InputContext, ...] = ()

    def __post_init__(self) -> None:
        if not self.parameters or any(not name.strip() for name in self.parameters):
            raise ValueError("An input alternative needs named public parameters")
        if len(set(self.parameters)) != len(self.parameters):
            raise ValueError("An input alternative repeats a parameter")
        if len(set(self.context)) != len(self.context) or set(self.context) - {"position"}:
            raise ValueError("An input alternative has invalid context requirements")

    def to_dict(self) -> dict[str, list[str]]:
        """Publish only the contract, never a value or an assumed context."""
        result = {"parameters": list(self.parameters)}
        if self.context:
            result["context"] = list(self.context)
        return result


def is_param_empty(value: object) -> bool:
    """Whether a criterion is absent, retaining legitimate zero and false values."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, list):
        return not value or all(is_param_empty(item) for item in value)
    return False
