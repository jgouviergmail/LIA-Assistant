"""Parameter constructors shared by mailbox draft catalogue operations."""

from src.domains.agents.registry.catalogue import ParameterSchema
from src.domains.agents.registry.value_contracts import SemanticDisposition


def _text_param(
    name: str, description: str, meaning: SemanticDisposition, *, required: bool = False
) -> ParameterSchema:
    """A free-text parameter, with why it names no object."""
    return ParameterSchema(
        name=name,
        type="string",
        required=required,
        description=description,
        semantic_disposition=meaning,
    )


def _recipients(name: str, description: str, *, required: bool = False) -> ParameterSchema:
    """Recipients typed like send_email_tool's: a contacts step may feed them, and the
    tool resolves a contact NAME itself."""
    return ParameterSchema(
        name=name,
        type="string",
        required=required,
        description=description,
        semantic_type="email_address",
    )
