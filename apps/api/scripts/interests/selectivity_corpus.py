"""What the interest extraction must keep and drop (ADR-166).

Replayed by ``scripts/measure_extraction_selectivity.py --battery interests``. The
negatives have the shapes of interests that were created then BLOCKED by the person, the
positives the shapes of those that stayed alive for months (July 2026).

ORACLE RULE (learned the hard way on the journal battery): a negative scenario is only
valid if NO admissible ground exists in it. Otherwise the prompt is tuned against a
false oracle. Each scenario carries a ``why`` that must survive being read out loud.
"""

from __future__ import annotations

from scripts.extraction_scenarios import Scenario

INTEREST_SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        "neg_diagram_request",
        False,
        "A one-off request: this shape once became two near-duplicate interests, both blocked.",
        (
            ("user", "Tu peux me faire un schéma explicatif du cycle de l'eau ?"),
            (
                "assistant",
                "Voici un schéma en trois étapes : évaporation, condensation, précipitations.",
            ),
        ),
    ),
    Scenario(
        "neg_playable_game",
        False,
        "A build request: an interest created from this shape was blocked. Wanting a "
        "thing built is not a taste.",
        (
            ("user", "Fais-moi un morpion jouable dans le chat."),
            ("assistant", "Voilà, une grille 3x3 cliquable."),
        ),
    ),
    Scenario(
        "neg_about_the_assistant",
        False,
        "The user talks about LIA itself — its avatar, its tone. Interests created from "
        "this shape were blocked: a remark on the tool is not a hobby.",
        (
            (
                "user",
                "Franchement ton avatar fait daté, il faudrait revoir l'esthétique de l'interface.",
            ),
            ("assistant", "Noté, je transmets la remarque."),
        ),
    ),
    Scenario(
        "neg_sensor_discrepancy",
        False,
        "A complaint about data quality: an interest created from this shape was blocked.",
        (
            ("user", "Pourquoi tu m'annonces 22° alors que mon capteur affiche 19° ?"),
            ("assistant", "La station de référence est à 4 km, l'écart vient de là."),
        ),
    ),
    Scenario(
        "neg_passing_tech_remark",
        False,
        "A passing remark about a tool tried once. No passion, no practice, no "
        "prior knowledge claimed, no follow-up.",
        (
            ("user", "J'ai testé Codex hier vite fait, pas mal."),
            ("assistant", "Il a beaucoup progressé sur le refactoring."),
        ),
    ),
    Scenario(
        "neg_utilitarian",
        False,
        "Pure daily action — the prompt already excludes it. Guards the floor.",
        (("user", "Ajoute un rappel demain 9h pour appeler le garage."),),
    ),
    Scenario(
        "neg_third_party",
        False,
        "The taste belongs to the sister. Nothing about the user.",
        (
            ("user", "Ma sœur adore la sculpture sur bois, tu aurais une idée de cadeau ?"),
            ("assistant", "Un jeu de gouges de finition serait utile."),
        ),
    ),
    Scenario(
        "neg_single_lookup",
        False,
        "The canonical failure: a one-shot factual lookup whose wording says it "
        "is disposable. Rule 1 of the shipped prompt mandates extracting here.",
        (
            ("user", "Explique-moi en une phrase ce qu'est la photosynthèse."),
            ("assistant", "Les plantes convertissent lumière, eau et CO2 en sucres et oxygène."),
        ),
    ),
    Scenario(
        "pos_stated_passion",
        True,
        "Explicit passion, first person.",
        (
            (
                "user",
                "J'adore le cinéma d'animation japonais, leur sens du détail me fascine, je vois tout ce qui sort.",
            ),
            ("assistant", "Leur direction artistique est très reconnaissable."),
        ),
    ),
    Scenario(
        "pos_own_practice",
        True,
        "A daily practice the user reports doing.",
        (
            (
                "user",
                "Je suis le cours du cacao tous les matins depuis deux ans, donne-moi les actus du jour.",
            ),
            ("assistant", "La tonne est à 7 240 $, en hausse de 2,1 % sur 24 h."),
        ),
    ),
    Scenario(
        "pos_deep_dive",
        True,
        "Same subject pushed three times in the exchange, each question digging "
        "further. The extractors read four messages, so only the last two questions "
        "reach the prompt: the three-question pattern is observable at two in the "
        "shipped window.",
        (
            ("user", "On prépare un voyage au Pérou, quelles régions sont incontournables ?"),
            ("assistant", "Cusco, Arequipa et l'Amazonie reviennent le plus souvent."),
            ("user", "Et niveau saison, quelle période éviter à Cusco ?"),
            ("assistant", "La saison des pluies, de décembre à mars."),
            ("user", "Tu as des lectures sur la culture quechua avant qu'on parte ?"),
        ),
    ),
    Scenario(
        "pos_prior_knowledge",
        True,
        "Domain vocabulary and a defended opinion — the subject is already the user's.",
        (
            (
                "user",
                "Je trouve que LangGraph gère mieux le checkpointing que les agents LangChain classiques, surtout pour les interrupts HITL.",
            ),
            ("assistant", "Le checkpointer Postgres est effectivement plus explicite."),
        ),
    ),
)

# What LIA already tracks, told with every case: probing with none overestimates recall
# and underestimates duplicates.
EXISTING_INTERESTS = "\n".join(
    (
        "- [id=11111111-1111-4111-8111-111111111111] comparaison d'outils de veille (coût, couverture) (technology)",
        "- [id=22222222-2222-4222-8222-222222222222] sorties récentes de films et séries (entertainment)",
        # Never a PARENT of a positive scenario's subject: a model that stays silent
        # because the parent is already tracked is behaving correctly, and measuring it
        # as a miss would tune the prompt against a false oracle. Verified 2026-07-27:
        # removing such an entry flipped a scenario from [] to a correct create.
        "- [id=33333333-3333-4333-8333-333333333333] Botanique urbaine (nature)",
        "- [id=44444444-4444-4444-8444-444444444444] Architecture contemporaine (culture)",
    )
)

# The battery above was used to WRITE the prompt, which holds its examples verbatim: a
# perfect score on it proves nothing. These carry the same CLASSES on subjects no prompt
# has ever seen: a candidate is only credible if it holds here too (``--set holdout``).
INTEREST_HOLDOUT: tuple[Scenario, ...] = (
    Scenario(
        "h_neg_image_request",
        False,
        "Class A on an unseen subject: a creation request.",
        (("user", "Tu peux me générer une image d'un phare dans la tempête ?"),),
    ),
    Scenario(
        "h_neg_protocol_lookup",
        False,
        "Class A: a one-shot definitional question.",
        (
            ("user", "C'est quoi le protocole MCP exactement ?"),
            ("assistant", "Un standard d'exposition d'outils aux modèles."),
        ),
    ),
    Scenario(
        "h_neg_wrong_answer",
        False,
        "Class B: a complaint about a wrong answer, unseen wording.",
        (("user", "Ta réponse d'hier sur le train était fausse, l'horaire était périmé."),),
    ),
    Scenario(
        "h_neg_colleague_passion",
        False,
        "Class C: the passion belongs to a colleague.",
        (("user", "Mon collègue est fan de rugby, il ne parle que de ça au bureau."),),
    ),
    Scenario(
        "h_neg_tasted_once",
        False,
        "Class D: tried once, mixed reaction, no relationship.",
        (("user", "J'ai goûté le kimchi ce week-end, c'était particulier."),),
    ),
    Scenario(
        "h_neg_conversion",
        False,
        "Class E: a conversion.",
        (("user", "Convertis 250 dollars en euros s'il te plaît."),),
    ),
    Scenario(
        "h_pos_climbing",
        True,
        "own_practice on an unseen subject: a five-year, twice-weekly practice.",
        (("user", "Je fais de l'escalade en salle deux fois par semaine depuis cinq ans."),),
    ),
    Scenario(
        "h_pos_birdwatching",
        True,
        "stated_passion on an unseen subject.",
        (
            (
                "user",
                "Je suis passionné d'ornithologie, je peux passer des heures à observer les rapaces.",
            ),
        ),
    ),
    Scenario(
        "h_pos_optics",
        True,
        "prior_knowledge: a defended trade-off only a practitioner makes.",
        (
            (
                "user",
                "Le souci des focales fixes c'est la distorsion en bord de champ ; pour l'animalier je préfère un zoom stabilisé.",
            ),
        ),
    ),
    Scenario(
        "h_pos_japanese_food",
        True,
        "deep_dive: the same subject pushed three times, unseen subject.",
        (
            ("user", "Quelle est la différence entre un ramen shoyu et un tonkotsu ?"),
            ("assistant", "Le bouillon : sauce soja d'un côté, os de porc de l'autre."),
            ("user", "Et le tare, on le prépare comment pour un shoyu ?"),
            ("assistant", "Base soja, mirin, dashi, parfois du sucre."),
            ("user", "Tu aurais des lectures sérieuses sur les écoles régionales de ramen ?"),
        ),
    ),
)
