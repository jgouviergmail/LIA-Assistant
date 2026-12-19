"""An explicit phone consent delta cannot verify a number or place a call."""

from enum import Enum
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictStr,
    field_validator,
    model_validator,
)
from pydantic.config import JsonDict

from src.domains.agents.registry.value_contracts import SemanticDisposition
from src.domains.shared.phone_domains import PHONE_DOMAINS, unknown_phone_domains
from src.infrastructure.phone_identity import NativePhoneCallMode
from src.infrastructure.phone_preferences import PhonePreferenceSnapshot

# Why each value names no object (the semantic census, `scripts/audit/semantic_contracts.py`).
_CHANGE = SemanticDisposition("control", "The phone settings to change, as asked")
_CONTEXT = SemanticDisposition(
    "control", "Whether the person's own call carries the chat's context: on or off"
)
_DOMAINS_OFF = SemanticDisposition(
    "control", "The domains the voice may not read: a closed vocabulary, no object"
)
_DOMAIN = SemanticDisposition("control", "One domain of the voice's closed vocabulary")
_MODE = SemanticDisposition("control", "How the person's own calls run: a closed choice")


def _disposition(disposition: SemanticDisposition) -> JsonDict:
    """A disposition in the shape a JSON schema carries it."""
    return {
        "x-semantic-disposition": {
            "category": disposition.category,
            "reason": disposition.reason,
        }
    }


class PhonePreferenceField(str, Enum):
    PREFERENCES = "phone_preferences"


class PhonePreferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra=_disposition(_CHANGE))
    rich_context_enabled: Annotated[Annotated[StrictBool, _CONTEXT] | None, _CONTEXT] = None
    disabled_domains: Annotated[
        Annotated[list[Annotated[StrictStr, _DOMAIN]], _DOMAINS_OFF] | None, _DOMAINS_OFF
    ] = Field(
        default=None,
        max_length=len(PHONE_DOMAINS),
        # The closed vocabulary, published to whoever writes the value (ADR-184).
        json_schema_extra={
            "items": {"type": "string", "enum": list(PHONE_DOMAINS), **_disposition(_DOMAIN)}
        },
    )
    call_mode: Annotated[Annotated[NativePhoneCallMode, _MODE] | None, _MODE] = None

    @field_validator("rich_context_enabled", "disabled_domains", "call_mode", mode="before")
    @classmethod
    def refuse_explicit_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("Phone settings cannot be null")
        return value

    @field_validator("disabled_domains")
    @classmethod
    def canonical_domains(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and unknown_phone_domains(value):
            raise ValueError("Choose available phone domains")
        return sorted(set(value)) if value is not None else None

    @model_validator(mode="after")
    def require_change(self) -> PhonePreferenceRequest:
        if not self.model_fields_set:
            raise ValueError("Choose at least one phone setting")
        return self


class PhonePreferencePatch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    phone_preferences: PhonePreferenceSnapshot
