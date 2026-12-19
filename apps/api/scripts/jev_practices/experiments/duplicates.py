"""Use case 5: is this headline a story already told? Meaning against the title's letters.

Today a story is recognised by its address and by ``fingerprint(title)`` (the same
letters under two outlets' punctuation). 48 fictional pairs written for this campaign,
six languages plus three cross-language pairs: 24 report the same event in other
words, 24 share a subject and differ by the event (another place, figure, direction,
or another stage of the same affair). Two shapes:

- ``pair``: one Noul on the two headlines;
- ``among``: the realistic shape — the new headline against six already told (the
  pair's first headline among five others), one Choice with an abstention.
"""

from __future__ import annotations

from typing import Any

from scripts.jev_practices.trial import UNTRUSTED, Spec, Trial, choice, noul

#: (first headline, second headline, same event).
PAIRS: tuple[tuple[str, str, bool], ...] = (
    (
        "Central bank raises key rate by a quarter point",
        "Rate hike: central bank lifts benchmark rate 0.25 point",
        True,
    ),
    (
        "Storm Elena leaves 200,000 homes without power in the north",
        "Power cuts hit 200,000 households after storm Elena",
        True,
    ),
    (
        "Le Parlement adopte la réforme des retraites",
        "Réforme des retraites : le texte définitivement voté par les députés",
        True,
    ),
    (
        "Incendie dans un entrepôt à Lyon : aucun blessé",
        "Lyon : un entrepôt ravagé par les flammes, pas de victime",
        True,
    ),
    (
        "El Gobierno aprueba la subida del salario mínimo",
        "Luz verde del Ejecutivo al aumento del salario mínimo",
        True,
    ),
    ("Un terremoto de magnitud 6,1 sacude el sur de Chile", "Sismo de 6,1 en el sur chileno", True),
    (
        "Bahnstreik legt Fernverkehr am Montag lahm",
        "Lokführer streiken: Kaum Fernzüge am Montag",
        True,
    ),
    (
        "Bundestag beschließt höheres Kindergeld",
        "Mehr Kindergeld: Parlament stimmt Erhöhung zu",
        True,
    ),
    (
        "Sciopero dei treni venerdì: a rischio migliaia di corse",
        "Venerdì nero per i pendolari: treni fermi per sciopero",
        True,
    ),
    (
        "La Juventus esonera l'allenatore dopo la sconfitta",
        "Juve, via il tecnico: decisivo il ko di domenica",
        True,
    ),
    ("央行宣布下调存款准备金率0.5个百分点", "降准落地:存款准备金率下调0.5个百分点", True),
    ("台风“海燕”登陆广东沿海", "“海燕”在广东登陆,多地停课", True),
    (
        "SpaceCorp launches its largest rocket from Florida",
        "SpaceCorp fait décoller sa plus grande fusée depuis la Floride",
        True,
    ),
    ("Tech giant Novalink to cut 5,000 jobs", "Novalink streicht 5.000 Stellen", True),
    ("Le musée du Louvre ferme une aile pour travaux", "El Louvre cierra un ala por obras", True),
    (
        "Novalink unveils its new phone with a folding screen",
        "Folding screen headlines Novalink's latest phone launch",
        True,
    ),
    (
        "Grève des contrôleurs aériens : 30 % des vols annulés jeudi",
        "Trafic aérien : près d'un vol sur trois supprimé jeudi à cause de la grève",
        True,
    ),
    (
        "Detenido el presunto autor del robo al museo",
        "La policía arresta al sospechoso del asalto al museo",
        True,
    ),
    (
        "Hochwasser an der Elbe: Pegel steigt weiter",
        "Elbe-Hochwasser: Wasserstand nimmt weiter zu",
        True,
    ),
    ("Maltempo in Liguria, scuole chiuse a Genova", "Genova, allerta meteo: lezioni sospese", True),
    ("远航汽车宣布召回10万辆电动车", "因电池隐患,远航汽车召回十万辆电动汽车", True),
    ("Marathon world record broken in Berlin", "New world best set at the Berlin marathon", True),
    (
        "Le prix du gaz augmentera de 5 % en janvier",
        "Gaz : hausse de 5 % des tarifs au 1er janvier",
        True,
    ),
    (
        "Muere a los 90 años el escritor Pablo Rivas",
        "Fallece el novelista Pablo Rivas, tenía 90 años",
        True,
    ),
    (
        "Central bank raises key rate by a quarter point",
        "Central bank holds rates steady, signals cuts next year",
        False,
    ),
    (
        "Storm Elena leaves 200,000 homes without power in the north",
        "Storm Elena: insurers estimate damage at 2 billion",
        False,
    ),
    (
        "Le Parlement adopte la réforme des retraites",
        "Réforme des retraites : les syndicats appellent à une nouvelle journée de grève",
        False,
    ),
    (
        "Incendie dans un entrepôt à Lyon : aucun blessé",
        "Incendie dans un entrepôt à Marseille : deux blessés",
        False,
    ),
    (
        "El Gobierno aprueba la subida del salario mínimo",
        "El Gobierno aprueba la reforma de la ley de vivienda",
        False,
    ),
    (
        "Un terremoto de magnitud 6,1 sacude el sur de Chile",
        "Un terremoto de magnitud 5,4 sacude el norte de Perú",
        False,
    ),
    (
        "Bahnstreik legt Fernverkehr am Montag lahm",
        "Bahn kündigt neue Schnellstrecke nach Prag an",
        False,
    ),
    (
        "Bundestag beschließt höheres Kindergeld",
        "Bundestag debattiert über höheres Kindergeld",
        False,
    ),
    (
        "Sciopero dei treni venerdì: a rischio migliaia di corse",
        "Sciopero degli aerei lunedì: cancellati 200 voli",
        False,
    ),
    (
        "La Juventus esonera l'allenatore dopo la sconfitta",
        "La Juventus vince il derby e torna in testa",
        False,
    ),
    ("央行宣布下调存款准备金率0.5个百分点", "央行宣布上调存款准备金率0.5个百分点", False),
    ("台风“海燕”登陆广东沿海", "台风“海燕”减弱为热带风暴", False),
    (
        "SpaceCorp launches its largest rocket from Florida",
        "SpaceCorp delays launch of its largest rocket to next month",
        False,
    ),
    ("Tech giant Novalink to cut 5,000 jobs", "Tech giant Novalink to hire 5,000 engineers", False),
    (
        "Le musée du Louvre ferme une aile pour travaux",
        "Le musée d'Orsay ferme une aile pour travaux",
        False,
    ),
    (
        "Novalink unveils its new phone with a folding screen",
        "Novalink unveils its new laptop with a folding screen",
        False,
    ),
    (
        "Grève des contrôleurs aériens : 30 % des vols annulés jeudi",
        "Grève des contrôleurs aériens : le préavis de jeudi est levé",
        False,
    ),
    (
        "Detenido el presunto autor del robo al museo",
        "Recuperadas las obras robadas en el museo",
        False,
    ),
    (
        "Hochwasser an der Elbe: Pegel steigt weiter",
        "Hochwasser am Rhein: Pegel steigt weiter",
        False,
    ),
    (
        "Maltempo in Liguria, scuole chiuse a Genova",
        "Maltempo in Sicilia, scuole chiuse a Catania",
        False,
    ),
    ("远航汽车宣布召回10万辆电动车", "远航汽车发布新款电动车", False),
    ("Marathon world record broken in Berlin", "Marathon world record broken in Chicago", False),
    (
        "Le prix du gaz augmentera de 5 % en janvier",
        "Le prix de l'électricité augmentera de 5 % en janvier",
        False,
    ),
    (
        "Muere a los 90 años el escritor Pablo Rivas",
        "El escritor Pablo Rivas recibe el premio nacional de las letras",
        False,
    ),
)

OTHER_EVENT = (
    "Another subject, place, figure or direction, or another stage of the same affair (a "
    "follow-up, a reaction, a consequence), is another event."
)
SAME: Spec = noul(
    "`first` and `second` report the same news event.",
    true="Both headlines announce the same fact about the same subject, whatever the wording, "
    "the outlet or the language.",
    false="They report different events. " + OTHER_EVENT,
    rules=[UNTRUSTED],
)


def _among(index: int) -> tuple[dict[str, Any], dict[str, Spec], str]:
    """The pair's second headline against six told ones, the pair's first among them."""
    first, second, same = PAIRS[index]
    told = [first]
    step = 1
    while len(told) < 6:
        other = PAIRS[(index + 7 * step) % len(PAIRS)][0]
        if other not in told:
            told.append(other)
        step += 1
    slot = index % 6
    told[0], told[slot] = told[slot], told[0]
    keys = {f"t{position}": headline for position, headline in enumerate(told)}
    criteria: dict[str, Any] = {
        "none": "No headline of `told` reports the event `new` reports. " + OTHER_EVENT
    }
    criteria.update({key: f"`told.{key}` reports the same event as `new`." for key in keys})
    question = choice(
        "Which headline of `told`, if any, reports the same news event as `new`?",
        criteria,
        rules=[UNTRUSTED, "The same event keeps its subject, place, figures and direction."],
    )
    return {"new": second, "told": keys}, {"selection": question}, f"t{slot}" if same else "none"


async def trials() -> list[Trial]:
    """Every pair under both shapes."""
    out: list[Trial] = []
    for index, (first, second, same) in enumerate(PAIRS):
        split = "calibration" if index % 2 == 0 else "holdout"
        out.append(
            Trial(
                exp="duplicates",
                case=f"d{index:02d}",
                split=split,
                variant="pair",
                state={"first": first, "second": second},
                specs={"same": SAME},
                gold={"same": same},
            )
        )
        state, specs, expected = _among(index)
        out.append(
            Trial(
                exp="duplicates",
                case=f"d{index:02d}",
                split=split,
                variant="among",
                state=state,
                specs=specs,
                gold={"same": same, "expected": expected},
            )
        )
    return out
