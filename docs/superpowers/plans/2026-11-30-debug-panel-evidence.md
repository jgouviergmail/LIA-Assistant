# Panneau de diagnostic — journal de l'analyse

Date : 2026-11-30. Objet : établir l'état actuel et les oracles de la refonte.
Ce journal ne constitue pas une qualification du futur panneau.

Liens : [analyse](2026-11-30-debug-panel-analysis.md), [plan TDD](2026-11-30-debug-panel-plan.md),
[simulations et décision](2026-11-30-debug-panel-simulations.md).

## 1. Périmètre effectivement réalisé

- Lecture des instructions racine et frontend, des règles de design LIA et de la mémoire projet
  pertinente ; application des compétences de cadrage et de rédaction de plans.
- Inspection inline des composants, hooks, handlers, reducer, schémas, routes, collecteurs,
  producteurs de contexte, extractions, comptabilité, registres et transport distribué.
- Contre-vérifications des dépendances métier cachées derrière le nom `debug`, de l'identité déjà
  disponible, de la présence de sections récentes et du périmètre des compteurs de coût.
- Exécution de suites existantes et de sondes locales sur les fonctions réelles, avec données
  synthétiques. Aucun changement de code métier ou de tests permanents du produit.
- Rédaction des quatre documents datés et d'une entrée dans l'index. Aucune opération Git,
  aucun sous-agent, aucun appel d'inférence, aucun changement de configuration permanente.
- Après contre-revue : protocole de laboratoire, Redis jetable réel, processus distincts,
  simulations adversariales et mesures comparatives ; résultats et nettoyage au § 7.

Les sondes et leurs sorties sont locales, dans `.tmp/debug-panel-analysis-20261130/` ; elles ne
constituent pas un nouveau gate CI. Le répertoire contient `test_backend_probes.py`,
`frontend-probes.test.ts`, `vitest.config.mts` et les logs des dernières exécutions. Les commandes
ci-dessous permettent de refaire les mesures sur ce workspace, sans prétendre que ces fichiers
temporaires sont déjà distribués dans un clone.

## 2. Suites et résultats

| Groupe | Résultat observé | Portée |
|---|---|---|
| Frontend existant ciblé | Exit 0 ; 35 fichiers, 372 tests réussis ; 21,30 s | Composants debug, hook JEV, reducer side channels, handlers SSE. |
| Backend existant ciblé | Exit 0 ; 43 tests réussis ; 1,61 s | Catalogue/performed effects/extractions/register delivery/droits/JEV. |
| Backend élargi, premier essai | Exit 1 ; 76 réussites, 36 échecs ; 9,65 s | Vocabulaire `tiktoken` absent du cache temporaire sandbox ; tentative de téléchargement bloquée par résolution DNS. |
| Backend élargi, prérequis fourni | Exit 0 ; 112 tests réussis ; 0,87 s | Même sélection ; vrai vocabulaire local contrôlé par SHA-256, aucune substitution du tokenizer. |
| Sondes backend | Exit 0 ; 5 tests réussis ; 0,20 s | Caractérisation des durées/statuts, cache, chemin d'analyse des intérêts, révisions journaux. |
| Sondes frontend finales | Exit 0 ; 1 fichier, 6 tests réussis ; 1,41 s | Stockage masqué, mauvais destinataire, doublons, malformed section et sens de coupe. |

Cela représente **538 tests réussis sur les sélections de la première analyse**, dont 11 sondes qui prouvent
le comportement actuel, parfois défectueux. Ce nombre n'est ni la taille de la suite globale,
ni un taux de couverture, ni une preuve que la cible est implémentée. Aucun avertissement de
ressource/coroutine ni stderr post-résumé n'apparaît dans les sorties finales examinées.

### Frontend existant — depuis la racine

```powershell
task test:frontend -- src/components/debug src/hooks/__tests__/useJevDebug.test.ts src/reducers/__tests__/chat-reducer.side-channels.test.ts src/lib/sse-handlers/__tests__
```

La task est utilisée pour conserver le traitement des variables frontend prévu par le dépôt.

### Backend ciblé — depuis apps/api

```powershell
.\.venv\Scripts\python.exe -m pytest tests/unit/domains/agents/services/streaming/test_debug_metrics_tool_selection.py tests/unit/domains/agents/services/streaming/test_debug_performed_effects.py tests/unit/domains/agents/services/streaming/test_extraction_debug.py tests/unit/domains/agents/api/test_register_debug_delivery.py tests/unit/domains/system_settings/test_debug_access.py tests/unit/infrastructure/llm/test_jev_debug.py tests/unit/infrastructure/llm/test_jev_debug_flow.py --no-cov -q
```

### Backend élargi — depuis apps/api

```powershell
$env:TIKTOKEN_CACHE_DIR = 'D:\Developpement\LIA\.tmp\debug-panel-analysis-20261130\tiktoken'
$debugServiceTests = @(rg --files tests/unit/services -g '*debug*.py')
.\.venv\Scripts\python.exe -m pytest @debugServiceTests tests/unit/core/test_turn_verdicts.py tests/unit/domains/agents/services/test_journal_context_isolation.py --no-cov -o addopts= -o log_cli=false -q
```

La sélection contient les six modules existants `test_streaming_debug_metrics_characterization`,
`test_debug_registers`, `test_debug_react_truth`, `test_debug_metrics_builder_v2`,
`test_debug_hitl_depth`, `test_debug_context_budget`, plus les deux modules nommés dans la commande.

Le prérequis a été résolu sans modifier le produit ni désactiver son comptage de tokens. Le fichier
`o200k_base` existait dans le cache du compte Windows, mais pas dans celui du sandbox. La copie
utilisée est le fichier de clé `fb374d419588a4632f3f557e76b4b70aebbca790` ; son SHA-256
`446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d` correspond à la valeur attendue
par le `tiktoken_ext/openai_public.py` installé. Le cache de test est explicitement sélectionné
pour cette commande seulement. Aucun téléchargement supplémentaire n'a été nécessaire.

Logs locaux : `backend-existing-extra.log` pour l'échec d'environnement,
`backend-existing-extra-cached.log` pour la sélection finale verte.

### Sondes backend — depuis apps/api

```powershell
.\.venv\Scripts\python.exe -m pytest -c pyproject.toml -p tests.conftest ../../.tmp/debug-panel-analysis-20261130/test_backend_probes.py --no-cov -o addopts= -o log_cli=false -q
```

Les premières tentatives du harnais temporaire ont rencontré une configuration asyncio non
chargée depuis ce chemin externe, puis deux fixtures incomplètes (`agent_name` et `user_timezone`
requis). Les corrections ont porté sur ce harnais, en respectant les schémas réels. Le résultat
retenu est la dernière exécution avec les cinq cas réussis ; ces erreurs de préparation ne sont
pas imputées au produit. Log : `backend-probes.log`.

### Sondes frontend — depuis apps/web

```powershell
$env:NEXT_PUBLIC_API_URL = ''
$env:NEXT_PUBLIC_PRODUCT_TELEMETRY = ''
pnpm exec vitest run --config ../../.tmp/debug-panel-analysis-20261130/vitest.config.mts
```

La configuration temporaire reprend celle du produit avec une racine/include adaptés au chemin
des sondes ; aucune configuration du produit n'a été modifiée. Les premiers essais du harnais
ont corrigé une résolution d'import puis un include ne trouvant aucun test. Log final :
`frontend-probes.log`. Aucun contournement de schéma par double assertion dans ces sondes.

## 3. Ce que prouvent précisément les sondes

| Sonde | Entrée et résultat | Limite de la preuve |
|---|---|---|
| B1 — temps et statut | Deux appels de 100 ms avec offset 0, dont un en erreur : le lifecycle publié somme 200 ms et nomme son nœud `completed`. | Fonction réelle du builder ; pas une mesure de latence réseau ou de l'ensemble de l'interface. |
| B2 — étape échouée | Vrai `ExecutionPlan` avec un résultat `success=False` : statut projeté `completed` et indicateur false conservé. | Certaines vues savent lire false ; ne démontre pas qu'elles cachent toutes l'erreur. |
| B3 — cache écrit | Vrai `TokenUsageRecord` contenant cache écrit et part prolongée : ces champs manquent dans `breakdown_entry`. | Omission de projection, pas perte de facturation démontrée. |
| B4 — observation qui analyse | `analyze_interests_for_debug` appelle le cœur d'analyse substitué par un `AsyncMock`, même si celui-ci répond « non analysé ». | Prouve le chemin ; l'appel réel au modèle sur cache miss est établi par lecture du cœur. Aucun coût réel mesuré. |
| B5 — révisions utiles | Vrai `JournalEntry`, `_pack_entries` avec/sans debug : mêmes texte/ids/révisions, détails retirés, révisions conservées par `_context_debug`. | Prouve une porte native sûre ; la parité bout en bout des extractions reste à tester dans le développement. |
| F1 — hydration | `createInitialState` lit le stockage sans entrée de visibilité. | Fonction réelle ; pas un profil CPU navigateur. |
| F2 — persistence | `persistDebugMetricsHistory([])` écrit une valeur vide sans entrée de visibilité. | Le branchement inconditionnel dans `useChat` a été inspecté séparément. |
| F3 — update tardif | Le vrai handler reçoit l'identité du run ancien ; le vrai reducer modifie la première entrée plus récente. | Injection contrôlée, pas observation d'un incident en production. |
| F4 — replay | Deux snapshots de mêmes run/stream dans un contexte replay créent deux UUID d'entrée distincts. | Le dispatch SSE réel ne fournit pas de garde générale qui corrigerait ce cas ; vérifié dans son index. |
| F5 — taille | Un historique newest-first de 60 entrées garde `n10` à `n59`. | Défaut au-delà de la borne de stockage ; l'ajout normal plus petit limite son exposition courante. |
| F6 — section invalide | Une section `steps` malformée passe par le handler et atteint `collectAnomalies`, qui lève une `TypeError`. | La frontière globale peut protéger le reste du chat ; la sonde ne prétend pas faire planter toute l'application. |

## 4. Infrastructures et contrôles non réalisés lors de la première analyse

`docker ps --format '{{.Names}} {{.Status}} {{.Ports}}'` a retourné exit 0 et aucune ligne,
après utilisation de l'accès nécessaire au pipe Docker en lecture. Aucun conteneur ne tournait
au moment du contrôle. Aucun environnement n'avait alors été démarré. L'expérience Redis
ultérieure et limitée au diagnostic est décrite au § 7 ; aucun runtime LIA n'a été lancé.

À ce stade initial, aucune preuve nouvelle de navigateur, d'accessibilité réelle, de mobile physique,
de PostgreSQL/Redis multiworkers, de transaction pendant le streaming ou de performance en charge
n'était revendiquée. Redis et les processus de protocole ont depuis été éprouvés au § 7 ; les autres
frontières restent à qualifier. Les tests backend de l'existant emploient leurs fixtures et ne
valent pas une qualification du produit intégré sur ces services réels.

Les gates globaux de code, couverture complète et CI n'ont pas été exécutés pour cette livraison
documentaire. Les tests ciblés répondent aux hypothèses inspectées. Aucun seuil ou ratchet n'a
été changé. Le workspace n'a pas été figé par Git : les résultats concernent les fichiers locaux
lus et exécutés, pas un commit ou une image de production qualifiés.

## 5. Contrôle documentaire

Contrôle ciblé sur le système de fichiers : **exit 0**, aucun lien cassé et aucune référence de
code périmée non annotée dans les trois documents ; les liens de la nouvelle entrée de l'index
résolvent également. Le contrôle réutilise `_check_links`, `_check_code_paths` et
`blank_code_regions` du script documentaire du dépôt, sans appeler son inventaire Git. Les trois
documents sont dans l'exemption explicite des plans datés, vérifiée par `doc_language.exemption_for`.

Commande depuis la racine :

```powershell
.\apps\api\.venv\Scripts\python.exe .tmp/debug-panel-analysis-20261130/check_documents.py
```

Il s'agit d'un contrôle ciblé sur disque, **pas** d'un succès annoncé de `task lint:docs` ou de son
preview sur l'index complet. Ces audits utilisent Git pour l'inventaire ; ils n'ont pas été lancés
dans cette intervention sans opération Git. La nouvelle ligne d'index n'ajoute aucune version,
compte de fonctionnalités ou valeur dérivée du code.

La contre-relecture finale a ajouté explicitement la fermeture entre deux étapes async, les
coordonnées des tâches différées, la permission des scripts sandbox, les versions client/serveur
mixtes et le couplage existant avec la largeur du chat. L'analyse et le plan décrivent des contrats
proposés, pas des routes ou composants livrés. Les limites de qualification restent dans la grille
finale de l'analyse ; aucun succès global, navigateur ou multiworker n'a été déduit des tests ciblés.

## 6. Contre-revue à la demande de conviction — 2026-11-30

État intermédiaire historique : les réserves de conception ci-dessous sont reprises et résolues
par les simulations du § 7, sans réécrire leurs raisons initiales.

La seconde lecture a identifié un choix prématuré dans la conception, pas un nouveau défaut
prouvé du produit : adopter le bus d'invalidation de caches comme support du contrôle de
visibilité sans mesurer le coût des renouvellements et son indépendance envers les autres caches.
Le plan prévoyait déjà un handler immédiat et coalescé ; cela ne suffit pas à prouver cette indépendance.

Trois sondes ont été ajoutées au fichier temporaire backend, puis les huit sondes ont été rejouées
ensemble avec la commande backend précédente : **exit 0, 8 réussites, 0,20 s**, sans avertissement
de ressource dans la sortie examinée. Log local : `counter-review-probes.log`.

| Sonde supplémentaire | Résultat et portée |
|---|---|
| B6 — dispatch du bus | `_handle_message` reste en attente tant que le handler de rechargement n'a pas terminé. Le subscriber, relu dans le source, attend ce dispatch avant le message suivant. Cette propriété ne prouve pas une panne actuelle ; elle oblige à qualifier toute réutilisation fréquente. |
| B7 — identité du bus | Un message portant le PID local est ignoré même si un champ supplémentaire nomme une autre instance. Le protocole actuel ne lit pas ce champ. Cela interdit de supposer une identité multi-instance fondée sur le seul PID ; aucun incident multi-conteneur actuel n'est revendiqué. |
| B8 — mesure de parcours | Après un premier token puis une annulation, le compteur « sans réponse » n'est pas appelé ; `measurements()` ne contient ni durée finale ni outcome. C'est le contrat SLI actuel, pas un défaut à corriger. Le diagnostic doit lire ses états terminaux ailleurs. |

Corrections apportées aux documents :

- Transport distribué réouvert comme choix technique à départager dans le lot 0, avec critères
  d'isolation, de coût et de durée de vie ; lot 2 non prêt pour intégration avant cette preuve.
- Renouvellement ciblé, pas rechargement de l'index complet pour chaque viewer ; échéances
  fondées sur le TTL serveur restant et une horloge monotone locale, pas sur l'heure du navigateur.
- Séquence d'un producteur distincte du curseur de transport ; aucune causalité interproducteur
  déduite d'un ordre d'arrivée.
- Mesure du premier token, durée finale, fermeture du transport et résultat métier séparés,
  notamment pour une annulation après un début de réponse et une question HITL.
- Auto-évaluation corrigée : conception générale pertinente et générique, mais optimalité du
  contrôle et robustesse distribuée encore à démontrer. « Prêt pour les oracles et l'expérience »
  ne signifie pas « tous les choix d'infrastructure sont validés ».

Les suites existantes n'ont pas été relancées pour cette modification documentaire. Le résultat
de 538 tests de la première analyse reste daté de celle-ci ; les trois nouvelles sondes ne sont
pas une qualification du futur transport. Aucun code métier, bus de production, configuration ou
test permanent n'a été modifié.

## 7. Levée des réserves par simulations — 2026-11-30

La demande suivante a autorisé la poursuite de l'analyse et des simulations, toujours sans code
métier. Les compétences de cadrage/rédaction ont été complétées par
`superpowers:verification-before-completion`. Aucun sous-agent ni opération Git.

### Résultats nouveaux et portée

| Expérience | Résultat actuel | Preuve et limite |
|---|---|---|
| Protocole Redis, étapes initiales | 24 puis 40, 45, 47, 48 et 49 tests réussis après enrichissement des cas | Passages intermédiaires, pas des tests additionnables. Le premier essai sandbox avait produit 24 erreurs de connexion avant exécution. |
| Deux derniers oracles, avant correction | **Exit 1, deux échecs, 0,42 s** | Le prototype réacceptait un réveil après shutdown et propageait une erreur de projection. Causes attendues, corrigées uniquement dans le laboratoire. |
| Protocole final | **Exit 0, 51 tests, 6,51 s** | Redis réel, 1 440 transitions générées, courses, expiration, malformed, mutation, bornes, trois processus, connexions réellement absentes au repos, arrêt terminal et confinement des exceptions. Aucun worker applicatif LIA. |
| Couture du bus + sondes précédentes | **Exit 0, 11 tests, 0,92 s** | Trois sondes nouvelles, huit revalidées. Variante compilée en mémoire du handler réel ; aucun fichier de bus modifié. |
| Comparaison de contrôle | **Exit 0** | 1/8/32/128 viewers, quatre lecteurs logiques, trois répétitions ; deux stratégies avec une commande réseau par lecture. Données et méthode dans le rapport. |
| Capture / saturation | **Exit 0** | 100 000 appels par état ; aucune fabrique ni commande Redis masqué, saturé ou hors portée. Projection synthétique bornée, pas le futur renderer complet. |
| Mémoire / rétention | **Exit 0** | Buffer après 3 000 publications ; 32 buffers simultanés pleins ; taille logique et allocation Redis distinguées, contenus libérés à la fermeture. |

Les erreurs de ressources/coroutines sont bloquantes dans la configuration du protocole.
Aucun avertissement de ce type ni stderr post-résumé n'apparaît dans les sorties finales. Les
processus enfants sont joints avec exit 0 et stderr vide. Les sept contre-épreuves sont des
assertions dont l'échec est attendu sous mutation, pas des erreurs ignorées.

Le [rapport de simulation](2026-11-30-debug-panel-simulations.md) contient les commandes exactes,
le corpus, les chiffres et les bornes. Le protocole expérimental n'est pas proposé comme code
à copier : le développement devra appliquer le typage strict, les portes de configuration,
les familles Redis et les conventions du dépôt à des modules réellement branchés.

### Choix figés et corrections du dossier

- Réveil minimal via le canal existant, branche avant filtre PID sans attente diagnostique ;
  contrôle ciblé sur canal propre temporaire, sans nouveau subscriber permanent.
- Trois états de lease : réservation inactive, observation attachée, fermeture terminale ;
  expiration sans résurrection. Capacités consommées dès la réservation ; nouvelle identité à
  chaque reconnexion. Réconciliation finale protégée contre un réveil concurrent.
- Échéance ancrée avant l'I/O, déduplication par version/producteur, projection immuable bornée,
  publication atomiquement conditionnée à la présence. La durée finale reste séparée du SLI.
- Propriétaire définitivement arrêté distinct d'un récepteur endormi ; garde `disposed` avant
  annulation. Une exception ordinaire du projecteur est confinée au diagnostic, sans atteindre le métier.
- Limite initiale proposée ramenée à 32 viewers après mesure mémoire ; limites de file par worker,
  libération des payloads au close, pool diagnostique propre et aucun retry automatique.
- Démarrage retardé par un reloader métier explicitement annoncé comme observation partielle.
  Aucune modification du traitement séquentiel des caches pour améliorer le panneau.
- Plan prêt pour TDD : seules les expériences de conception sont cochées ; implémentation,
  tests permanents, intégration HTTP/React/PostgreSQL et qualification visuelle restent ouverts.

### Traçabilité locale des mesures

Les fichiers suivants sont sous `.tmp/debug-panel-analysis-20261130/`. Empreintes SHA-256
calculées après les dernières exécutions ; aucune valeur n'identifie une donnée utilisateur.

| Fichier | SHA-256 |
|---|---|
| `transport/protocol.py` | `0444E4E8A1A4D452162CC0E6E24DB770FCECAC5C790D0107820D5583FE532072` |
| `transport/receiver.py` | `8C0AE5602BFA9539E8FE4548C7465617819307E0271DE471C2414ED0F6B118D0` |
| `transport/final-protocol-tests.log` | `BE3865FB86D0331C39AFC2EF85207CE131DE4402220C7EFF28EBEED16D798F55` |
| `transport/boundary-red.log` | `6B7E3566FACAE24B6ACF156BE919F882880E69588651BD56C4BA2C06D61AAAE9` |
| `bus-seam-tests.log` | `22C8C6B6B40AC9CD5C5BC5083D43E3E8563EC8F5DAEA9B9F4908EB52809212C5` |
| `transport/measurements.json` | `7C9B1D935AF7C906790C761BC303A58A32F69B3119FB85A7CD9AE22CC7C93A20` |
| `transport/capacity.json` | `3133076D0A81C51E448ED80FBF6598328C7A0386281D6DED415D355A467DD377` |

### Fin de l'environnement jetable

Identité et label du conteneur vérifiés avant arrêt. Avant nettoyage : base 15 vide (`DBSIZE=0`),
aucun client Pub/Sub ou bloqué ; le seul client présent est la commande de contrôle. Le conteneur
`lia-debug-observation-proof-20261130` a été arrêté puis supprimé avec succès, et son absence
vérifiée. Aucun volume ni service LIA n'a été supprimé ou arrêté.

Le conteneur a été recréé une fois, avec les mêmes restrictions, pour les deux derniers oracles
rouges et leur repassage. Une tentative faite après le premier nettoyage avait échoué au setup
(une erreur de connexion, sans exécuter l'oracle). Cette erreur d'environnement ne compte pas
comme preuve rouge. La seconde instance a également été vérifiée vide, arrêtée et supprimée ;
les chiffres de mémoire simultanée proviennent de la première, la comparaison finale de la seconde.

### Contrôles de livraison documentaire

Le contrôle ciblé réutilisant l'audit du dépôt est rejoué sur les quatre documents et la ligne
d'index : **exit 0, 62 occurrences de liens relatifs vérifiées, aucun lien cassé ni chemin de code
périmé non annoté** ; exemption des plans datés confirmée. Il ne vaut toujours pas `task lint:docs`, qui utilise l'inventaire Git. Aucun gate global
de code, couverture ou CI n'est prétendu vert pour un produit qui n'a pas été modifié.

La réserve portant sur le **choix** du transport est levée. L'arrêt serveur simultané sous partition
reste une impossibilité explicitée, et la qualification de l'implémentation demeure une obligation
du plan. Ce sont deux limites de nature différente ; aucune n'est dissimulée derrière le nombre
de tests réussis.
