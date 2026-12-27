# Index de la Documentation LIA

> Carte complète de toute la documentation du projet LIA - Assistant IA multi-agent avec LangGraph

**Version**: 7.12
**Dernière mise à jour**: 2026-11-08
**Statut**: Complète (490+ documents)

---

## Vue d'Ensemble

Cette documentation couvre l'intégralité du projet **LIA** : un assistant IA conversationnel multi-agent basé sur **LangGraph 1.3.0**, **FastAPI 0.163.2**, et **Next.js 16**.

| Métrique | Valeur |
|----------|--------|
| Documents totaux | 1 000+ (1 063 fichiers Markdown, mesuré le 2026-11-28) |
| Documents techniques | 142 |
| Guides pratiques | 30 |
| Runbooks | [index rendu depuis les règles d'alerte](./runbooks/README.md) |
| ADRs | 428 ADR files (ADR-431 latest — ADR-008 n'a pas de fichier séparé ; le numéro 349 reste réservé à un chantier distinct) |
| Fiches knowledge (RAG système) | [Fichiers de la FAQ système](knowledge/) |

---

## Par Où Commencer ?

- [News : fonctionnement](./technical/NEWS.md), [guide utilisateur](./guides/GUIDE_NEWS.md), [reprise après incident](./runbooks/NEWS_RECOVERY.md) et [ADR-402](./architecture/ADR-402-News-Owned-Evidence-And-Durable-Paid-Work.md) — preuves locales et limites de qualification dans le journal ci-dessous.

- [Boîte e-mail de LIA : fonctionnement](./technical/LIA_MAILBOX.md), [ADR-427](./architecture/ADR-427-LIA-Has-A-Mailbox-Of-Its-Own-A-Private-Line-With-One-Person.md), [fiche d'alerte](./runbooks/alerts/LiaMailbox.md), [spécification](./superpowers/specs/2026-12-23-lia-mailbox-design.md) et [plan](./superpowers/plans/2026-12-23-lia-mailbox-plan.md) — un connecteur Google dédié, un tour par e-mail dans la discussion principale, une seule porte d'envoi vers l'adresse vérifiée du compte, un quatrième canal de notification ; mesures sur vraie boîte du 23/12, journal d'exécution dans le plan.
- [Initiatives préparées : spécification](./superpowers/specs/2026-12-24-prepared-initiatives-design.md) et [plan](./superpowers/plans/2026-12-24-prepared-initiatives-plan.md) — quand LIA parle de son propre chef, c'est avec le travail fait : un fait repéré (un e-mail, un rendez-vous), travaillé par un tour en lecture seule, dit dans la discussion ou clos en silence ; le heartbeat garde les alertes et cesse d'offrir ; les mesures du 24/12 et ce qui n'est pas établi sont dans la spécification ; rien n'est codé.
- [Veille Hindsight : six chantiers, conception et plan](./superpowers/plans/2026-12-24-veille-hindsight-plan.md) — candidats par document dans les espaces, ancien état d'un fait de vie, recherche par tous les mots, changements de mémoire visibles et réversibles, mesure des gels de la boucle d'événements, marque du modèle d'embedding ; mesures des 23 et 24/12, rien de codé ; deux lots retenus le 24/12 (dans les espaces, tout le lot admis jugé et des candidats par document ; la recherche par tous les mots), les quatre autres gardés pour mémoire.
- [Compte habité par un modèle : fonctionnement](./technical/RESIDENT.md), [ADR-430](./architecture/ADR-430-A-Model-May-Hold-An-Account-And-Never-Passes-For-A-Person.md), [fiche d'alerte](./runbooks/alerts/ResidentSessionsFailing.md), [spécification](./superpowers/specs/2026-12-22-resident-account-design.md) et plans — [le résident](./superpowers/plans/2026-12-22-resident-account-plan.md), [couloirs « Idées » et « Bugs » du Workboard](./superpowers/plans/2026-12-22-workboard-feedback-lanes-plan.md), [skill proposé installé depuis le chat](./superpowers/plans/2026-12-22-skill-proposal-install-plan.md) — un compte ordinaire dont le titulaire est un modèle qui vit par séances, parle à LIA par la porte du chat et répond lui-même aux cartes ; carnet, réveil, garde-fous ; mesures du banc du 22/12
- [Le fil : analyse](./superpowers/plans/2026-12-14-le-fil-analyse.md) et [plan](./superpowers/plans/2026-12-14-le-fil-plan.md) — une page entre Accueil et Chat : le contexte de la personne en cartes, mélangées par catégorie, datées de leur ajout au fil ; intervalle et profondeur réglables, retraits retrouvables ([ADR-422](./architecture/ADR-422-The-Feed-An-Update-Registers-A-Display-Reads-Again.md), [FEED.md](./technical/FEED.md)).
- [News : analyse](./superpowers/plans/2026-11-30-news-analysis.md), [plan TDD](./superpowers/plans/2026-11-30-news-implementation-plan.md), [validation](./superpowers/plans/2026-11-30-news-validation.md), [arbitrages éprouvés](./superpowers/plans/2026-12-01-news-decisions-and-proofs.md) et [journal d’implémentation](./superpowers/plans/2026-12-01-news-implementation-evidence.md) — sources web/RSS, traduction obligatoire, aides IA contrôlées, lecteur responsive et carte du dashboard ; implémentation en cours, non livrée.
- [Panneau de diagnostic : analyse](./superpowers/plans/2026-11-30-debug-panel-analysis.md), [plan TDD](./superpowers/plans/2026-11-30-debug-panel-plan.md), [preuves de conception](./superpowers/plans/2026-11-30-debug-panel-evidence.md), [simulations](./superpowers/plans/2026-11-30-debug-panel-simulations.md) et [journal d'implémentation](./superpowers/plans/2026-12-03-debug-panel-implementation-evidence.md) — observation liée à la visibilité, chronologie réelle, qualification et limites mesurées lot par lot.
- [Accès externe : analyse](./superpowers/plans/2026-11-29-external-access-analysis.md), [spécification](./superpowers/specs/2026-11-29-external-access-design.md) et [plan](./superpowers/plans/2026-11-29-external-access-plan.md) — clé personnelle et API REST en texte brut pour Siri et Raccourcis, Android, ESP32 et serveurs, accès complet sans confirmation sur le registre des actes, guides d'intégration dans les réglages (v4 du 11/12 : REST d'abord, mesures de production) ; serveur MCP 2026-07-28 avec OAuth 2.1 en phase 2 ; phase 1 implémentée le 11/12 ([ADR-420](./architecture/ADR-420-External-Access-Speaks-As-The-Person-In-Plain-Text.md), [EXTERNAL_ACCESS.md](./technical/EXTERNAL_ACCESS.md)).
- [Entraînement : textes longs, fenêtre, cache et voix — analyse préalable](./superpowers/plans/2026-11-24-training-long-texts-robustness-analysis.md) — Quartier des langues et Théâtre : fenêtre d'historique à l'écrit, refus précoce d'une scène trop longue, cache des appels répétés, budget oral par modèle vocal, garde des bornes de sortie ; proposition sans code métier.
- [Interface adjustments — 2026-11-21](./superpowers/plans/2026-11-21-interface-adjustments-progress.md) — dashboard, weather, SMS, native health page and navigation refinements.

- [Média : spécification](./superpowers/specs/2026-11-26-media-section-design.md) et [plan](./superpowers/plans/2026-11-26-media-section-plan.md) — programme TV par pays (sources XMLTV qualifiées) et cinéma TMDB, réglages, outils et cartes du chat ; remplace la proposition Vidéo du 20/11 ([analyse](./superpowers/plans/2026-11-20-video-analysis.md), [spécification](./superpowers/specs/2026-11-20-video-domain-design.md), [plan](./superpowers/plans/2026-11-20-video-implementation-plan.md)).
- [Carte « Ce soir à l’écran »](./superpowers/plans/2026-11-30-media-home-card.md) — sélection illustrée, liste personnelle prioritaire, horaires et ouverture de la fiche exacte ; plan et preuves de vérification.
- [Stream, troisième onglet Media : analyse](./superpowers/plans/2026-11-30-media-stream-analysis.md), [plan TDD](./superpowers/plans/2026-11-30-media-stream-plan.md), [preuves de conception](./superpowers/plans/2026-11-30-media-stream-evidence.md), [contrats](./superpowers/plans/2026-12-01-media-stream-closure.md) et [journal d'implémentation](./superpowers/plans/2026-12-01-media-stream-implementation.md) — films et séries par plateforme, offres datées, admission globale, liste typée et reçus IA durables ; implémentation locale et qualification documentée, sans déploiement.
- [Ajustements transverses : analyse préalable](./superpowers/plans/2026-11-08-cross-app-adjustments-analysis.md), [plan TDD](./superpowers/plans/2026-11-08-cross-app-adjustments-plan.md) et [preuves de livraison](./superpowers/plans/2026-11-09-cross-app-adjustments-progress.md) — messages peer directs, thème automatique personnalisable, filtres des espaces/alertes et menus de sélection IA communs.
- [Monde LIA : fonctions natives et espace partagé](./technical/WORLD_PROTOTYPE.md) — accès dans l'application, activation, commandes, architecture et limites de qualification.
- [Monde LIA : analyse des performances et ressources](./superpowers/plans/2026-11-21-world-resource-analysis.md) et [plan d'optimisation](./superpowers/plans/2026-11-21-world-resource-plan.md) — mesures applicatives, dépendances des caches, réutilisation des géométries, réserve de sols et preuves sur trois moteurs.
- [LIA World: garden and game refinement](./superpowers/specs/2026-11-17-world-garden-and-games-design.md) — approved landscape, ambient-life and arcade design; [implementation plan](./superpowers/plans/2026-11-17-world-garden-and-games.md).
- [Monde LIA V1 : plan](./superpowers/plans/2026-10-23-lia-world-v1.md) et [preuves par lot](./superpowers/qualification/2026-10-23-world-v1-ledger.md) — périmètre accepté, aperçus et qualification.

### Pour les Nouveaux Développeurs

| Étape | Document | Description |
|-------|----------|-------------|
| 1 | [GETTING_STARTED.md](./GETTING_STARTED.md) | Installation et premiers pas |
| 2 | [ARCHITECTURE.md](./ARCHITECTURE.md) | Architecture globale du projet |
| 3 | [STACK_TECHNIQUE.md](./technical/STACK_TECHNIQUE.md) | Référence versions technologies |
| 4 | [GUIDE_DEVELOPPEMENT.md](./guides/GUIDE_DEVELOPPEMENT.md) | Workflow de développement |
| 5 | [GUIDE_API.md](./guides/GUIDE_API.md) | Guide de l'API REST |

### Pour les Architectes

| Document | Description |
|----------|-------------|
| [ARCHITECTURE.md](./ARCHITECTURE.md) | Architecture globale |
| [Cartes vivantes](./maps/README.md) | [Carte fonctionnelle](./maps/functional-map.html) (briques, dépendances, parcours), [carte technique](./maps/technical-map.html) (couches, technologies, chemins du dépôt) et [historique des décisions](./maps/adr-history.html) (chaque ADR vulgarisée, par thème et par chapitre) — publiées aussi sur le site public, rubrique « Cartes » (`/maps`), dans les six langues |
| [Plan d'architecture](./maps/README.md#the-architecture-plan) | Tout le système sur [une page interactive](https://lia.jeyswork.com/architecture-plan.html) servie par le site : architecture technique globale, une sous-architecture par périmètre, doctrine et inventaires lus dans le code — générée depuis le dépôt à chaque release (`task docs:architecture`), jamais éditée à la main |
| [ARCHITECTURE_LANGRAPH.md](./ARCHITECTURE_LANGRAPH.md) | **Le graphe** : nodes, routing, state, HITL, streaming, INTELLIPLANNER — la référence LangGraph |
| [ARCHITECTURE_AGENT.md](./ARCHITECTURE_AGENT.md) | **Le manuel du domaine agents** : ajouter un connecteur, un agent, un tool ; manifestes, cache, DI, contexte, tests |
| [STATE_AND_CHECKPOINT.md](./technical/STATE_AND_CHECKPOINT.md) | State management et persistence (les reducers font autorité ici) |
| [TELEPHONY.md](./technical/TELEPHONY.md) | Téléphonie agentique (appels sortants, ADR-127) ; le téléphone comme canal — numéro vérifié, appel du titulaire sans carte, relais en tour, outils en direct dérivés du catalogue avec projection vocale, une dépense par appel, domaines et personnalité de la personne, périmètre du portail (ADR-290) ; le mode Live du téléphone — la session Live du navigateur sur la ligne, chaque demande un tour de chat pendant l'appel par un pont serveur, Live / Live direct au choix de la personne, disponible seulement où le vendeur peut rappeler l'API (ADR-301) ; calcul, journal et activité offerts à la voix, pas les fichiers générés (ADR-318) ; deux vendeurs derrière une couture, ElevenLabs Agents ou Fish Audio Agents, un seul par compte — chez Fish Audio un agent armé par publication, le webhook écrit par LIA, aucun appel réel encore passé (ADR-393) |
| [MEETINGS.md](./technical/MEETINGS.md) | Enregistrement de réunions et comptes rendus structurés (ADR-258), bibliothèque de modèles (ADR-259), retour dans la discussion de départ (ADR-378) |
| [WORKBOARD.md](./technical/WORKBOARD.md) | Le tableau de tickets (ADR-276) : sept colonnes, un porteur, un résultat ; LIA exécute les tickets qui lui sont affectés ; des catégories, et un couloir par catégorie |
| [WRITING_WORKSPACE.md](./technical/WRITING_WORKSPACE.md) | Atelier de rédaction privé, propositions à réviser, historique et export |
| [FOCUS.md](./technical/FOCUS.md) | Concentration (ADR-392) : préparation, minuteur personnel, bilan privé, aide IA explicite et présence partagée facultative ; [reprise opérateur](./runbooks/FOCUS_RECOVERY.md) |
| [LANGUAGE_QUARTER.md](./technical/LANGUAGE_QUARTER.md) | Quartier des langues, parcours écrit et Live, révision et conservation privées |
| [THEATRE.md](./technical/THEATRE.md) | Théâtre : répétitions privées, documents libres et recherches explicites ; implémentation et qualification en cours |
| [LIVE_MODE.md](./technical/LIVE_MODE.md) | Le mode Live vocal (ADR-299, ADR-300, ADR-301, ADR-393) : parole à parole sur la clé de la personne, Gemini Live, GPT-Live, ElevenLabs Agents ET Fish Audio Agents (un agent qui tourne sur sa dernière version PUBLIÉE : LIA n'y publie jamais les réglages en attente de la personne) (catégorie additive, deux fils sous une couture — jeton ou offre SDP, fonction ou délégation native), la voix délègue toute demande au moteur du chat, la session DIRECTE qui tient les outils de lecture elle-même, une session par compte, silence et plafond par modèle, le compteur indicatif du fournisseur (facturation `vendor` : montrée, jamais enregistrée), la dépense de LIA sur la carte de clôture, le mode direct relayé à la fin comme au téléphone |
| [RADIO.md](./technical/RADIO.md) | La radio personnelle (ADR-324) : une rédaction d'instance sans modèle et une antenne par auditeur qui ne tourne que pendant qu'il écoute ; grille déterministe, modèles qui n'écrivent que ce que des faits citent, voix et mixage, coût en direct ; routes et refus codés, réglages, tâches de fond, métriques et alerte |
| [WORLD_PROTOTYPE.md](./technical/WORLD_PROTOTYPE.md) | Monde isométrique natif (ADR-365) : admission et mouvements sous autorité Redis, panneaux privés, correspondance humaine et traduction consentie, présence entre pairs, bornes d’arcade sous autorité serveur, gestes, photos privées, tableau de bord à table ; activation et qualification matérielle séparées ([registre interactions et jeux](./superpowers/qualification/2026-10-27-world-interactions-and-play.md)) |
| [BOOKMARKS.md](./technical/BOOKMARKS.md) | Les réponses qu'une personne conserve hors de ses conversations (ADR-282) : une copie, pas un pointeur ; l'onglet « Bookmarks » de « Mes fichiers générés » ; chaque réponse conservée projetée dans l'espace de connaissances « Réponses conservées » du compte, réclamée, comptée, retirée avec le bookmark (ADR-291) |
| [PROACTIVE_DISCUSSIONS.md](./technical/PROACTIVE_DISCUSSIONS.md) | Les discussions proactives (ADR-358, ADR-359, ADR-360) : une exécution de bout en bout, et surtout le contexte — ce qui est lu, admis, interprété, gardé et oublié ; une reconstruction qui couvre tout ce qu'elle peut payer, la réservation dimensionnée à la marge du jour, la mesure sans écriture |
| [TOOL_ASSISTS.md](./technical/TOOL_ASSISTS.md) | Ce que LIA fait depuis les Outils (ADR-372) : un clic, un appel, une proposition que la personne termine à la main ; une porte, le contexte borné `domains/tool_assists/`, les refus, les bornes, comment ajouter une assistance |
| [WORKBENCH.md](./technical/WORKBENCH.md) | La section « Outils » (ADR-369) : la personne consulte et agit à la main sur son courrier, son agenda, ses tâches, ses contacts, ses fichiers (Google Drive ou OneDrive) et ses lampes Hue, sans modèle ; une porte, un vocabulaire de refus, un descripteur de ce que chaque fournisseur accepte, la parité qui atteint les outils de l'assistant, aucune ligne de registre ; routes, refus, métriques |
| [INTERACTIVE_PAGES.md](./technical/INTERACTIVE_PAGES.md) | Les pages interactives (ADR-370) : un jeu, un quiz ou un petit outil écrit par le modèle et exécuté dans la conversation, dans un cadre isolé, avec son fichier `.html` |
| [WHOLE_DOCUMENTS.md](./technical/WHOLE_DOCUMENTS.md) | What a set of documents gives (ADR-428): what a search covers, documents identified then read whole, a dataset checked against them, pages and files built on it by reference |
| [PROVENANCE_AND_CAPABILITIES.md](./technical/PROVENANCE_AND_CAPABILITIES.md) | Provenance bornée des conclusions et carte des capacités (ADR-201, ADR-204) |
| [ONBOARDING_TOUR.md](./technical/ONBOARDING_TOUR.md) | The guided tour of a new account (ADR-429): a dialogue presented by the person's companion, whose steps play LIA instead of describing it; what it is made of, the rules a change must keep (one table of steps, demonstrations that ask nothing of the server, real settings through the settings' doors), how to add a step and how to prove it |
| [RESIDENT.md](./technical/RESIDENT.md) | An account lived in by a model (ADR-430): the sessions it paces, the gestures it has and what it may not reach, what wakes it, the sentence everything that leaves carries and what no code can hold, what each trigger costs, the administration's screens, how to try it and how to change it |
| [USER_GUIDE.md](./technical/USER_GUIDE.md) | Le guide utilisateur dans l'application (`/dashboard/faq/guide`) : premiers pas, vue d'ensemble, un chapitre illustré par thème ; de quoi il est fait, comment le modifier dans les six langues, ce qui l'empêche de devenir faux |
| [DEMO_INSTANCE.md](./technical/DEMO_INSTANCE.md) | Démonstrateur libre : image standard isolée, plafond, capacités, purge nocturne, surface vérifiée (ADR-216→218) |
| [DEBUG_PANEL.md](./technical/DEBUG_PANEL.md) | Diagnostic facultatif : visibilité, chronologie, faits enregistrés, coûts, droits et rétention (ADR-209) |
| [ADR_INDEX.md](./architecture/ADR_INDEX.md) | Architecture Decision Records (428 ADR files) |

### Pour les Product Managers

| Document | Description |
|----------|-------------|
| [HITL.md](./technical/HITL.md) | Human-in-the-Loop (approbations utilisateur) |
| [LLM_PRICING_MANAGEMENT.md](./technical/LLM_PRICING_MANAGEMENT.md) | Gestion des coûts LLM |
| [JEV_INTEGRATION.md](./technical/JEV_INTEGRATION.md) | Décisions natives TypeSafe, bascule à chaud par usage, repli et comptabilité |
| [EMAIL_EVENT_CLASSIFICATION.md](./technical/EMAIL_EVENT_CLASSIFICATION.md) | Qualifications natives email/agenda, preuves fictives et statut de validation |
| [MAIL_REPLY_STATE.md](./technical/MAIL_REPLY_STATE.md) | Situation d'un mail dans sa conversation (ADR-379) : déjà répondu, réponse en brouillon, réponse reçue ; un décideur, une lecture par page et par fournisseur, une porte à échec ouvert, ce que fait chaque surface (chat, heartbeat, briefing, relations, Outils), le registre des listeurs et sa garde |
| [Qualification locale v3.3.0](./superpowers/qualification/v3.3.0-2026-10-19/README.md) | Matrice de validation, revue adversariale, installabilité, coûts et limites explicites |
| [PEER_CAPABILITY_TRANSFERS.md](./technical/PEER_CAPABILITY_TRANSFERS.md) | Copies de skills/MCP/plugins entre peers, désactivation initiale, confiance et rétention |
| [JEV_SEMANTIC_QUALIFICATION.md](./technical/JEV_SEMANTIC_QUALIFICATION.md) | Qualification mesurée de JEV pour le typage sémantique, et réalignement des questions livrées |
| [APPLICATION_COMMANDS.md](./technical/APPLICATION_COMMANDS.md) | Account-scoped application commands, current authority, confirmations and secure browser continuations |
| [NATIVE_AVATAR_VOLUME.md](./technical/NATIVE_AVATAR_VOLUME.md) | Reviewed native artwork, bounded body relief, facial projection and graphics lifecycle |
| [COMPANION_3D.md](./technical/COMPANION_3D.md) | The companions that are real 3D models (ADR-425) and their theatre (ADR-426): who they are, how they read the same rig, the second engine and how to write a scene, the faces, weather and garments, the published files, resources and measured costs, how to add a companion, the film |
| [MOTION_DESIGN.md](./technical/MOTION_DESIGN.md) | Editable film construction, faithful native views, review, delivery and update procedure |
| [GOOGLE_API_TRACKING.md](./technical/GOOGLE_API_TRACKING.md) | Suivi consommation Google Maps Platform |
| [METRICS_REFERENCE.md](./technical/METRICS_REFERENCE.md) | Métriques business |

### Pour les DevOps / SRE

| Document | Description |
|----------|-------------|
| [GETTING_STARTED.md](./GETTING_STARTED.md) | Déploiement Docker |
| [CI_CD.md](./technical/CI_CD.md) | Pipeline CI thin (ADR-151), hook pre-commit, workflows |
| [OBSERVABILITY_AGENTS.md](./technical/OBSERVABILITY_AGENTS.md) | Stack observabilité complète |
| [TIMEOUT_REGISTRY.md](./technical/TIMEOUT_REGISTRY.md) | Référence centralisée de tous les timeouts backend (HTTP, tools, locks, scheduler, SSE/WS) — Settings, ranges, defaults, cascades |
| [GUIDE_OBSERVABILITY.md](./guides/GUIDE_OBSERVABILITY.md) | Guide observabilité quickstart |
| [runbooks/](./runbooks/) | Runbooks opérationnels (34+ procédures) |
| [audit/](./audit/README.md) | **Audit technique public** — résumé (7.9/10 au V15 du 25/10/2026 sur la 3.6.0 commitée, 24 périmètres normalisés ISO/IEC 25010:2023, 17 constats ouverts dont 1 majeur, historique des cycles) + [rapport V15](./audit/AUDIT_CODEBASE_2026-10-25_CONSOLIDE_V15.html), [rapport de révision V14](./audit/AUDIT_CODEBASE_2026-10-22_CONSOLIDE_V14-revision.html) et [rapport V14](./audit/AUDIT_CODEBASE_2026-10-22_CONSOLIDE_V14.html) + [registre des constats](./audit/findings_register.json) + [protocole reproductible](./audit/AUDIT_PROTOCOL.md) et pipeline de republication |

---

## Documentation Principale

| Document | Description | Statut |
|----------|-------------|--------|
| [GETTING_STARTED.md](./GETTING_STARTED.md) | Guide d'installation complet | ✅ |
| [ARCHITECTURE.md](./ARCHITECTURE.md) | Architecture globale, patterns, technologies | ✅ |
| [INDEX.md](./INDEX.md) | Ce document - carte de la documentation | ✅ |
| [Cartes vivantes](./maps/README.md) | Carte fonctionnelle, carte technique et historique illustré de toutes les décisions — pages interactives du site public (`/maps`, six langues) et documents HTML français, tirés des mêmes données et vérifiés à chaque commit | ✅ |
| [GUIDE_SHOWROOM.md](./guides/GUIDE_SHOWROOM.md) | Showroom `/demo` : expliquer, mise en œuvre, paramétrer, déployer, exploiter | ✅ |
| [Programme showroom public](./superpowers/specs/2026-08-05-public-web-showroom-program.md) | P0 mission guidée /demo → P1 installateur → P2 démo live isolée | ✅ |
| [Plan P0 showroom](./superpowers/plans/2026-08-05-public-web-showroom-lot0.md) | Implémentation de la mission guidée client-only | ✅ |
| [Brief de campagne](./superpowers/specs/2026-08-05-public-showroom-campaign-brief.md) | Ask. Approve. Verify. — canaux, mesure, gates | ✅ |
| [Playbook de lancement](./marketing/PUBLIC_SHOWROOM_LAUNCH_PLAYBOOK.md) | Checklist opérationnelle de publication du showroom | ✅ |
| [Addendum audit installateur](./superpowers/specs/2026-08-05-self-host-installer-audit-addendum.md) | 15 bloqueurs + gates G0-G6 du self-host (ADR-215 réservé) | ✅ |
| [Plan d'activation installateur](./superpowers/plans/2026-08-05-self-host-installer-activation.md) | Exécution TDD de l'installateur (B01-B15) | ✅ |
| [Serveurs de modèles locaux](./superpowers/plans/2026-10-06-openai-compatible-servers.md) | Analyse et plan TDD : oMLX, llama.cpp, LM Studio et Ollama natif ; coûts locaux zéro et preuves des sondes API stables | Proposition + qualification |
| [Discussions annexes : analyse](./superpowers/plans/2026-11-09-secondary-conversations-analysis.md) | Principale permanente, historiques isolés, apprentissages partagés : preuves, arbitrages, impacts, risques et matrice de tests | Proposition, sans implémentation métier |
| [Discussions annexes : plan TDD](./superpowers/plans/2026-11-09-secondary-conversations-plan.md) | Lots ordonnés : identité/runtime, routage, fichiers, nettoyage, mémoire, Live, frontend et qualification | Prêt pour revue |
| [Discussions annexes : contre-revue](./superpowers/plans/2026-11-09-secondary-conversations-counter-review.md) | Alternatives éprouvées, concurrence et volume, clôture des écritures et reprise du nettoyage ; preuves et limites | Conception révisée, sans code métier |
| [Ajustements des interfaces : spécification](./superpowers/specs/2026-10-16-ajustements-interfaces-design.md) | Matrice des demandes, alternance des fonds, comportements et suggestions UX | Implémentée (R00–R30), livrée en v3.1.0 |
| [Ajustements des interfaces : plan](./superpowers/plans/2026-10-16-ajustements-interfaces.md) | Lots par composants, sauvegarde avatar, aperçus et validations | Exécuté et qualifié (Chromium), livré en v3.1.0 |
| [Réanalyse de l'expérience UI](./superpowers/specs/2026-10-16-experience-ui-review.md) | Cohérence visuelle et comportementale, continuité de navigation et observation mobile | Axes acceptés implémentés en v3.1.0 |
| [Living avatar limbs](./superpowers/specs/2026-11-07-avatar-limb-animation-design.md) and [implementation plan](./superpowers/plans/2026-11-07-avatar-limb-animation.md) | Articulation adapted to each companion, contextual and resting motion, material refinement and visual acceptance | Implemented locally; qualification in execution record |
| [Application tools design](./superpowers/specs/2026-10-06-lia-application-tools-design.md) | Source-backed application parity, mandatory HITL, administrative authority and device interactions | Proposed |
| [Application tools TDD plan](./superpowers/plans/2026-10-06-lia-application-tools.md) | Sequenced implementation and qualification of the application tools | Proposed |
| [LIA isometric world analysis](./superpowers/specs/2026-10-09-lia-isometric-world-analysis.md) | Source-backed functional/technical design, one common world, five-to-ten admission, privacy, 2.5D rendering and TDD qualification | Proposed |
| [LIA world validation and visuals](./superpowers/specs/2026-10-09-lia-isometric-world-validation.md) | Scoped existing tests, Redis/rendering/Pi probes, hypothesis ledger and five representative visual concepts including multilingual text | Characterized; full-world qualification pending |
| [LIA world V1 and extensible foundation](./superpowers/specs/2026-10-09-lia-isometric-world-v1-scope.md) | Accepted launch scope, typed evolution contracts, retained social/private/mobile experience and conditional assisted-work planning objectives | Scope accepted; generic design required |
| [LIA world global architecture and game-quality review](./superpowers/specs/2026-10-09-lia-isometric-world-global-review.md) | Fresh source audit and primary research; strict translation attempts, socket security, movement/camera/input, integration lifetimes, risk oracles and measurable quality gates | Accepted V1 refined; runtime qualification pending |
| [LIA world: MalinosLand reference and concepts](./superpowers/specs/2026-10-20-lia-world-malinosland-reference.md) | Owner-selected visual base, inspected source/screenshots, reusable game concepts, selective Phaser investigation and LIA/licensing boundaries | Visual reference accepted; implementation and qualification pending |
| [LIA World experiences dossier](./superpowers/specs/2026-10-29-world-experiences/README.md) | Four workstreams, accepted decisions and native contract handoffs. [Language quarter](./superpowers/specs/2026-10-29-world-experiences/03-language.md) includes staged-source comparison, design, qualification and implementation plan. | D01–D11 accepted 2026-11-03. Language framing delivered 2026-11-19 with G4 open. |

---

## Documentation Technique

### Architecture & Système

| Document | Description | Statut |
|----------|-------------|--------|
| [ARCHITECTURE_LANGRAPH.md](./ARCHITECTURE_LANGRAPH.md) | LangGraph, nodes, routing, orchestration | ✅ |
| [STATE_AND_CHECKPOINT.md](./technical/STATE_AND_CHECKPOINT.md) | MessagesState, reducers, PostgreSQL checkpointing | ✅ |
| [MESSAGE_WINDOWING_STRATEGY.md](./technical/MESSAGE_WINDOWING_STRATEGY.md) | Windowing par node, truncation, compaction intelligente (F4), performance | ✅ |
| [COMPACTION_v2.md](./technical/COMPACTION_v2.md) | Compaction v2 — hardening (timeouts, retry, truncation fallback), SSE events, keepalive concurrent, sonner toast UX, runbook (2026-05) | ✅ |
| [CONVERSATION_HISTORY_PAGINATION.md](./technical/CONVERSATION_HISTORY_PAGINATION.md) | Keyset (scroll-up) pagination on `/conversations/me/messages` — has_more/next_cursor contract, frontend sentinel + scroll-preservation, env-tunable bounds (2026-05) | ✅ |
| [TOKEN_TRACKING_AND_COUNTING.md](./technical/TOKEN_TRACKING_AND_COUNTING.md) | Token tracking, alignment DB/Prometheus ; une écriture de cache facturée à son prix sur tous les chemins (ADR-306); frozen pricing per physical attempt and known-spend settlement after failure/cancellation | ✅ |
| [DATABASE_SCHEMA.md](./technical/DATABASE_SCHEMA.md) | Schema PostgreSQL complet, migrations Alembic | ✅ |
| [STACK_TECHNIQUE.md](./technical/STACK_TECHNIQUE.md) | Référence complète versions technologies | ✅ |
| [REACT_EXECUTION_MODE.md](./technical/REACT_EXECUTION_MODE.md) | ReAct execution mode — 5-node loop (dont `react_recovery` : un tour jugé sur son résultat, un écart déclaré qui achète une passe de reprise bornée, ADR-310), cache de prompt inter-tours au rythme d'échanges que chacun choisit, historique par blocs ancrés sur le compteur de tours (ADR-308, ADR-309, ADR-311), verdict d'échec structurel (ADR-303), pipeline vs ReAct, tools, HITL, skills, mémoire à parité pipeline et budget gagné à la progression (ADR-248), scripts Python éphémères dans le bac à sable des skills (ADR-249), sortie réseau par un seul proxy avec question à trois réponses réglée dans la boucle (ADR-298), bloc de données d'outil partagé avec la réponse du pipeline (ADR-347) | ✅ |
| [Plan latence/TTFT](./superpowers/plans/2026-07-10-latency-optimization-plan.md) | Instrumentation par étage (`langgraph_stage_duration_seconds`), protocole reproductible (`scripts/perf/measure_ttft.py`), shortlist chiffrée & avant/après | 🚧 |
| [Analyse latence dashboard et MCP](./superpowers/specs/2026-10-20-dashboard-mcp-latency-systemic-analysis.md) | Diagnostic daté, contrats vérifiés, architecture progressive, confidentialité, coûts, risques et matrice de tests | Étude |
| [Plan TDD dashboard et MCP](./superpowers/plans/2026-10-20-dashboard-mcp-latency.md) | Lots indépendants puis qualification transverse, sans implémentation ni déploiement à ce stade | Étude |
| [Chat and dashboard latency analysis](./superpowers/specs/2026-10-21-chat-dashboard-latency-analysis.md) | Revision of the 2026-10-20 study: verified facts with file:line, persisted MCP catalogue served while revalidated and verified at use (amends ADR-338), pre-graph commit and archive-first, dashboard without re-collection then progressive over a signed act (amends ADR-271), costs, registers, UX, risks and test matrix | Proposed — two owner questions open |
| [Chat and dashboard latency plan](./superpowers/plans/2026-10-21-chat-dashboard-latency.md) | Ordered TDD lots (baseline, journey metrics, dashboard quick wins, weather clients, pre-graph re-order, MCP snapshot, preparation, verification, notices, progressive dashboard, safe retries, network diagnosis) with ratchet constraints | Proposed |
| [BACKGROUND_RUNS.md](./technical/BACKGROUND_RUNS.md) | Exécution détachée du chat (ADR-117) — producteur + Redis Streams, archive-first, drain shutdown, flag `BACKGROUND_RUNS_ENABLED` | ✅ |
| [BRIEFING_DOMAIN.md](./technical/BRIEFING_DOMAIN.md) | Today Briefing — bounded context autonome sans LangGraph (ADR-077) : fetchers `asyncio.gather`, cache Redis par section, endpoints split cards/synthesis | ✅ |
| [FEED.md](./technical/FEED.md) | Le fil (ADR-422) : le contexte de la personne en UNE liste de cartes, de la plus récemment ajoutée à la plus ancienne, vingt types mêlés ; une mise à jour inscrit (fournisseurs lus en parallèle, réponses gardées, clés d'occurrence datées de leur ajout), un affichage relit (aucun contenu copié, aucun appel fournisseur) ; retraits, repère de dernière visite, coût par déclencheur | ✅ |
| [AI_ACT_TRACEABILITY.md](./technical/AI_ACT_TRACEABILITY.md) | Traçabilité (ADR-263, lots 5 à 9) : ce que LIA enregistre, ce que le scellement par compte prouve — et, dit noir sur blanc, ce qu'il ne prouve pas ; la carte de l'article 12 lot par lot, la fenêtre publiée, l'exploitation du notaire ; les registres lus par le modèle avec des totaux exacts (`get_my_activity_tool`, ADR-318) | ✅ |
| [DIAGNOSTICS_DOMAIN.md](./technical/DIAGNOSTICS_DOMAIN.md) | Auto-diagnostic (ADR-247, ADR-266, ADR-361) : lecture Prometheus/Loki/Alertmanager qui ne lève jamais, catalogue de requêtes borné, auto-contrôle leader, sonde de sortie qui nomme l'étape fautive et confirme une coupure sur des essais espacés, mémoire d'incidents, diagnostic LLM budgété sur un dossier de preuves collecté au moment du diagnostic (recettes par clé de corrélation, échec ouvert source par source), advisor de dégradations sur le chemin de réponse | ✅ |
| [DEBUG_PANEL_ARCHITECTURE.md](./technical/DEBUG_PANEL_ARCHITECTURE.md) | Observation passive : baux, transport indépendant, propriétaires, bornage et arrêt distribué | ✅ |

### Agents & Outils

| Document | Description | Statut |
|----------|-------------|--------|
| [AGENTS.md](./technical/AGENTS.md) | Architecture multi-agent, AgentRegistry | ✅ |
| [TOOLS.md](./technical/TOOLS.md) | Architecture tools, @connector_tool ; calcul exact, dates, devises, journal, activité, fichiers générés (ADR-318) | ✅ |
| [AGENT_MANIFEST.md](./technical/AGENT_MANIFEST.md) | ToolManifest, catalogue, domain taxonomy | ✅ |
| [GOOGLE_CONTACTS_INTEGRATION.md](./technical/GOOGLE_CONTACTS_INTEGRATION.md) | Intégration Google Contacts | ✅ |
| [EMAIL_FORMATTER.md](./technical/EMAIL_FORMATTER.md) | E-mails : vocabulaire `EmailMessage`, niveaux de détail, condensés (ADR-287), formatage et dates ; brouillons de boîte mail (ADR-344) | ✅ |
| [CONNECTORS_PATTERNS.md](./technical/CONNECTORS_PATTERNS.md) | Patterns connecteurs OAuth/API Key ; les connecteurs sans clé appartiennent à l'instance, sans ligne par compte ([ADR-307](./architecture/ADR-307-Keyless-Connectors-Belong-To-The-Instance.md)) | ✅ |
| [CONNECTOR_PHILIPS_HUE.md](./technical/CONNECTOR_PHILIPS_HUE.md) | Philips Hue smart lighting connector (local + remote) | ✅ |
| [APPLE_ICLOUD_INTEGRATION.md](./technical/APPLE_ICLOUD_INTEGRATION.md) | Intégration Apple iCloud (Mail, Calendar, Contacts — app-specific password) | ✅ |
| [GOOGLE_API.md](./technical/GOOGLE_API.md) | APIs Google utilisées — documentation et tarification (refacturation utilisateurs) | ✅ |
| [GOOGLE_PUSH_CHANNELS.md](./technical/GOOGLE_PUSH_CHANNELS.md) | Notifications push Google et OneDrive (Calendar/Drive watch, Gmail Pub/Sub, abonnement Graph) — prérequis admin et architecture | ✅ |
| [MICROSOFT_365_INTEGRATION.md](./technical/MICROSOFT_365_INTEGRATION.md) | Intégration Microsoft 365 (Outlook, Calendar, Contacts, To Do, OneDrive) | ✅ |
| [VOICE.md](./technical/VOICE.md) | Voice/TTS catalogue-driven (Edge / OpenAI / ElevenLabs / Gemini / Fish Audio, ADR-081, ADR-345), one synthesis door billed by the engine that spoke, one allowance per vendor account, expressive cues per engine, the Fish Audio voice library, per-message attribution, progressive sentence streaming (ADR-082) | ✅ |
| [WAKE_WORD_TRAINING.md](./technical/WAKE_WORD_TRAINING.md) | Comment un mot-clé est entraîné, jugé et livré (ADR-329) : pipeline openWakeWord, voix Piper et VoxCPM2, formes séparée/soudée/avec pause, corpus négatifs, augmentation, recette d'entraînement, banc et grille d'acceptation, export, et ce que chaque mesure a appris | ✅ |
| [VOICE_MODE.md](./technical/VOICE_MODE.md) | STT (local Sherpa + the `voice_transcription` slot's remote engine — ElevenLabs Scribe, OpenAI or Fish Audio, ADR-345), Wake Word, Push-to-Talk, voice_stt_mode opt-in (v1.20.x) ; le mode Live (parole à parole, ADR-299) est une troisième porte à côté, documentée dans LIVE_MODE.md | ✅ |
| [SPEAKING_AVATAR.md](./technical/SPEAKING_AVATAR.md) | Experimental personal Simli connector, API-controlled relay with single-use tickets, verified stop and presence, paced Live output and mobile floating placement; [ADR-334](./architecture/ADR-334-Personal-Speaking-Avatar-And-One-Audible-Output.md) remains Proposed pending real provider/device acceptance | ✅ |
| [ROUTES.md](./technical/ROUTES.md) | Google Routes API, directions | ✅ |
| [WEB_FETCH.md](./technical/WEB_FETCH.md) | Extraction contenu pages web (URL → Markdown), SSRF prevention | ✅ |
| [WEB_SEARCH.md](./technical/WEB_SEARCH.md) | Recherche web : qui trouve les liens (clé de la personne, puis SearXNG de l'instance, ADR-382), la porte unique, l'exploitation et la mesure | ✅ |
| [WRITING_STYLE.md](./technical/WRITING_STYLE.md) | Style d'écriture : le profil appris des mails envoyés à la demande de la personne (réglages ou assistant, ADR-383 et son amendement du 2026-11-16), la porte d'auteur des outils qui écrivent à quelqu'un, la porte unique lue par chaque rédacteur, l'interrupteur, l'oubli et les mesures | ✅ |
| [WAITING_MESSAGES.md](./technical/WAITING_MESSAGES.md) | Message en attente : les mots écrits pendant que LIA travaille, gardés par le serveur, leur départ après une fin normale, leur retenue sinon, la bulle du chat (ADR-384), sur Telegram aussi (amendement du 2026-11-15) et la note jointe à la réponse en cours (ADR-385) | ✅ |
| [MODEL_OUTPUT_HEALTH.md](./technical/MODEL_OUTPUT_HEALTH.md) | Santé des sorties de modèle : boucles de répétition, flux figés et comptage des jetons de l'historique, mesurés en production avant tout détecteur (lot 26) | ✅ |
| [BROWSER_CONTROL.md](./technical/BROWSER_CONTROL.md) | Browser automation (Playwright) — navigation, interaction, extraction JS, progressive screenshots (SSE side-channel) — evolution F7 | ✅ |
| [MCP_INTEGRATION.md](./technical/MCP_INTEGRATION.md) | MCP (Model Context Protocol) — Serveurs d'outils externes, MCP Apps, Excalidraw; public server origin/called method and shared personal-server quota cooldown; per-tool switches, product icons, contract notices, platform-managed servers (Composio, ADR-413) | ✅ |
| [NTFY.md](./technical/NTFY.md) | Notifications par ntfy (ADR-391) : une porte de publication pour chaque chemin d'une notification, serveur de l'instance ou serveur public vérifié, contenu minimal par défaut, routes des réglages, limites mesurées | ✅ |
| [CHANNELS_INTEGRATION.md](./technical/CHANNELS_INTEGRATION.md) | Canaux de messagerie externes (Telegram) — evolution F3 ; commandes, messages en attente, fichiers et albums, position, réponse vocale (ADR-389) | ✅ |
| [EXTERNAL_ACCESS.md](./technical/EXTERNAL_ACCESS.md) | Accès externe : les appareils de la personne (Raccourci iPhone lancé par Siri, Android, ESP32, serveur d'un site) parlent à LIA en texte brut — clé personnelle à trois niveaux, statut dans les en-têtes et corps lisible seul, demande la plus récente pour un appareil sans en-têtes, vocabulaire d'échec fermé, réponses concises, niveau Complet qui dispense sans carte les actes déclarés (ADR-420) | ✅ |
| [COMPANION_QUALITY.md](./technical/COMPANION_QUALITY.md) | Le compagnon matériel ESP32-S3 (ADR-424) : ce que l’appareil a prouvé, ce qu’il n’a pas encore prouvé (reconnexion Gemini, prolongation, plafond, fragmentation de la RAM interne, gyroscope), le plan de mesures prêt (T13 : 24 h au repos, cycles de session, sessions longues, cadence du visage) et la conduite à tenir en cas d’incident | ✅ |
| [COMPANION_FIRMWARE.md](./technical/COMPANION_FIRMWARE.md) | Le firmware du compagnon ESP32-S3 : composants (portables et testés sur PC, ports ESP-IDF), tâches et cœurs, la porte de LIA (contrat, fils, file de requêtes, session reprise après un plantage), la voix (fils LiveKit et WebSocket, reprise, conversion par blocs, lecture par plages), l’écoute, le compteur, le visage et sa protection de cadence, la résilience, les preuves | ✅ |
| [ATTACHMENTS_INTEGRATION.md](./technical/ATTACHMENTS_INTEGRATION.md) | Pièces jointes (images, PDF) avec analyse vision LLM — evolution F4 ; la galerie des fichiers produits (ADR-279), retrouvée depuis la conversation et montrée en cartes (`find_generated_files_tool`, ADR-318) ; conserver un fichier au-delà de son échéance, sous deux plafonds par compte, et des cartes du chat restituées depuis la ligne du fichier (ADR-319) ; l'envoi d'un fichier généré ou d'une réponse par e-mail (ADR-321) ; un document joint dont les pages sont des images lu par OCR à son dépôt (ADR-400) | ✅ |
| [SECONDARY_CONVERSATIONS.md](./technical/SECONDARY_CONVERSATIONS.md) | Principale, annexes, contexte isolé, comptabilité, retours différés dans la discussion de départ et reprise du nettoyage (ADR-378) | ✅ |
| [IMAGE_GENERATION.md](./technical/IMAGE_GENERATION.md) | AI Image Generation — multi-provider (OpenAI GPT Image, Qwen Image 3.0, Gemini Nano Banana 2.1) : une famille déclare l'offre d'un modèle, un client par fournisseur la sert, la préférence résolue comme intention, l'image de référence tarifée (ADR-305) ; amélioration facultative du prompt par un créneau dédié, jamais une barrière (ADR-315) ; partage d'une image avec une connexion, en copie dans sa galerie et son chat (ADR-316) ; un appel facturé partagé avec les illustrations des documents (ADR-388) ; cost tracking, attachment storage | ✅ |
| [DOCUMENT_GENERATION.md](./technical/DOCUMENT_GENERATION.md) | AI Document Generation (ADR-226, ADR-274, ADR-388) — dedicated LLM slot, crafted renderers (csv/xlsx/docx/pptx/pdf/md/txt): live formulas, native charts, a palette by tone, decks that move when presented, reports with a cover, key figures and linked sources, illustrations the person allows (billed per picture); TTL attachment cards; the writer's paid measurement | ✅ |
| [TABULAR_ADMIN_IO.md](./technical/TABULAR_ADMIN_IO.md) | Import/export tabulaire des administrations (ADR-228) — socle déclaratif, classeur Excel, aperçu obligatoire, verrou optimiste par ligne | ✅ |
| [HEARTBEAT_AUTONOME.md](./technical/HEARTBEAT_AUTONOME.md) | Notifications proactives LLM-driven (Heartbeat) — evolution F5 | ✅ |
| [HEALTH_METRICS.md](./technical/HEALTH_METRICS.md) | Health Metrics — iPhone Shortcuts ingestion, per-user tokens, charts, aggregation; assistant integrations (agents + Heartbeat + journal + memory) + `HEALTH_KINDS` registry (v1.17.2) | ✅ |
| [MAIL_ANALYSIS.md](./technical/MAIL_ANALYSIS.md) | Inbox analysis — each mail of the inbox sorted once, then briefed where something is known; one claimed, encrypted row per mail; the category judged at every reading; the panel above « Tools › Mail », the list's sort chip, the assistant's tool and the settings reading the same judgement; spend under the two ceilings (ADR-399) | ✅ |
| [LIA_MAILBOX.md](./technical/LIA_MAILBOX.md) | LIA's own mailbox — a Gmail account the person connects for LIA: a sweep that records what arrived, an author proven by the provider's own block, the person's e-mail run as their own turn, one send door to the account's verified address, a fourth notification channel, LIA's own traffic set aside, what leaves at disconnection, two alerts (ADR-427) | ✅ |
| [MEDIA.md](./technical/MEDIA.md) | Media — TV, cinema and Stream; typed films/series, dated regional offers, shared admission, independent Cinema/Stream lists, cache-only home selection and durable AI gesture receipts (ADR-401) | ✅ |
| [WEATHER_ALERTS.md](./technical/WEATHER_ALERTS.md) | Weather alerts — thresholds on a person's places and official warnings, a deterministic sweep (no model), one claim per fact settled from the delivery's answer, quiet hours with critical / extreme exceptions, the settings section and the assistant's operations (ADR-397) | ✅ |
| [SMS_INGESTION.md](./technical/SMS_INGESTION.md) | Generic phone ingestion and Mes SMS — source authority, encrypted archive, assistant evidence, reception notifications and lifecycle; sending through the person's iPhone — command e-mail, proven destination, one door, the assistant's card and « Suggest a reply » (ADR-394) | ✅ |
| [SMS_QUALIFICATION.md](./technical/SMS_QUALIFICATION.md) | SMS test/qualification matrix and physical-device acceptance limits | ✅ |
| [GUIDE_IPHONE_SHORTCUTS_SMS.md](./guides/GUIDE_IPHONE_SHORTCUTS_SMS.md) | iPhone Shortcuts setup, stable retries, privacy and personal archive; the sending Shortcut (an e-mail automation) and the address it watches | ✅ |
| [SMS_INGESTION_RECOVERY.md](./runbooks/SMS_INGESTION_RECOVERY.md) | Operator recovery, stable tenant material and restore reconciliation | ✅ |
| [LANDING_PAGE.md](./technical/LANDING_PAGE.md) | Architecture Landing Page — composants React, SEO, OpenGraph | ✅ |
| [CARD_SYSTEM.md](./technical/CARD_SYSTEM.md) | Système de cartes HTML riches dans le chat (Design System v4) | ✅ |
| [HTML_CARDS.md](./technical/HTML_CARDS.md) | Deterministic Enveloppes chat cards: domain compositions, responsive themes, complete received facts, admitted maps and interaction contracts | ✅ |
| [ICON_STYLES.md](./technical/ICON_STYLES.md) | Account icon styles, shared SVG rendering, vendor artwork and attributed multicolour LIA complements | ✅ |
| [PERSONALITIES.md](./technical/PERSONALITIES.md) | Système de personnalités (seeds, traductions, sélection utilisateur) | ✅ |
| [NOTIFICATIONS_FLOW.md](./technical/NOTIFICATIONS_FLOW.md) | Flux de notifications de bout en bout (SSE, FCM, Telegram) ; le signal de synchronisation de la discussion après chaque validation et la fusion côté client (ADR-320) | ✅ |
| [NANOBOT_INTEGRATION_ROADMAP.md](./technical/NANOBOT_INTEGRATION_ROADMAP.md) | Roadmap d'intégration (document de planification — chemins prévisionnels) | 📦 |
| [LLM_CONFIG_ADMIN.md](./technical/LLM_CONFIG_ADMIN.md) | Administration dynamique des configurations LLM (69 types, 11 providers dont 7 LLM) | ✅ |
| [SKILLS_INTEGRATION.md](./technical/SKILLS_INTEGRATION.md) | Skills system (agentskills.io standard) — SKILL.md files, activation, scripts, rich outputs (frames + images), runtime conventions, hardened import pipeline + chat-driven install + dialogue skills (ADR-118), third-party skills and the skill library (ADR-327) | ✅ |
| [PLUGINS_INTEGRATION.md](./technical/PLUGINS_INTEGRATION.md) | Agent Plugins client (agent-plugins.org v1.0.0 standard, ADR-225) — portable packages bundling skills + streamable-http MCP servers, per-component import report, provenance invariant, group uninstall | ✅ |

### Cost Tracking & Billing

| Document | Description | Statut |
|----------|-------------|--------|
| [LLM_PRICING_MANAGEMENT.md](./technical/LLM_PRICING_MANAGEMENT.md) | Pricing LLM, token counting, exports; attempt-start UTC tariff/FX snapshots and paid-failure accounting | ✅ |
| [LLM_REASONING_IDENTITY.md](./technical/LLM_REASONING_IDENTITY.md) | Comment l'identité de raisonnement d'un modèle se saisit — cases à cocher sur l'échelle résolue de sa famille (formulaire) et deux colonnes du classeur (ADR-228), avec la garantie que la colonne ne peut que RESTREINDRE | ✅ |
| [GOOGLE_API_TRACKING.md](./technical/GOOGLE_API_TRACKING.md) | Google Maps Platform tracking, pricing admin, consumption exports (admin + user v1.9.1) | ✅ |
| [PROVIDER_COST_ADJUSTMENT.md](./technical/PROVIDER_COST_ADJUSTMENT.md) | Écart entre tracking interne des coûts et facturation provider réelle — investigation et recommandations | ✅ |

### LLM & Intelligence

| Document | Description | Statut |
|----------|-------------|--------|
| [LLM_PROVIDERS.md](./technical/LLM_PROVIDERS.md) | Providers LLM, modèles, configuration (Admin UI + .env fallback), compatibilité ; Ollama en client natif aux capacités lues sur le serveur (ADR-267) ; la surface de requête Claude déclarée une fois et le cache de prompt façonné pour payer (ADR-306) | ✅ |
| [LLM_PROVIDER_CONSTRAINTS.md](./technical/LLM_PROVIDER_CONSTRAINTS.md) | Contraintes de paramétrage LLM par provider et par modèle (matrice complète) | ✅ |
| [PROMPTS.md](./technical/PROMPTS.md) | Système prompts, versioning, unified planner, memory extraction prompt ; une mise en page pour tous les mécanismes de cache — le stable avant le volatil, une frontière lue une fois (ADR-309) | ✅ |
| [PLANNER.md](./technical/PLANNER.md) | Planner node, ExecutionPlan DSL, FOR_EACH (un échec dit, jamais rejoué — ADR-346 ; un FOR_EACH partiel garde ses réussites — ADR-347) | ✅ |
| [PLAN_PATTERN_LEARNER.md](./technical/PLAN_PATTERN_LEARNER.md) | Apprentissage patterns, Bayesian | ✅ |
| [PATTERN_LEARNER_TRAINING.md](./technical/PATTERN_LEARNER_TRAINING.md) | Training automatisé, Golden Patterns | ✅ |
| [RESPONSE.md](./technical/RESPONSE.md) | Response node, anti-hallucination ; un échec d'outil dit par un seul canal (ADR-303), les actes réussis d'un tour dits comme les siens (ADR-263 §23), la section des données d'outils de lecture du pipeline (ADR-347) | ✅ |
| [ROUTER.md](./technical/ROUTER.md) | Router node, binary routing | ✅ |
| [SMART_SERVICES.md](./technical/SMART_SERVICES.md) | QueryAnalyzer, SmartPlanner, SmartCatalogue | ✅ |
| [SEMANTIC_ROUTER.md](./technical/SEMANTIC_ROUTER.md) | Semantic Tool Router, max-pooling | ✅ |
| [SEMANTIC_CONTRACT_REVIEW.md](./technical/SEMANTIC_CONTRACT_REVIEW.md) | Revue des types, ontologies, contrats natifs et MCP par compte ; inventaire reproductible et limites vérifiées | ✅ |
| [SEMANTIC_SIMULATION_RESULTS.md](./technical/SEMANTIC_SIMULATION_RESULTS.md) | Scénarios métier, défauts reproduits, modèles configurés en base et limites mesurées | ✅ |
| [SEMANTIC_EVOLUTION_QUALIFICATION.md](./technical/SEMANTIC_EVOLUTION_QUALIFICATION.md) | Contrats, dépendances, caches MCP, reprise ReAct et comparaison factuelle des modèles configurés en base | ✅ |
| [TAXONOMY_QUALIFICATION.md](./technical/TAXONOMY_QUALIFICATION.md) | Couverture native, identités MCP, disponibilité réelle des domaines et routage qualifié avec le menu complet | ✅ |
| [SEMANTIC_MANUAL_ACCEPTANCE.md](./technical/SEMANTIC_MANUAL_ACCEPTANCE.md) | Recette dans l'application : données contrôlées, prompts Pipeline/ReAct, critères de résultat, tests MCP et limites de preuve | ✅ |
| [SEMANTIC_INTENT_DETECTION.md](./technical/SEMANTIC_INTENT_DETECTION.md) | Semantic Intent Detection (historique — remplacé par le QueryAnalyzer LLM) | 📦 |
| [LOCAL_EMBEDDINGS.md](./technical/LOCAL_EMBEDDINGS.md) | Embeddings Gemini gemini-embedding-001 (ADR-069, historique E5 → OpenAI → Gemini) | ✅ |
| [MULTI_DOMAIN_ARCHITECTURE.md](./technical/MULTI_DOMAIN_ARCHITECTURE.md) | Architecture multi-domaines | ✅ |
| [LANGFUSE.md](./technical/LANGFUSE.md) | Langfuse integration | ✅ |

### Mémoire & Contexte

| Document | Description | Statut |
|----------|-------------|--------|
| [LONG_TERM_MEMORY.md](./technical/LONG_TERM_MEMORY.md) | Mémoire long-terme, profil psychologique, recherche active par une seule porte (`search_memories_tool`, ADR-313); what was said, word for word, in every discussion and in what the exchange history kept of one (`search_conversations_tool`, ADR-378 amendment, ADR-417); every memory pinned at creation, the pin protecting from forgetting only, maintenance reaching every memory, and an incremental daily consolidation (ADR-405) | ✅ |
| [EXCHANGE_HISTORY.md](./technical/EXCHANGE_HISTORY.md) | The exchange history (ADR-416, ADR-417): what was said, by the person and by LIA, kept beyond a reset or a delete of its discussion; one door, the person's own count of days, the switch and the erasure; one search over the discussions and the history, and the earlier exchanges a turn recalls, dated and attributed | ✅ |
| [MEMORY_RESOLUTION.md](./technical/MEMORY_RESOLUTION.md) | Résolution références, relations — architecture 3 phases (LLM extraction + recherche ciblée + résolution) | ✅ |
| [INTERESTS.md](./technical/INTERESTS.md) | Système apprentissage centres d'intérêt | ✅ |
| [SCHEDULED_ACTIONS.md](./technical/SCHEDULED_ACTIONS.md) | Actions planifiées récurrentes ; une horloge par routine — une planification, les vérifications du système pour une routine sur condition (ADR-322) — une page web surveillée comprise, lue sans modèle (ADR-387) —, ou l'appel signé d'un autre système (ADR-386) | ✅ |
| [ROUTINE_WEBHOOKS.md](./technical/ROUTINE_WEBHOOKS.md) | Routines started by another system's signed call: the address and its secret shown once, the HMAC-SHA256 signature, the calls kept and served at the next pass, what the run reads, the limits (ADR-386) | ✅ |
| [SUB_AGENTS.md](./technical/SUB_AGENTS.md) | Sub-agents éphémères — délégation via `delegate_to_sub_agent_tool` (ADR-083, F6 legacy supprimé) | ✅ |
| [HYBRID_SEARCH.md](./technical/HYBRID_SEARCH.md) | Recherche hybride BM25 + sémantique (**historique** — supprimé en ADR-168 ; le BM25 vivant est celui des RAG Spaces) | 🗄️ |
| [JOURNALS.md](./technical/JOURNALS.md) | Personal Journals — carnets de bord introspectifs, injection sémantique ; recherche active dans le journal sur le seuil configuré (`search_journal_tool`, ADR-318) | ✅ |
| [USAGE_LIMITS.md](./technical/USAGE_LIMITS.md) | Per-user usage limits — tokens, messages, cost quotas with 5-layer enforcement | ✅ |
| [PSYCHE_ENGINE.md](./technical/PSYCHE_ENGINE.md) | Psyche Engine — complete functional & technical documentation with scenarios ; expérience par domaine apprise sur des preuves (ADR-348), traits des personnalités réparés (ADR-068) | ✅ |
| [ADR-068-Psyche-Engine.md](./architecture/ADR-068-Psyche-Engine.md) | Psyche Engine — architectural decision record | ✅ |
| [ADR-104-Psyche-De-Saturation.md](./architecture/ADR-104-Psyche-De-Saturation.md) | Psyche de-saturation — source-level fix for the confined-mood failure (prod baseline, decisions, readjustment matrix) | ✅ |
| [ADR-105-Psyche-Embodied-Expression.md](./architecture/ADR-105-Psyche-Embodied-Expression.md) | Psyche embodied expression layer (A-E) — concrete voice grammar replacing adjective directives (blind-eval validated) | ✅ |
| [ADR-106-HITL-Contract-Coherence.md](./architecture/ADR-106-HITL-Contract-Coherence.md) | HITL contract coherence — `hitl_required` = pre-exec non-draft only (invariant-locked), ReAct mutation gate unified on `tool_confirmation`, batch draft-critique wording from the ADR-085 registry | ✅ |
| [ADR-069-Gemini-Embedding-Migration.md](./architecture/ADR-069-Gemini-Embedding-Migration.md) | Gemini embedding migration (OpenAI → Google) — ADR | ✅ |
| [ADR-075-Rich-Skill-Outputs.md](./architecture/ADR-075-Rich-Skill-Outputs.md) | Rich Skill Outputs — SkillScriptOutput JSON contract, SKILL_APP registry type, sandboxed iframe widget, theme/locale sync (v1.16.8) | ✅ |
| [ADR-079-Stratified-Journal-Consciousness.md](./architecture/ADR-079-Stratified-Journal-Consciousness.md) | Stratified Journal Consciousness — L0/L1/L2/L3 levels, epistemic status, deferred self-evaluation, ambient portrait diffusion | ✅ |
| [ADR-080-Voice-STT-Remote-Pricing-Unit.md](./architecture/ADR-080-Voice-STT-Remote-Pricing-Unit.md) | Remote Voice STT (ElevenLabs Scribe) opt-in per user + `pricing_unit` extension on `llm_model_pricing` (per_1m_tokens / per_audio_minute / per_audio_hour); per-message cost attribution on `conversation_messages.stt_*`; CSV exports | ✅ |
| [ADR-081-Voice-TTS-Catalogue-Driven.md](./architecture/ADR-081-Voice-TTS-Catalogue-Driven.md) | Voice TTS migrated to the LLM catalogue: `voice_tts` LLM type (kind=tts), Edge/OpenAI/ElevenLabs seeded with prices, voice + tuning in `provider_config` JSONB, dynamic admin voice picker (`/admin/voice/voices?provider=X`), retirement of `system_settings.voice_tts_mode` and 14 `VOICE_TTS_*` env vars | ✅ |
| [ADR-082-Progressive-Sentence-Streaming.md](./architecture/ADR-082-Progressive-Sentence-Streaming.md) | Progressive sentence streaming for low-latency TTS — `ProgressiveSentenceStreamer` (in-order delivery, lock-protected drain, sentinel idempotence), persistent httpx ElevenLabs client, voice LLM in `astream`, 5× TTFA reduction in chat mode, 2× in agent mode | ✅ |
| [ADR-083-Sub-Agent-Delegation-React.md](./architecture/ADR-083-Sub-Agent-Delegation-React.md) | Sub-Agent Delegation — from ReAct loop (Phase 1, 2026-05-13) to one-shot expert LLM call (Phase 1bis, 2026-05-14). `delegate_to_sub_agent_tool` is a single LLM invocation with persona+expertise written by the principal and all data inlined in instruction; no tools, no graph. Phase 2 cleanup deleted the legacy persistent F6 plumbing | ✅ |
| [ADR-084-Indexable-vs-Semantic-Criteria.md](./architecture/ADR-084-Indexable-vs-Semantic-Criteria.md) | Universal planning principle (`INDEXABLE vs SEMANTIC CRITERIA`) + 4-layer defense (prompt section, structured `semantic_filter_terms` hint emitted by the query analyzer, universal `PlanValidator._check_semantic_leak` gated by `PLANNER_SEMANTIC_LEAK_MODE` in `off`/`observe`/`autocorrect`, `ToolManifest.text_search_mode` opt-out). Catches semantic qualifiers (medical, urgent, important) leaked into literal-search `query` params on any connector. Phase 1 shipped 2026-05-15 in `observe` mode (zero plan mutation); Phase 2 promotion to `autocorrect` gated on operational telemetry | ✅ |
| [ADR-085-Draft-Display-Registry.md](./architecture/ADR-085-Draft-Display-Registry.md) | Single declarative registry (`DRAFT_DISPLAY_REGISTRY`) for post-HITL rendering of every `DraftType`: domain emoji, item label fields, optional secondary datetime, detail fields, noun/verb keys for localized header composition. Replaces 4 disjoint legacy tables (`DRAFT_TYPE_EMOJIS`, `_DRAFT_RESULT_FIELD_CONFIG`, hardcoded label-extraction chain) with structural exhaustivity assertion at lifespan startup + CI. Adds 2 grammar i18n tables (`DRAFT_RESULT_NOUNS` with gender/plural per language, `DRAFT_RESULT_VERBS_PAST` with gender/number forms for fr/es/it) and per-language pluralization rule + word-order template — produces correct `3 rappels supprimés` / `1 tâche créée` / `3 reminders deleted` / `已删除 3 个提醒` headers | ✅ |
| [ADR-088-Journal-Restraint-And-Level-Routed-Injection.md](./architecture/ADR-088-Journal-Restraint-And-Level-Routed-Injection.md) | Journal refinement (amends ADR-079): restraint-first extraction (default `[]`, explicit-signal grounding bar, generic capability prohibition, capped L0 release valve), de-pressured consolidation (conditional L2, no synthesis quota), operational injection restricted to L1/L2 (`JOURNAL_OPERATIONAL_INJECTION_EXCLUDE_LEVELS`), and ReAct directive coherence (`JOURNAL_REACT_CONTEXT_MAX_ENTRIES`, count cap, no truncation). No schema change | ✅ |
| [ADR-090-Semantic-Layer-Governance.md](./architecture/ADR-090-Semantic-Layer-Governance.md) | Semantic type consumers = ontology `used_in_tools` ∪ manifest parameter `semantic_type` annotations (live, rename-proof, request-scoped), shared by the planner, the initiative `<SemanticBridges>` section (pre-computed connection candidates) and the ReAct prompt (`<CrossDomainDataTypes>` + PRECISION rule). 12 phantom tool names fixed (~50% of used_in_tools, v3.2 rename drift); 5 test-enforced integrity locks (tools exist, singular domain vocabulary, manifest types registered, internal refs, taxonomy bridges with conscious allowlist); NO taxonomy/registry merge. Enrichment rule: annotate manifests, not core_types | ✅ |
| [ADR-091-Response-Context-Prefetch.md](./architecture/ADR-091-Response-Context-Prefetch.md) | Response-node user-context injections (embedding, memory, user/system RAG, journal, portrait, psyche) extracted into `services/response_context.py` and prefetched from the initiative node — overlapping the ~12s initiative LLM call in BOTH modes with zero graph topology change (graph fan-out evaluated and rejected). Bounded process-local task registry keyed by run_id, consume-once pop with timeout, identical inline fallback on any miss. Also indexes the 2026-07 latency campaign: LLM instance cache, reasoning-stream negative cache, non-blocking contacts warmup, RAG query-embedding single-flight, reducer tiktoken memoization, frontend SSE token batching, externalized `.lia-response` CSS | ✅ |
| [ADR-092-Replay-Safe-HITL-Interrupts.md](./architecture/ADR-092-Replay-Safe-HITL-Interrupts.md) | Normative HITL pattern: ONE `interrupt()` per node execution, loop state through checkpointed state returns + conditional self-loop edges (LangGraph resume re-executes the whole node). Applied to draft critique (single-pass `_handle_draft_critique`, edit/replan/clarify persist then self-loop — past LLM `modify()` calls never replay, clarify finally displays its question) and FOR_EACH bulk confirmation (dedicated `for_each_confirm` node; orchestrator pre-executes providers ONCE into `for_each_hitl_ctx` guarded by plan_id+turn_id; approve resumes with no re-fetch, edit runs the item filter once with cumulative indices). Invariant: what the user last saw is exactly what executes. Proven by compiled replay harnesses | ✅ |
| [ADR-093-Security-Hardening-Proxy-XSS.md](./architecture/ADR-093-Security-Hardening-Proxy-XSS.md) | Two coupled posture hardenings. Trusted proxy chain: prod ports 8000/9091 loopback-bound (cloudflared = single public entry; compose-internal SSR/scrape traffic unaffected) + uvicorn `--proxy-headers --forwarded-allow-ips="*"` (safe ONLY due to the loopback binding) + no application code reads raw X-Forwarded-For — `request.client.host` is the single client-IP source (per-IP rate limiting effective, GeoIP/logs real). XSS boundary: `rehype-sanitize` in the chat markdown pipeline (`rehypeRaw → rehypeSanitize → rehypeMathInText → rehypeKatex`) with a schema audited against all legitimate card/rich-HTML markup (className freed on the 7 defaultSchema-constrained tags); script/iframe/form/handlers dropped, legacy `<style>` stripped; `rehypeMathInText` renders `$…$`/`$$…$$` inside the assistant's raw HTML (sanitize-exempt but reads only already-sanitized text); MCP/Skill Apps stay outside markdown (sentinel → sandboxed widget) | ✅ |
| [ADR-094-Remove-Dead-Per-Node-Windowing-Helpers.md](./architecture/ADR-094-Remove-Dead-Per-Node-Windowing-Helpers.md) | Wave-1 audit dead-code removal: the never-wired per-node message-windowing helpers (`get_router/planner/orchestrator_windowed_messages`) + their settings/constants/`.env`/tests deleted (token growth already bounded by the state-level `add_messages_with_truncate` reducer); live `get_windowed_messages` / `get_response_windowed_messages` kept. Deliberate per-node windowing deferred to the latency effort with benchmarks | ✅ |
| [ADR-095-Systemic-Guards-Wave2-Audit.md](./architecture/ADR-095-Systemic-Guards-Wave2-Audit.md) | Wave-2 audit: closes 7 systemic defect classes, each with a permanent guard. JSONB in-place mutation (silent write loss) → AST CI test; PII at INFO → level-sensitive redaction net in `pii_filter.py` (content fields redacted at INFO+, allowed at DEBUG); silent tool-import loss → raise-outside-prod + `tool_module_import_failures_total` + 3-layer registry smoke test; billing-cycle counter leak → single `reset_cycle()` by column introspection + multi-silo test; zh/zh-CN divergence → one canonical `normalize_language`; non-localized fallback → 6-language `get_simple_fallback_message`; 5 lying docstrings corrected. Most structural change = the platform-wide PII logging boundary. No schema/migration/`.env` change; 1 new Prometheus metric | ✅ |
| [ADR-096-Performance-Boundary-Hardening-Wave3-Audit.md](./architecture/ADR-096-Performance-Boundary-Hardening-Wave3-Audit.md) | Wave-3 audit: three boundaries + 4 localized perf/correctness fixes, each measured before/after and red-first tested. Event-loop blocking (Firebase send / Pillow resize / sync embeddings froze SSE) → `asyncio.to_thread` + native async embeddings, guarded by event-loop stall tests (261→11, 496→12, 251→11 ms); per-call User query + invalid locale (`en-EN`/`zh-ZH`) → per-worker TTL cache + `LANGUAGE_TO_LOCALE`; sequential domain scan → `gather` (631→63 ms); Gmail N+1 fetch → bounded `gather` (331→62 ms); broadcast re-translated per read → persisted JSONB `message_translations` + migration (0 LLM on re-read); unregistered translation LLM → `personality_translation` slot in registry + versioned prompt; 13 LAN-exposed ports → loopback-bound (cloudflared sole entry, ufw/DOCKER-USER documented); LLM greeting XSS → auto-escaped children + strict CSP. One migration + two `.env` cache keys | ✅ |
| [ADR-097-Concurrency-GDPR-Sandbox-Wave4-Audit.md](./architecture/ADR-097-Concurrency-GDPR-Sandbox-Wave4-Audit.md) | Wave-4 audit: the most insidious class — defects visible only under concurrency or in account-lifecycle scenarios, each reproduced by a concurrency/integration test before the fix. Shared `AsyncSession` under `asyncio.gather` (health overview + heartbeat aggregator, silent `failed_sources`) → sequential loop + one `get_db_context()` session per fetcher (7 lost sources → 0); GDPR purge gap → `health_samples`/`health_metric_tokens` + `last_known_location` purged on account deletion + owner-state token auth (`is_active AND NOT deleted`); per-request state on singletons (journal/runtime/metrics cross-user leak) → explicit parameter + task-local ContextVars; orphan tool messages (400) → atomic AIMessage↔ToolMessage units + `enforce_tool_message_pairing`; frozen build-time datetime + quadratic token counting → `DynamicDatetimeMiddleware` + index-diff (also fixed a dormant `ContextEditingMiddleware` crash of every agent model call); skill sandbox vs Docker socket → privilege drop (`setgroups`/`setgid`/`setuid`) + RLIMIT AS/NPROC/FSIZE/CPU. mypy `platform=linux`. No schema/migration; opt-outable sandbox `.env` keys | ✅ |
| [ADR-098-CSP-Widget-Airlock.md](./architecture/ADR-098-CSP-Widget-Airlock.md) | Fixes the three runtime regressions shipped by the wave-3 strict CSP and closes the class. Voice (PTT + wake-word): 5 code paths load JS from `blob:` (AudioWorklets + Sherpa glue loader) governed by `script-src` (not `worker-src`) → `blob:` added; interactive-map: missing `frame-src` fell back to `default-src` → explicit `frame-src 'self' https://www.google.com`; MCP App widgets (Excalidraw): `srcDoc` inherits the parent CSP with no escape while widgets load CDN runtimes → **widget airlock**: sandboxed iframe pointed at a same-origin static shell (`public/widget-frame.html`) whose response carries its own permissive CSP (dedicated `headers()` entry, negative-lookahead global rule), widget HTML delivered by `postMessage` + `document.write` (same Window → JSON-RPC bridge untouched). Isolation stays the sandbox (opaque origin), shell hardened by 5 locks + `frame-ancestors 'self'`. Both policies extracted to `src/lib/csp.ts`, every feature-bearing directive pinned by non-regression tests (22). E2E-validated (esm.sh module + importmap through the airlock, worklet, Maps embed, spoof rejected). No migration, no `.env` key | ✅ |
| [ADR-099-Remove-Dead-Nginx-Config.md](./architecture/ADR-099-Remove-Dead-Nginx-Config.md) | Deletes `infrastructure/nginx/` (Dockerfile + nginx.conf) — shipped with v1.0.0, never wired in any Compose file across the repo's entire history, and actively misleading: its permissive global CSP contradicted the real strict policy (`src/lib/csp.ts`) and cost real analysis time during the ADR-098 investigation. `infrastructure/ssl/` kept (live dev-HTTPS cert generator). Single source of truth for response headers: `next.config.ts` (web) + `core/middleware.py` (API) | ✅ |
| [ADR-100-Structured-Output-Prompt-Conflict-Guard.md](./architecture/ADR-100-Structured-Output-Prompt-Conflict-Guard.md) | Fixes a five-defect incident (diagram request hung 2 min then rendered a map). Systemic class (D5): native `get_structured_output` (forced tool call) against prompts instructing "Output JSON only" made `deepseek-v4-flash` answer in text 2/3 of the time → `None` → validator failed **open** (silently dead). Two guards: a runtime rescue net (`include_raw` + `_rescue_structured_from_text` salvages JSON from the raw message — fences, prose-embedded, Gemini list-content) protecting all native consumers; and a prompt convention (native structured output ⇒ never instruct JSON-text) — 4 prompts cleaned (validator, memory-reference, heartbeat-decision, hitl-classifier), 5 left as-is (they parse JSON manually — legitimate). Also D1 (MCP `*_task` timeout family 300/600 s + plan budget 600 s), D2 (drop plan skill_name incoherent with detection), D3 (no skill activation on a totally-failed plan), D4 (honest replanner logs + dead inline-French removed). Repro on real model 3/3 ×3. New `mcp_react_step_max_timeout_seconds`, no migration | ✅ |
| [ADR-101-Calendar-Search-Hardening.md](./architecture/ADR-101-Calendar-Search-Hardening.md) | Calendar search worked in ReAct but failed randomly in Pipeline ("mes prochains rdv médicaux", "le rdv hotel particulier"). Per-API analysis → four deterministic fixes (calendar-scoped) + one cross-cutting cap fix. (1) The tool no longer sends free-text to the weak Google Calendar `q` — only a PERSON resolved to an attendee email is kept, the rest is dropped and the Response LLM filters the concept (Tasks/ReAct list-and-filter model); removes hardcoded `GENERIC_CALENDAR_QUERY_TERMS`. (2) New analyzer boolean `has_temporal_reference` (12/12) drives a validator reset that empties a manifest-declared `search_role="range_end"` bound (`time_max`) for open/relative queries while preserving explicit dates; kill switch `planner_open_query_date_reset`. (3) Volumetry cap centralized via `apply_max_items_limit` — 5 bypasses fixed (Google Calendar, Apple ×3, Microsoft calendar) + AST guard + ceiling 10→25 (global + calendar, `.env`). (4) `truncated` flag + searched window in metadata for a transparent "period covered". Gmail/Tasks/Contacts/Drive untouched | ✅ |
| [ADR-102-Domain-Vocabulary-Single-Source.md](./architecture/ADR-102-Domain-Vocabulary-Single-Source.md) | Domain names live on two axes derived from `DOMAIN_REGISTRY` — singular name (`primary_domain`/`domains`) and plural `result_key` (`$context`, `CONTEXT_DOMAIN_*`). Four derived tables compared a token against the wrong axis → silently-never-matching conditions: `CROSS_DOMAIN_MAPPINGS` (`places`→`place`, revives the LLM bypass), `_GOAL_PATTERNS` (plural/`drive`→singular), `valid_context_domains` (`drive`→`files`), `_detect_domain_from_agent_results` (→result_keys). Permanent axis-aware parity guard (ADR-085 model); kill switch `planner_cross_domain_bypass_enabled` | ✅ |
| [ADR-103-HITL-Backend-i18n.md](./architecture/ADR-103-HITL-Backend-i18n.md) | Eliminates hardcoded French from the backend HITL layer for the five other languages. Two-category rule (per `core/i18n.py`): LLM-facing scaffolding → English (draft_modifier, classifier few-shot externalized to a versioned prompt + action descriptions); emitted/visible messages → 6 languages via `HitlMessages` (EDIT reformulations keyed by `ReformulationKind` StrEnum, REJECT enriched message, rejection fallback), language read from the checkpointed `MessagesState.user_language`. New backend i18n parity guard (all-6-languages + within-language key parity, `i18n_patterns` excluded) — found and fixed a real `zh-CN` gap | ✅ |

### Human-in-the-Loop (HITL)

| Document | Description | Statut |
|----------|-------------|--------|
| [HITL.md](./technical/HITL.md) | Architecture HITL, 6 couches, plan approval, suite de brouillons un par un (ADR-288), cartes décrites une fois et dessinées par surface (ADR-289), envoi d'un brouillon de boîte mail après une seule confirmation (ADR-344), ce que la personne dispense LIA de demander, acte par acte et cible par cible (ADR-418) | ✅ |

### Sécurité & Authentification

| Document | Description | Statut |
|----------|-------------|--------|
| [OAUTH.md](./technical/OAUTH.md) | OAuth Google/Microsoft : PKCE, grants par compte, connexion et reconnexion groupées (ADR-302) | ✅ |
| [AUTHENTICATION.md](./technical/AUTHENTICATION.md) | BFF Pattern, sessions Redis ; une identité fédérée ne donne aucun droit, « qui appelle ? » lu par un seul résolveur (amendements ADR-002, ADR-213) | ✅ |
| [SECURITY.md](./technical/SECURITY.md) | Sécurité globale, encryption, compliance | ✅ |
| [PII_LOGGING_SECURITY.md](./technical/PII_LOGGING_SECURITY.md) | PII filtering, GDPR | ✅ |
| [RATE_LIMITING.md](./technical/RATE_LIMITING.md) | Rate limiting Redis distribué | ✅ |
| [OAUTH_HEALTH_CHECK.md](./technical/OAUTH_HEALTH_CHECK.md) | Surveillance connecteurs OAuth | ✅ |
| [VAULT.md](./technical/VAULT.md) | The person's vault (ADR-419): site logins sealed with AES-GCM bound to the account, the login and the field, a password never read back; the server signs in on the exact kept site after a card or under a permission, and types an authenticator's code only where the page declares one | ✅ |

### Observabilité & Monitoring

| Document | Description | Statut |
|----------|-------------|--------|
| [OBSERVABILITY_AGENTS.md](./technical/OBSERVABILITY_AGENTS.md) | Stack Prometheus/Grafana/Loki/Tempo | ✅ |
| [METRICS_REFERENCE.md](./technical/METRICS_REFERENCE.md) | 500+ métriques documentées | ✅ |
| [GRAFANA_DASHBOARDS.md](./technical/GRAFANA_DASHBOARDS.md) | 35 dashboards Grafana | ✅ |
| [GUIDE_OBSERVABILITY.md](./guides/GUIDE_OBSERVABILITY.md) | Guide observabilité quickstart | ✅ |
| [GRAFANA_LANGFUSE_DASHBOARD.md](./technical/GRAFANA_LANGFUSE_DASHBOARD.md) | Intégration Grafana + Langfuse | ✅ |
| [ALERTING.md](./technical/ALERTING.md) | Chaîne d'alerte (ADR-119) : Alertmanager e-mail, validation, troubleshooting | ✅ |
| [PROMETHEUS_THRESHOLDS.md](./technical/PROMETHEUS_THRESHOLDS.md) | Seuils alertes par environnement | ✅ |

### Accessibilité

| Document | Description | Statut |
|----------|-------------|--------|
| [CONTRAST_TOKENS.md](./a11y/CONTRAST_TOKENS.md) | Architecture contraste WCAG AA des tokens (5 thèmes × 3 modes : clair, sombre, noir absolu) + garde unitaire et scans axe bloquants (AC-002) | ✅ |
| [AT_CAMPAIGN.md](./a11y/AT_CAMPAIGN.md) | Protocole de campagne manuelle NVDA/Firefox + VoiceOver/Safari, versionné avec rapports | ✅ |

### CI/CD & Déploiement

| Document | Description | Statut |
|----------|-------------|--------|
| [CI_CD.md](./technical/CI_CD.md) | Pipeline CI thin (ADR-151), hook pre-commit, workflows, Dependabot | ✅ |
| [DEPLOYMENT_INSTRUCTIONS.md](./technical/DEPLOYMENT_INSTRUCTIONS.md) | Instructions déploiement production | ✅ |

---

## Guides Pratiques

### Développement

| Guide | Description | Statut |
|-------|-------------|--------|
| [GUIDE_DEVELOPPEMENT.md](./guides/GUIDE_DEVELOPPEMENT.md) | Workflow dev, git, pre-commit, CI/CD | ✅ |
| [GUIDE_API.md](./guides/GUIDE_API.md) | Guide utilisation API REST | ✅ |
| [GUIDE_AGENT_CREATION.md](./guides/GUIDE_AGENT_CREATION.md) | Créer un nouvel agent de A à Z | ✅ |
| [GUIDE_TOOL_CREATION.md](./guides/GUIDE_TOOL_CREATION.md) | Créer un nouveau tool | ✅ |
| [GUIDE_PROMPTS.md](./guides/GUIDE_PROMPTS.md) | Optimiser les prompts, versioning | ✅ |
| [GUIDE_TESTING.md](./guides/GUIDE_TESTING.md) | Tests unitaires, integration, E2E, frontend (Vitest) | ✅ |
| [GUIDE_DESIGN_SYSTEM.md](./guides/GUIDE_DESIGN_SYSTEM.md) | Design System v4 — HTML card components | ✅ |
| [GUIDE_DEBUGGING.md](./guides/GUIDE_DEBUGGING.md) | Debug LangGraph, logs, breakpoints | ✅ |
| [GUIDE_CONNECTOR_IMPLEMENTATION.md](./guides/GUIDE_CONNECTOR_IMPLEMENTATION.md) | Implémenter un nouveau connecteur | ✅ |
| [GUIDE_CONFIG_ARCHITECTURE.md](./guides/GUIDE_CONFIG_ARCHITECTURE.md) | Architecture configuration modulaire | ✅ |
| [GUIDE_MIGRATION.md](./guides/GUIDE_MIGRATION.md) | Guide migrations Alembic | ✅ |
| [GUIDE_PERFORMANCE_TUNING.md](./guides/GUIDE_PERFORMANCE_TUNING.md) | Optimisation performance LLM | ✅ |
| [GUIDE_MCP_INTEGRATION.md](./guides/GUIDE_MCP_INTEGRATION.md) | Guide pratique MCP (admin + per-user + MCP Apps + Excalidraw) | ✅ |
| [GUIDE_TELEGRAM_INTEGRATION.md](./guides/GUIDE_TELEGRAM_INTEGRATION.md) | Guide pratique Telegram (bot, webhook posé par le leader seul — ADR-304, OTP, HITL, `/stop` et `/help`, rendu, messages en attente, position, fichiers, réponse vocale — ADR-389) | ✅ |
| [GUIDE_HEARTBEAT_PROACTIVE_NOTIFICATIONS.md](./guides/GUIDE_HEARTBEAT_PROACTIVE_NOTIFICATIONS.md) | Guide pratique Heartbeat (ProactiveTask, ContextAggregator) ; canaux par événement — push, toast, bandeau — par une seule porte, et le bandeau des notifications non lues ([ADR-406](./architecture/ADR-406-Each-Event-Has-Its-Channels-And-A-Banner-Keeps-The-Unread.md)) | ✅ |
| [GUIDE_IPHONE_SHORTCUTS_HEALTH.md](./guides/GUIDE_IPHONE_SHORTCUTS_HEALTH.md) | Guide pas-à-pas — configurer l'automatisation iPhone pour pousser FC + pas vers LIA | ✅ |
| [GUIDE_SCHEDULED_ACTIONS.md](./guides/GUIDE_SCHEDULED_ACTIONS.md) | Guide pratique Actions Planifiees (recurrentes, timezone, retry) | ✅ |
| [GUIDE_RAG_SPACES.md](./guides/GUIDE_RAG_SPACES.md) | Guide RAG Spaces (espaces de connaissances, upload, hybrid search) | ✅ |
| [GUIDE_DEVOPS_CLAUDE_CLI.md](./guides/GUIDE_DEVOPS_CLAUDE_CLI.md) | Guide Opérations : le CLI Claude sur l'hôte (installation du kit, identifiant, auto-test, politique des commandes, écran d'administration, dépannage — ADR-408) | ✅ |
| [docs/knowledge/](./knowledge/) | System Knowledge: FAQ Markdown files for system RAG indexation, one per subject of the in-app FAQ | ✅ |

### Operations

| Guide | Description | Statut |
|-------|-------------|--------|
| [GUIDE_SELF_HOSTING.md](./guides/GUIDE_SELF_HOSTING.md) | Auto-hébergement guidé (`./install.sh`) : expliquer, configurer, déployer (ADR-215) | ✅ |
| [GUIDE_DEPLOYMENT.md](./guides/GUIDE_DEPLOYMENT.md) | Déploiement production | ✅ |
| [GUIDE_BACKGROUND_JOBS_APSCHEDULER.md](./guides/GUIDE_BACKGROUND_JOBS_APSCHEDULER.md) | Background jobs APScheduler | ✅ |
| [GUIDE_FCM_PUSH_NOTIFICATIONS.md](./guides/GUIDE_FCM_PUSH_NOTIFICATIONS.md) | Push notifications Firebase | ✅ |
| [GUIDE_MOBILE_ANDROID.md](./guides/GUIDE_MOBILE_ANDROID.md) | App Android (coque WebView) : créer, configurer, publier, exploiter — mesures, pièges, et le push depuis VOTRE projet Firebase | 🚧 |
| [GUIDE_MOBILE_PUBLICATION.md](./guides/GUIDE_MOBILE_PUBLICATION.md) | Publier sur Google Play et l'App Store, pas à pas et sans prérequis : comptes, signature, clé APNs, formulaires, risque 4.2, mises à jour | 🚧 |
| [GUIDE_MOBILE_IOS.md](./guides/GUIDE_MOBILE_IOS.md) | App iOS (WKWebView) : créer, configurer, publier, exploiter — mesures, pièges, et le relais de réveil sans lequel iOS n'a pas de notifications | 🚧 |
| [GUIDE_COMPANION_DEVICE.md](./guides/GUIDE_COMPANION_DEVICE.md) | Le compagnon ESP32-S3 (yeux et voix Live direct, ADR-424) : la carte, les prérequis Windows, le réglage de LIA (interrupteurs, clé Audio Direct, choix Live), la configuration de l’appareil, compilation et flash, la notice d’utilisation (boutons, gestes, messages, carte d’état), le dépannage et la restauration du firmware d’usine | ✅ |

### Langfuse

| Guide | Description | Statut |
|-------|-------------|--------|
| [README.md](./langfuse/README.md) | Point d'entrée Langfuse : architecture, quick start, configuration, dashboards, dépannage | ✅ |
| [GUIDE_BEST_PRACTICES.md](./langfuse/GUIDE_BEST_PRACTICES.md) | Best practices Langfuse | ✅ |
| [GUIDE_PROMPT_VERSIONING.md](./langfuse/GUIDE_PROMPT_VERSIONING.md) | Versioning prompts Langfuse | ✅ |

---

## Architecture Decision Records (ADR)

### Index Principal

| ADR | Description | Statut |
|-----|-------------|--------|
| [ADR_INDEX.md](./architecture/ADR_INDEX.md) | Index complet des ADRs — la liste qui fait foi | ✅ |

### ADRs Récents (2026)

> **Cette table n'est pas exhaustive** : elle saute de ADR-166 à ADR-126 — les
> ADR-127 à ADR-150 n'y ont jamais été reportées. La liste complète et à jour
> est [ADR_INDEX.md](./architecture/ADR_INDEX.md), qui fait foi.

| ADR | Titre | Date |
|-----|-------|------|
| [ADR-401](./architecture/ADR-401-Media-Reads-Declared-Sources-And-Tells-A-Kept-Film-Once-A-TV-Day.md) | **Média — le programme TV et le cinéma d’un pays lus à des sources déclarées, un film gardé dit une fois par journée télé** : une source XMLTV déclarée par pays, qualifiée sur des repères à heure fixe, stockée par génération ; des journées télé à l’heure du guide ; une porte par lecture pour la page, les outils et les cartes ; le cinéma par le connecteur TMDB de l’instance ; deux interrupteurs ; l’IA écrit des raisons, jamais les choix ; un film gardé dit au plus une fois par journée télé, réclamé avant l’envoi ; amendement Stream du 01/12 : identité film/série, offres datées, admission partagée et reçus IA durables | 2026-11 |
| [ADR-400](./architecture/ADR-400-One-Door-Reads-A-Document-By-OCR-Where-Its-Words-Are-Pictures.md) | **Une seule porte lit un document — en entier, par fenêtres annoncées, et par OCR là où ses mots sont des images** : un document se lit par fenêtres taillées au créneau qui le lit, chaque coupe dite ; un PDF est jugé page à page, une image ou un Word de scans est lu par le créneau `document_ocr`, une page par appel ; un espace refuse en entier un document au-delà de sa borne, une lecture attendue lit les premières pages et nomme les autres ; les euros vont au compte, chaque lecture hors tour est classée au registre ; espaces, pièces jointes du chat et des e-mails, fichiers du Drive passent par la même porte | 2026-11 |
| [ADR-399](./architecture/ADR-399-The-Inbox-Analysis-Judges-Each-Mail-Once.md) | **L'analyse de la boîte de réception juge chaque mail une fois, et tout ce qui montre un mail lit ce jugement** : un tri par mail (avec les messages précédents de sa conversation) puis, quand il vaut d'être lu et que quelque chose est connu autour, un bref ; une ligne par mail de la boîte lue, revendiquée, ses mots chiffrés ; la catégorie recalculée à chaque lecture, la correction de la personne et ses règles par expéditeur l'emportent ; le panneau des Outils, la puce de tri, l'assistant et les réglages lisent le même jugement ; la dépense est celle de la personne sous les deux plafonds existants | 2026-11 |
| [ADR-398](./architecture/ADR-398-Writing-Proposals-Need-Revision-Authority.md) | **Les propositions de la Rédaction exigent une autorité de révision** : une proposition de LIA se lit en modifications suivies (Initial, Révision, Final) et ne s’écrit qu’à l’acceptation, sur la révision qu’elle a lue ; un passage protégé ou un paragraphe Word que seul Word sait reconstruire n’est jamais réécrit ; chaque version est gardée avec ses différences | 2026-11 |
| [ADR-397](./architecture/ADR-397-Weather-Alerts-Are-Deterministic-Claimed-And-Bounded.md) | **Les alertes météo sont déterministes, revendiquées une fois et bornées par ce que la personne a fixé** : des seuils sur la météo de ses lieux (position, domicile) et les vigilances officielles, évalués par un balayage sans modèle ; chaque fait a une clé (règle : jour local atteint ; vigilance : éditeur, type, niveau, jour de début) revendiquée avant l'envoi et réglée sur la réponse de la livraison ; heures de notification comme le heartbeat, une règle critique ou une vigilance extrême passant outre ; l'interrupteur coupe les actes, jamais le registre ; l'assistant gère les mêmes règles par brouillon exact | 2026-11 |
| [ADR-396](./architecture/ADR-396-Private-Practice-The-Theatre-And-The-Language-Quarter.md) | **S’exercer sans conversation — le Théâtre et le Quartier des langues** : une séance n’est pas une discussion (ni mémoire ni journal, les autres surfaces ne lisent que le nombre, la durée et le titre de la semaine) ; une séance ouverte par fonctionnalité et par langue pratiquée ; préparer, réviser le carnet (FSRS) et répondre aux exercices sont gratuits ; la voix passe par la clé Live de la personne, sur un agent de répétition vide | 2026-11 |
| [ADR-395](./architecture/ADR-395-Storage-Roots-Declared-And-Mounted.md) | **Les répertoires de stockage sont déclarés, montés, ou le démarrage refuse** : chaque répertoire qu’un réglage désigne est déclaré durable, éphémère ou livré ; un garde-fou exige un montage pour chaque répertoire durable dans les compose de dev, de production et du démonstrateur ; dans un conteneur, l’API refuse de démarrer si l’un d’eux est sur son propre système de fichiers ; la suppression d’un compte purge chaque répertoire par compte du registre ; le déploiement qui ajoute un volume y transporte ce que l’ancien conteneur gardait. Mesuré le 2026-11-19 : 2 635 originaux de documents d’espaces perdus à chaque déploiement | 2026-11 |
| [ADR-394](./architecture/ADR-394-An-SMS-Leaves-Through-The-Person-s-Own-iPhone.md) | **Un SMS part de l’iPhone de la personne** : LIA n’envoie aucun SMS — elle écrit un e-mail de commande depuis la boîte de la personne (objet = son code, première ligne = le numéro, puis le texte) et l’automatisation Raccourcis l’envoie depuis son numéro ; activation dans Réglages › SMS, adresse surveillée prouvée par un code, une seule porte (« remis à ton iPhone », jamais « envoyé »), e-mails de commande écartés de toute lecture, assistant sur carte confirmée, « Suggérer une réponse » par le même rédacteur ; capacité `sms_sending` | 2026-11 |
| [ADR-393](./architecture/ADR-393-Fish-Audio-Is-A-Second-Voice-Vendor-Behind-Two-Seams.md) | **Fish Audio, second vendeur vocal derrière deux coutures** : quatrième fournisseur Live (l’agent de la personne, facturé par le vendeur) et second vendeur de téléphonie derrière une couture ; un agent tourne sur sa dernière version publiée, LIA n’y publie jamais les réglages en attente de la personne ; aucun appel réel encore passé | 2026-11 |
| [ADR-392](./architecture/ADR-392-Focus-Keeps-Time-Private-And-Execution-Owned.md) | **La concentration garde le temps privé et l’exécution possédée** : préparation, minuteur personnel, bilan privé, aide de l’IA sur demande explicite et présence partagée facultative | 2026-11 |
| [ADR-391](./architecture/ADR-391-Ntfy-Brings-The-Notifications-To-Any-Device.md) | **ntfy apporte les notifications sur tout appareil** : une seule porte publie vers ntfy depuis chaque chemin d'une notification (push, discussion proactive, boîte d'envoi des SMS, diffusion) ; contenu minimal par défaut, texte complet au choix ; serveur de l'instance ou serveur public vérifié avant chaque envoi ; sujet tiré et chiffré ; capacité `ntfy` | 2026-11 |
| [ADR-390](./architecture/ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md) | **Le mode automatique choisit le moteur à chaque demande** : un troisième choix « auto » ; le routeur fixe une fois le moteur du tour (pipeline ou boucle ReAct) à partir de son analyse et d'un jugement JEV de la forme de la demande, la boucle au moindre doute ; menu d'en-tête à trois choix, tickets, routines et Telegram ; un petit badge sous la réponse nomme le moteur | 2026-11 |
| [ADR-389](./architecture/ADR-389-Telegram-Reads-And-Answers-Like-The-Chat.md) | **Telegram lit et répond comme le chat** : une seule porte de rendu, tour annulable (`/stop`), position et message cité transmis au tour, fichiers dans les deux sens par les portes du chat, albums regroupés, réponse vocale aux notes vocales ; chaque besoin est un port de la passerelle injectée | 2026-11 |
| [ADR-388](./architecture/ADR-388-Documents-Use-What-Their-Formats-Can-Do.md) | **Les documents exploitent ce que leurs formats savent faire** : formules recalculées, graphiques natifs, chiffres clés, palette par ton, illustrations sur accord ; le rédacteur dit ce qu'une chose EST, le moteur de rendu la dessine | 2026-11 |
| [ADR-387](./architecture/ADR-387-A-Watched-Page-Is-Read-Without-A-Model.md) | **Une page surveillée est lue sans modèle** : sixième condition `page_change`, lecture bornée par la porte publique, registre instantané par ligne ; une ligne qui revient est de nouveau une nouvelle | 2026-11 |
| [ADR-386](./architecture/ADR-386-A-Signed-Call-Starts-A-Routine.md) | **Un appel signé démarre une routine** : troisième horloge, adresse et secret tenus par le serveur, signature HMAC-SHA256, appel écrit avant d'être acquitté et lu comme contenu externe | 2026-11 |
| [ADR-385](./architecture/ADR-385-A-Note-Joins-The-Answer-Being-Written.md) | **Une note rejoint la réponse en cours d'écriture** : au choix de la personne, en mode ReAct seulement, lue au prochain appel du modèle et jamais écrite dans `messages` | 2026-11 |
| [ADR-384](./architecture/ADR-384-A-Message-Written-While-LIA-Works-Waits-Its-Turn.md) | **Un message écrit pendant que LIA travaille attend son tour** : gardé par le serveur, un par discussion, parti seul après une fin normale, retenu sinon, jamais lu comme la réponse à une question | 2026-11 |
| [ADR-383](./architecture/ADR-383-A-Draft-Speaks-In-The-Persons-Voice.md) | **Un brouillon parle avec la voix de la personne** : profil de style appris des mails envoyés, jamais de leurs faits, chiffré au repos, une seule porte lue par chaque rédacteur | 2026-11 |
| [ADR-382](./architecture/ADR-382-The-Instance-Searches-The-Web-For-Who-Has-No-Key.md) | **L'instance cherche sur le web pour qui n'a pas de clé** : SearXNG, connecteur sans clé tenu par l'opérateur ; la clé Brave de la personne prime, et un échec se dit | 2026-11 |
| [ADR-381](./architecture/ADR-381-A-Model-Reads-When-Each-Message-Was-Written.md) | **Un modèle lit quand chaque message a été écrit** : l'instant porté par le message de la personne, rendu par une seule porte dans son fuseau, lu par chaque lecteur de la conversation | 2026-11 |
| [ADR-380](./architecture/ADR-380-A-Persons-Time-Travels-With-Its-Zone.md) | **L'heure d'une personne voyage avec son fuseau** : `WallTime`, bornes typées des clients d'agenda, preuve par aller-retour dans un fuseau hors UTC | 2026-11 |
| [ADR-379](./architecture/ADR-379-A-Listed-Mail-Says-Whether-It-Was-Answered.md) | **Un mail listé dit s'il a reçu une réponse** : une lecture par page, sans modèle, une seule porte ; l'absence d'état se lit « non connu », jamais « sans réponse » | 2026-11 |
| [ADR-378](./architecture/ADR-378-Permanent-Main-And-Isolated-Discussion-Runtimes.md) | **Une Principale permanente et des annexes isolées** : une cible immuable par acte, une exécution par compte tenue en base, réinitialisation et suppression par transition SQL avec reçu | 2026-11 |
| [ADR-377](./architecture/ADR-377-The-Account-Chooses-How-The-Interface-Is-Drawn.md) | **Le compte choisit comment l'interface est dessinée** : une seule porte pour les icônes, trois styles (Lucide, Fluent Color, Streamline Flex) au sens préservé, et le noir absolu aux heures choisies | 2026-11 |
| [ADR-376](./architecture/ADR-376-A-Card-Opens-Its-Record-In-The-Tools-On-A-Signed-Proof-Of-Its-Source.md) | **Une carte ouvre sa fiche dans les Outils** : destination signée, liée au compte et à la source, revérifiée au clic ; une contrainte, jamais une permission | 2026-11 |
| [ADR-375](./architecture/ADR-375-Learned-Usage-Becomes-Proposals.md) | **Ce que LIA apprend de l'usage devient des propositions** : un besoin se reconnaît aux jours où il revient, l'heure ne fait que décrire ; six sortes de propositions acceptées, reportées ou refusées d'un clic | 2026-11 |
| [ADR-374](./architecture/ADR-374-JEV-Retirements-Declared-Thresholds-And-Durable-Statistics.md) | **JEV garde ce que quelqu'un lit** : aperçus et porte d'initiative retirés, seuils déclarés et réglables, jugements comptés dans la durée | 2026-11 |
| [ADR-373](./architecture/ADR-373-The-Personality-Governs-The-Voice.md) | **La personnalité gouverne la voix** : Live, Live direct, l'appel avec la personne et le commentaire vocal parlent dans la personnalité choisie, faits intacts ; un tiers entend la courtoisie | 2026-11 |
| [ADR-372](./architecture/ADR-372-What-LIA-Does-From-The-Tools-A-Click-A-Call-A-Proposal.md) | **Ce que LIA fait depuis les Outils** : un clic, un appel, une proposition que la personne termine à la main ; rien d'écrit chez le fournisseur, lecture et dépense tracées | 2026-11 |
| [ADR-371](./architecture/ADR-371-Domain-Agent-Slots-Leave-With-Their-Nodes.md) | **Les postes des agents de domaine partent avec leurs nœuds** : seize postes qu'aucun tour n'appelait ; `emails_agent` reste | 2026-11 |
| [ADR-365](./architecture/ADR-365-Private-Native-LIA-In-An-Authoritative-Isometric-World.md) | **Monde isométrique et LIA privé** : autorité serveur, rendu navigateur, panneaux natifs, contextes personnels isolés et traduction consentie comptabilisée | 2026-10 |
| [ADR-364](./architecture/ADR-364-Turnstile-Bot-Check-On-The-Password-Doors.md) | **Vérification anti-robot Turnstile aux portes du mot de passe** : l'inscription, la connexion et la demande de réinitialisation portent un jeton vérifié après le limiteur par IP, valable pour cette porte de cette instance ; sans réponse exploitable de Cloudflare, seule la connexion passe ; désactivée tant que l'opérateur n'apporte pas son widget | 2026-10 |
| [ADR-363](./architecture/ADR-363-Password-Reset-Bounded-Per-Account-And-Bound-To-It.md) | **Réinitialisation bornée par compte et liée à lui** : une seule décision à la demande et à l'usage (rien pour un administrateur, un avis pour un compte Google sans mot de passe), un budget d'e-mails par compte quelle que soit l'adresse IP, un lien lié à l'empreinte du mot de passe, deux alertes ; la commande `set_password` pour l'administrateur | 2026-10 |
| [ADR-362](./architecture/ADR-362-Claude-Cross-Turn-Cache-History-Read-Point-Hour-Lifetime-And-Prior-Thinking.md) | **Cache de prompt de Claude d'un tour à l'autre** : un point de relecture à la fin de l'historique, l'heure pour les deux points relus au tour suivant quand une personne attend en échanges fréquents (écriture facturée 2× et enregistrée par appel), la réflexion antérieure rendue au modèle qui l'a écrite quand il la garde sans la lier | 2026-10 |
| [ADR-361](./architecture/ADR-361-Egress-Probe-Names-The-Failing-Step-And-Confirms-A-Cut.md) | **Sonde de sortie : l'étape nommée, la coupure confirmée** : résolution DNS puis connexion nommées à part, perte confirmée sur des essais espacés, réussite reprise ou lente signalée dégradée sans notification | 2026-10 |
| [ADR-360](./architecture/ADR-360-Bounded-Discussion-Research-And-Accounted-Abstention.md) | **Recherche et abstention comptabilisées** : enveloppe finie, réservation discrétionnaire et usages conservés sur toutes les sorties ; implémentée sur les contrats natifs de l'application | 2026-10 |
| [ADR-359](./architecture/ADR-359-Longitudinal-Discussion-Context-And-User-Control.md) | **Contexte longitudinal contrôlable** : épisodes soutenus, portrait autonome, purge, exclusions persistantes et directives ; base dérivée visible, reconstruite par époque | 2026-10 |
| [ADR-358](./architecture/ADR-358-Independent-Proactive-Discussions-And-Native-Delivery.md) | **Discussions proactives indépendantes** : politique dédiée, publication atomique et diffusion native ; implémentée, notifications existantes préservées | 2026-10 |
| [ADR-357](./architecture/ADR-357-Phone-Ingestion-And-Personal-SMS-Archive.md) | **Les SMS du téléphone dans une archive personnelle** : jeton d'ingestion en écriture seule, reçus rejouables, archive chiffrée, consentement Assistant distinct, codes d'accès écartés avant stockage, notification sans contenu | 2026-10 |
| [ADR-356](./architecture/ADR-356-Responsive-Position-Details-And-Shared-Place-Numbers.md) | **Position reste lisible sur chaque écran** : activation explicite sans canevas vide, popup desktop et dialogue mobile à un seul défilement, même numéro visible dans la liste et sur le repère | 2026-10 |
| [ADR-355](./architecture/ADR-355-Acquired-Place-Details-And-Accounted-Selected-Routes.md) | **Les détails acquis et un trajet comptabilisé pour le lieu choisi** : origine navigateur, dernière position datée ou domicile ; marche jusqu'à 2 km inclus, correction voiture bornée si le trajet réel dépasse la limite, chaque appel payé conservé au registre | 2026-10 |
| [ADR-354](./architecture/ADR-354-Canonical-Client-IP-In-Every-HTTP-429.md) | **Chaque refus HTTP 429 reste attribuable** : IP canonique, méthode et chemin sans query string au niveau WARNING, indépendamment des exclusions des accès ordinaires ; la confiance dépend de l'enveloppe proxy, l'adresse reste hors des labels | 2026-10 |
| [ADR-353](./architecture/ADR-353-API-HTTP-Scan-Bans-In-Shared-Redis.md) | **Les scans API sont bloqués temporairement entre tous les workers** : chemins inconnus distincts et identifiants rejetés, bannissement Redis atomique à durée fixe, erreurs normales de session et de ressource préservées, panne du cache visible et sans blocage global | 2026-10 |
| ADR-348 | **L'expérience de LIA s'apprend sur des preuves, jamais sur sa propre note** : sept domaines gardent deux axes jamais fusionnés — le résultat vérifié et l'utilité exprimée par 👍/👎 — sous un minimum d'observations ; un seul ajustement borné (vérifier, clarifier, nommer une limite) lu par le planificateur, ReAct et la synthèse, sans modèle, outil, budget ni confirmation de plus ; pilote, aucun gain revendiqué | 2026-10 |
| ADR-347 | **Ce qu'un outil de lecture trouve atteint la réponse du pipeline, et un échec déclaré n'est jamais un succès** : projection du bloc de données (ADR-286) sous le budget du créneau de réponse, filet aux points de passage des connecteurs, FOR_EACH partiel qui garde ses réussites | 2026-10 |
| ADR-346 | **Le replanificateur consultatif est retiré : un échec du pipeline se dit, il ne se rejoue pas** — remplace ADR-128 ; `pipeline_step_failures_total{error_code}` compte chaque étape en échec | 2026-10 |
| ADR-345 | **Fish Audio servi en entier** : une porte de synthèse facturée par le moteur qui a parlé, une allocation par compte fournisseur, des indications expressives dans le dialecte de chaque moteur, une bibliothèque de voix sous attestation, les voix de LIA choisies par personne | 2026-10 |
| ADR-344 | **Un brouillon de boîte mail appartient à la personne** : gardé, modifié, mis à la corbeille sans confirmation ; envoyé après une seule, sur la carte du brouillon tel que la boîte le garde | 2026-10 |
| ADR-219 | **Une position mémorisée ne vaut que si tout le monde la lit — et si son âge voyage avec elle** : la dernière position navigateur (ADR-073, opt-in chiffré) était cloisonnée aux jobs proactifs — en déplacement, chat et actions planifiées répondaient depuis le domicile. Cascade généralisée dans `resolve_location` (navigateur > last_known fraîche > domicile ; « où suis-je » reçoit la position datée AVEC son âge, jamais le domicile), cycle de vie PWA (`visibilitychange` → refresh silencieux si permission accordée, bannière de réactivation proactive sinon — la feuille native exige un geste), push global hors page réglages, réglage déplacé sur le connecteur Google Places | 2026-08 |
| ADR-166 | **Demander est une tâche, pas un goût** : la règle n°1 du prompt d'intérêts déclarait qu'une demande d'information *est* un centre d'intérêt — **7 des 10 intérêts de juillet bloqués par l'utilisateur**. Une création exige désormais un **fondement nommé** parmi quatre et la citation des mots qui le portent ; la déduplication voit **tous les statuts** (un intérêt bloqué était recréé 25 min plus tard à 0,9821 de similarité) ; un **plafond de suppressions** écarte les lots qui en proposent dix-neuf | 2026-07 |
| ADR-165 | Modifier une skill, c'est la **régénérer entièrement** : le moteur d'écriture existait déjà (upsert d'ADR-118) mais le manifeste était illisible, un remplacement perdait la vignette que le chat ne peut pas transporter, et le prompt ordonnait de renommer. Confirmation **en deux temps dans l'outil** — le HITL est inopérant dans le sous-agent isolé où tourne le générateur ; remplacée le 2026-09-30 par la carte de proposition qu'installe le clic de la personne (ADR-327) | 2026-07 |
| ADR-164 | Quels tours alimentent mémoire, intérêts et journaux : rien ne mesurait ces décisions, et quatre défauts ont vécu dans l'angle mort — les canaux n'alimentaient **jamais** les journaux, un flux HITL n'extrayait **rien**, un message fabriqué devenait la cible, et un contact nommé Fine ou Bien perdait ses souvenirs | 2026-07 |
| ADR-163 | Un seul worker calcule les embeddings d'outils — sur un volume neuf les quatre workers ont embarqué les mêmes 713 textes en même temps, le fournisseur a répondu un 429 de capacité et **deux workers sont morts** au démarrage : revendication exclusive par `O_CREAT \| O_EXCL`, péremption découplée du délai d'attente, délai dérivé du budget de santé du conteneur | 2026-07 |
| ADR-162 | Un seul écrivain pour l'indexation de la connaissance système, et un cache qui survit au déploiement — quatre workers réembarquaient 3 928 contenus par démarrage (108 `cache_miss` pour **zéro** `cache_hit` sur 27 boots), le 429 tombait à +18 s sur 11 boots sur 11, et l'entrelacement laissait **807 chunks pour 269 contenus distincts** : `FOR UPDATE SKIP LOCKED`, embeddings avant destruction, corpus compté et non seulement haché | 2026-07 |
| ADR-161 | Chien de garde sur un flux SSE muet — un onglet mobile gelé laissait `reader.read()` sans réponse ni rejet, `isTyping` restait vrai, et le garde du gestionnaire de visibilité verrouillait la reprise ADR-117 : budget de silence (6 battements), erreur typée et rattachement automatique | 2026-07 |
| ADR-160 | Hygiène de la détection de skill et cumul avec le plan natif — six demandes d'image sans image : `skill_name` valant la *chaîne* `"null"` dans 84 à 100 % des analyses, noms de skills inexistants acceptés, plan vide jetant `generate_image` élu à 1.0, et `quality=high` (138,3 s mesuré) impossible sous un plafond générique de 120 s | 2026-07 |
| ADR-159 | Atteignabilité des quatre thèmes du journal — deux des quatre thèmes (`self_reflection`, `ideas_analyses`) n'avaient **aucune** entrée en base, en dev comme en production : classement par sujet, ancrage à trois voies et harnais de mesure versionné | 2026-07 |
| ADR-158 | Cliquet sur la troncature des traductions — la parité de clés ne mesure pas le contenu derrière la clé : une locale qui remplace une réponse de 500 caractères par un résumé de 150 passait indéfiniment. Comparaison inter-locales à script latin, liste d'exemptions écrite | 2026-07 |
| ADR-157 | `brace-expansion` corrigé par un patch d'interopérabilité — alerte Dependabot #192 (high, DoS par expansion non bornée) sans version corrigée compatible avec la chaîne de linters ; patch pnpm plutôt qu'exemption d'audit | 2026-07 |
| ADR-156 | Suppression de neuf modules frontend orphelins — 1 561 lignes de code et 592 de tests à zéro consommateur, dont deux composants déjà cassés (clés i18n absentes des six locales) ; couverture maintenue sans abaisser un seul seuil | 2026-07 |
| ADR-151 | Thin CI Workflow — `ci.yml` contenait 144 lignes de commandes (97 de gates inline) et **zéro** appel `task` : CI et Taskfile étaient deux implémentations parallèles, d'où des gates découverts par un build rouge après un local vert. Chaque étape `run:` devient un appel `task <nom>` (15 appels, −128 lignes nettes), contrôles bash inline portés en Python (hôte Windows / runner Linux), 8 tâches créées pour des gates sans équivalent local, deux paliers (`ci:fast` sans service / `ci` complet) ; garde `check_ci_parity.py` avec 3 exceptions CI-only motivées ; 4 divergences réelles exhumées dont le plancher de couverture 60 % absent en local et une fuite d'environnement mesurée (`dotenv: .env` global) ; limite assumée : iso des commandes, pas de l'environnement | 2026-07 |
| ADR-126 | Auth/Users Domain Decoupling — remédiation de la violation des dépendances stables du cycle 3 (auth : Ca=26 et Ce=14, 11 des 31 cycles) en 3 lots à comportement identique : frontière **auth = identité/session, users = agrégat User + cycle de vie**, modèle `User` déplacé byte-identique vers users (~84 sites migrés, zéro migration DB), `user_location_service` et provisioning de création (`AccountProvisioningService`, flag `commit_per_step` préservant les 2 topologies transactionnelles) rejoignent users, `haversine_distance` et sonde de clé provider promues dans core ; résultat : Ce(auth) 14→2, Ca(auth) 26→0, plus aucun cycle impliquant auth (relocalisation assumée des paires de hub vers users, all 31→32 / runtime 24→31, documentée), instrument `scripts/audit/measure_coupling.py` committé (reproduction exacte du cycle 3 + split runtime/typing) | 2026-07 |
| ADR-125 | Draft Preview Renderer Extraction — extraction n°2 de la série complexité (audit cycle 3) : `Draft.get_detailed_preview` (CC ≈ 93, cascade de 14 `elif`, logique de présentation dans un module models) vers `drafts/preview_renderer.py` en dispatch table + 3 helpers « modifié ✏️ / préservé », filet golden byte-identique vert à l'identique avant/après (cas mixtes anti-câblage-croisé, 16 DraftType, 6 langues), assert de complétude boot-time pattern ADR-085, `models.py` 803 → 579 SLOC (sort du registre des fichiers gelés), CC max 9 par fonction ; follow-up même livraison : 3 comportements épinglés corrigés (clé i18n `no_subject` ×6 langues assainissant 5 couches de français en dur, body `None` rendu vide, reminder vide → `?`) avec diff golden chirurgical, + instrument `scripts/audit/measure_cc.py` committé | 2026-07 |
| ADR-124 | Router/Service Error Contract (règle #18 phase 2) — élimination des 33 `raise HTTPException` bruts restants (13 fichiers) vers la taxonomie centralisée `core/exceptions.py`, contrat byte-identique prouvé par 33 tests de pin écrits AVANT migration + parité edge des 8 nouvelles classes (`StructuredValidationError` 422 dict, `PayloadTooLargeError` 413, `BadGatewayError` 502, `GoneError` 410, …), façade `_exceptions_base`/`exceptions_domains` pour le ratchet (aucun import consommateur modifié), garde grep CI code-hygiene, fix approuvé du 422 heartbeat avalé en 500 | 2026-07 |
| ADR-123 | Lifespan Startup Decomposition — extraction verbatim du 2e monolithe du backend (`main.py::lifespan`, ~780 SLOC, 23 étapes startup + 20 shutdown) vers `src/infrastructure/startup/` (7 modules par sous-système, une fonction typée par segment contigu), lifespan = séquence de ~25 appels dans l'ordre historique exact + commentaire de tête documentant les 8 dépendances d'ordre, mêmes événements structlog / try-except / flags, sémantique des objets partiels préservée, diff des logs de boot avant/après = 0 | 2026-07 |
| ADR-122 | AgentService Stream Decomposition (B2) — extraction neutre de la coordination voix/TTS de `_stream_with_new_services` (1 135 SLOC, plus grosse fonction du backend) vers `VoiceStreamCoordinator` + `voice_stream_helpers` (interface typée, 11 variables d'état encapsulées), filet golden de 11 scénarios SSE vert à l'identique avant/après, `service.py` −35 % (1 585 → 1 031 SLOC), coutures suivantes : finalisation/archivage puis setup | 2026-07 |
| ADR-121 | Semantic Annotation Back-fill — rétro-annotation `semantic_type` de 15 manifests (~120 annotations, params 14→53 %, outputs 22→40 %, 72/100 types consommés), chaînages vitrine épinglés par tests (participants→mail, expéditeur→invités, destination→météo), promotion `emails[].from`, entité `EmailMessage` comme évidence d'expansion, fixture de tests linking réparée (registre vide) | 2026-07 |
| ADR-120 | Semantic Evidence Expansion & Param Guard — déclencheur d'expansion sémantique rendu déterministe (évidence memory resolver ∪ analyzer), expansion evidence-driven ontology-based sous flag (entité référencée → domaines fournisseurs, cap + métrique), garde runtime manifest-driven (nom de personne sur paramètre adresse/e-mail bloqué avant l'appel API, pipeline + react), `get_route` refuse les destinations non résolues (fin du géocodage arbitraire mis en cache) | 2026-07 |
| ADR-119 | Alerting Reactivation — réactivation de la chaîne d'alerte (éteinte 2026-01 sans ADR) : noyau de 14 alertes vitales évaluées par Prometheus → Alertmanager e-mail en prod, blackbox-exporter (backup + URL publique), seuils `ALERT_CORE_*` en .env, seuils legacy corrompus documentés, répertoire prometheus/ assaini | 2026-07 |
| ADR-118 | Chat-Driven Skill Import — le skill-generator fait entrer les skills générées par l'outil `import_user_skill` — qui, depuis ADR-327, les propose sur une carte que la personne installe d'un clic, pipeline d'import unique durci (S1 path traversal corrigé, conflits 409, gardes zip, install atomique avec rollback), dialogues multi-tours (`dialogue: true` + historique au runner) | 2026-07 |
| ADR-117 | Background Chat Runs — génération détachée de la connexion HTTP (producteur + Redis Streams), reprise live, bouton stop cross-worker, archive-first, facturation honnête sur interruption | 2026-07 |
| ADR-116 | Frontend Test Foundation — gate de couverture ratchet vitest (100 % verrouillé sur reducers/sse-handlers/stores), symétrie du contrat SSE exécutable, purge des types morts | 2026-07 |
| ADR-115 | Liveness/Readiness Probe Split — /health toujours 200 (liveness Docker), nouveau /ready 503 si PostgreSQL ou Redis down | 2026-07 |
| ADR-114 | Connector Client Domain Error Contract — 28 HTTPException bruts → taxonomie BaseAPIException, contrat API préservé par construction | 2026-07 |
| ADR-113 | Backend Test Suite Rehabilitation — job CI integration, fin des quarantaines `--ignore`, ratchet couverture 45 % | 2026-07 |
| ADR-112 | Python Dependency Locking — lockfiles universels uv, installés par pip partout, garde CI | 2026-07 |
| ADR-111 | LangGraph Postgres Connection Pooling — pools checkpointer & store (override `_cursor` retiré le 2026-12-23) | 2026-07 |
| ADR-110 | Backup Encryption — analyse d'options (rclone crypt local / age / LUKS), différée | 2026-07 |
| ADR-109 | PostgreSQL Backup Strategy — pg_dump sidecar, rétention .env-driven, restauration testée | 2026-07 |
| ADR-089 | Multi-Worker Prometheus Metrics — multiprocess aggregation + per-gauge modes | 2026-06 |
| ADR-088 | Journal Write Restraint + Level-Routed Injection + ReAct Coherence | 2026-06 |
| ADR-085 | Draft Display Registry — single source of truth for post-HITL rendering | 2026-05 |
| ADR-084 | Indexable vs Semantic Criteria — universal planning principle + leak detector | 2026-05 |
| ADR-083 | Sub-Agent Delegation — from ReAct loop to one-shot expert LLM call | 2026-05 |
| ADR-082 | Progressive sentence streaming for low-latency TTS | 2026-05 |
| ADR-081 | Voice TTS configuration driven by the LLM catalogue | 2026-05 |
| ADR-080 | Remote Voice STT (ElevenLabs Scribe) and pricing-unit extension | 2026-05 |
| ADR-079 | Stratified Journal Consciousness | 2026-05 |
| ADR-078 | LLM Catalogue DB-Source-of-Truth | 2026-05 |
| ADR-077 | Today Briefing as a Standalone Bounded Context | 2026-04 |
| ADR-076 | Health Metrics Ingestion via Per-User Tokens | 2026-04 |
| ADR-075 | Rich Skill Outputs — Interactive Frames and Images | 2026-04 |
| ADR-074 | `structured_data` Contract for Tool Outputs | 2026-04 |
| ADR-073 | Last-Known Location Persistence for Proactive Weather | 2026-04 |
| ADR-072 | Tool Context Manager — Two-Keys Simplification | 2026-04 |
| ADR-071 | Skill Semantic Identification | 2026-04 |
| ADR-070 | ReAct Execution Mode | 2026-04 |
| ADR-069 | Gemini Embedding Migration (OpenAI → Google) | 2026-04 |
| ADR-068 | Psyche Engine — Dynamic Psychological State | 2026-04 |
| ADR-067 | Account Lifecycle (Active / Deactivated / Deleted / Erased) | 2026-03 |
| ADR-066 | Memory Storage Migration — LangGraph Store to PostgreSQL Custom | 2026-03 |
| ADR-065 | Legacy Domain Agent LangGraph Nodes — Dead Code Analysis | 2026-03 |
| ADR-063 | Cross-Worker Cache Invalidation via Redis Pub/Sub | 2026-03 |
| ADR-062 | Agent Initiative Phase + MCP Iterative Sub-Agent | 2026-03 |
| ADR-061 | Centralized Component Activation/Deactivation Control | 2026-03 |
| ADR-059 | Browser Control Architecture (Playwright) | 2026-03 |
| ADR-058 | System RAG Spaces for App Self-Knowledge | 2026-03 |
| ADR-057 | Personal Journals (Carnets de Bord) | 2026-03 |
| ADR-056 | RAG Spaces — Google Drive Folder Sync | 2026-03 |
| ADR-055 | RAG Spaces Architecture | 2026-03 |
| ADR-054 | Voice Input Architecture | 2026-01 |
| ADR-053 | Interest Learning System | 2026-01 |
| ADR-052 | Union Validation Strategy AgentResult | 2026-01 |
| ADR-051 | Reminder & Notification System | 2025-12 |
| ADR-050 | Voice Domain TTS Architecture | 2025-12 |
| ADR-049 | Embeddings (migrated to OpenAI text-embedding-3-small) | 2025-12 |
| ADR-048 | Semantic Tool Router | 2025-12 |

### ADRs Fondamentaux

Les ADR-001 à ADR-008 n'ont pas de fichier dédié : ils sont documentés inline dans
[ADR_INDEX.md](./architecture/ADR_INDEX.md) (les fichiers dédiés commencent à ADR-007/ADR-009).

| ADR | Titre |
|-----|-------|
| [ADR-001](./architecture/ADR_INDEX.md#adr-001-langgraph-pour-orchestration-multi-agents) | LangGraph pour Orchestration Multi-Agents |
| [ADR-002](./architecture/ADR_INDEX.md#adr-002-bff-pattern-pour-authentication) | BFF Pattern pour Authentication |
| [ADR-008](./architecture/ADR_INDEX.md#adr-008-hitl-plan-level-approval-phase-8) | HITL Plan-Level Approval |
| [ADR-009](./architecture/ADR-009-Config-Module-Split.md) | Config Module Split |
| [ADR-037](./architecture/ADR-037-Semantic-Memory-Store.md) | Semantic Memory Store |

---

## Runbooks Opérationnels

### Opérations

| Runbook | Description |
|---------|-------------|
| [DATABASE_BACKUP_RESTORE.md](./runbooks/DATABASE_BACKUP_RESTORE.md) | Backup PostgreSQL automatisé (sidecar pg_dump, ADR-109) — backup manuel, restauration testée, vérification d'intégrité |
| [LAST_KNOWN_LOCATION.md](./runbooks/LAST_KNOWN_LOCATION.md) | Persistance last-known location (météo proactive) |
| [CONVERSATION_EXECUTION_RECOVERY.md](./runbooks/CONVERSATION_EXECUTION_RECOVERY.md) | Explicit recovery after a graph worker has verifiably stopped; no TTL takeover or replay |

### Alertes Générales

| Runbook | Description |
|---------|-------------|
| [TEMPLATE.md](./runbooks/alerts/TEMPLATE.md) | Template pour nouveaux runbooks |
| [PRIORITIZATION.md](./runbooks/alerts/PRIORITIZATION.md) | Guide priorisation alertes |
| [HighErrorRate.md](./runbooks/alerts/HighErrorRate.md) | Taux d'erreur élevé |
| [GlobalRateLimitDegraded.md](./runbooks/alerts/GlobalRateLimitDegraded.md) | Plafond de requêtes global inopérant (fail-open Redis) |
| [LLMCallsWithoutUsage.md](./runbooks/alerts/LLMCallsWithoutUsage.md) | Appels LLM payants sans comptage de jetons (ADR-220) |
| [GoogleApiCallsUnaccounted.md](./runbooks/alerts/GoogleApiCallsUnaccounted.md) | Appels Google Maps Platform payants faits sans contexte de comptabilité (ADR-272) |
| [LLMCacheWriteLifetimeUnreported.md](./runbooks/alerts/LLMCacheWriteLifetimeUnreported.md) | Écritures de cache Claude reçues en flux sans leur durée, facturées au tarif de cinq minutes (ADR-362) |
| [PushWakeSweepStalled.md](./runbooks/alerts/PushWakeSweepStalled.md) | Réveils poussés mis en file et jamais servis — le balayage ne rend plus la main (ADR-304) |
| [ConversationLifecycle.md](./runbooks/alerts/ConversationLifecycle.md) | Nettoyage en attente et reprise ciblée des exécutions de discussion |
| [PasswordResetAbuse.md](./runbooks/alerts/PasswordResetAbuse.md) | Demandes de réinitialisation refusées au budget d'un compte, ou visant un administrateur (ADR-363) |
| [RegistrationBurst.md](./runbooks/alerts/RegistrationBurst.md) | Inscriptions au-delà du seuil horaire, mot de passe et Google réunis (ADR-363) |
| [TurnstileUnavailable.md](./runbooks/alerts/TurnstileUnavailable.md) | Vérification anti-robot sans réponse exploitable de Cloudflare : inscriptions et réinitialisations refusées, connexion maintenue (ADR-364) |
| [DatabaseBoundReached.md](./runbooks/alerts/DatabaseBoundReached.md) | Une attente de verrou ou une transaction inactive terminée par les bornes PostgreSQL du moteur (AC-028) |
| [RagSourceRecoveryLoop.md](./runbooks/alerts/RagSourceRecoveryLoop.md) | Une source RAG (dossier Drive, libellé Gmail) « récupérée » en boucle par le reaper : un bail jamais rendu rejoue une synchronisation complète (ADR-262) |
| [OOMKillDetected.md](./runbooks/alerts/OOMKillDetected.md) | Un processus tué par le noyau faute de mémoire, compté là où le noyau le compte (ADR-119) |
| [AlertNotificationsFailing.md](./runbooks/alerts/AlertNotificationsFailing.md) | Alertmanager n'arrive plus à livrer sur un canal humain (e-mail, Slack, PagerDuty) (ADR-119) |
| [ProductAggregatesStale.md](./runbooks/alerts/ProductAggregatesStale.md) | Aucun rollup produit horaire mené à son terme : le tableau 26 est figé (ADR-178, AC-006) |
| [RadioNewsroomStalled.md](./runbooks/alerts/RadioNewsroomStalled.md) | Rédaction de la radio sans passe menée à son terme — passes en échec ou tâche arrêtée (ADR-324) |
| [MailAnalysisModelFailing.md](./runbooks/alerts/MailAnalysisModelFailing.md) | Analyse de la boîte de réception : les modèles du tri et de la synthèse interrogés sans une réponse exploitable en six heures |
| [ResidentSessionsFailing.md](./runbooks/alerts/ResidentSessionsFailing.md) | Compte habité par un modèle : ses séances échouent l'une après l'autre (ADR-430) |
| [CriticalLatencyP99.md](./runbooks/alerts/CriticalLatencyP99.md) | Latence P99 critique |
| [ServiceDown.md](./runbooks/alerts/ServiceDown.md) | Service indisponible |
| [ApiNotReady.md](./runbooks/alerts/ApiNotReady.md) | L'API tourne mais ne sert plus : sa sonde `/ready` échoue (ADR-119) |
| [DatabaseDown.md](./runbooks/alerts/DatabaseDown.md) | Base de données indisponible |
| [ContainerDown.md](./runbooks/alerts/ContainerDown.md) | Container Docker down |
| [HighCPUUsage.md](./runbooks/alerts/HighCPUUsage.md) | Utilisation CPU élevée |
| [HighMemoryUsage.md](./runbooks/alerts/HighMemoryUsage.md) | Mémoire de l'**hôte** presque épuisée, cache de pages non compté, tenue 15 minutes — même mesure et même seuil que l'auto-contrôle (ADR-119) |
| [ContainerMemoryNearLimit.md](./runbooks/alerts/ContainerMemoryNearLimit.md) | Conteneur proche de sa limite Compose — `working_set`, pas `usage` (ADR-119) |
| [ApiWorkerMemoryHigh.md](./runbooks/alerts/ApiWorkerMemoryHigh.md) | Un worker uvicorn dont le tas dépasse le plafond — par `pid`, `anon` seulement (ADR-283) |
| [DiskSpaceCritical.md](./runbooks/alerts/DiskSpaceCritical.md) | Espace disque critique |
| [BackupFailed.md](./runbooks/alerts/BackupFailed.md) | Échec backup PostgreSQL (sidecar ADR-109) |
| [BackupStale.md](./runbooks/alerts/BackupStale.md) | Aucune sauvegarde utilisable depuis le délai prévu : dump trop vieux, vide, ou jamais réussi (ADR-119) |
| [SystemKnowledgeIndexationFailing.md](./runbooks/alerts/SystemKnowledgeIndexationFailing.md) | La FAQ système n'est plus mise à jour (ADR-162) |
| [EmbeddingOperationsFailing.md](./runbooks/alerts/EmbeddingOperationsFailing.md) | Des embeddings abandonnés après leurs relances : mémoire, indexation et contexte perdus en silence (ADR-254) |
| [SemanticToolSelectorNotReady.md](./runbooks/alerts/SemanticToolSelectorNotReady.md) | Un worker sert ses tours sans classement sémantique des outils depuis 30 min ; il se rétablit seul en arrière-plan (ADR-163) |
| [PublicEndpointDown.md](./runbooks/alerts/PublicEndpointDown.md) | URL publique injoignable (tunnel/certificat) |
| [TunnelServerErrorRate.md](./runbooks/alerts/TunnelServerErrorRate.md) | Réponses 5xx servies par le tunnel, web compris, hors bascules de déploiement (ADR-119) |
| [TunnelOriginOutagesRepeated.md](./runbooks/alerts/TunnelOriginOutagesRepeated.md) | Le tunnel perd une origine plus souvent qu'un déploiement ne l'explique (ADR-119) |
| [TunnelMetricsStale.md](./runbooks/alerts/TunnelMetricsStale.md) | Le minuteur `lia-tunnel-metrics` n'écrit plus : les deux alertes du tunnel sont aveugles |
| [AlertmanagerDown.md](./runbooks/alerts/AlertmanagerDown.md) | Chaîne de notification down (méta, ADR-119) |
| [AlertingHeartbeat.md](./runbooks/alerts/AlertingHeartbeat.md) | Signal de vie permanent de la chaîne d'alerte, vers un moniteur hors de l'hôte : le créer, et que faire quand il écrit (ADR-119) |
| [PrometheusDegraded.md](./runbooks/alerts/PrometheusDegraded.md) | Prometheus répond mais n'alerte plus : règles en erreur, alertes refusées, configuration refusée (ADR-119) |
| [LifetimeMetricsStale.md](./runbooks/alerts/LifetimeMetricsStale.md) | Les jauges lues en base ne bougent plus : trois alertes sur les registres sont aveugles (ADR-119) |
| [TracesNotDelivered.md](./runbooks/alerts/TracesNotDelivered.md) | Des traces sont perdues avant que Tempo ne les garde : ce qu'elles taisent, et où la ligne de journal retenue les compte (ADR-333) |
| [BackgroundJobFailing.md](./runbooks/alerts/BackgroundJobFailing.md) | Une tâche de fond échoue en série (rappels, routines, jetons, purges…), par tâche (ADR-119) |
| [ToolFamilyMissing.md](./runbooks/alerts/ToolFamilyMissing.md) | L'API a démarré sans une famille d'outils : son module n'a pas pu être importé (ADR-119) |
| [OAuthCallbacksRefused.md](./runbooks/alerts/OAuthCallbacksRefused.md) | Retours OAuth refusés avant tout échange de jeton : état inconnu ou vérificateur PKCE absent, par fournisseur (ADR-119) |
| [PKCEValidationFailures.md](./runbooks/alerts/PKCEValidationFailures.md) | Guide de dépannage PKCE (OAuth) ; l'alerte est `OAuthCallbacksRefused` |

### Alertes Base de Données

| Runbook | Description |
|---------|-------------|
| [CriticalDatabaseConnections.md](./runbooks/alerts/CriticalDatabaseConnections.md) | Connexions DB critiques |
| [HighDatabaseConnections.md](./runbooks/alerts/HighDatabaseConnections.md) | Connexions DB élevées |
| [PostgresConnectionsNearLimit.md](./runbooks/alerts/PostgresConnectionsNearLimit.md) | Connexions PostgreSQL proches de `max_connections`, toutes bases comptées (ADR-119) |
| [CheckpointOperationsFailing.md](./runbooks/alerts/CheckpointOperationsFailing.md) | Sauvegardes ou lectures de l'état d'une discussion en échec, hors clôtures voulues (ADR-119, ADR-378) |
| [CheckpointSaveSlowCritical.md](./runbooks/alerts/CheckpointSaveSlowCritical.md) | Guide de dépannage : checkpoint lent ; l'alerte est `CheckpointOperationsFailing` |

### Alertes LLM & Agents

| Runbook | Description |
|---------|-------------|
| [LLMAPIFailureRateHigh.md](./runbooks/alerts/LLMAPIFailureRateHigh.md) | Taux échec API LLM |
| [ChatTurnsFailing.md](./runbooks/alerts/ChatTurnsFailing.md) | Tours de conversation qui finissent sur une erreur, lus dans le registre des décisions (ADR-119, ADR-263) |
| [OutOfTurnRunsFailing.md](./runbooks/alerts/OutOfTurnRunsFailing.md) | Une fonction hors conversation (assistance, briefing, coach, portrait, débrief d'appel) qui échoue, par surface (ADR-119, ADR-263) |
| [InstanceSpendCeilingReached.md](./runbooks/alerts/InstanceSpendCeilingReached.md) | Le plafond de dépense journalier de l'instance refuse des appels de modèle (ADR-272) |
| [DailyCostBudgetExceeded.md](./runbooks/alerts/DailyCostBudgetExceeded.md) | Budget quotidien dépassé |
| [AgentsRouterLatencyHigh.md](./runbooks/alerts/AgentsRouterLatencyHigh.md) | Latence router élevée |
| [AgentsRouterLowConfidenceHigh.md](./runbooks/alerts/AgentsRouterLowConfidenceHigh.md) | Confiance router faible |
| [AgentsStreamingErrorRateHigh.md](./runbooks/alerts/AgentsStreamingErrorRateHigh.md) | Guide de dépannage : erreurs de streaming ; l'alerte est `ChatTurnsFailing` |
| [AgentsTTFTViolation.md](./runbooks/alerts/AgentsTTFTViolation.md) | Réponses trop lentes à commencer ; l'alerte est `ChatFirstAnswerSlow` |
| [HighConversationResetRate.md](./runbooks/alerts/HighConversationResetRate.md) | Taux reset conversations |

### Alertes Redis

| Runbook | Description |
|---------|-------------|
| [RedisDown.md](./runbooks/alerts/RedisDown.md) | Redis indisponible |
| [RedisPersistenceFailing.md](./runbooks/alerts/RedisPersistenceFailing.md) | Redis répond mais refuse toute écriture : sa sauvegarde sur disque échoue (ADR-119) |
| [RedisConnectionPoolExhaustion.md](./runbooks/alerts/RedisConnectionPoolExhaustion.md) | Pool Redis épuisé |
| [RedisRateLimitHighHitRate.md](./runbooks/alerts/RedisRateLimitHighHitRate.md) | Rate limit hits élevés |
| [RedisRateLimitCheckLatencyHigh.md](./runbooks/alerts/RedisRateLimitCheckLatencyHigh.md) | Latence rate limit |
| [RedisRateLimitErrors.md](./runbooks/alerts/RedisRateLimitErrors.md) | Erreurs rate limiter Redis |
| [RecurrenceLedgerSilent.md](./runbooks/alerts/RecurrenceLedgerSilent.md) | Ledger des récurrences muet malgré des tours actionnables (ADR-214) |

### Runbooks LangGraph

| Runbook | Description |
|---------|-------------|
| [README.md](./runbooks/langgraph/README.md) | Index runbooks LangGraph |
| [high-error-rate.md](./runbooks/langgraph/high-error-rate.md) | Taux d'erreur graphe |
| [high-latency.md](./runbooks/langgraph/high-latency.md) | Latence graphe élevée |
| [low-success-rate.md](./runbooks/langgraph/low-success-rate.md) | Taux succès faible |
| [recursion-error.md](./runbooks/langgraph/recursion-error.md) | Erreurs récursion |
| [state-size-critical.md](./runbooks/langgraph/state-size-critical.md) | Taille state critique |
| [system-degraded.md](./runbooks/langgraph/system-degraded.md) | Dégradation système graphe |

---

## Templates & Checklists

| Template | Description |
|----------|-------------|
| [README.md](./templates/README.md) | Comment ces checklists s'utilisent, et quand en ajouter une |
| [NEW_CONNECTOR_CHECKLIST.md](./templates/NEW_CONNECTOR_CHECKLIST.md) | Checklist creation d'un nouveau connecteur OAuth/API Key |
| [NEW_MCP_SERVER_CHECKLIST.md](./templates/NEW_MCP_SERVER_CHECKLIST.md) | Checklist integration d'un nouveau serveur MCP |
| [NEW_PROACTIVE_TASK_CHECKLIST.md](./templates/NEW_PROACTIVE_TASK_CHECKLIST.md) | Checklist creation d'une nouvelle notification proactive |
| [NEW_CHANNEL_CHECKLIST.md](./templates/NEW_CHANNEL_CHECKLIST.md) | Checklist ajout d'un nouveau canal de messagerie |

---

## Outillage et références transverses

Le dossier `docs/readme/` a été dissous le 2026-08-27 : il n'avait pas d'audience
définie, et c'est de là que venait l'essentiel des doublons (deux documents pour
une alerte Redis, une enveloppe Grafana ayant dérivé quatre fois du catalogue
qu'elle résumait). Chaque document est reparti chez son lecteur — guide,
référence technique ou runbook. Ne sont listés ici que ceux qu'aucune autre
section ne référence.

| Document | Description |
|----------|-------------|
| [runbooks/README.md](./runbooks/README.md) | Index des runbooks : par quoi commencer selon l'alerte |
| [SCRIPTS.md](./technical/SCRIPTS.md) | Catalogue des scripts (`scripts/`) : instruments de mesure, gardes, outils d'analyse |
| [TESTING_AGENTS.md](./technical/TESTING_AGENTS.md) | Tests du cœur agentique : windowing, orchestration, plans, HITL |
| [AGENT_API_MIXINS.md](./technical/AGENT_API_MIXINS.md) | Mixins `AgentService` : architecture (infrastructure seulement) et tests |
| [GUIDE_BENCHMARKING.md](./guides/GUIDE_BENCHMARKING.md) | Mesurer les performances : latence SSE (mono-utilisateur) et charge HITL (concurrent) |
| [REMINDERS.md](./technical/REMINDERS.md) | Rappels : planification, livraison, report d’une occurrence et arrêt de sa série (ADR-268) |

---

## Stack Technologique

### Backend (apps/api/)

> Source de vérité : `apps/api/requirements.lock.txt` (ADR-112). Versions ci-dessous relevées au 2026-09-25.

| Technologie | Version | Usage |
|-------------|---------|-------|
| Python | 3.14 | Runtime |
| FastAPI | 0.163.2 | Framework API |
| LangGraph | 1.3.0 | Orchestration multi-agents |
| langchain-core | 1.9.3 | Core abstractions |
| SQLAlchemy | 2.0.59 | ORM async |
| PostgreSQL | 16 + pgvector | Database + vector search |
| redis (client Python) | 8.0.1 | Cache, sessions, rate limiting (serveur Redis 7.4) |
| Pydantic | 2.14.3 | Validation données |
| Gemini embeddings | gemini-embedding-001 | Embeddings (1536 dims, ADR-069) |
| Langfuse | 4.7.1 | LLM tracing |
| Edge TTS | 7.2.8 | Synthèse vocale (gratuit) |

### Frontend (apps/web/)

> Source de vérité : `apps/web/package.json`. Versions ci-dessous relevées au 2026-09-25.

| Technologie | Version | Usage |
|-------------|---------|-------|
| Next.js | 16.5.2 | Framework React |
| React | 19.3.1 | UI Library |
| TypeScript | 6.0.3 | Typage |
| Tailwind CSS | 4.3.3 | Styling |
| Radix UI | v1–v2 | Composants UI |
| TanStack Query | 5.101 | State management |
| react-i18next | 17.1 | Internationalisation |

### Observabilité

| Technologie | Usage |
|-------------|-------|
| Prometheus | 700+ métriques |
| Grafana | 35 dashboards |
| Loki | Logs agrégés |
| Tempo | Traces distribuées |
| Langfuse | LLM observability |
| OpenTelemetry | Instrumentation |

### LLM Providers

Les modèles sont pilotés par le **catalogue LLM en base** (ADR-078, admin UI) — voir
[LLM_PROVIDERS.md](./technical/LLM_PROVIDERS.md) et [LLM_CONFIG_ADMIN.md](./technical/LLM_CONFIG_ADMIN.md).

| Provider | Usage |
|----------|-------|
| OpenAI | Texte, TTS, images |
| Anthropic | Texte |
| Google (Gemini) | Texte, multimodal, embeddings |
| DeepSeek | Économique (router, planner) |
| Perplexity | Recherche web |
| Qwen | Texte |
| Ollama | Local |
| ElevenLabs | TTS + STT remote (Scribe) |
| Fish Audio | TTS (S2, S3, s1, drama-3) + STT remote + bibliothèque de voix (ADR-345) |
| Edge | TTS gratuit |

---

## Structure du Projet

```
LIA/
├── apps/
│   ├── api/                    # Backend FastAPI + LangGraph
│   │   ├── src/
│   │   │   ├── core/           # Configuration, security, middleware
│   │   │   ├── domains/        # DDD: agents, auth, users, connectors, briefing, etc.
│   │   │   └── infrastructure/ # Database, cache, LLM, MCP, startup, observability
│   │   ├── tests/              # Tests pytest : unitaires, agents, intégration
│   │   └── alembic/            # Migrations DB
│   └── web/                    # Frontend Next.js
│       ├── src/
│       │   ├── app/            # App Router ([lng]/)
│       │   ├── components/     # Composants React
│       │   ├── hooks/          # Custom hooks
│       │   └── lib/            # API client, utils
│       └── locales/            # Traductions i18n (6 langues)
├── docs/                       # Documentation (ce répertoire)
│   ├── technical/              # Docs techniques détaillées
│   ├── guides/                 # Guides pratiques
│   ├── architecture/           # ADRs + schémas Mermaid (.mmd)
│   ├── knowledge/              # Fiches FAQ pour le RAG système
│   ├── runbooks/               # Procédures opérationnelles et runbooks d'alertes
│   ├── audit/                  # Audit technique 360° public + protocole
│   └── maps/                   # Cartes vivantes : documents français générés (données : apps/web/src/data/maps) ; architecture/ : sources du plan d'architecture
├── infrastructure/             # Docker, observabilité, cloudflared, claude-cli
│   └── observability/          # Prometheus, Grafana, Loki, Tempo, Alertmanager
└── scripts/                    # Déploiement, audit, i18n, perf, monitoring
```

---

## Documentation Externe

### Technologies Principales

| Technologie | Documentation |
|-------------|---------------|
| LangGraph | https://langchain-ai.github.io/langgraph/ |
| LangChain | https://python.langchain.com/ |
| FastAPI | https://fastapi.tiangolo.com/ |
| Next.js | https://nextjs.org/docs |
| SQLAlchemy | https://docs.sqlalchemy.org/en/20/ |
| Pydantic | https://docs.pydantic.dev/ |

### Observabilité

| Technologie | Documentation |
|-------------|---------------|
| Prometheus | https://prometheus.io/docs/ |
| Grafana | https://grafana.com/docs/ |
| Langfuse | https://langfuse.com/docs |
| Loki | https://grafana.com/docs/loki/ |
| Tempo | https://grafana.com/docs/tempo/ |
| OpenTelemetry | https://opentelemetry.io/docs/ |

### LLM Providers

| Provider | Documentation |
|----------|---------------|
| OpenAI | https://platform.openai.com/docs/ |
| Anthropic | https://docs.anthropic.com/ |
| Google Gemini | https://ai.google.dev/docs |
| DeepSeek | https://platform.deepseek.com/docs/ |
| Perplexity | https://docs.perplexity.ai/ |

---

## Comment Contribuer à la Documentation

### Ajouter un Nouveau Document

1. **Créer le fichier** dans le bon répertoire :
   - `docs/technical/` - Documentation technique
   - `docs/guides/` - Guides pratiques
   - `docs/architecture/` - ADRs
   - `docs/runbooks/` - Procédures opérationnelles
   - `docs/readme/` - README spécialisés

2. **Suivre le template standard** :

```markdown
# Titre du Document

> Description courte

**Version**: 1.0
**Date**: YYYY-MM-DD
**Statut**: ✅ Complète

---

## Table des Matières
...
```

3. **Mettre à jour cet INDEX.md**

4. **Créer une PR** avec label `documentation`

### Standards de Qualité

| Standard | Règle |
|----------|-------|
| Format | CommonMark Markdown |
| Langue | Français (sauf code/termes techniques anglais) |
| Code Examples | Testés et fonctionnels |
| Diagrammes | Mermaid pour architecture |
| Liens | Toujours relatifs dans le projet |

---

## Contact

Questions ou suggestions ? Créer une issue GitHub avec le label `documentation`

---

<p align="center">
  <strong>LIA</strong> — Documentation complète pour l'assistant IA de nouvelle génération
</p>

<p align="center">
  <a href="#vue-densemble">⬆️ Retour en haut</a>
</p>

- [Display preferences](technical/DISPLAY_PREFERENCES.md) — account display modes and automatic civil-time scheduling.
