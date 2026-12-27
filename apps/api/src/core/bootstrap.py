"""
Application bootstrap functions.

Provides testable initialization functions for:
- LLM configuration validation
- Rate limiter configuration
- Environment validation

These functions are extracted from main.py to enable:
1. Unit testing of startup logic
2. Consistent initialization across different entry points
3. Clear separation of concerns
"""

import structlog

from src.core.config import settings

logger = structlog.get_logger(__name__)


def validate_llm_configuration() -> None:
    """
    Validate that all required LLM configurations are present.

    Checks that LLM_DEFAULTS (code constants) covers critical pipeline types.
    Configuration is resolved from LLM_DEFAULTS + DB overrides (LLMConfigOverrideCache).

    This implements a fail-fast strategy: better to fail at startup with a clear
    error message than to fail during runtime with a cryptic error.

    Raises:
        ValueError: If any required LLM type is missing from LLM_DEFAULTS.
    """
    from src.domains.llm_config.constants import LLM_DEFAULTS

    # Critical LLM types that must have defaults defined
    required_llm_types = [
        "response",
        "planner",
        "hitl_classifier",
        "hitl_question_generator",
    ]

    missing_types = [t for t in required_llm_types if t not in LLM_DEFAULTS]

    if missing_types:
        missing_str = ", ".join(missing_types)
        raise ValueError(
            f"Missing LLM_DEFAULTS entries for critical types: {missing_str}. "
            f"Add them to src/domains/llm_config/constants.py LLM_DEFAULTS."
        )

    # Log successful validation with effective models from LLM_DEFAULTS
    logger.info(
        "llm_configuration_validated",
        response_model=LLM_DEFAULTS["response"].model,
        planner_model=LLM_DEFAULTS["planner"].model,
        hitl_classifier_model=LLM_DEFAULTS["hitl_classifier"].model,
        hitl_question_generator_model=LLM_DEFAULTS["hitl_question_generator"].model,
        total_llm_types=len(LLM_DEFAULTS),
    )


def validate_llm_defaults_against_matrix(*, effective: bool = False) -> None:
    """Check shipped defaults, or the effective slots of a running deployment.

    With ``effective=False`` it audits ``LLM_DEFAULTS`` — typically a future edit
    that moves a slot to a model whose ladder does not carry the level it already
    declared. Startup passes ``effective=True`` and audits each slot as the
    deployment runs it (administrator overrides may legitimately replace defaults
    absent from this catalogue); it LOGS a refusal and boots anyway
    (``startup/caches.py``), since one misconfigured slot must not turn into an
    outage of every other one.

    Reuses the same ``validate_reasoning_effort`` the admin write path calls,
    so its tests cover the boot-time path too. Since ADR-245 that function
    answers one question — is this level on the model's RESOLVED ladder? — and
    resolves it through ``resolve_reasoning_profile``, the function the runtime
    translator also uses; the catalogue's ``reasoning_widget`` column is not
    consulted by either.

    The question is asked of a level somebody chose: a shipped default against
    its own model, or a level an administrator stored. A slot moved to another
    model with no level of its own keeps its default level, which the runtime
    serves through that model's ladder on purpose (ADR-245, amendments
    2026-09-05 and 2026-12-22): that inheritance is not audited as a choice.

    Args:
        effective: Audit the slots as configured (overrides applied) rather than
            the shipped defaults.

    Raises:
        RuntimeError: When an audited slot names a model absent from the catalogue,
            carries a chosen reasoning level its model does not offer, or a token
            budget its family cannot express.

    Note:
        Must be called AFTER ``ModelCapabilitiesCache.load_from_db()`` so the
        cache is populated.
    """
    from fastapi import HTTPException

    from src.core.llm_config_helper import chosen_reasoning_level, get_llm_config_for_agent
    from src.domains.llm.models import LLMModelKindEnum
    from src.domains.llm_config.constants import LLM_DEFAULTS, LLM_TYPES_REGISTRY
    from src.domains.llm_config.reasoning_validation import (
        validate_reasoning_effort,
        validate_thinking_token_budget,
    )
    from src.infrastructure.llm.model_capabilities_cache import ModelCapabilitiesCache

    if not ModelCapabilitiesCache.is_loaded():
        raise RuntimeError(
            "validate_llm_defaults_against_matrix() called before "
            "ModelCapabilitiesCache.load_from_db(). Fix the lifespan order in main.py."
        )

    errors: list[str] = []
    for llm_type, default in LLM_DEFAULTS.items():
        # Skip LLM types whose required_kind != "chat" (image_generation uses
        # image_generation_pricing, not llm_models). The reasoning matrix
        # check only applies to chat-kind LLM types.
        metadata = LLM_TYPES_REGISTRY.get(llm_type)
        if metadata is not None and metadata.required_kind != LLMModelKindEnum.chat:
            continue

        cfg = get_llm_config_for_agent(settings, llm_type) if effective else default
        caps = ModelCapabilitiesCache.get(cfg.model)
        if caps is None:
            errors.append(
                f"  - {llm_type}: model {cfg.model!r} not present in llm_models catalogue"
            )
            continue
        try:
            # Held to the ladder: a level somebody CHOSE for this model (a shipped
            # default on its own model, a level an administrator stored). One a
            # slot merely inherits on another model is the runtime's to serve
            # (ADR-245): there is nothing for a person to correct.
            validate_reasoning_effort(
                caps, chosen_reasoning_level(llm_type, cfg, default), cfg.provider
            )
            # Thinking × completion-budget coherence: a default that enables
            # substantial reasoning must also carry a max_tokens that survives
            # it (same rule as the admin write path — prod 2026-07-29).
            validate_thinking_token_budget(
                llm_type=llm_type,
                effective=cfg,
                floor=settings.llm_thinking_max_tokens_floor,
            )
        except HTTPException as e:
            detail = e.detail if isinstance(e.detail, dict) else {"msg": str(e.detail)}
            errors.append(f"  - {llm_type} (model={cfg.model}): {detail.get('msg', detail)}")

    if errors:
        source = "Effective LLM configuration" if effective else "LLM_DEFAULTS"
        remedy = (
            "Review Settings > Administration > LLM Configuration and the active catalogue."
            if effective
            else "Update LLM_DEFAULTS to match the matrix in llm_pricing_seed.sql / llm_models."
        )
        raise RuntimeError(
            f"{source} contains entries incompatible with the model catalogue:\n"
            + "\n".join(errors)
            + f"\n{remedy}"
        )

    logger.info(
        "llm_effective_matrix_validated" if effective else "llm_defaults_matrix_validated",
        total_types=len(LLM_DEFAULTS),
    )


def validate_critical_configuration() -> None:
    """
    Validate all critical environment variables before deployment.

    Extends LLM validation to include:
    - Database connection (PostgreSQL)
    - Redis connection
    - Security secrets
    - OAuth configuration

    Raises:
        ValueError: If any critical configuration is missing.
    """
    missing_configs = []

    # Database
    if not settings.database_url:
        missing_configs.append("DATABASE_URL")

    # Redis
    if not settings.redis_url:
        missing_configs.append("REDIS_URL")

    # Security
    if not settings.secret_key or settings.secret_key == "change-me-in-production":
        missing_configs.append("SECRET_KEY (must be set to a secure value)")

    if not settings.fernet_key:
        missing_configs.append("FERNET_KEY")

    # OAuth (required for Google integration if credentials are partially configured)
    has_google_client_id = bool(settings.google_client_id)
    has_google_client_secret = bool(settings.google_client_secret)

    # If one is set, both must be set
    if has_google_client_id != has_google_client_secret:
        if not has_google_client_id:
            missing_configs.append("GOOGLE_CLIENT_ID")
        if not has_google_client_secret:
            missing_configs.append("GOOGLE_CLIENT_SECRET")

    if missing_configs:
        missing_vars = ", ".join(missing_configs)
        raise ValueError(
            f"Missing critical configuration variables: {missing_vars}. "
            f"Please set these in your .env file. See .env.example for reference."
        )

    logger.info(
        "critical_configuration_validated",
        database_configured=bool(settings.database_url),
        redis_configured=bool(settings.redis_url),
        oauth_configured=bool(settings.google_client_id and settings.google_client_secret),
    )


def log_rate_limiting_status() -> None:
    """
    Log rate limiting configuration status.

    Logs whether rate limiting is enabled and the configured limits.
    """
    if settings.rate_limit_enabled:
        logger.info(
            "rate_limiting_enabled",
            default_limit=f"{settings.rate_limit_per_minute}/minute",
            burst=settings.rate_limit_burst,
        )
    else:
        logger.warning("rate_limiting_disabled")


def log_event_loop_configuration() -> None:
    """
    Log event loop configuration details.

    Important for Windows compatibility with psycopg v3 which requires
    SelectorEventLoop instead of ProactorEventLoop.
    """
    import asyncio
    import sys

    # Try to get current loop info, handle case where no loop is running.
    # (The policy system is deliberately not queried: asyncio.get_event_loop_policy
    # is deprecated for removal in 3.16, and the running loop's class is the fact
    # that matters for the psycopg-on-Windows constraint — ADR-241 follow-up.)
    try:
        loop = asyncio.get_running_loop()
        loop_type = type(loop).__name__
    except RuntimeError:
        # No running loop - this is expected during startup before async context
        loop_type = "NotRunning"

    logger.info(
        "event_loop_configured",
        platform=sys.platform,
        loop_type=loop_type,
        is_windows=sys.platform == "win32",
        psycopg_compatible=(
            "Selector" in loop_type
            if sys.platform == "win32" and loop_type != "NotRunning"
            else True
        ),
    )


def validate_provider_usage_capabilities() -> None:
    """Every chat provider must declare how its token usage is accounted.

    ADR-220 (ADR-085 doctrine): a provider able to serve a streamed slot
    without a ``PROVIDER_USAGE_CAPABILITIES`` entry is a silent accounting
    hole — the request would omit the usage ask and the ledger, the spend
    ceiling and the dashboards would depend on unrequested provider
    generosity. Refuse to boot instead.

    Raises:
        RuntimeError: If a chat provider is missing from the registry, if the
            registry names an unknown provider, or if a value is out of the
            bounded vocabulary.
    """
    from typing import get_args

    from src.domains.llm_config.constants import PROVIDER_USAGE_CAPABILITIES
    from src.infrastructure.llm.providers.adapter import ProviderType

    chat_providers = set(get_args(ProviderType))
    declared = set(PROVIDER_USAGE_CAPABILITIES)
    missing = sorted(chat_providers - declared)
    unknown = sorted(declared - chat_providers)
    if missing or unknown:
        raise RuntimeError(
            "PROVIDER_USAGE_CAPABILITIES drift: "
            f"missing={missing} unknown={unknown} — every chat provider must "
            "declare its usage accounting mode (ADR-220)."
        )
    allowed = {"stream_usage_flag", "native", "excluded"}
    invalid = {p: v for p, v in PROVIDER_USAGE_CAPABILITIES.items() if v not in allowed}
    if invalid:
        raise RuntimeError(f"PROVIDER_USAGE_CAPABILITIES holds out-of-vocabulary values: {invalid}")


def validate_embedding_configuration() -> None:
    """The embedding settings must fit both the columns and the model.

    Two independent drifts are possible, and neither surfaces at boot today:

    1. **Dimensionality vs pgvector column.** ``*_EMBEDDING_DIMENSIONS`` is
       configurable per domain, but the column width is fixed in the SQLAlchemy
       model (``Vector(1536)``). Raising the setting alone produced vectors the
       column rejects — every write failing at runtime, in production, with no
       boot-time signal. Only the pgvector-backed domains are checked this way;
       interests store a plain float array, so their width is bounded by the
       model's own offer instead.

    2. **Model capability.** ``GeminiRetrievalEmbeddings`` always sends
       ``task_type``, and every retrieval threshold is calibrated on the
       asymmetric encodings it yields. A model that ignores the parameter
       (``gemini-embedding-2``) is accepted — but never silently.

    An unknown model refuses to boot: nobody has checked its task-type
    behaviour, its input ceiling or its widths, so no threshold in the codebase
    can be trusted against it (ADR-085, ADR-242).

    Raises:
        RuntimeError: On an unknown model, or a dimensionality that fits neither
            the column nor the model.
    """
    from src.core.config import settings
    from src.core.constants import RAG_SPACES_EMBEDDING_DIMENSIONS_DEFAULT
    from src.domains.journals.constants import JOURNAL_EMBEDDING_DIMENSIONS
    from src.domains.llm_config.constants import EMBEDDING_MODEL_CAPABILITIES
    from src.domains.memories.models import MEMORY_EMBEDDING_DIMENSIONS

    # (settings model attr, settings dimension attr, pgvector column width or None)
    surfaces = (
        ("memory_embedding_model", "memory_embedding_dimensions", MEMORY_EMBEDDING_DIMENSIONS),
        ("journal_embedding_model", "journal_embedding_dimensions", JOURNAL_EMBEDDING_DIMENSIONS),
        (
            "rag_spaces_embedding_model",
            "rag_spaces_embedding_dimensions",
            RAG_SPACES_EMBEDDING_DIMENSIONS_DEFAULT,
        ),
        ("interest_embedding_model", "interest_embedding_dimensions", None),
    )

    errors: list[str] = []
    for model_attr, dim_attr, column_width in surfaces:
        configured = str(getattr(settings, model_attr, "") or "")
        model = configured.removeprefix("models/")
        dimensions = int(getattr(settings, dim_attr, 0) or 0)

        capability = EMBEDDING_MODEL_CAPABILITIES.get(model)
        if capability is None:
            errors.append(
                f"{model_attr}={configured!r} is not declared in "
                f"EMBEDDING_MODEL_CAPABILITIES — declare its task_type support, "
                f"input ceiling and output widths before configuring it"
            )
            continue

        if column_width is not None and dimensions != column_width:
            errors.append(
                f"{dim_attr}={dimensions} does not match the pgvector column "
                f"width ({column_width}); a migration must widen the column "
                f"and re-embed before this value can change"
            )
        # Independent of the column check: a width the column accepts is still
        # useless if the model cannot produce it.
        if dimensions not in capability.dimensions:
            errors.append(
                f"{dim_attr}={dimensions} is not offered by {model!r} "
                f"(supported: {list(capability.dimensions)})"
            )

        if not capability.supports_task_type:
            logger.warning(
                "embedding_model_ignores_task_type",
                setting=model_attr,
                model=model,
                detail=(
                    "the model returns the same vector for RETRIEVAL_QUERY and "
                    "RETRIEVAL_DOCUMENT, so query/document asymmetry is lost and "
                    "every similarity threshold calibrated on it must be redone"
                ),
            )

    if errors:
        raise RuntimeError("Invalid embedding configuration: " + "; ".join(errors))


def validate_tool_error_codes() -> None:
    """
    Validate that all ToolErrorCode values used in the codebase exist in the enum.

    This is a fail-fast check to catch missing enum values at startup rather than
    at runtime. The function verifies that commonly used error codes exist.

    Raises:
        RuntimeError: If any expected error code is missing from ToolErrorCode.

    Example:
        >>> validate_tool_error_codes()  # Should pass silently if all codes exist
    """
    from src.domains.agents.tools.common import ToolErrorCode

    # List of error codes that MUST exist (used in validator.py and other critical paths)
    required_codes = [
        "INVALID_INPUT",
        "MISSING_REQUIRED_PARAM",
        "INVALID_PARAM_VALUE",
        "CONSTRAINT_VIOLATION",
        "EXTERNAL_API_ERROR",
        "TIMEOUT",
        "RATE_LIMIT_EXCEEDED",
        "UNAUTHORIZED",
        "FORBIDDEN",
        "NOT_FOUND",
        "INTERNAL_ERROR",
        "CONFIGURATION_ERROR",
        "DEPENDENCY_ERROR",
        "EMPTY_RESULT",
        "INVALID_RESPONSE_FORMAT",
        "TEMPLATE_EMPTY_RESULT",
        "TEMPLATE_RECURSION_LIMIT",
        "NOT_IMPLEMENTED",  # Worded by plan_blockers; a third party may send it
    ]

    missing_codes = []
    for code in required_codes:
        if not hasattr(ToolErrorCode, code):
            missing_codes.append(code)

    if missing_codes:
        missing_str = ", ".join(missing_codes)
        raise RuntimeError(
            f"Missing ToolErrorCode values: {missing_str}. "
            f"These codes are used in critical paths and must be defined in "
            f"src.domains.agents.tools.common.ToolErrorCode"
        )

    # Every code says who must act on its failure (core.tool_outcome.FAILURE_LOG_LEVELS):
    # a member without a level would be logged as a third party's, a stale level hides
    # nothing but lies about the vocabulary.
    from src.core.tool_outcome import FAILURE_LOG_LEVELS

    members = {code.value for code in ToolErrorCode}
    undeclared = sorted(members - FAILURE_LOG_LEVELS.keys())
    stale = sorted(FAILURE_LOG_LEVELS.keys() - members)
    if undeclared or stale:
        raise RuntimeError(
            "core.tool_outcome.FAILURE_LOG_LEVELS must declare every ToolErrorCode and "
            f"nothing else: undeclared={undeclared}, stale={stale}"
        )

    logger.info(
        "tool_error_codes_validated",
        total_codes=len(required_codes),
        all_present=True,
    )
