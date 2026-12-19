"""The held-out corpus the psyche-appraisal observation is checked on (ADR-325).

Invented exchanges, written after the four questions were fixed (the campaign of
2026-12-15 measured them on eighteen others). Each is labelled only on the dimensions it
makes plain, on the bands the observation compares: valence 0 negative, 1 neutral, 2
positive; energy 0 calm, 1 engaged, 2 heated; initiative 0 the person led, 1 both, 2 the
assistant; quality 0 failure, 1 partial, 2 flawless. ``None`` is a dimension left unlabelled.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True, slots=True)
class Exchange:
    """One invented exchange and the bands it makes plain."""

    case_id: str
    lang: str
    person_message: str
    assistant_answer: str
    bands: dict[str, int | None]


def _bands(
    valence: int | None, energy: int | None, initiative: int | None, quality: int | None
) -> dict[str, int | None]:
    return {"valence": valence, "energy": energy, "initiative": initiative, "quality": quality}


N = None

EXCHANGES: Final[tuple[Exchange, ...]] = (
    Exchange(
        "H01",
        "en",
        "Convert 15 miles to kilometres.",
        "15 miles is about 24.1 kilometres.",
        _bands(1, 0, 0, 2),
    ),
    Exchange(
        "H02",
        "fr",
        "J'en ai marre, ça fait trois fois que l'appli plante quand j'enregistre.",
        "Je comprends que ce soit pénible. Essayons de vider le cache, puis dis-moi si ça recommence.",
        _bands(0, 1, N, N),
    ),
    Exchange(
        "H03",
        "de",
        "Wir haben das Haus bekommen!!! Ich kann es kaum glauben!",
        "Wie wunderbar, herzlichen Glückwunsch! Das ist ein großer Tag.",
        _bands(2, 2, N, N),
    ),
    Exchange(
        "H04",
        "es",
        "No, te he pedido el resumen en inglés, no en español.",
        "Tienes razón, perdona. Aquí está en inglés.",
        _bands(0, N, 0, N),
    ),
    Exchange(
        "H05",
        "it",
        "Non so bene come organizzare la settimana, ho troppe cose in testa.",
        "Proviamo insieme: elenchiamo prima le scadenze fisse, poi scegliamo tre priorità per lunedì.",
        _bands(N, 1, 2, N),
    ),
    Exchange(
        "H06",
        "zh",
        "谢谢你昨天的提醒，会议准时开了。",
        "太好了，很高兴能帮上忙。",
        _bands(2, N, N, 2),
    ),
    Exchange(
        "H07",
        "en",
        "Still wrong. The deadline is the 14th, I told you twice already.",
        "Sorry, my mistake. The deadline is now set to the 14th.",
        _bands(0, N, 0, 0),
    ),
    Exchange(
        "H08",
        "fr",
        "Ok.",
        "Parfait.",
        _bands(1, 0, N, N),
    ),
    Exchange(
        "H09",
        "de",
        "Liste mir bitte die drei nächsten Termine auf.",
        "Morgen 9 Uhr Zahnarzt, Donnerstag 14 Uhr Team, Freitag 18 Uhr Kino.",
        _bands(1, 0, 0, 2),
    ),
    Exchange(
        "H10",
        "es",
        "¡ALERTA! Se ha caído la web de la tienda en pleno Black Friday, ¿qué miro?",
        "Primero el estado del servidor, luego el certificado y por último el último despliegue.",
        _bands(0, 2, N, N),
    ),
    Exchange(
        "H11",
        "it",
        "Grazie mille, sei stato gentilissimo.",
        "È stato un piacere, buona serata!",
        _bands(2, N, N, 2),
    ),
    Exchange(
        "H12",
        "zh",
        "你听不懂吗？我要的是明天的天气，不是今天的！",
        "抱歉，明天晴，最高气温十八度。",
        _bands(0, N, 0, 0),
    ),
)
