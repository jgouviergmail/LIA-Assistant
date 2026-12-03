# Stream — journal d'analyse et preuves

**Session :** 2026-11-30, Windows, workspace `D:/Developpement/LIA`.
**Révision :** clôture des trois réserves le 2026-12-01, [preuve complémentaire](2026-12-01-media-stream-closure.md).
**Mandat :** analyse préalable uniquement, inline, sans Git ni sous-agent.
**Livrables :** [analyse](2026-11-30-media-stream-analysis.md),
[plan TDD](2026-11-30-media-stream-plan.md),
[mesures structurées et empreintes des sources](2026-11-30-media-stream-measurements.json).

Les mesures portent sur un échantillon de données publiques et sur le socle existant.
Aucune interface, migration, route, préférence ou configuration métier n'a été modifiée.
Les scripts de sonde et logs restent dans `.tmp/stream-analysis-20261130/` ; les conclusions
utiles et leurs limites sont conservées ici. Aucun appel de modèle, envoi de message,
notification ou déploiement n'a été effectué.

## 1. Sources de décision consultées

- Instructions AGENTS fournies, CLAUDE racine et frontend ; recherche des instructions locales
  backend. Pas de second CLAUDE backend trouvé dans le périmètre inspecté.
- Mémoire projet conventionnelle sous `~/.claude/projects/<projet>/memory/` :
  index, analyse Media, retour d'ergonomie phone-first, dimensionnement IA à ce qui est montré
  et interdiction de sacrifier le contexte nécessaire pour réduire le coût. Aucun fichier
  mémoire modifié. Aucune ancienne preuve prise pour une preuve du code actuel.
- Skills architecture, brainstorming et writing-plans appliqués ; les contraintes explicites
  inline/sans Git/analyse seule priment sur leurs propositions de délégation ou de commits.
- Contrat Media, ADR-401, ancienne spécification Media et plan du 26/11, plan de carte d'accueil
  du 30/11. L'ancien document de design prévoyait certaines formes qui ne correspondent pas
  au code présent : notamment watchlist et domaines. Les décisions suivent le code.
- Client TMDB ; modèles, cache/parseurs, vues, origines, images, liste personnelle, préférences,
  routeurs, IA et Ce soir ; manifests/outils, contexte, types sémantiques, taxonomy, trust,
  capability et effacement utilisateur ; page/hook/writer/fiche/URL/réglages/accueil web.
- Primitives `redis_claim`, `shared_flight`, tâches en arrière-plan et shutdown ; porte de
  dimensionnement de prompts et délais des slots ; forme des timeouts des hooks/API web.

Un sous-ensemble des fichiers structurants possède une empreinte SHA-256 dans les mesures
structurées. Ce sous-ensemble ne constitue pas un gel complet du checkout : des travaux
concurrents existent. Aucune commande Git n'a été lancée directement ; l'audit documentaire
natif consulte l'index en lecture seule. Aucun état Git n'a été modifié.

## 2. Vérification du fournisseur

### Protocole

La clé TMDB déjà configurée a été lue localement et utilisée seulement auprès de
`api.themoviedb.org/3`. Elle n'a été affichée ni enregistrée dans les artefacts. Les fichiers
de réponses conservent chemin, paramètres non secrets, code HTTP, taille et durée.

Première sonde : 15 lectures de référentiels (régions et fournisseurs de sept pays × deux types),
32 lectures Discover (huit plateformes × deux types × deux cohortes), vérification des offres
de 486 identités uniques, puis six fiches : **539 GET réussis**.

Paramètres des cohortes françaises :

```text
watch_region=FR
language=fr-FR
with_watch_providers=<identifiants de la plateforme séparés par |>
with_watch_monetization_types=flatrate  OU  free|ads
include_adult=false
page=1
recent: sort_by=popularity.desc, date.gte=2025-05-30, date.lte=2026-11-30
rated: sort_by=vote_average.desc, vote_count.gte=200, date.lte=2026-11-30
date = primary_release_date pour movie ; first_air_date pour tv
```

Le nombre 200 est un paramètre expérimental de cette sonde, proposé ensuite comme réglage
Stream. Il ne prétend pas décrire la constante Cinema existante. Les dix-huit mois sont
calendaires ; la borne supérieure est fixée au jour du mandat, pas à une horloge changeante
pendant l'exécution.

Contre-sonde : listes globales de fournisseurs, Discover France236 sans date/plancher avec
trois variantes de monétisation, puis deux fiches connues avec offres : **10 GET réussis**.
Vérification titre par titre des sept identités supplémentaires France.tv : **7 GET réussis**.
Total de qualification distante : **556 réponses HTTP 200**, aucun 429 reçu. Les premières
tentatives en sandbox ont échoué sur la connectivité ; elles ne sont pas incluses dans ce total.

Commandes exécutées depuis la racine, chaque script séparément :

```powershell
apps/api/.venv/Scripts/python.exe .tmp/stream-analysis-20261130/probe_tmdb.py
apps/api/.venv/Scripts/python.exe .tmp/stream-analysis-20261130/inspect_evidence.py
apps/api/.venv/Scripts/python.exe .tmp/stream-analysis-20261130/verify_france.py
```

Exécution réseau autorisée par l'élévation du bac à sable, sans rejet de l'approbation automatique.
Exit 0 pour les trois exécutions abouties. La première sonde borne sa concurrence à trois et
ajoute un délai de courtoisie ; ce n'est pas le client de production ni un benchmark de débit.

### Résultats et contre-exemples

| Observation | Preuve et portée |
|---|---|
| 486 œuvres distinctes sur les pages de 20 résultats | 252 films, 234 séries ; toutes ont au moins une offre autorisée FR dans cet échantillon. 53 œuvres appartiennent à plusieurs plateformes. |
| Aucune appartenance erronée dans cette première sélection | Résultat limité à ces requêtes ; la contre-sonde démontre qu'on ne peut pas généraliser ce succès. |
| Sept œuvres France.tv hors cohortes principales | Un film et six séries, toutes avec l'offre 236 dans `ads`. Leurs dates sont antérieures à la fenêtre et leurs votes inférieurs à 200. |
| Référentiel France.tv incomplet | 236 absent des listes FR et globales movie/tv, mais présent dans les sept réponses d'offres. Les identifiants 2400 et 2535 sont des chaînes payantes distinctes et ne doivent pas le remplacer. |
| Mauvaise inférence Discover reproductible | `/discover/tv` avec fournisseur 236 et mode flatrate retourne 99288. Sa fiche FR n'a pas 236/flatrate : 236 est dans ads, 119/381 dans flatrate. |
| CN non couvert dans le référentiel observé | CN absent de `/watch/providers/regions` ; listes movie/tv pour CN : HTTP 200, zéro fournisseur. Cela ne remet pas en cause la langue d'interface chinoise. |
| Variantes régionales | Prime9 observé GB/DE/US, Prime119 FR/ES/IT ; Prime2100 observé dans les six pays couverts. Netflix1796 absent du référentiel IT. |
| Métadonnées série incomplètes | Les trois séries échantillonnées n'ont aucune `episode_run_time`, mais un dernier épisode porte une durée. Deux n'ont aucun trailer YouTube officiel ; l'une n'a pas de classification FR. |

Identités France.tv vérifiées : `movie:1381419`, `tv:99288`, `tv:123881`, `tv:212252`,
`tv:214119`, `tv:239927`, `tv:284180`. Leur présence est un constat du 30/11, pas une fixture
vivante que la CI devra interroger. Le contre-exemple de mode doit devenir une fixture minimale
hermétique, avec les deux offres concurrentes préservées.

Fichiers bruts locaux : `tmdb-responses.json`, `tmdb-verified.json`, `tmdb-summary.json`,
`tmdb-followup.json`, `tmdb-inspection.json`, `tmdb-france-verification.json` dans le dossier
temporaire précité. Horodatage de la sonde principale : 22:26:54 UTC ; écritures des deux
contre-sondes : 22:28:47 et 22:36:01 UTC.

### Dimensionnement HTTP

Simulation hors réseau : conserver les N premiers candidats de chaque page Discover capturée,
dédupliquer, puis compter les lectures d'offres nécessaires à froid. Inventaires, images,
fiches, origines éventuelles et retries exclus.

| N par cohorte | Candidats distincts | Requêtes de base : 32 + candidats |
|---|---:|---:|
| 4 | 99 | 131 |
| 6 | 146 | 178 |
| 8 | 195 | 227 |
| 10 | 244 | 276 |
| 12 | 292 | 324 |
| 16 | 390 | 422 |
| 20 | 486 | 518 |

Avec N=8 et le complément France.tv : **202 œuvres = 99 films + 103 séries**, et
**236 requêtes froides = 32 + 195 + 2 + 7**. C'est une simulation de politique sur des réponses
réelles, pas la mesure d'un service Stream implémenté. Les requêtes d'origines si un filtre
les exige, les pages de recherche explicite et les ouvertures de fiches s'ajoutent séparément.

La sonde principale a reçu 15 751 556 octets ; médiane HTTP 95 ms, p95 108 ms, somme des
durées individuelles 53 205 ms. La somme n'est pas une durée de parcours utilisateur.
Les restrictions du client et le réseau de production peuvent produire d'autres durées.
Au débit nominal actuel du shaper, l'ordre de grandeur minimal de 236 lectures dépasse déjà
le délai d'attente partagé de Cinema : le plan ne transpose pas ce délai au constructeur long.

Une combinaison pays/langue continuellement lue renouvelle au plus son instantané à l'échéance
de fraîcheur, sauf refresh explicite limité. Plusieurs comptes partageant cette combinaison
doivent partager le même travail. Les offres sans langue sont réutilisables entre langues.
Aucun préchauffage systématique de tous les pays × toutes les langues n'est prévu.

## 3. Simulations locales et tokens

Commande :

```powershell
$env:TIKTOKEN_CACHE_DIR = 'D:\Developpement\LIA\.tmp\stream-analysis-20261130\tokenizer-cache'
apps/api/.venv/Scripts/python.exe .tmp/stream-analysis-20261130/simulate_design.py
```

Le premier essai a échoué faute d'accès réseau au vocabulaire public du tokenizer. Le
téléchargement de ce seul vocabulaire a ensuite été autorisé ; aucun texte de fiche n'a été
envoyé à un service de modèle. Résultat : **exit 0, douze assertions de simulation satisfaites**.

Ces assertions vérifient identité typée, mois/fins de mois/bissextile, exactitude du
contre-exemple fournisseur/mode, sept offres France.tv gratuites, complément hors récents et
hors plancher de votes, disjonction des sélections, comptes 195/202, plateformes vérifiées et
partition des pages d'un instantané figé. Elles ne prouvent ni concurrence Redis ni migration SQL.

| Détail échantillonné | Réponse brute, tokens | Projection de faits, tokens |
|---|---:|---:|
| movie1595124 | 20 758 | 264 |
| movie1458300 | 31 491 | 209 |
| movie1551025 | 11 685 | 229 |
| tv293607 | 8 137 | 272 |
| tv244447 | 6 619 | 270 |
| tv291507 | 16 490 | 232 |
| tv1396 | 25 317 | 216 |
| movie550 | 64 961 | 289 |

Projection : identité, titres, date, synopsis **entier dans cet échantillon**, genres,
créateurs/réalisateurs, huit membres du casting, durées connues, note et votes. Les synopsis
échantillonnés comptent 159–481 caractères : ce n'est pas un test de la longueur maximale.
La somme des deux plus grandes projections est 561 tokens, sans prompt ni schéma. Les 195
œuvres avec synopsis/plateformes représentent 23 025 tokens. Tokenizer : `o200k_base` ; il
s'agit d'un budget indicatif local, pas de l'usage facturé par chaque fournisseur.

Les scénarios de fenêtre maximale, six langues, seuil exact, quotas et paiements concurrents
sont des tests du produit à ajouter dans L9. Aucun montant de production n'est extrapolé à
partir des modèles par défaut.

Contre-lecture locale complémentaire, exit 0 : sur toutes les entrées Discover capturées
(doublons inclus), `origin_country` manque aux 280 entrées movie et existe sur les 261 entrées
tv. Cela impose une lecture d'origine des films à la demande ; les 236 appels du catalogue
de base n'incluent pas cet enrichissement. Dans la sélection simulée, il concerne au plus
les 99 films avant réutilisation du cache d'origines existant.

## 4. Tests frais du socle

### Backend Media et dépendances ciblées

Depuis `apps/api` :

```powershell
.venv/Scripts/python.exe -m pytest tests/unit/domains/media tests/unit/domains/connectors/clients/test_tmdb_client.py tests/unit/domains/agents/tools/test_media_tools.py tests/unit/domains/agents/tools/test_media_watchlist_tools.py tests/unit/domains/briefing/test_media_card.py tests/unit/domains/radio/test_media.py --no-cov -q -o cache_dir=D:/Developpement/LIA/.tmp/stream-analysis-20261130/pytest-cache --basetemp=D:/Developpement/LIA/.tmp/stream-analysis-20261130/pytest-tmp
```

**Exit 0 — 839 passed, 13,48 s.** Log : `backend-tests.log` dans le dossier de sonde.
Les cinq tests `radio/test_media.py` concernent le stockage de fichiers audio, pas le domaine
Media TV/Cinema : ils sont inclus par proximité de nom, sans servir de preuve d'une intégration
Stream-radio. Les 834 autres couvrent le périmètre ciblé Media/client/outils/accueil.

### Coordination existante

Depuis `apps/api` :

```powershell
.venv/Scripts/python.exe -m pytest tests/unit/infrastructure/locks/test_redis_claim.py tests/unit/infrastructure/utils/test_shared_flight.py tests/unit/infrastructure/utils/test_shared_flight_liveness.py --no-cov -q -o cache_dir=D:/Developpement/LIA/.tmp/stream-analysis-20261130/pytest-cache --basetemp=D:/Developpement/LIA/.tmp/stream-analysis-20261130/coordination-tmp
```

**Exit 0 — 54 passed, 2,50 s.** Log : `coordination-tests.log`. Le test existant autorisant
une reconstruction après perte d'owner confirme pourquoi `shared_flight` ne doit pas envelopper
aveuglément la construction Stream ou un appel IA payé. Ces TU ne sont pas le futur test de
publication Stream sur Redis réel.

### Frontend

Depuis la racine :

```powershell
task test:frontend -- src/components/media src/lib/media src/components/dashboard/cards/__tests__/MediaCard.test.tsx
```

**Exit 0 — 17 fichiers, 234 tests, 26,74 s.** Log : `frontend-tests.log`.
La tâche native neutralise l'URL d'API d'environnement comme prévu par le dépôt.

Total des tests automatisés du socle exécutés ici : **893 backend + 234 frontend**.
Pas de résumé de warnings pytest/Vitest ni de stderr après résumé observé dans ces logs.
Les logs WARNING de scénarios de panne injectée ne sont pas des warnings de ressources.
Aucun test d'intégration PostgreSQL, aucune migration, aucun build de production et aucun
test browser de Stream exécuté : il n'existe pas encore de code Stream.

## 5. Environnement et inspection visuelle

Lecture de l'état Docker seulement : web/API de développement démarrés ; au relevé initial,
`lia-api-dev` est marqué unhealthy, PostgreSQL et Redis healthy. Un autre travail de preuve
debug est présent. Aucun service redémarré ni base personnelle modifiée. La permission Docker
a nécessité une élévation de lecture, autorisée ; aucune conclusion de santé de production.

La capture locale `apps/web/public/screenshots/proof/media-cinema.png` a été ouverte : grille
d'affiches, contrôles et identité de la section donnent une référence de composition. C'est
une capture préexistante, pas l'état de la page actuelle, pas une preuve mobile et pas une
maquette approuvée de Stream. Le futur contrôle visuel doit porter sur ses propres captures.

## 6. Références officielles utilisées

- Syntaxe Discover et dates : [films](https://developer.themoviedb.org/reference/discover-movie)
  et [séries](https://developer.themoviedb.org/reference/discover-tv).
- Offres régionales, lien fourni et attribution JustWatch :
  [film](https://developer.themoviedb.org/reference/movie-watch-providers) et
  [série](https://developer.themoviedb.org/reference/tv-series-watch-providers).
- Référentiel de plateformes : [Movie providers](https://developer.themoviedb.org/reference/watch-providers-movie-list).
- Backpressure : [Rate limiting](https://developer.themoviedb.org/docs/rate-limiting).
- Conditions de clé, attribution TMDB et distinction usage commercial :
  [FAQ TMDB](https://developer.themoviedb.org/docs/faq). Aucune validation juridique ou licence
  commerciale de l'instance n'a été déduite de la présence d'une clé fonctionnelle.

## 7. Contrôle documentaire et limites finales

Contrôle historique du premier état : `task lint:docs:preview`, **exit 0** après rédaction
des livrables initiaux et ajout à l'index. Il ne qualifie pas la révision supplémentaire ci-dessous.
Zéro lien cassé, chemin obsolète ou orphelin dans la documentation vivante ; aucun fait cité
en dérive ; maps et langue conformes. Les chemins de fichiers futurs explicitement nommés
dans le plan sont classés comme propositions, pas comme chemins vivants manquants.
Les douze empreintes des fichiers sources structurants ont été recomparées : aucune différence
depuis la capture des mesures. Ce contrôle ne prétend pas figer le reste du workspace.

La revue inline a précisé le refresh explicite, le filtre d'origine à la demande, le cas
catalogue froid dans le chat, la clé de résultat `series`, le timeout IA et l'identité du clic.
Les mesures distantes restent datées du 30/11 ; la clôture documentaire intervient le 01/12.
Les nouveaux documents décrivent une proposition ; les guides du produit ne sont pas modifiés
pour annoncer Stream déjà livré. L'index relie les trois livrables sans déplacer les travaux
concurrents. Les mesures JSON rendent les calculs et le périmètre des empreintes consultables.

La preuve distante est ponctuelle et limitée : aucun abonnement réel ni lancement de vidéo
n'a été vérifié ; aucune disponibilité par saison, audio ou sous-titres ne peut être promise.
Les suites existantes vertes et les simulations n'autorisent ni un verdict « 100 % » ni un
statut de fonctionnalité prête pour production. Le plan nomme les preuves restantes par lot.

## 8. Révision du 01/12 : les trois contrats fermés

L'expiration des observations est désormais conservée dans chaque projection. L'admission
globale couvre tous les travaux Stream de fond, reprend en quarantaine après perte de son
autorité et ne dépend pas du shaper permissif pour imposer ses bornes. Le reçu de geste IA
est durable en PostgreSQL ; le cache de réponse n'autorise jamais une seconde exécution.

La [clôture détaillée](2026-12-01-media-stream-closure.md) contient les décisions, réglages,
contre-exemples, commandes, durées et limites. Les [résultats JSON](2026-12-01-media-stream-proof/results.json)
conservent 120 combinaisons temporelles, 15 scénarios de charge, les épreuves Redis et
PostgreSQL réels et la relecture après redémarrage. Le fournisseur IA est une coroutine
locale comptée : aucun modèle réel ni service LIA ne participe à ce laboratoire.

Les preuves isolées ne cochent aucune case L1–L11. Le plan ajoute les points d'intégration
exacts : CAS des observations, permis par tentative TMDB, états `deferred`, reprise et
horloges du navigateur, migration des reçus, UUID obligatoire sur les quatre POST IA,
lecture d'issue authentifiée, comptabilité stable et maintien du reçu après perte du cache.

Aucune commande Git, directe ou indirecte, n'est exécutée pour cette révision. L'audit natif
de documentation consulte l'index : il n'est pas relancé sous ce mandat. Le contrôle final
porte sur les liens locaux des documents modifiés, la cohérence des contrats et les scripts
du laboratoire avec Ruff/Black ; son périmètre est enregistré dans la clôture. Les tests
produit exécutés au premier état restent des preuves datées du socle, pas de nouveaux tests
de Stream. Les services de preuve sont supprimés après vérification de leur propriété.
