"""
Shared Pydantic schemas and validator mixins for cross-domain use.

This module consolidates duplicated schemas and validators found across
auth/schemas.py, users/schemas.py, and personalities/schemas.py.

Usage:
    from src.domains.shared.schemas import (
        TimezoneValidatorMixin,
        LanguageValidatorMixin,
        ThemeValidatorMixin,
        UserBase,
    )

    class MyUserSchema(UserBase):
        # Inherits all user fields and validators
        extra_field: str

    class MyRequestSchema(BaseModel, TimezoneValidatorMixin, LanguageValidatorMixin):
        timezone: str | None = None
        language: str | None = None
"""

import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from src.core.config import settings
from src.core.constants import (
    DEFAULT_USER_DISPLAY_TIMEZONE,
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    USER_FONT_SIZE_DEFAULT_PX,
    USER_FONT_SIZE_MAX_PX,
    USER_FONT_SIZE_MIN_PX,
    USER_ICON_STYLE_DEFAULT,
    USER_THEME_DARK_START_MINUTE,
    USER_THEME_LIGHT_START_MINUTE,
    IconStyle,
)
from src.core.document_preferences import (
    DOCUMENT_ANIMATIONS_DEFAULT,
    DOCUMENT_ILLUSTRATIONS_DEFAULT,
    DocumentAnimations,
    DocumentIllustrations,
    animations_of,
    illustrations_of,
)
from src.core.exchange_rhythm import (
    ExchangeRhythm,
    effective_exchange_rhythm,
    frequent_exchanges_supported,
)
from src.core.security import validate_password_strict
from src.core.validators import validate_timezone
from src.domains.shared.settings_shortcuts import sanitize_settings_shortcuts

# Valid theme values (centralized constants)
#
# "oled" is the absolute-black refinement of dark, not a fourth mode: the
# frontend keeps `.dark` on <html> and adds a `data-oled` attribute, so a stored
# "oled" means "dark, with OLED". It is persisted here rather than in a separate
# column because `User.theme` is already a String(20) and the pair is mutually
# exclusive — `system + OLED` is deliberately not representable.
#
# This tuple is the SERVER half of a cross-layer contract; its mirror is
# `PERSISTED` in apps/web/src/lib/theme-mode.ts. Adding a mode on one side only
# is a silent failure: the UI applies the change locally and the PATCH answers
# 422, so it looks correct until the next page load. Guarded by
# tests/unit/domains/users/test_theme_preference_contract.py.
VALID_THEMES = ("light", "dark", "system", "oled", "auto")
VALID_COLOR_THEMES = ("default", "ocean", "forest", "sunset", "slate")
VALID_FONT_FAMILIES = (
    "system",  # Default (Inter)
    "noto-sans",  # Google's universal font
    "plus-jakarta-sans",  # Modern geometric
    "ibm-plex-sans",  # Technical clarity
    "geist",  # Vercel's design font
    "source-sans-pro",  # Adobe's accessible font
    "merriweather",  # Serif for reading
    "libre-baskerville",  # Classic serif
    "fira-code",  # Monospace with ligatures
)


class TimezoneValidatorMixin:
    """
    Mixin providing timezone field validation.

    Add to any Pydantic model that has a `timezone` field.
    """

    @field_validator("timezone", mode="before", check_fields=False)
    @classmethod
    def validate_timezone_field(cls, v: str | None) -> str | None:
        """Validate timezone is a valid IANA timezone name."""
        if v is None:
            return v

        if not validate_timezone(v):
            raise ValueError(
                f"Invalid timezone: {v}. Must be a valid IANA timezone name "
                "(e.g., 'Europe/Paris', 'America/New_York')"
            )

        return v


class LanguageValidatorMixin:
    """
    Mixin providing language field validation.

    Add to any Pydantic model that has a `language` field.
    """

    @field_validator("language", mode="before", check_fields=False)
    @classmethod
    def validate_language_field(cls, v: str | None) -> str | None:
        """Validate language is supported."""
        if v is None:
            return v

        if v not in settings.supported_languages:
            raise ValueError(
                f"Invalid language: {v}. Must be one of {', '.join(settings.supported_languages)}"
            )

        return v


class ThemeValidatorMixin:
    """
    Mixin providing theme field validation.

    Add to any Pydantic model that has `theme` or `color_theme` fields.
    """

    @field_validator("theme", mode="before", check_fields=False)
    @classmethod
    def validate_theme_field(cls, v: str | None) -> str | None:
        """Validate theme is valid."""
        if v is None:
            return v

        if v not in VALID_THEMES:
            raise ValueError(f"Invalid theme: {v}. Must be one of {', '.join(VALID_THEMES)}")

        return v

    @field_validator("color_theme", mode="before", check_fields=False)
    @classmethod
    def validate_color_theme_field(cls, v: str | None) -> str | None:
        """Validate color_theme is valid."""
        if v is None:
            return v

        if v not in VALID_COLOR_THEMES:
            raise ValueError(
                f"Invalid color_theme: {v}. Must be one of {', '.join(VALID_COLOR_THEMES)}"
            )

        return v


class FontFamilyValidatorMixin:
    """
    Mixin providing font_family field validation.

    Add to any Pydantic model that has a `font_family` field.
    """

    @field_validator("font_family", mode="before", check_fields=False)
    @classmethod
    def validate_font_family_field(cls, v: str | None) -> str | None:
        """Validate font_family is valid."""
        if v is None:
            return v

        if v not in VALID_FONT_FAMILIES:
            raise ValueError(
                f"Invalid font_family: {v}. Must be one of {', '.join(VALID_FONT_FAMILIES)}"
            )

        return v


# ============================================================================
# Image Generation Validation
# ============================================================================


class ImageGenerationValidatorMixin:
    """Mixin providing image generation field validation.

    Add to any Pydantic model that has image_generation_default_quality,
    image_generation_default_size, or image_generation_output_format fields.

    A quality or size preference is an INTENT (ADR-305): what it may be depends on
    the image model the administrator configured, which can change after it was
    stored. Only its shape is validated here; the image domain maps it onto the
    configured model's offer at run time (``image_generation/preferences.py``).
    """

    @field_validator("image_generation_default_quality", mode="before", check_fields=False)
    @classmethod
    def validate_image_generation_quality(cls, v: str | None) -> str | None:
        """Validate the shape of an image quality preference."""
        if v is None:
            return v

        from src.core.constants import IMAGE_GENERATION_QUALITY_PATTERN

        if not re.fullmatch(IMAGE_GENERATION_QUALITY_PATTERN, v):
            raise ValueError(f"Invalid image quality: {v}. Expected a short lowercase token")
        return v

    @field_validator("image_generation_default_size", mode="before", check_fields=False)
    @classmethod
    def validate_image_generation_size(cls, v: str | None) -> str | None:
        """Validate the shape of an image size preference (WIDTHxHEIGHT)."""
        if v is None:
            return v

        from src.core.constants import IMAGE_GENERATION_SIZE_PATTERN

        if not re.fullmatch(IMAGE_GENERATION_SIZE_PATTERN, v):
            raise ValueError(f"Invalid image size: {v}. Expected WIDTHxHEIGHT")
        return v

    @field_validator("image_generation_output_format", mode="before", check_fields=False)
    @classmethod
    def validate_image_generation_format(cls, v: str | None) -> str | None:
        """Validate image generation output format is supported."""
        if v is None:
            return v

        from src.core.constants import IMAGE_GENERATION_VALID_FORMATS

        if v not in IMAGE_GENERATION_VALID_FORMATS:
            raise ValueError(
                f"Invalid image format: {v}. "
                f"Must be one of {', '.join(IMAGE_GENERATION_VALID_FORMATS)}"
            )
        return v


# ============================================================================
# Password Validation
# ============================================================================


def password_field(description: str = "User password") -> Any:
    """
    Factory for password field with standard constraints.

    Usage:
        password: str = password_field()
        new_password: str = password_field("New password")

    Returns:
        Pydantic Field with min/max length and description
    """
    return Field(
        ...,
        min_length=PASSWORD_MIN_LENGTH,
        max_length=PASSWORD_MAX_LENGTH,
        description=f"{description} ({PASSWORD_MIN_LENGTH}-{PASSWORD_MAX_LENGTH} characters)",
    )


class PasswordValidatorMixin:
    """
    Mixin providing password field validation with security requirements.

    Add to any Pydantic model that has a `password` or `new_password` field.
    Validates against strict password requirements (uppercase, lowercase, digit, special char).
    """

    @field_validator("password", "new_password", mode="before", check_fields=False)
    @classmethod
    def validate_password_field(cls, v: str | None) -> str | None:
        """Validate password meets security requirements."""
        if v is None:
            return v
        return validate_password_strict(v)


class UserBase(BaseModel, TimezoneValidatorMixin, ThemeValidatorMixin, FontFamilyValidatorMixin):
    """
    Base schema for user data - single source of truth for user fields.

    Contains all common user fields found in UserResponse (auth) and UserProfile (users).
    Specific schemas can extend this and add domain-specific fields.

    Note: Does not include `language`, `personality_id`, or `home_address` which are
    specific to UserProfile. Subclasses should add these as needed.
    """

    id: UUID = Field(..., description="User ID")
    email: EmailStr = Field(..., description="User email address")
    full_name: str | None = Field(None, description="User full name")
    timezone: str = Field(default=DEFAULT_USER_DISPLAY_TIMEZONE, description="User's IANA timezone")
    is_active: bool = Field(..., description="User account is active")
    is_verified: bool = Field(..., description="User email is verified")
    is_superuser: bool = Field(..., description="User has superuser privileges")
    oauth_provider: str | None = Field(None, description="OAuth provider name")
    picture_url: str | None = Field(None, description="Profile picture URL")
    memory_enabled: bool = Field(default=True, description="Long-term memory enabled")
    execution_mode: str = Field(
        default="pipeline",
        description="Execution mode: 'pipeline' (classic planner) or 'react' (ReAct agent loop)",
    )
    exchange_rhythm: ExchangeRhythm = Field(
        default_factory=lambda: effective_exchange_rhythm(None),
        description=(
            "Effective exchange rhythm (ADR-311): the person's choice, else the instance "
            "default — 'frequent' (every tool bound, the prompt shaped for the next "
            "turn's cache) or 'occasional' (tools chosen by relevance). Occasional while "
            "the ReAct model cannot take every tool (ADR-404)."
        ),
    )
    frequent_exchanges_available: bool = Field(
        # Read at call time: the module's own function, never a copy taken when the class is built.
        default_factory=lambda: frequent_exchanges_supported(),
        description=(
            "Whether frequent exchanges can be chosen (ADR-404): the ReAct model defers "
            "tool loading or takes the whole catalogue within the eager ceiling. False: the "
            "effective rhythm is occasional and the API refuses 'frequent'."
        ),
    )
    voice_enabled: bool = Field(default=False, description="Voice comments (TTS) enabled")
    speaking_avatar_enabled: bool = Field(
        default=False, description="Personal speaking avatar enabled"
    )
    voice_mode_enabled: bool = Field(
        default=False, description="Voice mode (wake word + STT input) enabled"
    )
    voice_stt_mode: str = Field(
        default="local",
        description=(
            "Voice STT backend: 'local' (Sherpa-onnx, free) or 'remote' "
            "(ElevenLabs Scribe, billed per audio duration)."
        ),
    )
    tokens_display_enabled: bool = Field(
        default=False, description="Token usage and costs display enabled"
    )
    debug_panel_enabled: bool = Field(
        default=False, description="Debug panel enabled (requires admin user access setting)"
    )
    # ADR-083 Phase 2 cleanup: per-user `sub_agents_enabled` toggle removed
    # (Option B). Delegation is gated by the global SUB_AGENTS_ENABLED flag.
    response_display_mode: str = Field(
        default="cards",
        description="Response display mode: cards (HTML data cards), html (rich formatting), "
        "html_cards (rich HTML with selected data cards), markdown (plain text)",
    )
    onboarding_completed: bool = Field(
        default=False, description="Onboarding tutorial has been completed/dismissed"
    )
    login_notifications_enabled: bool = Field(
        default=True,
        description="Notify the user's devices on logins from unattested devices (D2, A4)",
    )
    onboarding_checklist: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Starter checklist card state (UXR A10): {dismissed_at, "
            "celebrated_at} ISO-UTC — item states are detected live."
        ),
    )
    theme: str = Field(
        default="system", description="Display mode: light, dark, system, oled, auto"
    )
    theme_light_start_minute: int = Field(
        default=USER_THEME_LIGHT_START_MINUTE,
        description="Start of light mode, minutes from midnight in the account timezone",
    )
    theme_dark_start_minute: int = Field(
        default=USER_THEME_DARK_START_MINUTE,
        description="Start of absolute black mode, minutes from midnight in the account timezone",
    )
    color_theme: str = Field(
        default="default", description="User color theme: default, ocean, forest, sunset, slate"
    )
    icon_style: IconStyle = Field(
        default=USER_ICON_STYLE_DEFAULT,
        description="Interface icon style: lucide, fluent, flex",
    )
    font_family: str = Field(
        default="system",
        description="User font family: system, noto-sans, plus-jakarta-sans, ibm-plex-sans, geist, source-sans-pro, merriweather, libre-baskerville, fira-code",
    )
    font_size: int = Field(
        default=USER_FONT_SIZE_DEFAULT_PX,
        description=(
            "Interface text size in CSS px at the browser's default root size "
            f"({USER_FONT_SIZE_MIN_PX}-{USER_FONT_SIZE_MAX_PX})"
        ),
    )
    # Image Generation preferences
    image_generation_enabled: bool = Field(default=False, description="AI image generation enabled")
    image_generation_default_quality: str = Field(
        default="medium", description="Default image quality: low, medium, high"
    )
    image_generation_default_size: str = Field(
        default="1024x1024", description="Default image size"
    )
    image_generation_output_format: str = Field(
        default="png", description="Default output format: png, jpeg, webp"
    )
    image_generation_prompt_enhancement: bool = Field(
        default=False,
        description="Image prompts rewritten with recognised techniques before generation",
    )
    # Document preferences: a stored value nobody knows reads as the owner's default.
    document_illustrations: DocumentIllustrations = Field(
        default=DOCUMENT_ILLUSTRATIONS_DEFAULT,
        description="Illustrations in generated documents: auto, on_request, never",
    )
    document_animations: DocumentAnimations = Field(
        default=DOCUMENT_ANIMATIONS_DEFAULT,
        description="Animations in generated decks: presented, always, never",
    )
    use_last_known_location: bool = Field(
        default=False,
        description=(
            "Opt-in for persisting the browser geolocation, used by all "
            "features (chat tools, scheduled actions, proactive jobs) when "
            "the live position is unavailable."
        ),
    )
    health_metrics_agents_enabled: bool = Field(
        default=False,
        description=(
            "Opt-in for Health Metrics integrations with the assistant "
            "(agents, Heartbeat source, journal/memory context)."
        ),
    )
    settings_shortcuts: list[str] = Field(
        default_factory=list,
        description=(
            "Settings section tokens pinned to the floating shortcuts dock "
            "(ADR-277) — the frontend's vocabulary, at most the runtime cap."
        ),
    )

    created_at: datetime = Field(..., description="Account creation timestamp")
    updated_at: datetime = Field(..., description="Last update timestamp")

    model_config = {"from_attributes": True}

    @field_validator("settings_shortcuts", mode="before")
    @classmethod
    def _read_settings_shortcuts_as_stored(cls, value: Any) -> list[str]:
        """The column is read as stored: a malformed entry is dropped, never a
        500 on ``/auth/me`` (the tolerant reader of ADR-277)."""
        return sanitize_settings_shortcuts(value, max_count=settings.settings_shortcuts_max_count)

    @field_validator("memory_enabled", mode="before")
    @classmethod
    def set_memory_enabled_default(cls, v: bool | None) -> bool:
        """Ensure memory_enabled defaults to True if None."""
        return v if v is not None else True

    @field_validator("voice_enabled", "speaking_avatar_enabled", mode="before")
    @classmethod
    def set_voice_enabled_default(cls, v: bool | None) -> bool:
        """Ensure voice_enabled defaults to False if None."""
        return v if v is not None else False

    @field_validator("voice_mode_enabled", mode="before")
    @classmethod
    def set_voice_mode_enabled_default(cls, v: bool | None) -> bool:
        """Ensure voice_mode_enabled defaults to False if None."""
        return v if v is not None else False

    @field_validator("voice_stt_mode", mode="before")
    @classmethod
    def set_voice_stt_mode_default(cls, v: str | None) -> str:
        """Coerce ``voice_stt_mode`` to 'local' for any unexpected value."""
        if v in ("local", "remote"):
            return v
        return "local"

    @field_validator("tokens_display_enabled", mode="before")
    @classmethod
    def set_tokens_display_enabled_default(cls, v: bool | None) -> bool:
        """Ensure tokens_display_enabled defaults to False if None."""
        return v if v is not None else False

    @field_validator("debug_panel_enabled", mode="before")
    @classmethod
    def set_debug_panel_enabled_default(cls, v: bool | None) -> bool:
        """Ensure debug_panel_enabled defaults to False if None."""
        return v if v is not None else False

    @field_validator("use_last_known_location", mode="before")
    @classmethod
    def set_use_last_known_location_default(cls, v: bool | None) -> bool:
        """Ensure use_last_known_location defaults to False if None."""
        return v if v is not None else False

    @field_validator("health_metrics_agents_enabled", mode="before")
    @classmethod
    def set_health_metrics_agents_enabled_default(cls, v: bool | None) -> bool:
        """Ensure health_metrics_agents_enabled defaults to False if None."""
        return v if v is not None else False

    @field_validator("image_generation_prompt_enhancement", mode="before")
    @classmethod
    def set_image_generation_prompt_enhancement_default(cls, v: bool | None) -> bool:
        """Ensure image_generation_prompt_enhancement defaults to False if None."""
        return v if v is not None else False

    @field_validator("document_illustrations", mode="before")
    @classmethod
    def read_document_illustrations(cls, v: str | None) -> DocumentIllustrations:
        """The stored choice, through the one door that defaults an unknown value."""
        return illustrations_of(v)

    @field_validator("document_animations", mode="before")
    @classmethod
    def read_document_animations(cls, v: str | None) -> DocumentAnimations:
        """The stored choice, through the one door that defaults an unknown value."""
        return animations_of(v)

    @field_validator("exchange_rhythm", mode="before")
    @classmethod
    def resolve_exchange_rhythm(cls, v: str | None) -> ExchangeRhythm:
        """Publish the rhythm a turn runs with: never chosen follows the instance default."""
        return effective_exchange_rhythm(v)

    @field_validator("response_display_mode", mode="before")
    @classmethod
    def set_response_display_mode_default(cls, v: str | None) -> str:
        """Ensure response_display_mode defaults to 'cards' if None."""
        return v if v is not None else "cards"

    @field_validator("onboarding_completed", mode="before")
    @classmethod
    def set_onboarding_completed_default(cls, v: bool | None) -> bool:
        """Ensure onboarding_completed defaults to False if None."""
        return v if v is not None else False

    @field_validator("theme", mode="before")
    @classmethod
    def set_theme_default(cls, v: str | None) -> str:
        """Ensure theme defaults to 'system' if None."""
        return v if v is not None else "system"

    @field_validator("color_theme", mode="before")
    @classmethod
    def set_color_theme_default(cls, v: str | None) -> str:
        """Ensure color_theme defaults to 'default' if None."""
        return v if v is not None else "default"

    @field_validator("icon_style", mode="before")
    @classmethod
    def set_icon_style_default(cls, value: str | None) -> str:
        """Read a missing preference as the rollout default."""
        return value if value is not None else USER_ICON_STYLE_DEFAULT

    @field_validator("font_family", mode="before")
    @classmethod
    def set_font_family_default(cls, v: str | None) -> str:
        """Ensure font_family defaults to 'system' if None."""
        return v if v is not None else "system"

    @field_validator("font_size", mode="before")
    @classmethod
    def set_font_size_default(cls, v: int | None) -> int:
        """Ensure font_size defaults to the default size if None."""
        return v if v is not None else USER_FONT_SIZE_DEFAULT_PX

    @field_validator("theme_light_start_minute", mode="before")
    @classmethod
    def set_theme_light_default(cls, value: int | None) -> int:
        """Unpersisted model instances read the same default as the database."""
        return value if value is not None else USER_THEME_LIGHT_START_MINUTE

    @field_validator("theme_dark_start_minute", mode="before")
    @classmethod
    def set_theme_dark_default(cls, value: int | None) -> int:
        """Unpersisted model instances read the same default as the database."""
        return value if value is not None else USER_THEME_DARK_START_MINUTE


class ProvenanceItem(BaseModel):
    """One resolved provenance reference, as the API publishes it.

    ``excerpt`` is read LIVE from the source turn and capped for display; it is
    never stored. A tombstone (``is_tombstone``) carries a date and nothing
    else: the reader deleted that conversation, and undoing their deletion here
    would make it not a deletion.
    """

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(description="The reference row.")
    outcome: str = Field(description="`origin`, `evidence` or `contradiction`.")
    captured_at: datetime = Field(
        description="When the signal was observed — survives the source being deleted."
    )
    conversation_id: UUID | None = Field(
        default=None, description="The live conversation, or None once it is gone."
    )
    excerpt: str | None = Field(
        default=None,
        description="Short live quotation of the turn; None for a tombstone.",
    )
    is_tombstone: bool = Field(
        description="True when the source no longer exists — dated, but sourceless."
    )


class ProvenanceResponse(BaseModel):
    """The bounded trail behind one belief, and the bound itself."""

    references: list[ProvenanceItem]
    total: int = Field(ge=0, description="How many references are kept right now.")
    kept_at_most: int = Field(
        ge=1,
        description=(
            "Cap on the trail. Published rather than applied silently: an "
            "enforced bound the reader cannot see is a trap (ADR-184)."
        ),
    )

    @classmethod
    def from_references(cls, references: Sequence[Any]) -> ProvenanceResponse:
        """Build the payload from resolved references.

        Three routes answer "why does LIA think this?" — one per subject — and
        every one of them was assembling this payload by hand, including the
        published cap. Three copies is two chances for one of them to forget
        that the trail is capped, and to read as complete when it is not.

        Args:
            references: ``ResolvedReference`` values, newest first. Typed
                loosely to keep this schema module free of a repository import
                (the repository already imports this one).

        Returns:
            The references, their exact count, and the published cap.
        """
        from src.core.constants import PROVENANCE_MAX_REFERENCES_PER_SUBJECT

        items = [
            ProvenanceItem(
                id=reference.id,
                outcome=reference.outcome,
                captured_at=reference.captured_at,
                conversation_id=reference.conversation_id,
                excerpt=reference.excerpt,
                is_tombstone=reference.is_tombstone,
            )
            for reference in references
        ]
        return cls(
            references=items,
            total=len(items),
            kept_at_most=PROVENANCE_MAX_REFERENCES_PER_SUBJECT,
        )
