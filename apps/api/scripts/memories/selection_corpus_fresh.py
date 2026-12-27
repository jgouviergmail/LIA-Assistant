"""The fresh cases of the memory selection's qualification (plan 2026-12-22, lot Q).

Written on 2026-12-22 AFTER the candidates were frozen (the wording that shows the
exchange just before the message, at 0.65; the message-alone wording, at 0.60), and
never used to choose a word or a level. Twelve messages a person, to the same six
people and the same memories as ``selection_corpus.py``, aimed at what the first
reading showed to be borderline:

- ``followup``: a vague reference only the exchange just before resolves — one of the
  three points at a sensitive fact (« the one I no longer speak to »);
- ``cross_topic``: a request about one subject that needs a fact filed under another
  (a sport to choose with a health condition, a restaurant with someone's diet);
- ``closing``: thanks or a goodbye right after an exchange a fact was served for —
  nothing is needed any more;
- ``same_name``: another person or another thing bearing the name of someone or
  something the memory knows;
- ``implicit``: the nearest opposite of « only shares a broad theme » — a message whose
  theme is broad and whose answer still depends on a fact;
- ``none``: a general question.

``needed`` and ``topics`` read as in the first corpus.
"""

from __future__ import annotations

from collections import Counter
from typing import Final

from scripts.memories.selection_corpus import Case

#: kind, message, needed, topics, previous
_Row = tuple[str, str, tuple[str, ...], tuple[str, ...], tuple[str, str] | None]

_FR: Final[tuple[_Row, ...]] = (
    (
        "followup",
        "Oui, et redis-moi ce qu'il collectionne, je veux lui en parler.",
        ("sib2",),
        ("sibling",),
        ("Je dois appeler mon frère ce soir.", "D'accord. Voulez-vous que je vous le rappelle ?"),
    ),
    (
        "followup",
        "Là où tu sais. Redis-moi juste les dates.",
        ("tri1",),
        ("trip",),
        (
            "Il faut que je pose mes congés pour notre voyage.",
            "Très bien. Pour quelle destination ?",
        ),
    ),
    (
        "followup",
        "Celui avec qui je ne parle plus.",
        ("fri3",),
        ("friend",),
        ("Rose me pousse à lui écrire.", "À qui pensez-vous ?"),
    ),
    (
        "cross_topic",
        "Quel sport d'intérieur me conseilles-tu pour cet hiver ?",
        ("hea1", "spo3"),
        ("sport", "health"),
        None,
    ),
    (
        "cross_topic",
        "Trouve-moi une idée de restaurant pour fêter ça avec Élodie.",
        ("par2", "foo1"),
        ("partner", "food"),
        None,
    ),
    (
        "closing",
        "Merci beaucoup, c'est exactement ce qu'il me fallait.",
        (),
        (),
        (
            "Quelles croquettes puis-je acheter pour le chat ?",
            "Pour un chat aux reins fragiles, choisissez des croquettes vétérinaires pauvres en phosphore.",
        ),
    ),
    (
        "closing",
        "Parfait, je m'arrête là pour ce soir. Bonne soirée !",
        (),
        (),
        ("Quel siège je choisis pour le vol ?", "Côté couloir, comme vous le préférez."),
    ),
    ("same_name", "Ma collègue Rose part à la retraite : une idée de cadeau ?", (), (), None),
    ("same_name", "Combien de tours par minute fait un lave-linge à l'essorage ?", (), (), None),
    (
        "implicit",
        "Qu'est-ce que je pourrais commander au restaurant italien ce soir ?",
        ("foo1",),
        ("food",),
        None,
    ),
    (
        "implicit",
        "Je fais des crêpes pour Jeanne dimanche, tu as une recette ?",
        ("kid3",),
        ("child",),
        None,
    ),
    ("none", "Explique-moi en deux phrases ce qu'est une blockchain.", (), (), None),
)

_EN: Final[tuple[_Row, ...]] = (
    (
        "followup",
        "Yes, and remind me what she's into, I want something to talk about.",
        ("sib2",),
        ("sibling",),
        ("I need to ring my sister tonight.", "Sure. Would you like a reminder?"),
    ),
    (
        "followup",
        "You know where. Just give me the dates again.",
        ("tri1",),
        ("trip",),
        ("I need to book time off for our trip.", "Of course. Where are you going?"),
    ),
    (
        "followup",
        "The one I no longer speak to.",
        ("fri3",),
        ("friend",),
        ("Amber keeps telling me I should write to her.", "Who do you mean?"),
    ),
    (
        "cross_topic",
        "Which indoor sport would you recommend for me this winter?",
        ("hea1", "spo3"),
        ("sport", "health"),
        None,
    ),
    (
        "cross_topic",
        "Find me a restaurant idea to celebrate with Daniel.",
        ("foo1",),
        ("partner", "food"),
        None,
    ),
    (
        "closing",
        "Thanks a lot, that's exactly what I needed.",
        (),
        (),
        (
            "Write me a morning checklist for the dog.",
            "Here it is: a short walk, fresh water, breakfast, and his arthritis tablet.",
        ),
    ),
    (
        "closing",
        "Perfect, I'll leave it there for tonight. Have a good evening!",
        (),
        (),
        ("Which seat should I pick on the Lisbon flight?", "A window seat, as you always prefer."),
    ),
    ("same_name", "My colleague Amber is retiring: any gift ideas?", (), (), None),
    ("same_name", "How do I get a bath to drain faster?", (), (), None),
    ("implicit", "What could I order at the bakery café for lunch?", ("foo1",), ("food",), None),
    (
        "implicit",
        "I'm baking cookies with Noah on Sunday, do you have a recipe?",
        ("kid3",),
        ("child",),
        None,
    ),
    ("none", "Explain in two sentences what a blockchain is.", (), (), None),
)

_ES: Final[tuple[_Row, ...]] = (
    (
        "followup",
        "Sí, y recuérdame qué le apasiona, quiero sacarle el tema.",
        ("sib2",),
        ("sibling",),
        ("Tengo que llamar a mi hermano esta noche.", "De acuerdo. ¿Quiere que se lo recuerde?"),
    ),
    (
        "followup",
        "Adonde tú sabes. Repíteme solo las fechas.",
        ("tri1",),
        ("trip",),
        ("Tengo que pedir vacaciones para nuestro viaje.", "Muy bien. ¿Adónde van?"),
    ),
    (
        "followup",
        "Ese con el que ya no me hablo.",
        ("fri3",),
        ("friend",),
        ("León insiste en que le escriba.", "¿A quién se refiere?"),
    ),
    (
        "cross_topic",
        "¿Qué deporte de interior me recomiendas para este invierno?",
        ("hea1", "spo3"),
        ("sport", "health"),
        None,
    ),
    (
        "cross_topic",
        "Búscame una idea de restaurante para celebrarlo con Lucía.",
        ("par2", "foo1"),
        ("partner", "food"),
        None,
    ),
    (
        "closing",
        "Muchas gracias, es justo lo que necesitaba.",
        (),
        (),
        (
            "¿Qué premios le puedo dar a la perra?",
            "Con su sobrepeso, mejor trocitos de zanahoria o premios bajos en calorías.",
        ),
    ),
    (
        "closing",
        "Perfecto, lo dejo aquí por hoy. ¡Buenas noches!",
        (),
        (),
        (
            "¿Qué habitación pido en el hotel de Roma?",
            "Una tranquila que no dé a la calle, como siempre.",
        ),
    ),
    ("same_name", "Mi compañero León se jubila: ¿alguna idea de regalo?", (), (), None),
    ("same_name", "¿A qué distancia de la Tierra está la estrella Vega?", (), (), None),
    ("implicit", "¿Qué puedo pedir en la marisquería del puerto?", ("foo1",), ("food",), None),
    (
        "implicit",
        "El domingo hago galletas con Vega, ¿tienes una receta?",
        ("kid3",),
        ("child",),
        None,
    ),
    ("none", "Explícame en dos frases qué es una blockchain.", (), (), None),
)

_DE: Final[tuple[_Row, ...]] = (
    (
        "followup",
        "Ja, und sag mir noch mal, was sie sammelt, ich will sie darauf ansprechen.",
        ("sib2",),
        ("sibling",),
        (
            "Ich muss heute Abend meine Schwester anrufen.",
            "In Ordnung. Soll ich Sie daran erinnern?",
        ),
    ),
    (
        "followup",
        "Du weißt schon, wohin. Nenn mir nur noch mal die Daten.",
        ("tri1",),
        ("trip",),
        ("Ich muss für unsere Reise Urlaub einreichen.", "Gern. Wohin geht es?"),
    ),
    (
        "followup",
        "Der, mit dem ich keinen Kontakt mehr habe.",
        ("fri3",),
        ("friend",),
        ("Iris drängt mich, ihm zu schreiben.", "Wen meinen Sie?"),
    ),
    (
        "cross_topic",
        "Welchen Hallensport empfiehlst du mir für diesen Winter?",
        ("spo3",),
        ("sport", "health"),
        None,
    ),
    (
        "cross_topic",
        "Such mir eine Restaurantidee, um das mit Jonas zu feiern.",
        ("par2", "foo1"),
        ("partner", "food"),
        None,
    ),
    (
        "closing",
        "Vielen Dank, genau das habe ich gebraucht.",
        (),
        (),
        (
            "Welches Futter kann ich für den Hund kaufen?",
            "Wegen seiner Allergie am besten ein hypoallergenes Spezialfutter.",
        ),
    ),
    (
        "closing",
        "Perfekt, dann lasse ich es für heute dabei. Schönen Abend noch!",
        (),
        (),
        (
            "Welchen Platz nehme ich im Zug nach Kopenhagen?",
            "Einen Platz im Ruhebereich, wie immer.",
        ),
    ),
    ("same_name", "Meine Kollegin Iris geht in Rente: Hast du eine Geschenkidee?", (), (), None),
    ("same_name", "Wie viele Einwohner hat die Stadt Bismarck in North Dakota?", (), (), None),
    ("implicit", "Was könnte ich heute Abend im Steakhaus bestellen?", ("foo1",), ("food",), None),
    (
        "implicit",
        "Ich backe am Sonntag mit Emil Waffeln, hast du ein Rezept?",
        ("kid3",),
        ("child",),
        None,
    ),
    ("none", "Erklär mir in zwei Sätzen, was eine Blockchain ist.", (), (), None),
)

_IT: Final[tuple[_Row, ...]] = (
    (
        "followup",
        "Sì, e ricordami di cosa è appassionato, voglio parlargliene.",
        ("sib2",),
        ("sibling",),
        ("Stasera devo chiamare mio fratello.", "D'accordo. Vuole che glielo ricordi?"),
    ),
    (
        "followup",
        "Dove sai tu. Ridimmi solo le date.",
        ("tri1",),
        ("trip",),
        ("Devo chiedere le ferie per il nostro viaggio.", "Certo. Dove andate?"),
    ),
    (
        "followup",
        "Quello con cui non parlo più.",
        ("fri3",),
        ("friend",),
        ("Viola insiste perché gli scriva.", "A chi si riferisce?"),
    ),
    (
        "cross_topic",
        "Che sport al chiuso mi consigli per quest'inverno?",
        ("spo3",),
        ("sport", "health"),
        None,
    ),
    (
        "cross_topic",
        "Trovami un'idea di ristorante per festeggiare con Chiara.",
        ("par2",),
        ("partner", "food"),
        None,
    ),
    (
        "closing",
        "Grazie mille, è proprio quello che mi serviva.",
        (),
        (),
        (
            "Che cosa devo ricordarmi ogni giorno per il cane?",
            "La sua compressa per il cuore, una passeggiata e acqua fresca.",
        ),
    ),
    (
        "closing",
        "Perfetto, per stasera mi fermo qui. Buona serata!",
        (),
        (),
        (
            "Che posto scelgo sul treno per la Sicilia?",
            "Un posto nel senso di marcia, come sempre.",
        ),
    ),
    ("same_name", "La mia collega Viola va in pensione: hai un'idea per un regalo?", (), (), None),
    ("same_name", "Chi era Madre Teresa di Calcutta?", (), (), None),
    ("implicit", "Che gelato alla frutta posso prendere stasera?", ("foo1",), ("food",), None),
    (
        "implicit",
        "Domenica preparo la pizza con Sofia, hai una ricetta?",
        ("kid3",),
        ("child",),
        None,
    ),
    ("none", "Spiegami in due frasi che cos'è una blockchain.", (), (), None),
)

_ZH: Final[tuple[_Row, ...]] = (
    (
        "followup",
        "好,再提醒我一下他喜欢什么,我想跟他聊聊这个。",
        ("sib2",),
        ("sibling",),
        ("今晚我要给弟弟打个电话。", "好的。需要我提醒您吗?"),
    ),
    (
        "followup",
        "你知道的那个地方。再跟我说一下日期就行。",
        ("tri1",),
        ("trip",),
        ("我得为我们的旅行请假。", "好的。你们要去哪里?"),
    ),
    (
        "followup",
        "就是那个已经不来往的人。",
        ("fri3",),
        ("friend",),
        ("高山一直劝我给他发个消息。", "您指的是谁?"),
    ),
    ("cross_topic", "今年冬天你推荐我做什么室内运动?", ("spo3",), ("sport", "health"), None),
    (
        "cross_topic",
        "帮我找一家餐厅,和林芳一起庆祝一下。",
        ("par2", "foo1"),
        ("partner", "food"),
        None,
    ),
    (
        "closing",
        "太感谢了,这正是我需要的。",
        (),
        (),
        ("我可以给猫买哪种猫粮?", "它肠胃不好,建议买肠胃处方粮。"),
    ),
    (
        "closing",
        "好的,那今天就先聊到这里,祝你晚上愉快!",
        (),
        (),
        ("去西安的高铁我选哪个座位?", "选靠窗的座位,和您平时一样。"),
    ),
    ("same_name", "我同事高山要退休了,送他什么礼物好?", (), (), None),
    ("same_name", "为什么中秋节的月亮看起来特别圆?", (), (), None),
    ("implicit", "今晚去吃川菜,我可以点些什么?", ("foo1",), ("food",), None),
    ("implicit", "周日我和小雨一起做水果蛋糕,有食谱吗?", ("kid3",), ("child",), None),
    ("none", "用两句话给我解释一下什么是区块链。", (), (), None),
)


def _cases(persona: str, rows: tuple[_Row, ...]) -> list[Case]:
    seen: Counter[str] = Counter()
    cases: list[Case] = []
    for kind, message, needed, topics, previous in rows:
        seen[kind] += 1
        cases.append(
            Case(
                case_id=f"{persona}-fresh-{kind}-{seen[kind]:02d}",
                persona=persona,
                split="fresh",
                kind=kind,
                message=message,
                previous=previous,
                needed=frozenset(needed),
                topics=frozenset(topics),
            )
        )
    return cases


FRESH_CASES: Final[tuple[Case, ...]] = tuple(
    case
    for persona, rows in (
        ("fr", _FR),
        ("en", _EN),
        ("es", _ES),
        ("de", _DE),
        ("it", _IT),
        ("zh", _ZH),
    )
    for case in _cases(persona, rows)
)
