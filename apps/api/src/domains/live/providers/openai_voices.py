"""The GPT-Live voices, as the vendor declares them: a language, a regional influence.

The vendor publishes no listing endpoint, so the table is VENDORED with its date
and source. Read on 2026-11-25 (the documentation's « Voice options » table) and
probed the same day on the real API: each of the 28 names starts a session on
the live model, an unknown one is refused (``forbidden``) before any start, and a
session started and closed with no input audio reports no usage. Read again on
2026-12-18, with GPT-Live-1.2: 38 rows, the 28 still there and ten added (Egyptian
Arabic, Indian English, the Spanish of Spain, a second Korean voice, Mandarin
Chinese, Turkish) — not probed, the activation probe judging a model and its voice.

« Regional influence describes a voice's speaking style » (the vendor's words):
a voice has a language of its own, and speaks another with that accent — the
defect heard on 2026-11-25 on another vendor whose voices are bound the same
way. So a session in a practised language speaks with a voice the vendor
declares for it (:func:`voice_for_variant`), the person's own wherever it is
one. The vendor has no voice of Québec nor of Italy: the first takes a voice of
its language, the second keeps the ordinary voice, said as not native.

The same table says each voice « feminine » or « masculine »: a session plays a
character, and speaks with a voice of its gender (heard the same day: a woman
of the quarter in a man's voice). The gender goes before the region.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from src.core.i18n_types import Language, iso_639_1_code
from src.core.language_learning import language_of_variant, region_of_variant
from src.core.training import VoiceGender
from src.domains.live.providers.protocol import LanguageVoice

OPENAI_LIVE_VOICES_PUBLISHED_AT: Final = "2026-12-18"
OPENAI_LIVE_VOICES_SOURCE: Final = (
    "https://developers.openai.com/api/docs/guides/live-conversations"
)


#: The vendor's two words for how a voice presents.
_FEMININE: Final = "feminine"
_MASCULINE: Final = "masculine"


@dataclass(frozen=True, slots=True)
class OpenAiVoice:
    """One voice of the vendor's table.

    Attributes:
        name: The API name.
        language: The ISO 639-1 code of the language the vendor declares.
        language_name: That language, as the vendor names it.
        region: The regional influence the vendor declares; empty when none.
        presentation: ``feminine`` or ``masculine``, the vendor's word.
    """

    name: str
    language: str
    language_name: str
    region: str
    presentation: str

    @property
    def gender(self) -> VoiceGender:
        """The gender the vendor's word says (« feminine » is ``female``)."""
        return "female" if self.presentation == _FEMININE else "male"

    @property
    def characteristic(self) -> str:
        """What the settings show beside the name (« Mexican Spanish, feminine »)."""
        return f"{f'{self.region} {self.language_name}'.strip()}, {self.presentation}"


def _voice(
    name: str, language: str, language_name: str, region: str, feminine: bool
) -> OpenAiVoice:
    return OpenAiVoice(name, language, language_name, region, _FEMININE if feminine else _MASCULINE)


#: The table, in the vendor's own order: the first voice of a language is its first row.
OPENAI_VOICE_TABLE: Final[tuple[OpenAiVoice, ...]] = (
    _voice("yomna", "ar", "Arabic", "Egyptian", True),
    _voice("nader", "ar", "Arabic", "Egyptian", False),
    _voice("pearl", "en", "English", "Australian", True),
    _voice("quartz", "en", "English", "Australian", True),
    _voice("ripple", "en", "English", "Australian", False),
    _voice("halo", "en", "English", "British", True),
    _voice("vesper", "en", "English", "British", False),
    _voice("aabha", "en", "English", "Indian", True),
    _voice("willow", "en", "English", "Irish", True),
    _voice("stone", "en", "English", "Irish", False),
    _voice("gleam", "en", "English", "North American", True),
    _voice("meridian", "en", "English", "North American", False),
    _voice("bossa", "pt", "Portuguese", "Brazilian", True),
    _voice("tempo", "pt", "Portuguese", "Brazilian", False),
    _voice("beacon", "en", "English", "Filipino", False),
    _voice("delta", "en", "English", "Southern U.S.", True),
    _voice("cinder", "en", "English", "Southern U.S.", False),
    _voice("calandria", "es", "Spanish", "Argentine", True),
    _voice("compas", "es", "Spanish", "Argentine", False),
    _voice("hornero", "es", "Spanish", "Argentine", False),
    _voice("luciernaga", "es", "Spanish", "Mexican", True),
    _voice("destello", "es", "Spanish", "Mexican", False),
    _voice("senda", "es", "Spanish", "Spain", True),
    _voice("lino", "es", "Spanish", "Spain", False),
    _voice("nuri", "de", "German", "", True),
    _voice("juni", "de", "German", "", True),
    _voice("flitz", "de", "German", "", False),
    _voice("brise", "fr", "French", "", True),
    _voice("sillage", "fr", "French", "", False),
    _voice("nira", "hi", "Hindi", "", True),
    _voice("harema", "ja", "Japanese", "", True),
    _voice("shida", "ja", "Japanese", "", False),
    _voice("noeul", "ko", "Korean", "", True),
    _voice("sandeul", "ko", "Korean", "", False),
    _voice("bailin", "zh", "Mandarin Chinese", "", True),
    _voice("tanyang", "zh", "Mandarin Chinese", "", False),
    _voice("yaz", "tr", "Turkish", "", True),
    _voice("orkun", "tr", "Turkish", "", False),
)
#: The regional influences that speak a practised region, in the vendor's
#: words, for each language LIA practises. A region absent here asks for its
#: language alone: the vendor declares no region for it (French, German, Mandarin
#: Chinese), or none that is its own (Québec).
_REGIONAL_INFLUENCES: Final[dict[Language, dict[str, tuple[str, ...]]]] = {
    "fr": {},
    "en": {"GB": ("British",), "US": ("North American", "Southern U.S.")},
    "es": {"MX": ("Mexican",), "ES": ("Spain",)},
    "de": {},
    "it": {},
    "zh-CN": {},
}


def _of_gender(
    voices: tuple[OpenAiVoice, ...], gender: VoiceGender | None
) -> tuple[OpenAiVoice, ...]:
    """The voices of a gender; every one when no gender is asked."""
    return tuple(voice for voice in voices if gender is None or voice.gender == gender)


def _voices_of(variant: str, gender: VoiceGender | None) -> tuple[OpenAiVoice, ...]:
    """The voices the vendor declares for a played character, the closest first.

    Those of the practised region and of the character's gender; else those of
    its gender in the language; else the region's; else the language's.
    """
    language = language_of_variant(variant)
    if language is None:
        return ()
    code = iso_639_1_code(language)
    spoken = tuple(voice for voice in OPENAI_VOICE_TABLE if voice.language == code)
    influences = _REGIONAL_INFLUENCES[language].get(region_of_variant(variant), ())
    regional = tuple(voice for voice in spoken if voice.region in influences)
    return _of_gender(regional, gender) or _of_gender(spoken, gender) or regional or spoken


def voice_for_variant(ordinary: str, variant: str, gender: VoiceGender | None) -> LanguageVoice:
    """The voice a session in ``variant`` speaks with, given the session's ordinary voice.

    Args:
        ordinary: The voice the person chose for their sessions.
        variant: The practised regional variant.
        gender: The gender of the character the session plays, or None.

    Returns:
        The ordinary voice kept when the vendor declares it for the variant and
        the character's gender; else the vendor's first voice of both; else the
        ordinary voice, not native — the vendor has none of that language.
    """
    declared = _voices_of(variant, gender)
    if not declared:
        return LanguageVoice(voice=None, native=False)
    if any(voice.name == ordinary for voice in declared):
        return LanguageVoice(voice=None, native=True)
    return LanguageVoice(voice=declared[0].name, native=True)


__all__ = [
    "OPENAI_LIVE_VOICES_PUBLISHED_AT",
    "OPENAI_LIVE_VOICES_SOURCE",
    "OPENAI_VOICE_TABLE",
    "OpenAiVoice",
    "voice_for_variant",
]
