"""The model named by an observed request, independent of pricing and current settings."""

from dataclasses import dataclass
from typing import TYPE_CHECKING, Self

from src.core.debug_observation import observation_active
from src.core.field_names import FIELD_LLM_PROVIDER
from src.infrastructure.llm.inference_params import requested_model
from src.infrastructure.llm.usage_metadata import model_name_of

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel


@dataclass(frozen=True, slots=True)
class ObservedModel:
    """Small technical snapshot; never retains a client or its credentials."""

    provider: str | None
    requested: str | None

    @classmethod
    def from_client(cls, client: BaseChatModel) -> Self | None:
        """Capture the actual client before an extraction leaves for its provider."""
        if not observation_active():
            return None
        try:
            provider = (client.metadata or {}).get(FIELD_LLM_PROVIDER)
            return cls(provider if isinstance(provider, str) else None, model_name_of(client))
        except Exception:
            # A client may expose a raising property. Optional diagnostics cannot fail its call.
            return None

    @classmethod
    def from_embedding(cls, provider: str | None, model: str) -> Self | None:
        """An embedding adapter sends its configured model directly to its own provider."""
        return cls(provider, model) if provider and observation_active() else None

    @classmethod
    def from_invocation(cls, metadata: dict[str, object], params: object) -> Self:
        """Called only by an admitted lazy observation at model start."""
        provider = metadata.get(FIELD_LLM_PROVIDER)
        model = requested_model(params if isinstance(params, dict) else None) or requested_model(
            {"model": metadata.get("ls_model_name")}
        )
        return cls(provider if isinstance(provider, str) else None, model)

    def fields(self) -> dict[str, object]:
        """Omit unobserved fields so a later receipt can complete the identity."""
        return {
            key: value
            for key, value in (("provider", self.provider), ("requested_model", self.requested))
            if value
        }
