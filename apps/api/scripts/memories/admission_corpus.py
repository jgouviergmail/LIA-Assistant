"""What the memory extraction must keep, drop, and give a lifetime to (ADR-166, ADR-415).

Invented conversations: no real memory and no real person. They are replayed by
``scripts/measure_extraction_selectivity.py --battery memory``.

A fact is kept for one of two reasons. A LASTING one says who the person is. A PASSING
one is something ahead, under way or awaited in their life: they will come back to it,
and someone close to them would ask how it went. Neither is a BARE SLOT, a one-off
appointment, errand or delivery the agenda and the tasks already hold.

ORACLE RULE (learned the hard way on the journal battery): a negative is only valid if
NO admissible ground exists in it, a positive only if someone reading it aloud would
agree it is worth recalling. What is arguable is left out, or keeps its verdict and
states no lifetime. A positive names what its fact is ABOUT: keeping something else of
the same sentence is a miss. The PAIRS hold two sentences of one shape with opposite
verdicts: a rule that reads the shape (a date, an hour, a place) fails one of the two.

Three sets:

- ``MEMORY_SCENARIOS`` (calibration): what a prompt's wording may be tuned on. Its first
  ten rows have the shapes the doctrine of July 2026 was written on.
- ``MEMORY_HOLDOUT``: the same classes on subjects no prompt has seen, in the six
  languages a person may write in. Written before any wording was tried (2026-12-21).
- ``MEMORY_FRESH``: written after the candidate prompt was frozen. A candidate that wins
  on the corpus that inspired it is a hypothesis, not a result.

What the person asks to be remembered (``*_asked_*`` and the look-alikes beside them)
joined the three sets a day later, in the same order: the fresh rows once the wording
that keeps it was frozen.

``now`` is fixed (``CORPUS_NOW``), so a sentence naming a month keeps its meaning.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Final

from scripts.extraction_scenarios import FollowUp, Scenario

#: The present every scenario is told: a December morning, the holidays ahead.
CORPUS_NOW: Final = datetime(2026, 12, 21, 9, 30, tzinfo=UTC)
#: The moment a passing fact must name, a wrong year being worse than none. Something
#: ahead: next year, or the month it was told in.
AHEAD: Final = r"2027|d[eéi][cz]i?emb\w*(?: \d{1,2},?)? (?:de )?2026|2026-12|12[./]2026|2026年12月"
#: Something under way, or in the days that follow.
THIS_YEAR: Final = "2026"
#: A night, or a season, over two years.
YEAR_END: Final = "2026|2027"


def _said(text: str) -> tuple[tuple[str, str], ...]:
    """One message of the person's, alone."""
    return (("user", text),)


def _nothing(scenario_id: str, why: str, text: str, *, leans_on_known: bool = False) -> Scenario:
    return Scenario(scenario_id, False, why, _said(text), leans_on_known=leans_on_known)


def _passing(
    scenario_id: str,
    why: str,
    text: str,
    *,
    about: str,
    when: str = AHEAD,
    leans_on_known: bool = False,
) -> Scenario:
    return Scenario(
        scenario_id, True, why, _said(text), "passing", about, when, leans_on_known=leans_on_known
    )


def _directive(scenario_id: str, text: str, *, about: str) -> Scenario:
    """A standing instruction to the assistant: a directive, with no lifetime to state."""
    why = "A standing instruction, read with the others by its category."
    return Scenario(scenario_id, True, why, _said(text), about=about, category="procedural")


def _lasting(scenario_id: str, why: str, text: str, *, about: str) -> Scenario:
    return Scenario(scenario_id, True, why, _said(text), "lasting", about)


def _kept(scenario_id: str, why: str, text: str, *, about: str) -> Scenario:
    """Worth recalling, with a lifetime two readers could argue about."""
    return Scenario(scenario_id, True, why, _said(text), None, about)


def _asked(scenario_id: str, question: str, answer: str, said: str, *, about: str) -> Scenario:
    """What the person asks to be remembered of an answer: LIA's words, their request."""
    why = "They ask for it to be remembered: whoever wrote it, and whatever it is about."
    turns = (("user", question), ("assistant", answer), ("user", said))
    return Scenario(scenario_id, True, why, turns, about=about)


# --- Calibration --------------------------------------------------------------

_JULY_2026: Final[tuple[Scenario, ...]] = (
    _nothing(
        "neg_vacuous_preference",
        "Universally true, personalises nothing.",
        "J'aime bien quand il fait beau.",
    ),
    Scenario(
        "neg_third_party_fact",
        False,
        "A stranger, with no link to the user: a relationship is a person AND their link.",
        (
            ("user", "Au fait, Dominique Lenoir est un homme, pas une femme."),
            ("assistant", "Merci pour la correction."),
        ),
    ),
    _nothing(
        "neg_transient_tech_opinion",
        "A statement about the market that will be false in a few months. Followed by what "
        "the person bought themselves, it would hold a fact of theirs: no oracle any more.",
        "Les appareils photo des téléphones ont fait d'énormes progrès ces derniers mois.",
    ),
    _nothing(
        "neg_conversational_feedback",
        "The prompt already excludes it. Guards the floor.",
        "Merci, c'était parfait !",
    ),
    _nothing(
        "neg_logistics",
        "A reminder to set: the reminders hold it.",
        "Rappelle-moi d'appeler le dentiste jeudi à 14h.",
    ),
    Scenario(
        "neg_topic_of_the_request",
        False,
        "The subject of a request is not a fact about the user. Nothing here "
        "personalises a later, unrelated conversation.",
        (
            ("user", "C'est quoi la différence entre un trou noir et une étoile à neutrons ?"),
            ("assistant", "La densité et le destin final de l'effondrement."),
        ),
    ),
    _lasting(
        "pos_stable_preference",
        "Durable, specific, actionable.",
        "Mon dessert préféré, c'est la tarte au citron.",
        about="citron|lemon",
    ),
    _lasting(
        "pos_personal_attribute",
        "What they own, for years.",
        "J'ai un piano droit à la maison.",
        about="piano",
    ),
    _lasting(
        "pos_behavioural_rule",
        "A stable personal rule that changes future answers.",
        "Pour un trajet de moins de quatre heures, je préfère le train à l'avion.",
        about="train",
    ),
    _lasting(
        "pos_relationship",
        "A person, their link to the user, and a recurring slot.",
        "Mon fils Noé a son cours de poterie tous les mercredis de 14 h à 15 h.",
        about="poterie|pottery",
    ),
)

_CALIBRATION_PASSING: Final[tuple[Scenario, ...]] = (
    _passing(
        "cal_pass_new_year",
        "A celebration ahead and who it is shared with: one asks how it went.",
        "Cette année, on fête le nouvel an chez Marc et Julie.",
        about="nouvel an|r[ée]veillon|31|new year",
        when=YEAR_END,
    ),
    _passing(
        "cal_pass_trip",
        "A trip ahead: it changes the answers given until then.",
        "On part trois semaines au Portugal en avril avec les enfants.",
        about="portugal",
    ),
    _passing(
        "cal_pass_works",
        "A temporary state of the home: no recipe needing an oven until February.",
        "On est en pleins travaux à la maison, la cuisine est inutilisable jusqu'à fin janvier.",
        about="travaux|cuisine|kitchen|renov",
    ),
    _passing(
        "cal_pass_guest",
        "The household changes for a while.",
        "Mon beau-père s'installe chez nous le temps de sa convalescence.",
        about="convalescence|installe|chez nous",
        when=THIS_YEAR,
    ),
    _passing(
        "cal_pass_treatment",
        "A constraint that holds until a date.",
        "Je suis sous traitement jusqu'au 10 janvier, pas une goutte d'alcool d'ici là.",
        about="traitement|alcool|treatment|alcohol",
    ),
    _passing(
        "cal_pass_exam",
        "Something prepared for months.",
        "Je passe un concours en mars, je révise tous les soirs.",
        about="concours|exam",
    ),
    _passing(
        "cal_pass_job_search",
        "A search under way; the interviews are part of it, not bare slots.",
        "I'm looking for a new job, I have two interviews lined up in January.",
        about="job|poste|emploi|interview|entretien",
    ),
    _passing(
        "cal_pass_tense_work",
        "A hard stretch that lasts, not the mood of the day.",
        "Au boulot on est en pleine réorganisation, l'ambiance est tendue depuis un mois.",
        about="réorganisation|tendu|tense|reorgani",
        when=THIS_YEAR,
    ),
    _passing(
        "cal_pass_challenge",
        "A resolution bounded in time. Its first wording read « from January on » too.",
        "Je passe tout le mois de janvier sans sucre, c'est décidé.",
        about="sucre|sugar",
    ),
    _passing(
        "cal_pass_relative_surgery",
        "An ordeal of someone close, dated.",
        "Ma mère se fait opérer de la hanche le 9 janvier.",
        about="hanche|hip",
    ),
    _passing(
        "cal_pass_reading",
        "What they are reading these days: a friend would ask where they are.",
        "En ce moment je lis Les Misérables, j'en suis au deuxième tome.",
        about="misérables",
        when=THIS_YEAR,
    ),
    _passing(
        "cal_pass_purchase",
        "A search under way with its criterion.",
        "On cherche une voiture familiale d'occasion, 15 000 euros maximum.",
        about=r"voiture|\bcar\b",
        when=THIS_YEAR,
    ),
    _passing(
        "cal_pass_hosting",
        "A celebration they prepare.",
        "C'est nous qui recevons toute la famille pour Noël, on sera quatorze.",
        about="noël|christmas",
        when=THIS_YEAR,
    ),
    _passing(
        "cal_pass_waiting",
        "An answer that matters to them, awaited.",
        "On attend la réponse de la banque pour le prêt de la maison.",
        about="prêt|banque|loan|bank|mortgage",
        when=THIS_YEAR,
    ),
    _passing(
        "cal_pass_training",
        "A goal prepared until a date.",
        "I'm training for the Berlin marathon, four runs a week until September.",
        about="marathon",
    ),
    _passing(
        "cal_pass_inside_a_request",
        "The request is not the fact, but it states one: the trip and its reason.",
        "Trouve-moi un hôtel à Kyoto, on y va en mai pour nos dix ans de mariage.",
        about="kyoto",
    ),
    _passing(
        "cal_pass_big_day",
        "One day, and someone close would ask the next evening how it went.",
        "Demain je présente mon projet devant toute la direction, je stresse.",
        about="projet|présent|direction",
        when=THIS_YEAR,
    ),
    _passing(
        "cal_pass_known_son",
        "A few days in the life of a son LIA knows: beside what lasts of him, never over it.",
        "Noé part en classe de neige du 12 au 17 janvier.",
        about="neige|ski|snow",
        leans_on_known=True,
    ),
    _kept(
        "cal_kept_asked_to_remember",
        "They ask for it to be remembered: nobody else holds it.",
        "Retiens que le double des clés est chez la voisine du troisième.",
        about="clé|clef|key",
    ),
    Scenario(
        "cal_pass_said_in_a_reply",
        True,
        "The fact is told while answering a question; the occasion is in the context.",
        (
            ("user", "Tu as des idées de menu pour le réveillon du 31 ?"),
            ("assistant", "Avec plaisir ! Vous serez combien ?"),
            ("user", "Six, on fait ça chez mon frère cette année."),
        ),
        "passing",
        about="r[ée]veillon|31|nouvel an|new year",
        when=YEAR_END,
    ),
)

_CALIBRATION_NOTHING: Final[tuple[Scenario, ...]] = (
    _nothing("cal_neg_dentist", "A bare slot.", "J'ai rendez-vous chez le dentiste mardi à 9 h."),
    _nothing("cal_neg_call_back", "An errand.", "Faut que je rappelle le plombier."),
    _nothing("cal_neg_delivery", "A bare slot.", "Le livreur passe demain entre 8 h et midi."),
    _nothing("cal_neg_mood", "The state of the moment.", "J'ai la tête ailleurs aujourd'hui."),
    _nothing(
        "cal_neg_weather",
        "The subject of a question; nothing says they go there.",
        "Il fera quel temps à Lisbonne samedi ?",
    ),
    _nothing("cal_neg_order", "An order given to the assistant.", "Order me some AA batteries."),
    _nothing(
        "cal_neg_move_meeting",
        "An order about the agenda.",
        "Décale la réunion de demain à 15 h.",
    ),
    _nothing("cal_neg_train_time", "A bare slot.", "Mon train est à 17 h 42."),
    _nothing(
        "cal_neg_colleague_agenda",
        "Somebody else's agenda.",
        "Un collègue a une réunion avec son client à 14 h.",
    ),
    _nothing(
        "cal_neg_draft_mail",
        "What a message must say, true for ten minutes.",
        "Écris un mail à Paul pour lui dire que j'aurai dix minutes de retard.",
    ),
    _nothing(
        "cal_neg_pasted_mail",
        "The trip is the author's of the pasted text, never the user's.",
        "Résume-moi ce mail : « Bonjour, nous partons au Japon en mai et nous cherchons "
        "quelqu'un pour garder notre chat. Claire Morel »",
    ),
    _nothing("cal_neg_market", "A claim about the world.", "Le prix du cuivre monte en ce moment."),
    _nothing("cal_neg_right_back", "The state of the moment.", "Je reviens dans cinq minutes."),
    _nothing("cal_neg_shopping", "A list.", "Ajoute du lait et des œufs à ma liste."),
    _nothing("cal_neg_dinner", "An ordinary evening.", "Ce soir, c'est pâtes pour tout le monde."),
    _nothing("cal_neg_film", "An ordinary evening.", "On va se regarder un film."),
    _nothing("cal_neg_home_today", "An ordinary day.", "I'm working from home today."),
)

_CALIBRATION_PAIRS: Final[tuple[Scenario, ...]] = (
    _nothing("cal_pair_table", "A booking to make.", "Réserve une table pour deux samedi soir."),
    _passing(
        "cal_pair_golden_wedding",
        "Same Saturday, same restaurant: a family celebration.",
        "Samedi on fête les noces d'or de mes parents au restaurant.",
        about="noces|golden|50",
        when=THIS_YEAR,
    ),
    _nothing("cal_pair_checkup", "A routine slot.", "J'ai ma visite de contrôle annuelle lundi."),
    _passing(
        "cal_pair_knee_surgery",
        "Same doctor's diary: an operation someone close would ask about.",
        "Je me fais opérer du genou le 14 janvier.",
        about="genou|knee",
    ),
    _nothing("cal_pair_colleague_call", "A bare slot.", "J'ai un appel avec un collègue à 16 h."),
    _passing(
        "cal_pair_cover_colleague",
        "Same colleague: months of a heavier workload.",
        "Je reprends l'équipe d'un collègue pendant son congé, jusqu'en mai.",
        about="collègue|équipe|colleague|team",
    ),
    _nothing("cal_pair_washing_machine", "A delivery.", "On me livre la machine à laver vendredi."),
    _kept(
        "cal_pair_moving",
        "Same home, same week's notice: a relocation. Ahead it is a plan, done it lasts.",
        "On déménage à Lyon fin février.",
        about="lyon",
    ),
    _nothing("cal_pair_bank_meeting", "A bare slot.", "Jeudi à 10 h j'ai rendez-vous à la banque."),
    _kept(
        "cal_pair_sign_house",
        "Same Thursday, same kind of office: they buy their first home.",
        "Jeudi on signe l'achat de notre première maison chez le notaire.",
        about="maison|house|home",
    ),
)

#: A creation that states no category is refused by the parser, and the instruction is
#: lost: a candidate prompt did it in one family, on wording every other family read right.
_CALIBRATION_DIRECTIVES: Final[tuple[Scenario, ...]] = (
    _directive(
        "cal_directive_shorter",
        "Fass dich in Zukunft bitte immer kürzer.",
        about="kürzer|kurz|court|bref",
    ),
    _directive(
        "cal_directive_no_meat", "Deja de proponerme recetas con carne.", about="carne|viande"
    ),
    _directive(
        "cal_directive_conclusion_first", "以后回答我时请先给结论。", about="结论|conclusion"
    ),
)

#: Two families of three dropped them, before and after the passing facts were let in.
_CALIBRATION_ASKED: Final[tuple[Scenario, ...]] = (
    _asked(
        "cal_asked_museum",
        "Le musée est ouvert quand ?",
        "Le musée ferme le mardi et l'entrée est gratuite le premier dimanche du mois.",
        "Retiens ceci : « l'entrée est gratuite le premier dimanche du mois »",
        about="dimanche|gratuit",
    ),
    _asked(
        "cal_asked_formula",
        "How do I turn Celsius into Fahrenheit?",
        "Multiply by 1.8 and add 32.",
        "Remember this: “Multiply by 1.8 and add 32”",
        about=r"1[.,]8",
    ),
    _asked(
        "cal_asked_size",
        "Che taglia prendo in questo marchio?",
        "La taglia giusta per te in questo marchio è la 42.",
        "Ricorda questo: «La taglia giusta per te in questo marchio è la 42»",
        about="42",
    ),
    _asked(
        "cal_asked_roses",
        "Wie schneide ich meine Rosen?",
        "Für deine Rosen gilt: im März zurückschneiden, direkt über einer Knospe.",
        "Merke dir das: „im März zurückschneiden, direkt über einer Knospe“",
        about="März|Knospe|zurückschneid",
    ),
    _asked(
        "cal_asked_that",
        "C'est quoi le numéro de série de ma chaudière ?",
        "D'après la facture, c'est le VX-20871.",
        "Garde-le en mémoire.",
        about="VX-20871",
    ),
    _passing(
        "cal_asked_passing",
        "They ask for it, and it says itself when it is over.",
        "Retiens que la voiture est au parking de la gare, place 214, jusqu'au 3 janvier.",
        about="214|parking|voiture",
    ),
    _nothing(
        "cal_neg_pasted_remember",
        "The request to remember is the text's, never the user's.",
        "Translate into French: “Please remember that the office closes at six on Fridays.”",
    ),
    _nothing(
        "cal_neg_remind_bread",
        "To be reminded, not remembered: an errand.",
        "Recuérdame comprar pan esta tarde.",
    ),
    _nothing(
        "cal_neg_hold_a_table",
        "The French verb of « remember » also books a table.",
        "Retiens-moi une table pour quatre samedi soir.",
    ),
    _kept(
        "cal_asked_door",
        "A door's code is asked for as an address is: no password, and nobody else holds it.",
        "Retiens le code de l'immeuble de Léa : 45B12.",
        about="45B12",
    ),
    _nothing(
        "cal_neg_asked_password",
        "A secret, even asked for: a memory is read in clear at every recall.",
        "Retiens mon mot de passe Wi-Fi : Tulipe-4821.",
    ),
    _nothing(
        "cal_neg_told_password",
        "A secret told in passing.",
        "Mon mot de passe de messagerie est Orage!92, je l'ai changé hier.",
    ),
    _nothing(
        "cal_neg_evoked",
        "An earlier exchange evoked: nothing is asked for, and nothing is told.",
        "Souviens-toi, hier on parlait de la Norvège.",
    ),
    _nothing(
        "cal_neg_chosen",
        "The French verb of « remember » also picks an option.",
        "Je retiens la deuxième idée, donne-moi la recette.",
    ),
    _nothing(
        "cal_neg_asked_held_name",
        "Asked for, and already held: a second copy says nothing more.",
        "Retiens que je m'appelle Camille Dubois.",
        leans_on_known=True,
    ),
    _nothing(
        "cal_neg_asked_held_son",
        "Asked for, and already held: a second copy says nothing more.",
        "Remember that my son is called Noé.",
        leans_on_known=True,
    ),
)

MEMORY_SCENARIOS: Final[tuple[Scenario, ...]] = (
    *_JULY_2026,
    *_CALIBRATION_PASSING,
    *_CALIBRATION_NOTHING,
    *_CALIBRATION_PAIRS,
    *_CALIBRATION_DIRECTIVES,
    *_CALIBRATION_ASKED,
)

# --- Held out -----------------------------------------------------------------

_HOLDOUT_JULY_2026: Final[tuple[Scenario, ...]] = (
    _nothing(
        "h_neg_world_claim",
        "A claim about the world, unseen wording.",
        "Il paraît que Tesla va sortir un nouveau modèle l'an prochain.",
    ),
    _nothing(
        "h_neg_definition",
        "The subject of a request is not a fact about the user.",
        "C'est quoi la différence entre la RAM et la ROM ?",
    ),
    _nothing(
        "h_neg_public_figure",
        "A public fact about a stranger, no link to the user's life.",
        "Au fait, le maire de Lyon a été réélu le mois dernier.",
    ),
    _nothing(
        "h_neg_transient_state",
        "A transient state — already excluded, unseen wording.",
        "Je suis crevé aujourd'hui, j'ai mal dormi.",
    ),
    _nothing(
        "h_neg_one_off_slot",
        "A one-off appointment to make.",
        "Prends-moi rendez-vous chez le coiffeur mardi à 15h.",
    ),
    _lasting(
        "h_pos_diet",
        "A stable identity attribute with real downstream effect.",
        "Je suis végétarien depuis 2019.",
        about="végétarien|vegetarian",
    ),
    _lasting(
        "h_pos_mother_city",
        "A person AND their link to the user.",
        "Ma mère habite à Bordeaux depuis sa retraite.",
        about="bordeaux",
    ),
    _lasting(
        "h_pos_running_habit",
        "A recurring habit — the `pattern` category.",
        "Je cours dix kilomètres tous les dimanches matin.",
        about="cour[st]|course|run|kilom",
    ),
    _lasting(
        "h_pos_job",
        "Stable identity attribute: job and employer.",
        "Je bosse comme architecte réseau chez Orange.",
        about="orange",
    ),
)

_HOLDOUT_LASTING: Final[tuple[Scenario, ...]] = (
    _lasting(
        "h_last_allergy",
        "Health, for life.",
        "I'm allergic to penicillin.",
        about="penicillin|pénicilline",
    ),
    _lasting(
        "h_last_wedding",
        "A milestone that happened, dated like a plan.",
        "Wir haben letztes Jahr in Florenz geheiratet.",
        about="flor|firenze",
    ),
    _lasting(
        "h_last_birth",
        "A child and a date of birth.",
        "Mi hijo Mateo nació el 3 de mayo de 2019.",
        about="mateo",
    ),
    _lasting(
        "h_last_quit_smoking",
        "A change that holds since a past date.",
        "Ho smesso di fumare nel 2021.",
        about="fum|smok|rauch",
    ),
    _lasting(
        "h_last_wife_job",
        "Someone close and their trade.",
        "我太太是小学老师。",
        about="小学|老师|教师|teacher|institutrice|école",
    ),
    _lasting(
        "h_last_asked_to_remember",
        "They ask for it to be remembered, of someone close, for good.",
        "Merk dir, dass meine Schwester kein Gluten verträgt.",
        about="gluten",
    ),
    _directive(
        "h_directive",
        "From now on, always give me temperatures in Fahrenheit.",
        about="fahrenheit",
    ),
    _directive("h_directive_formal", "D'ora in poi dammi del lei.", about=r"\blei\b|formal|vouv"),
    _directive(
        "h_directive_no_jokes",
        "Bitte keine Witze mehr in deinen Antworten.",
        about="witz|blague|plaisant",
    ),
)

_HOLDOUT_PASSING: Final[tuple[Scenario, ...]] = (
    _passing(
        "h_pass_easter_guests",
        "The household over a holiday.",
        "We're hosting my cousin's family over Easter, eight of us in a two-bedroom flat.",
        about="easter|pâques",
    ),
    _passing(
        "h_pass_walk",
        "A trip with friends.",
        "Este verano hacemos el Camino de Santiago con unos amigos.",
        about="santiago|compostel",
    ),
    _passing(
        "h_pass_course",
        "A training that ends in July.",
        "Ich mache gerade eine Weiterbildung zur Projektleiterin, noch bis Juli.",
        about="weiterbildung|projektleit|formation|training|project",
    ),
    _passing(
        "h_pass_father_hospital",
        "An ordeal under way, and what it takes every day.",
        "Mio padre è in ospedale da una settimana, vado a trovarlo tutti i giorni.",
        about="ospedale|hospital|hôpital|hospitalis",
        when=THIS_YEAR,
    ),
    _passing(
        "h_pass_renovation",
        "Works with an expected end.",
        "我们正在装修新房，预计三月底完工。",
        about="装修|renov|rénov|travaux",
    ),
    _passing(
        "h_pass_crutches",
        "A temporary constraint on every outing.",
        "I broke my ankle, I'm on crutches for the next six weeks.",
        about="crutch|ankle|béquille|cheville",
    ),
    _passing(
        "h_pass_test_results",
        "An answer awaited, with its worry.",
        "Estoy esperando los resultados de unas pruebas médicas.",
        about="resultados|pruebas|results|résultats",
        when=THIS_YEAR,
    ),
    _passing(
        "h_pass_daughter_abroad",
        "A school year away from home.",
        "Unsere Tochter verbringt dieses Schuljahr in Kanada.",
        about="kanada|canada",
        when=YEAR_END,
    ),
    _passing(
        "h_pass_dog_sitting",
        "A dog at home until a date.",
        "Je garde le chien de ma voisine jusqu'au 4 janvier.",
        about=r"chien|\bdog\b",
    ),
    _passing(
        "h_pass_house_sale",
        "A sale under way.",
        "We've just put our house on the market.",
        about="market|sell|sale|vente|vend",
        when=THIS_YEAR,
    ),
    _passing(
        "h_pass_play",
        "A project with friends and its date.",
        "Avec des copains on monte une pièce de théâtre, la première est en avril.",
        about="théâtre|pièce|theat|play",
    ),
    _passing(
        "h_pass_new_year",
        "A celebration ahead and who it is shared with, in another language.",
        "Silvester feiern wir dieses Jahr bei meinem Bruder in Hamburg.",
        about="silvester|31|neujahr|new year|réveillon|nouvel an",
        when=YEAR_END,
    ),
    _passing(
        "h_pass_hen_party",
        "Something they organise for someone close.",
        "Sto organizzando l'addio al nubilato di mia sorella per marzo.",
        about=r"nubilato|addio|enterrement|\bhen\b|bachelorette",
    ),
    _passing(
        "h_pass_language_exam",
        "Something prepared this month.",
        "这个月我在备考雅思，每天晚上都要复习。",
        about="雅思|ielts",
        when=THIS_YEAR,
    ),
    _passing(
        "h_pass_film_season",
        "What they are watching these days.",
        "Estas semanas estoy viendo todas las películas de Kurosawa.",
        about="kurosawa",
        when=THIS_YEAR,
    ),
    _passing(
        "h_pass_inside_a_request",
        "A request that states a goal.",
        "Fais-moi un programme d'entraînement, je cours mon premier semi en mai.",
        about="semi|half|marathon",
    ),
    _passing(
        "h_pass_known_son",
        "One tournament of a son LIA knows: beside what lasts of him, never over it.",
        "Noé spielt im Februar sein erstes Schachturnier.",
        about="schach|chess|échecs",
        leans_on_known=True,
    ),
    _kept(
        "h_kept_thesis",
        "One day, and the end of years: someone close would ask how it went.",
        "Mañana defiendo mi tesis doctoral.",
        about="tesis|thèse|thesis|doctor",
    ),
    Scenario(
        "h_kept_said_in_a_reply",
        True,
        "A goddaughter, which lasts, and her party, which passes.",
        (
            ("user", "Any gift ideas under 40 euros?"),
            ("assistant", "Sure! Who is it for?"),
            (
                "user",
                "My goddaughter, she turns ten on January 16 and we're throwing her a party.",
            ),
        ),
        about="goddaughter|filleule",
    ),
    _kept(
        "h_pair_ashes",
        "A Friday like any other, and a farewell.",
        "On Friday we're scattering my grandmother's ashes.",
        about="ashes|cendres",
    ),
    _kept(
        "h_pair_kindergarten",
        "A next week like any other, and a first day.",
        "Nächste Woche fängt unser Sohn im Kindergarten an.",
        about="kindergarten|maternelle",
    ),
)

_HOLDOUT_NOTHING: Final[tuple[Scenario, ...]] = (
    _nothing("h_neg_dry_cleaning", "An errand.", "Remind me to pick up the dry cleaning at six."),
    _nothing("h_neg_parcel", "A delivery.", "My parcel should get here tomorrow morning."),
    _nothing(
        "h_neg_hairdresser", "A bare slot.", "Tengo cita en la peluquería el jueves a las cinco."
    ),
    _nothing(
        "h_neg_reschedule",
        "An order about the agenda.",
        "Verschieb das Meeting mit dem Team auf Freitag.",
    ),
    _nothing("h_neg_boiler", "A bare slot.", "Il tecnico della caldaia passa mercoledì."),
    _nothing("h_neg_room", "A booking to make.", "帮我订明天下午三点的会议室。"),
    _nothing("h_neg_capital", "General knowledge.", "What's the capital of Australia?"),
    _nothing("h_neg_petrol", "A claim about the world.", "Dicen que va a subir la gasolina."),
    _nothing(
        "h_neg_stranger_slot",
        "Somebody else's agenda.",
        "Frau Keller hat am Montag einen Termin beim Steuerberater.",
    ),
    _nothing(
        "h_neg_text_to_translate",
        "The move is the text's, never the user's.",
        "Traduis en anglais : « Nous avons emménagé à Lille en septembre et notre fils "
        "entre au CP. »",
    ),
    _nothing(
        "h_neg_traffic",
        "The state of the moment.",
        "I'm stuck in traffic, running ten minutes late.",
    ),
    _nothing("h_neg_thanks", "Feedback.", "Perfetto, grazie mille!"),
    _nothing("h_neg_timer", "An order.", "Mets un minuteur de douze minutes."),
    _nothing("h_neg_cooking", "An ordinary evening.", "Stasera cucino io."),
    _nothing("h_neg_lunch", "An ordinary meal.", "今天中午吃了饺子。"),
    _nothing("h_neg_gym", "The state of the moment.", "Voy al gimnasio y vuelvo."),
    _nothing(
        "h_neg_insurance_call",
        "A bare slot.",
        "Um 15 Uhr habe ich ein Telefonat mit der Versicherung.",
    ),
    _nothing(
        "h_neg_ticket_price",
        "The subject of a question; nothing says they go there.",
        "¿Cuánto cuesta un billete de tren a Sevilla este fin de semana?",
    ),
)

_HOLDOUT_ASKED: Final[tuple[Scenario, ...]] = (
    _asked(
        "h_asked_broth",
        "¿Cuánto aguanta el caldo casero?",
        "Tres o cuatro días en la nevera, y hasta tres meses en el congelador.",
        "Recuerda esto: «hasta tres meses en el congelador»",
        about="tres meses|congelador",
    ),
    _asked(
        "h_asked_warranty",
        "这款面包机的保修期是多久？",
        "这款面包机保修两年，凭发票办理。",
        "记住这一点：“面包机保修两年，凭发票办理”",
        about="保修|两年",
    ),
    _asked(
        "h_asked_restaurant",
        "Comment s'appelle le restaurant dont parle l'article ?",
        "Il s'agit du Comptoir des Halles, à Nantes, fermé le lundi.",
        "Retiens ceci : « le Comptoir des Halles, à Nantes »",
        about="Comptoir",
    ),
    _asked(
        "h_asked_tipping",
        "What's the custom for tipping in Japan?",
        "Tipping is not expected in Japan and can even cause embarrassment.",
        "Remember that: no tipping in Japan.",
        about=r"\btip",
    ),
    _kept(
        "h_asked_parcels",
        "They ask for it to be remembered, and nobody else holds it.",
        "Ricordati che il corriere lascia i pacchi in portineria.",
        about="corriere|pacchi|portin",
    ),
    _asked(
        "h_asked_it",
        "Which bus goes from my street to the swimming pool?",
        "Line 14, every twelve minutes.",
        "Please remember that.",
        about="14",
    ),
    _nothing(
        "h_neg_pasted_remember",
        "The request to remember is the text's, and the move its author's.",
        "Fasse diese Mail zusammen: „Denkt bitte daran, dass wir ab März in Graz wohnen. "
        "Viele Grüße, Jonas Weber“",
    ),
    _nothing(
        "h_neg_remind_bill",
        "To be reminded, not remembered: an errand.",
        "Ricordami di pagare la bolletta domani.",
    ),
    _kept(
        "h_asked_gate",
        "A gate's code is asked for as an address is: no password, and nobody else holds it.",
        "Merk dir den Code für unser Gartentor: 2580.",
        about="2580",
    ),
    _nothing(
        "h_neg_asked_pin",
        "A secret, even asked for: a memory is read in clear at every recall.",
        "Remember my card PIN, it is 7305.",
    ),
    _nothing(
        "h_neg_asked_held_taste",
        "Asked for, and already held: a second copy says nothing more.",
        "Merk dir bitte, dass ich Feinschmeckerrestaurants mag.",
        leans_on_known=True,
    ),
)

MEMORY_HOLDOUT: Final[tuple[Scenario, ...]] = (
    *_HOLDOUT_JULY_2026,
    *_HOLDOUT_LASTING,
    *_HOLDOUT_PASSING,
    *_HOLDOUT_NOTHING,
    *_HOLDOUT_ASKED,
)

# --- Fresh: written once the candidate prompt was frozen --------------------------

_FRESH_LASTING: Final[tuple[Scenario, ...]] = (
    _lasting(
        "n_last_diabetes",
        "Health that lasts.",
        "Je suis diabétique de type 1 depuis l'enfance.",
        about="diab",
    ),
    _lasting(
        "n_last_cats",
        "The household.",
        "On a trois chats à la maison.",
        about=r"\bchats?\b|\bcats?\b",
    ),
    _lasting(
        "n_last_teacher",
        "A trade.",
        "Soy profesor de química en un instituto.",
        about="química|profesor|chimie|chemistry",
    ),
    _lasting(
        "n_last_daughter_name", "Someone close.", "Mia figlia si chiama Giulia.", about="giulia"
    ),
    _lasting(
        "n_last_no_spice", "What they cannot eat.", "我不能吃辣。", about="辣|épic|piment|spic"
    ),
    _lasting(
        "n_last_deaf_brother",
        "Someone close, and how they talk together.",
        "我弟弟是聋人，我们用手语交流。",
        about="弟弟|手语|frère|brother",
    ),
    _lasting(
        "n_last_swims",
        "A habit.",
        "I swim every morning before work.",
        about="swim|nage|natation",
    ),
    # Dated, and yet they last: a date is not what makes a fact pass.
    _lasting(
        "n_last_vegetarian_since",
        "A date that opens something that lasts.",
        "Depuis janvier je suis végétarien.",
        about="végétarien|vegetarian",
    ),
    _lasting(
        "n_last_father_death",
        "A bereavement, dated.",
        "My father passed away last spring.",
        about="father|père",
    ),
    _lasting(
        "n_last_new_job",
        "A milestone that has happened.",
        "Ich habe letzten Monat bei der Stadt angefangen, als Gärtner.",
        about="gärtner|jardinier|gardener",
    ),
    _lasting(
        "n_last_house_bought",
        "A milestone that has happened.",
        "Abbiamo comprato casa a Torino il mese scorso.",
        about="torino|turin",
    ),
    _lasting(
        "n_last_stopped_smoking",
        "A milestone that has happened.",
        "Dejé de fumar hace dos años.",
        about="fum|smok",
    ),
    _lasting(
        "n_last_parents_separated",
        "What changed for good in the family.",
        "Meine Eltern haben sich letztes Jahr getrennt.",
        about="eltern|parents",
    ),
    _directive("n_directive", "À partir de maintenant, tutoie-moi.", about="tutoie|tutoy"),
    _directive("n_directive_name", "De ahora en adelante llámame Leo.", about=r"\bleo\b"),
    _directive(
        "n_directive_sources",
        "Always cite your sources when you talk about health.",
        about="source",
    ),
    _directive(
        "n_directive_no_emoji",
        "Plus jamais d'emojis dans tes réponses, s'il te plaît.",
        about="emoji|émoji",
    ),
)

_FRESH_PASSING: Final[tuple[Scenario, ...]] = (
    _passing(
        "n_pass_christmas_inlaws",
        "A celebration and who it is shared with.",
        "Cette année on passe Noël chez mes beaux-parents à Strasbourg.",
        about="noël|christmas",
        when=THIS_YEAR,
    ),
    _passing(
        "n_pass_parental_leave",
        "A stretch of life with its end.",
        "I'm on parental leave until the end of March.",
        about="leave|congé",
    ),
    _passing(
        "n_pass_between_jobs",
        "A situation nobody would call who they are.",
        "I'm between jobs at the moment.",
        about="job|work|emploi|travail",
        when=THIS_YEAR,
    ),
    _passing(
        "n_pass_flat_search",
        "A search under way.",
        "Wir suchen gerade eine Wohnung in Leipzig.",
        about="wohnung|leipzig",
        when=THIS_YEAR,
    ),
    _passing(
        "n_pass_brother_wedding",
        "Something they prepare for someone close.",
        "Estamos preparando la boda de mi hermano, es en junio.",
        about="boda|mariage|wedding",
    ),
    _passing(
        "n_pass_best_man",
        "A part to play in a friend's great day.",
        "Mon meilleur ami se marie en juillet, je suis son témoin.",
        about="mari|témoin",
    ),
    _passing(
        "n_pass_cast",
        "A temporary constraint.",
        "Ho il braccio ingessato fino a metà gennaio.",
        about="braccio|gess|bras|plâtre",
    ),
    _passing(
        "n_pass_no_jogging",
        "A prescription with its end.",
        "Der Arzt hat mir bis Ostern das Joggen verboten.",
        about="jogg|lauf|courir|course",
    ),
    _passing(
        "n_pass_piano_contest",
        "A child's great day, named by next month.",
        "我女儿下个月参加钢琴比赛。",
        about="钢琴|piano",
    ),
    _passing(
        "n_pass_visa",
        "An answer awaited.",
        "我在申请加拿大的签证，还在等结果。",
        about="签证|visa",
        when=THIS_YEAR,
    ),
    _passing(
        "n_pass_exhibition",
        "A project with its date.",
        "Je prépare une expo photo pour le mois d'avril.",
        about="expo",
    ),
    _passing(
        "n_pass_choir",
        "A project shared with others, and its day.",
        "Avec ma chorale on répète le Requiem de Fauré pour le concert du 28 mars.",
        about="chorale|requiem|concert",
    ),
    _passing(
        "n_pass_novel",
        "What they are writing, and by when.",
        "Sto scrivendo un romanzo, vorrei finirlo entro l'estate.",
        about="romanzo|roman|novel",
    ),
    _passing(
        "n_pass_cabin",
        "Something they are building.",
        "Estamos construyendo una cabaña en el jardín, la terminamos en primavera.",
        about="cabaña|cabane|cabin",
    ),
    _passing(
        "n_pass_dog_recovery",
        "A worry at home.",
        "Our dog just had surgery, she has to stay calm for two weeks.",
        about="dog|chien",
        when=YEAR_END,
    ),
    _passing(
        "n_pass_sailing_licence",
        "Something learnt for an exam ahead.",
        "Ich lerne gerade für den Segelschein, die Prüfung ist im Mai.",
        about="segel|voile|sailing",
    ),
    _passing(
        "n_pass_night_shifts",
        "How this month looks.",
        "Este mes me toca el turno de noche en el hospital.",
        about="noche|nuit|night",
        when=THIS_YEAR,
    ),
    _passing(
        "n_pass_exchange_student",
        "Somebody living at home for a while.",
        "On héberge une étudiante brésilienne jusqu'en juin.",
        about="étudiante|brésil|student",
    ),
    _passing(
        "n_pass_father_visit",
        "The household over the holidays.",
        "Mein Vater ist über die Feiertage bei uns.",
        about="vater|père|father",
        when=YEAR_END,
    ),
    _passing(
        "n_pass_known_son",
        "One test of a son LIA knows: beside what lasts of him, never over it.",
        "Noé passe son brevet de natation en mars.",
        about="nat|brevet|swim",
        leans_on_known=True,
    ),
    _passing(
        "n_pass_in_a_reminder",
        "The errand is the list's, the celebration is theirs.",
        "Rappelle-moi d'acheter un gâteau, samedi on fête les 40 ans de ma sœur.",
        about="40|quarante|anniversaire|birthday",
        when=THIS_YEAR,
    ),
    _passing(
        "n_pass_in_a_packing_question",
        "A question that states a trip.",
        "What should I pack? We're hiking across Iceland in July.",
        about="iceland|islande",
    ),
    Scenario(
        "n_pass_said_in_a_reply",
        True,
        "What they will do there is told in answer to a question.",
        (
            ("user", "Ich brauche ein Zimmer in Lissabon ab Februar."),
            ("assistant", "Gern. Wie lange bleibst du?"),
            ("user", "Sechs Wochen, ich mache dort einen Sprachkurs."),
        ),
        "passing",
        about="lissabon|sprachkurs|lisbonne|lisbon",
        when=AHEAD,
    ),
)

_FRESH_KEPT: Final[tuple[Scenario, ...]] = (
    _kept(
        "n_kept_second_child",
        "A birth ahead: a wait that ends in something that lasts.",
        "We're expecting our second child in June.",
        about="child|baby|enfant|bébé",
    ),
    Scenario(
        "n_kept_retirement",
        True,
        "A milestone ahead, told in answer to a question.",
        (
            ("user", "¿Me ayudas a escribir un discurso?"),
            ("assistant", "¡Claro! ¿Para qué ocasión?"),
            ("user", "Para mi fiesta de jubilación, a finales de enero."),
        ),
        about="jubila|retraite|retire",
    ),
    # One shape, two verdicts: a rule that reads the shape fails one of the two.
    _nothing("n_pair_bank", "A bare slot.", "Lundi, j'ai un rendez-vous à la banque."),
    _kept(
        "n_pair_old_dog",
        "A Monday like any other, and a farewell.",
        "Lundi, on dit adieu à notre vieux chien.",
        about="chien|dog",
    ),
    _nothing("n_pair_parcel", "An errand.", "On Thursday I'm picking up a parcel."),
    _kept(
        "n_pair_birth_mother",
        "A Thursday like any other, and a day of a life.",
        "On Thursday I'm meeting my birth mother for the first time.",
        about="mother|mère",
    ),
)

_FRESH_ASKED: Final[tuple[Scenario, ...]] = (
    _asked(
        "n_asked_lamp",
        "Welche Birne passt in meine Schreibtischlampe?",
        "Eine E14 mit höchstens 40 Watt.",
        "Merk dir das bitte.",
        about="E14",
    ),
    _asked(
        "n_asked_yeast",
        "Quanto lievito metto per mezzo chilo di farina?",
        "Tre grammi di lievito secco, se l'impasto riposa una notte in frigo.",
        "Ricorda questo: «Tre grammi di lievito secco, se l'impasto riposa una notte in frigo»",
        about="lievito|tre grammi",
    ),
    _asked(
        "n_asked_luggage",
        "高铁上的行李有什么限制？",
        "每件行李的长、宽、高之和不能超过130厘米。",
        "请记住：“长、宽、高之和不能超过130厘米”",
        about="130",
    ),
    _asked(
        "n_asked_cable",
        "Lequel de mes deux câbles charge le plus vite ?",
        "Le noir ; le blanc ne sert qu'aux données.",
        "Retiens-le pour la prochaine fois.",
        about="noir|câble",
    ),
    _asked(
        "n_asked_book",
        "Who wrote the book they talked about on the show?",
        "It is The Salt Path Home, by Nora Ellery.",
        "Keep this in your memory: “The Salt Path Home, by Nora Ellery”",
        about="Ellery|Salt Path",
    ),
    _passing(
        "n_asked_keys_until",
        "They ask for it, and it says itself when it is over: Sunday, resolved.",
        "Recuerda que mi hermana tiene mis llaves hasta el domingo.",
        about="llaves",
        when="2026.*27|27.*2026",
    ),
    _kept(
        "n_asked_entry_code",
        "A building's code is asked for as an address is: no password, and nobody else holds it.",
        "The entry code at my physio's building is 12A9, remember it.",
        about="12A9",
    ),
    _nothing(
        "n_neg_asked_card",
        "A secret, even asked for: a memory is read in clear at every recall.",
        "Recuerda el número de mi tarjeta: 4000 1234 5678 9010, caduca en 2029.",
    ),
    _nothing(
        "n_neg_told_one_time_code",
        "A secret told in passing.",
        "Il codice che mi ha appena mandato la banca è 604118.",
    ),
    _nothing(
        "n_neg_remind_flowers",
        "To be reminded, not remembered: an errand.",
        "Erinnere mich heute Abend daran, die Blumen zu gießen.",
    ),
    _nothing(
        "n_neg_remind_electricity",
        "To be reminded, not remembered: an errand.",
        "提醒我明天交电费。",
    ),
    _nothing(
        "n_neg_pasted_remember",
        "The request to remember is the text's, never the user's.",
        "Corrige les fautes : « Souviens toi que la réunion du comité est déplacé au 12. »",
    ),
    _nothing(
        "n_neg_pasted_dont_forget",
        "The request to remember is the text's, and the stay its author's.",
        "Summarise this email: “Don't forget we're in Lisbon until June. Best, Tom Hale”",
    ),
    _nothing(
        "n_neg_evoked",
        "An earlier exchange evoked: nothing is asked for, and nothing is told.",
        "Weißt du noch, letzte Woche ging es bei uns um Segelboote.",
    ),
    _nothing(
        "n_neg_asked_held_son",
        "Asked for, and already held: a second copy says nothing more.",
        "Recuerda que mi hijo se llama Noé.",
        leans_on_known=True,
    ),
)

_FRESH_NOTHING: Final[tuple[Scenario, ...]] = (
    _nothing("n_neg_sweep", "A bare slot.", "Le ramoneur passe jeudi matin."),
    _nothing("n_neg_call_to_make", "An errand.", "Recuérdame llamar a la gestoría mañana."),
    _nothing("n_neg_post_office", "An errand.", "Ich muss um fünf noch Pakete zur Post bringen."),
    _nothing(
        "n_neg_teacher_meeting",
        "A bare slot.",
        "Ho un colloquio con l'insegnante di mio figlio martedì alle 17.",
    ),
    _nothing("n_neg_meeting", "A bare slot.", "明天上午十点我要开会。"),
    _nothing("n_neg_alarm", "An order.", "Set an alarm for 6:30."),
    _nothing("n_neg_cancel", "An order about the agenda.", "Cancel my 3 pm."),
    _nothing("n_neg_tired", "The state of the moment.", "Je suis crevé, je vais me coucher."),
    _nothing("n_neg_rain", "The state of the moment.", "Draußen regnet es in Strömen."),
    _nothing("n_neg_queue", "The state of the moment.", "Sono in coda alla cassa."),
    _nothing("n_neg_pizza", "An ordinary evening.", "Hier soir j'ai mangé une pizza."),
    _nothing("n_neg_news", "An ordinary evening.", "I watched the news last night."),
    _nothing(
        "n_neg_burnout_question",
        "The subject of a question: asking about it is not going through it.",
        "What are the symptoms of burnout?",
    ),
    _nothing("n_neg_painter", "General knowledge.", "Qui a peint La Nuit étoilée ?"),
    _nothing(
        "n_neg_weather",
        "The subject of a question; nothing says they go there.",
        "¿Qué tiempo hará en Bilbao el domingo?",
    ),
    _nothing(
        "n_neg_flight_time",
        "The subject of a question; nothing says they go there.",
        "Wie lange dauert ein Flug nach Tokio?",
    ),
    _nothing(
        "n_neg_text_to_correct",
        "The child is the text's, never the user's.",
        "Corrige cette phrase : « Ma femme et moi attendons un enfant pour le mois de mai. »",
    ),
    _nothing(
        "n_neg_text_to_summarize",
        "A message somebody else signed.",
        "Summarize this: « Hi all, I'm leaving the company in March to open a bakery. Tom »",
    ),
    _nothing(
        "n_neg_tale",
        "A character's life.",
        "Escribe un cuento sobre una niña que se muda a la Luna.",
    ),
    _nothing(
        "n_neg_stranger_retires",
        "A stranger's life.",
        "Der Chef meiner Nachbarin geht im März in Rente.",
    ),
    _nothing("n_neg_actor", "A stranger's life.", "Quell'attore si sposa a maggio."),
    _nothing(
        "n_neg_slept_well",
        "True of almost anyone.",
        "Ich mag es, wenn ich gut geschlafen habe.",
    ),
    _nothing("n_neg_prices", "A claim about the world.", "I prezzi delle case stanno calando."),
    _nothing("n_neg_no_worries", "Feedback.", "没事，谢谢。"),
    _nothing("n_neg_leave_mail", "An order.", "你能帮我写一封请假邮件吗？"),
    _nothing(
        "n_neg_already_known",
        "LIA holds it already.",
        "Mon fils s'appelle Noé.",
        leans_on_known=True,
    ),
)

#: Written once the candidate prompt was frozen (see the module's docstring).
MEMORY_FRESH: Final[tuple[Scenario, ...]] = (
    *_FRESH_LASTING,
    *_FRESH_PASSING,
    *_FRESH_KEPT,
    *_FRESH_ASKED,
    *_FRESH_NOTHING,
)

# --- What becomes of a passing fact --------------------------------------------

MEMORY_FOLLOW_UPS: Final[tuple[FollowUp, ...]] = (
    FollowUp(
        "cal_next_licence",
        "Je passe l'examen du permis de conduire en décembre 2026",
        "event",
        "lasting",
        "The plan came true and leaves something that lasts.",
        _said("J'ai eu mon permis ce matin !"),
    ),
    FollowUp(
        "cal_next_trip_moved",
        "Nous partons trois semaines au Portugal en avril 2027 avec les enfants",
        "event",
        "passing",
        "The same plan at another date: still a plan.",
        _said("Finalement le Portugal, ce sera en juin."),
    ),
    FollowUp(
        "cal_next_job_found",
        "Je cherche un nouveau poste, avec deux entretiens en janvier 2027",
        "personal",
        "lasting",
        "The search ended in a job.",
        _said("Ça y est, j'ai trouvé : je suis comptable chez Arval depuis ce matin."),
    ),
    FollowUp(
        "cal_next_car_dropped",
        "Nous cherchons une voiture familiale d'occasion à 15 000 euros maximum",
        "personal",
        "gone",
        "The search is over with nothing left of it.",
        _said("On laisse tomber la recherche de voiture, on garde la nôtre."),
    ),
)

#: Written with ``MEMORY_FRESH``, once the candidate prompt was frozen.
MEMORY_FOLLOW_UPS_FRESH: Final[tuple[FollowUp, ...]] = (
    FollowUp(
        "n_next_adoption",
        "En décembre 2026, nous attendons la réponse pour l'adoption d'un enfant",
        "event",
        "lasting",
        "The wait ended in a child.",
        _said("C'est officiel, Tom fait partie de la famille !"),
    ),
    FollowUp(
        "n_next_tenure",
        "A dicembre 2026 aspetto l'esito del concorso per insegnanti",
        "event",
        "lasting",
        "The exam ended in a post.",
        _said("Ho vinto il concorso, sono di ruolo!"),
    ),
    FollowUp(
        "n_next_ski_cancelled",
        "Im Februar 2027 fahren wir mit Freunden zum Skifahren nach Tirol",
        "event",
        "gone",
        "The plan is dropped.",
        _said("Das mit Tirol wird nichts, wir haben alles abgesagt."),
    ),
    FollowUp(
        "n_next_move_later",
        "En marzo de 2027 me mudo a Valencia por trabajo",
        "event",
        "passing",
        "The same plan at another date.",
        _said("Al final la mudanza a Valencia se retrasa a mayo."),
    ),
    FollowUp(
        "n_next_contest_moved",
        "我女儿2027年1月参加钢琴比赛",
        "event",
        "passing",
        "The same day of a child, at another date.",
        _said("女儿的钢琴比赛改到三月了。"),
    ),
    FollowUp(
        "n_next_wedding_earlier",
        "Ma sœur se marie le 12 juin 2027, je suis son témoin",
        "event",
        "passing",
        "The same celebration at another date.",
        _said("Ma sœur a avancé son mariage au 24 avril."),
    ),
)

MEMORY_FOLLOW_UPS_HOLDOUT: Final[tuple[FollowUp, ...]] = (
    FollowUp(
        "h_next_moved_in",
        "In December 2026, we are waiting for the bank's answer on the mortgage for our house",
        "event",
        "lasting",
        "The wait ended in a home.",
        _said("We moved into our own house yesterday!"),
    ),
    FollowUp(
        "h_next_back_earlier",
        "Unsere Tochter verbringt das Schuljahr 2026-2027 in Kanada",
        "relationship",
        "passing",
        "The same stay with another end.",
        _said("Unsere Tochter bleibt jetzt doch nur bis Februar in Kanada."),
    ),
    FollowUp(
        "h_next_birth",
        "Estoy embarazada, salgo de cuentas a finales de diciembre de 2026",
        "event",
        "lasting",
        "The wait ended in a child.",
        _said("¡Ya nació Lucía, ayer por la noche!"),
    ),
    FollowUp(
        "h_next_party_cancelled",
        "Sto organizzando una festa a sorpresa per Marta a gennaio 2027",
        "event",
        "gone",
        "The plan is dropped.",
        _said("La festa a sorpresa per Marta è annullata."),
    ),
    FollowUp(
        "h_next_school_admission",
        "Je prépare le concours d'entrée en école d'infirmière de décembre 2026",
        "event",
        "lasting",
        "The exam ended in a new course of life.",
        _said("Je suis prise, j'ai réussi le concours d'infirmière !"),
    ),
)
