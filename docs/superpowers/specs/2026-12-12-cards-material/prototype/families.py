"""The families of LIA's HTML cards, and what proposal A gives each of them."""

import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent

INTRO = (
    "Chaque carte garde le cadre commun de LIA (même contour, mêmes coins, même marge) "
    "et reçoit, <strong>à l'intérieur</strong>, la matière et l'illustration de ce "
    "qu'elle représente. Rien ne bouge au repos, la police reste celle de tes réglages, "
    "et tout tient en CSS et en petites illustrations : iPhone compris."
)

_rendered = {
    **json.loads((HERE / "extra_render.json").read_text(encoding="utf-8")),
    **json.loads((HERE / "extra_render2.json").read_text(encoding="utf-8")),
}

EXTRA_HTML: dict[str, str] = {
    "sms": _rendered["sms"],
    # The news card has no family class yet: proposal A gives it one.
    "news": _rendered["news"].replace('class="lia-card "', 'class="lia-card lia-news"', 1),
    "draft": _rendered["draft"],
}


def _weather_states(markup: str) -> str:
    """The sunny reference card, then the same card under rain and at night."""
    rain = (
        markup.replace("lia-weather--sunny", "lia-weather--rainy")
        .replace(">light_mode<", ">rainy<")
        .replace("18°C", "11°C")
        .replace("Ciel dégagé", "Pluie modérée")
        .replace("Aujourd&#x27;hui", "Demain")
    )
    night = (
        markup.replace("lia-weather--sunny", "lia-weather--clear-night")
        .replace(">light_mode<", ">bedtime<")
        .replace("18°C", "9°C")
        .replace("Ciel dégagé", "Nuit claire")
        .replace("Aujourd&#x27;hui", "Ce soir")
    )
    return markup + rain + night


def _research(markup: str) -> str:
    """The reference research card, with words a person would read."""
    paragraph = (
        "Le Jardin des Saveurs est un restaurant de la Croix-Rousse, installé dans "
        "une ancienne serre. Sa carte suit le marché du matin et change chaque semaine ; "
        "la salle donne sur un jardin où sont cultivées les herbes de la cuisine."
    )
    markup = re.sub(r"(?:Article paragraph\.\s*)+", paragraph + " ", markup)
    for old, new in (
        ("Received article", "Jardin des Saveurs"),
        ("RECEIVED_QUESTION", "Quels sont les horaires du Jardin des Saveurs ?"),
        ("A received fact", "Ouvert du mardi au samedi, de 12 h à 14 h et de 19 h à 22 h"),
        ("Combined fact", "Fermé le dimanche et le lundi ; réservation conseillée le samedi soir"),
        ('lia-card-top__title">Research<', 'lia-card-top__title">Horaires du restaurant<'),
        ("Last supplied section", "Histoire"),
    ):
        markup = markup.replace(old, new)
    return markup


def _mcp(markup: str) -> str:
    return markup.replace("Received MCP item", "Réservation n° 4821").replace(
        "Actual MCP server", "Réservations du restaurant"
    )


FAMILIES: list[dict] = [
    {
        "key": "mail", "short": "Mail", "title": "Mail", "cases": ["emails"],
        "entity": "Un message reçu : une lettre arrivée par la poste.",
        "material": "Papier à lettre vergé : fines lignes serrées et lignes de chaîne espacées, à peine visibles, sur un ivoire léger.",
        "illustration": "L'enveloppe existante reçoit un timbre dentelé et le cachet qui l'oblitère.",
        "kept": "Expéditeur, objet, puces d'état, pièces jointes et extrait restent à leur place.",
    },
    {
        "key": "sms", "short": "SMS", "title": "SMS", "extra": ["sms"],
        "entity": "Un SMS reçu : une bulle sur l'écran d'un téléphone.",
        "material": "Le fond lisse d'une messagerie, légèrement teinté de bleu.",
        "illustration": "La bulle reçue que l'application dessine déjà, pointe comprise, prend le bleu d'une messagerie.",
        "kept": "Le nom, le numéro et le texte exact du message.",
    },
    {
        "key": "rdv", "short": "Rendez-vous", "title": "Rendez-vous", "cases": ["events"],
        "entity": "Un événement d'agenda : une page de semainier.",
        "material": "Papier d'agenda : les lignes bleutées sont celles des rangées, jamais tirées au hasard sous le texte.",
        "illustration": "La reliure à spirale, ses trous découpés dans la page ; chaque rangée (horaire, participants) repose sur sa ligne ; l'éphéméride existant prend un bandeau violet pour le jour.",
        "kept": "Horaire, réponses, participants et plis gardent leur ordre et leurs puces.",
    },
    {
        "key": "agenda", "short": "Agenda", "title": "Agenda", "cases": ["calendars"],
        "entity": "Un agenda du compte : la couverture d'un carnet.",
        "material": "La couverture colorée devient une toile de reliure au grain croisé.",
        "illustration": "Un élastique de fermeture et un signet qui dépasse sous la couverture.",
        "kept": "Le nom de l'agenda, son fuseau, son accès et sa description.",
    },
    {
        "key": "contact", "short": "Contact", "title": "Contact", "cases": ["contacts"],
        "entity": "Une personne : la fiche d'un répertoire rotatif.",
        "material": "Bristol grainé ; le bloc des coordonnées est ligné comme une fiche.",
        "illustration": "Le portrait devient une photo d'identité tenue par quatre coins photo (l'arc actuel faisait pierre tombale) ; les deux encoches d'une fiche rotative sont découpées au bas de la carte ; chaque coordonnée repose sur sa ligne.",
        "kept": "Portrait, nom, organisation, coordonnées et actions.",
    },
    {
        "key": "tache", "short": "Tâche", "title": "Tâche", "cases": ["tasks"],
        "entity": "Une tâche et ses étapes : une page de bloc-notes.",
        "material": "Papier quadrillé 5 mm, très pâle.",
        "illustration": "La micro-perforation d'une feuille détachée, découpée le long du bord haut.",
        "kept": "Cases à cocher, barre d'avancement, étapes et échéance.",
    },
    {
        "key": "rappel", "short": "Rappel", "title": "Rappel", "cases": ["reminders"],
        "entity": "Un rappel : un pense-bête collé.",
        "material": "Papier de pense-bête : jaune pâle le jour, ambre éteint la nuit.",
        "illustration": "Un morceau de ruban adhésif tient la note en haut.",
        "kept": "Les mots du rappel, son heure, sa récurrence et le signet.",
    },
    {
        "key": "ticket", "short": "Ticket", "title": "Ticket", "cases": ["tickets"],
        "entity": "Un ticket du tableau de travail : une fiche bristol punaisée.",
        "material": "Fiche lignée, filet rouge sous l'en-tête comme une fiche de bureau.",
        "illustration": "Une punaise en haut de la fiche ; chaque rangée repose sur sa ligne.",
        "kept": "Statut, priorité, responsable et échéance.",
    },
    {
        "key": "lumieres", "short": "Lumières", "title": "Lumières", "cases": ["hues"],
        "entity": "Une lampe de la maison : un coin de pièce.",
        "material": "La scène devient un mur dans la pénombre.",
        "illustration": "Sous l'abat-jour, un cône de lumière chaude quand la lampe est allumée ; rien quand elle est éteinte.",
        "kept": "L'état de la lampe, son intensité et sa jauge.",
    },
    {
        "key": "meteo", "short": "Météo", "title": "Météo", "cases": ["weathers", "weather_details"], "pick": None,
        "entity": "Le temps qu'il fait : un morceau de ciel.",
        "material": "Le haut de la carte devient le ciel du moment, en dégradé : bleu par beau temps, gris sous la pluie, nuit étoilée le soir.",
        "illustration": "Une scène pour chacun des 28 états que LIA émet (soleil, éclaircies, nuages, pluie, orage, neige, brume, vent, nuit), reprise des illustrations de ciel de l'avatar ; un état inconnu garde un ciel neutre et son icône.",
        "kept": "Lieu, température, description, relevés, qualité de l'air et pollen. Les cartes « pluie » et « nuit » sont des démonstrations ; le sélecteur ci-dessous essaie tous les états sur la première.", "tool": "sky",
    },
    {
        "key": "itineraire", "short": "Itinéraire", "title": "Itinéraire", "cases": ["routes", "route_details"],
        "entity": "Un trajet : une carte routière dépliée.",
        "material": "Papier de carte : lignes de niveau très pâles et deux plis de pliage.",
        "illustration": "Départ et arrivée reliés par un tracé pointillé.",
        "kept": "Durée, distance, horaires, étapes et la carte fournie.",
    },
    {
        "key": "lieu", "short": "Lieu", "title": "Lieu", "cases": ["places", "gallery"],
        "entity": "Un endroit : une carte postale.",
        "material": "Carton crème de carte postale ; la photo, quand il y en a une, prend la marge blanche d'un recto.",
        "illustration": "Un timbre et son cachet dans le coin haut.",
        "kept": "Photo entière, catégorie, note, horaires, adresse et avis.",
    },
    {
        "key": "adresse", "short": "Adresse", "title": "Adresse", "cases": ["locations"],
        "entity": "Une adresse : une enveloppe kraft.",
        "material": "Papier kraft aux fibres visibles.",
        "illustration": "Le liseré « par avion » déjà présent, et une fenêtre d'enveloppe autour du nom du lieu.",
        "kept": "Plan, Street View, adresse, pays et coordonnées.",
    },
    {
        "key": "fichier", "short": "Fichier", "title": "Fichier", "cases": ["files"],
        "entity": "Un document : une chemise cartonnée.",
        "material": "Carton de chemise, teinte manille, fibres visibles.",
        "illustration": "L'onglet de la chemise porte les puces ; un trombone pince le coin.",
        "kept": "Nom, type, taille, partage et actions.",
    },
    {
        "key": "recherche", "short": "Recherche", "title": "Recherche", "cases": ["research_details"], "pick": "research",
        "entity": "Des sources consultées : une page d'encyclopédie et un carnet de recherche.",
        "material": "Papier d'encyclopédie pour l'article, papier de carnet pour la synthèse.",
        "illustration": "Une lettrine au premier paragraphe de l'article, un double filet sous les titres ; la synthèse sur papier pointé.",
        "kept": "Texte, citations, sources, sections et liens.",
    },
    {
        "key": "actu", "short": "Actualité", "title": "Actualité", "extra": ["news"],
        "entity": "Un article de presse : une coupure de journal.",
        "material": "Papier journal, grain plus marqué, gris chaud.",
        "illustration": "Un double filet de une sous le titre.",
        "kept": "Titre, date et source. (La carte reçoit une classe de famille, lia-news.)",
    },
    {
        "key": "mcp", "short": "Reçu", "title": "Reçu d'application", "cases": ["mcp_details"], "pick": "mcp",
        "entity": "Ce qu'une application a répondu : un ticket de caisse.",
        "material": "Papier thermique, blanc froid.",
        "illustration": "Un code-barres décoratif dans l'en-tête, sous le filet pointillé déjà présent.",
        "kept": "Serveur, méthode appelée et résultat replié.",
    },
    {
        "key": "tv", "short": "TV", "title": "Émission TV", "cases": ["broadcasts"],
        "entity": "Une émission : une page de magazine de programmes.",
        "material": "Papier glacé, reflet très doux.",
        "illustration": "L'image dans l'écran d'un téléviseur, avec son pied.",
        "kept": "Chaîne, horaire, durée, image entière et générique.",
    },
    {
        "key": "film", "short": "Film", "title": "Film", "cases": ["films"],
        "entity": "Un film : un billet de cinéma.",
        "material": "Papier de billet, guillochis très pâle.",
        "illustration": "La ligne pointillée du talon, entre l'affiche et les informations.",
        "kept": "Affiche entière, sortie, note, diffusions et générique.",
    },
    {
        "key": "confirmation", "short": "Confirmation", "title": "Confirmation", "extra": ["draft"],
        "entity": "Un acte à valider : un formulaire en double, avant tampon.",
        "material": "Papier carbone bleuté pour la feuille du brouillon.",
        "illustration": "Un tampon rond, encre de la couleur du compte, dans le coin de l'en-tête.",
        "kept": "Destinataire, objet, message et boutons de confirmation.",
    },
]

_PICKS = {"research": _research, "mcp": _mcp}
for _family in FAMILIES:
    if _family["key"] == "meteo":
        _family["pick_case"] = {"weathers": _weather_states}
    elif isinstance(_family.get("pick"), str):
        _family["pick_case"] = {case: _PICKS[_family["pick"]] for case in _family["cases"]}
    _family.pop("pick", None)
