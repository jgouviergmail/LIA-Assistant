# Stream — plan d'implémentation TDD

> **Exécution autorisée le 01/12 :** tous les lots, en TDD et strictement inline,
> sans sous-agent ni opération Git. Chaque lot se ferme après sa revue adversariale et
> ses vérifications. Le [journal d'implémentation](2026-12-01-media-stream-implementation.md)
> distingue les travaux exécutés des expériences préparatoires.

**Goal :** ajouter Stream comme troisième onglet de Media, avec films et séries vérifiés
par plateforme/pays, listes Cinema et Stream indépendantes et aides IA explicites.

**Architecture :** services Media communs, client TMDB existant, catalogue régional construit
à la demande sous lease Redis, liste personnelle typée en PostgreSQL. Wrappers film/série
distincts pour les contextes de l'assistant ; présentation et comptabilité Media réutilisées.

**Tech stack :** dépendances déjà installées dans LIA : FastAPI/Pydantic, SQLAlchemy/Alembic,
Redis, Next.js/React, react-i18next, pytest, Vitest et Playwright. L9 ajoute directement
`@noble/hashes` épinglé à 2.4.0 : SHA-256 portable pour les installations HTTP ordinaires,
où WebCrypto `subtle` est absent. Le diff du lockfile et la preuve HTTP sont conservés.

**Spec :** [analyse et contrats](2026-11-30-media-stream-analysis.md).
**État initial mesuré :** [journal](2026-11-30-media-stream-evidence.md).
**Révision du 01/12 :** [trois contrats fermés et preuves isolées](2026-12-01-media-stream-closure.md).
Les expériences préparatoires ne constituent pas une implémentation du produit.

## Contraintes globales

- L'analyse initiale n'a modifié aucun code produit ; l'implémentation est désormais autorisée.
- À l'exécution : conserver les modifications concurrentes ; ne pas créer de branche,
  worktree, commit, stage ou push. Les gates qui lisent l'index ne justifient pas de Git.
- Pas d'IA sur les lectures ; double plafond et comptabilité native pour les clics IA.
- Aucun nouvel état de LangGraph, aucun identifiant série dans un contexte film.
- Trois heures au plus depuis l'observation, jamais depuis sa copie ; données périmées explicitement
  datées ; aucune offre payante tierce dans une sélection gratuite.
- Six langues et primitives UI existantes ; frontend `zh`, backend `zh-CN`.
- Constantes/configuration centralisées, types précis, `Field(description=...)`, prompts
  versionnés. Pas d'`Any` supplémentaire, de suppressions de règles ou de baseline relevée.
- Les nouveaux modules restent sous le plafond SLOC et la limite de complexité du dépôt.
  Une extraction réduit une responsabilité, pas seulement la mesure d'une violation.
- Les tests réseau réels TMDB restent une qualification explicite datée. Les tests CI sont
  hermétiques et inconditionnels ; aucune clé fournisseur manquante ne les fait disparaître.

## Points de revue prioritaires

1. Une série et un film de même ID doivent pouvoir être gardés et supprimés indépendamment
   — L1/L4/L6/L8, cas `same_numeric_id`.
2. Une œuvre gratuite France.tv et payante ailleurs ne doit jamais prouver un abonnement
   France.tv — L1/L2, fixture réelle 99288.
3. Un ancien constructeur réveillé après reprise ne doit publier ni effacer le travail du
   nouveau — L3, deux acteurs Redis et fencing.
4. Changer de pays pendant une fiche ou une écriture ne doit pas appliquer une ancienne
   disponibilité au nouveau pays ni perdre le souhait « À voir » — L6/L7.
5. Fermer puis rouvrir pendant un appel IA n'autorise aucun rejeu automatique payé — L9,
   identité de demande, résultat inconnu et comptabilité sur cancellation.
6. Reconstruire avec une offre de 2 h 59 min 59 s laisse une seconde de fraîcheur — L2/L3/L6.
7. Plusieurs pays/langues, un catalogue lent et une perte Redis restent sous une même
   admission de fond — L3 ; une reprise observe la quarantaine avant tout nouvel envoi.
8. Effacer Redis et redémarrer les workers ne réautorise jamais un geste IA déjà admis en
   PostgreSQL — L9 ; un ancien client sans ID ne passe pas sous cette protection.

## Organisation des fichiers et interfaces communes

Les chemins relatifs de cette section sont relatifs à la racine du dépôt. Les fichiers
marqués **nouveaux** sont des destinations proposées, pas des fichiers existants.

| Ensemble | Fichiers et responsabilité |
|---|---|
| Types partagés | **Nouveau** `apps/api/src/domains/media/works.py` : `WorkKind`, `WorkRef`, `WorkSnapshot`, identité ; pas de client réseau. |
| Stream pur | **Nouveaux** `apps/api/src/domains/media/stream_platforms.py`, `stream_models.py`, `stream_selection.py` : registre, modèles de lecture, règles d'admission/classement. |
| Fournisseur | **Nouveaux** `tmdb_cache.py`, `stream_offers.py`, `stream_details.py` dans le même domaine ; extractions utiles depuis `cinema_service.py`/`cinema.py`, maintien des façades cinéma. |
| Construction | **Nouveaux** `stream_build.py`, `stream_cache.py`, `stream_service.py`, `stream_admission.py` : collecte, publication/lease, lecture et admission globale. Le client TMDB reçoit un protocole d'admission par tentative ; aucun import du domaine Media dans le client. |
| HTTP | **Nouveaux** `stream_schemas.py`, `stream_router.py`, `worklist_router.py` ; `router.py` monte les sous-routeurs sous Media. |
| Persistance | Modifier `models.py`, `watchlist.py`, `preferences.py`, `schemas.py` ; nouvelle révision Alembic issue de la tête réelle au moment du travail. |
| Assistant | **Nouveaux** `agents/media/stream_manifests.py`, `series_payloads.py`, `tools/media_stream_tools.py`, `tools/media_series_tools.py`, `display/components/series_card.py`. Étendre les registres existants, pas créer une taxonomie parallèle. |
| Web | **Nouveaux** `types/media-stream.ts`, `hooks/useMediaStream.ts`, `components/media/StreamPanel.tsx`, `StreamWorkCard.tsx`, `StreamWorkDialog.tsx`, `MediaWatchlistProvider.tsx`. Faire évoluer les façades/hooks film sans réécrire TV. |
| IA | Modifier Media `ai/{schemas,answers,works,facts,search,tonight,door,llm}.py` et leurs prompts ; **nouveaux** `ai/request_models.py`, `ai/request_repository.py`, `ai/requests.py` pour le reçu durable. Enregistrer le modèle, créer une migration distincte de la liste L4 et ajouter la lecture d'issue au routeur Media. |

Types communs produits par L1 :

```python
WorkKind = Literal["movie", "tv"]
WorkRef(kind: WorkKind, tmdb_id: int)
WorkSnapshot(ref: WorkRef, title: str, original_title: str | None,
             release_date: date | None, poster_path: str | None)
StreamQuery(country: str, language: Language, view: StreamView,
            kind: WorkKind | None, platform: PlatformKey | None,
            genres: tuple[GenreRef, ...], origin: CinemaOrigin | None)
GenreRef(kind: WorkKind, tmdb_id: int)
StreamView = Literal["all", "recent", "best_rated", "gems"]
```

`watchlist` est un mode d'UI servi par la liste personnelle, pas une vue de Discover.
`StreamWork`, `Availability`, `StreamSnapshot`, `StreamPage`, `StreamRead`, `WorkDetail` et
`StreamSearchResult` matérialisent les champs et états de l'analyse §4.1. Les tuples modèles
internes sont immuables ; les schémas HTTP sont des modèles séparés. Les paramètres pays et
langue n'ont pas de défaut FR implicite.

Ordre : **L1 → L2 → L3 → L4 → L5 → L6 → L7 → L8 → L9 → L10 → L11**.
Ce séquencement évite de livrer une UI branchée sur des interfaces encore indécises. Chaque
lot a sa preuve propre ; les portes de production ne sont annoncées prêtes qu'après L11.

## L1 — Identité, plateformes et règles pures

**Fichiers :** nouveaux `works.py`, `stream_platforms.py`, `stream_models.py`,
`stream_selection.py` ; modifier `core/constants.py`, `core/config/media.py` et les templates
d'environnement pertinents. Tests : `tests/unit/domains/media/test_stream_contracts.py`,
`test_stream_platforms.py`, `test_stream_selection.py` dans `apps/api`.

**Interfaces produites :**

```python
platform_ids(platform: PlatformKey, country: str) -> frozenset[int]
admitted_platforms(ref: WorkRef, availability: Availability) -> tuple[PlatformOffer, ...]
recent_start(today: date, months: int) -> date
select_stream(query: StreamQuery, snapshot: StreamSnapshot, *, today: date) -> StreamSelection
```

- [x] Écrire les tests rouges : `same_numeric_id`, variantes de marque fusionnées, Prime 9
  en GB/DE/US, 119 en FR/ES/IT, France236 admis sans entrée de référentiel ; `rent`/`buy` et
  Amazon Channels exclus ; abonnement avec publicité distinct de gratuit ; genres typés.
- [x] Écrire les oracles de calendrier et de classement : 2026-08-31 moins 18 mois donne
  2025-02-28 ; 2025-08-31 donne 2024-02-29 ; égalités départagées par identité ; pas de durée
  inventée, bool exclu des identifiants, notes non finies refusées.
- [x] Constater les échecs comportementaux, puis implémenter les fonctions pures et le registre
  complet. Extraire la règle pépites de Cinema avec un type/protocole précis et des bornes
  injectées ; prouver que son résultat Cinema ne change pas.
- [x] Déclarer les réglages nouveaux : candidats/cohorte 8 (1–20), fenêtre récente 18 mois
  (1–60), minimum de votes 200 (≥1). Pour la coordination, appliquer la table de paramètres
  de la clôture du 01/12 : une autorité de fond d'instance, jamais une borne par worker.
  Valider constructeurs ≤ places HTTP, durées positives et lease > borne murale de tentative.
  Durée active maximale 180 s, refresh explicite au plus toutes les 300 s, rétention datée 24 h.
  Fraîcheur et TTL fiche/référentiels réutilisent leurs constantes propriétaires. Les réglages
  IA de temps restent exclusivement ceux des slots. Valeurs relues par code, schémas et prompts.
- [x] Vert : lancer les trois nouveaux modules TU et les TU Cinema existants. Aucun ordre
  dépendant d'un set, aucune classification d'offre par nom de fournisseur.

## L2 — Portes TMDB, offres vérifiées et fiches

**Fichiers :** `tmdb_cache.py`, `stream_offers.py`, `stream_details.py` nouveaux ; modifier
`cinema.py`, `cinema_service.py`, `connectors/clients/tmdb_client.py` et la classification des
métriques d'endpoints si nécessaire. Tests : `test_stream_offers.py`, `test_stream_details.py`,
`test_tmdb_cache.py` sous les TU Media ; conserver `test_tmdb_client.py`.

**Interfaces produites :**

```python
read_availability(ref: WorkRef, *, country: str) -> Availability  # async
read_work_detail(ref: WorkRef, *, country: str, language: Language) -> WorkDetail | None  # async
search_stream_titles(text: str, *, query: StreamQuery, limit: int) -> StreamSearchResult  # async
read_stream_origins(works: Sequence[StreamWork]) -> OriginRead  # async
```

- [x] Capturer des fixtures publiques minimales depuis les preuves, sans clé, ni requête
  privée : France236/99288 gratuit + autres abonnements ; CN vide ; absence de classification
  FR ; `episode_run_time=[]` avec dernier épisode connu ; trailer uniquement non officiel.
- [x] Rouge : le contre-exemple Discover ne valide pas `236/flatrate` ; un `200` malformé
  est unreadable, `results={}` valide est une absence d'offre ; 404 détail distingue œuvre
  inexistante et source indisponible ; une liste entièrement invalide n'est pas « vide réussi ».
- [x] Extraire le cache de petits objets utilisé par Cinema en conservant exactement sa
  façade. Contrôler la disponibilité du connecteur avant le hit. Séparer cache d'offres et
  cache de métadonnées ; aucune disponibilité mise en cache pour la durée d'une fiche.
- [x] Rouge → vert sur `Observation`/projection : observation proche de trois heures,
  reconstruction, cache multilingue et sérialisation ne changent pas son échéance ; égalité
  périmée, offre vide vérifiée, date future/intervalle incohérent refusés. `fresh_until` est le
  minimum des dépendances, `published_at` ne le remplace pas. Revalider les seules dépendances
  expirées ; panne et réponse retardée ne rajeunissent ni n'écrasent une observation récente.
  Le CAS doit être prouvé sur Redis, pas seulement par l'ordre des mocks. Faire échouer le
  mutant qui remet trois heures à la publication ; reprendre les 120 combinaisons du banc.
- [x] Ajouter `/tv/{id}` avec credits/videos/content_ratings/translations ; film par la porte
  film existante. Paramètre de politique trailer explicite : Stream exige official, Cinema
  conserve son comportement actuel. Durée série absente reste absente ; langue du synopsis
  transportée jusque dans l'UI. Images/logos passent par le proxy existant.
- [x] Implémenter la recherche explicite : `/search/movie` et/ou `/search/tv`, une page par
  type, dédup puis vérification des offres, plafond/coupure publiés ; aucune requête modèle.
  Les résultats peuvent expliquer « trouvé, aucune offre suivie vérifiée » sans prétendre
  à une indisponibilité mondiale. Recherche non utilisée pour fabriquer des recommandations.
- [x] Origines : utiliser celles présentes sur les séries et la porte `read_film_origins`
  pour les films, seulement à la demande du filtre ; `OriginRead` porte la correspondance
  typée et le nombre exact non lu. Rouge : langue originale différente du pays, cache chaud,
  erreur d'un détail et réponse entièrement illisible ; aucune origine devinée.
- [x] Vert : erreurs 401/403/429/5xx, Retry-After, timeout, dépassement de corps, annulation
  et fermeture du client, invalidation de langue/pays, lien hors hôte et clé YouTube invalide.
  Vérifier les appels faits, pas seulement des snapshots de payloads.

## L3 — Catalogue borné, préparation et publication atomique

**Fichiers :** nouveaux `stream_build.py`, `stream_cache.py`, `stream_service.py`, `stream_admission.py` ; modifier
`infrastructure/cache/key_families.py`, `metrics_media.py` et le dashboard Media consommateur.
Tests TU : `test_stream_build.py`, `test_stream_cache.py`, `test_stream_service.py` ; intégration
`tests/integration/domains/media/test_stream_cache.py` avec Redis explicitement jetable.
Ajouter `test_stream_admission.py` dans les suites unitaires et d'intégration Media.
Le protocole de tentative se déclare dans `connectors/clients/tmdb_client.py`, où `_send`
l'appelle immédiatement avant chaque transport ; Media fournit son implémentation par injection.

**Interfaces consommées :** L1 et `read_availability` de L2.
**Interfaces produites :**

```python
build_stream_snapshot(*, country: str, language: Language, now: datetime) -> StreamSnapshot  # async
read_stream(query: StreamQuery, *, generation: str | None, offset: int, limit: int) -> StreamRead  # async
request_stream_refresh(*, country: str, language: Language) -> BuildState  # async
peek_stream_snapshot(*, country: str, language: Language) -> StreamSnapshot | None  # async, cache only
enqueue_stream_work(key: StreamJobKey) -> AdmissionState  # async; no waiting coroutine per reader
stream_attempt(owner: StreamOwner) -> AsyncContextManager[AttemptPermit]  # async acquisition
```

- [x] Rouge : 32 lectures de cohortes pour huit plateformes/deux types ; maximum par cohorte
  lu depuis settings ; un ID découvert plusieurs fois ne fait qu'une lecture d'offres ;
  fusion complète des plateformes ; huit+ huit vides déclenchent un seul complément par type.
  Un timeout, un payload invalide ou un résultat entièrement rejeté n'est pas un vide de cohorte.
- [x] Fixer les résultats attendus sur les fixtures : 195 candidats à huit par cohorte,
  sept compléments France.tv, 202 identités ; ne pas inscrire ces comptes dans le produit.
  Ajouter un corpus différent pour prouver qu'un catalogue plus petit reste valide.
- [x] Implémenter la collecte avec concurrence bornée et un client possédé ; les échecs
  indépendants sont collectés typiquement, la cancellation annule/attend tous les enfants.
  TTL, dates, version de politique et provenance de cohorte sont dans l'instantané.
- [x] Rouge → vert Redis réel : 36 clés, 20 puis 1 000 lecteurs répétés, quatre acteurs,
  FIFO dédupliquée et bornée, expiration sans réarmement au join, deux travaux actifs,
  quatre appels globaux et partage des places entre travaux. Un catalogue lent ne prend
  pas la part de l'autre. Suivre la matrice de 15 simulations, dont lenteur et retries.
- [x] Compter chaque tentative après le shaper, juste avant le transport. Le permis porte
  une échéance monotone locale : une reprise tardive du coroutine le refuse avant envoi.
  Envelopper le transport ET le corps dans la borne murale TMDB ; libérer après fermeture
  attestée, jamais avant. Une place expirée ne peut héberger un nouveau départ de l'ancien
  acteur. Le timeout HTTP d'inactivité seul et une attente de shaper après permis sont refusés.
- [x] Toutes les collectes de fond (catalogue, origines, lots d'offres de recherche) passent
  cette porte ; tester les retries 429/5xx comme de nouvelles admissions. Le shaper existant
  reste inchangé, sans promesse de réservation d'appels pour Cinema. Aucun SQL autour d'attente.
- [x] État global atomique à TTL : corruption, perte de clé, redémarrage Redis ou restauration
  d'un état d'une ancienne instance imposent époque neuve et quarantaine. Le token d'époque
  neuf est distinct de l'époque attendue fournie par l'acteur. Tester ancien acteur premier
  après effacement, perte d'ack d'acquisition, ancienne libération et publication tardive.
  Une erreur d'autorité n'admet aucun appel ; annuler/attendre les enfants lors de sa perte.
- [x] Un drain serveur enregistré, borné en acteurs/tâches, vide la file à la demande ; il
  reprend sur une prochaine lecture après crash, sans scheduler périodique ni coroutine par
  visiteur. `deferred` porte queue pleine/expirée/admission indisponible et délai de lecture.
  Aucun GET de polling ne réarme un travail expiré ; seul un nouveau geste le redemande.
  L'état de construction par clé, conservé sous TTL avec son identifiant de tentative et
  son issue, distingue cette fin d'une première lecture froide. Son écriture de fin est
  conditionnée à l'owner ; retirer une entrée de file ne doit pas faire oublier son refus.
- [x] Rouge Redis réel : A acquiert, A expire, B acquiert et publie ; A ne peut ni publier
  ni effacer B. Tester perte de heartbeat, publication au même instant que takeover, crash
  avant la bascule, shutdown pendant fetch, panne Redis, vide valide et lecture partielle.
- [x] Implémenter avec `try_claim`/`held_claim`, génération monotone et script de publication
  vérifiant token+fence au moment des écritures. Enregistrer la tâche avec `safe_fire_and_forget` ;
  le shutdown existant l'attend. Pas de nouvelle entrée de scheduler, ni fallback construisant
  après timeout d'un lecteur. Ne pas modifier le contrat global de `shared_flight` pour Stream.
- [x] Définir les horloges/états : fraîcheur des observations de L2, ancienne génération explicitement
  datée jusqu'à la borne de rétention ; dernier complet conservé ; nouvelles données partielles
  publiées séparément. Panne totale garde l'ancien sans le rajeunir. Toutes les clés ont un TTL.
  Le compteur de génération est monotone dans une époque, son TTL de rétention réarmé
  atomiquement ; après disparition complète du cache une nouvelle époque unique est créée.
  Publication compare époque, fence et token : un vieux worker ne peut pas écrire dans
  l'époque suivante même si le compteur numérique repart. Tester aussi ce cas d'expiration.
- [x] Préparation du filtre origine : job possédé par génération, carte d'origines immuable
  versionnée à côté de l'instantané. `read_stream` dit preparing tant que cette lecture est
  nécessaire ; sa pagination fige génération et révision d'origines. Échec partiel publie
  `origin_unread`, jamais un total de correspondances inconnues. Deux filtres d'origine
  concurrents rejoignent la même collecte. Ni Discover ni offres ne sont relus pour ce filtre.
- [x] Vert : 20 lecteurs simultanés sur deux acteurs → un seul propriétaire, lecteurs rapides,
  aucune transaction SQL pendant réseau. Parcourir deux pages autour d'un refresh : même
  génération, aucun doublon/manque. Une génération expirée produit un refus explicite.
- [x] Exposer les métriques bornées et leur panel ; comparer nombre d'appels et taille sérialisée
  aux valeurs prévues, mesurer à froid/chaud sans promettre une latence fournisseur constante.

## L4 — Liste personnelle mixte et préférences

**Fichiers :** `models.py`, `watchlist.py`, `preferences.py`, `schemas.py`, migration Alembic ;
lecteurs film `airing_alerts.py`, `tv_airings.py`, `tonight.py`, `briefing/media_card.py` et
outils watchlist. Tests existants d'intégration Media + nouveau `test_worklist.py`.

**Interfaces produites :**

```python
keep_work(db: AsyncSession, user_id: UUID, snapshot: WorkSnapshot, *, scope: WatchlistScope = "stream") -> MediaWatchlistItem  # async
drop_work(db: AsyncSession, user_id: UUID, ref: WorkRef, *, scope: WatchlistScope = "stream") -> bool  # async
kept_work_refs(db: AsyncSession, user_id: UUID, *, scope: WatchlistScope = "stream") -> list[WorkRef]  # async
read_work_page(db: AsyncSession, user_id: UUID, *, kind: WorkKind | None,
               offset: int, limit: int, scope: WatchlistScope = "stream") -> tuple[list[MediaWatchlistItem], int]  # async
```

`keep_film`, `drop_film`, `kept_ids` et les autres portes historiques deviennent des
adaptateurs explicites movie, scope Cinema par défaut. `MediaPreferences` ajoute `stream_view`, `stream_kind`,
`favorite_stream_platforms`, `favorite_stream_movie_genres`, `favorite_stream_tv_genres`.
Valeurs initiales : vue all, type tous, listes vides ; aucune préférence de pays écrasée.

- [x] Rouge PostgreSQL : deux œuvres de même numéro, deux comptes ; supprimer la série garde
  le film ; quota par liste au bord, ajout idempotent au quota plein, deux ajouts concurrents ;
  rollback après échec ; aucun effet intercompte ; lecture et total d'un même instantané SQL.
- [x] Migration additive et backfill movie, puis séparation explicite Cinema/Stream demandée le
  01/12 : unicité compte/scope/type/id, contraintes et index de tri par liste. Films historiques
  conservés dans Cinema, séries dans Stream ; leur origine antérieure n'était pas enregistrée.
  Conserver toutes les valeurs historiques ; modèles déjà enregistrés
  restent dans leur module unique. Ne pas modifier le startup pour une deuxième liste de modèles.
- [x] Refactoriser les écritures sous le verrou propriétaire existant. Les snapshots sont lus
  côté serveur avant la transaction, puis la mutation se fait dans une courte transaction.
  Une fiche fournisseur inaccessible n'empêche pas de retirer une œuvre conservée.
- [x] Rouge → vert sur les lecteurs film : la série du même ID n'est pas candidate aux alertes,
  au matching ou aux airings ; le quota et la liste mixte la comptent. Reset ne supprime pas
  la liste, effacement du compte la supprime entièrement.
- [x] Préférences : patch partiel, dernier souhait, listes bornées/uniques, genre valide dans
  son type ; plateformes inconnues refusées. Tester les six langues et changement de pays.
- [x] Replay aller/retour sans séries ; downgrade avec séries refuse sans suppression.
  Vérifier une seule tête Alembic et l'absence de transaction tenue pendant un appel réseau.

## L5 — API additive et états honnêtes

**Fichiers :** `stream_schemas.py`, `stream_router.py`, `worklist_router.py`, routeur Media,
i18n backend central. Tests : `test_stream_router.py`, `test_worklist_router.py`, contrats
historiques dans les TU Media.

- [x] Rouge : toutes les routes de l'analyse §4.1, sérialisation des états/TTL/coupures,
  validation du type, pays, limites et ordre des routes. Pays CN → raison de couverture,
  jamais résultats FR. Paramètre inconnu/ID bool/négatif/excessif refusé.
- [x] Brancher uniquement les services L2–L4 avec auth sans session longue, dépendances de
  capacité et limitation existantes. Les nouvelles lectures personnelles restent accessibles
  lorsque MEDIA est coupé ; les writes et lectures fournisseur sont gardés comme l'existant.
- [x] Implémenter les erreurs via les raisers centraux et messages six langues. Un état
  `preparing` ou `deferred` est un état API typé, pas une 500 ni un faux tableau vide.
  La recherche de titre différée montre ses métadonnées sans inventer des offres vérifiées.
- [x] Vert : anciens endpoints film identiques, nouveau schéma OpenAPI, source partielle,
  404 détail, quota plein, membre d'un autre compte, clé absente et cache présent, capacité
  désactivée après démarrage. Aucun LLM construit dans ces parcours.

## L6 — État partagé du navigateur, hooks et liens

**Fichiers :** `types/media-stream.ts`, `hooks/useMediaStream.ts`, `MediaWatchlistProvider.tsx`,
`use-watchlist-writer.ts`, `hooks/useMedia.ts`, `MediaPage.tsx`, `lib/media/url-state.ts`,
`open-request.ts` ; tests des hooks/writer/page/URL.

**Interfaces produites :** `useMediaStream(query, page)`, `useStreamWorkDetail(ref, country)`,
`useStreamTitleSearch()`, `useMediaWatchlist()` et writer `set(ref, kept)`/`has(ref)`.
Les formes exactes reprennent `useApiQuery`/`useApiMutation`, sans fetch dans les composants.

- [x] Rouge : même film conservé indépendamment dans Cinema et Stream, suppression sans effet
  sur l'autre liste, y compris après rechargement ; série du même ID distincte ; échec rollback.
- [x] Une instance du writer générique par liste, adapter les anciens consommateurs film.
  Garder sa politique « retraits avant ajouts » pour le quota de la liste ; invalider les pages et
  IDs concernés une fois, sans écraser un choix local plus récent.
- [x] Rouge : liens TV/Cinema actuels, lien Stream film/série hors catalogue, pays explicite,
  query invalide, retour après fermeture, URL consommée une fois ; pays de lien n'écrit pas
  les préférences. Identité/clé de requête comprennent toujours kind et pays.
- [x] Brancher les hooks avec annulation ou ignore des réponses obsolètes, pagination par
  génération, polling seulement panneau visible et état preparing. Démontage ferme le polling,
  pas la tâche serveur partagée. Réponse 401 suit le traitement d'auth existant.
- [x] Horloge monotone à partir de `server_now`/`fresh_until`, revalidation au focus,
  `pageshow`, retour de veille et reconnexion ; aucun TTL ajouté côté navigateur. Tester
  horloge utilisateur décalée, échéance entre deux pages et retour après suspension longue.
  Le panneau date immédiatement une offre expirée. Polling plafonné à 60 s visibles avec
  backoff/jitter et respect de `retry_after_seconds`, puis arrêt avec action « Vérifier » ;
  masquer la page suspend le polling sans remettre le budget à zéro. Un nouvel acte explicite
  ouvre une nouvelle fenêtre. Un résultat terminal ou `deferred` sans attente active l'arrête.
- [x] Vert : bascule pays/langue pendant réponse retardée, retour onglet conservant ses
  filtres/scroll, refresh gardant les lignes, compte affiché fondé sur les données reçues.

## L7 — Troisième onglet et parcours mobile complet

**Fichiers :** `StreamPanel.tsx`, `StreamWorkCard.tsx`, `StreamWorkDialog.tsx`, composants
Media partagés extraits au besoin, `WatchlistView.tsx`, les six `locales/*/translation.json`.
Tests : `StreamPanel.test.tsx`, `StreamWorkDialog.test.tsx`, régressions Cinema/TV ; nouveau
`apps/web/e2e/smoke/dashboard-media-stream.spec.ts` avec fixtures API hermétiques.

- [x] Rouge UI : troisième tab accessible et indépendante, toutes plateformes/per plateforme,
  tous/films/séries, vues, genres typés, origine, complément honnête, recherche titre distincte
  de recherche IA. Aucun contenu récent/bien noté fabriqué pour France.tv.
- [x] Composer les primitives existantes ; filtres secondaires repliables, aucune barre
  horizontale de plateformes. Cartes avec vraie identité, badges fusionnés et état « À voir ».
  Source et fraîcheur du catalogue visibles sans imposer des détails techniques à l'utilisateur.
- [x] Fiche à partir de la liste puis enrichissement ; traiter détail/offres séparément,
  durée série manquante, âge absent, langue du synopsis, trailer officiel absent, liens et
  attributions. Les offres complètes payantes sont séparées des offres sélectionnées.
- [x] Rouge → vert : source malformée/unavailable, image cassée, stale, pays non couvert,
  liste personnelle contenant une œuvre retirée, erreurs/refus retry, focus sur le bouton
  d'origine après fermeture. Échec IA n'empêche pas de naviguer ou garder.
- [x] Browser : 320/390/768/1280 px, 390×844, clair/sombre, texte utilisateur et zoom 200 %,
  six langues avec titres longs, clavier et axe. Décoder réellement les images des fixtures ;
  captures de première vue, fiche, filtres et panne. Chrome/Firefox/WebKit selon la matrice.
  La première rangée de contenu doit être visible à 390×844 sans fermer d'abord des contrôles.
- [x] Inspecter les captures, pas seulement l'absence d'overflow. Runtime dans le conteneur
  de développement prescrit par le CLAUDE frontend ; ne pas lancer un second dev server hôte.

## L8 — Assistant, séries et registre de contexte

**Fichiers existants à modifier :** `agents/constants.py`,
`agents/registry/program_domain_configs.py`, `agents/media/catalogue_manifests.py`,
`agents/semantic/core_types.py`,
`agents/data_registry/{models,trust}.py`, `agents/tools/{output,tool_registry}.py`,
`agents/display/component_registry.py`, `feature_switches/registry.py` ; modules nouveaux
d'outils/manifests/payloads/carte décrits dans l'organisation. Le loader actuel parcourt déjà
`MEDIA_AGENT_MANIFESTS` et `MEDIA_TOOL_MANIFESTS` : étendre ces agrégats et la liste d'outils du
manifest film, sans faire croître `catalogue_loader.py`. La taxonomie agrège déjà
`program_domain_configs.py` ; les contextes se déclarent dans les manifests par
`ContextTypeRegistry.register`. Aucun nouvel agent compilé, slot ou branche LangGraph :
[ADR-371](../../architecture/ADR-371-Domain-Agent-Slots-Leave-With-Their-Nodes.md).

**Portes d'outils :** `list_stream_films_tool`, `list_stream_series_tool`,
`search_series_tool`, `get_series_details_tool`, `get_series_watchlist_tool`,
`update_series_watchlist_tool`. Réutiliser les outils film existants pour recherche, fiche et
liste film ; exposer leurs offres via le service L2, avec fraîcheur explicite.

- [x] Rouge : tests de complétude sans l'entrée series, typage sémantique différent de film,
  sortie avec RegistryItemType.SERIES, `context_key=series`, cartes et deep links corrects.
- [x] Déclarer taxonomie et agent, vocabulaire des requêtes en six langues, contexte `series`
  avec primary_id_field tmdb_id, référence titre/original/year. Une seule table porte la
  correspondance `kind=tv` ↔ domaine `series` ; FILM/films garde son contrat.
  Déclarer explicitement `result_key="series"` et l'association de RegistryItemType.SERIES
  à cette clé ; aucune pluralisation automatique en `seriess`.
- [x] Wrappers minces sur L2–L4, décorateurs métriques/rate-limit, ToolErrorCode et explicit_success,
  bornes publiées, mutation_policy des actes avec la justification déjà utilisée pour À voir.
  Ne pas transmettre de message d'erreur fournisseur brut au modèle.
- [x] Tester Pipeline et ReAct : lire films+séries, puis « garde la deuxième série », désambiguïser
  deux titres homonymes, checkpoint round-trip, reprise d'une confirmation voisine, cancellation,
  résultat partiel et données externes. Le replay d'un résultat ancien ne prouve pas une offre actuelle.
- [x] Tester Media off dans le catalogue de tour, contexte lisible mais acte indisponible,
  couverture de ranking et ports Live directs. Ne pas élargir PHONE_DOMAINS implicitement.
- [x] Vérifier registres de consultations/effets/décisions, direct-client callers, cache families,
  schémas de cartes/semantic views, vocabulaire HTML et protections de données personnelles.
  Faire échouer au boot une entrée manquante dans un registre exhaustif.

## L9 — Aides IA, fenêtre et protection des clics concurrents

Fermé localement le 01/12 ; preuves et limites dans le journal d’implémentation.
Le typage global courant signale une erreur concurrente du garde des capacités du Quartier
des langues ; sa résolution et les portes globales appartiennent à L11.

**Fichiers :** Media `ai/*` listés plus haut, prompts Media versionnés,
`prompts/prompt_loader.py` si un nom est ajouté, composants `media/ai/*`, i18n et tests existants
MediaAi/apply-search. Nouveaux modèles/repository/service de reçus listés plus haut,
`infrastructure/database/registry.py`, migration Alembic et lecture d'issue hors garde de
production IA. Tests nouveaux : `test_stream_ai.py`, `test_media_ai_requests.py` en TU et
`tests/integration/domains/media/test_media_ai_requests.py` sur PostgreSQL/Redis jetables.

**Interfaces :** `admit_media_request(user_id, request_id, request_digest, operation) -> RequestAdmission`,
`settle_media_request(owner, outcome) -> bool`, `read_media_request(user_id, request_id) -> RequestStatus`
(toutes async). `RequestOwner` porte le token, le run comptable et la configuration effective
figée ; une admission jointe ne contient aucune autorité d'exécution. La fonction qui prend
le reçu retourne seulement après commit ; aucun appel extérieur ne tient cette session.

- [x] Rouge : WorkRequest accepte une référence typée exclusive, sans casser `film` ou
  channel/start historiques ; SearchTab accepte stream et ne retombe pas en TV ; aucun modèle
  sur catalogue, fiche, titre, À voir ; traduction lit le texte serveur.
- [x] Étendre `read_work`, faits et filtres : plateformes, kind, genres typés, vue, origine et
  mots du titre. Le modèle ne fournit ni IDs inventés ni offres ; valeur hors vocabulaire
  mise de côté avec `unmatched`, pas remplacée par « toutes » en silence.
- [x] Rendre les prompts via les loaders/versioning existants ; borner par settings, utiliser
  OutputSchema et compter prompt+schéma+sortie via la porte actuelle. Ne pas transmettre les
  réponses TMDB brutes. Tester exactement à la fenêtre et un token au-delà, CJK/emoji, synopsis
  maximal, raisonnement non désactivable, sortie tronquée, champ inventé et échec fournisseur.
- [x] Ajouter `GET /media/ai/metadata` authentifié, sans modèle, publiant les délais par
  opération calculés depuis `run_bound_seconds`/`llm_call_timeout_seconds` et les lectures
  périphériques bornées. `useMediaAi.ts` les fournit au client HTTP, comme le contrat des
  assists ; aucune constante frontend ne coupe avant le slot. Tester un slot plus long que
  la borne HTTP générale et un changement de configuration entre deux opérations. Le propriétaire
  fige le réglage effectif utilisé ; un replay lit l'échéance initiale. Si les métadonnées
  vues par le navigateur sont devenues anciennes, une coupure de transport ne rejoue pas le POST.
- [x] Ajouter `request_id: UUID` obligatoire à chaque POST IA Media, TV/Cinema inclus.
  Absence ou mauvais format : refus traduit avant modèle, invitation à recharger pour un
  ancien client ; aucun UUID fabriqué au serveur pour contourner ce refus. Même geste en
  cours/double activation = même UUID, fixé synchroniquement dans le contrôleur partagé.
  Garder cet ID à la fermeture/réouverture et dans la session du navigateur, sans y recopier
  la demande privée. Seul un nouveau geste explicite après fin ouvre une nouvelle identité.
- [x] Écrire la migration du reçu `MediaAIRequest` : mixins UUID/timestamps, FK compte CASCADE,
  unicité `(user_id, request_id)`, owner unique, `run_id`, feature, empreinte de requête,
  état, échéance de l'opération et instant de clôture. Protéger l'empreinte issue de texte
  libre via `encrypt_data` ; ne stocker ni prompt ni réponse dans ce reçu. L'empreinte porte
  les paramètres normalisés, pas des faits/overrides mutables lors d'un replay ; l'owner
  conserve séparément la version des faits/configuration réellement employés.
  Une valeur omise reste une omission dans l'identité de la demande ; langue, pays et
  préférences implicites sont résolus une fois pour l'owner. Tester leur changement entre
  admission et replay : le même geste conserve son résultat, sans conflit fabriqué.
- [x] Claim SQL atomique commis avant lectures coûteuses/modèle ; doublon lit l'issue,
  paramètres différents refusés. Aucun fallback sans reçu si PostgreSQL/commit échoue.
  Quotas, capacité et fenêtre passent avant toute dépense, même après admission. Les réponses
  de cache sans modèle clôturent aussi leur reçu, pour que le même geste ne devienne pas payé
  lorsque le cache aura disparu. Réutiliser la porte comptable avec le `run_id` du reçu.
- [x] Aucun transfert d'owner pour une tentative admise : crash/timeout/cancellation peuvent
  la classer `unknown`, jamais donner droit à réexécuter. Résultat tardif accepté seulement
  sous son owner ; un reçu terminal n'est pas écrasé par une clôture obsolète. Les seuls
  retries fournisseur restent ceux de la politique native ; aucun wrapper ne relance l'opération.
- [x] Rouge → vert PostgreSQL réel : 64 livraisons du même geste, isolation des comptes,
  mismatch, rollback, commit non acquitté, crash avant envoi/après effet/avant cache, perte
  de Redis en vol/après succès, redémarrage des deux serveurs, réponse tardive, cancellation,
  défaillance de facturation et nouvelle demande explicite. Observer `pg_stat_activity`
  pendant l'attente. Faire échouer le mutant qui remplace l'autorité SQL par Redis.
- [x] `GET /media/ai/requests/{request_id}` authentifié et owner-only lit état, échéance,
  `result_available`, origine de réponse et coût connu ; aucun modèle, même avec cache perdu.
  Séparer résultat original et nouveau coût : le polling ne réadditionne pas les euros.
  Une dépense inconnue n'est jamais affichée à zéro. Le polling utilise le même budget borné
  que L6 et s'arrête sur terminal/inconnu ; l'action explicite permet une nouvelle tentative.
- [x] Réponse personnelle en Redis USER_CACHE pour 24 h au plus, reçu sans expiration par
  âge en PostgreSQL. Reset et MEDIA_AI off conservent le reçu et son accès authentifié ;
  suppression de compte le retire. Purger Redis/expirer une réponse ne réautorise pas le geste.
  Limiter les créations au niveau HTTP avant insertion et mesurer lignes/octets des reçus.
  Downgrade avec reçus existants refusé tant que leur autorité n'est pas préservée : revenir
  à une ancienne porte sans protection autoriserait le rejeu. Documenter le retour contrôlé.
- [x] Prévoir le basculement sans coexistence de portes payantes : suspendre les nouvelles
  productions avec MEDIA_AI, drainer les anciens appels, migrer et remplacer tous les
  workers/clients, vérifier le protocole obligatoire sur chaque worker puis réactiver.
  Une flotte ancienne/nouvelle mélangée ne porte pas la garantie ; un ancien worker peut
  ignorer le reçu. Lecture des résultats conservée, aucun rejeu automatique après reload.
  Ce sont des conditions d'un déploiement futur, aucune de ces actions n'est réalisée ici.
- [x] Fraîcheur : clés incluent kind, langue, prompt et faits ; les offres ne sont jamais
  une promesse dans une raison conservée longtemps. Coût affiché une fois pour le propriétaire,
  réponse déjà produite explicitement indiquée aux joiners. Mise en cache après résultat validé.
- [x] Vérifier spend roads, decision filers, consultation readers, usage guard, prompt bounds,
  placeholders et versions ; les déclarations existantes sont adaptées à leur responsabilité,
  pas doublées dans un nouveau slot. Aucun appel de modèle payant nécessaire à la CI.

## L10 — Réglages, Ce soir et accueil

**Fichiers :** réglages Media web, `tonight.py`, `ai/tonight.py` et schémas, `briefing/media_card.py`,
schémas briefing, `MediaCard.tsx`/présentation et types ; régressions `media-home.spec.ts`.

**Interface produite :** `pick_stream_tonight(snapshot, *, kept_refs, preferences)` retourne
au maximum un film et une série, avec raisons de source séparées. Lecture du snapshot cache-only
pour l'accueil ; même classement pour le bouton Media, sans second algorithme client.

- [x] Rouge : valeurs de préférences réellement consommées ; plateformes favorites vides
  = toutes ; exclusions respectées ; liste personnelle prioritaire ; rien de crédible = aucun
  pick ; TV/cinéma continuent lorsque Stream est froid, indisponible ou partiel.
- [x] Ajouter les réglages compacts via les writers existants, six langues, sans employer le
  mot « abonnements » pour une préférence. Garder pays, alertes et genres Cinema inchangés.
- [x] Étendre le résultat Ce soir avec source Stream/picks typés. Calculer puis expliquer les
  seuls choix affichés, au plus deux nouveaux ; ne pas interroger un modèle par carte.
- [x] Accueil : aucun appel fournisseur pour chauffer Stream ; ne présenter que des offres
  fraîches, conserver la priorité de l'alerte personnelle TV et les liens film existants.
  Les liens Stream portent kind/ID/pays et ouvrent la fiche exacte hors liste.
- [x] Vert : tests MediaCard/briefing/MediaAI et parcours browser media-home ; les changements
  du dashboard concurrents sont relus avant édition, jamais remplacés par une ancienne copie.

## L11 — Qualification, documentation et clôture

Les corrections produit, la migration des listes et la documentation sont réalisées.
Les cases de qualification globale restent ouvertes : elles ne peuvent être cochées à
partir des seules suites Media, ni contourner les gates exigeant Git. Les résultats et
l'incident d'exécution indirecte de Git sont explicités dans le journal d'implémentation.

- [ ] Mesurer sur le snapshot final tous les scénarios de la matrice ci-dessous ; corriger
  les causes des échecs avant toute déclaration de clôture. Pas de baseline relevée, seuil
  réduit, test désactivé ou exclusion nouvelle pour absorber Stream.
- [x] Mettre à jour `docs/technical/MEDIA.md`, la décision Media ou un ADR au numéro disponible
  alors, `docs/INDEX.md`, index ADR si nécessaire, architecture agent/LangGraph pour le domaine
  series, guides d'usage/configuration, README/FAQ si les capacités décrites changent.
  Modifier le source CLAUDE uniquement si une règle nouvelle le mérite, puis générer AGENTS.
- [x] Mettre à jour les six langues des living maps pour series et l'ADR retenu ; régénérer
  via `task docs:maps`, traduire/restamper les phrases effectivement modifiées. La présente
  analyse ne réserve pas un numéro d'ADR ni ne déclare une fonctionnalité livrée.
  Réalisé par le même instrument avec inventaire disque, sans appeler l'index Git ;
  cette preuve n'est pas le gate d'index `lint:docs`.
- [ ] Passer les gates minimales et de risque : `task lint`, `task test:backend:unit:fast`,
  `task test:frontend`, `task test:frontend:coverage`, `task db:migrate:replay-check`, suites
  d'intégration Media sur PostgreSQL/Redis jetables, puis `task test:e2e` pour les parcours
  modifiés. Les signatures/registries modifiés exigent les guards complets concernés.
- [ ] `task ci:fast` constitue le contrat avant un futur push de l'utilisateur ; il n'autorise
  aucun push. Ne pas lancer `task test:backend:exhaustive`.
- [x] Journal final : commandes exactes, exit codes, nombres de tests, warnings et stderr
  après résumé, captures inspectées, limitations fournisseur/appareils/production, état des
  flags et migrations. Si l'audit d'index échoue mais preview passe, le dire sans opérer Git.

## Matrice directrice des tests

| Risques | TU comportementaux | Intégration/flux | E2E et mesure |
|---|---|---|---|
| R01/R05/R07 identité et conservation | WorkRef, adaptateurs movie, clé writer, filtres alertes | PostgreSQL : collisions, quota concurrent, rollback, migration, effacement | Conserver/retirer dans Cinema et Stream, liste indépendante du pays |
| R02/R06/R17 fournisseur | Tuple mode/provider/pays, payloads invalides, dates, CN, fallback rare | HTTP mock strict : endpoints/params réels, 429/5xx/404/body limit | Empty vs unavailable vs partial ; contre-preuve TMDB datée hors CI |
| R03/R04/R12 cache | Échéance immuable, minimum de dépendances, FIFO, partage des places, génération | Redis réel quatre acteurs : admission, panne/reprise/quarantaine, owner, CAS et publication | 36 clés, 20/1 000 lecteurs, source lente, retries, pagination, veille et frais → périmé |
| R08 registres | Taxonomie, sémantique, enum completeness, projections | Pipeline/ReAct, contexte auto-save, serialization/HITL, effect outcomes | Carte mixte puis référence descriptive, lien exact, capability off |
| R09 IA et quotas | Fenêtre, ID requis, empreinte stable, aucun modèle sur GET | PostgreSQL + Redis : 64 replays, rollback/crash/restart, perte du cache, double plafond, comptabilité/cancellation | Ancien client refusé, reprise GET seule, résultat perdu, coût inconnu honnête, nouvel acte explicite |
| R10/R13 régionalisation | Mois, zones, zh-CN/zh, genres par kind, origines inconnues | Locale/pays indépendants, cache locale, limites publiées | FR/en, GB/fr, CN/fr ; âge absent et langue source visibles |
| R11/R14 UI et accueil | Writer dernier souhait, URL, rendu de sources | Hooks avec réponses inversées, invalidations, cache-only home | Navigation trois tabs, lien hors catalogue, TV/cinéma inchangés |
| R15/R16 présentation sûre | Noms accessibles, escaping, URL/hôtes, proxy | Chargement d'images, aucun embed automatique, erreurs lisibles | Six langues, quatre largeurs, trois moteurs, axe/clavier/zoom |
| R18 exploitation | Constantes/config, prompt readers, registry completeness | Boot, logs sans contenu, métriques consommées, compteurs à zéro | Dashboard, documentation preview, limites d'alerte et absence de séries trompeuses |

### Commandes de développement par lot

Depuis `apps/api`, lancer le module TU écrit pour le lot, par exemple :

```powershell
.venv/Scripts/python.exe -m pytest tests/unit/domains/media/test_stream_offers.py --no-cov -q
```

Le rouge attendu doit être l'assertion du comportement introduit (ou l'absence initiale de
l'interface), pas une erreur d'environnement dissimulée. Après implémentation, toutes les
assertions de ce module et des modules existants touchés passent. Les seuils de tests se lisent
depuis settings ; les valeurs 195/202 appartiennent uniquement aux fixtures datées de qualification.

Pour le web, depuis la racine, garder la tâche qui neutralise l'URL API d'environnement :

```powershell
task test:frontend -- src/components/media src/lib/media src/components/dashboard/cards/__tests__/MediaCard.test.tsx
```

Les commandes réelles d'intégration et de browser suivent le Taskfile et le README E2E au
moment du lot. Aucun test de persistance sur la base de développement personnelle ; aucune
publication, notification ou dépense LLM réelle dans les fixtures.

## Revue inline du plan

Couverture relue : besoin et pays L1–L3 ; détails et zéro IA L2/L5 ; liste et mémoire L4/L8 ;
mobile L6/L7 ; coûts/quota L9 ; cohérence Ce soir et accueil L10 ; gates/docs L11. Les risques
R01–R18 ont chacun un oracle dans la matrice. Les signatures des portes sont définies avant
leurs consommateurs. Les différences de type `tv`/`series`, de fraîcheur fiche/offres et
de total sélection/catalogue sont intentionnelles et nommées.

Les tests de migration, de takeover et de rendu Stream ont été exécutés sur des cibles isolées.
Le journal sépare ces preuves produit des expériences de conception et des qualifications
globales, fournisseurs et appareils physiques qui ne sont pas acquises.

Révision du 01/12 : les trois réserves sont transformées en contrats exécutables en laboratoire,
puis en exigences produit dans L2/L3/L6/L9. Le coût d'intégration est explicite : contrôleur
de fond d'instance, reçus durables et migration, adaptation de tous les clics IA Media et
lecture d'issue. La compatibilité des anciens POST sans ID est volontairement refusée avant
dépense ; aucune route historique ne doit demeurer une porte payante sans reçu. Les décisions
et les mesures de la [clôture](2026-12-01-media-stream-closure.md) ont été relues inline.
