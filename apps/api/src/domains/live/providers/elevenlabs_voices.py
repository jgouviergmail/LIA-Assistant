"""The voice an ElevenLabs rehearsal speaks a practised language with.

An ElevenLabs voice is BOUND to the language it was made in — the vendor's own
words (read 2026-11-25): « The accent used when generating audio comes from the
voice that you use […] if you use a voice that is not native to the language,
it might retain its native accent ». The same defect was heard that day on the
other agent-bound vendor: a French voice spoke Spanish with a French accent.

What the vendor DECLARES of each voice of the person's library decides
(measured the same day on a real library):

- ``labels.language``: the language the voice was made in — its native one —
  and ``labels.accent``: the accent it has in it;
- ``labels.gender``: ``male``, ``female`` or ``neutral``;
- ``verified_languages``: the languages it was verified in, each with a locale
  (``es-ES``, ``fr-CA``, ``cmn-CN``) and the accent it has THERE — a British
  voice is listed under ``en-US`` with the accent ``en-british``, so a locale
  alone does not say a region;
- ``category``: ``premade`` for the vendor's own voices, made to speak many
  languages.

A rehearsal plays a character: among the voices the vendor declares for the
language, one of the character's gender comes first — a woman of the quarter
spoke in a man's voice the day the language alone decided. Then, in that
order: a native voice of the library, one of the vendor's own verified for the
language, any voice verified for it; then a voice of the practised region
before one of another; then by name — the listing's own order is nobody's
choice.

The person's own voice stays first of all: the one they set for the language
on the portal itself (a language preset), else their agent's when it is native.
It gives way only to what the vendor declares against it: the OTHER gender,
when the library holds a voice of the character's for the language; ANOTHER
region, when it holds a native voice of the practised one. A voice whose gender
or region the vendor does not say is not presumed wrong. A library that
declares no voice for the language names none: the person's voice stays, said
as not native.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

from src.core.i18n_types import Language, canonical_language, iso_639_1_code
from src.core.language_learning import language_of_variant, region_of_variant, sibling_variants
from src.core.training import VoiceGender
from src.domains.live.providers.protocol import LanguageVoice
from src.domains.live.providers.voice_fit import AGAINST, FITS, UNSAID, gender_fit

#: The vendor's own voices, as its library files them.
_VENDOR_VOICES: Final = "premade"
#: The accents the vendor's labels name for a practised region, in its own
#: words, for each language LIA practises (read 2026-11-25 on a real library; a
#: label may carry the language as a prefix: ``en-british``, ``es-mexican``). A
#: region absent here is told by the vendor's place tag alone.
_ACCENTS: Final[dict[Language, dict[str, frozenset[str]]]] = {
    "fr": {"FR": frozenset({"parisian"}), "CA": frozenset({"quebec"})},
    "en": {"GB": frozenset({"british"}), "US": frozenset({"american"})},
    "es": {
        "ES": frozenset({"peninsular"}),
        "MX": frozenset({"mexican", "latin american", "latin"}),
    },
    "de": {},
    "it": {},
    "zh-CN": {},
}
#: How the vendor declares a voice for a language, the closest first: made in
#: it, one of the vendor's own verified in it, verified in it.
_NATIVE: Final = 0
_VENDOR_VERIFIED: Final = 1
_VERIFIED: Final = 2


@dataclass(frozen=True, slots=True)
class _Played:
    """What a rehearsal practises and plays.

    Attributes:
        language: The practised language.
        variant: Its practised regional variant.
        gender: The gender of the character the rehearsal plays, or None.
    """

    language: Language
    variant: str
    gender: VoiceGender | None


def _object(value: object) -> dict[str, Any]:
    """Treat an absent object as empty."""
    return {str(key): item for key, item in value.items()} if isinstance(value, Mapping) else {}


def _voice_id(row: Mapping[str, Any]) -> str | None:
    voice_id = row.get("voice_id")
    return voice_id if isinstance(voice_id, str) and voice_id else None


def _accent(label: object, language: Language) -> str:
    """An accent label in the vendor's bare words (``en-british`` → ``british``)."""
    accent = label.strip().lower() if isinstance(label, str) else ""
    return accent.removeprefix(f"{iso_639_1_code(language)}-").replace("-", " ")


def _declarations(row: Mapping[str, Any], language: Language) -> Iterator[tuple[str, str]]:
    """What the vendor declares of a voice in ``language``: each ``(place, accent)``.

    Its verified entries of that language — ``place`` is the vendor's own tag of
    where it was verified, upper-case (``ES-ES``, ``CMN-CN``) — and its own
    accent when the language is the one it was made in (a clone is verified
    nowhere).
    """
    verified = row.get("verified_languages")
    for entry in verified if isinstance(verified, list) else []:
        if isinstance(entry, Mapping) and canonical_language(entry.get("language")) == language:
            place = entry.get("locale")
            yield (
                place.upper() if isinstance(place, str) else "",
                _accent(entry.get("accent"), language),
            )
    labels = _object(row.get("labels"))
    if canonical_language(labels.get("language")) == language:
        yield "", _accent(labels.get("accent"), language)


def _is_verified(row: Mapping[str, Any], language: Language) -> bool:
    """Whether the vendor verified the voice in ``language``."""
    verified = row.get("verified_languages")
    return any(
        isinstance(entry, Mapping) and canonical_language(entry.get("language")) == language
        for entry in (verified if isinstance(verified, list) else [])
    )


def _is_native(row: Mapping[str, Any], language: Language) -> bool:
    """Whether the vendor declares the voice as made in ``language``."""
    return canonical_language(_object(row.get("labels")).get("language")) == language


def _rank(row: Mapping[str, Any], language: Language) -> int | None:
    """How the vendor declares a voice for ``language``; None when it does not."""
    if _is_native(row, language):
        return _NATIVE
    if not _is_verified(row, language):
        return None
    return _VENDOR_VERIFIED if row.get("category") == _VENDOR_VOICES else _VERIFIED


def _ranked(
    voices: Sequence[Mapping[str, Any]], language: Language
) -> list[tuple[int, Mapping[str, Any]]]:
    """The voices the vendor declares for ``language``, each with how it does."""
    ranked: list[tuple[int, Mapping[str, Any]]] = []
    for row in voices:
        rank = _rank(row, language)
        if rank is not None:
            ranked.append((rank, row))
    return ranked


def _gender_fit(row: Mapping[str, Any], played: _Played) -> int:
    """How the voice stands to the played character's gender, from the vendor's label."""
    return gender_fit(_object(row.get("labels")).get("gender"), played.gender)


def _region_fit(row: Mapping[str, Any], played: _Played) -> int:
    """How the voice stands to the practised region, from what the vendor declares."""
    region = region_of_variant(played.variant)
    accents = _ACCENTS[played.language]
    own = accents.get(region, frozenset())
    other_regions = {region_of_variant(sibling) for sibling in sibling_variants(played.variant)}
    others = frozenset().union(*(accents.get(other, frozenset()) for other in other_regions))
    fit = UNSAID
    for place, accent in _declarations(row, played.language):
        if accent in own or (place.endswith(f"-{region}") and accent not in others):
            return FITS
        if accent in others or any(place.endswith(f"-{other}") for other in other_regions):
            fit = AGAINST
    return fit


def _preset_voice(agent: Mapping[str, Any], language: Language) -> str | None:
    """The voice the person set for ``language`` on the portal (a language preset), if any."""
    presets = _object(_object(agent.get("conversation_config")).get("language_presets"))
    for code, preset in presets.items():
        if canonical_language(code) != language:
            continue
        voice = _object(_object(_object(preset).get("overrides")).get("tts")).get("voice_id")
        if isinstance(voice, str) and voice:
            return voice
    return None


def _row(voices: Sequence[Mapping[str, Any]], voice_id: object) -> Mapping[str, Any] | None:
    """The library's entry of a voice, if it holds it."""
    return next((row for row in voices if _voice_id(row) == voice_id), None)


def _library_voice(
    voices: Sequence[Mapping[str, Any]], played: _Played
) -> Mapping[str, Any] | None:
    """The library's voice for a played character, among those declared for the language.

    Of the character's gender first; then a native one, the vendor's own, any
    verified one; then of the practised region; then by name: a stable choice.
    """

    def order(ranked: tuple[int, Mapping[str, Any]]) -> tuple[int, int, int, str, str]:
        rank, row = ranked
        return (
            _gender_fit(row, played),
            rank,
            _region_fit(row, played),
            str(row.get("name") or ""),
            _voice_id(row) or "",
        )

    best = min(_ranked(voices, played.language), key=order, default=None)
    return None if best is None else best[1]


def _yields_on_gender(
    voices: Sequence[Mapping[str, Any]], mine: Mapping[str, Any] | None, played: _Played
) -> bool:
    """Whether a voice the vendor declares of the other gender gives way.

    It does when the library holds a voice the vendor declares of the played
    character's gender for the language.
    """
    if mine is None or _gender_fit(mine, played) != AGAINST:
        return False
    return any(_gender_fit(row, played) == FITS for _, row in _ranked(voices, played.language))


def _own_stays(voices: Sequence[Mapping[str, Any]], own: object, played: _Played) -> bool:
    """Whether the person's agent's voice is native and plays the character as it is.

    A native voice stays unless the vendor declares against it and the library
    holds better: the other gender, and a voice of the character's; another
    region, and a native voice of the practised one that fits the character no
    worse — the variant is what is practised, the gender who speaks.
    """
    mine = _row(voices, own)
    if mine is None or not _is_native(mine, played.language):
        return False
    if _yields_on_gender(voices, mine, played):
        return False
    if _region_fit(mine, played) != AGAINST:
        return True
    fit = _gender_fit(mine, played)
    return not any(
        _is_native(row, played.language)
        and _region_fit(row, played) == FITS
        and _gender_fit(row, played) <= fit
        for row in voices
    )


def _chosen(
    agent: Mapping[str, Any], voices: Sequence[Mapping[str, Any]], own: object, played: _Played
) -> tuple[object, bool]:
    """The voice a rehearsal speaks with, and whether the vendor declares it for the language."""
    preset = _preset_voice(agent, played.language)
    if preset is not None and not _yields_on_gender(voices, _row(voices, preset), played):
        return preset, True
    if preset is None and _own_stays(voices, own, played):
        return own, True
    found = _library_voice(voices, played)
    if found is None:
        return own, False
    return _voice_id(found), True


def voice_for_variant(
    agent: Mapping[str, Any],
    library: Sequence[Mapping[str, Any]],
    variant: str,
    gender: VoiceGender | None,
) -> LanguageVoice:
    """The voice a rehearsal in ``variant`` speaks with, playing a character of ``gender``.

    Args:
        agent: The person's agent, as the vendor serves it.
        library: The voices of the person's library, as the vendor serves them.
        variant: The practised regional variant.
        gender: The gender of the character the rehearsal plays, or None.

    Returns:
        The agent's own voice kept (``voice`` None) when the person set it for
        the language, or the vendor declares it native, and nothing the vendor
        declares speaks against it; else a voice of the library the vendor
        declares for the language, of the character's gender first; else the
        agent's own, not native.
    """
    language = language_of_variant(variant)
    if language is None:
        return LanguageVoice(voice=None, native=False)
    own = _object(_object(agent.get("conversation_config")).get("tts")).get("voice_id")
    voices = [row for row in library if _voice_id(row) is not None]
    chosen, native = _chosen(agent, voices, own, _Played(language, variant, gender))
    return LanguageVoice(voice=None if chosen == own else str(chosen), native=native)


__all__ = ["voice_for_variant"]
