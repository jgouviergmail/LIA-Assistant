# News — plan directeur de validation et preuves initiales

Date initiale : 30 novembre 2026. Complément du 1er décembre : arbitrages et preuves financières fermés. **Les mesures initiales ci-dessous sont antérieures au développement.** Les tests de l'implémentation et leur verdict actuel, distincts de ce cadrage, figurent dans le [journal de livraison](2026-12-01-news-implementation-evidence.md).

Liens : [analyse et décisions](2026-11-30-news-analysis.md), [plan TDD séquencé](2026-11-30-news-implementation-plan.md), [fermeture des trois points et artefacts](2026-12-01-news-decisions-and-proofs.md).

## 1. Ce qui a réellement été vérifié

Les mesures suivantes portent sur les briques existantes susceptibles d'être réemployées. Elles ne constituent ni des tests de News, ni une qualification de l'ensemble du dépôt. Travail strictement inline, sans sous-agent, sans opération Git, sans modification de code métier, sans appel payant et sans action sur un compte personnel.

| Preuve | Résultat observé | Ce qu'elle établit | Ce qu'elle n'établit pas |
|---|---|---|---|
| Suites backend ciblées | **174 tests passés**, 8,01 s, code de sortie 0 | Contrats actuels du newsroom Radio, articles, transport épinglé, coalescence et briefing progressif | Compatibilité d'une future extraction de code, persistance News ou comportement éditeur réel |
| Suites frontend ciblées | **219 tests passés dans 6 fichiers**, durée 14,68 s, code de sortie 0 | Contrats actuels du dashboard, carte Média, fraîcheur, chargement progressif et sections de réglages | Apparence ou ergonomie d'une page News encore inexistante |
| Contre-exemples synthétiques | **6 assertions passées**, 15 observations, code de sortie 0 | Limites concrètes du parsing, de la découverte, de la traduction et de l'identité actuels | Propriété générale d'un nouveau parseur ou fidélité d'un modèle |
| Inspection source | Propriétaires E01–E21 référencés dans l'analyse | Points d'intégration et limites précises, notamment stockage, quotas et registres | Absence de tout défaut dans les modules inspectés |
| Référence visuelle existante | Capture `dashboard-narrow.png` inspectée | Intention graphique des cartes déjà présentes | État du navigateur actuel, reflow News ou test sur téléphone physique |

Le total de tests existants exécutés est **393**. Les six assertions exploratoires sont comptées séparément. Les calculs de dimensionnement du dossier sont des simulations arithmétiques sur hypothèses publiées, pas des mesures de charge ni des devis.

Les logs backend comportent 13 lignes WARNING applicatives associées aux scénarios d'échec : lecture Radio non enregistrée, traduction refusée/échouée, perte de claim, conflit/validation du briefing et disponibilité de sources simulées. Aucun résumé de warnings pytest, `ResourceWarning`, coroutine non attendue ou sortie de ressource après le résumé n'a été observé. Le journal frontend ne comporte pas de warning. Ces constats sont limités à ces exécutions.

Les preuves brutes locales sont dans `.tmp/news-analysis-20261130/` : `reuse-tests.log`, `reuse-tests.xml`, `frontend-tests.log`, `probe.py`, `probes.log` et `source-hashes.json`. Ce répertoire temporaire n'est pas une archive publiée : les résultats et commandes utiles sont donc retranscrits dans ce document. Les empreintes de douze fichiers centraux ont été capturées après les sondes pour contrôler un éventuel changement avant la clôture ; elles ne figent pas tout le dépôt.

Contrôle documentaire initial, avant cette révision : les trois premiers livrables et leur entrée dans l'index ont été contrôlés par les fonctions de vérification des liens et d'exemption linguistique du dépôt, sur les fichiers présents, sans appel Git. Résultat historique : **57 liens Markdown recensés, aucun lien local cassé**, 14 exigences reliées à 31 familles de tests et 12 lots ; trois scénarios de capacité recalculés ; nombres de tests et observations corroborés par leurs fichiers de preuve ; douze empreintes sources inchangées. Commande locale : `apps/api/.venv/Scripts/python.exe .tmp/news-analysis-20261130/validate_documents.py`, sortie 0. Ce contrôle ciblé n'est pas un verdict du lint documentaire global sur l'index ni un test HTTP des liens externes.

### Commandes réellement exécutées

Depuis la racine du dépôt, sous PowerShell :

```powershell
& 'apps/api/.venv/Scripts/python.exe' -m pytest -c apps/api/pyproject.toml apps/api/tests/unit/domains/radio/test_newsroom_fetch.py apps/api/tests/unit/domains/radio/test_newsroom_parse.py apps/api/tests/unit/domains/radio/test_newsroom_sources.py apps/api/tests/unit/domains/radio/test_newsroom_collector.py apps/api/tests/unit/domains/radio/test_articles.py apps/api/tests/unit/infrastructure/utils/test_pinned_transport.py apps/api/tests/unit/infrastructure/utils/test_pinned_stream_cookies.py apps/api/tests/unit/infrastructure/utils/test_shared_flight.py apps/api/tests/unit/infrastructure/utils/test_shared_flight_liveness.py apps/api/tests/unit/domains/briefing/test_preferences.py apps/api/tests/unit/domains/briefing/test_progressive_initial.py apps/api/tests/unit/domains/briefing/test_progressive_section.py --no-cov -o addopts= -o cache_dir=D:/Developpement/LIA/.tmp/news-analysis-20261130/pytest-cache --junitxml=D:/Developpement/LIA/.tmp/news-analysis-20261130/reuse-tests.xml -q *> '.tmp/news-analysis-20261130/reuse-tests.log'
```

```powershell
task test:frontend -- src/components/dashboard/__tests__/TodayBriefing.progressive.test.tsx src/components/dashboard/__tests__/TodayBriefing.logic.test.ts src/components/dashboard/__tests__/BriefingCard.freshness.test.tsx src/components/dashboard/cards/__tests__/MediaCard.test.tsx src/hooks/__tests__/useBriefingProgressive.test.tsx src/lib/__tests__/settings-sections.test.ts --maxWorkers=2 *> '.tmp/news-analysis-20261130/frontend-tests.log'
```

```powershell
& 'apps/api/.venv/Scripts/python.exe' '.tmp/news-analysis-20261130/probe.py' *> '.tmp/news-analysis-20261130/probes.log'
```

La task frontend neutralise l'URL d'API externe conformément au contrat du dépôt. Les tests backend sélectionnés sont des unités sans cible personnelle DB/Redis. Il n'y a pas de mesure de couverture nouvelle dans cette phase documentaire ; aucun seuil n'a été modifié.

### Complément du 1er décembre — preuves des trois choix

| Preuve fraîche | Résultat | Portée et limite |
|---|---|---|
| Unités existantes Writing, Discussions, plafonds et retries LLM | **126 passées en 48,69 s**, sortie 0 | Portes effectivement réemployables ; ni la future extraction de coût ni l'adaptateur News ne sont implémentés |
| Intégration native `test_usage_batch_replay.py` | **5 passées en 6,37 s**, sortie 0 | PostgreSQL/Redis jetables, vrai schéma natif : commit incertain, rollback, reprise concurrente, identité d'enveloppe et statistiques ; aucun fournisseur |
| Expérience SQL minimale News | **14 scénarios passés**, sortie 0 | Concurrence/admission, contre-exemple sans verrou, fencing, minuit, suppression du job, reçu tardif ; pas une preuve des modèles/migrations News futurs |
| Exploration financière exhaustive | **1 296 séquences** et **6 permutations** | Plafonds imbriqués et comparaison de l'attribution personnelle au premier payeur |
| Coût de modèle | **144 comparaisons exactes** au calcul réel, plus contre-exemple cache long | Réemploi de l'arithmétique pure ; politique de cache News explicitement distincte du choix actuel de Discussions |
| Disponibilité et équité | Six profils tarif/politique ; cent comptes en FIFO/tour de rôle | Tarifs synthétiques, pas un devis fournisseur ; effet concret de la protection du budget et de l'équité |
| Agrégation minimale finale | 200 000 appels, 20 000 du jour, trente mesures : **p95 3,312 ms** | Compte/classe sur reçu, index des ouverts, charge de mesure réglée ; attente sous forte contention et nombreuses réservations ouvertes à qualifier en L11 |

La passe de 126 unités présente 52 lignes WARNING applicatives des scénarios de refus ; aucune classe de warning pytest/ressource. Un DEBUG `asyncio` apparaît sur **stdout** après le résumé ; le fichier stderr séparé est vide. Les cinq intégrations n'émettent ni warning ni stderr. Leur premier lancement s'était arrêté avant collection (code 3) car le profilage pytest visait le montage source en lecture seule ; le journal a été redirigé vers `/tmp`, puis la suite a passé sans modifier son oracle ni le code.

Les commandes exactes, sorties, limites et nettoyage sont dans le [journal de clôture](2026-12-01-news-decisions-and-proofs.md). Les mesures initiales restent historiques ; on ne les additionne pas à cette passe pour prétendre à une qualification globale actuelle. Aucun appel de fournisseur réel, aucune migration de la base LIA et aucun code métier modifié.

La confrontation au ledger a changé le contrat de minuit : instant tarifaire au départ, jour d'instance au premier reçu natif, toutes les réservations encore ouvertes conservées au-delà du jour. Le schéma final sépare également contenu purgeable et reçu financier minimal. Ces corrections sont intégrées aux scénarios SQL et aux obligations T11/T14/T15/T27 ; la première variante expérimentale ne fait plus autorité.

Contrôle documentaire final de cette révision : **4 documents, 97 liens recensés dont 92 locaux, aucun lien local cassé**, 14 exigences, 31 familles et 12 lots toujours raccordés. Concordance vérifiée avec les résultats archivés ; douze empreintes initiales et vingt-huit empreintes des propriétaires relus inchangées au contrôle. Commande : `apps/api/.venv/Scripts/python.exe .tmp/news-closure-20261201/validate_documents.py`, sortie 0. Le résultat est archivé dans `2026-12-01-news-evidence/document-validation.json`. Ce contrôle sur disque ne remplace ni `task lint:docs` sur l'index ni les gates de code des lots futurs.

## 2. Contre-exemples et conséquence de conception

La sonde appelle les fonctions réelles du newsroom avec des documents construits en mémoire. Les horloges sont fixées à un instant UTC ; aucune URL de la sonde n'est appelée. Les identifiants `example.org` sont des exemples.

| Observation | Valeur obtenue | Conséquence pour News |
|---|---|---|
| RSS valide sans item : reconnaissance | `describe_feed(...) is None` | La découverte doit distinguer flux valide vide et source invalide |
| Même document : items | `0` | Vide est un résultat nominal, pas une panne |
| GUID identique, titre corrigé : clé | Identique | La correction nécessite une nouvelle révision sous l'article existant |
| Même correction : titre parsé | `Corrected title` | Le parseur voit la correction ; le stockage Radio qui ignore le conflit ne suffit pas |
| Deux GUID pour une même URL | Deux items | Identité éditeur et dédoublonnage d'URL sont deux règles distinctes |
| Date future | Remplacée par l'instant de collecte | News doit préserver la date déclarée sans la laisser fausser le tri |
| Date absente | Remplacée par l'instant de collecte | Ne pas annoncer une date de publication que l'éditeur n'a pas fournie |
| Article long : texte rendu | 12 000 caractères | La borne Radio observée ne permet pas de promettre le texte entier |
| Article long : coupe signalée | `true` | News doit traiter les fenêtres ou déclarer son refus/périmètre |
| JSON Feed valide : reconnaissance | Refusé | Adaptateur JSON Feed explicite à créer |
| Lien RSS déclaré vers une cible cassée | Les chemins conventionnels disparaissent des candidats | La découverte doit garder des alternatives bornées et les états de chaque essai |
| Langue source japonaise normalisée | Devient la langue par défaut de l'app | La langue d'un document ne doit pas suivre ce fallback applicatif |
| Traduction de cette source vers la langue par défaut | `needs_translation(...)` renvoie `false` | Risque de texte étranger déclaré lisible ; cas bloquant à couvrir avant branchement |
| Titres équivalents anglais/français | Empreintes différentes | Aucun dédoublonnage sémantique ou multilingue n'est fourni par cette fonction |
| URL avec `at_section=science&edition=2` | `at_section` supprimé, `edition=2` conservé | Les préfixes ne prouvent pas qu'un paramètre est un traceur ; normalisation prudente |

Deux autres conclusions sont **statiques**, et non des résultats de cette sonde : `store.py` utilise un conflit ignoré sur l'item déjà présent ; `shared_flight.py` autorise un nouveau build lorsque Redis manque ou que l'attente expire. La suite existante de coalescence a été exécutée, mais aucun travail payant News n'existe encore pour en prouver l'unicité.

Les choix de parsing s'appuient également sur les formats : RSS autorise un canal sans item et un item contenant titre ou description, sans rendre le lien obligatoire ; Atom sépare identité stable et date de mise à jour ; JSON Feed a son propre schéma et un signal d'expiration. Références primaires : [RSS 2.0](https://www.rssboard.org/rss-specification), [Atom, RFC 4287](https://www.rfc-editor.org/rfc/rfc4287), [JSON Feed 1.1](https://www.jsonfeed.org/version/1.1/). Le protocole robots n'est pas une autorisation d'accès ou une licence de republication : la politique de contenu reste une décision distincte. [RFC 9309](https://www.rfc-editor.org/rfc/rfc9309).

## 3. Matrice TDD de couverture

Chaque ligne décrit une famille de tests **à écrire**, et non un test déjà vert. TU = tests unitaires ; IB = intégration backend avec vrais PostgreSQL/Redis jetables lorsque leurs sémantiques décident du résultat ; IF = intégration React/hooks ; E2E = parcours navigateur hermétiques avec trafic contrôlé. Les tests de fournisseur et la revue humaine complètent ces niveaux sans les remplacer.

| ID / lots | Niveaux | Scénarios nominaux, alternatifs et limites | Oracle nécessaire |
|---|---|---|---|
| **T01 — Formats** L0/L1 | TU + corpus | RSS/Atom/JSON, vide, titre absent, lien absent, identifiant absent, catégories, namespaces, contenu encodé, document tronqué, item isolé invalide | Type et validité exacts ; nombres admis/rejetés explicites ; item invalide ne corrompt pas ses voisins ; aucune interprétation comme chemin local |
| **T02 — Découverte** L0/L1 | TU + IB HTTP | URL directe/site, plusieurs alternates, lien déclaré mort, chemins conventionnels, flux vide, JSON `expired`, HTML à la place du flux, redirection | Tous les candidats sous la borne annoncée ; choix utilisateur stable ; reçu lié au compte et au contenu présenté ; aucun abonnement silencieux au premier |
| **T03 — HTML sans flux** L0/L1 | TU + corpus + HTTP | Liste JSON-LD ou DOM admise, lien relatif, pagination, doublons, menu pris pour liste, page JS, login, paywall, article isolé, format changé | Extraction déterministe seulement sur formes admises ; ambiguïté/refus nommés ; plafonds pages/items/temps et couverture publiés ; aucune invention de contenu |
| **T04 — Langue source** L0/L1/L4 | TU + corpus relu | Portugais, japonais, en/fr mixte, texte court/chiffres, balise langue mensongère, cible zh/zh-CN, script non latin | Aucune source inconnue assimilée à la cible ; cible au chokepoint canonique ; texte affiché traduit ou état explicite ; indication de source ne vaut pas preuve de langue |
| **T05 — Extraction et croissance** L0/L1 | TU + benchmark borné | Charsets, caractères invalides, HTML malformé, XML entités/DTD, bombes de compression, longues séquences, citation/liste/légende, texte exact à la limite | Limites avant allocation démesurée, temps/mémoire bornés, pas de réseau parseur ; couverture structurelle complète ou refus ; charge CPU hors event loop |
| **T06 — Transport et médias** L1/L7 | TU + IB transport | DNS changeant, IP privée/IPv6/mappée, URL à identifiants, schéma/port interdit, redirection privée, robots absent/429/illisible, faux MIME, SVG/script, image démesurée | Chaque hop épinglé sur l'adresse validée ; jamais un fetch d'image navigateur libre ; taille décodée et pixels bornés ; cache propriétaire et aucun credential propagé |
| **T07 — Identité et corrections** L2 | IB PostgreSQL | Même batch rejoué, même GUID corrigé, GUID changé même URL, titre semblable autre événement, canonical extérieur, dates égales/absentes/futures | Articles/révisions exacts, un ordre total stable ; pas de fusion entre comptes ni d'écrasement de l'historique ; ingestion et validators commit ensemble |
| **T08 — Schéma et migrations** L2 | IB + replay | Base neuve/ancienne, upgrade répétable, FKs, cascade, JSONB SQL NULL, enum en SQL, rollback après erreur, source globale et privée | Une tête Alembic ; modèle/migration concordants ; invariants prouvés par INSERT/UPDATE/DELETE réels ; registres export et familles complets |
| **T09 — Collecte et horloge** L2/L3 | TU + IB | Deux abonnés d'une source, fréquences différentes/manuelles, suspension, changement URL, 304 sans représentation, 429/Retry-After, jours manqués, changement DST | Cadence effective annoncée, passage rattrapé une fois ; locks courts ; date UTC absolue ; publication conditionnée à la génération actuelle ; vide ≠ panne |
| **T10 — Claims et concurrence** L3 | IB multi-process | Deux workers, claim expiré, reprise sûre HTTP, propriétaire ancien, heartbeat perdu, arrêt d'un ancien worker | Un token propriétaire par effet ; ancien acteur ne complète/ne libère pas le nouveau ; compteur exact ; aucun lock/session pendant l'attente réseau |
| **T11 — Admission financière** L3/L4 | TU + IB | Dernier budget demandé simultanément, plafonds News/global, prix absent, quota nul, minuit, réservations ouvertes anciennes, 50 % automatique et 10 % facultatif imbriqués, corps en plusieurs appels, plafond abaissé, réel supérieur à la borne | Plan entier admis avant son premier appel ; plafonds sous locks ; réserve conservée à minuit sans doublon ; interactive peut employer le solde automatique ; compte bénéficiaire connu, aucun premier payeur ; guard global relu ; dépassement réel compté intégralement et signalé, prochaines admissions bloquées |
| **T12 — Traduction complète** L4 | TU + corpus + fournisseur autorisé | Texte court/long, changement de modèle, blocs manquants/doublés, chiffres/négations, sortie tronquée, chaîne vide, langue erronée | Aucun original en champ traduit ; tous les blocs nécessaires une fois ; vraie fenêtre entrée+schéma+sortie ; refus structurel ; fidélité relue, non inférée du JSON |
| **T13 — Fenêtres et prompts** L4/L9 | TU + guards | Fenêtre petite, encodages/tokenizer, raisonnement consommant la sortie, toutes options, static/dynamic, injection dans article/citation | Aucun corps supprimé pour tenir le budget ; prompt versionné et bornes produites ; aucun outil/URL supplémentaire ; paramètres natifs du slot et sortie plafonnée |
| **T14 — Annulation et issue inconnue** L3/L4/L9 | IB + fournisseur simulé | Annulation avant/après envoi, résultat avant acceptation durable, après acceptation avant ingestion, après ingestion avant rapprochement ; kill, réponse tardive, ancien fence, nouvelle demande explicite | Aucun retry SDK ni renvoi d'issue inconnue ; facture/réserve conservées ; autorité de publier indépendante de l'obligation financière ; chaque frontière de crash/CancelledError éprouvée ; reprise du reçu sans fournisseur |
| **T15 — Comptabilité et registres** L3/L4/L9/L10 | TU + IB + guards | Succès/refus payé, cache court/long, absence d'usage, auteurs, plateforme sans clé ; même `UsageBatch` ingéré deux fois, payload divergent, commit perdu, reprise parallèle, jour/cycle passé | Une capture et un reçu natif immuable, ledger/statistiques/instance atomiques ; `applied_at` avant libération de borne ; instant tarifaire distinct du premier reçu ; une décision par run envoyé ; sources réellement lues ; aucun acte IA manuel ni zéro fictif |
| **T16 — Cache et changement de contexte** L4/L9 | IB | Redis froid/absent, double onglet, deux comptes au même contenu, nouvelle langue, correction article, sujet/modèle modifié pendant l'attente, réponse tardive ancienne | Une opération logique par compte/contenu ; modèle capturé par l'admission gagnante, changement d'override sans deuxième job implicite ; résultat réutilisé entre ses surfaces seulement ; aucun partage IA entre comptes ni nouvelle dépense sur timeout Redis ; sortie ancienne n'écrase pas la nouvelle |
| **T17 — Recherche et pagination** L5 | TU + IB SQL | OU sujets/ET familles/exclusions, accents/casse/Unicode, chinois, `%`/`_`, égalité de dates, page vide, insertion/correction entre pages | Ensemble autorisé exact, page et total/facettes cohérents ; curseur signé lié à filtres/compte/langue/version ; version périmée détectée ; pas de doublon ou perte silencieuse |
| **T18 — Conservation et rétention** L2/L5 | IB | Sauvegarde répétée, purge en parallèle, désabonnement, source retirée, limite fichiers/octets, copie d'extrait, tombstone, état lu pendant correction | Copie autonome et provenance intacte ; quotas atomiques ; pas de résurrection par un vieux feed ; aucune promesse d'intégral si seul un extrait était disponible |
| **T19 — API et erreurs** L5 | TU routes + IB | Auth absente, compte étranger, UUID inconnu, CAS 409, idempotency key réutilisée avec autre contenu, payload trop gros, job annulé/différé | Codes typés, existence privée masquée, GET sans coût ni lecture marquée, limites/options identiques aux validateurs ; frontend ne transforme pas erreur en vide |
| **T20 — Réglages** L6/L7 | IF + E2E | Première source, plusieurs flux, vide valide, erreur éditeur, pause/reprise, fréquence, sujets, reset filtres, double sauvegarde, langue | Parcours complet au clavier ; validation avant action ; données de formulaire conservées après erreur ; capacité effective et limites visibles ; source ajoutée retrouvée dans le flux |
| **T21 — Traductions de l'interface** L6/L7/L8 | IF + E2E + parity | Six locales, zh frontend/backend, pluriels, longs libellés, changement de langue en cours, messages API | Parité stricte ; aucun token/clé brut ; mêmes choix dans les deux couches ; focus et nouvelle cible respectés ; libellés de disponibilité compréhensibles |
| **T22 — Options et bascules** L2/L5/L6 | TU + IB + IF | NEWS/NEWS_AI off, options flux off, désactivation entre admission/envoi, archives déjà présentes, visibilité dashboard indépendante | Couper la capacité empêche l'acte suivant, jamais effacement du record ; IA manuelle distincte de l'auto ; traduction obligatoire distinguée ; aucun endpoint de contournement |
| **T23 — Carte News** L8 | IB + IF + E2E | Non configurée, 0/1/3/plus de 3 articles, non lus au-delà de la page, attente de traduction, partiel/pause, clic article/réglages | Projection et compteur exacts, clic vers le bon article ; aucun marquage lu par aperçu ; **0 appel éditeur et 0 appel modèle** depuis toutes les routes dashboard, cache froid compris |
| **T24 — Non-régression briefing** L8 | TU + IF + E2E | Carte cachée, ordre existant/nouveau compte, ancien payload Redis, chargement initial/section/refresh, briefing général | Carte cachée = 0 lecture News ; `news` exclu de synthèse générale ; autres cartes utilisables ; clés/type/renderer complets ; donnée prête non remplacée par skeleton |
| **T25 — Lecture et focus** L6/L7/L8 | IF + E2E | Nouveaux articles pendant lecture, retour navigateur, ouverture/fermeture aides, erreur de traduction, marque non lu suivie d'une vieille réponse | Pas de saut de focus/scroll ; action native clavier/tactile ; état lu après affichage effectif seulement ; non-lu volontaire gagne ; texte accessible et annoncé sans répétition |
| **T26 — Charge et ressources** L3/L11 | IB + charge | Comptes/sources simultanés, cent puis mille comptes, nombreuses réservations ouvertes, budget saturé, priorité interactive, origine chaude, retries/arrêt, xdist puis séquentiel | Tour de rôle mesuré, un lot/compte/passage et un job automatique ouvert/compte/fonction ; pas de queue par article/tick ; concurrence inter-workers bornée ; plans SQL/index et attente de locks mesurés ; aucune session réseau ni fuite de ressource |
| **T27 — Vie privée et effacement** L2/L5/L11 | IB + guards | Export/reset/oubli, suppression compte/job pendant run, facture tardive, caches/images, liens/Referer/logs | Contenu purgé sans résurrection ; seuls faits financiers minimaux opérationnels conservés sans CASCADE, réserve non perdue et reçu rapprochable par ID ; facture native conservée, aucun article au ledger ; aucun apprentissage implicite ni texte en logs hauts |
| **T28 — Responsive et accessibilité** L7/L8/L11 | E2E + visuel + manuel | 320/390/768 px, voisinage du dock, 1280/1920 px, 200/400 %, light/dark, clavier, lecteur d'écran, CJK, images portrait/paysage/absentes | Premier contenu visible sur téléphone ; pas de scroll horizontal ni contrôles recouverts ; ordre/nom/rôle/focus stables ; contrastes et cibles tactiles conformes ; vraie lisibilité jugée |
| **T29 — Aides IA** L9 | TU + IB + IF + corpus | Digest partiel, classement lexique+IA, groupement erroné, résumé, explication, question sans réponse, comparaison 2–5, références fantômes | Origine et couverture affichées, références existantes uniquement ; aucun article supprimé par classement ; désactivation honorée ; pas de vérité certifiée, d'outil externe ou de données d'un autre compte |
| **T30 — Assistant complet** L10 | TU + agents/flux + IB | Pipeline/ReAct, catalogue réduit, recherche/page/get, référence désignée/ambiguë/périmée, checkpoint, HITL d'un autre acte | `structured_data` réellement lu, registry/context/renderer exacts, round-trip complet, statut d'erreur central respecté ; outils News strictement lecture seule ; pas de recherche/génération cachée |
| **T31 — Exploitation et livraison** L11 | Static + IB + smoke | Boot incomplet, prompts/slots oubliés, métriques orphelines, migration ancienne, arrêt/rollback, déploiement sans clé modèle, versions cache | Boot refuse registre incomplet ; options honnêtes ; diagnostics et alertes consommés ; rollback conservant archives ; preuves récentes de toutes les gates pertinentes sans baseline relâchée |

### Conditions de la vraie intégration

- PostgreSQL pour unicité, `SKIP LOCKED`, CAS, isolation, clés étrangères, NULL JSONB, sommes réservées et suppressions ; un mock de repository ne prouve aucun de ces points.
- Redis jetable explicitement désigné sur la base de test prévue par le dépôt ; aucun `FLUSHDB` sur une cible déduite. Tester indisponibilité, expiration et invalidation entre processus.
- Deux connexions/processus réellement concurrents pour claims et budgets. Barrières de test explicites avant envoi/commit ; pas de test qui « gagne » grâce à un sleep arbitraire.
- Faux fournisseur HTTP/LLM à journal d'appels et barrières pilotables. Compter les appels transmis, distinguer connexion jamais partie et réponse perdue après envoi ; vérifier le coût et la fermeture du reçu, pas uniquement l'exception.
- Observation de `pg_stat_activity` pendant une attente artificiellement bloquée ; une simple lecture du `with get_db_context()` ne prouve pas l'absence de transaction.
- Ne pas considérer une annulation comme un `except Exception`. Injecter réellement `CancelledError` aux phases critiques et attendre les tâches de clôture.

## 4. Parcours E2E minimaux

1. **Découverte → lecture** : compte vierge, aperçu de deux flux, choix d'un flux vide valide, première collecte simulée, article étranger, traduction différée puis prête, ouverture et retour au même emplacement. Vérifier la langue, le lien original annoncé et l'état lu.
2. **Site sans RSS** : page HTML admise et page ambiguë ; la première produit des articles, la seconde une explication et aucune source faussement saine. Changement de format au passage suivant : dernier contenu conservé et état dégradé.
3. **Réglages** : fréquence générale/surcharge/manuelle, sujets inclus/exclus, pause, retrait, sauvegarde concurrente refusée proprement. Rafraîchir la page puis vérifier la persistance.
4. **Recherche/filtres** : combinaisons sources/sujets/période/non-lu, termes accentués et chinois, vide filtré, remise à zéro, page suivante, arrivée d'articles sans déplacer le focus.
5. **Dashboard** : configuration, aperçu local traduit, compteur exact, ouverture article, masquage/réordre, pause. Assertions réseau négatives sur les frontières modèle/éditeur ; panne News n'empêche pas météo/Média/autres cartes.
6. **Quota/échec** : métadonnées disponibles mais corps non prêt, budget épuisé, modèle refusé, résultat incertain, double clic/reconnexion. Aucun original inséré pour remplir le vide, aucune deuxième dépense implicite.
7. **Conservation** : garder un extrait, se désabonner, rouvrir la copie, changer de langue, refuser une limite dépassée, supprimer explicitement ; message exact sur complétude et version.
8. **IA contrôlée** : aides automatiques coupées, action manuelle possible si autorisée ; résumé/question/comparaison sourcés ; activer puis couper le digest, et vérifier qu'une synthèse du briefing ne contourne pas cette décision.
9. **Compte/langue** : deux comptes aux mêmes URLs, données privées séparées ; changement de langue pendant une tâche ; réponse ancienne hors cible jamais affichée comme nouvelle.
10. **Assistant** : rechercher puis désigner une publication dans les deux moteurs, retrouver les faits réellement servis, couper la capacité, reprendre un autre acte confirmé sans perdre la référence/version du tour.

Chaque parcours critique est joué en viewport téléphone et desktop. Des fixtures avec titres longs, dates absentes, articles sans image et contenus mixtes remplacent les maquettes artificiellement favorables. Axe n'est pas le seul oracle : clavier, focus, nom accessible et reflow sont également observés.

## 5. Mesures de capacité et qualité à produire

### Service local et réseau

Objectifs initiaux **proposés**, non atteints à ce stade : temps p95 de lecture serveur `/articles` et projection News du dashboard inférieur à 300 ms sur un jeu de qualification publié, hors transport client ; première réponse d'acceptation d'un travail inférieure à une seconde dans ces mêmes conditions. Enregistrer machine, taille DB, concurrence, taux de hit/miss et plans SQL : une valeur sans profil de charge n'est pas une preuve.

Profil de départ : 100 comptes, 20 sources chacun, données couvrant l'horizon de rétention avec corrections et états personnels ; puis stress de 1 000 comptes pour observer la saturation et le refus propre, sans lui promettre la même latence. Mesurer aussi l'article au texte maximal admissible et le nombre maximal de copies conservées. Les bornes de sources et budgets se révisent à partir des mesures, pas en augmentant un ratchet.

Mesures obligatoires : requêtes par origine, octets compressés/décompressés, taux 304/429/erreur, âge médian/p95/max de la queue, délai entre échéance et dernier succès, temps de parsing, mémoire des workers, connexions/transactions, nombre de requêtes SQL par page et coût des facettes. Les limites s'appliquent à l'instance réelle multi-workers, pas à une semaphore de chaque processus présentée comme globale.

### Langue, modèle et coût

Le corpus contient les six langues cibles, des sources hors de ces langues, chiffres/unités/noms/citations/négations, blocs longs et mélanges de langues. Pour chaque famille/slot effectivement offerte : prompt rendu, schéma, entrée, réserve de sortie, usage reçu, cache lu/écrit, prix et éventuel refus sont mesurés. Les secrets ne figurent pas dans les preuves.

Les comparaisons portent sur des références relues. La structure et l'exhaustivité des blocs sont automatisables ; la fidélité sémantique ne se réduit pas à un score lexical. Un exemple avec contresens sur un chiffre, une négation ou une attribution fait échouer la qualification du chemin concerné. Les sorties qui dépassent la fenêtre sont refusées ou couvertes par un plan de fenêtres complet ; aucun « résumé » ne se substitue à une traduction.

La simulation publiée dans l'analyse doit être recalculée avec les distributions du corpus et les tarifs effectifs de l'instance avant activation générale. Distinguer coûts moyens et maxima d'admission, appels refusés mais payés, réemploi des résultats du même compte et caches fournisseur. Aucun résultat IA n'est partagé entre comptes en V1. La réservation News ne prouve pas une réservation universelle des autres fonctionnalités : cette limite reste visible dans la conclusion d'exploitation.

### Interfaces

Captures réelles et parcours : 320×568, 390×844, 768 px, juste sous/au-dessus du breakpoint du dock, 1280 et 1920 px ; thèmes clair/sombre ; titres et libellés longs dans chaque langue. Observer 200 % et 400 %, clavier logiciel, zones de sécurité natives et ouverture du site éditeur. Une image manquante n'abaisse pas la qualité de lecture.

Prouver Chromium, Firefox et WebKit dans les suites périodiques ; distinguer ces moteurs d'une qualification réelle Safari/iPhone/Android WebView. Le navigateur système affichant la page de l'éditeur reste en dehors de la promesse de traduction interne. Aucune duplication de l'interface dans les shells natifs.

## 6. Traçabilité du besoin

| Exigence | Lots propriétaires | Familles principales |
|---|---|---|
| R01 Sources configurables | L0–L3, L6 | T01–T10, T20 |
| R02 Sujets explicites | L2, L5, L6, L9 | T17, T20, T27, T29 |
| R03 Fréquence | L2, L3, L6 | T09, T10, T20, T26 |
| R04 UX responsive | L6–L8, L11 | T20, T21, T25, T28 |
| R05 Recherche/filtres | L5, L7 | T17, T19, T25 |
| R06 IA facultative du flux | L3, L4, L9 | T11–T16, T22, T29 |
| R07 IA manuelle par article | L3, L4, L7, L9 | T11–T16, T22, T29 |
| R08 Traduction | L0, L1, L4, L7 | T04, T12–T16, T21 |
| R09 Carte News | L5, L8 | T23–T25, T28 |
| R10 Lecture/conservation | L2, L5, L7 | T18, T19, T25, T27 |
| R11 Transparence | L1, L4, L5, L7–L9 | T03, T12, T15, T19, T23, T29 |
| R12 Coûts/quotas | L3, L4, L9, L11 | T11, T13–T16, T26, T31 |
| R13 Vie privée/cycle de vie | L1, L2, L5, L11 | T06–T08, T18, T19, T27 |
| R14 Assistant cohérent | L10 | T15, T22, T30, T31 |

## 7. Gates et critères de clôture

À chaque lot : test comportemental rouge pertinent, implémentation minimale conforme, suite ciblée verte, revue inline des frontières et journal des commandes/statuts/nombres/avertissements. Les fixtures et mocks gardent les types réels. Pas de test écrit pour recopier l'implémentation, pas de snapshot seul comme oracle métier.

Au moment des changements de code, les gates obligatoires du dépôt s'appliquent : `task lint`, `task test:backend:unit:fast` pour le back, `task test:frontend` et `task test:frontend:coverage` pour le front ; couverture séquentielle lors des modifications de tâches de fond ; vraie intégration des persistances ; `task db:migrate:replay-check` pour migrations/modèles. Les taux effectifs et ratchets sont lus dans leurs sources, jamais recopiés ou abaissés dans ce plan.

Avant livraison : ensemble des preuves de L11, modèles/slots/prompts/capacités complets au boot, chaînes Pipeline/ReAct, documentation six langues et cartes vivantes, dépendances/lockfiles conformes, build Docker propre si impact. `task ci:fast` précède tout push demandé ; le présent travail n'effectue aucune opération Git.

La documentation nouvelle n'est pas indexée par Git dans cette tâche. Un contrôle de liens de fichiers peut vérifier les documents présents ; il ne remplace pas le verdict de `task lint:docs` sur l'index ni le contrôle global de CI. Il ne faut pas corriger d'autres chantiers pour rendre une analyse artificiellement verte.

## 8. Auto-évaluation et limites restantes

| Critère demandé | Évaluation |
|---|---|
| Exhaustivité et absence de zone bloquante | Le périmètre, les états dégradés, la propriété des données, les contrats et les conditions d'arrêt sont définis. **Une certitude de 100 % serait injustifiée** : l'implémentation, les vrais éditeurs et les fournisseurs doivent encore être qualifiés. |
| Trois points initialement insuffisants | **Fermés avec satisfaction au niveau conception** : attribution personnelle, part interactive protégée et tour de rôle, deux tables de travaux composant les reçus natifs. Alternatives, contre-exemples, preuve SQL et limites publiés. |
| Hypothèses confrontées au code | Réutilisations E01–E23 inspectées ; historique de 393 tests, puis passe distincte de 126 unités et 5 intégrations natives. Quatorze scénarios SQL de conception complètent les contre-exemples. Aucun de ces résultats n'est présenté comme un test News déjà écrit. |
| Tokens/coûts/quotas | Attribution, plafonds imbriqués, plan complet, calcul borné/cache long, instant tarifaire et jour natif, reprises/annulations définis et simulés. Prix effectifs, qualité fournisseur et charge de production restent à mesurer. |
| Registres/mémoire | Identité, comptabilité, consultation, décision et action séparées ; aucun apprentissage ou RAG implicite ; déclarations et tests de cycle de vie prévus. |
| Responsive/accessibilité | Parcours et composants actuels identifiés ; matrice de formats, langues, focus, reflow et devices définie. Aucun écran News ne peut encore être déclaré validé visuellement. |
| Démarrage du développement | Oui après validation du cadrage : L0 fournit les fixtures et oracles, puis onze lots ordonnés. Aucun choix d'infrastructure fondamental n'est laissé à une improvisation pendant le code. |

Restent **non exécutés** : qualification de sites réels pour News, revue de politique de contenu, fidélité de traduction par fournisseur, tests de stockage/concurrence News, charge, E2E News et validation sur appareils physiques. Ils ne sont pas déclarés « passés » par analogie avec Radio ou Média. Les limites des tests existants, les états d'indisponibilité et les conditions de révision du périmètre figurent dans les livrables ; aucune promesse de livraison ou d'absence totale de risque n'en découle.

## T32 — User-language originals (owner amendment, 2026-12-01)

- Preserve exact source words and block semantics in all six account languages, with regional source tags and no model/configuration/pricing call.
- Contradictory publisher tag, unsupported source language, uncertain/short evidence, mixed blocks and a foreign tail after a long target-language lead.
- Original content remains available with a zero News spend allowance; two concurrent commands reserve nothing and publish one owned view.
- Current account locale and immutable source authority are rechecked before local binding and publication. A cancelled publication recovers; a changed locale withdraws the obsolete pending result.
- Ready originals participate in the existing SQL search, dashboard preview and independent saved-copy contract. No foreign-language fallback in another locale.
- Frontend differentiates original, translated and mixed text; pending preparation is not advertised as a paid translation. Six-locale parity and native reader flow remain required.
