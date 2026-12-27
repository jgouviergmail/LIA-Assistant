"""Which of the six languages a short sentence is written in, for a measuring bench.

The extraction writes a memory in the language of the person's message, whatever the
language of the memories it was shown. A bench tells a slip without asking a model: a
first-person sentence is full of the small words of its language. It says nothing when
two languages are as likely, and it decides nothing at runtime.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Final

from src.core.constants import CJK_SCRIPT_RANGES

_CJK: Final = re.compile(f"[{CJK_SCRIPT_RANGES}]")
_WORD: Final = re.compile(r"[^\W\d_]+")

#: The small words of each language: those a memory in the first person is made of, and
#: those of a standing instruction. The Spanish « son » is left out: it is the French
#: possessive far more often than « they are ».
_SMALL_WORDS: Final[Mapping[str, frozenset[str]]] = {
    language: frozenset(words.split())
    for language, words in {
        "fr": "je j ai mon ma mes nous on notre nos le la les l des du de d et est sont suis "
        "chez pour au aux un une sur avec jusqu qui que dans en ne pas ce cette se à a son sa "
        "ses il elle me moi par depuis tu te toi ton ta tes",
        "en": "i my we our the and is are am for with at in on to of until a an have has it "
        "this that from by was as he she his her me every before after not you your when",
        "de": "ich mein meine meinen meinem meiner wir unser unsere unseren der die das den "
        "dem dass und ist bin sind für mit bei beim im in am an zu zur bis ein eine einen "
        "kein sein seine auf von habe hat er sie mir mich seit vor nach du dein deine deinen "
        "keine nicht mehr",
        "es": "yo mi mis nosotros nuestro nuestra el la los las y es estoy está para por "
        "con en de del hasta un una al se que no ya este esta a soy somos estamos tengo he me "
        "su sus desde te tu tus ahora",
        "it": "io mio mia miei mie noi nostro nostra il lo la gli le i e è sono sto per con a "
        "di del della da in nel fino un una al ho mi si non che l suo sua dal alla entro "
        "abbiamo siamo vorrei tu ti tuo tua d me ora poi lei",
    }.items()
}
#: The letters only one of the five uses, each worth one small word.
_LETTERS: Final[Mapping[str, frozenset[str]]] = {
    "fr": frozenset("çêâîôûëïœ"),
    "de": frozenset("äöüß"),
    "es": frozenset("ñ¿¡"),
    "it": frozenset("ìò"),
}


def language_of(text: str) -> str | None:
    """Tell the language of a short sentence.

    Args:
        text: The sentence.

    Returns:
        ``fr``, ``en``, ``de``, ``es``, ``it`` or ``zh``; None when nothing tells, or when
        two languages are as likely.
    """
    folded = text.casefold()
    words = _WORD.findall(_CJK.sub(" ", folded))
    if len(_CJK.findall(folded)) > len(words):
        return "zh"
    letters = set(folded)
    marks = {
        language: sum(word in small for word in words)
        + len(letters & _LETTERS.get(language, frozenset()))
        for language, small in _SMALL_WORDS.items()
    }
    best = max(marks.values())
    likely = [language for language, count in marks.items() if count == best]
    return likely[0] if best and len(likely) == 1 else None
