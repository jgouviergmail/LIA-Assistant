"""The voice a Fish Audio rehearsal speaks a practised language with.

A Fish Audio voice is BOUND to the language it was made in. The vendor says it
twice (read 2026-11-25) — « Voices bias pronunciation toward their own language,
so pair it with ``language`` », and of the synthesis request's own language tag:
« It is not passed to the speech model and does not change the voice, accent or
audio quality » — and it was heard the same day: a French voice on an agent
published in Spanish spoke Spanish with a French accent, the same with the tag
set to ``es``, to ``fr`` or left out.

So a rehearsal keeps the person's voice only where the vendor DECLARES it for
the practised language (a voice model lists its ``languages``) and tags it with
no OTHER variant of it than the practised one, and otherwise
speaks with one of the vendor's OWN voices (its « Fish Official » author): each
declares one language and is tagged with its region (``es-mx``, ``fr-ca``,
``en-gb``…, measured the same day for every variant LIA practises), the most
used first. The community shelf is never read here: its most used voices are
clones nobody licensed (ADR-345).

Each is tagged ``male`` or ``female`` too, and every variant LIA practises has
both (measured the same day; the listing takes several tags and returns the
voices carrying all of them). A session plays a character: it speaks with a
voice of its gender, the person's own wherever the vendor does not tag it with
the other one. The gender goes before the region.

Every request goes through the library's one door (``fish_request``): the
account's allowance, and failures typed by their facts.
"""

from __future__ import annotations

from typing import Any, Final

import httpx

from src.core.constants import (
    DEFAULT_FISHAUDIO_BASE_URL,
    FISHAUDIO_LANGUAGE_VOICE_CANDIDATES,
    FISHAUDIO_OFFICIAL_AUTHOR_ID,
)
from src.core.i18n_types import iso_639_1_code
from src.core.language_learning import language_of_variant, sibling_variants
from src.core.training import VoiceGender
from src.domains.live.providers.protocol import LanguageVoice
from src.domains.live.providers.voice_fit import other_gender
from src.domains.voice.fishaudio.voices import (
    VOICE_ID_PATTERN,
    FishVoicesError,
    fish_request,
    voice_option,
)
from src.domains.voice.fishaudio.wire import auth_headers
from src.infrastructure.utils.tls_context import shared_http1_tls_context

#: What the speech model's own voices speak (``clara``, ``nora``…): they are
#: named, not library ids, and « exist only there » — an engine the vendor
#: documents, and its session records show, as speaking English alone.
_ENGLISH: Final = "en"
#: What the option reader is told these voices are (never shown: none is offered).
_SOURCE: Final = "official"
#: The listing's order: the most used voice first, a stable one.
_MOST_USED_FIRST: Final = "task_count"


def _strings(entity: object, field: str) -> frozenset[str]:
    """A list of words a voice model declares (its languages, its tags), lower-case."""
    values = entity.get(field) if isinstance(entity, dict) else None
    return frozenset(str(value).lower() for value in values or [] if isinstance(value, str))


async def _json(
    client: httpx.AsyncClient,
    api_key: str,
    path: str,
    *,
    bound: float,
    **params: str | int | list[str],
) -> Any:
    response = await fish_request(
        client, api_key, "GET", path, bound_s=bound, params=params or None
    )
    try:
        return response.json()
    except ValueError as exc:
        raise FishVoicesError("Fish Audio voices answer is not JSON") from exc


async def _declared(
    client: httpx.AsyncClient, api_key: str, voice_id: str | None, *, bound: float
) -> tuple[frozenset[str], frozenset[str]]:
    """The languages and the tags the vendor declares for a voice.

    Nothing for a voice the agent does not name or the library lost; English
    alone for a voice of the speech model, which the library does not hold.
    """
    if not voice_id:
        return frozenset(), frozenset()
    if not VOICE_ID_PATTERN.fullmatch(voice_id):
        return frozenset({_ENGLISH}), frozenset()
    try:
        entity = await _json(client, api_key, f"/model/{voice_id}", bound=bound)
    except FishVoicesError as error:
        if error.kind == "not_found":
            return frozenset(), frozenset()
        raise
    return _strings(entity, "languages"), _strings(entity, "tags")


def _of_another_region(tags: frozenset[str], variant: str) -> bool:
    """Whether a voice is tagged with another variant of the language, and not this one."""
    return variant.lower() not in tags and any(
        sibling.lower() in tags for sibling in sibling_variants(variant)
    )


def _of_other_gender(tags: frozenset[str], gender: VoiceGender | None) -> bool:
    """Whether a voice is tagged with the other gender than the character's, and not its own."""
    return gender is not None and gender not in tags and other_gender(gender) in tags


async def _vendor_voice(
    client: httpx.AsyncClient, api_key: str, code: str, *, bound: float, tags: tuple[str, ...]
) -> str | None:
    """The vendor's own most used voice of the language carrying every tag asked."""
    payload = await _json(
        client,
        api_key,
        "/model",
        bound=bound,
        author_id=FISHAUDIO_OFFICIAL_AUTHOR_ID,
        language=code,
        sort_by=_MOST_USED_FIRST,
        page_size=FISHAUDIO_LANGUAGE_VOICE_CANDIDATES,
        **({"tag": list(tags)} if tags else {}),
    )
    items = payload.get("items") if isinstance(payload, dict) else None
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or code not in _strings(item, "languages"):
            continue
        # The listing is asked for every tag, and held to it: what is named carries them.
        if not set(tags) <= _strings(item, "tags"):
            continue
        option = voice_option(item, _SOURCE)
        if option is not None:
            return option.voice_id
    return None


async def _fitting(
    client: httpx.AsyncClient,
    api_key: str,
    variant: str,
    gender: VoiceGender | None,
    own: tuple[frozenset[str], frozenset[str]],
    *,
    code: str,
    bound: float,
) -> LanguageVoice | None:
    """The voice of the language and of ``gender``, of the practised region where there is one.

    Args:
        client: A client on the vendor's root.
        api_key: The person's key.
        variant: The practised regional variant.
        gender: The gender the voice must not speak against; None for any.
        own: The languages and the tags the vendor declares for the person's voice.
        code: The practised language's code.
        bound: The bound of each request.

    Returns:
        The person's voice kept, or one of the vendor's own named; None when
        neither the person's nor any of the vendor's is of the language and
        of the gender.
    """
    languages, tags = own
    kept = LanguageVoice(voice=None, native=True)
    suits = code in languages and not _of_other_gender(tags, gender)
    if suits and not _of_another_region(tags, variant):
        return kept
    asked = (gender,) if gender is not None else ()
    regional = await _vendor_voice(
        client, api_key, code, bound=bound, tags=(variant.lower(), *asked)
    )
    if regional is not None:
        return LanguageVoice(voice=regional, native=True)
    if suits:
        # Of another region, and the vendor has none of the practised one: their own.
        return kept
    voice = await _vendor_voice(client, api_key, code, bound=bound, tags=asked)
    return LanguageVoice(voice=voice, native=True) if voice is not None else None


async def language_voice(
    api_key: str,
    ordinary: str | None,
    variant: str,
    gender: VoiceGender | None,
    *,
    timeout_seconds: float,
    base_url: str = DEFAULT_FISHAUDIO_BASE_URL,
    transport: httpx.AsyncBaseTransport | None = None,
) -> LanguageVoice:
    """The voice a rehearsal in ``variant`` speaks with.

    Args:
        api_key: The person's key.
        ordinary: The voice of the person's own agent, or None when it names none.
        variant: The practised regional variant.
        gender: The gender of the character the session plays, or None.
        timeout_seconds: The bound of each request, its wait for a slot included.
        base_url: The vendor's API root.
        transport: A test transport.

    Returns:
        The person's voice kept when the vendor declares it for the language
        and tags it with neither the OTHER gender than the character's nor
        another variant than the practised one; else the vendor's own voice of
        the variant and the gender; else its own voice of the gender in the
        language. Where no voice is of the gender, the same with the language
        alone; else the person's voice, not native — the vendor names none.

    Raises:
        FishVoicesError: When the vendor's library cannot be read.
    """
    language = language_of_variant(variant)
    if language is None:
        return LanguageVoice(voice=None, native=False)
    code = iso_639_1_code(language)
    async with httpx.AsyncClient(
        verify=shared_http1_tls_context(),
        base_url=base_url,
        timeout=timeout_seconds,
        transport=transport,
        headers=auth_headers(api_key),
    ) as client:
        own = await _declared(client, api_key, ordinary, bound=timeout_seconds)
        found = await _fitting(
            client, api_key, variant, gender, own, code=code, bound=timeout_seconds
        )
        if found is None and gender is not None:
            # No voice of that gender speaks the language: the language alone decides.
            found = await _fitting(
                client, api_key, variant, None, own, code=code, bound=timeout_seconds
            )
    return found or LanguageVoice(voice=None, native=False)


__all__ = ["language_voice"]
