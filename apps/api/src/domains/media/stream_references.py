"""Regional provider metadata enriches the declared brands, never decides membership."""

from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.core.constants import (
    MEDIA_CINEMA_TEXT_MAX_CHARS,
    MEDIA_TMDB_CACHE_PREFIX,
    MEDIA_TMDB_ID_MAX,
    MEDIA_TMDB_PROFILE_SIZE,
    MEDIA_TMDB_REFERENCE_TTL_SECONDS,
)
from src.core.i18n_types import Language
from src.domains.connectors.clients.tmdb_client import TmdbClient, TmdbError
from src.domains.media.cinema_service import tmdb_locale
from src.domains.media.countries import require_country
from src.domains.media.stream_access import ensure_stream_available
from src.domains.media.stream_platforms import (
    STREAM_PLATFORMS,
    Monetization,
    PlatformKey,
    platform_ids,
)
from src.domains.media.tmdb_cache import cached
from src.domains.media.tmdb_values import image_path, mapping, text, whole
from src.domains.media.urls import tmdb_image_url
from src.domains.media.works import WorkKind


class ProviderVariant(BaseModel):
    """One source identity, named and pictured only when the reference supplies it."""

    model_config = ConfigDict(frozen=True)
    provider_id: int = Field(description="Exact source identity.")
    name: str = Field(description="Source display name.")
    logo_url: str | None = Field(description="Proxied logo; absent when unknown or unsafe.")


class ProviderReference(BaseModel):
    """A readable reference, possibly empty; an invalid row refuses the reference."""

    providers: tuple[ProviderVariant, ...] = Field(description="Valid source entries.")


class PlatformResponse(BaseModel):
    """Every declared brand remains present even when absent from the source reference."""

    key: PlatformKey = Field(description="Stable brand key.")
    name: str = Field(description="Declared brand label.")
    provider_ids: tuple[int, ...] = Field(description="Declared regional source identities.")
    monetizations: tuple[Monetization, ...] = Field(description="Admitted access modes.")
    variants: tuple[ProviderVariant, ...] = Field(
        description="Known source metadata, not availability evidence."
    )


class PlatformsResponse(BaseModel):
    """Reference status is separate from coverage or work availability."""

    country: str = Field(description="Requested region, never substituted.")
    platforms: tuple[PlatformResponse, ...] = Field(description="All declared brands.")
    sources: dict[WorkKind, Literal["used", "empty", "unavailable"]] = Field(
        description="Status of each provider reference."
    )


def provider_reference(payload: Mapping[str, object]) -> ProviderReference:
    """Validate the whole source inventory; an unreadable list is not an empty success."""
    rows = payload.get("results")
    if not isinstance(rows, list):
        raise ValueError("Unreadable provider reference")
    found: dict[int, ProviderVariant] = {}
    for raw in rows:
        row = mapping(raw)
        identifier = whole(row.get("provider_id"))
        name = text(row.get("provider_name"), MEDIA_CINEMA_TEXT_MAX_CHARS)
        if identifier is None or not 1 <= identifier <= MEDIA_TMDB_ID_MAX or not name:
            raise ValueError("Unreadable provider reference")
        value = ProviderVariant(
            provider_id=identifier,
            name=name,
            logo_url=tmdb_image_url(MEDIA_TMDB_PROFILE_SIZE, image_path(row.get("logo_path"))),
        )
        if identifier in found and value != found[identifier]:
            raise ValueError("Conflicting provider reference")
        found[identifier] = value
    return ProviderReference(providers=tuple(found.values()))


def project_platforms(
    country: str, references: Mapping[WorkKind, ProviderReference | None]
) -> PlatformsResponse:
    """Enrich by exact ID; no provider name or missing metadata changes admission."""
    code = require_country(country).code
    variants = {
        p.provider_id: p for ref in references.values() if ref is not None for p in ref.providers
    }
    return PlatformsResponse(
        country=code,
        platforms=tuple(
            PlatformResponse(
                key=key,
                name=spec.name,
                provider_ids=tuple(sorted(platform_ids(key, code))),
                monetizations=tuple(sorted(spec.modes)),
                variants=tuple(
                    variants[i] for i in sorted(platform_ids(key, code)) if i in variants
                ),
            )
            for key, spec in STREAM_PLATFORMS.items()
        ),
        sources={
            kind: "unavailable" if ref is None else "used" if ref.providers else "empty"
            for kind, ref in references.items()
        },
    )


async def _reference(kind: WorkKind, country: str, language: Language) -> ProviderReference:
    locale = tmdb_locale(language)

    async def build() -> ProviderReference:
        async with TmdbClient() as client:
            payload = await client.get(
                f"/watch/providers/{kind}", {"watch_region": country, "language": locale}
            )
        try:
            return provider_reference(payload)
        except ValueError as error:
            raise TmdbError("unreadable") from error

    return await cached(
        f"{MEDIA_TMDB_CACHE_PREFIX}:providers:{kind}:{country}:{locale}",
        ProviderReference,
        lambda _: MEDIA_TMDB_REFERENCE_TTL_SECONDS,
        build,
    )


async def read_platforms(*, country: str, language: Language) -> PlatformsResponse:
    """Read small shared references, separately from bulk catalogue admission."""
    await ensure_stream_available()
    code = require_country(country).code
    references: dict[WorkKind, ProviderReference | None] = {}
    for kind in ("movie", "tv"):
        try:
            references[kind] = await _reference(kind, code, language)
        except TmdbError:
            references[kind] = None
    return project_platforms(code, references)
