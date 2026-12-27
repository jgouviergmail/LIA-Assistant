"""
LLM Configuration Admin Service.

Handles CRUD operations for provider API keys and LLM type config overrides.
Uses AdminAuditLog for tracking all admin actions.

Created: 2026-03-08
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src.core.client_ip import resolve_client_ip
from src.core.config import settings
from src.core.constants import WRITING_ASSIST_SLOT
from src.core.exceptions import raise_structured_validation_error
from src.core.llm_config_helper import llm_defaults_for_slot
from src.core.security.utils import decrypt_data, encrypt_data
from src.domains.llm.models import LLMModelKindEnum
from src.domains.llm_config.authorization import lock_current_admin
from src.domains.llm_config.cache import LLMConfigOverrideCache
from src.domains.llm_config.constants import (
    LLM_DEFAULTS,
    LLM_DISPLAY_ORDER,
    LLM_PROVIDERS,
    LLM_TYPES_REGISTRY,
)
from src.domains.llm_config.decision_validation import (
    validate_decision_config,
    validate_decision_model,
)
from src.domains.llm_config.models import LLMConfigOverride, ProviderApiKey
from src.domains.llm_config.schemas import (
    LLMTypeConfig,
    LLMTypeConfigUpdate,
    LLMTypeInfo,
    ModelCapabilities,
    OllamaModelCapabilities,
    OllamaModelsResponse,
    ProviderKeysResponse,
    ProviderKeyStatus,
    ProviderModelsMetadata,
    ReasoningBudgetBounds,
)
from src.domains.llm_config.speech_guard import SpeechSelectionGuard, authorize_speech
from src.domains.llm_config.speech_validation import refuse_unserved_speech_write
from src.domains.users.models import AdminAuditLog
from src.infrastructure.llm.model_profiles import takes_audio_input
from src.infrastructure.observability.logging import get_logger

if TYPE_CHECKING:
    from fastapi import Request

    from src.core.llm_agent_config import LLMAgentConfig
    from src.infrastructure.llm.model_profiles import ModelProfile

logger = get_logger(__name__)


async def upsert_provider_key_uncommitted(
    db: AsyncSession,
    *,
    provider: str,
    key: str,
    updated_by: UUID,
) -> None:
    """Write one encrypted provider-key row; flush, NEVER commit (ADR-215).

    Shared by the admin route (which owns audit/commit/invalidation) and the
    installer bootstrap (which owns one atomic transaction across admin plus
    every provider key) — a single authority on how a key row is written.

    Args:
        db: Session whose transaction the caller owns.
        provider: One of ``LLM_PROVIDERS``.
        key: The raw secret (encrypted here, never logged).
        updated_by: Admin/bootstrap user id recorded on the row.

    Raises:
        ValueError: On an unknown provider id.
    """
    if provider not in LLM_PROVIDERS:
        raise ValueError(f"Unknown provider: {provider}")

    statement = insert(ProviderApiKey).values(
        provider=provider, encrypted_key=encrypt_data(key), updated_by=updated_by
    )
    statement = statement.on_conflict_do_update(
        index_elements=[ProviderApiKey.provider],
        set_={
            "encrypted_key": statement.excluded.encrypted_key,
            "updated_by": statement.excluded.updated_by,
            "updated_at": func.now(),
        },
    )
    # RETURNING refreshes an already-loaded ORM row as well: the caller's cache
    # reload must see this write even when the key was inspected on this session.
    result = await db.scalars(
        statement.returning(ProviderApiKey), execution_options={"populate_existing": True}
    )
    result.one()
    await db.flush()


# Capability vocabulary understood by the checker. LLM_TYPES_REGISTRY entries
# must only use these strings — an unknown capability passes silently (True),
# which is how the 'tool_calling' vs 'tools' drift shipped unverified.
# Locked by tests/unit/domains/llm_config/test_capability_checks.py.
_CAPABILITY_CHECKS: dict[str, Callable[[ModelCapabilities], bool]] = {
    "vision": lambda caps: caps.supports_vision,
    "tools": lambda caps: caps.supports_tools,
    "structured_output": lambda caps: caps.supports_structured_output,
}
KNOWN_MODEL_CAPABILITIES = frozenset(_CAPABILITY_CHECKS)


def _live_catalogues(kinds: list[str] | None) -> dict[str, list[str]]:
    """The providers whose own server holds their catalogue, and the kinds each may hold.

    Ollama, when its address is configured: the kinds — among those asked for —
    a model it holds could be of. Its models are not listed here: no slot using
    the server, nothing discovers it (a saved address alone must not make every
    worker wait on it) — the form asks when the provider is chosen.

    Args:
        kinds: The kinds the caller filters on; ``None`` for every kind.

    Returns:
        Provider to kinds, each in a stable order; a provider with none is left out.
    """
    from src.infrastructure.llm.providers.ollama_discovery import OLLAMA_SERVED_KINDS
    from src.infrastructure.llm.providers.ollama_urls import resolve_ollama_url

    served = OLLAMA_SERVED_KINDS if kinds is None else OLLAMA_SERVED_KINDS.intersection(kinds)
    return {"ollama": sorted(served)} if served and resolve_ollama_url() else {}


def _of_a_kind(caps: ModelCapabilities, kinds: set[str]) -> bool:
    """Whether a model may be offered to a slot asking for one of ``kinds``.

    Its own kind — or, for a transcription slot (``audio``), a chat model whose
    server says it takes audio in: the published twin of
    ``model_profiles.serves_kind``, on the field the web gate reads.
    """
    return caps.kind in kinds or ("audio" in kinds and caps.supports_audio_input)


def _model_has_capability(caps: ModelCapabilities, capability: str) -> bool:
    """Check whether a ``ModelCapabilities`` declares the given capability.

    Args:
        caps: The model's capability profile.
        capability: One of :data:`KNOWN_MODEL_CAPABILITIES`.

    Returns:
        Whether the model declares it.

    Raises:
        ValueError: when ``capability`` is outside the known vocabulary. The
            previous behaviour -- answer ``True`` and move on -- turned a typo
            in a slot declaration into a silently disabled constraint, the
            failure mode ADR-085 exists to forbid.
    """
    check = _CAPABILITY_CHECKS.get(capability)
    if check is None:
        raise ValueError(
            f"unknown capability {capability!r}; known: {sorted(KNOWN_MODEL_CAPABILITIES)}"
        )
    return check(caps)


def _mask_key(key: str) -> str:
    """Mask an API key, showing only last 4 characters."""
    if len(key) <= 4:
        return "****"
    return f"{'*' * min(8, len(key) - 4)}...{key[-4:]}"


def _merge_config(defaults: LLMAgentConfig, overrides: dict[str, Any]) -> LLMAgentConfig:
    """Merge DB overrides onto code defaults, producing effective config.

    Delegates to the canonical implementation in llm_config_helper.
    """
    if not overrides:
        return defaults
    from src.core.llm_config_helper import merge_config as _merge_impl

    return _merge_impl(defaults, overrides)


def _validate_writing_budgets(llm_type: str, update: LLMTypeConfigUpdate) -> None:
    """Reject Writing-specific parameters on slots that cannot apply them."""
    if llm_type == WRITING_ASSIST_SLOT:
        return
    for field in ("writing_input_tokens", "writing_framing_tokens"):
        if (value := getattr(update, field)) is not None:
            raise_structured_validation_error(
                error_type="unsupported_slot_field",
                loc=["body", field],
                msg="This field is only available for the Writing model slot.",
                input_value=value,
                ctx={"field": field},
            )


def _refuse_unserved_image_model(llm_type: str, provider: str | None, model: str | None) -> None:
    """Refuse an image slot the image domain cannot serve as stated (ADR-305).

    The image slot's list offers only servable models; this is the write path's
    half of that promise. The slot's provider must also be the one serving the
    model: the image tools run on the model's own provider, so a mismatched
    provider would only make the admin card name a vendor that is not billed.
    Without evidence (the options cache not loaded yet) nothing is refused —
    absence of evidence is never a rejection.

    Args:
        llm_type: The slot being written.
        provider: The provider it would be configured with; ``None`` keeps the
            slot's default.
        model: The model it would be configured with; ``None`` keeps the
            slot's default, whose availability the image options endpoint
            reports — a reset to the default is never refused.

    Raises:
        HTTPException: 422 ``image_model_not_served`` or
            ``image_model_provider_mismatch``, naming the model.
    """
    from src.domains.image_generation.options_cache import ImageOptionsCache

    metadata = LLM_TYPES_REGISTRY.get(llm_type)
    if model is None or metadata is None or metadata.required_kind != LLMModelKindEnum.image:
        return
    if not ImageOptionsCache.is_loaded():
        return
    options = ImageOptionsCache.get_options_for_model(model)
    if options is None:
        raise_structured_validation_error(
            error_type="image_model_not_served",
            loc=["body", "model"],
            msg=(
                f"Image model {model!r} is not served: it needs a provider client and "
                "at least one active pricing row its family accepts."
            ),
            input_value=model,
            ctx={"model": model},
        )
    configured_provider = provider or LLM_DEFAULTS[llm_type].provider
    if configured_provider != options.provider:
        raise_structured_validation_error(
            error_type="image_model_provider_mismatch",
            loc=["body", "provider"],
            msg=f"Image model {model!r} is served by {options.provider!r}, not {configured_provider!r}.",
            input_value=configured_provider,
            ctx={"model": model, "provider": options.provider},
        )


class LLMConfigService:
    """Service for managing LLM configuration overrides and provider API keys."""

    def __init__(
        self, db: AsyncSession, *, speech_guard: SpeechSelectionGuard | None = None
    ) -> None:
        self.db = db
        self.speech_guard = speech_guard

    # --- Provider API Keys ---

    async def get_all_provider_keys(self) -> ProviderKeysResponse:
        """List status of all known providers' API keys (DB only)."""
        result = await self.db.execute(select(ProviderApiKey))
        db_keys = {row.provider: row for row in result.scalars().all()}

        providers = []
        for provider_key, display_name in LLM_PROVIDERS.items():
            db_row = db_keys.get(provider_key)

            masked = None
            if db_row:
                try:
                    decrypted = decrypt_data(db_row.encrypted_key)
                    masked = _mask_key(decrypted)
                except Exception:
                    masked = "****"

            providers.append(
                ProviderKeyStatus(
                    provider=provider_key,
                    display_name=display_name,
                    has_db_key=db_row is not None,
                    masked_key=masked,
                    updated_at=db_row.updated_at if db_row else None,
                )
            )

        return ProviderKeysResponse(providers=providers)

    async def _authorize_provider_key_write(self, provider: str, admin_user_id: UUID) -> None:
        """Lock provider before User, like credential-dependent configuration writes."""
        if provider not in LLM_PROVIDERS:
            raise ValueError(f"Unknown provider: {provider}")
        await self.db.execute(
            select(ProviderApiKey.id).where(ProviderApiKey.provider == provider).with_for_update()
        )
        await lock_current_admin(self.db, admin_user_id, action="manage provider API keys")

    async def update_provider_key(
        self,
        provider: str,
        key: str,
        admin_user_id: UUID,
        request: Request,
    ) -> None:
        """Create or update a provider's API key (encrypted).

        The row write goes through the shared uncommitted helper (ADR-215)
        so the installer bootstrap and this admin route can never drift on
        how a key row is written; audit, commit, and cross-worker cache
        invalidation stay owned by this route.
        """
        await self._authorize_provider_key_write(provider, admin_user_id)
        await upsert_provider_key_uncommitted(
            self.db, provider=provider, key=key, updated_by=admin_user_id
        )

        self._log_audit(
            admin_user_id,
            "provider_api_key_updated",
            "provider_api_key",
            request,
            details={"provider": provider},
        )

        await self.db.commit()
        await LLMConfigOverrideCache.invalidate_and_reload(self.db)

    async def delete_provider_key(
        self,
        provider: str,
        admin_user_id: UUID,
        request: Request,
    ) -> None:
        """Delete the stored provider key; adapter-specific environment fallbacks still apply."""
        await self._authorize_provider_key_write(provider, admin_user_id)
        await self.db.execute(delete(ProviderApiKey).where(ProviderApiKey.provider == provider))

        self._log_audit(
            admin_user_id,
            "provider_api_key_deleted",
            "provider_api_key",
            request,
            details={"provider": provider},
        )

        await self.db.commit()
        await LLMConfigOverrideCache.invalidate_and_reload(self.db)

    # --- LLM Type Configs ---

    async def get_all_configs(self) -> list[LLMTypeConfig]:
        """Get all LLM type configs with effective values (defaults + overrides).

        Listed in the order the admin screen draws them (`LLM_DISPLAY_ORDER`): rubric by
        rubric, the slots of one feature following each other.
        """
        result = await self.db.execute(select(LLMConfigOverride))
        db_overrides = {row.llm_type: row for row in result.scalars().all()}
        return [
            self._type_config(llm_type, db_overrides.get(llm_type))
            for llm_type in LLM_DISPLAY_ORDER
        ]

    async def get_config(self, llm_type: str) -> LLMTypeConfig:
        """Get a single LLM type config."""
        if llm_type not in LLM_TYPES_REGISTRY:
            raise ValueError(f"Unknown LLM type: {llm_type}")

        result = await self.db.execute(
            select(LLMConfigOverride).where(LLMConfigOverride.llm_type == llm_type)
        )
        return self._type_config(llm_type, result.scalar_one_or_none())

    def _type_config(self, llm_type: str, db_row: LLMConfigOverride | None) -> LLMTypeConfig:
        """Build the admin view of one slot: its metadata, defaults and row.

        Args:
            llm_type: A slot of ``LLM_TYPES_REGISTRY``.
            db_row: The slot's row in ``llm_config_overrides``, or ``None``.

        Returns:
            The slot's view: what the registry declares, what it runs and what overrides it.
        """
        metadata = LLM_TYPES_REGISTRY[llm_type]
        defaults = llm_defaults_for_slot(llm_type)
        overrides = self._extract_overrides(db_row) if db_row else {}
        effective = _merge_config(defaults, overrides)
        return LLMTypeConfig(
            llm_type=llm_type,
            info=LLMTypeInfo(
                llm_type=metadata.llm_type,
                display_name=metadata.display_name,
                category=metadata.category,
                description_key=metadata.description_key,
                required_capabilities=metadata.required_capabilities,
                power_tier=metadata.power_tier,
                required_kind=metadata.required_kind.value,
            ),
            effective=effective,
            overrides=overrides,
            defaults=defaults,
            is_overridden=bool(overrides),
        )

    async def update_config(
        self,
        llm_type: str,
        update: LLMTypeConfigUpdate,
        admin_user_id: UUID,
        request: Request,
    ) -> LLMTypeConfig:
        """Update an LLM type's config (full replace semantics)."""
        if llm_type not in LLM_TYPES_REGISTRY:
            raise ValueError(f"Unknown LLM type: {llm_type}")

        _validate_writing_budgets(llm_type, update)
        # An empty model string is never a choice (provider is already fenced
        # by its request Literal): stored as "", it would override the default
        # model at merge time and break LLM resolution. Normalize to unset.
        if update.model == "":
            update.model = None

        _refuse_unserved_image_model(llm_type, update.provider, update.model)
        await refuse_unserved_speech_write(llm_type, update.provider, update.model)
        validate_decision_config(llm_type, update)
        await validate_decision_model(self.db, llm_type, update)

        # === Strict validation of reasoning_effort against what the model offers ===
        # Philosophy A — raw truth: a level the model's resolved ladder does not
        # carry is rejected with HTTP 422 + structured ctx, never silently
        # cleared (see domains/llm_config/reasoning_validation.py). Since
        # ADR-245 the ladder comes from `resolve_reasoning_profile` — the same
        # function the runtime translator uses — not from the catalogue's
        # `reasoning_widget` / `reasoning_budget_range` columns, which are
        # descriptive and read by nothing.
        #
        # The guard runs even when `model` is omitted: override semantics drop
        # the field when it equals the type default, and keying the check on
        # `update.model is not None` let a wrong-shaped reasoning_effort
        # persist through exactly that path (then every GET degraded it at
        # merge time — prod 2026-08-14). A model-less update targets the type
        # default's model; full-replace semantics make that the effective one.
        if update.reasoning_effort is not None:
            from src.domains.llm_config.reasoning_validation import (
                validate_reasoning_effort,
            )
            from src.infrastructure.llm.model_capabilities_cache import (
                ModelCapabilitiesCache,
            )

            target_model = update.model or LLM_DEFAULTS[llm_type].model
            caps = ModelCapabilitiesCache.get(target_model)
            if caps is None and update.model is not None:
                raise_structured_validation_error(
                    error_type="unknown_model",
                    loc=["body", "model"],
                    msg=f"Model {update.model!r} is not in the catalogue.",
                    input_value=update.model,
                    ctx={"model": update.model},
                )
            # caps is None with model omitted: the code default is not in the
            # catalogue (boot validates defaults; the cache may be empty in
            # tests) — nothing to check against, do not block the save.
            if caps is not None:
                # The provider is what lets the family be derived. Override
                # semantics omit it when it equals the type default, so resolve
                # the default's provider rather than pass None -- passing None
                # would make this validation a no-op, and a silently inert
                # guard is worse than no guard.
                target_provider = update.provider or LLM_DEFAULTS[llm_type].provider
                validate_reasoning_effort(caps, update.reasoning_effort, target_provider)

            # Coherence rule (Anthropic): a temperature/top_p the request may not
            # carry is not stored either -- thinking switched on (« temperature
            # may only be set to 1 when thinking is enabled »), or a generation
            # that refuses sampling outright (Opus 4.7 on, ADR-306). ONE rule,
            # read by the provider adapter too; the admin UI hides the fields
            # for the same reasons.
            if update.provider == "anthropic" and update.model is not None:
                from src.core.claude_surface import sampling_omitted
                from src.infrastructure.llm.reasoning.translate import kwargs_for

                rendered = kwargs_for("anthropic", update.model, update.reasoning_effort)
                if sampling_omitted(update.model, rendered.get("thinking")) and (
                    update.temperature is not None or update.top_p is not None
                ):
                    logger.info(
                        "anthropic_sampling_locked",
                        llm_type=llm_type,
                        model=update.model,
                    )
                    update.temperature = None
                    update.top_p = None

        # The separate global 'effort' control is gone (ADR-245): it produced
        # the same Anthropic kwarg as reasoning_effort, and
        # ``additional_kwargs.update()`` decided which one silently won. The
        # adaptive level now travels through the single intent. Measured at the
        # time of removal: no slot set it.

        update_data = update.model_dump(exclude_unset=False)

        # === Thinking × completion-budget coherence (systemic lock) ===
        # Reasoning tokens are billed inside max_tokens. Validated on the
        # EFFECTIVE config (pending override merged onto code defaults with the
        # same merge_config the runtime uses), because the incident shape is
        # precisely "set effort=high, leave max_tokens empty → inherit a
        # pre-thinking default" (prod 2026-07-29, telephony_synthesis: 600-token
        # cap fully consumed by reasoning, every call report degraded).
        from src.domains.llm_config.reasoning_validation import (
            validate_thinking_token_budget,
        )

        pending_overrides = {k: v for k, v in update_data.items() if v is not None}
        pending_config = _merge_config(llm_defaults_for_slot(llm_type), pending_overrides)
        validate_thinking_token_budget(
            llm_type=llm_type,
            effective=pending_config,
            floor=settings.llm_thinking_max_tokens_floor,
        )

        await authorize_speech(
            self.db,
            llm_type,
            pending_config,
            self.speech_guard,
        )
        await lock_current_admin(self.db, admin_user_id)

        result = await self.db.execute(
            select(LLMConfigOverride).where(LLMConfigOverride.llm_type == llm_type)
        )
        existing = result.scalar_one_or_none()

        if existing:
            for field_name, value in update_data.items():
                setattr(existing, field_name, value)
            existing.updated_by = admin_user_id
        else:
            self.db.add(
                LLMConfigOverride(
                    llm_type=llm_type,
                    updated_by=admin_user_id,
                    **update_data,
                )
            )

        self._log_audit(
            admin_user_id,
            "llm_config_updated",
            "llm_config_override",
            request,
            details={"llm_type": llm_type, "overrides": update_data},
        )

        await self.db.commit()
        await LLMConfigOverrideCache.invalidate_and_reload(self.db)

        return await self.get_config(llm_type)

    async def reset_config(
        self,
        llm_type: str,
        admin_user_id: UUID,
        request: Request,
    ) -> LLMTypeConfig:
        """Reset an LLM type to its deployment defaults (delete DB override row)."""
        if llm_type not in LLM_TYPES_REGISTRY:
            raise ValueError(f"Unknown LLM type: {llm_type}")

        await authorize_speech(
            self.db, llm_type, llm_defaults_for_slot(llm_type), self.speech_guard
        )
        await lock_current_admin(self.db, admin_user_id)

        await self.db.execute(
            delete(LLMConfigOverride).where(LLMConfigOverride.llm_type == llm_type)
        )

        self._log_audit(
            admin_user_id,
            "llm_config_reset",
            "llm_config_override",
            request,
            details={"llm_type": llm_type},
        )

        await self.db.commit()
        await LLMConfigOverrideCache.invalidate_and_reload(self.db)

        return await self.get_config(llm_type)

    # --- Metadata ---

    @staticmethod
    def _reasoning_metadata(provider: str, profile: ModelProfile | None) -> dict[str, Any]:
        """The reasoning half of a ``ModelCapabilities`` payload, for one model.

        Resolved through ``resolve_reasoning_profile`` -- the SAME function the
        runtime translator and the write-path validator call. Publishing the
        catalogue columns instead is what let the admin UI offer ``minimal`` on
        a model whose API refused it: three authorities, no reason to agree.

        Args:
            provider: The model's provider id.
            profile: The cached ``ModelProfile``, or ``None`` for a model with
                no catalogue row (live Ollama discovery).

        Returns:
            The keyword arguments to splat into ``ModelCapabilities``.
        """
        from src.core.reasoning_intent import LEVELS
        from src.infrastructure.llm.reasoning.coerce import coerce
        from src.infrastructure.llm.reasoning.profiles import resolve_reasoning_profile
        from src.infrastructure.llm.reasoning.translate import honours_exclude_from_output

        declared = profile.reasoning_enum_values if profile else None
        resolved = resolve_reasoning_profile(
            provider,
            profile.model_id if profile else "",
            model_levels=tuple(declared) if declared else None,
        )
        levels = list(resolved.levels)
        # ``none`` is governed by can_disable, not by ladder membership: a
        # catalogue row narrows the ladder to the DEPTHS a model offers without
        # meaning "and it can no longer be turned off". Same rule as the
        # validator and the runtime coercion -- offering it here is what makes
        # the three agree.
        if levels and resolved.can_disable and "none" not in levels:
            levels.insert(0, "none")
        budget = (
            ReasoningBudgetBounds(min=resolved.budget_range[0], max=resolved.budget_range[1])
            if resolved.supports_budget and resolved.budget_range is not None
            else None
        )
        return {
            "reasoning_family": resolved.family,
            "reasoning_levels": levels,
            "reasoning_can_disable": resolved.can_disable,
            # A slot keeps its own level when its model changes, and the runtime
            # serves it through the new model's ladder (ADR-245). The page shows
            # the level a slot RUNS at, so it is told by that same function: a
            # second rule on the page would be a second authority.
            "reasoning_applied_levels": {level: coerce(level, resolved)[0] for level in LEVELS},
            "reasoning_supports_budget": resolved.supports_budget,
            "reasoning_supports_exclude": honours_exclude_from_output(resolved.family),
            "reasoning_budget_range": budget,
            "reasoning_doc_i18n_key": profile.reasoning_doc_i18n_key if profile else None,
        }

    @staticmethod
    def _profile_metadata(provider: str, profile: ModelProfile) -> dict[str, Any]:
        """What a ``ModelCapabilities`` payload reads off one model profile.

        ONE reading for the three lists that publish a profile — the catalogue,
        the live Ollama listing and its fallback: a flag read at one site only
        is a flag the other two forget (``supports_audio_input`` had to be added
        three times).

        Args:
            provider: The model's provider id.
            profile: Its cached or discovered profile.

        Returns:
            The keyword arguments to splat into ``ModelCapabilities``: kind,
            output caps, capability and sampling flags, and the reasoning half.
        """
        from src.infrastructure.llm.output_cap import vouched_output_cap

        return {
            "kind": profile.kind,
            "max_output_tokens": profile.max_output_tokens,
            # The cap the request is held to, from the same rule.
            "vouched_max_output_tokens": vouched_output_cap(provider, profile),
            "supports_tools": profile.supports_tool_calling,
            "supports_structured_output": profile.supports_structured_output,
            "supports_vision": profile.supports_vision,
            "supports_audio_input": takes_audio_input(profile),
            "is_reasoning_model": profile.is_reasoning_model,
            "supports_temperature": profile.supports_temperature,
            "supports_top_p": profile.supports_top_p,
            "supports_frequency_penalty": profile.supports_frequency_penalty,
            "supports_presence_penalty": profile.supports_presence_penalty,
            **LLMConfigService._reasoning_metadata(provider, profile),
        }

    @staticmethod
    def _catalogue_capabilities(provider: str, model_names: list[str]) -> list[ModelCapabilities]:
        """The catalogue's non-image models of one provider, as the metadata API shapes them.

        An image model is offered by the image domain alone, which knows whether a
        client serves it and a row bills it (ADR-305) — a catalogue row proves
        neither, so it is skipped here.

        Args:
            provider: The provider the names belong to.
            model_names: Its catalogue model names.

        Returns:
            One entry per model with a profile, image models excluded.
        """
        from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache

        caps: list[ModelCapabilities] = []
        for model_id in model_names:
            profile = ModelCapabilitiesCache.get(model_id)
            # A missing profile is a race (the list changed between the two reads).
            if profile is None or profile.kind == LLMModelKindEnum.image.value:
                continue
            caps.append(
                ModelCapabilities(
                    model_id=model_id,
                    **LLMConfigService._profile_metadata(provider, profile),
                    cost_input=None,
                    cost_output=None,
                )
            )
        return caps

    @staticmethod
    def get_provider_models(
        kinds: list[str] | None = None,
        capability: str | None = None,
    ) -> ProviderModelsMetadata:
        """Get available models grouped by provider.

        Both chat and image-generation models are sourced from DB-backed
        in-memory caches:
        - Chat models → :class:`ModelCapabilitiesCache` (from
          ``llm_models``, populated at boot).
        - Image-generation models →
          :class:`ImageOptionsCache.get_models_grouped_by_provider` — the
          SERVABLE ones only (ADR-305); the catalogue's ``kind = image`` rows
          are not offered on their own.

        Cost fields are intentionally None: pricing lives in separate
        caches consumed by ``AsyncPricingService`` and
        ``ImageGenerationPricingService``, not surfaced here.

        Args:
            kinds: Optional filter on ``ModelCapabilities.kind``. When
                provided, only models whose kind is in the set are
                returned. Default ``None`` = no filter (all kinds).
                The Configuration LLM admin UI passes
                ``[required_kind]`` from ``LLMTypeMetadata``.
            capability: Optional capability filter (currently only
                ``"vision"`` is meaningful — filters to models with
                ``supports_vision=True``).
        """
        from src.domains.image_generation.options_cache import ImageOptionsCache
        from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache

        providers: dict[str, list[ModelCapabilities]] = {}

        # Chat models from the in-memory cache.
        for (
            provider,
            model_names,
        ) in ModelCapabilitiesCache.get_models_grouped_by_provider().items():
            providers[provider] = LLMConfigService._catalogue_capabilities(provider, model_names)

        # Image-generation models from ImageOptionsCache: exactly the models a
        # family declares, a client serves and an active pricing row bills
        # (ADR-305). Capability flags are False/0 — image models don't expose
        # chat capabilities. ``kind="image"`` is the source of truth.
        for (
            provider,
            image_model_ids,
        ) in ImageOptionsCache.get_models_grouped_by_provider().items():
            existing = providers.get(provider, [])
            existing_ids = {m.model_id for m in existing}
            for model_id in image_model_ids:
                if model_id not in existing_ids:
                    existing.append(
                        ModelCapabilities(
                            model_id=model_id,
                            kind="image",
                            max_output_tokens=0,
                            supports_tools=False,
                            supports_structured_output=False,
                            supports_vision=False,
                            is_reasoning_model=False,
                            # Image generation has no sampling parameters.
                            supports_temperature=False,
                            supports_top_p=False,
                            supports_frequency_penalty=False,
                            supports_presence_penalty=False,
                            # Image generation has no reasoning surface at
                            # all; stated here rather than left to a negative
                            # rule happening to cover every image model.
                            reasoning_family="none",
                            reasoning_levels=[],
                        )
                    )
            providers[provider] = existing

        # Apply optional filters (?kinds= and ?capability=)
        if kinds is not None or capability is not None:
            kind_set = set(kinds) if kinds is not None else None
            providers = {
                p: [
                    m
                    for m in caps_list
                    if (kind_set is None or _of_a_kind(m, kind_set))
                    and (capability is None or _model_has_capability(m, capability))
                ]
                for p, caps_list in providers.items()
            }
            # Drop providers with empty lists post-filter
            providers = {p: caps for p, caps in providers.items() if caps}

        return ProviderModelsMetadata(providers=providers, live_catalogues=_live_catalogues(kinds))

    @staticmethod
    async def get_ollama_models() -> OllamaModelsResponse:
        """Get Ollama models via dynamic discovery with fallback to the cache.

        When Ollama is reachable, capabilities come from the server itself
        (via ``/api/show``), not from cached profile guesses. When Ollama
        is unreachable, fall back to the DB-backed
        :class:`ModelCapabilitiesCache` filtered to ``provider=ollama``.
        """
        from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache
        from src.infrastructure.llm.providers.ollama_discovery import (
            build_discovered_profile,
            refresh_ollama_capabilities,
        )

        # Live: the same discovery feeds the runtime (discovered layer of the
        # capabilities cache, ADR-267) and this response -- one reading of the
        # server, so what the admin is offered is what the adapter will do.
        discovered = await refresh_ollama_capabilities()

        if discovered:
            models = []
            undescribed: list[str] = []
            for info in discovered:
                profile = build_discovered_profile(info)
                if profile is None:
                    # The server listed the tag and said nothing about it.
                    # Publishing invented capabilities is what made four cloud
                    # tags read as tool-less and thought-less (ADR-278).
                    undescribed.append(info.name)
                    continue
                models.append(
                    OllamaModelCapabilities(
                        model_id=info.name,
                        # The discovered profile hides what langchain-ollama
                        # cannot express (the two penalties) rather than offer
                        # and drop it, and carries the ladder the server's
                        # ``thinking`` capability declares — the runtime's own.
                        **LLMConfigService._profile_metadata("ollama", profile),
                        cost_input=0.0,
                        cost_output=0.0,
                        size=info.size,
                        family=info.family,
                        is_cloud=info.is_cloud,
                        # What the slot's field is PRE-FILLED with, and the
                        # ceiling beside it.
                        context_window=profile.max_input_tokens,
                        max_context_window=info.context_length,
                    )
                )
            return OllamaModelsResponse(models=models, source="live", undescribed=undescribed)

        # Fallback: Ollama unreachable — list whatever Ollama models the cache
        # knows about (populated from llm_models at boot).
        ollama_model_names = ModelCapabilitiesCache.get_models_grouped_by_provider().get(
            "ollama", []
        )
        models = []
        for model_id in ollama_model_names:
            cached = ModelCapabilitiesCache.get(model_id)
            if cached is None:
                continue
            models.append(
                OllamaModelCapabilities(
                    model_id=model_id,
                    # The cache's own profile, so the fallback agrees with the
                    # rest of the catalogue.
                    **LLMConfigService._profile_metadata("ollama", cached),
                    cost_input=0.0,  # Ollama is local — free
                    cost_output=0.0,
                    size=None,
                    family=None,
                    # The cache holds no cloud marker: a catalogue row says
                    # nothing about where the tag runs.
                    is_cloud=False,
                    context_window=cached.max_input_tokens,
                    max_context_window=cached.max_input_tokens,
                )
            )
        return OllamaModelsResponse(models=models, source="fallback")

    # --- Internal ---

    @staticmethod
    def _extract_overrides(db_row: LLMConfigOverride) -> dict[str, Any]:
        """Extract non-null override fields from a DB row."""
        from src.domains.llm_config.cache import OVERRIDE_FIELDS

        overrides: dict[str, Any] = {}
        for field in OVERRIDE_FIELDS:
            value = getattr(db_row, field, None)
            if value is not None:
                overrides[field] = value
        return overrides

    def _log_audit(
        self,
        admin_user_id: UUID,
        action: str,
        resource_type: str,
        request: Request,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Create an audit log entry for an admin action."""
        audit_entry = AdminAuditLog(
            admin_user_id=admin_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=None,
            details=details,
            ip_address=resolve_client_ip(request),
            user_agent=request.headers.get("user-agent"),
        )
        self.db.add(audit_entry)
