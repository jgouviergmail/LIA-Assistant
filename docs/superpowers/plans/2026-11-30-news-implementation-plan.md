# News Implementation Plan

> **For agentic workers:** exécution strictement INLINE avec `superpowers:executing-plans`, conformément à la demande. Aucun sous-agent, aucune opération Git. Chaque lot suit un cycle rouge → vert → revue inline et se termine par une preuve enregistrée. Ce plan n'est pas une autorisation d'implémenter.

**Suivi au 1er décembre 2026 :** l'utilisateur a ensuite autorisé L0–L11 puis L12. Le [journal de livraison](2026-12-01-news-implementation-evidence.md) tient les résultats réellement exécutés et les réserves ; les cases ci-dessous restent la liste de conception initiale. Les amendements autorisés priment : conserver les mots déjà dans la langue du compte, exposer les six réglages personnels, supprimer le plafond financier spécifique à l'instance News, et proposer liste/vignettes/magazine avec actions directes et illustrations dégradées lisibles.

**Goal:** Livrer un flux News configurable, traduit, agréable sur téléphone et ordinateur, avec aides IA contrôlées et carte de dashboard.

**Architecture:** Domaine autonome `news`, primitives de lecture publique partagées avec la Radio, travaux persistants et projections communes pour page, dashboard et assistant. Les générations ont une identité durable et une admission financière ; aucune collecte ne s'exécute dans le graphe du chat.

**Tech Stack:** Stack du dépôt : FastAPI, Pydantic, SQLAlchemy/PostgreSQL, Redis, scheduler existant, clients LLM natifs ; Next.js/React, primitives UI et hooks LIA. Bibliothèques de parsing déjà déclarées ; aucune dépendance nouvelle présumée nécessaire.

**Spec:** [Analyse News](2026-11-30-news-analysis.md). [Plan de validation et preuves initiales](2026-11-30-news-validation.md). [Trois décisions arrêtées et éprouvées le 1er décembre](2026-12-01-news-decisions-and-proofs.md).

## Global Constraints

- Code, commentaires et documentation de livraison en anglais ; ces plans datés peuvent être français. Interfaces traduites dans les six langues.
- Traduction obligatoire indépendante des enrichissements ; corps/extrait/complet et langue toujours explicites.
- Bornes initiales : celles proposées au §10 de l'analyse ; les tests les lisent depuis les settings après leur introduction. Une mesure peut justifier une révision du cadrage, jamais un changement silencieux.
- Les règles de CLAUDE, les contrats natifs présents dans le checkout et les ratchets restent les autorités. Aucun seuil abaissé, baseline relevée, cast contournant, suppression de diagnostic ou fichier métier exclu.
- Aucun travail de fond ne tient de session DB pendant le réseau/modèle ; claim durable avant envoi ; réponse payante inconnue jamais relancée automatiquement.
- Toute sortie IA News appartient à un compte ; réemploi entre ses appareils/surfaces, aucun financement collectif ou « premier payeur ». Le catalogue ne mutualise que ses lectures/représentations publiques sans modèle.
- L'automatique engage au plus la moitié de chaque enveloppe News ; l'IA facultative au plus un dixième, inclus dans cette moitié. Tour de rôle entre comptes, priorité interactive entre appels, admission de tous les blocs avant le premier appel d'un corps.
- Une seule réserve News : les lignes d'appels de `news_jobs`/`news_job_calls`. La facture passe par les reçus natifs `UsagePersistenceBatch`, sans nouveau ledger, bucket ou broker.
- Les activités purement manuelles ne deviennent pas des actes IA. Les factures et les décisions sont distinctes et toutes deux complètes.
- Aucun endpoint d'éditeur, fournisseur payant ou compte personnel utilisé dans les tests hermétiques. Les preuves runtime passent par Docker dev, les données DB/Redis d'intégration par cibles jetables.
- Conserver les changements concurrents. Lire à nouveau un fichier avant son édition ; aucune mise à jour mécanique globale destinée à absorber les modifications d'un autre chantier.
- Ne publier aucune documentation affirmant que News existe avant la fermeture des lots de livraison.

## Review Focus

Les cinq points suivants ont chacun un oracle dans leur lot propriétaire :

1. Une source portugaise/japonaise ou un article bilingue sous un flux français ne peut contourner la traduction — L1/L4, T04/T12.
2. Un worker meurt après envoi au modèle ; un autre ne renvoie pas l'appel en déduisant sa mort d'une échéance — L3/L4, T10/T14.
3. La personne conserve un article pendant sa purge ou le retrait de sa source — L2/L5, T08/T18.
4. Le dashboard est ouvert avec Redis froid, source cassée ou budget épuisé ; aucune génération supplémentaire n'est déclenchée — L8, T23/T24.
5. Un nouvel article ou un changement de langue arrive pendant une lecture au clavier sur téléphone ; focus, contenu et langue restent cohérents — L6/L7/L8, T20/T21/T25.

## Contrats partagés entre les lots

Ces types sont **à créer** dans `apps/api/src/domains/news/contracts.py` et `schemas.py`, pas des types déjà présents. Les DTO API héritent des mécanismes du dépôt ; chaque champ Pydantic a une description et chaque vocabulaire fermé un enum partagé.

| Type | Champs contractuels essentiels |
|---|---|
| `NewsSourceKind` | `rss`, `atom`, `json_feed`, `html_listing` |
| `NewsSourceState` | `unread`, `healthy`, `empty`, `degraded`, `blocked`, `unsupported`, `expired` ; la pause est le choix de l'abonnement, pas un état technique de la source partagée (revue L3) |
| `NewsJobKind` | `discover`, `collect`, `read_body`, `translate_metadata`, `translate_body`, `digest`, `classify`, `group`, `summarize`, `explain`, `answer`, `compare` |
| `NewsJobState` | Implémentation L3 : `queued`, `running`, `succeeded`, `failed`, `uncertain`, `cancelled`, `alias` ; l'alias est un reçu de commande sans réserve, résolu vers son travail canonique |
| `NewsWorkClass` | `interactive`, `automatic`, `optional` ; la dernière est une sous-enveloppe de l'automatique |
| `NewsCallState` | Implémentation L3 : `reserved`, `dispatched`, `received`, `applied`, `released`, `unknown` ; `received` conserve la borne, `applied` exige l'accusé natif ; une tentative certainement non envoyée est `released` avant la nouvelle admission |
| `NewsCallReceipt` | ID d'appel/unité/tentative, configuration et prix capturés, borne, instant d'envoi, `usage_batch_id`, instant natif de réception, montant réel connu ; aucune autorité de publication implicite |
| `NewsArticleRef` | `article_id: UUID`, `revision_id: UUID` ; jamais une URL suffisante comme autorité |
| `NewsSavedRef` / `NewsContentRef` | `saved_id: UUID`, version immuable de copie ; union discriminée `article` / `saved`, résolue par appartenance dans le repository correspondant |
| `NewsBlock` | `id: str`, `kind: Literal[heading, paragraph, list_item, quote, caption]`, `text: str` ; lien/média par références validées |
| `NewsCoverage` | `content_kind: full | excerpt | unavailable`, `reason`, `source_declared_date`, `first_seen_at`, `fetched_at`, `limited: bool`, `omitted_count: int | None` |
| `NewsLocaleView` | Révision + `language: Language`, état `ready | pending | unavailable`, titre/extrait/blocs optionnels selon état ; jamais original en champ traduit |
| `NewsQuery` | Texte facultatif, source/topic UUIDs, bornes temporelles conscientes, état lu, contenu, tri, curseur, limite |
| `NewsPage` | `items`, `total`, `facets`, `next_cursor`, `snapshot_at`, `selection_version`, `coverage`, `pending_translation_count` |
| `NewsJobReceipt` | ID, type, état, code, dates, progression, résultat éventuel, usage actuel et indicateur `held` ; aucune URL privée brute |
| `NewsAction` | Enum `summarize | explain | answer | compare` ; références, question/passage selon action, langue cible, UUID idempotent |
| `NewsReadContext` | Compte, langue cible, révisions, origine `user | scheduled | turn`, run existant éventuel, version des préférences |
| `NewsData` | Aperçus prêts, total non lu, date du dernier succès, état global, traductions en attente, collecte partielle/pause |

`source_language` est une indication BCP 47 du document, potentiellement absente ou hors des langues de l'app. Elle ne passe pas par un fallback vers la langue préférée. Seule la **cible applicative** suit `normalize_language`/`resolve_language`. L'identification locale réemploie `py3langid`, déjà déclaré, avec un adaptateur d'infrastructure couvrant les langues sources ; le wrapper Training actuellement restreint aux six langues est conservé dans son contrat. Les critères par blocs/confiance sont qualifiés au L0/L4 ; une langue inconnue demande la normalisation linguistique, elle ne la saute pas.

Les clés de résultat et clés de travail sont distinctes et comprennent toujours le compte : une traduction validée d'une révision/langue reste réutilisable après un simple changement de modèle ; le modèle réellement utilisé est une provenance. L'admission gagnante capture la configuration ; celle-ci ne crée pas une nouvelle clé logique si un autre onglet arrive après changement d'override. Un changement de politique/prompt invalidant le résultat ou une régénération explicite crée une nouvelle version. Une demande déjà partie conserve la configuration qu'elle a capturée. Identité de commande et empreinte de payload sont comparées : même commande/autre contenu = conflit, jamais succès de l'ancien travail.

Les interfaces de lecture/traduction/IA ci-dessous acceptent `NewsContentRef` lorsqu'elles servent aussi les copies ; les méthodes d'ingestion restent sur `NewsArticleRef`. Une copie garde un `origin_article_id` informatif, son propre ID et ses blocs source ; aucune résolution de copie n'exige que la source ou la ligne d'article d'origine existe encore. L'unicité compte/origine rend une nouvelle conservation idempotente sans mise à jour silencieuse du texte.

## L0 — Corpus, oracles et décisions de publication

**But :** rendre mesurable chaque promesse avant de modifier les services partagés. Dépendance : validation du présent cadrage.

**Fichiers prévus :** fixtures sous `apps/api/tests/fixtures/news/`, tests dans `apps/api/tests/unit/domains/news/`, corpus et mesures sous `scripts/news/`, journal daté dans `docs/superpowers/plans/`. Aucun fichier généré sous `apps/web/`.

**Interfaces :** produit un manifest de corpus versionné : source/formats, origine/langue, attendu de parsing, droits techniques déclarés, extraction intégrale/extrait, résultat de traduction évalué et raisons de refus. Les tests hermétiques consomment des exemples synthétiques ou admissibles, sans données personnelles.

- [ ] Écrire T01–T05 avec RSS/Atom vides et corrigés, JSON Feed, deux pages HTML sans flux, HTML ambigu/JS, langues hors app, long texte, Unicode et contenu hostile.
- [ ] Exécuter `python -m pytest tests/unit/domains/news/test_source_corpus.py --no-cov` depuis `apps/api` : échec explicite sur les contrats News absents ; garder les 174 tests de réutilisation verts comme référence.
- [ ] Constituer une petite sélection de sources publiques couvrant chaque forme prise en charge ; relever heure, statut, robots, format et extraction. Aucune licence n'est déduite d'un 200. Pour le corps/images, renseigner la politique autorisée de chaque origine.
- [ ] Mesurer la longueur des titres/extraits/corps et la couverture de langues ; confronter les volumes et fenêtres proposés aux distributions, sans convertir un plafond technique en coupe non annoncée.
- [ ] Préparer des traductions de référence relues pour les six langues de sortie, dont chiffres, négations, citations, noms, CJK et source mixte. Les appels payants de calibration nécessitent le budget/protocole approprié ; ne pas présenter leurs mocks comme une qualification fournisseur.
- [ ] Fermer le lot avec tableau « supporté / extrait seulement / refusé / non mesuré », oracles et paramètres retenus. Un format annoncé sans exemple positif et négatif ne passe pas.

## L1 — Primitives publiques communes et parsing News

**But :** partager le mécanisme réseau sans modifier la politique Radio. Dépendance : L0.

**Créer :** `infrastructure/web_content/{fetch,robots,html,models,language}.py`, `domains/news/sources/{parsing,discovery,html_listing,normalization}.py` et leurs tests miroirs. Le classifieur se charge paresseusement, une fois par worker, s'exécute hors event loop et ne modifie pas son jeu de langues par requête.

**Modifier :** modules `radio/newsroom/{fetch,robots,fulltext,parse,discovery}.py` seulement pour l'extraction cohérente nécessaire ; `infrastructure/scheduler/page_reading.py` si son import change. Utiliser `infrastructure/utils/{url_validation,pinned_transport,bounded_read}.py` existants.

**Interfaces produites :**

- `fetch_public(client: PinnedAsyncClient, url: str, *, max_bytes: int, etag: str | None = None, last_modified: str | None = None, user_agent: str) -> FetchResult` : porte commune, résultats compatibles pour ses lecteurs actuels.
- `parse_public_feed(content: bytes, *, source_url: str, fetched_at: datetime) -> ParsedFeed` : validité, kind, entrées, metadata HTTP/éditeur séparées, aucune politique éditoriale Radio.
- `discover_source(address: str, *, policy: DiscoveryPolicy) -> DiscoveryResult` : tous les candidats dans une enveloppe bornée, pas de choix silencieux du premier.
- `extract_article_blocks(content: bytes, *, charset: str | None, limits: ExtractionLimits) -> ExtractedArticle` : blocs, images candidates et complétude explicite.

- [ ] Écrire T01–T06 : flux vide, JSON, charset, dates absentes/futures, item sans titre/lien, mêmes GUID corrigés, limites, canonical hostile, XML/HTML pathologique, redirections et images.
- [ ] Rouge : exécuter les quatre fichiers prévus `test_source_corpus.py`, `test_discovery.py`, `test_public_transport.py`, `test_article_extraction.py` ; les refus attendus doivent être structurés, pas des erreurs de fixture.
- [ ] Extraire le transport vers l'infrastructure, en conservant les façades et tests Radio qui les patchent. Paramétrer l'agent utilisateur et la politique robots ; ne pas relâcher les validations ni changer le protocole de veille des pages.
- [ ] Introduire le parseur normalisé et l'adaptateur JSON Feed explicite ; l'algorithme HTML inspecte des formes déclarées, jamais un crawl illimité. Les règles Radio de publicité et coupe restent dans son adaptateur.
- [ ] Vert : suites News ci-dessus + `tests/unit/domains/radio/test_newsroom_*.py`, `test_articles.py`, `tests/unit/infrastructure/utils/test_pinned*.py`, `test_bounded_read.py`, `tests/unit/infrastructure/scheduler/test_page_reading.py` (nommer les fichiers explicitement dans le shell).
- [ ] Revue de frontières : aucune dépendance d'infrastructure vers Radio/agents, aucun nouvel import transitive non déclaré, aucune copie de validation DNS. Tests de croissance sur entrées hostiles et références aux mêmes primitives.

## L2 — Persistance, configuration, autorisation et cycle de vie

**But :** un modèle durable et privé avant toute collecte. Dépendance : L1.

**Créer :** `domains/news/{contracts,models,schemas,repository,preferences,sources_service,topics,errors,lifecycle}.py`, `core/config/news.py`, une migration additive et les tests DB correspondants.

**Modifier :** `core/constants.py`, composition `core/config/__init__.py`, `infrastructure/database/registry.py`, templates d'environnement, `domains/users/{user_data_map,user_data_map_global,account_deletion_service}.py`, `infrastructure/cache/key_families.py`. Pas d'édition de `AGENTS.md`.

**Interfaces produites :**

- `NewsRepository(db: AsyncSession)` : requêtes propriétaires et transitions atomiques ; hérite du repository de base.
- `save_preferences(owner: UUID, patch: NewsPreferencesPatch, *, expected_version: int) -> NewsPreferencesView`.
- `subscribe_source(owner: UUID, discovery: DiscoveryReceipt, *, command_id: UUID) -> NewsSourceView`.
- `apply_article_batch(source: SourceClaim, batch: ParsedFeed) -> IngestionReceipt` : items/révisions/validators dans une seule transaction.
- `save_article(owner: UUID, ref: NewsArticleRef) -> SavedArticleView` : copie sous verrou et limites ; idempotente.

- [ ] Écrire T07/T08/T09/T18/T27 sur PostgreSQL réel : doublons, corrections, transactions annulées, FK, compte étranger, copier/purger, export, suppression concurrente.
- [ ] Rouge puis migration/modèles : une table et un champ ne sont ajoutés que s'ils ont un producteur, un lecteur et un besoin dans l'analyse. JSONB remplacé, pas muté en place ; `None` SQL correctement configuré.
- [ ] Implémenter les contraintes uniques, index de parcours et dates distinctes. Les copies conservées ne dépendent pas d'un CASCADE de source. Les requêtes d'appartenance couvrent aussi les références de résultats et jobs.
- [ ] Pour l'adresse privée chiffrée, comparer les adresses normalisées sous le verrou propriétaire ; ne pas indexer le ciphertext comme identité. Prouver deux créations et deux modifications concurrentes, sans dépendance au registre d'ingestion Health/SMS.
- [ ] Déclarer toutes les tables et familles de cache ; reset du chat conserve News, suppression du compte purge son contenu. Les jobs devenus sans propriétaire ne peuvent publier. Les reçus d'appels ne contiennent que des faits financiers, gardent compte/classe immuables et un lien de job `SET NULL`, sans FK compte CASCADE : classement `OPERATIONAL_RETAINED` justifié, purge des reçus fermés à l'horizon opérationnel, aucun TTL sur une issue inconnue. Le ledger natif conserve sa propre classification.
- [ ] Vert : `python -m pytest tests/integration/domains/news/test_storage.py tests/integration/domains/news/test_news_lifecycle.py --no-cov`, sur bases jetables explicitement configurées.
- [ ] Exécuter `task db:migrate:replay-check` et les gardes de modèles/données personnelles. Downgrade revu comme procédure, jamais lancé sur la base de développement personnelle.

## L3 — Travaux durables, collecte et admission financière

**But :** un scheduler fiable et une seule génération admise par opération. Dépendance : L2.

**Créer :** `domains/news/{jobs_repository,job_state,collection,admission,budget,pricing,runner}.py`, `infrastructure/startup/scheduler_news.py`, `infrastructure/scheduler/{news,news_accounting}.py`, tests unitaires/DB/multi-process. Le module de composition comptable en infrastructure évite un import du scheduler par le domaine.

**Modifier :** `infrastructure/startup/schedulers.py`, configuration/constants News, règles de shutdown nécessaires, métriques et leurs panels dans le même lot. Extraire seulement le calcul pur de `proactive_discussions/finance_permit.py` vers `infrastructure/llm/cost_bounds.py`, en conservant le wrapper et la politique Discussions ; pas de changement de politique Writing ni de leurs tables.

**Interfaces produites :**

- `request_job(owner: UUID | None, request: NewsJobRequest) -> NewsJobReceipt` : empreinte complète, reçu idempotent.
- `claim_due_jobs(*, now: datetime, limit: int, worker_id: str) -> tuple[NewsJobClaim, ...]` : token et génération durables.
- `settle_job(claim: NewsJobClaim, outcome: NewsJobOutcome) -> bool` : publication refusée au propriétaire périmé.
- `admit_plan(owner: UUID, request: NewsJobRequest, plan: NewsCallPlan) -> NewsJobReceipt` : commande + toutes les bornes d'appels dans une transaction ; aucun modèle si le plan entier ne tient pas.
- `mark_call_dispatched(claim: NewsJobClaim, call_id: UUID) -> NewsCallPermit` : autorité, plafonds et date revalidés, marque commitée avant le réseau.
- `reconcile_call(call_id: UUID, native_batch_id: UUID) -> NewsCallReceipt` : lit le reçu natif appliqué et remplace la borne par le réel une seule fois, indépendamment du fence de publication.
- `collect_due_news(*, now: datetime) -> NewsPassReport` : aucune session pendant fetch, aucune génération dans ce passage.

- [ ] Écrire T09–T11/T14/T15/T26 : deux workers, pause/suppression, reprise de lecture, échec après commit, 429/Retry-After, changement de jour, prix inconnu, plafond simultané et Redis absent.
- [ ] Rouge : `python -m pytest tests/unit/domains/news/test_job_state.py tests/integration/domains/news/test_job_ownership.py tests/integration/domains/news/test_budget.py --no-cov`.
- [ ] Implémenter claims conditionnels et ordre de verrouillage constant : `hold_owner_lock` d'instance News, puis compte ; aucune session autour du réseau. Les workers récupèrent seulement les travaux dont la politique permet une reprise ; une génération envoyée n'est pas récupérable sur sa seule ancienneté.
- [ ] Créer seulement les deux tables de travaux/appels. Agréger directement leurs faits financiers, avec index du jour et index partiel des réservations ouvertes. Agréger coût reçu du jour et toutes les réservations encore ouvertes, même antérieures au jour courant. Une borne n'est jamais perdue à minuit ni à la suppression du job. Réadmettre les unités non envoyées après changement de jour/prix/plafond ; une réduction de budget peut différer le reste d'un plan, jamais provoquer un envoi hors plafond.
- [ ] Prouver admission totale, sous-plafonds 50 %/10 % lus depuis settings, une seule unité active par compte et concurrence d'instance entre processus. Planifier un lot par compte prêt et par passage (`last_served_at`, ID) ; un seul job automatique ouvert par compte/fonction, sélection suivante dérivée du corpus courant.
- [ ] Extraire l'arithmétique pure avec paramètres explicites ; oracle d'équivalence sur les 144 cas archivés, puis contre-exemple cache long. Discussions garde son comportement ; News choisit le multiplicateur applicable maximal, son snapshot et la réserve de sortie réelle. Une absence de prix refuse l'admission.
- [ ] Utiliser `single_async_attempt`, vérifier le journal d'envois du faux fournisseur : aucun retry SDK. Une reprise certaine non envoyée suit la politique centrale avec tentative/reçu séparés ; une issue inconnue reste engagée et ne repart pas seule.
- [ ] Composer la comptabilité native en infrastructure : tracker sans auto-commit/second collecteur, `record_node_tokens` et `freeze_usage`, puis `UsageBatchRepository.accept` + lien du reçu News dans une transaction courte. Après commit, ingestion par `recover_usage_batch` existant ; le sweeper natif assure la reprise. Réconcilier News seulement avec `applied_at` observé. Un crash entre chaque étape est éprouvé sans rappeler le fournisseur.
- [ ] Tester reçu natif dupliqué, conflit de payload, rollback, commit dont l'accusé est perdu, deux reprises concurrentes, annulation et suppression du compte. Garder la borne tant que l'usage n'est pas rapproché. Le ledger conserve ses règles natives de date et de rétention ; aucune ligne de facturation n'est liée par CASCADE à News.
- [ ] Enregistrer les tâches avant le démarrage du leader ; jitter, capacité au moment du tick, house-keeping indépendant de l'activation.
- [ ] Vert avec une seconde connexion/processus réel pour la concurrence et observation `pg_stat_activity` pendant un fetch bloqué : aucune transaction applicative maintenue.
- [ ] Prouver l'arrêt propre des clients/tasks. Aucun warning de ressource, coroutine perdue ou stderr après résumé accepté.

## L4 — Traduction obligatoire, versions et comptabilité

**But :** tout texte exposé par News respecte sa langue cible sans faux succès. Dépendance : L3.

**Créer :** `domains/news/translation/{planning,service,schemas,validation}.py`, `domains/news/{accounting,consultations,decisions}.py`, prompts `news_translation_*.txt` sous `agents/prompts/v1/`.

**Modifier :** registre des slots dans `domains/llm_config/constants.py` et ses contrats typés effectivement utilisés, `PromptName` dans le loader, `LLM_SPEND_ROADS`, `decision_filers`, surfaces/lecteurs de consultation et labels. Une migration de slot préserve les overrides administrateur ; pas de fournisseur imposé.

**Interfaces produites :**

- `ensure_translation(context: NewsReadContext, ref: NewsContentRef, *, part: TranslationPart, command_id: UUID) -> NewsJobReceipt`.
- `plan_translation(blocks: Sequence[NewsBlock], config: EffectiveTranslationConfig) -> TranslationPlan` : tous les blocs couverts, fenêtres compatibles avec entrée/schéma/sortie.
- `read_translation(owner: UUID, ref: NewsContentRef, target: Language, *, part: TranslationPart) -> NewsLocaleView` : lecture seule, autorisée et sous portée du compte ; aucun original dans les champs traduits.

- [ ] Écrire T04/T12–T16 : langue source hors six, multilingue, cible zh-CN, sortie tronquée, bloc absent/répété, correction pendant génération, absence de prix, quota, cache et changement de langue.
- [ ] Rouge : `python -m pytest tests/unit/domains/news/test_news_translation.py tests/integration/domains/news/test_translation_jobs.py --no-cov`.
- [ ] Implémenter la porte LLM native avec `OutputSchema`, propriété explicite du compte, fenêtre du slot et prompt stable avant contexte volatile. Traduction fidèle ; pas d'usage de `short_answer_config` sur un corps long.
- [ ] Extraire sans modèle puis planifier tous les blocs d'un corps avant l'admission. Afficher coût maximal/refus si le plan ne tient pas ; une configuration ne permettant aucune unité est signalée. Ne jamais raccourcir le texte pour faire tenir le budget. La première page peut être préparée sur demande interactive ; le dashboard reste passif.
- [ ] Valider couverture structurelle et références, refuser une sortie inexploitable. Les contrôles linguistiques/numériques sont mesurés sur corpus, sans prétendre qu'une expression régulière prouve la fidélité sémantique.
- [ ] Publier atomiquement les traductions ; réutiliser les métadonnées/corps validés du même compte, quelle que soit sa surface. Deux comptes aux mêmes textes ont des résultats/commandes distincts. Un cache indisponible ne crée pas une deuxième opération payante du même compte.
- [ ] Comptabiliser succès, refus payé, annulation et issue inconnue ; fichier de décision seulement si un appel a été envoyé. Lecture d'un résultat conservé = aucun nouveau coût.
- [ ] Vert : tests ci-dessus et gardes `test_output_schema_census_guard`, `test_llm_spend_road_completeness`, `test_every_spend_site_is_bounded`, `test_usage_guard_at_every_chokepoint`, `test_decision_filers_guard`, plus cycles rapides xdist et couverture séquentielle lorsque les tâches de fond sont modifiées.

## L5 — API du flux, recherche, état lu et archives

**But :** exposer la projection unique sans génération dans les GET. Dépendance : L4.

**Créer :** `domains/news/{router,read_router,queries,projection,article_service,saved_service,cursors,events}.py` et les tests HTTP/DB.

**Modifier :** `api/v1/routes.py`, registre de capacités et `domains/system_settings/models.py`, app-config, invalidation adressée existante et son vocabulaire typé. Séparer routes d'acte et routes d'archives pour préserver les données quand la capacité est coupée.

**Interfaces produites :**

- `read_news_page(owner: UUID, query: NewsQuery, *, language: Language) -> NewsPage`.
- `read_news_article(owner: UUID, ref: NewsArticleRef | UUID, *, language: Language) -> NewsArticleView`.
- `set_article_state(owner: UUID, article: UUID, patch: NewsStatePatch, *, expected_version: int) -> NewsStateView`.
- `read_news_preview(owner: UUID, *, language: Language, limit: int) -> NewsData` : locale uniquement, le dashboard et les outils la consomment.

- [ ] Écrire T17–T19/T22/T27 : filtres combinés, chiffres exacts, pagination entre insertions/corrections, chinois, wildcard, source en pause, ancien cache, article non autorisé, suppression de compte.
- [ ] Rouge : `python -m pytest tests/integration/domains/news/test_api.py tests/integration/domains/news/test_queries.py --no-cov`.
- [ ] Implémenter une requête filtrée commune pour page/total/facettes ; pagination sur ordre total et génération de sélection. Mesurer les plans SQL sur volume de cible, pas seulement 20 fixtures.
- [ ] Brancher reçus idempotents, conflits 409, limites et erreurs traduites. Aucun GET d'article, de source ou de flux ne déclenche collecte/modèle.
- [ ] Publication d'invalidation après commit, sans payload privé ; les anciennes réponses ne réparent jamais un état plus récent.
- [ ] Vert : tests API/DB et partition des capacités, routes montées, schémas OpenAPI, exports. Couper la collecte laisse lire/supprimer les archives.

## L6 — Réglages News et navigation

**But :** un premier parcours utilisable pour configurer ses sources. Dépendance : L5.

**Créer :** `apps/web/src/types/news.ts`, `hooks/{useNewsPreferences,useNewsSources,useNewsJobs}.ts`, `components/news/settings/{NewsSettings,NewsSources,NewsTopics,NewsFrequency,NewsAIOptions}.tsx`, `lib/news/{availability,errors,url-state}.ts`.

**Modifier :** `lib/{settings-sections,settings-search,settings-section-icons,dashboard-nav}.ts`, `components/settings/settings-section-registry.tsx`, `components/dashboard/offered-destinations.ts`, `types/app-config.ts`, locales et contrats de raccourcis impactés.

**Interfaces produites :** hooks typés retournant `data/loading/refreshing/error/refetch`, mutations avec `expected_version`, jobs suivis seulement quand utiles. `newsSettingsHref(lng)` et parseur de destination canoniques, pas plusieurs assembleurs de liens.

- [ ] Écrire T20/T21/T22 : ajout par preview, plusieurs flux, vide valide, source incompatible, save conflict, quota et pause ; mêmes scénarios en vue téléphone et grand écran.
- [ ] Rouge : tests prévus `NewsSettings.test.tsx`, `NewsSources.test.tsx`, `useNewsJobs.test.tsx`, via `task test:frontend -- <fichiers>`.
- [ ] Construire avec `SettingsSection`, champs natifs, `RowActions`, `SectionToolbar`, busy des primitives, messages localisés. Traduction obligatoire expliquée à côté des enrichissements facultatifs, pas un interrupteur ambigu « toute l'IA ».
- [ ] Insérer la destination News et la section de réglages de façon déclarative ; chargement paresseux. Ne pas déplacer arbitrairement d'autres destinations pour faire entrer le dock.
- [ ] Vert : tests ciblés, noms accessibles FR/EN et parité des six langues. Parcours navigateur de création/échec/réessai/focus sur données contrôlées.
- [ ] Examiner l'image à 320/390 px et au voisinage du breakpoint du dock ; si le dock ne tient pas, appliquer la mécanique de menu existante et prouver le résultat avant de fermer le lot.

## L7 — Flux et lecteur responsive

**But :** livrer le cœur de consultation, illustré et stable. Dépendance : L6.

**Créer :** routes `app/[lng]/dashboard/news/page.tsx`, `news/[articleId]/page.tsx`, `components/news/{NewsPage,NewsToolbar,NewsFeed,NewsArticleCard,NewsReader,NewsReadingState,NewsSavedView}.tsx`, hooks `useNewsFeed`/`useNewsArticle`, modules de rendu sûrs et tests.

**Créer côté API si média stocké :** `domains/news/{images,image_router}.py`, déclaration de stockage/montages/purge, tests de proxy. Réutiliser la porte réseau commune et les encodeurs existants lorsque leurs limites correspondent.

**Interfaces produites :** `NewsArticleCard` consomme un aperçu traduit, `NewsReader` un `NewsArticleView` ; événements utilisateur explicites, jamais de fetch fournisseur côté React. Les liens de lecture portent l'identité, pas du texte de source dans l'URL.

- [ ] Écrire T20/T21/T25/T28 : états vides distincts, article sans image, image portrait, titre long, changement de langue, retour navigateur, traductions différées/échouées, nouveaux items, non-lu volontaire.
- [ ] Rouge : `task test:frontend -- src/components/news/__tests__/NewsFeed.test.tsx src/components/news/__tests__/NewsReader.test.tsx` ; e2e `news-reading.spec.ts` sur API contrôlée.
- [ ] Implémenter depuis la vue 390×844, puis élargir. Filtres repliés, aucun défilement horizontal de commandes, premier contenu présent dans le premier écran. Illustré et compact ont le même contrat d'interaction.
- [ ] Rendre uniquement des blocs sûrs ; proxy images avec cache propriétaire/portée, limites et no-referrer. Ne pas modifier CSP pour autoriser des hôtes arbitraires.
- [ ] Ouvrir/rejoindre le job de traduction avec une commande stable ; polling borné, annulation de transport à démontage, pas de régénération lors du remontage.
- [ ] Vert et preuves visuelles sur titres représentatifs, six langues, thèmes, polices larges, zoom et touch. Une capture ne remplace pas l'oracle DOM de débordement/hauteur/focus.

## L8 — Carte News du dashboard

**But :** satisfaire explicitement R09 sans coût implicite. Dépendance : L7 ; consomme `read_news_preview` de L5.

**Créer :** `domains/briefing/news_card.py`, `components/dashboard/cards/NewsCard.tsx`, schémas News de briefing si module distinct, tests backend/frontend/e2e.

**Modifier :** `briefing/{constants,schemas,service,preferences,prompt_cards,consultations}.py` selon les propriétaires réellement sollicités ; `types/briefing.ts`, `TodayBriefing.tsx`, `briefing-card-icons.ts`, réglages de grille, `lib/briefing-setup.ts`, locales, invalidation News→briefing.

**Interface :** `fetch_news(*, user_id: UUID, language: str) -> NewsData`, sans lecture réseau ni modèle. `NewsCard` accepte une section absente d'un ancien cache sans casser ses voisins.

- [ ] Écrire T23/T24 : zéro fetch externe et zéro modèle dans initial/section/refresh ; carte cachée = zéro lecture News ; compteur exact au-delà de trois lignes ; initialisation, partiel, pause et locale obsolète.
- [ ] Rouge : `python -m pytest tests/unit/domains/briefing/test_news_card.py tests/unit/domains/briefing/test_preferences.py --no-cov` et `task test:frontend -- src/components/dashboard/cards/__tests__/NewsCard.test.tsx`.
- [ ] Brancher la section dans tout le vocabulaire ; TTL positif, invalidation après lecture/keep/options/traduction, dernier succès conservé. Ne jamais utiliser un TTL comme source de vérité pour le compteur.
- [ ] Ajouter à `SECTIONS_NOT_SUMMARISED` et vérifier seuil de synthèse cohérent ; l'ouverture du dashboard ne contourne jamais un réglage IA News.
- [ ] Régler les états non configurés : CTA visible « Mes sources » via le mécanisme de setup du dashboard, pas de carte silencieusement absente sans explication.
- [ ] Vert : suites de complétude/progressive, `news-dashboard.spec.ts`, ancien `CardsBundle`, tous masqués, ordre personnalisé, source lente, budget épuisé, double ouverture de dashboard.

## L9 — Aides IA du flux et des articles

**Prérequis ajouté le 2026-12-01 :** fermer l'amendement R08/T32 (origine déjà dans la langue du compte → conservation exacte, sans modèle ni réservation financière), sur les mêmes portes de publication, recherche, dashboard et copie conservée. Le journal porte les preuves et limites du détecteur local.

**But :** enrichissements utiles, contrôlés, attribués. Dépendance : L8 ; réutilise jobs, budgets, traduction, projection.

**Créer :** `domains/news/ai/{door,schemas,digest,topics,grouping,article,comparison,validation}.py`, prompts correspondants, `components/news/{NewsDigest,NewsAIControls,NewsArticleAssist,NewsComparison}.tsx` et hook `useNewsAssist`.

**Modifier :** registre des slots et prompts, capacité `NEWS_AI`/réglage opérateur associé (enrichissements seulement), labels, métriques et documentation des données modèle.

**Interfaces :**

- `request_news_assist(context: NewsReadContext, action: NewsAction) -> NewsJobReceipt`.
- `build_digest_plan(owner: UUID, selection: NewsSelectionSnapshot) -> DigestPlan` : sélection/couverture déterministes avant modèle.
- `validate_news_answer(answer: NewsAIAnswer, evidence: NewsEvidence) -> AdmittedNewsAnswer` : références exactes et couverture explicite.

- [ ] Écrire T13–T16/T29 : contenu hostile, citation fantôme, faits absents, groupe erroné, toutes les aides coupées, changement de sujet pendant génération, comparaison entre comptes, petit budget et prix manquant.
- [ ] Rouge puis implémenter chaque aide séparément : d'abord résumé/explication, puis questions, comparaison, enfin aides du flux. Pas de LLM pour calculer des comptes, états ou dates.
- [ ] Pour question/comparaison longue, parcourir toutes les fenêtres admises ; si l'enveloppe ne permet pas le périmètre demandé, le refuser ou proposer explicitement un périmètre réduit avant envoi, jamais prétendre avoir tout lu.
- [ ] Résultats personnels chiffrés, caches correctement portés et invalidés ; coût actuel distingué de résultat conservé. Aucun contenu envoyé à des sources supplémentaires sans nouvelle action explicite.
- [ ] Vert : suites hermétiques, non-régression des quotas/registre, corpus fournisseur autorisé puis évaluation humaine des six sorties. Un test de schéma vert ne ferme pas la fidélité d'une traduction ni la qualité d'une synthèse.

## L10 — Outils de l'assistant, sémantique native et traçabilité

**But :** rendre le corpus consultable par LIA sans doubler le système. Dépendance : L9.

**Créer :** `domains/agents/tools/news_tools.py`, manifestes et schémas News dans les propriétaires du registre, contexte `news` typé, renderer `news_article_card.py` et tests.

**Modifier :** `DOMAIN_REGISTRY`, type `NEWS_ARTICLE`, registry de contextes et lecteurs, distribution des manifestes/capacités, déclarations de consultations/labels. Lire les contrats natifs courants avant édition : le chantier sémantique du dépôt évolue en parallèle.

**Propriétaires vérifiés à cette date :** `registry/native_call_contracts.py` pour schéma publié/callable, `registry/semantic_inventory.py` pour découverte hors flags, `semantic/registry_integrity.py` pour cohérence des références et rôles ; `media/catalogue_manifests.py` illustre une famille en lecture et son `ContextTypeDefinition`. Déclarer News par ces portes, pas par une table d'annotations parallèle ; tester aussi la famille désactivée.

**Interfaces :** `search_news_tool` consomme `NewsQuery` borné et retourne la page/provenance dans `structured_data` ; `get_news_article_tool` consomme un ID autorisé et la révision, retourne texte prêt ou état explicite. Aucun de ces outils ne configure les sources, ne marque lu ou ne génère en secret.

- [ ] Écrire T30 : Pipeline et ReAct, capacité retirée avant/après binding, source retirée, référence périmée/ambiguë, checkpoint et reprise HITL d'un autre acte du tour, compte étranger.
- [ ] Rouge puis câbler les manifestes, `@track_tool_metrics`, `@rate_limit`, mutation policy `read`, annotations sémantiques et identité de contexte complètes ; ne pas créer un agent LangGraph vide.
- [ ] Prouver le round-trip de tous les champs et la relecture propriétaire ; toute description du prompt correspond au catalogue réellement offert. Aucune ambiguïté avec Wikipedia/Brave.
- [ ] Vert : smoke des tools, gardes de complétude des capacités/contexte, tests réels des deux chemins de réponse ; une erreur retournée reste une erreur selon le prédicat central.

## L11 — Qualification globale, exploitation et documentation

**But :** fermer le projet avec des preuves récentes sur le snapshot livré. Dépendance : L10.

**Fichiers :** document technique News, ADR réservé au moment du travail, entrées des six cartes vivantes, FAQ/guides, runbook, dashboards/alertes, index et surfaces utilisateur concernées. Mise à jour du journal après chaque commande réelle, sans recycler les nombres de ce cadrage.

- [ ] Vérifier la traçabilité R01–R14 → lots → T01–T31 ; aucune fonction proposée comme V1 laissée sans route, composant ou oracle.
- [ ] Exécuter `task lint`, `task test:backend:unit:fast`, `task test:backend:unit:coverage`, suites d'intégration ciblées, `task test:frontend`, `task test:frontend:coverage`, E2E News et régressions Radio/page-watch/dashboard/settings/navigation.
- [ ] Pour migrations et nouveaux types/générés : `task db:migrate:replay-check`, lint frontend non incrémental via sa task, installation figée propre et build Docker sans cache selon workflow de production. Aucun `pnpm dev/build` hôte comme preuve runtime.
- [ ] Effectuer charge multi-comptes, réseau lent, interruptions/relances et mesures de connexions ; les limites proposées au cadrage sont ajustées seulement à partir de ces mesures et republiées à l'utilisateur.
- [ ] Jouer Chromium, Firefox, WebKit ; 320/390/768 px, voisinage du dock, 1280/1920 px, 200/400 % ; clavier, contraste, au moins une passe lecteur d'écran, et devices physiques selon disponibilité. Distinguer émulation, WebKit et véritable Safari/iPhone.
- [ ] Mesurer le corpus de traduction/fournisseurs autorisé : aucune promesse globale de fidélité sans inspection humaine. Les sites sans flux doivent être réellement représentés.
- [ ] Vérifier arrêt propre et absence d'effets après suppression, puis procédure de rollback par coupure de capacité conservant archives/ledger.
- [ ] Rédiger et éprouver le runbook des reçus incertains : rapprochement d'usage vérifié ou preuve de non-envoi/non-facturation ; aucun déblocage sur timeout seul. Une nouvelle demande explicite garde le lien à l'ancienne, annonce son engagement supplémentaire et respecte encore les plafonds.
- [ ] Vérifier documentation et cartes vivantes. Si lint docs ne voit pas un nouveau fichier non indexé mais que son preview est correct, consigner le diagnostic et laisser les opérations Git à la personne.
- [ ] Revue adversariale inline de chaque fichier touché et chaque chemin d'échec. `task ci:fast` sera requis avant un push demandé ; aucune publication ni opération Git n'est effectuée par ce plan.

## Ordre et conditions d'arrêt

Ordre : **L0 → L1 → L2 → L3 → L4 → L5 → L6 → L7 → L8 → L9 → L10 → L11**. Le lot L8 est obligatoire, pas une option de fin de projet.

Chaque lot se termine par un livrable testable et une revue, sans obligation de commit. Une défaillance de l'environnement ou un défaut préexistant est distingué d'une régression par reproduction contrôlée ; aucun test global rouge n'est déclaré vert sur la base d'un sous-ensemble. Un drift concurrent oblige à requalifier le périmètre atteint, pas à réécrire les changements d'autrui.

Les points d'arrêt légitimes sont concrets : impossibilité d'extraire un type de source annoncé, absence de preuve sur une réservation, violation de non-régression Radio/page-watch, échec de la fidélité linguistique, ou rejet visuel du parcours. Ils produisent une décision de correction/révision documentée. Aucun développement ne doit commencer à partir d'une simple formulation « gérer les cas limites » sans l'oracle déjà précisé ci-dessus et dans la matrice de validation.
