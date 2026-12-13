"""Parameter constructors shared by mailbox draft catalogue operations."""

from src.domains.agents.registry.catalogue import ParameterSchema
from src.domains.agents.registry.consumer_roles import CHAIN_AN_EMAIL, EMAIL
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
    tool resolves a contact NAME the plan writes itself. A chained value is judged by the
    e-mail role (ADR-335 amendment): a chained name is refused, its address named."""
    return ParameterSchema(
        name=name,
        type="string",
        required=required,
        description=f"{description}. {CHAIN_AN_EMAIL}",
        semantic_type="email_address",
        semantic_role=EMAIL,
    )
