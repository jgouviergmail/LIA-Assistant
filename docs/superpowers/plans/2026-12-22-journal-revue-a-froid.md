# Journal : la revue à froid de la consolidation (lot J9)

Plan d'exécution du lot J9 du programme de veille (chantier IV, « journal et pensées
transverses »). Décision du propriétaire : DEC-028 du 22/12/2026. Décisions
d'architecture : [ADR-079](../../architecture/ADR-079-Stratified-Journal-Consciousness.md),
amendement du 22/12/2026. Référence technique : [JOURNALS.md](../../technical/JOURNALS.md).

## Demande

La consolidation doit :

1. rattraper ce que les tours ont manqué, par une analyse macro du déroulé de plusieurs
   échanges, dans une ou plusieurs discussions ;
2. fusionner, dédoublonner et promouvoir quand c'est pertinent — la promotion reste
   justifiée, réfléchie et sélective.

## Constats de départ

| Constat | Mesure |
|---|---|
| Le bloc d'historique demandait des « missed insights » et aucune étape ne disait quoi écrire | lecture du prompt |
| Laissée à elle-même, la consolidation écrit des DIRECTIVES sans rien citer | 1 passage réel sur un corpus inventé : 3 créations en L1, 0 citée, 1 tirée d'un piège |
| En production, elle a créé 17 directives et 2 motifs depuis avril, aucune observation | comptage en lecture seule |
| Aucune règle de production n'est en confiance « haute » alors que 6 portent 2 preuves certifiées ou plus | comptage en lecture seule ; cause : la confiance n'est accordée que sur demande du modèle |

## Ce qui est construit

### A. Une trouvaille est une observation qui cite ses lignes

| Étape | Fichiers |
|---|---|
| Fenêtre de revue et refus d'une note | `apps/api/src/domains/journals/cold_review.py` (neuf) |
| Champ `observed_in`, observation classée L0 par construction, création fondée ou rejetée | `apps/api/src/domains/journals/consolidation_output.py` |
| Admission des lignes citées, plafond par passage, synthèse sans règle connue refusée | `apps/api/src/domains/journals/maintenance_actions.py` |
| Marque `(new)` dans le bloc, lignes de la personne seulement | `apps/api/src/domains/journals/conversation_sources.py`, `recurrence.py` |
| Borne haute de la période lue (`until`) | `apps/api/src/domains/conversations/exchange_period.py` |
| Branchement : fenêtre, borne, plafond, étape du prompt | `apps/api/src/domains/journals/consolidation_service.py`, `prompt_builders.py` |
| Étape « STEP 4b », règle 4 des sorties, consigne du bloc | `apps/api/src/domains/agents/prompts/v1/journal_cold_review_step.txt` (neuf), `journal_consolidation_prompt.txt`, `journal_portrait_source_lines.txt`, `journal_consolidation_lines.txt`, `prompt_loader.py` |
| Une observation seule ne doit pas un second passage au portrait | `apps/api/src/domains/journals/consolidation_settlement.py` |
| Réglage `JOURNAL_CONSOLIDATION_OBSERVATIONS_MAX` | `apps/api/src/core/constants.py`, `apps/api/src/core/config/journals.py`, gabarits et fichiers d'environnement |

### B. La confiance suit les preuves certifiées

| Étape | Fichiers |
|---|---|
| Une confirmation qui ne nomme aucune confiance prend celle que ses preuves portent | `apps/api/src/domains/journals/evidence.py`, `constants.py` |
| Le prompt dit ce que le code fait | `journal_consolidation_prompt.txt` (étape 4) |

### C. Une observation n'est promue que sur une preuve enregistrée

Décidé par le propriétaire le 22/12/2026 après la première mesure (ADR-079, amendement
(b)).

| Étape | Fichiers |
|---|---|
| La promotion d'une observation en directive demande une confirmation certifiée de ses mots courants, ou la correction de la personne ; sinon elle est retenue | `apps/api/src/domains/journals/maintenance_actions.py`, `constants.py` |
| Les confirmations certifiées, lues une fois par passage | `apps/api/src/domains/journals/evidence.py` |
| Branchement dans le passage et son règlement | `apps/api/src/domains/journals/consolidation_service.py`, `consolidation_settlement.py` |
| L'en-tête d'entrée marque la correction de la personne ; l'étape 5 publie la barre | `apps/api/src/domains/journals/consolidation_entries.py`, `prompt_builders.py`, `journal_consolidation_prompt.txt` |

### D. Ce que la mesure sur plusieurs modèles a fait corriger

Le propriétaire a demandé de poursuivre les mesures payantes (« qualité avant le coût »).
Trois modèles de deux fournisseurs, deux corpus inventés (français, anglais), trois essais
de trois passages chacun : chaque défaut ci-dessous a été vu dans un rapport avant d'être
corrigé, test d'abord (ADR-079, amendement (b), décisions 7 à 11).

| Défaut mesuré | Correction | Fichiers |
|---|---|---|
| L'échange qui avait porté une promotion était recité comme première preuve de la directive | Un échange compte une fois pour une entrée, quelles que soient ses versions | `apps/api/src/domains/journals/evidence.py` |
| Des notes finissaient par « (x2, x5) », références d'un seul passage | Un groupe de références est retiré du titre et du contenu | `apps/api/src/domains/journals/recurrence.py`, `consolidation_output.py` |
| Des observations réécrites en « WHEN -> DO » sans demander le niveau (dix entrées, trois essais sur dix-huit) | Les mots d'une directive attendent la promotion ; l'étape 3 du prompt ne vise plus que les niveaux L1 et au-dessus | `apps/api/src/domains/journals/maintenance_actions.py`, `cold_review.py`, `journal_consolidation_prompt.txt` |
| Une récurrence vraie perdue parce que citée à côté des lignes dont la note est tirée | La récurrence garde ses lignes postérieures à la règle | `apps/api/src/domains/journals/recurrence.py`, `maintenance_actions.py`, `consolidation_service.py` |
| Une réponse entourée d'une balise Markdown annulait tout le passage payé (quatre passages sur vingt-deux d'un des modèles) | La balise est retirée, l'objet lu aussi strictement qu'avant, pour l'extraction comme pour la consolidation | `apps/api/src/domains/journals/output_json.py`, `consolidation_output.py`, `extraction_output.py` |

### E. Un reclassement garde les preuves

Décidé par le propriétaire le 22/12/2026 au soir (« oui »), sur un constat de la campagne
finale : dans quatre essais anglais sur huit, un passage reclassait sous un autre thème,
sans en changer un mot, une règle confirmée deux fois, et elle retombait de « haute » à
« moyenne » sans preuve (ADR-079, amendement (b), décision 12).

| Étape | Fichiers |
|---|---|
| Une règle reclassée sans qu'un mot change garde sa révision, ses preuves et sa confiance, sauf quand elle devient une observation sur la personne ; mots nouveaux et niveau nouveau repartent sans preuve comme avant | `apps/api/src/domains/journals/evidence.py` |
| La docstring de la porte de mise à jour dit la règle | `apps/api/src/domains/journals/service.py` |

Aucun prompt ne change : la formulation mesurée par la campagne finale reste.

## Preuves

- Tests unitaires : `apps/api/tests/unit/domains/journals/test_cold_review.py` (neuf),
  `test_promotion_bar.py` (neuf), `test_recurrence_repair.py` (neuf),
  `test_reclassification.py` (neuf), `test_confidence_clamp.py`,
  `test_consolidation_output_strict.py`.
- Tests sur PostgreSQL : `apps/api/tests/integration/domains/journals/test_consolidation_lifecycle.py`
  (classes `TestTheColdReviewNotesWhatWasSaid`, `TestWhatThePersonSaidAgainIsEvidence` et
  `TestAnObservationIsPromotedOnRecordedEvidence`),
  `test_consolidation_integrity.py`,
  `apps/api/tests/integration/test_journal_evidence_integrity.py` (reclassement),
  `apps/api/tests/integration/domains/conversations/test_exchange_period_db.py`.
- Mutations : chaque règle retirée fait rougir un test (jouées en mémoire, sans écrire de
  fichier du dépôt).
- Mesure avec la vraie consolidation : `apps/api/scripts/journals/measure_cold_review.py`
  et les corpus inventés `cold_review_corpus.json` (français) et
  `cold_review_corpus_en.json` (anglais, écrit pour piéger), sur le compte de preuve.
  Résultats dans l'amendement d'ADR-079.

## Ce qui change pour la personne

- Le journal reçoit des observations que seul un regard d'ensemble permet : un besoin qui
  revient d'une discussion à l'autre, une réponse redemandée, un contexte daté.
- La consolidation ne crée plus de directive directement : ce qu'elle trouve naît
  observation, jamais injectée dans un tour.
- Une observation ne devient règle qu'après que la personne a refait la même chose : un
  passage enregistre la récurrence, un passage suivant peut promouvoir. La correction que
  la personne signale elle-même n'attend pas.
- Une règle confirmée deux fois passe en confiance « haute » sans attendre qu'un modèle y
  pense ; la synthèse en motif devient possible.

## Décidé par le propriétaire le 22/12/2026

- La consolidation ne crée plus de directive directement (en production elle en avait
  créé 17 de cette façon, dont 11 en décembre 2026 — comptage, aucun contenu lu).
- Le plafond reste à 3 notes par passage (à 5, le quatrième constat du corpus est noté).
- Une promotion attend une récurrence enregistrée (partie C).
- Les mesures payantes du lot peuvent se poursuivre, « qualité avant le coût » (partie D).
- Un reclassement de thème qui ne change aucun mot garde les preuves de la règle, sauf
  quand il en fait un trait de la personne (partie E).

## Limites connues

- Le serveur certifie QUEL échange compte et qu'il compte une fois ; il ne certifie pas
  que le modèle a bien lu la ligne, ni pour une récurrence ni pour une note.
- Un constat qu'un passage ne note pas (au-delà du plafond, ou non vu) n'est noté plus
  tard que si la personne le redit.
- Une note ne garde pas la trace des lignes qu'elle a citées : elles sont vérifiées à
  l'écriture.
- Une confirmation mal lue est certifiée comme une bonne : une récurrence sur les
  soixante et onze enregistrées par la première campagne reposait sur une ligne qui ne
  montrait rien de tel. La barre demande une confirmation ; le levier est
  `JOURNAL_PROMOTION_EVIDENCE_MIN`.
- Les modèles diffèrent dans ce qu'ils notent et promeuvent : le plus petit des trois
  note moins, n'enregistre pas toujours la récurrence d'une note et promeut rarement. La
  barre rend une promotion possible, jamais due.
- Une observation que rien ne confirme est élaguée par l'étape 4 au-delà du délai que le
  prompt écrit : une habitude qui revient moins souvent n'atteint jamais la barre. Lu
  dans le prompt, non mesuré.
- Mesuré : trois modèles de deux fournisseurs, deux corpus inventés écrits par l'auteur
  des règles, sur un compte de preuve. La production n'a pas été mesurée.
