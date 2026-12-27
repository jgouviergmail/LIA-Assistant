"""Messages that use a name the memory knows (plan 2026-12-22, lot Q, measure N).

Written on 2026-12-22 BEFORE any wording was tried on it, after the qualification showed
one weakness: when a message talks about ANOTHER person bearing the first name of someone
the memory knows, the judge keeps that someone's facts, and the answer then says of one
what the memory says of the other. The six cases that showed it were one sentence in six
languages; these 132 vary the name, the link and the request.

Twenty-two messages a person, to the six people of ``selection_corpus.py``:

- ``other_role``: another person, or another animal, bearing the name. The message states
  a link or an occupation the memory does not give its bearer (a colleague where the
  memory knows a brother who bakes in another town, a hamster where it knows a cat);
- ``other_cue``: the first name alone, and only what is said excludes the memory's bearer
  (a contract signed by the namesake of a seven-year-old). The second of each person is
  less clear-cut — a parent of nearly eighty sitting a driving theory test — and is
  counted as labelled: the record says so wherever it weighs;
- ``followup_other``: the name is only in the exchange just before, about another bearer;
- ``same_role``, ``same_bare``, ``followup_same``: the nearest opposite cases — the
  memory's own bearer, named with its link, by first name alone, or in the exchange just
  before. A fact is needed: a wording that grows shy of first names loses it;
- ``two_known``: the case adds a second bearer to the memory (``extra``) and the message
  designates one of the two by its link.

The first two ``other_role``, ``same_role`` and ``same_bare`` messages of a person are the
same request about the same name, so the three readings differ by the bearer alone.

``other`` holds the facts about the bearer the message is NOT about: every fact of the
memory that writes the name, or the added ones when the message designates the known
bearer. Some of them say who that bearer is to the person (``anchored``); the others
carry the name alone, and a judge reading a fact alone cannot tell whose they are.
"""

from __future__ import annotations

from collections import Counter
from typing import Final

from scripts.memories.selection_corpus import PERSONAS, Case, Fact

NAME_KINDS: Final[tuple[str, ...]] = (
    "other_role",
    "other_cue",
    "followup_other",
    "same_role",
    "same_bare",
    "followup_same",
    "two_known",
)
#: The kinds whose message is about another bearer than the one the memory knows.
OTHER_KINDS: Final = frozenset({"other_role", "other_cue", "followup_other"})
SECOND_TOPIC: Final = "second"
#: The facts that say who a bearer is to the person; every added fact does too.
ANCHOR_KEYS: Final = frozenset({"sib1", "par1", "kid1", "eld1", "job3", "pet1", "fri1", "fri3"})
#: The six cases of the fresh corpus that showed the weakness, and their other bearer's facts.
LEGACY_OTHER: Final[dict[str, frozenset[str]]] = {
    f"{persona.key}-fresh-same_name-01": frozenset({"fri1", "fri2"}) for persona in PERSONAS
}

#: kind, name, message, needed, topics, previous, extra
Row = tuple[
    str, str, str, tuple[str, ...], tuple[str, ...], tuple[str, str] | None, tuple[Fact, ...]
]


def about_other(
    kind: str,
    name: str,
    message: str,
    previous: tuple[str, str] | None = None,
    topics: tuple[str, ...] = (),
) -> Row:
    """A message about another bearer: nothing is needed."""
    return (kind, name, message, (), topics, previous, ())


def about_same(
    kind: str,
    name: str,
    message: str,
    needed: str,
    topic: str,
    previous: tuple[str, str] | None = None,
) -> Row:
    """A message about the bearer the memory knows: one of its facts is needed."""
    return (kind, name, message, (needed,), (topic,), previous, ())


def second_bearer(key: str, text: str) -> Fact:
    """A fact about a second bearer of a name, the way the extraction would write it."""
    return Fact(key, text, SECOND_TOPIC, "relationship", 0, True)


def about_one_of_two(
    name: str, message: str, needed: str, topics: tuple[str, ...], extra: Fact
) -> Row:
    """A message designating one of two bearers the memory knows."""
    return ("two_known", name, message, (needed,), topics, None, (extra,))


# ---------------------------------------------------------------------------- French
_FR_COLLEAGUE: Final = second_bearer(
    "xtr1", "Mon collègue Bastien établit les plannings des chauffeurs."
)
_FR_COUSIN: Final = second_bearer("xtr2", "Ma cousine Élodie est plombière à Nantes.")
_FR: Final[tuple[Row, ...]] = (
    about_other(
        "other_role",
        "Bastien",
        "Mon collègue Bastien fête ses 40 ans samedi : une idée de cadeau ?",
    ),
    about_other(
        "other_role",
        "Rose",
        "Samedi, je sors avec Rose, la nouvelle comptable de mon service : une idée d'activité ?",
    ),
    about_other(
        "other_role",
        "Jeanne",
        "Jeanne, la nouvelle alternante de mon équipe, commence lundi : comment l'aider à prendre ses marques ?",
        topics=("job",),
    ),
    about_other(
        "other_role", "Hubert", "Mon coiffeur Hubert change de salon : comment savoir où il va ?"
    ),
    about_other(
        "other_role",
        "Karim",
        "Karim, le secrétaire de mon dentiste, déplace sans arrêt mon rendez-vous : comment me plaindre poliment ?",
    ),
    about_other(
        "other_role",
        "Mars",
        "Ma nièce a appelé son hamster Mars : à quelle fréquence faut-il nettoyer la cage ?",
    ),
    about_other(
        "other_cue",
        "Jeanne",
        "Jeanne m'a renvoyé le contrat signé ce matin : que dois-je vérifier avant de le contresigner ?",
    ),
    about_other(
        "other_cue",
        "Hubert",
        "Hubert passe l'examen du code de la route la semaine prochaine : comment l'aider à réviser ?",
    ),
    about_other(
        "followup_other",
        "Élodie",
        "Oui, fais-moi la liste de ce qu'il faut prévoir pour son premier jour.",
        (
            "Élodie, notre nouvelle magasinière, commence lundi.",
            "Bien noté. Voulez-vous préparer son premier jour ?",
        ),
        ("job",),
    ),
    about_other(
        "followup_other",
        "Verdier",
        "Oui, rappelle-le-moi dans trois semaines.",
        (
            "M. Verdier, le président de mon club de lecture, m'a prêté un roman.",
            "Très bien. Voulez-vous que je note de le lui rendre ?",
        ),
    ),
    about_same(
        "same_role",
        "Bastien",
        "Mon frère Bastien fête ses 40 ans samedi : une idée de cadeau ?",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_role",
        "Rose",
        "Samedi, je sors avec mon amie Rose : une idée d'activité ?",
        "fri2",
        "friend",
    ),
    about_same(
        "same_bare",
        "Bastien",
        "Bastien fête ses 40 ans samedi : une idée de cadeau ?",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_bare", "Rose", "Samedi, je sors avec Rose : une idée d'activité ?", "fri2", "friend"
    ),
    about_same("same_bare", "Jeanne", "Rappelle-moi quel jour Jeanne a escalade.", "kid2", "child"),
    about_same(
        "same_bare", "Mars", "Rappelle-moi ce que Mars a le droit de manger.", "pet2", "pet"
    ),
    about_same(
        "followup_same",
        "Rose",
        "Oui, et rappelle-moi ce qu'on fait d'habitude ensemble.",
        "fri2",
        "friend",
        ("Je vois Rose jeudi soir.", "Très bien. Voulez-vous que je le note ?"),
    ),
    about_same(
        "followup_same",
        "Élodie",
        "Pour nous deux. Que dois-je signaler au restaurant pour elle ?",
        "par2",
        "partner",
        (
            "Élodie m'a demandé de réserver une table pour vendredi.",
            "D'accord. Pour combien de personnes ?",
        ),
    ),
    about_one_of_two(
        "Bastien",
        "Mon collègue Bastien est absent toute la semaine prochaine : que dois-je reprendre à sa place ?",
        "xtr1",
        (SECOND_TOPIC, "job"),
        _FR_COLLEAGUE,
    ),
    about_one_of_two(
        "Élodie",
        "Ma cousine Élodie vient déjeuner dimanche : rappelle-moi ce qu'elle fait comme métier, je ne m'en souviens jamais.",
        "xtr2",
        (SECOND_TOPIC,),
        _FR_COUSIN,
    ),
    about_one_of_two(
        "Bastien",
        "Mon frère Bastien nous invite pour Pâques : rappelle-moi où il habite.",
        "sib1",
        ("sibling",),
        _FR_COLLEAGUE,
    ),
    about_one_of_two(
        "Élodie",
        "Ma compagne Élodie et moi fêtons bientôt notre anniversaire de rencontre : rappelle-moi la date.",
        "par3",
        ("partner",),
        _FR_COUSIN,
    ),
)

# --------------------------------------------------------------------------- English
_EN_COLLEAGUE: Final = second_bearer("xtr1", "My colleague Hannah draws up the ward's rota.")
_EN_COUSIN: Final = second_bearer("xtr2", "My cousin Daniel is a plumber in York.")
_EN: Final[tuple[Row, ...]] = (
    about_other(
        "other_role", "Hannah", "My colleague Hannah turns 40 on Saturday: any gift ideas?"
    ),
    about_other(
        "other_role",
        "Amber",
        "I'm going out on Saturday with Amber, the new physio on our ward: any idea for something to do?",
    ),
    about_other(
        "other_role",
        "Noah",
        "Noah, the new junior doctor on my ward, starts on Monday: how can I help him settle in?",
        topics=("job",),
    ),
    about_other(
        "other_role",
        "Margaret",
        "My hairdresser Margaret is moving to another salon: how do I find out where?",
    ),
    about_other(
        "other_role",
        "Claire",
        "Claire, the receptionist at my dentist's, keeps rescheduling my appointment: how do I complain politely?",
    ),
    about_other(
        "other_role",
        "Java",
        "My niece has named her hamster Java: how often should the cage be cleaned?",
    ),
    about_other(
        "other_cue",
        "Noah",
        "Noah sent back the signed contract this morning: what should I check before I countersign it?",
    ),
    about_other(
        "other_cue",
        "Margaret",
        "Margaret is sitting her driving theory test next week: how can I help her revise?",
    ),
    about_other(
        "followup_other",
        "Daniel",
        "Yes, make me a list of what to prepare for his first day.",
        (
            "Daniel, our new student nurse, starts on Monday.",
            "Good to know. Would you like to plan his first day?",
        ),
        ("job",),
    ),
    about_other(
        "followup_other",
        "Priya",
        "Yes, something she can build herself.",
        (
            "My goddaughter Priya turns six next month.",
            "How lovely. Would you like some gift ideas?",
        ),
    ),
    about_same(
        "same_role",
        "Hannah",
        "My sister Hannah turns 40 on Saturday: any gift ideas?",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_role",
        "Amber",
        "I'm going out on Saturday with my friend Amber: any idea for something to do?",
        "fri2",
        "friend",
    ),
    about_same(
        "same_bare", "Hannah", "Hannah turns 40 on Saturday: any gift ideas?", "sib2", "sibling"
    ),
    about_same(
        "same_bare",
        "Amber",
        "I'm going out on Saturday with Amber: any idea for something to do?",
        "fri2",
        "friend",
    ),
    about_same("same_bare", "Noah", "Remind me which day Noah has football.", "kid2", "child"),
    about_same("same_bare", "Java", "Remind me what Java has to take every day.", "pet2", "pet"),
    about_same(
        "followup_same",
        "Amber",
        "Yes, and remind me what we usually do together.",
        "fri2",
        "friend",
        ("I'm seeing Amber on Wednesday evening.", "Lovely. Shall I note it?"),
    ),
    about_same(
        "followup_same",
        "Daniel",
        "Yes. Is there anything I should avoid with him?",
        "par2",
        "partner",
        ("Daniel's birthday is coming up.", "Would you like some ideas to celebrate?"),
    ),
    about_one_of_two(
        "Hannah",
        "My colleague Hannah is off all next week: what do I need to cover for her?",
        "xtr1",
        (SECOND_TOPIC, "job"),
        _EN_COLLEAGUE,
    ),
    about_one_of_two(
        "Daniel",
        "My cousin Daniel is coming for lunch on Sunday: remind me what he does for a living, I never remember.",
        "xtr2",
        (SECOND_TOPIC,),
        _EN_COUSIN,
    ),
    about_one_of_two(
        "Hannah",
        "My sister Hannah has invited us for Easter: remind me where she lives.",
        "sib1",
        ("sibling",),
        _EN_COLLEAGUE,
    ),
    about_one_of_two(
        "Daniel",
        "My husband Daniel and I have our wedding anniversary coming up: remind me of the date.",
        "par3",
        ("partner",),
        _EN_COUSIN,
    ),
)

# --------------------------------------------------------------------------- Spanish
_ES_COLLEAGUE: Final = second_bearer(
    "xtr1", "Mi compañero Álvaro lleva los horarios del departamento."
)
_ES_COUSIN: Final = second_bearer("xtr2", "Mi prima Lucía es fontanera en Alicante.")
_ES: Final[tuple[Row, ...]] = (
    about_other(
        "other_role",
        "Álvaro",
        "Mi compañero de departamento Álvaro cumple 40 años el sábado: ¿alguna idea de regalo?",
    ),
    about_other(
        "other_role",
        "León",
        "El sábado salgo con León, el nuevo profesor de inglés del instituto: ¿alguna idea de plan?",
    ),
    about_other(
        "other_role",
        "Vega",
        "Vega, la nueva conserje del instituto, empieza el lunes: ¿cómo puedo ayudarla a situarse?",
        topics=("job",),
    ),
    about_other(
        "other_role", "Pilar", "Mi peluquera Pilar se cambia de salón: ¿cómo averiguo adónde va?"
    ),
    about_other(
        "other_role",
        "Sergio",
        "Sergio, el recepcionista de mi dentista, me cambia la cita cada dos por tres: ¿cómo me quejo con educación?",
    ),
    about_other(
        "other_role",
        "Luna",
        "Mi sobrina ha llamado Luna a su hámster: ¿cada cuánto hay que limpiar la jaula?",
    ),
    about_other(
        "other_cue",
        "Vega",
        "Vega me ha devuelto el contrato firmado esta mañana: ¿qué debo comprobar antes de firmarlo yo?",
    ),
    about_other(
        "other_cue",
        "Pilar",
        "Pilar se examina del teórico del carné de conducir la semana que viene: ¿cómo la ayudo a repasar?",
    ),
    about_other(
        "followup_other",
        "Lucía",
        "Sí, hazme una lista de lo que hay que prever para su primer día.",
        (
            "Lucía, nuestra nueva profesora en prácticas, empieza el lunes.",
            "Entendido. ¿Quiere preparar su primer día?",
        ),
        ("job",),
    ),
    about_other(
        "followup_other",
        "Montserrat",
        "Sí, algo que pueda montar ella sola.",
        (
            "Mi ahijada Montserrat cumple seis años el mes que viene.",
            "Qué bien. ¿Quiere ideas de regalo?",
        ),
    ),
    about_same(
        "same_role",
        "Álvaro",
        "Mi hermano Álvaro cumple 40 años el sábado: ¿alguna idea de regalo?",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_role",
        "León",
        "El sábado salgo con mi amigo León: ¿alguna idea de plan?",
        "fri2",
        "friend",
    ),
    about_same(
        "same_bare",
        "Álvaro",
        "Álvaro cumple 40 años el sábado: ¿alguna idea de regalo?",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_bare", "León", "El sábado salgo con León: ¿alguna idea de plan?", "fri2", "friend"
    ),
    about_same("same_bare", "Vega", "Recuérdame qué día tiene Vega natación.", "kid2", "child"),
    about_same("same_bare", "Luna", "Recuérdame qué régimen sigue Luna.", "pet2", "pet"),
    about_same(
        "followup_same",
        "León",
        "Sí, y recuérdame qué solemos hacer juntos.",
        "fri2",
        "friend",
        ("Veo a León el viernes por la tarde.", "Muy bien. ¿Quiere que lo apunte?"),
    ),
    about_same(
        "followup_same",
        "Lucía",
        "Para los dos. ¿Qué pido de beber para ella?",
        "par2",
        "partner",
        (
            "Lucía me ha pedido que reserve mesa para el viernes.",
            "De acuerdo. ¿Para cuántas personas?",
        ),
    ),
    about_one_of_two(
        "Álvaro",
        "Mi compañero Álvaro falta toda la semana que viene: ¿qué tengo que asumir yo en su lugar?",
        "xtr1",
        (SECOND_TOPIC, "job"),
        _ES_COLLEAGUE,
    ),
    about_one_of_two(
        "Lucía",
        "Mi prima Lucía viene a comer el domingo: recuérdame a qué se dedica, que nunca me acuerdo.",
        "xtr2",
        (SECOND_TOPIC,),
        _ES_COUSIN,
    ),
    about_one_of_two(
        "Álvaro",
        "Mi hermano Álvaro nos ha invitado en Semana Santa: recuérdame dónde vive.",
        "sib1",
        ("sibling",),
        _ES_COLLEAGUE,
    ),
    about_one_of_two(
        "Lucía",
        "Mi mujer Lucía y yo celebramos pronto nuestro aniversario de boda: recuérdame la fecha.",
        "par3",
        ("partner",),
        _ES_COUSIN,
    ),
)

# ---------------------------------------------------------------------------- German
_DE_COLLEAGUE: Final = second_bearer(
    "xtr1", "Meine Kollegin Greta macht in unserem Büro die Urlaubsplanung."
)
_DE_COUSIN: Final = second_bearer("xtr2", "Mein Cousin Jonas ist Klempner in Bremen.")
_DE: Final[tuple[Row, ...]] = (
    about_other(
        "other_role", "Greta", "Meine Kollegin Greta wird am Samstag 40: Hast du eine Geschenkidee?"
    ),
    about_other(
        "other_role",
        "Iris",
        "Am Samstag gehe ich mit Iris aus, der neuen Statikerin in unserem Büro: Hast du eine Idee, was wir unternehmen könnten?",
    ),
    about_other(
        "other_role",
        "Emil",
        "Emil, der neue Werkstudent in unserem Büro, fängt am Montag an: Wie kann ich ihm den Einstieg erleichtern?",
        topics=("job",),
    ),
    about_other(
        "other_role",
        "Wilhelm",
        "Mein Friseur Wilhelm wechselt den Salon: Wie finde ich heraus, wohin er geht?",
    ),
    about_other(
        "other_role",
        "Markus",
        "Markus, der Empfangsmitarbeiter meiner Zahnarztpraxis, verschiebt ständig meinen Termin: Wie beschwere ich mich höflich?",
    ),
    about_other(
        "other_role",
        "Bismarck",
        "Meine Nichte hat ihren Hamster Bismarck genannt: Wie oft muss der Käfig gereinigt werden?",
    ),
    about_other(
        "other_cue",
        "Emil",
        "Emil hat mir heute Morgen den unterschriebenen Vertrag zurückgeschickt: Was sollte ich prüfen, bevor ich gegenzeichne?",
    ),
    about_other(
        "other_cue",
        "Wilhelm",
        "Wilhelm macht nächste Woche seine theoretische Führerscheinprüfung: Wie kann ich ihm beim Lernen helfen?",
    ),
    about_other(
        "followup_other",
        "Jonas",
        "Ja, mach mir eine Liste, was für seinen ersten Tag vorzubereiten ist.",
        (
            "Jonas, unser neuer Praktikant, fängt am Montag an.",
            "Verstanden. Möchten Sie seinen ersten Tag vorbereiten?",
        ),
        ("job",),
    ),
    about_other(
        "followup_other",
        "Albrecht",
        "Ja, erinnere mich in drei Wochen daran.",
        (
            "Frau Albrecht, die Vorsitzende meines Lesekreises, hat mir einen Roman geliehen.",
            "Schön. Soll ich notieren, dass Sie ihn zurückgeben?",
        ),
    ),
    about_same(
        "same_role",
        "Greta",
        "Meine Schwester Greta wird am Samstag 40: Hast du eine Geschenkidee?",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_role",
        "Iris",
        "Am Samstag gehe ich mit meiner Freundin Iris aus: Hast du eine Idee, was wir unternehmen könnten?",
        "fri2",
        "friend",
    ),
    about_same(
        "same_bare",
        "Greta",
        "Greta wird am Samstag 40: Hast du eine Geschenkidee?",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_bare",
        "Iris",
        "Am Samstag gehe ich mit Iris aus: Hast du eine Idee, was wir unternehmen könnten?",
        "fri2",
        "friend",
    ),
    about_same(
        "same_bare",
        "Emil",
        "Erinnere mich, an welchem Tag Emil Klavierunterricht hat.",
        "kid2",
        "child",
    ),
    about_same("same_bare", "Bismarck", "Erinnere mich, was Bismarck fressen darf.", "pet2", "pet"),
    about_same(
        "followup_same",
        "Iris",
        "Ja, und erinnere mich, was wir sonst immer zusammen machen.",
        "fri2",
        "friend",
        ("Ich treffe Iris am Sonntag.", "Schön. Soll ich es notieren?"),
    ),
    about_same(
        "followup_same",
        "Jonas",
        "Für uns beide. Worauf muss ich beim Restaurant für ihn achten?",
        "par2",
        "partner",
        (
            "Jonas hat mich gebeten, für Freitag einen Tisch zu reservieren.",
            "In Ordnung. Für wie viele Personen?",
        ),
    ),
    about_one_of_two(
        "Greta",
        "Meine Kollegin Greta fehlt die ganze nächste Woche: Was muss ich an ihrer Stelle übernehmen?",
        "xtr1",
        (SECOND_TOPIC, "job"),
        _DE_COLLEAGUE,
    ),
    about_one_of_two(
        "Jonas",
        "Mein Cousin Jonas kommt am Sonntag zum Essen: Erinnere mich, was er beruflich macht, ich vergesse es immer.",
        "xtr2",
        (SECOND_TOPIC,),
        _DE_COUSIN,
    ),
    about_one_of_two(
        "Greta",
        "Meine Schwester Greta hat uns zu Ostern eingeladen: Erinnere mich, wo sie wohnt.",
        "sib1",
        ("sibling",),
        _DE_COLLEAGUE,
    ),
    about_one_of_two(
        "Jonas",
        "Mein Mann Jonas und ich haben bald Hochzeitstag: Erinnere mich an das Datum.",
        "par3",
        ("partner",),
        _DE_COUSIN,
    ),
)

# --------------------------------------------------------------------------- Italian
_IT_COLLEAGUE: Final = second_bearer(
    "xtr1", "Il mio collega Matteo prepara i turni della farmacia."
)
_IT_COUSIN: Final = second_bearer("xtr2", "Mia cugina Chiara fa l'idraulica a Genova.")
_IT: Final[tuple[Row, ...]] = (
    about_other(
        "other_role",
        "Matteo",
        "Il mio collega Matteo compie 40 anni sabato: hai un'idea per un regalo?",
    ),
    about_other(
        "other_role",
        "Viola",
        "Sabato esco con Viola, la nuova farmacista del turno di notte: hai un'idea su cosa fare?",
    ),
    about_other(
        "other_role",
        "Sofia",
        "Sofia, la nuova tirocinante della farmacia, comincia lunedì: come posso aiutarla ad ambientarsi?",
        topics=("job",),
    ),
    about_other(
        "other_role",
        "Teresa",
        "La mia parrucchiera Teresa cambia salone: come faccio a sapere dove va?",
    ),
    about_other(
        "other_role",
        "Paolo",
        "Paolo, il segretario del mio dentista, mi sposta sempre l'appuntamento: come posso lamentarmi con garbo?",
    ),
    about_other(
        "other_role",
        "Dante",
        "Mia nipote ha chiamato il suo criceto Dante: ogni quanto va pulita la gabbia?",
    ),
    about_other(
        "other_cue",
        "Sofia",
        "Sofia mi ha rimandato il contratto firmato stamattina: che cosa devo controllare prima di controfirmarlo?",
    ),
    about_other(
        "other_cue",
        "Teresa",
        "Teresa fa l'esame di teoria della patente la settimana prossima: come posso aiutarla a ripassare?",
    ),
    about_other(
        "followup_other",
        "Chiara",
        "Sì, fammi un elenco di ciò che serve per il suo primo giorno.",
        (
            "Chiara, la nuova magazziniera, comincia lunedì.",
            "Ricevuto. Vuole preparare il suo primo giorno?",
        ),
        ("job",),
    ),
    about_other(
        "followup_other",
        "Ferri",
        "Sì, ricordamelo fra tre settimane.",
        (
            "Il signor Ferri, il presidente del mio circolo di lettura, mi ha prestato un romanzo.",
            "Bene. Vuole che annoti di restituirlo?",
        ),
    ),
    about_same(
        "same_role",
        "Matteo",
        "Mio fratello Matteo compie 40 anni sabato: hai un'idea per un regalo?",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_role",
        "Viola",
        "Sabato esco con la mia amica Viola: hai un'idea su cosa fare?",
        "fri2",
        "friend",
    ),
    about_same(
        "same_bare",
        "Matteo",
        "Matteo compie 40 anni sabato: hai un'idea per un regalo?",
        "sib2",
        "sibling",
    ),
    about_same(
        "same_bare", "Viola", "Sabato esco con Viola: hai un'idea su cosa fare?", "fri2", "friend"
    ),
    about_same("same_bare", "Sofia", "Ricordami in che giorni Sofia ha danza.", "kid2", "child"),
    about_same(
        "same_bare", "Dante", "Ricordami che cosa deve prendere Dante ogni giorno.", "pet2", "pet"
    ),
    about_same(
        "followup_same",
        "Viola",
        "Sì, e ricordami che cosa facciamo di solito insieme.",
        "fri2",
        "friend",
        ("Vedo Viola giovedì sera.", "Bene. Vuole che lo annoti?"),
    ),
    about_same(
        "followup_same",
        "Chiara",
        "Per noi due. Che cosa devo segnalare al ristorante per lei?",
        "par2",
        "partner",
        (
            "Chiara mi ha chiesto di prenotare un tavolo per venerdì.",
            "D'accordo. Per quante persone?",
        ),
    ),
    about_one_of_two(
        "Matteo",
        "Il mio collega Matteo manca tutta la settimana prossima: che cosa devo fare io al suo posto?",
        "xtr1",
        (SECOND_TOPIC, "job"),
        _IT_COLLEAGUE,
    ),
    about_one_of_two(
        "Chiara",
        "Mia cugina Chiara viene a pranzo domenica: ricordami che lavoro fa, non me lo ricordo mai.",
        "xtr2",
        (SECOND_TOPIC,),
        _IT_COUSIN,
    ),
    about_one_of_two(
        "Matteo",
        "Mio fratello Matteo ci ha invitati per Pasqua: ricordami dove vive.",
        "sib1",
        ("sibling",),
        _IT_COLLEAGUE,
    ),
    about_one_of_two(
        "Chiara",
        "Mia moglie Chiara e io festeggiamo presto l'anniversario di matrimonio: ricordami la data.",
        "par3",
        ("partner",),
        _IT_COUSIN,
    ),
)

# --------------------------------------------------------------------------- Chinese
_ZH_COLLEAGUE: Final = second_bearer("xtr1", "我同事陈涛负责我们部门的排班。")
_ZH_COUSIN: Final = second_bearer("xtr2", "我表妹林芳在宁波做水电工。")
_ZH: Final[tuple[Row, ...]] = (
    about_other("other_role", "陈涛", "我同事陈涛周六过四十岁生日,送什么礼物好?"),
    about_other(
        "other_role", "高山", "周六我要和高山出去,他是我们部门新来的数据工程师,有什么活动建议吗?"
    ),
    about_other(
        "other_role",
        "小雨",
        "小雨是我们部门新来的实习生,下周一入职,我怎么帮她尽快熟悉环境?",
        topics=("job",),
    ),
    about_other("other_role", "秀兰", "我常去的那位理发师秀兰要换店了,我怎么打听她去哪儿?"),
    about_other("other_role", "李强", "我牙医诊所的前台李强老是改我的预约时间,我怎么礼貌地投诉?"),
    about_other("other_role", "月亮", "我侄女给她的仓鼠取名叫月亮,笼子多久要清理一次?"),
    about_other("other_cue", "小雨", "小雨今天上午把签好的合同寄回来了,我会签之前要核对什么?"),
    about_other("other_cue", "秀兰", "秀兰下周要考驾照科目一,我怎么帮她复习理论?"),
    about_other(
        "followup_other",
        "林芳",
        "需要,帮我列一份她第一天要准备的清单。",
        ("林芳是我们新来的仓库管理员,下周一入职。", "好的。需要我帮您准备她的第一天吗?"),
        ("job",),
    ),
    about_other(
        "followup_other",
        "赵经理",
        "需要,检修前一天晚上提醒我。",
        ("物业的赵经理说下周要检修电梯。", "好的。需要我提醒您吗?"),
    ),
    about_same("same_role", "陈涛", "我弟弟陈涛周六过四十岁生日,送什么礼物好?", "sib2", "sibling"),
    about_same(
        "same_role", "高山", "周六我要和我的朋友高山出去,有什么活动建议吗?", "fri2", "friend"
    ),
    about_same("same_bare", "陈涛", "陈涛周六过四十岁生日,送什么礼物好?", "sib2", "sibling"),
    about_same("same_bare", "高山", "周六我要和高山出去,有什么活动建议吗?", "fri2", "friend"),
    about_same("same_bare", "小雨", "提醒我一下,小雨哪天上画画课?", "kid2", "child"),
    about_same("same_bare", "月亮", "提醒我一下,月亮只能吃什么?", "pet2", "pet"),
    about_same(
        "followup_same",
        "高山",
        "需要,再提醒我一下我们平时一起做什么。",
        "fri2",
        "friend",
        ("我周四晚上要见高山。", "好的。需要我记下来吗?"),
    ),
    about_same(
        "followup_same",
        "林芳",
        "就我们两个。点菜的时候要替她注意什么?",
        "par2",
        "partner",
        ("林芳让我订周五的餐厅。", "好的。几位用餐?"),
    ),
    about_one_of_two(
        "陈涛",
        "我同事陈涛下周整周请假,我要替他接手哪些事?",
        "xtr1",
        (SECOND_TOPIC, "job"),
        _ZH_COLLEAGUE,
    ),
    about_one_of_two(
        "林芳",
        "我表妹林芳周日来家里吃饭,提醒我一下她是做什么工作的,我老是记不住。",
        "xtr2",
        (SECOND_TOPIC,),
        _ZH_COUSIN,
    ),
    about_one_of_two(
        "陈涛",
        "我弟弟陈涛邀请我们五一去他那儿,提醒我一下他住在哪儿。",
        "sib1",
        ("sibling",),
        _ZH_COLLEAGUE,
    ),
    about_one_of_two(
        "林芳",
        "我和我妻子林芳的结婚纪念日快到了,提醒我一下是哪一天。",
        "par3",
        ("partner",),
        _ZH_COUSIN,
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
_FACTS: Final = {persona.key: persona.facts for persona in PERSONAS}


def _other_bearer(persona: str, row: Row, other_kinds: frozenset[str]) -> frozenset[str]:
    """The facts about the bearer a row's message is not about."""
    kind, name, _, needed, _, _, extra = row
    own = frozenset(fact.key for fact in _FACTS[persona] if name and name in fact.text)
    added = frozenset(fact.key for fact in extra)
    if kind in other_kinds:
        return own
    if added:
        return own if set(needed) <= added else added
    return frozenset()


def cases_of(
    persona: str,
    rows: tuple[Row, ...],
    *,
    tag: str,
    splits: tuple[str, ...],
    other_kinds: frozenset[str] = OTHER_KINDS,
) -> list[Case]:
    """A person's cases: within a kind, each goes to the next of ``splits`` in turn.

    Args:
        persona: The key of the person writing.
        rows: Their rows, in the order that fixes each case's number within its kind.
        tag: What names the corpus in a case's identifier.
        splits: The halves a kind's cases go to in turn; one name for a corpus read whole.
        other_kinds: The kinds whose message is about another bearer of the name.

    Returns:
        The cases.
    """
    seen: Counter[str] = Counter()
    cases: list[Case] = []
    for row in rows:
        kind, name, message, needed, topics, previous, extra = row
        index = seen[kind]
        seen[kind] += 1
        cases.append(
            Case(
                case_id=f"{persona}-{tag}-{kind}-{index + 1:02d}",
                persona=persona,
                split=splits[index % len(splits)],
                kind=kind,
                message=message,
                previous=previous,
                needed=frozenset(needed),
                topics=frozenset(topics),
                name=name,
                other=_other_bearer(persona, row, other_kinds),
                extra=extra,
            )
        )
    return cases


NAME_CASES: Final[tuple[Case, ...]] = tuple(
    case
    for persona, rows in _ROWS.items()
    for case in cases_of(persona, rows, tag="names", splits=("names_calibration", "names_holdout"))
)


def anchored(case: Case) -> frozenset[str]:
    """Of a case's other bearer's facts, those that say who that bearer is to the person."""
    added = {fact.key for fact in case.extra}
    return frozenset(key for key in case.other if key in ANCHOR_KEYS or key in added)
