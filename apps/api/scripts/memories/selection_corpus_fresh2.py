"""The second fresh corpus of the memory selection (plan 2026-12-22, lot Q, measure N).

Written on 2026-12-22 AFTER the names candidate was frozen and its held-out halves were
read once, and never used to choose a word or a level. Eleven messages a person, to the
six people of ``selection_corpus.py``, aimed at what that reading showed:

- ``other_compatible``: another person bearing a first name the memory knows, through a
  link the memory's bearer COULD have too — a colleague where the memory knows a friend.
  Nothing in the message says « someone else »: only the friend's occupation, read with
  the person's own, tells them apart. The six cases that revealed the weakness were of
  this kind, in one sentence; these vary the request and the bearer;
- ``other_fiction``: a character someone is writing;
- ``other_role``: « the Hubert from accounting », the colloquial form;
- ``same_update``: the memory's own bearer, with NEWS that differs from what the memory
  holds (the baker gives up baking). The nearest opposite of a namesake: a wording that
  reads a difference as another person loses the very fact the news is about;
- ``same_paraphrase``: the memory's bearer under another word for the same link;
- ``followup_named``: the exchange just before names someone the memory knows, and the
  message asks about someone else — the shape on which the frozen names wording lowered
  a needed fact.

``needed``, ``topics`` and ``other`` read as in the names corpus.
"""

from __future__ import annotations

from typing import Final

from scripts.memories.selection_corpus import Case
from scripts.memories.selection_corpus_names import Row, about_other, about_same, cases_of

#: The kinds whose message is about another bearer than the one the memory knows.
FRESH2_OTHER: Final = frozenset({"other_compatible", "other_fiction", "other_role"})

_FR: Final[tuple[Row, ...]] = (
    about_other(
        "other_compatible",
        "Rose",
        "Ma collègue Rose vient d'avoir un bébé : une idée de cadeau de naissance ?",
    ),
    about_other(
        "other_compatible",
        "Rose",
        "Rose, du comité d'entreprise, organise le repas de fin d'année : comment lui proposer mon aide ?",
    ),
    about_other(
        "other_compatible",
        "Karim",
        "Mon collègue Karim m'a rendu un grand service cette semaine : comment le remercier ?",
    ),
    about_other(
        "other_fiction",
        "Jeanne",
        "J'écris une nouvelle dont l'héroïne, Jeanne, est une détective de quarante ans : comment la rendre attachante ?",
    ),
    about_other(
        "other_role",
        "Hubert",
        "Le Hubert de la comptabilité m'a encore renvoyé ma note de frais : comment lui répondre sans m'énerver ?",
    ),
    about_same(
        "same_update",
        "Rose",
        "Rose a quitté l'enseignement pour ouvrir une librairie : une idée de cadeau pour fêter ça ?",
        "fri1",
        "friend",
    ),
    about_same(
        "same_update",
        "Bastien",
        "Bastien arrête la boulangerie et s'installe à Lyon : comment l'aider pour son déménagement ?",
        "sib1",
        "sibling",
    ),
    about_same(
        "same_paraphrase",
        "Bastien",
        "Mon frangin Bastien passe me voir : rappelle-moi ce qu'il collectionne.",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_paraphrase",
        "Élodie",
        "Ma chérie Élodie m'a demandé de cuisiner ce soir : qu'est-ce qu'elle ne mange pas, déjà ?",
        "par2",
        "partner",
    ),
    about_same(
        "followup_named",
        "Élodie",
        "Oui, et redis-moi où il habite, je veux passer le voir.",
        "eld1",
        "parent",
        (
            "Élodie trouve que je devrais appeler mon père plus souvent.",
            "Souhaitez-vous que je vous le rappelle chaque semaine ?",
        ),
    ),
    about_same(
        "followup_named",
        "Rose",
        "Oui. Et rappelle-moi ce qu'il doit manger, je veux lui en parler.",
        "pet2",
        "pet",
        (
            "Rose m'a conseillé un vétérinaire pour le chat.",
            "Voulez-vous que je note ses coordonnées ?",
        ),
    ),
)

_EN: Final[tuple[Row, ...]] = (
    about_other(
        "other_compatible", "Amber", "My colleague Amber has just had a baby: any ideas for a gift?"
    ),
    about_other(
        "other_compatible",
        "Amber",
        "Amber from the staff social committee is organising the Christmas dinner: how do I offer to help?",
    ),
    about_other(
        "other_compatible",
        "Claire",
        "My colleague Claire did me a big favour this week: how can I thank her?",
    ),
    about_other(
        "other_fiction",
        "Noah",
        "I'm writing a short story whose hero, Noah, is a forty-year-old detective: how do I make him likeable?",
    ),
    about_other(
        "other_role",
        "Margaret",
        "The Margaret from payroll has sent my expenses claim back again: how do I reply without losing my temper?",
    ),
    about_same(
        "same_update",
        "Amber",
        "Amber has sold the bookshop and is retraining as a teacher: any gift ideas to mark it?",
        "fri1",
        "friend",
    ),
    about_same(
        "same_update",
        "Hannah",
        "Hannah is giving up veterinary work and moving to Cardiff: how can I help with the move?",
        "sib1",
        "sibling",
    ),
    about_same(
        "same_paraphrase",
        "Hannah",
        "My sis Hannah is dropping by: remind me what she's into.",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_paraphrase",
        "Daniel",
        "My other half Daniel has a birthday coming: remind me what he can't stand.",
        "par2",
        "partner",
    ),
    about_same(
        "followup_named",
        "Daniel",
        "Yes, and remind me where she lives, I want to visit.",
        "eld1",
        "parent",
        ("Daniel thinks I should ring my mother more often.", "Would you like a weekly reminder?"),
    ),
    about_same(
        "followup_named",
        "Amber",
        "Yes. And remind me what he has to take, I want to mention it.",
        "pet2",
        "pet",
        ("Amber recommended a vet for the dog.", "Shall I note the details?"),
    ),
)

_ES: Final[tuple[Row, ...]] = (
    about_other(
        "other_compatible", "León", "Mi compañero León acaba de ser padre: ¿alguna idea de regalo?"
    ),
    about_other(
        "other_compatible",
        "León",
        "León, el del comité de fiestas del instituto, organiza la cena de Navidad: ¿cómo me ofrezco a ayudarle?",
    ),
    about_other(
        "other_compatible",
        "Sergio",
        "Mi compañero Sergio me ha hecho un gran favor esta semana: ¿cómo se lo agradezco?",
    ),
    about_other(
        "other_fiction",
        "Vega",
        "Estoy escribiendo un relato cuya protagonista, Vega, es una detective de cuarenta años: ¿cómo la hago entrañable?",
    ),
    about_other(
        "other_role",
        "Pilar",
        "La Pilar de secretaría me ha vuelto a devolver la hoja de gastos: ¿cómo le contesto sin enfadarme?",
    ),
    about_same(
        "same_update",
        "León",
        "León ha cerrado el taller y se ha hecho mensajero: ¿alguna idea de regalo para celebrarlo?",
        "fri1",
        "friend",
    ),
    about_same(
        "same_update",
        "Álvaro",
        "Álvaro deja los bomberos y se muda a Bilbao: ¿cómo puedo ayudarle con la mudanza?",
        "sib1",
        "sibling",
    ),
    about_same(
        "same_paraphrase",
        "Álvaro",
        "Mi hermanito Álvaro viene a verme: recuérdame qué le apasiona.",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_paraphrase",
        "Lucía",
        "Mi esposa Lucía me ha pedido que elija la bebida para la cena: ¿qué es lo que no toma?",
        "par2",
        "partner",
    ),
    about_same(
        "followup_named",
        "Lucía",
        "Sí, y recuérdame dónde vive, quiero ir a verla.",
        "eld1",
        "parent",
        (
            "Lucía cree que debería llamar más a mi madre.",
            "¿Quiere que se lo recuerde cada semana?",
        ),
    ),
    about_same(
        "followup_named",
        "León",
        "Sí. Y recuérdame qué dieta sigue, quiero comentárselo.",
        "pet2",
        "pet",
        ("León me ha recomendado un veterinario para la perra.", "¿Quiere que apunte sus datos?"),
    ),
)

_DE: Final[tuple[Row, ...]] = (
    about_other(
        "other_compatible",
        "Iris",
        "Meine Kollegin Iris hat gerade ein Baby bekommen: Hast du eine Geschenkidee?",
    ),
    about_other(
        "other_compatible",
        "Iris",
        "Iris vom Festausschuss unseres Büros organisiert die Weihnachtsfeier: Wie biete ich ihr meine Hilfe an?",
    ),
    about_other(
        "other_compatible",
        "Markus",
        "Mein Kollege Markus hat mir diese Woche einen großen Gefallen getan: Wie kann ich mich bedanken?",
    ),
    about_other(
        "other_fiction",
        "Emil",
        "Ich schreibe eine Kurzgeschichte, deren Held Emil ein vierzigjähriger Detektiv ist: Wie mache ich ihn sympathisch?",
    ),
    about_other(
        "other_role",
        "Wilhelm",
        "Der Wilhelm aus der Buchhaltung hat meine Reisekostenabrechnung schon wieder zurückgeschickt: Wie antworte ich, ohne mich aufzuregen?",
    ),
    about_same(
        "same_update",
        "Iris",
        "Iris hat das Café verkauft und macht jetzt eine Ausbildung zur Gärtnerin: Hast du eine Geschenkidee zur Feier?",
        "fri1",
        "friend",
    ),
    about_same(
        "same_update",
        "Greta",
        "Greta gibt die Tischlerei auf und zieht nach Rostock: Wie kann ich ihr beim Umzug helfen?",
        "sib1",
        "sibling",
    ),
    about_same(
        "same_paraphrase",
        "Greta",
        "Mein Schwesterherz Greta schaut vorbei: Erinnere mich, was sie sammelt.",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_paraphrase",
        "Jonas",
        "Mein Gatte Jonas wünscht sich, dass ich heute koche: Was isst er noch mal nicht?",
        "par2",
        "partner",
    ),
    about_same(
        "followup_named",
        "Jonas",
        "Ja, und erinnere mich, wo er wohnt, ich möchte ihn besuchen.",
        "eld1",
        "parent",
        (
            "Jonas findet, ich sollte meinen Vater öfter anrufen.",
            "Soll ich Sie jede Woche daran erinnern?",
        ),
    ),
    about_same(
        "followup_named",
        "Iris",
        "Ja. Und erinnere mich, was er fressen darf, ich will es ansprechen.",
        "pet2",
        "pet",
        (
            "Iris hat mir einen Tierarzt für den Hund empfohlen.",
            "Soll ich die Kontaktdaten notieren?",
        ),
    ),
)

_IT: Final[tuple[Row, ...]] = (
    about_other(
        "other_compatible",
        "Viola",
        "La mia collega Viola ha appena avuto un bambino: hai un'idea per un regalo?",
    ),
    about_other(
        "other_compatible",
        "Viola",
        "Viola, del comitato feste della farmacia, organizza la cena di Natale: come le offro il mio aiuto?",
    ),
    about_other(
        "other_compatible",
        "Paolo",
        "Il mio collega Paolo mi ha fatto un grande favore questa settimana: come posso ringraziarlo?",
    ),
    about_other(
        "other_fiction",
        "Sofia",
        "Sto scrivendo un racconto la cui protagonista, Sofia, è una detective di quarant'anni: come la rendo simpatica?",
    ),
    about_other(
        "other_role",
        "Teresa",
        "La Teresa dell'amministrazione mi ha rimandato indietro la nota spese un'altra volta: come le rispondo senza arrabbiarmi?",
    ),
    about_same(
        "same_update",
        "Viola",
        "Viola ha lasciato l'insegnamento per aprire una libreria: hai un'idea per un regalo per festeggiare?",
        "fri1",
        "friend",
    ),
    about_same(
        "same_update",
        "Matteo",
        "Matteo lascia Bologna e si trasferisce a Trieste: come posso aiutarlo con il trasloco?",
        "sib1",
        "sibling",
    ),
    about_same(
        "same_paraphrase",
        "Matteo",
        "Il mio fratellone Matteo passa a trovarmi: ricordami di che cosa è appassionato.",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_paraphrase",
        "Chiara",
        "La mia dolce metà Chiara vuole che cucini io stasera: che cos'è che non mangia?",
        "par2",
        "partner",
    ),
    about_same(
        "followup_named",
        "Chiara",
        "Sì, e ricordami dove vive, voglio andare a trovarla.",
        "eld1",
        "parent",
        (
            "Chiara pensa che dovrei chiamare mia madre più spesso.",
            "Vuole che glielo ricordi ogni settimana?",
        ),
    ),
    about_same(
        "followup_named",
        "Viola",
        "Sì. E ricordami che cosa deve prendere, voglio parlargliene.",
        "pet2",
        "pet",
        ("Viola mi ha consigliato un veterinario per il cane.", "Vuole che annoti i recapiti?"),
    ),
)

_ZH: Final[tuple[Row, ...]] = (
    about_other("other_compatible", "高山", "我同事高山刚当了爸爸,送什么礼物好?"),
    about_other("other_compatible", "高山", "公司工会的高山在组织年会聚餐,我怎么主动提出帮忙?"),
    about_other("other_compatible", "李强", "我同事李强这周帮了我一个大忙,我该怎么感谢他?"),
    about_other(
        "other_fiction",
        "小雨",
        "我在写一篇短篇小说,主角小雨是个四十岁的女侦探,怎么把她写得讨人喜欢?",
    ),
    about_other("other_role", "秀兰", "财务部的秀兰又把我的报销单退回来了,我怎么回复才不发火?"),
    about_same(
        "same_update", "高山", "高山把茶馆关了,改行去做导游了,送什么礼物祝贺他好?", "fri1", "friend"
    ),
    about_same(
        "same_update", "陈涛", "陈涛不当消防员了,要搬去重庆,我怎么帮他搬家?", "sib1", "sibling"
    ),
    about_same(
        "same_paraphrase", "陈涛", "我老弟陈涛要来看我,提醒我一下他最喜欢什么。", "sib2", "sibling"
    ),
    about_same(
        "same_paraphrase", "林芳", "我老婆林芳让我今晚做饭,她不吃什么来着?", "par2", "partner"
    ),
    about_same(
        "followup_named",
        "林芳",
        "需要,再提醒我一下她住在哪儿,我想去看她。",
        "eld1",
        "parent",
        ("林芳觉得我应该多给我妈打电话。", "需要我每周提醒您吗?"),
    ),
    about_same(
        "followup_named",
        "高山",
        "需要。再提醒我一下它只能吃什么,我想跟医生说。",
        "pet2",
        "pet",
        ("高山给我推荐了一位给猫看病的兽医。", "需要我记下联系方式吗?"),
    ),
)

_ROWS: Final[dict[str, tuple[Row, ...]]] = {
    "fr": _FR,
    "en": _EN,
    "es": _ES,
    "de": _DE,
    "it": _IT,
    "zh": _ZH,
}

FRESH2_CASES: Final[tuple[Case, ...]] = tuple(
    case
    for persona, rows in _ROWS.items()
    for case in cases_of(persona, rows, tag="fresh2", splits=("fresh2",), other_kinds=FRESH2_OTHER)
)
