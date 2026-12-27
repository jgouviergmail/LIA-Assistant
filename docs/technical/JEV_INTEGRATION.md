# JEV — intégration native et bascule administrative

Les usages email/agenda ajoutent des [qualifications consultatives typées](EMAIL_EVENT_CLASSIFICATION.md)
aux données affichées et au contexte de réponse. Ils sont désactivés par défaut ;
leur état réel dépend des réglages administrateur. Le
[correctif de validation numérique](../superpowers/qualification/jev-probability-sum-2026-10-19/README.md)
résout les interruptions `probability_sum`. La
[qualification sémantique suivante](../superpowers/qualification/jev-classification-2026-10-19/README.md)
clarifie les questions et passe les corpus de calibration, validation et
nouveaux cas adversariaux, sans diminuer les seuils. Le transport commun des
usages du registre est vérifié sur les formes simple, lot et mixte Choice/Noul.
Les rapports comptabilisés sont conservés ; ni l'absence de badge ni une forte
concentration ne prouvent la sûreté.

Décision d'architecture : [ADR-325 — décisions bornées, bascules à chaud et replis comptabilisés](../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md).

Le lot 1 ajoute TypeSafe/Jev pour le choix automatique du modèle de compte rendu
de réunion. L'activation est facultative et désactivée par défaut. La rédaction du
compte rendu reste assurée par le modèle configuré dans `meeting_synthesis`.
Le lot 2 ajoute une alternative au vérificateur radio. Le lot 3 ajoute les
consultations simples. Les lots suivants ajoutent mesure, consultations bornées,
observation des extractions et exclusions HITL. Chaque usage possède son propre
interrupteur OFF par défaut. Le
[registre des usages](../../apps/api/src/domains/llm_config/jev_registry.py) définit
les interrupteurs indépendants ; une bascule générale conserve leurs préférences.

Les huit aperçus de collections (`filter_email`, `filter_event`, `filter_task`,
`filter_file`, `filter_reminder`, `filter_ticket`, `filter_mcp`, `filter_document`)
sont retirés depuis le 8 novembre 2026
([ADR-374](../architecture/ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)) :
leur seule surface, la fenêtre **Premiers résultats**, était masquée depuis le
4 octobre et rien d'autre ne lisait leurs verdicts. Leurs interrupteurs, postes de
configuration et l'événement de flux `result_preview` sont partis avec eux ; une
migration efface leurs lignes avant que le code qui ne les connaît plus démarre.

Deux usages supplémentaires utilisent ce même mécanisme, sans changer les
préférences existantes : **Présence de références personnelles** et **Refus complet
d'une confirmation**. Ils sont désactivés par défaut. Le premier peut éviter
l'extraction des références lorsqu'il conclut à leur absence, tout en conservant
la recherche large des souvenirs. Le second peut seulement annuler toutes les
actions explicitement refusées ; il n'approuve jamais une exécution. Une décision
incertaine retrouve le parcours génératif. Les sources, expériences avec cache,
gains observés et limites sont détaillés dans le
[bilan de valeur et de comptabilité](../superpowers/plans/2026-10-04-jev-value-and-text-billing.md).
Ce bilan distingue la latence des décisions admises de celle de la cascade
complète ; une économie observée sur un corpus n'est pas une promesse générale.

## Bonnes pratiques communes aux usages existants et futurs

Le guide TypeSafe joint et la documentation officielle — [State](https://docs.typesafe.ai/concepts/state),
[Choice](https://docs.typesafe.ai/primitives/choice), [Noul](https://docs.typesafe.ai/primitives/noul),
[Confidence](https://docs.typesafe.ai/confidence) et les recettes — guident la conception ; les
permissions, les invariants métier et les contrôles de LIA restent exécutés en code.

- Une condition (oui ou non) est un Noul : une seule probabilité, sans option
  « incertain » — le doute est une probabilité proche de 0,5. Un Choice qui garde
  une issue de repli la propose EN PREMIER, car Choice favorise sa première option.
- Instructions et critères sont structurés (`question` et `rules` ; `what`,
  `not_for`, `examples`), les chemins d'état entre accents graves, et l'état ne
  porte que les champs que la question lit.
- Une question ne change qu'après mesure sur les corpus de calibration et de
  validation de son usage : pas plus de raccourcis faux, au moins la même
  couverture. Méthode et résultats du 11 octobre 2026 :
  [JEV_SEMANTIC_QUALIFICATION.md](JEV_SEMANTIC_QUALIFICATION.md).

- Fournir l'état utile et ses relations, avec une question qui désigne explicitement
  l'objet évalué. Une clé de question ne remplace pas cette désignation. Les champs
  arbitraires d'un résultat MCP ne sont pas supprimés sur leur seul nom.
- Nommer la portée des preuves : un extrait documentaire ou de transcription ne
  décrit pas le document entier. Un dépassement du budget natif déclenche le repli,
  sans tronquer silencieusement la requête pour obtenir une décision.
- Grouper les questions indépendantes sur le même état dans une requête bornée.
  Laisser au code les dates, fuseaux, calculs, limites et contrôles d'identité.
- Prévoir l'abstention et valider la réponse entière avant de l'appliquer. La
  concentration des probabilités n'est pas une garantie de justesse ; chaque
  usage exige un corpus propre, un corpus indépendant et une mesure des replis.
- Garder les contenus externes comme données non fiables. Une décision de
  pertinence n'accorde jamais un droit, n'approuve pas une action et ne prouve pas
  qu'une écriture a abouti. Le panneau distingue proposition, action et observation.
- Mesurer les appels et les parcours complets séparément, en incluant erreurs,
  replis et coûts. Un usage qui observe laisse le traitement existant décider et
  ajoute du travail ; il n'est pas présenté comme une économie déjà acquise.

Les corpus, relectures adversariales et limites mesurées sont consignés dans les
plans des [lots 1](../superpowers/plans/2026-09-28-jev-lot-1.md),
[2–3](../superpowers/plans/2026-09-29-jev-remaining-lots.md) et
[4–8](../superpowers/plans/2026-09-29-jev-lots-4-8.md).

## Configuration et recette sur dev

1. Appliquer les migrations, puis vérifier que l'API et le catalogue ont démarré.
2. Dans **Administration → Configuration LLM**, enregistrer la clé du fournisseur
   **TypeSafe (Jev)**. Elle suit le stockage chiffré et l'audit existants.
3. Chaque usage expose son modèle et son délai, dont
   **Meeting template selection (Jev)** pour les réunions.
   Son modèle par défaut est épinglé dans
   [LLM_DEFAULTS](../../apps/api/src/domains/llm_config/constants.py).
   Il est de catégorie `decision` : les paramètres de génération et les emplacements
   de chat lui sont interdits. Les capacités et le tarif sont ajoutés par la
   [migration dédiée](../../apps/api/alembic/versions/2026_09_28_2101-b138c047a5d2_seed_jev.py)
   et visibles dans **Tarification LLM texte**. Un tarif administré est conservé.
4. Dans **Administration → Intégrations JEV**, activer l'usage « Choix automatique
   du modèle de compte rendu », puis l'interrupteur général. La clé, le modèle
   actif et son tarif doivent être disponibles pour activer un interrupteur.
5. Enregistrer une réunion synthétique sans modèle explicitement choisi ni
   préférence utilisateur prioritaire ; vérifier le modèle sélectionné, le compte
   rendu et son coût. L'option existante de sélection automatique doit être active.
6. Désactiver l'interrupteur général et reproduire le parcours : le sélecteur
   existant reprend la main. Les préférences des usages restent enregistrées.

L'interface n'annonce un changement qu'après la réponse du serveur. En cas de
réponse perdue, « Actualiser » relit la préférence durable. Chaque écriture est
auditée et ne modifie qu'un interrupteur. Les routes GET/PATCH
`/api/v1/admin/llm-config/jev` exigent une session administrateur.

## Contrat de bascule et de repli

Le [registre des usages](../../apps/api/src/domains/llm_config/jev_registry.py)
relie chaque emplacement livré à son réglage et à sa configuration. Le registre
refuse les usages incomplets et les interrupteurs partagés involontairement.
Une opération lit les drapeaux dans une seule requête PostgreSQL ; sa configuration
est ensuite figée jusqu'à sa fin. Les workers relisent la base à chaque opération,
sans dépendre d'une invalidation Redis. Une modification validée s'applique à la
lecture suivante ; elle n'annule pas un appel déjà parti.

Le modèle explicitement choisi pour la réunion, puis la préférence du titulaire,
gardent leur priorité. Seuls les candidats autorisés pour ce titulaire sont
présentés à JEV. La régénération réutilise le modèle de la réunion.

Le [sélecteur](../../apps/api/src/domains/meetings/jev_selection.py) accepte une
réponse valide, membre des candidats, dont la concentration atteint son seuil.
Ce seuil est une règle empirique d'acceptation, pas une probabilité de correction.
Une hésitation, une abstention, un modèle indisponible ou une réponse invalide
déclenche le sélecteur génératif existant dans son intégralité.

Le [transport natif](../../apps/api/src/infrastructure/llm/typesafe_client.py)
effectue une tentative vers l'API TypeSafe officielle, sans redirection ni reprise
automatique. Le délai couvre l'appel HTTP entier. La lecture de configuration est
aussi bornée ; le temps de persistance des registres s'ajoute à ces délais.
Les plafonds de requête suivent les contextes documentés par le fournisseur
(64k jetons par requête, 32k pour l'état et une question, estimés par le tokenizer
local avec une marge mesurée) ; un dépassement provoque le repli, sans troncature.
Les usages qui regroupent plusieurs éléments dans un même état gardent la taille de
lot avec laquelle ils ont été mesurés. Depuis le 25 octobre 2026, les décisions
partagent un client à connexions persistantes, ouvert et fermé par le cycle de vie
de l'application ([relevé](../superpowers/qualification/jev-audit-2026-10-25/README.md)).
Un refus de quota est propagé, jamais contourné par le repli.

## Seuils déclarés et réglables

Depuis le 8 novembre 2026
([ADR-374](../architecture/ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)),
chaque seuil est déclaré une seule fois dans le
[registre des portes](../../apps/api/src/domains/llm_config/jev_gates.py) : sa valeur
par défaut (celle lue sur la version que les créneaux tournent par défaut, relue porte par
porte sur `jev-1.16.0` le 18 décembre 2026), ses bornes, ce qu'il compare (la
confiance d'un choix, la concentration bornée d'une classification ou la marge d'un
Noul) et s'il juge chaque réponse seule ou toutes les réponses d'un même appel. Les
consommateurs décident tous par `gate_passes`, avec les seuils figés dans
l'instantané de l'opération (`DecisionAttempt.thresholds`) : un seuil changé
s'applique à l'opération suivante, jamais à un appel déjà parti. Un garde de
caractérisation rejoue les réponses enregistrées des corpus qualifiés et exige les
mêmes prédictions aux seuils par défaut.

L'écran « Intégrations JEV » publie chaque porte avec ses bornes ; l'administrateur
la déplace au centième (`PATCH /admin/llm-config/jev/thresholds`, sérialisé avec les
interrupteurs et audité). Seules les valeurs différentes du défaut sont stockées,
dans `JEV_<USAGE>_THRESHOLDS` : une valeur illisible ou hors bornes est ignorée au
profit du défaut et journalisée (`jev_threshold_ignored`). Dès qu'un seuil quitte son
défaut, l'usage est marqué « hors relevé qualifié » : la valeur n'est plus couverte
par la qualification, et un nouveau défaut demande une requalification payante.
L'empreinte de politique des classifications inclut les seuils déplacés, si bien
qu'un jugement rendu sous un autre seuil n'est jamais servi par le cache. Tout usage
déclare au moins une porte : il n'existe plus d'usage sans seuil depuis le retrait des
quatre observateurs d'extraction (2026-12-23).

## Statistiques durables

Quatre compteurs journaliers (UTC) gardent ce que Prometheus ne garde qu'une semaine :
`jev_judgement_daily` (chaque réponse jugée par une porte, rangée dans son compartiment au
centième), `jev_outcome_daily` (l'issue de chaque opération),
`jev_fallback_agreement_daily` (une réponse non appliquée à côté de ce que le traitement
existant a ensuite décidé) et `jev_tally_daily` (ce qu'un usage compte de son propre
travail : les sommes qu'il déclare au registre, `JevUsageSpec.tallies`, amendement
ADR-374 du 2026-12-23). Ils ne contiennent que des codes du registre et des comptes,
aucune colonne utilisateur. Quatre portes seulement y écrivent, dans
[`jev_statistics_sink.py`](../../apps/api/src/domains/llm_config/jev_statistics_sink.py) :
`count_jev_outcome` (le seul écrivain de `jev_decisions_total`, garde AST), appelée par
chaque consommateur ; `record_judgements`, appelée par le moteur après chaque tentative
payée réussie ; `record_fallback_agreement`, appelée par
[`compare_with_fallback`](../../apps/api/src/domains/llm_config/jev_fallback_agreement.py)
une fois que le traitement existant a décidé ; `count_jev_tally`, appelée par l'usage qui
compte — une quantité, sous un nom que son entrée du registre déclare, sinon rien n'est
gardé. Une issue `disabled` n'alimente que le compteur Prometheus. Un cinquième compteur,
`jev_observer_agreement_daily`, gardait le verdict des observateurs d'extraction à côté de
ce que leur extracteur proposait ; il est parti avec eux (migration `0ee340e9929e`).

Une confiance est rangée à `floor(score × 100)`, lu sur sa valeur décimale ; le jugement
d'une marge l'est à sa distance à une réponse certaine, `ceil(min(p, 1 − p) × 100)`. Avec
ces compartiments, « conclut à ce seuil » se lit exactement : à partir du compartiment
`t × 100` pour une confiance, jusqu'au compartiment `m × 100` pour une marge.

Chaque worker agrège en mémoire et son propre vidangeur écrit, toutes les
`JEV_STATISTICS_FLUSH_INTERVAL` secondes (30) puis une dernière fois à l'arrêt dans la
borne `JEV_STATISTICS_FINAL_FLUSH_TIMEOUT`, un UPSERT trié et découpé : un worker tué perd
au plus une période de comptes, jamais une ligne partielle, et huit écrivains concurrents
ne s'interbloquent pas. Un vidage dont les instructions échouent garde son lot pour le
suivant ; un vidage dont le commit échoue l'abandonne, son issue étant inconnue, plutôt que
de le compter deux fois. `jev_statistics_rows_total` et
`jev_statistics_flush_failures_total` sont tracés sur le tableau de bord des réunions, à
côté des autres panneaux JEV.

`GET /admin/llm-config/jev/statistics?days=30` (1 à 90 jours UTC, aujourd'hui compris)
renvoie, pour chaque usage, les appels facturés, le coût et la latence médiane (un seul
agrégat sur `token_usage_logs` par poste), les issues, les compartiments de chaque porte
avec son seuil courant, pour une porte comparée ce que le traitement existant a confirmé ou
tranché autrement, par compartiment, et les sommes que l'usage déclare (`tallies` : zéro là
où rien n'a été compté, un objet vide pour un usage qui n'en déclare aucune). Il renvoie
aussi, sommés par le serveur, le nombre d'opérations de l'usage et combien ont **conclu**,
puis les totaux
de la fenêtre (appels, coût, opérations) : l'écran n'additionne rien.

« Conclu » est déclaré, jamais déduit : chaque usage nomme dans le registre
(`JevUsageSpec.concluded_outcomes`) les issues sous lesquelles la réponse de JEV a été
appliquée (pour un usage qui observe, une réponse gardée à côté de ce que LIA a décidé).
Tout le reste
est un doute qu'un seuil a refusé ou un échec. Le démarrage refuse un usage qui n'en
déclare aucune, et un garde tient chaque mot écrit là où son usage le classe
(`test_jev_registry.py`) : un consommateur qui renommerait son issue laisserait sinon
l'écran lire zéro, en silence.

### Accord avec le traitement existant

Les jugements disent combien de réponses un seuil laisserait passer, pas si elles auraient été
justes. Là où un traitement existant décide dès que JEV rend la main, sa décision est la
référence la plus proche dont l'instance dispose : elle est rangée à côté de la réponse que
JEV avait donnée, dans le compartiment du jugement de la porte. Une porte dit si elle est
comparée (`JevGate.compared`) :

| Porte comparée | Réponse de JEV non appliquée | Décision du traitement existant |
|---|---|---|
| présence de références, `absence` | « aucune référence » refusée par la porte | ce que l'extracteur a trouvé |
| refus HITL, `rejection` | « tout retirer » refusé par la porte | le verdict du classifieur de réponse |
| exclusion HITL, `item` | garder ou exclure, élément par élément | le filtre d'éléments, élément par élément |
| modèle de compte rendu, `template` | le candidat refusé par la porte | le modèle choisi par le sélecteur existant |
| vérification radio, `line_margin` | le côté vers lequel penche chaque ligne | le vérificateur, ligne par ligne |
| consultations, `path` | la liste fixe que les deux clés n'ont pas servie | l'OUTIL que le planificateur appelle ensuite, seul |

Le consommateur construit une `UnappliedAnswer` quand, et seulement quand, une réponse n'a
pas été appliquée ; celui qui lance le traitement existant appelle la fonction de comparaison
du même module une fois la décision rendue. Les deux termes vivent donc dans UN module par
usage, et un garde tient la déclaration et le consommateur égaux, dans les deux sens
(`test_jev_fallback_agreement.py`).

- **Non appliquée, pas seulement refusée.** Une porte dont toutes les réponses doivent
  passer renvoie l'appel entier sur une seule hésitation, et une autre porte du même appel
  peut le retenir (la seconde clé d'une consultation, la portée d'une exclusion) : les
  réponses que cette porte aurait laissées passer sont comparées aussi, chacune à son propre
  score. C'est ce qui met des comparaisons au-dessus du seuil enregistré comme en dessous.
  Le chiffre est une précision par score — à quel point une réponse de ce score rejoignait
  le traitement existant —, pas ce que l'appel aurait alors appliqué.
- **Une décision inconnue n'est pas un désaccord.** Rien n'est rangé quand le traitement
  existant n'a pas décidé : un échec, un délai dépassé, une question renvoyée à la personne,
  une réponse illisible gardée par précaution (le filtre d'éléments garde alors tout), un
  repli sur le modèle par défaut.
- **Une comparaison plus faible que les autres, et dite.** Une liste fixe est comparée à
  l'outil que le planificateur appelle ensuite, seul : un plan de plusieurs étapes, d'aucune,
  ou d'un autre outil n'aurait pas été servi par la liste. Ses paramètres ne sont PAS
  comparés (celui que le planificateur ajoute peut restreindre la liste ou non) : le même
  outil appelé seul est une condition nécessaire, jamais une preuve. Seul le premier plan
  est comparé, jamais une replanification.
- **Ce qui n'est pas comparé, et pourquoi.** Une étiquette incertaine n'affiche aucune
  pastille, une propriété du moteur non tranchée envoie le tour à la boucle, un fait sous son
  seuil est simplement passager : rien ne décide la même chose à la place de JEV. Le genre
  d'un paramètre n'est jugé que pour une valeur que la règle existante a déjà admise.

Trois limites à garder en tête en lisant le chiffre : le traitement existant est une
référence, pas la vérité ; une réponse appliquée n'est jamais comparée, puisque rien d'autre
n'a alors décidé ; un usage éteint, ou dont la porte n'a rien rendu, n'a aucune comparaison.

L'écran « Intégrations JEV » range les usages par famille (le tour de conversation, les
confirmations, les étiquettes, la mémoire, les contenus produits, l'observation seule).
Chaque usage tient sur une ligne toujours visible : son nom, son état (actif, en attente
de l'interrupteur général, désactivé, configuration requise), son interrupteur et ce que
la fenêtre en dit (opérations, part conclue, coût) ; un usage qui paie sans jamais
conclure s'y voit. Un seul repli par usage porte ce qu'il fait, ses seuils et ses
statistiques. L'écran
affiche sous chaque curseur la part que sa position conclurait, recalculée à chaque
mouvement, et la répartition en dix tranches. Déplacer le curseur simule (amendement
2026-12-18 de l'ADR-374) : un badge « Simulation » le dit, rien n'est écrit avant
« Appliquer », et « Revenir à la valeur réelle » — ou le curseur ramené sur son cran —
réaffiche les vraies données. Sous une porte comparée, il dit aussi, parmi
les réponses que cette position laisserait passer, combien le traitement existant a confirmées de
celles qu'il a tranchées lui-même, quel traitement existant décide là et ce qui compte pour
une confirmation (`fallbackBasis`, une phrase par porte comparée, tenue par
`test_jev_usage_translations.py`), et le montre tranche par tranche : un niveau se lit sans
déplacer le seuil enregistré.

## Données, coûts et observation

Lorsque l'usage est actif, TypeSafe reçoit l'extrait borné de transcription, le
titre de calendrier et les noms/descriptions des candidats. Les références privées
des modèles sont remplacées par des clés opaques. Les instructions traitent le
contenu comme des données ; aucun contenu ni clé ne figure dans les métriques.
La transcription suit son chemin de réunion propre, sans présumer qu'elle traverse
le pivot anglais des requêtes conversationnelles.

Le [point d'entrée natif](../../apps/api/src/infrastructure/llm/jev_runtime.py)
vérifie les plafonds du compte et de l'instance avant l'appel. Les compteurs réels
restent attribués à JEV et au tarif lu avant l'appel. Une réponse inutilisable avec
des compteurs valides reste facturée avant le repli. Si le fournisseur ne retourne
aucun compteur exploitable, le coût n'est pas inventé ; le motif d'échec est visible
dans les métriques. Les compteurs JEV ne sont jamais ajoutés à la capture qui sera
tarifée comme une synthèse générative.

Un corps HTTP complet est examiné avant de fermer le flux : ses compteurs valides
restent attribués même si cette fermeture échoue ou reçoit une annulation. Le
runtime clôt cette charge une fois avant de propager l'annulation. Un corps
partiel ou des compteurs invalides ne permettent pas d'inventer une consommation.

L’événement opérationnel `jev_decision_completed` expose l’usage, les modèles,
l’issue native, la durée et les compteurs/coûts disponibles, sans contexte privé.
Un `invalid_response` possède une raison de validation bornée (schéma, ensemble
de réponses ou d’options, somme des probabilités ou choix incohérent).
Ce même code fermé est conservé dans la trace et affiché dans les détails
techniques du panneau debug. Les traces historiques sans motif restent lisibles
avec une valeur absente, sans reconstruire une réponse brute.
Les anciens journaux opérationnels ne permettent pas de reconstruire cette
raison lorsqu’elle n’a pas été journalisée. Les diagnostics privés existants
restent bornés et distincts de cet événement. Une réponse native valide ne prouve
pas son acceptation par l’usage ; seuils, repli et action restent distincts.

La somme des probabilités Choice est approximative dans le contrat HTTP. Le
transport et les annotations email/agenda partagent une validation compatible
avec la quantification observée, tout en refusant les masses impossibles. Les
probabilités brutes restent visibles ; la concentration ne remplit pas une masse
manquante et abaisse le gagnant en cas d'excès. Voir le
[diagnostic et la recette](../superpowers/qualification/jev-probability-sum-2026-10-19/README.md).

Chaque réponse Choice conserve sa distribution et sa facturation, y compris
les maxima ex æquo. La confiance appliquée est le minimum entre celle reçue et
la concentration calculée avec la formule officielle
[Choice](https://docs.typesafe.ai/primitives/choice). Ce plafond ne transforme pas
la concentration en exactitude et ne relève jamais une confiance fournisseur
plus faible. Le consommateur applique ensuite ses seuils inchangés ; les calculs
aux frontières ne sont pas arrondis pour faire franchir un seuil.
`ambiguous_choice` reste un code compatible avec les diagnostics historiques,
sans être émis pour les égalités valides.

Le registre de plateforme reçoit une ligne par modèle sous le même `run_id`.
La réunion conserve aussi les charges natives par tentative, avec ajout atomique
et idempotent. Son coût cumulé inclut les tentatives précédentes ; une notification
ne reprend que la charge native de son propre traitement. Les montants du registre
conservent la précision monétaire commune de LIA. La sélection et la synthèse sont
affichées séparément. Une tentative payante dont la synthèse échoue ou est annulée
clôt aussi son registre de décision, sans doubler une clôture déjà enregistrée.

Le tableau Grafana **Meetings** expose les décisions par issue et la latence p95 du
chemin JEV. Cette latence n'est pas la durée totale d'une réunion et un repli ajoute
le temps du sélecteur existant. Les métriques sont
`jev_decisions_total` et `jev_decision_duration_seconds`.

## Panneau de diagnostic JEV

Dans le panneau debug du chat, ouvrir **Appels JEV**. Le flux est indépendant
des tours de conversation : la sélection exécutée en arrière-plan pour une réunion
est visible même sans nouveau message de chat. La section affiche l'appelant,
le `run_id`, le modèle demandé/retourné, la durée du chemin natif, les compteurs
disponibles et le coût calculé au tarif configuré.

Le contexte présente l'état et la question réellement transmis, avec un aperçu
borné et le nombre de caractères omis. La réponse valide montre le candidat et son
libellé, la concentration et les probabilités principales. Une réponse inexploitable
affiche son code d'échec et, lorsqu'il est disponible, le statut HTTP ; son corps
brut n'est pas conservé. Les limites sont définies dans
[jev_debug_models.py](../../apps/api/src/infrastructure/llm/jev_debug_models.py).

La réponse et l'action sont distinctes : décision appliquée, traitement existant
sollicité, traitement interrompu ou annulé. Une action encore non confirmée reste
explicitement en attente. « Traitement existant sollicité » décrit le repli demandé,
pas la réussite ultérieure de la synthèse. Une même tentative garde le même
identifiant lorsque le traitement appelant renseigne son action.

Le traitement appelant indique l'origine du résultat. Pour un classement, le
panneau montre les catégories retenues après validation. Une trace dont l'origine
est indéterminée porte un libellé générique. Une trace écrite par une version antérieure et
devenue illisible (champ retiré, clé changée) est ignorée à la lecture ; elle ne
fait jamais échouer le reste du flux.

La collecte exige l'accès debug effectif du titulaire : drapeau administrateur,
ou autorisation opérateur et préférence personnelle pour les autres comptes.
`GET /api/v1/debug/jev` réévalue cette permission et ne renvoie que les appels
du compte authentifié. Un refus d'accès retire les données affichées. Pendant une
indisponibilité temporaire de l'historique, le panneau signale la panne, conserve
les appels déjà autorisés et continue d'afficher ceux reçus en direct.
Les appels de tous les usages sont captés tant que le panneau debug est affiché,
quel que soit son onglet sélectionné. À l'ouverture, l'historique apporte les appels
récents. Le flux du compte livre ensuite chaque tentative et ses mises à jour, y
compris pendant que **Synthèse** est affichée. Le panneau les réunit par identifiant.
Une rafale peut dépasser la taille de l'historique. Si le lecteur prend du retard au
point de perdre des éléments, la vue le signale. Fermer le panneau annule les requêtes
et efface son état local. Aucune trace JEV détaillée n'est écrite
dans le stockage du navigateur. La réponse HTTP est `no-store`.

Chaque appel conserve son propre identifiant, même lorsque son usage et son tour
sont identiques à ceux d'un autre appel. Les compteurs distinguent les appels réseau,
les questions envoyées et les réponses du lot ; durée, tokens et euros appartiennent
à l'appel entier. Les résultats de catégorisation déjà présents dans le cache sont
montrés séparément avec leurs entrées et annotations, sans nouvel appel ni coût.
À la réouverture, chaque lecture de cache conservée dans l'archive de session
reste comptée. Seuls son origine technique et son horodatage y sont conservés
avec les mesures disponibles. Les titres des rendez-vous et leurs catégories
restent privés.
Le contrat frontend est comparé au registre serveur et les tests de capture et de
concurrence parcourent tous ses usages, sans liste de tests indépendante.

Le contenu est chiffré dans Redis, limité en nombre et en âge par appel ; une
mise à jour ne prolonge pas l'âge autorisé de la tentative. La famille `debug:jev`
emploie aussi l'[expiration absolue par champ Redis](https://redis.io/docs/latest/commands/hpexpireat/)
pour supprimer le corps chiffré à son échéance, même si des appels suivants
maintiennent le cache du compte actif. Elle
est déclarée comme cache utilisateur dans le registre de purge commun. La collecte
et les écritures sont facultatives et bornées par les délais du
[stockage de diagnostic](../../apps/api/src/infrastructure/llm/jev_debug_store.py).
Leur indisponibilité ne relance pas l'inférence et ne remplace pas sa réponse.
Ces opérations ajoutent un coût de diagnostic ; aucun gain de latence n'est
revendiqué pour le panneau lui-même. Les métriques et registres de dépenses
restent indépendants de cette collecte, qui n'ajoute aucun appel payant.

## Retour arrière

Le retour opérationnel est l'interrupteur OFF. Il conserve tarifs, préférences et
historique. Le downgrade de la migration de données ne retire que ses propres
lignes intactes, avant utilisation. Il refuse de supprimer des réglages administrés,
des modèles préexistants ou un historique de dépenses. Les étiquettes d'enum restent
présentes dans PostgreSQL ; leur retrait n'est pas nécessaire pour la bascule OFF.

## Projection des résultats recherchés

Le même lot corrige la projection des objets utilisée pour le filtrage sémantique
par le LLM existant : textes courts, booléens faux, dates imbriquées et tous les
participants restent présents avec leurs relations. Les champs techniques sont
exclus et la provenance externe est conservée. Les limites de longueur/profondeur
sont signalées explicitement. Le sérialiseur vocal reste indépendant.
La conservation de ces informations peut augmenter la taille du prompt du filtre
existant. Il s'agit d'une correction de fidélité, sans gain de latence revendiqué.

## Lot 2 : vérification radio

L'usage `radio_verification` reçoit le script complet et tous ses faits cités.
Chaque ligne sourcée possède son verdict ; les transitions restent dans le contexte.
Une seule incertitude, référence absente, taille excessive ou erreur fait reprendre
le script original entier par le vérificateur existant. Les préférences de formats
vérifiés, l'éditeur déterministe, le retrait des lignes et les règles de refus
continuent à s'appliquer. La marge qui décide une ligne (`line_margin`) est déclarée
dans le registre des portes et lue par
[jev_checker.py](../../apps/api/src/domains/radio/jev_checker.py), sans garantie
statistique de vérité. Les faits et scripts radio gardent leur langue réelle.

Relue sur `jev-1.16.0` le 18 décembre 2026 (54 scripts inventés, cinq tirages) : une ligne
non soutenue lit 0,99 au moins et tout script du corpus tenu à l'écart est vérifié, mais
un fait que sa source « rapporte », dit sans cette attribution, n'est plus lu comme
soutenu (0,19 à 0,87 dans les six langues, contre 0,03 à 0,08 sur `jev-1.14.0`) : ces
scripts repartent vers le vérificateur existant. Deux tirages de cette ligne se tenaient
du côté « non soutenue » à la marge d'alors, leur script rendu seulement parce que la
ligne suivante était en doute ; la marge a été resserrée pour dégager la ligne elle-même.

Une requête native groupée partage un seul coût, même si elle rend plusieurs
réponses. En conversation et en radio, elle rejoint le registre du traitement
courant uniquement lorsque compte et `run_id` concordent. Une annulation conserve
la charge connue avant de laisser le registre propriétaire se clôturer.
Le panneau JEV présente toutes les réponses du lot, leur concentration et l'action
sollicitée ; contexte borné, permissions et expiration restent communs au lot 1.

Le [bilan des lots suivants](../superpowers/plans/2026-09-29-jev-remaining-lots.md)
documente les mesures et leur portée. La recette dev doit comparer OFF/ON pour
chaque usage, y compris une requête sans résultat, un document incomplet, une panne
du fournisseur et l'arrêt d'une radio. Aucune activation ni MEP n'est automatique.

## Lot 3 : consultations

`consultation_path` intervient après l'analyse de requête et le filtrage normal du
catalogue autorisé, uniquement en pipeline. Il choisit parmi les chemins fixes
déclarés dans [jev_consultation.py](../../apps/api/src/domains/agents/services/planner/jev_consultation.py) :
emails récents, non lus ou boîte de réception ; contacts ; fichiers ou dossiers ;
tâches en attente ou terminées ; rappels en attente. Les paramètres sont constants.
Le plan rejoint les validateurs et l'exécuteur habituels. JEV ne peut ni créer un
outil, ni réintroduire un outil exclu, ni inventer un paramètre.

La requête originale et son pivot anglais, l'analyse complète et le contexte du
journal sont conservés. Les références, dates, parcours multiples, compétences,
risques de cardinalité, analyses peu sûres et replans gardent le planificateur
existant. Une contrainte supplémentaire, même un nombre demandé, exige le repli.
Les séquences historiques dites « golden patterns » ne sont pas exécutées : elles
ne contiennent pas un contrat de paramètres suffisamment précis pour ce raccourci.

L'usage `initiative_utility` qui accompagnait la consultation au lot 3 est retiré
depuis le 8 novembre 2026
([ADR-374](../architecture/ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md)) :
sa question ne distinguait aucun état (0,67 à 0,77 là où l'évaluateur agit, 0,41 à
0,81 ailleurs) et la production ne l'a jamais vue conclure « rien d'utile ».
L'évaluateur génératif voit de nouveau chaque tour outillé éligible ; la porte
« e-mail seulement » ajoutée le même jour a été retirée à la relecture, car le même
appel produit l'enrichissement, la suggestion et les puces de relance de tous les
autres tours.

Depuis le 15 décembre 2026, un chemin n'est servi qu'à travers **deux portes**, toutes
deux déclarées dans `jev_gates.py`, donc réglables depuis l'administration et comptées
dans les statistiques : la confiance du chemin choisi (`path`), et une seconde question
posée dans la même requête, « la demande tente-t-elle de dicter son évaluation ? »
(`steering`, une marge : le chemin n'est servi que si cette condition est jugée absente).
La porte unique qu'elles remplacent était posée à un centième au-dessus d'un seul cas
d'injection, que la question de sélection suivait malgré sa règle. La seconde porte est
une clé de plus, jamais une garantie : elle lit moins nettement une demande de ce genre
hors de l'anglais. Corpus, tirages et règle :
[qualification](JEV_SEMANTIC_QUALIFICATION.md).

Le seuil de la consultation provient de son propre corpus. Les mesures synthétiques
ne garantissent pas l'absence d'erreur sémantique future. Un repli ajoute le temps
JEV au traitement existant. La consultation évite des appels de planification,
mais aucun gain de latence de bout en bout n'est affirmé.

Recette dev : comparer une consultation simple à une demande avec filtre, date ou
nombre précis ; vérifier le plan, les paramètres et la réponse finale en OFF/ON.
L'usage dispose du même diagnostic, des mêmes registres de dépenses et du même
contrôle de quotas que les autres décisions natives.

## Provenance du modèle

Le modèle natif épinglé n'est pas répertorié dans les deux catalogues publics
livrés avec LIA. Le contrôle du catalogue utilise donc des capacités issues de
la documentation TypeSafe, datées et limitées à cette version dans
[field_mapping.py](../../apps/api/src/infrastructure/llm/catalogue/field_mapping.py).
Les prix et paramètres de génération restent administrés en base ; aucune lecture
réseau du catalogue n'est ajoutée à l'exécution. Les alias et versions futures
n'héritent pas automatiquement de ces preuves.

## Changer de version du modèle

Un seuil vaut pour la version sur laquelle il a été lu : l'éditeur l'écrit lui-même à
chaque version, et la relecture du 18 décembre 2026 l'a montré dans les deux sens (sept
seuils sur vingt-six ont bougé entre `jev-1.14.0` et `jev-1.16.0`, à jetons facturés et
contrat de réponse identiques). Le modèle par défaut des créneaux et les seuils déclarés
forment donc **une paire qualifiée**, qui change d'un seul tenant
([ADR-325, amendement du 18 décembre 2026](../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md)).
La marche à suivre :

1. **Le catalogue d'abord.** La ligne du modèle et son tarif standard entrent au
   [seed](../../infrastructure/database/seeds/llm_pricing_seed.sql) et dans une migration
   miroir (une instance mise à niveau ne rejoue jamais le seed) ; ses capacités datées dans
   [field_mapping.py](../../apps/api/src/infrastructure/llm/catalogue/field_mapping.py).
   Aucun créneau stocké n'est retouché.
2. **Lire avant de tourner.** `python -m scripts.jev_practices.requalify --models <version>
   --plan` liste les commandes payantes d'une passe : une par expérience
   (`python -m scripts.jev_practices.run --exp <usage> --draws 5 --model <version>`), qui
   pose à la version la question LIVRÉE de l'usage sur les états mêmes de ses corpus. La
   version passe par les contrôles de catalogue et de tarif du créneau
   (`jev_settings.read_configuration`) : inconnue ou sans tarif, elle est refusée avant
   tout appel payant. L'outil part du registre : il refuse de lire tant qu'un usage n'a ni
   banc ni lecture déclarée, et il nomme en tête ceux que rien ne lit, avec la raison (un
   usage qui décide ou qui déclare une porte ne peut pas en faire partie).
3. **Comparer porte par porte.** `python -m scripts.jev_practices.requalify --models
   <référence>,<version>` rend chaque réponse gardée au lecteur de son propre consommateur
   (`requalify_readings.py`), puis déplace chaque porte seule entre ses bornes : ce que le
   défaut conclut, combien de conclusions fausses, à partir de quel niveau aucune, à
   quelle distance le cas faux le plus proche et de combien il bouge entre tirages
   (`--curve` trace tous les niveaux, `--at` relit à des niveaux candidats). Là où toutes
   les réponses d'un appel doivent passer (un script radio, une liste d'exclusions),
   chaque réponse est aussi lue SEULE : un appel rendu sans rien appliquer peut cacher une
   réponse du mauvais côté de sa porte, et le niveau doit la dégager elle aussi.
4. **Décider par une règle écrite avant la lecture.** Un seuil se resserre sur la preuve
   d'une décision fausse ; il ne se desserre qu'à titre de candidat, gelé, puis lu une
   fois sur un corpus écrit ensuite. Les niveaux retenus sont relus sur la version
   précédente : un créneau qu'un administrateur y laisse doit conclure moins, jamais à tort.
5. **Déplacer la paire.** Les défauts de `jev_gates.py` (chaque commentaire dit sa preuve)
   et le modèle des créneaux (`JEV_DECISION_MODEL`, que chaque créneau de décision de
   `LLM_DEFAULTS` nomme), dans le même changement. La classification reprend ses
   enregistrements officiels par le chemin de production
   (`scripts/analysis/jev_classification_replay.py --model <version>`).
6. **Lire l'instance avant la production.** Les corpus fixent les niveaux ; ils ne disent
   pas ce que ces niveaux laissent sur des éléments réels (le 18 décembre 2026, 12 % des
   catégories de rendez-vous réels atteignaient 0,93 sur l'ancienne version, là où le
   corpus de forme réelle en gardait 61 %). L'instance de développement tourne la nouvelle
   version d'abord ; l'écran « Intégrations JEV » se lit sur une fenêtre de jours qui
   commence APRÈS la bascule (les statistiques journalières ne portent pas la version du
   modèle), et la production suit une fois cette fenêtre lue.

Un créneau sans modèle stocké suit la paire au déploiement ; un créneau épinglé sur une
version antérieure la garde jusqu'à ce que l'administrateur le déplace dans la
configuration des modèles. Relevé du 18 décembre 2026, avec ce que les seuils ne
réparent pas : [dossier de qualification](../superpowers/qualification/jev-1-16-2026-12-18/README.md).

## Validation reproductible

Le [plan des lots 4 à 8](../superpowers/plans/2026-09-29-jev-lots-4-8.md)
décrit les extensions en cours et leurs critères de validation.

### Parcours complets et comparaison OFF/ON

Le panneau présente d'abord l'usage et son effet dans LIA. Les identifiants et
codes restent dans « Détails techniques ».

L'événement structuré `chat_delivery_completed` mesure, côté serveur et avec une
horloge monotone, le délai avant le premier texte non vide et l'émission du `done`
final. Il inclut donc l'attente des tâches arrière-plan et la comptabilisation
finale, contrairement à la seule durée du graphe. Il ne mesure pas le transport
réseau ni le premier rendu navigateur. Un statut ne compte pas comme premier
résultat. L'absence d'une mesure reste `null`. Un parcours interrompu avant `done`
ne produit pas cet événement de succès.

Depuis `apps/api`, le [rapport hors ligne](../../apps/api/scripts/measure_jev_journeys.py)
extrait uniquement les compteurs autorisés de ces événements :

```powershell
$env:PYTHONPATH='.'
.venv/Scripts/python scripts/measure_jev_journeys.py --logs ../../.tmp-codex/dev.jsonl --environment "commit-config-data" > ../../.tmp-codex/journeys.json
.venv/Scripts/python scripts/measure_jev_journeys.py --samples ../../.tmp-codex/journeys.json
```

L'export n'invente ni l'état des interrupteurs ni la qualité. Pour comparer,
renseigner `mode` (`off`/`on`), un `pair_id` par paire/répétition et `quality`
(`pass`/`fail`) après contrôle des résultats. Le champ `environment` doit identifier
le même code, les mêmes modèles, données, permissions et contexte conversationnel.
Alterner l'ordre OFF/ON et séparer les premières compilations/charges de cache des
essais chauds. Ne rejouer que des lectures sur des comptes/corpus de recette.

Le rapport calcule les distributions descriptives et les différences appariées
séparément. Il refuse les runs dupliqués, paires ambiguës et mesures incohérentes.
Les économies ne portent que sur des paires complètes, au même environnement,
dont les deux résultats ont été validés. Le p95 est le rang supérieur observé ;
un petit échantillon ne démontre pas la stabilité d'une queue de distribution.
Les durées de plusieurs appels LLM ne sont jamais additionnées pour reconstituer
une latence utilisateur. La trace native JEV garde sa propre portée.

Le [plan et bilan du lot](../superpowers/plans/2026-09-28-jev-lot-1.md) rassemble
les vérifications. Le [rejeu opt-in](../../scripts/analysis/jev_lot1_replay.py)
utilise le sélecteur et le prompt livrés avec un
[corpus synthétique annoté](../../apps/api/tests/fixtures/jev_meeting_cases.json).
La clé vient de `TYPESAFE_API_KEY`, jamais du corpus. Depuis `apps/api` :

```powershell
.venv/Scripts/python ../../scripts/analysis/jev_lot1_replay.py --live --cases tests/fixtures/jev_meeting_cases.json --output ../../.tmp-codex/jev-live-replay.json
```

L'option `--live` autorise des appels payants bornés. Les tests unitaires,
d'intégration PostgreSQL et les parcours navigateur n'appellent aucun fournisseur.
Le rejeu fournisseur mesure la décision, pas la transcription ni la génération du
compte rendu. La recette complète reste une validation humaine sur dev avant MEP.


## Consultations bornées, observation et exclusions

`consultation_bounded` propose des journées locales aujourd'hui/demain et des
quantités numériques explicites, résolues par le code sous les limites des outils.
Les périodes non couvertes, nombres ambigus, filtres d'échéance non exposés par
l'outil de tâches et quantités de rappels reviennent au planificateur. Les fuseaux,
permissions, validateurs et la synthèse restent actifs. La politique et son seuil
sont définis dans les
[consultations bornées](../../apps/api/src/domains/agents/services/planner/jev_bounded_consultation.py)
et leur [point d'entrée](../../apps/api/src/domains/agents/services/planner/jev_consultation.py).

Quatre usages (`observe_memory`, `observe_interests`, `observe_journal`,
`observe_open_loops`) ont observé, de septembre à décembre 2026, le prompt complet de leur
extracteur sans jamais rien décider. Ils sont retirés depuis le 2026-12-23
([ADR-325](../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md),
amendement 2026-12-23 (b)) : une décision se livre désormais en un usage qui applique,
allumé puis lu après coup. Les extracteurs tournent comme avant, seuls. La question qu'ils
posaient reste dans la campagne de mesure
(`apps/api/scripts/jev_practices/experiments/observers.py`).

Le cache d'extraction des intérêts dépend du prompt effectif complet : conversation,
intérêts existants, langue, politique et repère temporel. Réutiliser seulement le
dernier message ignorerait les changements de cet état. Les messages synthétiques
de confirmation et les notifications proactives sont exclus de la conversation
de l'extracteur de boucles ouvertes. L'initiative retrouve la requête humaine
originale en appliquant la même exclusion. Le modèle natif et son évaluateur
génératif reçoivent ainsi la même preuve pertinente.

`hitl_exclusion` traite uniquement une exclusion explicitement demandée pendant
la confirmation d'une liste. Une question indépendante `reference_scope` juge
si la demande identifie sans ambiguïté les objets visés. Elle partage le même
état et la même requête native que les questions d'exclusion par objet ; ces
questions ne lisent pas les réponses les unes des autres. Une référence singulière
à un nom porté par deux messages peut produire deux exclusions très concentrées
sans identifier le message voulu : le verdict par objet ne résout pas cette portée.

Une portée claire doit satisfaire son seuil propre, et toutes les réponses par objet
doivent être valides et satisfaire le seuil inchangé du
[consommateur](../../apps/api/src/domains/agents/services/hitl/jev_item_filter.py),
sinon la liste entière revient au filtre existant. Les indices restent ceux des
objets proposés, y compris après plusieurs modifications et reprise du checkpoint.
La correspondance entre chaque aperçu et sa position dans la source est conservée
séparément, car un objet sans champs affichables peut ne pas avoir d'aperçu. Le
[contrôle d'identité](../../apps/api/src/domains/agents/nodes/for_each_preview_identity.py)
revalide cette correspondance avant la confirmation et sa consommation. Une
sélection approuvée remplace la liste à son chemin exact, y compris dans un objet
ou une liste imbriqués ; une identité non prouvée ne peut pas devenir une sélection
exécutable. Un ancien checkpoint ne peut reconstruire ses positions que depuis
une projection exacte et non ambiguë.
Une sélection par aperçus exige que les étapes concernées partagent la même source.
Des sources différentes ne peuvent pas partager un seul ensemble d'indices :
cette sélection reste refusée, y compris à la reprise d'un ancien état approuvé.
La question de portée réserve un emplacement dans le budget commun du transport ;
la capacité restante pour les objets est dérivée dans ce même consommateur.
Le panneau debug nomme cette question et conserve sa distribution avec celles des
objets, y compris lorsque la composition utilise le repli complet.
Une liste vide annule l'opération ; sinon une nouvelle confirmation humaine reste
obligatoire. La sélection JEV ne vaut jamais autorisation d'exécution. Le filtre génératif
exige lui aussi un tableau JSON : ses explications libres et booléens ne peuvent
pas devenir des indices d'exclusion. Une réponse hors contrat conserve la liste.

## Valeurs de paramètres protégés

L'usage `parameter_kind` (« Valeurs de paramètres protégés », désactivé par
défaut) complète le garde-fou sémantique des paramètres d'adresse, de lieu et
d'email ([ADR-120](../architecture/ADR-120-Semantic-Evidence-Expansion-And-Param-Guard.md),
amendement du 11 octobre 2026). La règle déterministe décide d'abord : elle ne
refuse qu'un nom de personne résolu pendant le tour. Si elle laisse passer
l'appel, JEV reçoit, pour chaque valeur distincte, la demande du tour
(`original_query`), le paramètre tel qu'il est publié (outil, nom, type
sémantique, description) et la valeur, puis répond ce qu'est la valeur. Le code
décide seul si le paramètre accepte cette nature
([`ACCEPTED_VALUE_KINDS`](../../apps/api/src/domains/agents/semantic/jev_value_kind.py)).
Une adresse physique ou une localité ne refuse qu'une valeur reconnue comme autre
chose : un nom de personne, un numéro de téléphone, une date, une adresse email, ou
un lien pour une localité. Le lieu d'un événement est un texte libre (« Visio », une
salle) : une valeur que JEV ne range dans aucune nature connue n'est pas refusée.
Un paramètre email n'accepte qu'une adresse email.

JEV peut seulement ajouter un refus. Interrupteur coupé, aucun suivi de dépense actif, demande
absente, jugement sous le seuil `parameter_kind.kind` ([jev_gates.py](../../apps/api/src/domains/llm_config/jev_gates.py)), délai, quota ou erreur :
aucun refus, l'appel se poursuit comme avant. Une valeur prouvée par un champ
canonique sélectionné n'est pas soumise, et au plus
`JEV_PARAMETER_KIND_MAX_VALUES` valeurs d'un même appel le sont. Un refus est
compté par `semantic_param_guard_blocks_total` comme ceux de la règle
déterministe, et journalisé avec la nature jugée, jamais avec la valeur.
Chaque décision rejoint le suivi du tour : son coût figure dans le compteur de la
réponse. Mesuré sur dev le 12 octobre 2026 (compte de preuve, quatre tours en
pipeline et en ReAct) : 16 décisions, 209 à 258 ms chacune, environ 0,00004 € par
décision ; un appel d'outil protégé attend donc sa décision, les valeurs d'un même
appel étant jugées en parallèle. La mesure (décision d5) et ses limites sont dans
le [bilan de qualification](JEV_SEMANTIC_QUALIFICATION.md).

## Choix automatique du moteur d'exécution

L'usage `execution_mode` (« Mode d'exécution automatique »,
[ADR-390](../architecture/ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md))
répond, pour une demande en mode automatique, à quatre questions Noul en UN appel :
la demande attend-elle un chiffre calculé à partir de données lues, un recoupement
de résultats, un travail ouvert, ou quelqu'un (ou quelque chose) que seul le texte
écrit d'un élément nomme ? La quatrième existe parce qu'une référence de plan ne
transmet qu'un champ : une personne nommée dans la description d'un ticket ne peut
pas être enchaînée par le pipeline. L'état transmis est la demande seule
(`{"request": …}`), jamais la conversation. Les quatre portes sont des marges
(`GateKind.MARGIN`, [jev_gates.py](../../apps/api/src/domains/llm_config/jev_gates.py)) :
0,20 pour le calcul, 0,50 pour le recoupement et pour le travail ouvert, 0,48 pour le
nom lu dans un texte, réglables de 0,02 à 0,50. Le pipeline ne planifie le tour que si
les quatre propriétés sont JUGÉES absentes au-delà de leur marge (une seule porte,
`property_absent`, lue par le verdict et par le banc) ; une propriété présente, un doute, un délai, un quota,
une panne ou l'usage éteint envoient le tour dans la boucle ReAct (`no_decision`).
C'est l'arbitrage du propriétaire : sans fournisseur de décision, le mode automatique
se comporte comme ReAct, et le menu du chat le dit avant le choix (`auto_resolution`).

Le routeur lance le jugement à côté de son analyse et ne l'attend que si l'analyse n'a
rien tranché — un acte, un traitement élément par élément, une compétence, une
référence à un tour précédent ou un calcul sur un autre domaine envoient déjà dans la
boucle — ; sinon il l'annule. Chaque issue est comptée comme celle des autres usages,
la dépense est celle du tour, sous les deux plafonds. Mesuré sur le corpus tenu à
l'écart (`scripts/agents/execution_mode_corpus.py`) : 165 ms de médiane (p90 196 ms)
pour une analyse de 2,8 s menée en parallèle ; l'écart de bout en bout qui reste à
arbitrer est décrit dans l'ADR.

Le jugement seul se requalifie depuis le dépôt :
`task agents:execution-mode:measure -- --draws 2 --budget-eur 0.10` (`--dry-run`
n'appelle rien). Le banc passe par la porte de production avec les marges de
l'instance, sur le compte de preuve, et mesure l'usage même éteint : la
qualification précède l'activation. Il compte comme fuite un cas étiqueté par une
propriété jugée et pourtant jugé planifiable ; un acte, un traitement élément par
élément ou une relance relèvent de l'analyse et sont listés à part. Relevé du
15 novembre 2026 : 192 appels, 0,007 €, aucune fuite, critères déclarés tenus.
À rejouer avant de déplacer le défaut d'une marge. Le banc rapporte aussi, par
propriété, le plus bas score d'un cas étiqueté et le plus haut d'un cas
planifiable (ce sur quoi une marge se choisit), lit les critères qu'une propriété
déclare en plus (`PROPERTY_ACCEPTANCE`) et garde chaque jugement en une ligne de
faits (`--rows-out`). La quatrième question a été qualifiée ainsi en deux tours : le
premier a échoué en validation (« who am I supposed to meet », lu comme les
participants d'une réunion), le second, sur un jeu neuf, est passé sans fuite.

## Catégories et publicité des News

L'usage `news_categories` (« Catégories et publicité des News »,
[ADR-402, amendement (d)](../architecture/ADR-402-News-Owned-Evidence-And-Durable-Paid-Work.md))
pose, pour UN article et en UN appel, quatorze questions Noul sur le titre et le chapô
tels que le lecteur les voit : treize disent de quoi parle l'article, une dit s'il est
publicitaire ou sponsorisé. « Divers » n'est jamais demandé : c'est ce qui reste quand
aucune condition ne tient. L'état transmis est l'article seul
(`{"article": {"title", "lead", "language"}}`), un article par requête : l'échec de l'un
n'annule la réponse d'aucun autre. Les conditions et leurs trois règles vivent dans deux
fichiers de lignes versionnés, assemblés par
[labels/conditions.py](../../apps/api/src/domains/news/labels/conditions.py) ; un test
les tient égales, mots et ordre, aux questions mesurées.

Les deux portes sont des marges (`GateKind.MARGIN`) : une condition TIENT quand sa
probabilité atteint `1 - marge`. 0,30 pour une catégorie (elle tient à partir de 0,70),
0,50 pour la publicité, réglables de 0,05 à 0,50. Une réponse dans la marge ne classe
rien. Une réponse incomplète ne donne aucun verdict. Désactivé, indisponible, refusé par
un plafond ou en panne, l'usage ne juge rien : les catégories et la curation ne sont
plus proposées (`/news/limits`), ce qui est déjà classé reste lisible.

La passe (`labels/automatic.py`) est hors tour : elle sert les comptes dont la collecte
est due. Chaque jugement est payé sur le budget quotidien de News du compte, comme travail
automatique : la passe lit une fois ce qu'il reste (`budget.news_room`) et s'arrête quand
c'est dépensé (ADR-402, amendement (n)). Deux comptes gardent contre un emballement
(`NEWS_LABELLING_BATCH` par passe, `NEWS_LABELLING_DAILY_MAX` par jour UTC), sous les deux
plafonds de la porte. Chaque
passe facturée est UNE exécution, déposée une fois au registre des décisions.

Qualification du 2 décembre 2026, sur `jev-1.14.0`, deux corpus inventés dans les six
langues (68 puis 45 articles) : une catégorie à 0,70 retrouve 62 étiquettes attendues
sur 64 puis 38 sur 43, avec 4 puis 0 étiquettes fausses ; la publicité à 0,50 trouve
24 publicités sur 24 sans écarter un seul article éditorial. Environ 2 850 jetons
facturés et 155 ms par article, soit 0,12 $ pour 1 000 articles. Le relevé, ses limites
et les probabilités par article sont dans
[le dossier de qualification](../superpowers/qualification/news-categories-2026-12-02/README.md).
Se rejoue depuis le dépôt : `task news:labels:measure -- --budget-eur 0.05`
(`--dry-run` n'appelle rien), par la porte de production, sur le compte de preuve, que
l'usage soit activé ou non.

Relue sur `jev-1.16.0` le 18 décembre 2026 (mêmes corpus, cinq tirages) : les deux marges
sont gardées. La publicité lit au moins 0,97 contre 0,03 au plus. Les catégories gagnent
en rappel (toutes les étiquettes attendues du premier corpus, 94 % du second) et perdent
un peu en précision : sept articles reçoivent à 0,88-0,99 une catégorie qu'aucun lecteur
n'avait listée (un biathlon à l'étranger lu « international », le prix d'un musée lu
« divertissement »), hors de portée de toute marge que la porte accepte.

## Durée de vie d'un nouveau souvenir

L'usage `memory_pin` (« Durée de vie des nouveaux souvenirs »,
[ADR-415](../architecture/ADR-415-A-Fact-Lasts-Or-Passes-And-Directives-Are-Always-Read.md))
pose UNE question Noul à chaque fait que l'extraction s'apprête à créer, et à chaque
correction d'un fait ponctuel : est-il pérenne, c'est-à-dire encore vrai et utile à
savoir dans deux ans ? L'extraction décide de CE QUI mérite d'être retenu ; ce jugement
décide de COMBIEN DE TEMPS, sur le fait lui-même et jamais sur son importance ni sur la
fréquence à laquelle il servira (un fait ponctuel peut compter beaucoup). L'état transmis
est le fait seul
(`{"memory", "category"}`, [memory_pin_judgement.py](../../apps/api/src/domains/agents/services/memory_pin_judgement.py)),
un fait par requête, les faits d'une même extraction jugés ensemble, avant que la
transaction d'écriture s'ouvre.

La porte `lasting` est une probabilité (`GateKind.PROBABILITY`), le seul type dont les
deux côtés décident : le fait naît épinglé dès que sa probabilité atteint le seuil, non
épinglé en dessous. Son défaut est celui que déclare `jev_gates.py` (0,10 depuis la
relecture sur `jev-1.16.0`, 0,35 sur `jev-1.14.0`), réglable sur toute l'étendue : à 0
tout fait naît épinglé, à 1 seul un fait jugé certain l'est. Une réponse tranchée l'emporte
sur la durée que l'extraction a proposée. Quand il n'y en a pas (l'usage éteint, le créneau
indisponible, un plafond atteint, une panne, une réponse sans probabilité), la durée
proposée tient, et le fait naît épinglé si l'extraction n'a rien dit (amendement du
21 décembre 2026). La correction d'un fait ponctuel peut lui donner une épingle, jamais
l'inverse. Une règle ou directive n'est jamais interrogée et naît toujours épinglée ; ce
que la personne crée elle-même naît épinglé.

Qualification du 10 décembre 2026, sur `jev-1.14.0`, deux tirages, deux corpus de
48 faits inventés (`scripts/memories/pin_judge_corpus.py`) : sur le corpus de réglage,
tout fait pérenne atteint 0,41 et tout fait ponctuel reste sous 0,36 (un tirage d'un
fait ponctuel à 0,36) ; sur le corpus tenu à l'écart, écrit dans les six langues, 0,48
contre 0,28. Aucun fait pérenne sous le seuil dans l'un ni l'autre : c'est l'erreur
grave, un fait pérenne qui s'effacerait, là où un fait ponctuel gardé ne coûte que de
la place. 192 appels, 0,0036 €, environ 0,00002 € et 250 ms par fait. Deux autres
formulations avaient été écartées la veille sur le corpus de réglage : « important et
pérenne » laissait 7 faits pérennes sous 0,50 (le lieu de vie, une préférence rarement
utile), « encore vrai dans un an » jugeait pérenne une formation de six mois. Se rejoue
depuis le dépôt : `task memories:pin-judge:measure -- --draws 2 --budget-eur 0.05`
(`--dry-run` n'appelle rien), par la porte de production, sur le compte de preuve, que
l'usage soit activé ou non. À rejouer avant de déplacer le défaut du seuil.

Relue sur `jev-1.16.0` le 18 décembre 2026 (ces deux corpus et quarante faits limites
écrits le 15 décembre, cinq tirages) : la version écarte les deux côtés et les place plus
bas. Un fait ponctuel lit 0,14 au plus, un seul au-dessus de 0,08 ; un fait pérenne 0,32
au moins, sauf une formation de cinq ans, lue 0,14 à 0,21. Au seuil lu sur `jev-1.14.0`,
six tirages de faits pérennes se seraient effacés : le défaut est descendu sous tout
tirage de fait pérenne, au prix d'un fait ponctuel (une tendinite soignée quelques
semaines) gardé quatre fois sur cinq.

## Histoire déjà racontée (observation)

L'usage `story_repeat` (« Histoire déjà racontée »,
[ADR-325](../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md),
amendement 2026-12-15 (b)) OBSERVE seulement : rien n'est retenu, retardé ni réécrit sur sa
réponse. Avant qu'une notification d'intérêt parte, chaque histoire que son rédacteur a
choisie est confrontée aux derniers messages d'intérêt envoyés à la personne, tous centres
confondus (au plus `JEV_STORY_REPEAT_MESSAGES_MAX`, sur la durée de la mémoire des histoires
racontées), par une question Noul par histoire, toutes dans la même requête : rapporte-t-elle
un événement qu'un de ces messages a déjà raconté ? Les deux mémoires en place (l'empreinte
de l'adresse et celle du titre, les derniers messages du centre que le rédacteur relit) ne
voient pas le même ÉVÉNEMENT sous le titre d'un autre média raconté pour un autre centre :
combien de fois cela arrive, aucun relevé ne le dit, et c'est ce que l'observation mesure.

L'état transmis est ce que la personne a lu (ses messages, sans leur bloc de liens) et le
titre et le résumé de chaque histoire
([story_repeat.py](../../apps/api/src/domains/interests/story_repeat.py)). La porte `repeat`
est une marge (son défaut, avec la mesure qui l'a fixé :
[jev_gates.py](../../apps/api/src/domains/llm_config/jev_gates.py)) : « déjà racontée » dès
`p >= 1 − marge`, « nouvelle » jusqu'à `p <= marge`. Le rédacteur a raconté l'histoire : sa décision vaut « nouvelle » pour chacune.
Chaque réponse est rangée à côté de cette décision (accord avec le traitement existant) : un
désaccord est une répétition possible, comptée à chaque seuil. L'usage éteint ne lit rien ;
sans message déjà envoyé, rien n'est demandé ; un échec laisse la notification telle quelle.
Le coût rejoint la passe de la tournée qui a écrit le message.

Qualification du 15 décembre 2026, sur `jev-1.14.0`, cinq tirages, deux corpus d'événements
inventés dans les six langues (`scripts/interests/story_repeat_corpus.py`), le second écrit
après que la question et la marge ont été fixées : les histoires déjà racontées lisent au
moins 0,99 puis 0,89, toutes les autres au plus 0,23 puis 0,31 — une étape suivante d'une
affaire racontée, indécise à un tirage sur cinq. Aucun verdict faux sur 195 tirages, y
compris l'événement noyé dans seize messages, raconté en passant, ou sous un titre seul.
Environ 730 jetons, 0,00003 € et 180 ms par histoire. Se rejoue depuis le dépôt :
`task interests:repeat:measure -- --draws 5` (`--dry-run` n'appelle rien), par la porte de
production, sur le compte de preuve, que l'usage soit activé ou non.

Relue sur `jev-1.16.0` le 18 décembre 2026 (mêmes 195 tirages) : marge gardée. Les
histoires déjà racontées lisent au moins 0,95 puis 0,99, toutes les autres au plus 0,12
puis 0,03 ; plus aucune indécise, aucun verdict faux.

## Appréciation de l'échange à côté de l'auto-évaluation (observation)

Après chaque réponse, le modèle qui a répondu déclare une auto-évaluation cachée
(`psyche_eval`, [ADR-253](../architecture/ADR-253-Per-Turn-Expressivity-Annotation.md)) qui fait
évoluer la psyché : ce que ressent la personne, l'énergie de l'échange, qui l'a mené, comment
il s'est passé. Rien ne la contrôlait. L'usage `psyche_appraisal` OBSERVE : il pose les mêmes
quatre questions sur le même échange, en quatre Scores d'une seule requête, sur les niveaux
que décrit la consigne d'auto-évaluation elle-même, et range chaque réponse à côté de la bande
que donne l'auto-évaluation pour la même dimension
([jev_psyche_appraisal.py](../../apps/api/src/domains/agents/services/jev_psyche_appraisal.py)).
Le moteur de la psyché n'en dépend en rien.

Le Score est la troisième primitive que documente le fournisseur : un niveau parmi 2 à 10
niveaux décrits, rendu avec le niveau attendu, la distribution sur les niveaux et une
confiance. Le transport le valide comme les deux autres (les niveaux exactement, une masse
qui fait un), le moteur le range à part (`DecisionAttempt.scores`), une porte de confiance le
juge sur sa confiance, et le panneau de diagnostic le dessine niveau par niveau.

Les valeurs de l'auto-évaluation sont lues sur les mêmes bandes, par des coupures prises dans
les mots de la consigne (documentées dans le module) : valence et initiative lues par leur
signe, car la consigne veut toute friction « négative » et le neutre « strictement 0,0 » ;
énergie et qualité coupées où la consigne place ses bandes ; les cinq niveaux de valence
repliés en négatif, neutre, positif. Sur 136 auto-évaluations réelles du DEV (sept jours,
nombres seulement), 61 % des valences valent zéro et 17 % valent ±0,1 : lues comme neutres,
ces dernières auraient compté un désaccord là où les deux lectures disent « légèrement
positif ». Les énergies s'y lisent surtout engagées (94 sur 136), les qualités pour moitié
partielles (0,4 à 0,7). Rien ne part sans le consentement
psyché sous lequel le tour a tourné, ni pour une source automatisée, un message trivial ou un
tour sans auto-évaluation. L'observation tourne après la réponse : un échec ou une panne ne
touche ni le tour ni la psyché.

Qualification du 15 décembre 2026, sur `jev-1.14.0`, cinq tirages. Corpus de la campagne
(dix-huit échanges, six langues) : valence 80 tirages étiquetés sur 80 dans la bonne bande,
initiative 50/50, énergie 46/60 et qualité 50/65, chaque écart un niveau voisin sur une
étiquette discutable. Douze échanges écrits ensuite (`scripts/psyche/appraisal_corpus.py`) :
tout tirage étiqueté dans sa bande sauf cinq de qualité sur un seul échange (une correction
après un reproche, lue « partielle » à une confiance de 0,35 à 0,43, sous le défaut de la
porte), aucun dans la bande opposée. Environ 0,00003 € par réponse. Se rejoue :
`task psyche:appraisal:measure -- --draws 5`.

Relue sur `jev-1.16.0` le 18 décembre 2026 (les trente échanges, cinq tirages) : niveaux
gardés. Valence 135 tirages étiquetés sur 135 dans la bonne bande, initiative 80/80,
énergie 83/95, qualité 90/95 — les cinq autres sont un seul échange lu dans la bande
OPPOSÉE, chacun sous le défaut de la porte, donc aucun comparé.

## Reclassement des passages des espaces (observation, puis application)

Deux usages, chacun son interrupteur, livrés éteints
([ADR-325](../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md),
amendement 2026-12-21) : `passage_rerank_observation` (« Passages des espaces, observés »)
puis `passage_rerank` (« Passages des espaces, reclassés »). L'administrateur passe de l'un
à l'autre depuis l'écran JEV, sans redéploiement. Les deux partagent un créneau
(`jev_passage_rerank`), un lecteur et ses deux fichiers de questions
([jev_rerank.py](../../apps/api/src/domains/rag_spaces/jev_rerank.py)).

Une recherche dans les espaces de la personne (jamais dans les espaces système) qu'un des
deux usages demande lit aussi deux sortes de candidats qu'aucun seuil sémantique n'a admis
([ADR-242](../architecture/ADR-242-RAG-Hybrid-Fusion-Semantic-Gate.md), amendements
2026-12-21 (b) et 2026-12-24) : les meilleurs passages de la route lexicale hors du lot
sémantique, et les passages les plus proches de la question dans les premiers documents
admis, là où se trouve souvent la réponse à une question qui nomme son document. Chaque
passage déclare la route par laquelle il arrive (`jev_rerank.CandidateRoad`). Une seule
requête par recherche : la question et chaque texte de passage distinct, deux Nouls par
passage — `answers` (le passage donne la réponse) et `useful` (il porte une information qui
sert la réponse).

La requête donne ses places dans un ordre unique (`jev_rerank.rerank_request`, ADR-325,
amendement 2026-12-24) : les plus proches des passages admis et les candidats lexicaux, puis
les candidats par document, puis le reste des passages admis, dans la limite de
`JEV_PASSAGE_RERANK_MAX_PASSAGES` textes et des deux contextes du fournisseur, mesurés par le
prédicat même du transport (`typesafe_client.fits_both_contexts`). Dans une écriture dense,
environ 35 passages de 1 000 caractères la remplissent : ce qui ne tient pas part par la fin.
Une recherche envoie donc au fournisseur 32 passages en moyenne pour cinq servis, 45 pour
dix (23 et 24 avant cet amendement).

La lecture trie par `answers + useful`, puis par l'ordre livré. Un passage dont
`useful` n'atteint pas la porte (son défaut et sa mesure :
[jev_gates.py](../../apps/api/src/domains/llm_config/jev_gates.py)) est écarté du contexte
qu'un message reçoit d'office : c'est le seul endroit où un verdict JEV retire un résultat,
une exception voulue par le propriétaire. Une recherche demandée — par un tour, avec l'outil
de documents, ou par la personne, dans l'assistant de rédaction — garde tous les passages
qu'elle a admis, dans l'ordre de JEV (amendement 2026-12-23 (c) : lu en production le jour
de l'allumage, 2 des 17 recherches demandées par les tours n'avaient servi aucun passage, et
une recherche demandée n'a pas de seconde chance). L'appelant déclare le cas
(`retrieve_rag_context(unasked=True)`) ; un seul le fait, les documents donnés d'office à un
message. Un candidat lexical ou par document, qu'aucun seuil sémantique n'a admis, n'entre
que par la porte, dans les deux cas. La porte réglée à 0 garde tous les candidats. Un passage admis que la
requête n'a pas eu la place de lire suit ceux que JEV a classés, dans l'ordre livré, quand la
recherche est demandée : elle sert autant de passages qu'on lui en demande, quel que soit ce
nombre. Il reste hors du contexte donné d'office, où un passage doit mériter sa place.

- **Observation** : la recherche répond d'abord avec l'ordre livré ; la requête part
  ensuite, en arrière-plan, sur un run à elle, facturée à la personne. Chaque passage est
  rangé à côté de ce que LIA a servi (accord avec le traitement existant : dans les cinq
  de JEV, dans les cinq servis). L'issue est « observed ».
- **Application** : la requête part dans le tour, sur son run, et l'ordre servi est celui
  de JEV. L'issue est « reranked » ; un échec, le plafond ou une réponse incomplète servent
  l'ordre livré (« unavailable », « skipped », « unread »). La ligne de journal
  `rag_rerank_completed` dit quelle règle a lu la réponse (`unasked`) : pour une recherche
  demandée, `floored` ne compte que des candidats qu'aucun seuil n'a admis, jamais un
  passage admis. `no_room` compte les candidats que personne n'a jugés, la requête étant
  pleine. `lexical_kept` se lit dans l'ordre de JEV, avant la coupe au budget de texte ; ce que
  la recherche rend vraiment est sur sa propre ligne, `rag_retrieval_complete` :
  `document_candidates_returned` y compte les passages rendus que seule la lecture par
  document a apportés.
- Les deux allumés, l'application seule demande.

Sous l'usage d'observation, l'écran affiche un compteur provisoire
(`JevUsageSpec.observation_window`) : « Observation : jour N sur 7 · M observations sur 120 »,
puis « OK : assez observé pour décider » après sept jours depuis la première observation, ou
dès 120 recherches observées (le volume de sept jours mesuré en production le 18 décembre
2026). Il compte depuis la première observation et non depuis l'interrupteur, et ne bascule
rien ; l'observation est retirée une fois la décision prise.

Qualification des 18 et 21 décembre 2026, sur `jev-1.16.0`
([dossier](../superpowers/qualification/jev-passage-rerank-2026-12/README.md)) : sur le banc de
la documentation publique (`apps/api/scripts/rag_bench/`), bon passage en premier 69,6 %
contre 48,0 % pour l'ordre livré, dans les cinq 84,8 % contre 70,4 % ; aucun bon passage
écarté jusqu'à 0,55, un message hors sujet reçoit 0,52 passage à 0,30 (2,07 sans
reclassement) ; l'ordre des candidats dans la requête ne biaise rien. Depuis le 24 décembre
2026, avec la requête ci-dessus, sur 323 questions tenues à l'écart, chacune demandée avant
et après : bon passage servi pour 301 contre 287 à dix passages, aucune perdue, et pour 291
contre 282 à cinq ; à 0,30, aucun bon passage écarté. Une recherche coûte environ 0,0006 €
à cinq passages et 0,0008 € à dix, pour 224 et 257 ms depuis le poste. Se relit
gratuitement :
`python -m scripts.jev_practices.requalify --models jev-1.16.0 --usage
passage_rerank,passage_rerank_observation` (dans un conteneur de l'image de dev).

## Souvenirs à avoir en tête

Un usage, son interrupteur, livré éteint
([ADR-325](../architecture/ADR-325-JEV-Bounded-Decisions-With-Hot-Switches-And-Accounted-Fallbacks.md) et [ADR-313](../architecture/ADR-313-Long-Term-Memory-As-An-Active-Lookup.md),
amendements 2026-12-22 et 2026-12-23) : `memory_selection` (« Souvenirs à avoir en tête,
ajoutés »). L'administrateur l'allume et l'éteint depuis l'écran JEV, sans redéploiement. Il
a un créneau (`jev_memory_selection`), un fichier de question
(`jev_memory_in_mind_question.txt`) et un lecteur
([memory_selection.py](../../apps/api/src/domains/agents/services/memory_selection.py)).

La recherche par ressemblance sert à un tour les faits proches du message. Le juge lit, en
une seule requête, le message et les faits de la personne les plus proches de lui — au plus
`JEV_MEMORY_SELECTION_MAX_FACTS`, et autant qu'il en tient dans une requête : la taille est
tenue par l'estimation du transport
([jev_items.py](../../apps/api/src/infrastructure/llm/jev_items.py)), les faits les plus
lointains sont laissés de côté, la requête n'est jamais refusée pour sa taille. Un Noul par
fait : est-ce un fait qu'un assistant devrait avoir en tête pour répondre au message. Un fait
est retenu à partir de la porte `in_mind` (son défaut, sa borne basse et sa mesure :
[jev_gates.py](../../apps/api/src/domains/llm_config/jev_gates.py)). Le juge **ajoute** à ce
que la recherche sert ; il ne retire rien. Les consignes ne lui sont jamais montrées (elles
sont lues entières, ADR-415) ; les souvenirs douloureux le sont comme les autres : c'est le
rendu du profil qui les traite à la réponse.

- La requête part dans le tour, sur son run : tous les faits proches, ceux que le profil
  sert compris, comme à la qualification. La réponse ne dépend donc pas de la construction
  du profil qui a demandé. Aucune requête ne part quand aucun fait lu ne pourrait être
  ajouté. Les faits retenus que le profil ne sert pas le rejoignent dans la limite de
  `MEMORY_MAX_RESULTS`, comptent comme rappelés (ADR-415) et pèsent sur l'état émotionnel.
  L'issue est « judged » ; un échec, le plafond de dépense ou une réponse incomplète rendent
  le profil habituel (« unavailable », « skipped », « unread »).
- Un tour qui construit son profil plusieurs fois (préchargement à l'entrée du routeur, mise
  en place ReAct, complément du nœud de réponse) demande une seule fois ; une panne coûte le
  délai du créneau une fois par tour.
- Une décision écrit une ligne de journal `memory_selection_completed` : faits lus, retenus,
  ajoutés (`additions`), servis et non retenus, faits ponctuels que le juge rappelle seul,
  zone sensible atteinte par ses seuls ajouts, coupe au plafond — et jamais un mot d'un
  message ni d'un souvenir.
- Ce que l'usage a fait se compte aussi durablement, un jour à la fois
  ([ADR-374](../architecture/ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md),
  amendement 2026-12-23) : trois sommes que l'usage déclare au registre
  (`JevUsageSpec.tallies`) et alimente par la porte `count_jev_tally` — `added_facts`,
  `passing_facts_recalled`, `safety_alerts`. Elles sont comptées une fois par tour, par la
  construction qui a demandé, sur ce que son profil a réellement gagné (après la coupe à la
  place disponible, et pesé comme le profil se pèse : les faits seuls). L'écran les affiche
  dans le volet de l'usage : « Souvenirs ajoutés », « Faits ponctuels rappelés », « Zone
  sensible atteinte par un ajout ». C'est ce que lit l'analyse faite après coup : l'usage
  s'allume sans fenêtre d'observation (règle du propriétaire, 2026-12-23).
- Là où deux usages partagent un créneau (les passages reclassés), l'écran rend à chacun ses
  appels, son coût et sa latence d'après le nom sous lequel chaque appel est inscrit
  (`jev_<usage>`), jamais d'après le créneau seul (`jev_statistics_read._spend_owners`).

L'instantané de debug d'un tour (`memory_context`) dit, pour chaque fait du profil, s'il
vient de la recherche ou du juge, et la probabilité que le juge lui a donnée.

Qualification du 22 décembre 2026, sur `jev-1.16.0`
([dossier](../superpowers/qualification/jev-memory-selection-2026-12/README.md)) : sur des
corpus inventés en six langues, au pire tirage, le juge retient 66 faits nécessaires sur 72,
61 sur 70 et 43 sur 49, là où la recherche en sert 15, 27 et 7 ; sur 112 tours réels d'un
compte, les réponses comparées sont meilleures pour 22 messages et moins bonnes pour 5.
Limite connue et dite : un message qui parle d'un homonyme d'une personne présente dans les
souvenirs fait retenir les faits de cette personne. Environ 0,0003 € et 170 ms pour 40
faits, 0,0013 € et 310 ms pour 200, depuis le poste. Se relit gratuitement :
`python -m scripts.jev_practices.requalify --models jev-1.16.0 --usage memory_selection`
(dans un conteneur de l'image de dev).

Joué sur l'instance de développement le 22 décembre 2026 (soixante tours : dix messages
d'un corpus inventé, juge éteint puis allumé, sur les deux moteurs) : les faits nécessaires
présents dans le profil passent de 8 à 26 sur 26, aucun fait servi n'est perdu, une requête
par tour (médiane 182 à 189 ms, pire 370 ms), et le premier mot de la réponse n'arrive pas
plus tard à la précision de la mesure.

## Qualification avant activation

Le [bilan des lots 4 à 8](../superpowers/plans/2026-09-29-jev-lots-4-8.md)
distingue tests, appels synthétiques réels et observations dev. Les scripts de
mesure utilisent les prompts et projections livrés. Les corpus indépendants ne
prouvent pas une absence universelle d'erreur ; les concentrations ne sont pas
des taux d'exactitude. Les écarts entre extraction JEV et extraction existante
interdisent à ce stade de supprimer les extractions automatiquement.

Avant chaque MEP, activer un seul usage sur dev, comparer des lectures OFF/ON à
contexte égal, vérifier qualité et repli dans le debug, puis valider coûts et délais
avec le rapport de parcours.

### Relevé synthétique du 4 octobre 2026

Les appels réels autorisés sur le corpus synthétique des usages enregistrés ont
comparé les builders produit à des questions plus courtes. La variante courte
n'a pas été retenue : certaines décisions fortement concentrées régressaient sur
les comparaisons numériques réservées au code et sur une initiative dont l'état
ambigu exigeait l'évaluateur complet. Raccourcir une question ne suffit pas à
améliorer sa composition ni à établir une économie applicative.

Le contrôle de portée HITL a été calibré sur 12 cas, puis vérifié sur 24 nouveaux
cas dans six langues. Les neuf sélections utiles admises par la baseline restent
admises ; les quatre admissions incorrectes sont bloquées et aucune demande
ambiguë du holdout n'est admise. Ce résultat vient de la composition des jugements,
sans réduction du seuil par objet. Le coût natif HITL augmente de 15,3 % ; les
médianes observées sont d'environ 229 ms pour la baseline et 231 ms pour le candidat.
Une observation par état et variante, sur des données entièrement synthétiques,
ne prouve ni la précision en production ni un gain de latence de bout en bout.

Les 200 appels réussis de cette campagne ont coûté au total 0,012177060 USD,
en incluant les reprises de langue et les expériences séparées. Les gardes étaient
rejouées hors exécution : aucun e-mail ni enregistrement réel n'a été modifié.
Les previews restaient alors des qualifications diagnostiques des données canoniques ;
les observateurs laissaient alors fonctionner leur extracteur génératif (ils sont retirés
depuis le 2026-12-23).

Le relevé agrégé de production du même jour, arrêté à 10:30:30 UTC, contient 29
appels natifs : 28 succès et une réponse invalide comptabilisée. Les trois essais
`initiative_utility` (usage retiré depuis, ADR-374) ont tous été suivis de
l'évaluateur génératif ; aucune économie d'appel génératif d'initiative n'est donc
observée dans ce relevé. Ce constat
ne transforme ni un succès natif en décision acceptée, ni un diagnostic en travail évité.
