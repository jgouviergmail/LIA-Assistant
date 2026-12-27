"""
LLM Configuration Admin API schemas.

Pydantic models for request/response validation in the LLM config admin API.

Created: 2026-03-08
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.core.llm_agent_config import LLMAgentConfig

# Re-exported so import-time consumers can reference the intent from here.
from src.core.reasoning_intent import ReasoningIntent, intent_from_legacy, is_intent_shape

__all__ = [
    "LLMConfigListResponse",
    "LLMTypeConfig",
    "LLMTypeConfigUpdate",
    "LLMTypeInfo",
    "ModelCapabilities",
    "OllamaModelCapabilities",
    "OllamaModelsResponse",
    "ProviderKeyStatus",
    "ProviderKeyUpdate",
    "ProviderKeysResponse",
    "ProviderModelsMetadata",
    "ReasoningBudgetBounds",
    "ReasoningIntent",
]

# --- Provider Keys ---


class ProviderKeyStatus(BaseModel):
    """Status of a provider's API key configuration."""

    provider: str
    display_name: str
    has_db_key: bool
    masked_key: str | None = None  # "sk-...abc" (last 4 chars)
    updated_at: datetime | None = None


class ProviderKeysResponse(BaseModel):
    """Response for listing all provider key statuses."""

    providers: list[ProviderKeyStatus]


class ProviderKeyUpdate(BaseModel):
    """Request to update a provider's API key."""

    key: str = Field(min_length=1, max_length=500)


# --- LLM Type Config ---


class LLMTypeInfo(BaseModel):
    """Metadata for an LLM type (static, from registry)."""

    llm_type: str
    display_name: str
    category: str
    description_key: str
    required_capabilities: list[str]
    power_tier: str | None = Field(
        None,
        description=(
            "The weight of the model the slot needs, declared per slot and drawn as the "
            "card's tint: low, medium, high, or null for none"
        ),
    )
    required_kind: Literal["chat", "image", "audio", "realtime", "tts", "embedding", "decision"] = (
        Field(
            default="chat",
            description=(
                "The kind of model this LLM type expects. Drives the kinds= filter "
                "applied by the frontend when fetching /llm-config/metadata."
            ),
        )
    )


class LLMTypeConfig(BaseModel):
    """Complete config view for a single LLM type."""

    llm_type: str
    info: LLMTypeInfo
    effective: LLMAgentConfig  # Merged: defaults + overrides
    overrides: dict[str, Any]  # Non-null override fields from DB
    defaults: LLMAgentConfig  # Effective defaults before persisted overrides
    is_overridden: bool  # True if at least one DB override exists


class LLMTypeConfigUpdate(BaseModel):
    """Request to update an LLM type's config (full replace semantics).

    Each PUT replaces the entire override row. null = inherit the default.
    The frontend always sends the complete state of overrides.
    """

    provider: (
        Literal[
            "openai",
            "anthropic",
            "deepseek",
            "perplexity",
            "ollama",
            "gemini",
            "qwen",
            "elevenlabs",
            "edge",
            "typesafe",
            "fishaudio",
        ]
        | None
    ) = None
    model: str | None = None
    temperature: float | None = Field(None, ge=0.0, le=2.0)
    top_p: float | None = Field(None, ge=0.0, le=1.0)
    frequency_penalty: float | None = Field(None, ge=-2.0, le=2.0)
    presence_penalty: float | None = Field(None, ge=-2.0, le=2.0)
    max_tokens: int | None = Field(None, gt=0)
    writing_input_tokens: int | None = Field(
        default=None, gt=0, le=2**31 - 1, description="Override the Writing input token ceiling"
    )
    writing_framing_tokens: int | None = Field(
        default=None,
        gt=0,
        le=2**31 - 1,
        description="Override the Writing framing margin in tokens",
    )
    timeout_seconds: int | None = Field(None, gt=0)
    # ADR-278: a property of THIS slot, not of the instance. Pre-filled from
    # what the model declares; an operator only stores a value they meant to
    # differ. `None` clears the override.
    context_window: int | None = Field(None, gt=0)
    # ``None`` = clear the override. One shape for every provider (ADR-245),
    # with strict validation at the service layer
    # (``domains/llm_config/reasoning_validation.py``). The Literal on
    # ``ReasoningIntent.level`` rejects an unknown level here; the service layer
    # checks membership of the model's ladder, and the translator coerces
    # whatever survives to the nearest depth the model accepts.
    reasoning_effort: ReasoningIntent | None = None

    @field_validator("reasoning_effort", mode="before")
    @classmethod
    def _accept_legacy_reasoning_shapes(cls, value: Any) -> Any:
        """Accept a payload from a frontend that has not been redeployed yet.

        Same reason as ``LLMAgentConfig``: the admin UI and the API are deployed
        as one image here, but a cached bundle in a browser tab is not, and
        rejecting its payload with a 422 would be a puzzling failure for a
        change that did not need to break anything.
        """
        if value is None or isinstance(value, ReasoningIntent):
            return value
        if not isinstance(value, dict):
            return value
        # Intent-shaped payloads stay raw so the ``Literal`` still 422s a level
        # nobody defined; only the pre-ADR-245 shapes are mapped.
        return value if is_intent_shape(value) else intent_from_legacy(value)

    provider_config: str | None = None


class LLMConfigListResponse(BaseModel):
    """Response for listing all LLM type configs."""

    configs: list[LLMTypeConfig]


# --- Metadata (static) ---


class ReasoningBudgetBounds(BaseModel):
    """The token budget a model accepts — exactly the two numbers it accepts.

    The catalogue's own range type went with its column (ADR-245): it carried
    ``off_sentinel`` / ``dynamic_sentinel``, which became levels. What remains
    is this one -- the bounds the validator enforces, published to the UI that
    must respect them, and nothing else.
    """

    model_config = ConfigDict(extra="forbid")
    min: int = Field(..., ge=0)
    max: int = Field(..., ge=0)


class ModelCapabilities(BaseModel):
    """Capabilities metadata for a single model.

    Source of truth: ``llm_models`` DB row, exposed via
    ``GET /llm-config/metadata``.
    """

    model_id: str
    kind: Literal["chat", "image", "audio", "realtime", "tts", "embedding", "decision"]
    max_output_tokens: int
    vouched_max_output_tokens: int | None = Field(
        default=None,
        description=(
            "The output cap the request is held to: the catalogue figure a curated "
            "row vouches for (output_cap.py). None when nobody vouched for one — "
            "this rule then adds no cap (a provider branch may keep its own ceiling)"
        ),
    )
    supports_tools: bool
    supports_structured_output: bool
    supports_vision: bool
    supports_audio_input: bool = Field(
        default=False,
        description=(
            "The model's own server says it takes audio in (Ollama's ``audio`` "
            "capability): a chat model that does may fill a transcription slot, "
            "whose required kind is ``audio`` (``model_profiles.serves_kind``)."
        ),
    )
    is_reasoning_model: bool

    # Sampling parameter acceptance — drives the Configuration LLM admin UI
    # conditional rendering of sampling inputs (philosophy A — raw truth).
    # Source of truth: ``llm_models.supports_*`` columns.
    supports_temperature: bool
    supports_top_p: bool
    supports_frequency_penalty: bool
    supports_presence_penalty: bool

    # Reasoning UI driver (ADR-245): the RESOLVED profile, never the raw
    # catalogue columns. Every field below comes from
    # ``resolve_reasoning_profile`` -- the same function the runtime translator
    # and the write-path validator call -- so what the UI offers, what the API
    # accepts and what the model receives cannot disagree. Publishing the
    # catalogue's own ``reasoning_widget``/``reasoning_enum_values`` instead is
    # how the UI came to offer ``minimal`` on a model whose API refused it.
    reasoning_family: str = Field(
        default="none",
        description="Resolved translator family; 'none' when the model does not reason",
    )
    reasoning_levels: list[str] = Field(
        default_factory=list,
        description="The accepted ladder, ascending. Empty = no reasoning control at all",
    )
    reasoning_can_disable: bool = Field(
        default=True,
        description="Whether reasoning can be turned off ('none' is offerable)",
    )
    reasoning_applied_levels: dict[str, str] = Field(
        default_factory=dict,
        description=(
            "For every level of the ladder, the level this model serves it at: the "
            "runtime's own coercion, so a slot moved to this model shows what it runs"
        ),
    )
    reasoning_supports_budget: bool = Field(
        default=False,
        description="Whether an explicit token budget is expressible",
    )
    reasoning_supports_exclude: bool = Field(
        default=False,
        description="Whether exclude_from_output reaches the provider for this family",
    )
    reasoning_budget_range: ReasoningBudgetBounds | None = None
    reasoning_doc_i18n_key: str | None = None

    cost_input: float | None = None
    cost_output: float | None = None


class ProviderModelsMetadata(BaseModel):
    """Available models grouped by provider."""

    providers: dict[str, list[ModelCapabilities]]
    live_catalogues: dict[str, list[str]] = Field(
        default_factory=dict,
        description=(
            "Providers whose catalogue is their own server's (Ollama), when configured, "
            "each with the kinds — among those asked for — a model it holds could be "
            "of. The form offers such a provider to a slot of one of those kinds even "
            "when ``providers`` lists none of its models: what the server holds is "
            "asked when it is chosen — the listing that discovers it, which nothing "
            "else starts while no slot uses that server."
        ),
    )


# --- Ollama dynamic discovery ---


class OllamaModelCapabilities(ModelCapabilities):
    """Extended capabilities for a dynamically discovered Ollama model."""

    size: str | None = None  # e.g. "8B", "70B"
    family: str | None = None  # e.g. "llama", "qwen2"
    is_cloud: bool = Field(
        default=False,
        description=(
            "The model runs on Ollama's cloud rather than on this machine — "
            "declared by the server (``remote_host``), never inferred from a "
            "``-cloud`` suffix. A cloud tag keeps its whole context window; a "
            "local one is capped, because the cap protects THIS machine's VRAM."
        ),
    )
    context_window: int = Field(
        description=(
            "The window LIA requests from the server for this tag and accounts "
            "with (ADR-267/278). Pre-fills the slot's own field, which an "
            "operator may override."
        ),
    )
    max_context_window: int | None = Field(
        default=None,
        description=(
            "The model's OWN maximum, as the server reported it — shown beside "
            "the requested window so an operator raising it knows the ceiling. "
            "None when the server reported none."
        ),
    )


class OllamaModelsResponse(BaseModel):
    """Response for dynamically discovered Ollama models.

    ``source`` indicates whether models were fetched live from the Ollama
    server ("live") or fell back to static profiles ("fallback").
    """

    models: list[OllamaModelCapabilities]
    source: Literal["live", "fallback"]
    undescribed: list[str] = Field(
        default_factory=list,
        description=(
            "Tags the server listed but described nothing about. They carry no "
            "capabilities here rather than a guess (ADR-278: silence is not a "
            "declaration), so they are not offered in the picker — the model "
            "field still accepts one typed by hand."
        ),
    )
