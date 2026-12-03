# Stream — troisième fonctionnalité de Media : analyse préalable

**Date :** 2026-11-30 ; revue et clôture des trois contrats le 2026-12-01.
**Statut :** conception éprouvée, puis implémentation autorisée le 2026-12-01 ;
L1–L10 fermés localement ; corrections L11 et séparation des listes réalisées ; qualification locale mesurée, gates globaux non tous verts. Les preuves produit et les limites sont dans le
[journal d’implémentation](2026-12-01-media-stream-implementation.md).
**Mandat :** exécution inline, sans sous-agent ni opération Git. Stream complète TV et Cinema
dans la même page Media. Il ne devient ni une application ni une section de navigation autonome.

Documents associés : [plan TDD](2026-11-30-media-stream-plan.md),
[journal des preuves](2026-11-30-media-stream-evidence.md),
[clôture fraîcheur/charge/idempotence](2026-12-01-media-stream-closure.md),
[contrat Media actuel](../../technical/MEDIA.md),
[décision fondatrice](../../architecture/ADR-401-Media-Reads-Declared-Sources-And-Tells-A-Kept-Film-Once-A-TV-Day.md).
Le code inspecté prime sur les anciennes spécifications lorsqu'ils divergent.

## 1. Alignement et décisions

La personne doit pouvoir choisir un film ou une série disponible dans son pays, sur toutes
les plateformes retenues ou sur une plateforme précise, comprendre le mode d'accès, ouvrir
une fiche, conserver l'œuvre et demander ponctuellement une aide à LIA. Parcourir, filtrer,
consulter une fiche ou rechercher un titre ne déclenche aucun modèle.

| Décision retenue | Justification et conséquence |
|---|---|
| Trois onglets : TV, Cinema, Stream | Réutilisation de la page, du pays Media, des réglages et des capacités `MEDIA` / `MEDIA_AI`. Pas de troisième interrupteur global. |
| Films et séries dès le premier lot fonctionnel | Deux espaces d'identifiants TMDB : l'identité est `(kind, tmdb_id)`, jamais le nombre seul. |
| Catalogue sélectionné, non exhaustif | Deux cohortes par plateforme et type : œuvres récentes populaires, puis mieux notées. Huit candidats par cohorte constituent le réglage de départ mesuré, pas un objectif de remplissage garanti. |
| Vérification des offres après Discover | Une réponse Discover ne prouve pas que le fournisseur demandé porte le mode d'accès demandé. Un contre-exemple réel est reproduit dans le journal. |
| Complément pour une plateforme peu fournie | Quand ses deux cohortes sont réellement vides pour un type, une page populaire sans date minimale ni plancher de votes apporte au plus huit candidats. Elle reste identifiée comme complément, jamais comme nouveauté ou meilleur titre. |
| Redis partagé, fraîcheur de trois heures | Le socle Cinema utilise Redis. Ajouter mémoire + disque créerait une seconde autorité et des incohérences entre workers. La demande exprime une durée et un comportement de cache, pas l'obligation de reproduire un ancien prototype. |
| Préparation à la demande en arrière-plan | Le volume froid est trop élevé pour promettre une seule requête HTTP courte. Un propriétaire prépare, les autres lisent son état ; aucun timeout d'attente ne lance un second constructeur. |
| Listes « À voir » indépendantes (correction propriétaire du 01/12) | Cinema et Stream conservent leurs propres appartenances et plafonds. Le même film peut figurer dans les deux sans couplage des retraits ; Cinema ne présente pas de commentaire TV dans sa liste. |
| IA existante, déclenchée explicitement | Même porte comptable, mêmes slots et quotas. L'IA explique des choix déterministes, traduit la fiche ou transforme une demande en filtres ; elle ne fabrique aucune disponibilité. |
| Assistant : domaines `film` et `series` | Stream est une surface de découverte. Un programme TV reste un `broadcast`, une série devient un `series`, un film reste un `film`, quelle que soit sa distribution. |

**Aucune question métier bloquante n'est nécessaire pour commencer le développement selon
ce plan.** Les paramètres initiaux sont proposés explicitement et configurables. Les limites
du fournisseur sont des états à traiter, pas des questions à déléguer à l'utilisateur.
L'analyse n'autorise pas une mise en production ni ne prétend qualifier un usage commercial
de la clé TMDB de l'instance.

## 2. Ce que les preuves corrigent dans le besoin initial

### 2.1 Plateformes, pays et types d'accès

Le registre de plateformes emploie des clés stables, des noms traduits/alias et des identifiants
explicitement déclarés. La marque ne se déduit jamais d'une sous-chaîne du nom fourni.

| Clé proposée | Identifiants FR observés ou vérifiés | Modes admis dans le catalogue |
|---|---|---|
| `netflix` | 8, 1796 | `flatrate` |
| `canal` | 381 | `flatrate` |
| `prime` | 119, 2100 | `flatrate` |
| `disney` | 337 | `flatrate` |
| `apple` | 350 | `flatrate` |
| `max` | 1899 | `flatrate` |
| `arte` | 234 | `free`, `ads` |
| `france` | 236, absent du référentiel mais présent dans les offres vérifiées | `free`, `ads` |

Une formule payante avec publicité demeure `flatrate` si la source la classe ainsi. Elle
n'est pas présentée comme gratuite. Les variantes d'une même marque sont fusionnées au niveau
de la carte, mais leurs identifiants et modes restent disponibles dans le détail.

Les listes officielles ont été lues pour FR, GB, DE, ES, IT, US et CN, films et séries :

- Prime utilise notamment **9 en GB/DE/US**, contre **119 en FR/ES/IT** ; 2100 est aussi observé.
  La liste d'identifiants française ne peut donc pas être copiée partout.
- L'absence d'une plateforme dans le référentiel n'est **pas une preuve d'absence d'offres** :
  France.tv est le contre-exemple vérifié. Le référentiel enrichit les noms/logos ; il ne
  supprime pas un identifiant explicitement déclaré. Les pays sans variante spéciale utilisent
  les identifiants globaux déclarés, puis la vérification des offres tranche, y compris si
  elle ne trouve rien. Aucun identifiant local n'est inventé.
- CN n'apparaît pas dans les régions Watch Providers de l'instantané et ses deux listes de
  fournisseurs sont vides. L'interface chinoise reste supportée ; sélectionner le pays CN
  doit afficher une couverture streaming indisponible, sans basculer silencieusement en FR.
  Le référentiel des pays sera relu à son échéance : ce constat n'est pas une interdiction figée.
- Les marques fournies peuvent évoluer : les données observées nomment 350 « Apple TV » et
  1899 « HBO Max ». Les alias Apple TV+/Max restent reconnus, sans inclure Apple Store ou
  une chaîne Amazon de marque similaire.

La jointure de vérification est exactement : **œuvre typée → pays → mode → provider_id**.
Les chaînes Amazon tierces, `rent` et `buy` ne font jamais entrer une œuvre dans la sélection.
Une fiche peut néanmoins afficher toutes les offres régionales reçues, dans des sections
distinctes « Abonnement », « Gratuit / avec publicité », « Location », « Achat » ; elle indique
clairement celles qui appartiennent aux huit plateformes suivies.

### 2.2 Les informations que TMDB ne promet pas

Les paramètres Discover permettent des filtres de dates et de fournisseurs ; ils ne donnent
pas une date d'arrivée ou de retrait sur Netflix. « Récent » signifie ici première sortie du
film ou première diffusion de la série dans les dix-huit derniers mois calendaires. Une
nouvelle saison d'une ancienne série n'en fait pas une nouvelle série. Sources :
[Discover Movie](https://developer.themoviedb.org/reference/discover-movie),
[Discover TV](https://developer.themoviedb.org/reference/discover-tv).

Les offres Watch Providers sont régionales. Elles n'attestent ni l'abonnement de la personne,
ni la disponibilité de toutes les saisons, ni une langue audio, ni la lecture effective à
l'instant du clic. Leur URL fournie mène à TMDB ; ce n'est pas un lien direct de lecture.
L'attribution JustWatch est requise. Sources :
[Movie Watch Providers](https://developer.themoviedb.org/reference/movie-watch-providers),
[TV Watch Providers](https://developer.themoviedb.org/reference/tv-series-watch-providers).

Les trois séries échantillonnées avaient `episode_run_time=[]`, alors qu'un dernier épisode
avait une durée. Cette dernière ne doit pas devenir la « durée de la série ». Contrat retenu :

- film : durée positive fournie, sinon « durée non renseignée » ;
- série : durée d'épisode fournie ou intervalle de durées, explicitement qualifié ; sinon
  « durée des épisodes non renseignée ». Aucun calcul durée × nombre d'épisodes ;
- classification : valeur du pays choisi, avec provenance ; jamais une classification US
  présentée comme française, jamais absence = tous publics ;
- trailer : YouTube, clé valide, `official=true`, type Trailer ; un Teaser officiel peut
  être proposé sous son vrai nom. Langue de l'interface, puis anglais, puis autre langue nommée ;
- fiche sans synopsis, affiche, casting ou trailer : état normal explicite, sans invention.

Le sélecteur Cinema actuel **préfère** une vidéo officielle mais accepte des vidéos non
officielles. Il faut une politique explicite pour Stream ; réutiliser cette fonction sans
adapter son contrat ne satisferait pas la demande.

## 3. Confrontation au code actuel

Les liens ci-dessous désignent les portes réellement inspectées, pas des composants supposés.

| Zone existante | Ce qui se réutilise | Ce qui ne couvre pas Stream |
|---|---|---|
| [Client TMDB](../../../apps/api/src/domains/connectors/clients/tmdb_client.py) | Client natif async, corps borné, erreurs typées, retries GET, shaper partagé de l'instance, métriques | Les catégories d'endpoints métriques doivent connaître Discover, providers et TV sans labels contenant d'IDs. |
| [Cinema pur](../../../apps/api/src/domains/media/cinema.py) | Validation des chemins/images, personnes, notes, trailers ; règles de classement extractibles | `Film` lit `title`, pas `name` ; dates de salles et certification film ne sont pas un contrat série. |
| [Service Cinema](../../../apps/api/src/domains/media/cinema_service.py) | Cache validé à la lecture, clé d'instance contrôlée, détail film, genres et origines | Liste now_playing/upcoming, filtrage de sortie en salles ; cache privé à extraire proprement, pas à importer clandestinement. |
| [Liste personnelle](../../../apps/api/src/domains/media/watchlist.py) et [modèles](../../../apps/api/src/domains/media/models.py) | Verrou de propriétaire, quota global, idempotence, snapshots conservés | Unicité actuelle `(user_id, tmdb_id)`, méthodes et IDs uniquement films. |
| [Outils Media](../../../apps/api/src/domains/agents/media/catalogue_manifests.py) | Domaines `broadcast`/`film`, contexte, données structurées, cartes | Aucun domaine série ; `context_key` unique et auto-save d'un seul type. `serves_domains` n'ajoute pas un deuxième contexte. |
| [Porte IA](../../../apps/api/src/domains/media/ai/door.py) et [dimensionnement](../../../apps/api/src/domains/media/ai/llm.py) | Comptabilité du clic, échecs/cancellation, cache, double plafond, refus avant appel si hors fenêtre | Référence film ou émission seulement ; cache miss concurrent non coalescé actuellement. |
| [Sélection Ce soir](../../../apps/api/src/domains/media/tonight.py) | Classement déterministe unique partagé par IA et accueil | TV + cinéma seulement ; ne lit ni plateformes favorites ni séries. |
| [Page Media](../../../apps/web/src/components/media/MediaPage.tsx) | Onglets gardant leur état, porte IA commune, préférences, ouverture précise | Union à deux valeurs et branche « cinema sinon TV » ; troisième onglet à câbler explicitement. |
| [CinemaPanel](../../../apps/web/src/components/media/CinemaPanel.tsx) et [fiche](../../../apps/web/src/components/media/CinemaFilmDialog.tsx) | Primitives, grille, feuille mobile, attente/retry, images, détails et actions | Types film, sorties en salles, écritures « À voir » propres au panneau. |
| [Writer À voir](../../../apps/web/src/components/media/use-watchlist-writer.ts) | Optimisme, dernier souhait par ID, rollback, suppression avant ajout au quota | Clés numériques et propriétaire local ; deux panneaux montés ne doivent pas diverger. |
| [URL Media](../../../apps/web/src/lib/media/url-state.ts) | Lecture défensive, ouverture d'une fiche hors liste, anciens liens conservés | Seulement TV/Cinema et film ; Stream doit porter le type, l'identité et le pays de la disponibilité montrée. |

Le [registre d'effacement](../../../apps/api/src/domains/users/user_data_map.py) et
[service de suppression du compte](../../../apps/api/src/domains/users/account_deletion_service.py)
connaissent déjà la table `media_watchlist` : garder cette table évite une seconde famille
personnelle. Son contenu nouveau doit néanmoins être couvert par les preuves d'effacement.
Les réglages et la liste restent consultables lorsque la capacité est coupée, conformément
au routeur actuel ; les actes et les lectures externes restent gardés.

## 4. Architecture et contrats proposés

```mermaid
flowchart TD
  UI[Media : TV / Cinema / Stream] --> API[Portes Media authentifiées]
  Chat[Assistant : film et series] --> APIService[Services Media communs]
  API --> APIService
  APIService --> Snap[Instantané régional et localisé dans Redis]
  Snap -->|absent ou périmé| Owner[Préparation possédée et bornée]
  Owner --> Discover[Discover : candidats par plateforme et type]
  Discover --> Offers[Watch Providers : vérification exacte des offres]
  Offers --> Publish[Publication atomique de la génération]
  Publish --> Snap
  APIService --> Details[Détail film ou série à la demande]
  APIService --> Kept[Liste personnelle typée en PostgreSQL]
  UI -->|clic IA explicite| AI[Porte Media AI existante]
  AI --> Facts[Faits utiles des seules œuvres expliquées]
```

### 4.1 Types et portes publiques

Les nouveaux noms de fichiers et signatures sont fixés dans le plan. Les contrats sont :

- `WorkKind = movie | tv` sur le fil TMDB/API ; libellés « Film / Série » en UI. Le domaine
  sémantique `series` correspond à `tv` à une seule frontière déclarée.
- `WorkRef(kind, tmdb_id)` ; clé navigateur `movie:123` / `tv:123` ; pas de conversion d'une
  série en `Film`. Les anciens IDs de registre `film_123` restent inchangés ; `series_123`
  occupe un autre espace.
- `StreamWork` contient l'identité, titre localisé et original, date qualifiée, note et
  nombre de votes, genres typés, images, synopsis et langue réelle. Un champ inconnu est
  absent/null, jamais zéro fabriqué. Origines lues auprès du fournisseur, pas déduites de la langue.
- `Availability` porte pays, `observed_at`, `expires_at`, état de source, URL TMDB validée et offres
  `(provider_id, platform_key éventuelle, monetization)`. Les variantes d'une marque ne sont
  pas plusieurs œuvres. `catalogue_membership` et offres complètes sont distincts.
- `StreamPage` porte génération, pays, langue, `published_at`, `fresh_until`, `server_now`, sélection et
  total exact **dans cette sélection filtrée**, pagination, `catalogue_exhaustive=false`,
  sources échouées et exclusions non vérifiables. Un succès partiel n'est pas un catalogue complet.
- `StreamRead` distingue `ready`, `preparing`, `deferred`, `unavailable` et leurs raisons ; un catalogue
  prêt et vide reste une valeur cachée. Une source sait dire `used`, `empty`, `unavailable`,
  `disabled` ou `not_requested` lorsque ce dernier cas s'applique.
  L'état d'admission et l'état de fraîcheur sont séparés : une préparation différée peut
  encore accompagner une ancienne génération datée. `retry_after_seconds` borne la prochaine
  lecture autorisée, sans garantir une date de fin.

Routes additives sous `/media` :

| Route proposée | Contrat |
|---|---|
| `GET /stream` | Vue, plateforme, kind, genres typés, origine, pagination/génération ; réponse rapide avec état, sans travail froid attaché à la requête. |
| `POST /stream/refresh` | Clic explicite, capacité et débit contrôlés ; rejoint la préparation ou demande une nouvelle génération si l'âge minimal est atteint. |
| `GET /stream/platforms` | Huit entrées déclarées, variantes par pays, noms/logos sourcés et état du référentiel. |
| `GET /stream/genres` | Dictionnaires films et séries séparés ; jamais une union numérique non typée. |
| `GET /stream/works/{kind}/{tmdb_id}` | Métadonnées de fiche et offres à fraîcheurs séparées ; échec offres sans effacer les métadonnées. |
| `GET /stream/search` | Recherche explicite d'un titre, au-delà de la sélection ; une page TMDB par type demandé, plafond annoncé, vérification des offres et états partiels. Zéro modèle. |
| `GET /watchlist/works` et `/watchlist/works/ids` | Liste et appartenances typées sélectionnées par `scope=cinema|stream` (Stream par défaut) ; total exact et plafond propres à cette liste. |
| `PUT/DELETE /watchlist/works/{kind}/{tmdb_id}` | Écriture Stream idempotente sur les données serveur, ownership et verrou existants. |

Les routes historiques `/cinema/*` et `/watchlist/{tmdb_id}` gardent leur forme et désignent
des films de Cinema. Les lectures historiques de liste ne consultent plus le guide TV.
L'appartenance et le plafond sont indépendants de Stream, y compris pour le même film.
Les routes littérales `works`, `ids`, `search`, `platforms` précèdent les paramètres génériques.
Tous les paramètres bornés sont publiés à leurs producteurs. Auth, capacité et limitation
de débit sont au niveau des portes, sans transaction ouverte autour du fournisseur.

### 4.2 Construction de la sélection

1. Résoudre explicitement le pays et la langue via les portes actuelles. Vérifier la capacité,
   la configuration TMDB et la couverture régionale avant même de servir un cache externe.
2. Par plateforme × type, interroger les récents populaires et les mieux notés. Paramètres
   fixés : exclusion adult, bornes de première sortie/diffusion, variantes fournisseur en OR,
   modes autorisés. Date courante dans le pays ; soustraction de mois avec correction de fin
   de mois. Le plancher initial proposé pour « mieux notés » est 200 votes, configurable.
3. Prendre au plus huit candidats par cohorte avant vérification. Pas de pagination cachée
   pour atteindre artificiellement un nombre. Si les deux cohortes ont réussi et sont vides,
   prendre au plus huit candidats d'une page populaire complémentaire. Une panne n'active pas
   ce complément et ne devient jamais un vide.
4. Dédupliquer par `WorkRef`, lire les offres une seule fois par œuvre manquante du cache,
   admettre uniquement les couples fournisseur/mode autorisés dans le pays. Fusionner toutes
   les plateformes admissibles, même lorsqu'une seule requête a découvert l'œuvre.
5. Normaliser une fois, publier un instantané immuable validé. La provenance des cohortes,
   les rejets et les sources aveugles sont conservés sans données personnelles.
6. Filtrer et paginer cet instantané. Vues : toutes, récentes, mieux notées, pépites, À voir.
   Les vues de sortie en salles ne sont pas copiées. Les pépites réutilisent la règle pure
   Cinema (note crédible et popularité sous la médiane), appliquée **par type** avant fusion,
   en indiquant qu'il s'agit de pépites dans cette sélection.

Les classements sont déterministes. Dans « Toutes », chaque liste film/série est ordonnée
par popularité, vote_count puis ID ; la fusion alterne leurs rangs lorsque les deux types
sont demandés, sans prétendre comparer des popularités inter-types. « Récentes » ajoute le
filtre de date ; « Mieux notées » trie note, votes, kind, ID ; « Pépites » applique sa règle puis
note, kind, ID. Le filtre plateforme conserve les offres des autres plateformes sur la carte.
Les bornes date et votes sont revérifiées sur les données reçues.

« À voir » conserve les œuvres indisponibles ou sorties du catalogue. Ce mode n'est pas filtré
silencieusement par la plateforme courante : le sélecteur de plateforme est retiré de ce mode
et son choix reste mémorisé pour le retour au catalogue. Les offres déjà présentes dans un
instantané frais peuvent enrichir la liste ; toute autre disponibilité se lit à l'ouverture
de la fiche, sans un éventail de 200 requêtes sur la liste personnelle.

La recherche de titre élargie est un acte explicite, pas une requête à chaque frappe. Elle
est nommée « Recherche TMDB », bornée et vérifiée par le même service d'offres. Une recherche
vide dans la sélection ne signifie jamais « indisponible sur cette plateforme ».

**Origine :** les 280 entrées Discover movie inspectées ne contiennent pas `origin_country` ;
les 261 entrées TV inspectées le contiennent. Ces comptes incluent les doublons entre cohortes.
Le filtre ne peut donc pas être annoncé gratuit en lectures supplémentaires pour les films.
Réutiliser `read_film_origins` et son cache uniquement lorsque le filtre est demandé ; une
préparation possédée enrichit une carte d'origines séparée pour les films manquants de la
génération, sans réinterroger Discover ni les offres. L'API annonce la préparation du filtre,
puis les origines non lues en cas de réponse partielle. La pagination fige aussi la révision
de cette carte. Aucun pays n'est inféré de `original_language`.

### 4.3 Cache, concurrence et exploitation

Le cache de catalogue est partagé par `(pays, locale TMDB, version de politique)` ; il porte
son `as_of` régional. Les filtres d'affichage n'ont pas chacun un constructeur. Les offres,
indépendantes de la langue, se partagent par identité typée et version de schéma ; on garde
uniquement les pays pris en charge dans la projection. Métadonnées de fiche et offres ont des
TTL séparés : le TTL actuel de fiche ne doit pas prolonger une offre au-delà de trois heures.

**Contrat temporel fermé le 01/12 :** toute lecture réussie porte `observed_at` et
`expires_at`, y compris une absence d'offre vérifiée. Le premier est pris au début de la
tentative HTTP réussie ; le second vaut ce premier instant plus la fraîcheur autorisée.
Une copie, une traduction, un hit de cache ou une publication ne changent aucun des deux.
La génération porte `published_at` séparément et `fresh_until = min(expires_at)` de toutes
ses dépendances Discover/offres, résultats négatifs compris. À l'égalité, c'est périmé.
L'échec d'une source ne renouvelle aucune observation. Une réponse arrivée en retard ne
remplace une observation plus récente que par une comparaison atomique qui l'autorise.

Un refresh relit seulement les dépendances expirées : il ne relance pas Discover si seules
des offres ont expiré. Une fraîcheur restante courte est publiée telle quelle ; aucune
marge artificielle ne provoque des lectures anticipées systématiques. Si elle expire avant
la publication, le résultat reste daté et n'entre jamais dans la tête fraîche. Le travail
est borné, sans boucle automatique cherchant indéfiniment une fenêtre fraîche. La rétention
physique de 24 h sert la consultation datée, pas la promesse de disponibilité actuelle.
L'API transmet l'heure de lecture et les échéances ; le navigateur compte la durée restante
sur son horloge monotone. Au retour de veille/focus, il revalide avant d'affirmer la fraîcheur.
Le chat, les cartes, Ce soir et les pages figées lisent le même verdict, sans TTL local ajouté.

Réutiliser les primitives [redis_claim](../../../apps/api/src/infrastructure/locks/redis_claim.py)
(`try_claim`, `held_claim`, libération conditionnelle), la gestion des tâches
[async_utils](../../../apps/api/src/infrastructure/async_utils.py) et leur drain de shutdown.
La construction longue ne passe pas telle quelle par
[shared_flight](../../../apps/api/src/infrastructure/utils/shared_flight.py) : son expiration
d'attente peut lancer une autre construction, même avec entretien du propriétaire.

Protocole de publication à intégrer et à prouver au niveau produit ; l'admission globale a
maintenant une preuve isolée sur Redis réel, distincte de cette future intégration :

- un token de propriétaire unique ; une génération monotone attribuée après acquisition ;
- une lease renouvelée, durée totale de construction bornée ; perte de lease = arrêt de
  tout travail ultérieur, annulation/attente des enfants, aucune publication ;
- écriture de l'instantané puis bascule de la tête dans un script Redis qui contrôle **à
  nouveau** le token et la génération. Une vérification suivie d'un SET séparé serait une course ;
- état de préparation horodaté ; une tâche enregistrée côté serveur survit à la fermeture du
  panneau, mais pas au shutdown du worker. Un crash permet une reconstruction après la lease,
  car il s'agit exclusivement de lectures publiques rejouables, jamais d'un appel LLM ;
- un clic « Actualiser » rejoint le travail en cours et respecte l'âge minimal de refresh.
  Il ne contourne ni la protection de l'instance ni la lease ;
- réponse `preparing` puis polling borné, uniquement tant que le panneau est visible ; absence
  de propriétaire/échec terminal n'entretient pas un polling infini ;
- une copie précédente reste consultable comme datée pendant la reconstruction, avec une
  borne de rétention proposée de 24 h. Ses offres périmées ne portent plus une promesse actuelle.
  Les anciennes générations paginées restent accessibles pendant cette même borne ; un
  jeton expiré déclenche un message de rechargement, pas une page d'une autre génération ;
- Redis indisponible : pas de construction massive multipliée par worker. Stream annonce
  l'indisponibilité temporaire ; une liste déjà affichée reste datée dans le navigateur. Les
  fiches unitaires continuent selon la résilience du service TMDB existant. Pas de cache disque
  personnel ni de nouveau cache mémoire persistant non borné.

Un résultat partiel ne remplace jamais silencieusement un ancien résultat complet. La dernière
génération complète est retenue séparément ; le nouveau partiel peut être affiché comme tel.
Ne jamais mélanger des offres anciennes dans une liste déclarée fraîche. Une réponse vide
avec toutes les lectures réussies peut, elle, remplacer légitimement une sélection antérieure.

**Admission globale fermée le 01/12 :** le shaper TMDB reste commun à Cinema, Stream,
détails et recherches. Sa borne d'attente et ses erreurs Redis laissent passer : il ne
constitue donc pas une limite dure. Un contrôleur d'admission du travail Stream, séparé du
shaper et partagé par les workers, borne l'ajout de charge : deux travaux actifs, quatre
tentatives HTTP simultanées et huit admissions par seconde, espacées sans réserve de rafale.
Avec deux travaux actifs chacun obtient au plus deux places ; seul, il peut utiliser les
quatre. Un travail lent ne prend ainsi pas toutes les places du second. Les envois déjà
partis se terminent dans leur borne avant rééquilibrage ; aucun envoi n'est abandonné en vol.

La même porte couvre catalogue, enrichissement d'origines et vérification de lots issus de
la recherche de titre. Une lecture unitaire interactive reste sur le client habituel.
Ces limites plafonnent la contribution Stream ; elles ne promettent pas une réservation
garantie pour Cinema ni un débit global TMDB absolu, puisque son shaper demeure permissif.
Chaque tentative, y compris un retry autorisé, prend sa place **après** le shaper et juste
avant le transport du client TMDB existant. Aucun retry supplémentaire ne se crée ici.
La tentative de fond a une borne murale dérivée du timeout TMDB, incluant la lecture du corps,
et sa place dure au-delà de cette borne ; un timeout d'inactivité HTTP seul ne suffit pas.
La réponse 429 et son `Retry-After` restent traités par le client existant.
[Source officielle](https://developer.themoviedb.org/docs/rate-limiting).

Une file FIFO dédupliquée par travail contient au plus 64 clés, pendant au plus 30 minutes
sans réarmer cette durée sur un join. La durée active maximale de 180 s commence à la prise
du travail. File pleine, attente expirée ou admission impossible donnent `deferred`, avec
raison et prochaine lecture permise ; jamais un faux catalogue vide. Le polling visible
s'arrête après sa fenêtre bornée ; l'utilisateur peut revenir consulter l'état. Aucune
coroutine par lecteur ne reste en attente : le drain enregistré est borné et ferme ses enfants.

Le registre d'admission est un petit état Redis atomique, à TTL, qui contient époque, file,
owners, échéances et rythme. Une perte de l'état, un état illisible ou un changement du
processus Redis impose une nouvelle époque et une quarantaine égale à la borne d'une
tentative plus sa grâce de fermeture : 11 s dans la preuve, pour 10 s + 1 s. Un ancien acteur
ne recrée jamais son époque disparue. Les opérations échouent sans envoyer si l'autorité est
indisponible ; les anciens appels sont annulés/attendus, aucune nouvelle tentative ni
publication n'est permise. Une restauration opérateur dans le même processus doit invalider
cet état avant réouverture ; la reprise silencieuse d'une ancienne sauvegarde n'est pas sûre.

Les simulations de 36 catalogues froids sans partage donnent environ 17 min 42 s au total
avec cette politique, contre 5 min 04 s dans le scénario où les ensembles d'offres se
partagent entre les six langues d'un pays. Ce dernier partage est une hypothèse explicite,
pas une couverture observée. La source uniformément lente peut faire expirer les travaux :
ils restent alors datés/partiels, sans reprise automatique en boucle. Paramètres, compromis,
preuves et frontières du protocole : [clôture du 01/12](2026-12-01-media-stream-closure.md).

### 4.4 Persistance et intégrité des listes

Migration additive : colonne `kind` avec défaut `movie` pour les lignes existantes, contrainte
sur les deux valeurs, unicité `(user_id, kind, tmdb_id)` à la place de l'unicité film. Conserver
UUID, dates et `alerted_airing_at`. Le verrou par compte protège le quota total films + séries.
L'ajout déjà effectué reste un succès même au quota plein.

Toutes les portes film historiques, `kept_ids`, les lecteurs d'alertes, l'accueil et les
airings doivent filtrer `kind=movie` explicitement. Une série ne peut jamais entrer dans un
rapprochement XMLTV film par égalité de numéro. La liste mixte dispose d'une porte distincte.
Le pays n'appartient pas à l'identité d'une œuvre conservée ; changer de pays ne la supprime pas.

Les préférences ajoutent vue/type par défaut, plateformes favorites et genres films/séries
séparés. Les plateformes favorites expriment un choix de recommandation, **pas des abonnements
déclarés ou détectés**. Une liste vide signifie toutes ; un filtre actif apparaît toujours.
Ces valeurs sont lues par les surfaces qui les proposent : pas de réglage stocké puis ignoré.

Downgrade : refuser explicitement si des séries sont présentes, avec procédure de sauvegarde
et retour documentée. Ne pas supprimer des données pour recréer l'ancienne unicité. Une montée
et un retour sans séries doivent être prouvés sur PostgreSQL jetable, chaîne de migration unique.

### 4.5 Assistant, registres, mémoire et voix

L'auto-save actuel est mono-contexte. Choix : wrappers d'outils distincts films/séries au-dessus
du même service Stream, pas une refonte du gestionnaire de contexte pour cette fonctionnalité.
L'assistant peut appeler les deux lectures pour une demande mixte.

- Ajouter `series` dans la taxonomie unique, son agent déclaré par les manifests, un contexte
  `series`, un `RegistryItemType.SERIES`, le type sémantique `tmdb_series_id`, une projection et
  une carte. Conserver les types/IDs film historiques.
- Lectures Stream films et séries, recherche/détail série, lecture/écriture de la liste série ;
  outils film existants conservés, détail film enrichissable en offres par la même porte.
  Les sorties passent par `structured_data` et `registry_updates` dans les deux moteurs.
- Catalogue froid dans le chat : l'outil retourne l'état de préparation et le lien Media,
  sans compter zéro résultat ni annoncer un futur message automatique. Un instantané périmé
  peut être décrit comme daté, jamais comme une disponibilité actuelle. Aucun polling LLM.
- Manifests complets : bornes, `context_key`, `context_save_mode`, modes Pipeline/ReAct,
  domaine, rate limit, métriques, politique de mutation existante pour conserver/retirer.
  La capacité Media retire tous les outils concernés du catalogue de tour.
- Le contenu TMDB reste externe/non fiable pour les modèles. Pas de HTML, instruction ou URL
  venant du fournisseur accepté comme code. Les cartes sont déterministes, les liens validés.
- Aller-retour de sérialisation sur tous les champs ; reprise HITL et « la deuxième série »
  résolvent l'élément réellement montré. Une disponibilité archivée reste datée ; toute
  question sur la disponibilité actuelle relit sa source.
- Aucun nouveau champ durable de `MessagesState`, aucune copie d'état par onglet, aucune
  extraction de goûts à partir d'une simple consultation. Cache public global, liste et
  préférences personnelles, contexte conversationnel et comptabilité restent distincts.
- Effacement du compte retire liste/préférences via les portes déjà déclarées ; reset de
  conversation ne les retire pas. Les nouvelles familles Redis sont déclarées GLOBAL ou
  USER_CACHE selon leur propriétaire, jamais choisies par le seul nom de clé.
- Le contrat téléphonique reste celui de `PHONE_DOMAINS` ; pas d'élargissement tacite. Vérifier
  l'offre effective des nouveaux outils dans Live direct et le catalogue partagé, sans créer
  une deuxième politique vocale. Les traductions backend emploient `zh-CN`, frontend `zh`.

## 5. IA, coûts, limites et sélection « Ce soir »

| Action | Modèle | Contexte fourni et garde |
|---|---|---|
| Catalogue, filtres, fiche, trailer, conservation, recherche de titre | Aucun | TMDB/Redis/PostgreSQL seulement ; ne pas assimiler zéro IA à zéro requête fournisseur. |
| Filtres en langage naturel | `media_curator` existant | Demande, vocabulaire des plateformes/types/vues/genres réellement disponibles, pays ; aucun catalogue de centaines d'œuvres. Valeurs inconnues signalées. |
| Pourquoi regarder | `media_curator` existant | Faits de l'œuvre concernée, synopsis entier admis par le parseur, auteurs/cast utiles, note et votes, langue ; aucune sélection inventée. |
| Traduire | `media_translation` existant | Texte lu sur le serveur, langue source et cible ; jamais du texte client arbitraire. Traduction uniquement au clic. |
| Ce soir | `media_curator` existant, un appel pour les raisons | Picks déterministes actuels plus au maximum un film et une série Stream ; le modèle écrit leurs raisons, sans changer IDs ou classement. |

La mesure `o200k_base` de huit fiches donne **209–289 tokens** pour une projection sémantique
avec synopsis entier de l'échantillon, contre **6 619–64 961 tokens** pour les réponses brutes
(crédits, traductions, offres internationales, etc.). Ce n'est pas une garantie pour toute
fiche ni une mesure de facturation d'un modèle. La sélection de 195 œuvres projetée avec
synopsis et plateformes représente 23 025 tokens : elle ne doit pas servir de contexte à un
bouton qui explique deux choix. Les tokens de prompt, schéma, sortie et éventuel raisonnement
s'ajoutent aux faits ; aucun tarif en euros n'est inventé à partir d'un modèle supposé.

La garde reste `fits_the_slot` : prompt rendu + schéma effectivement envoyé + budget de sortie
du slot + overhead déclaré doivent tenir dans la fenêtre effective. À éprouver avec six
langues, longs titres, synopsis maximaux, emoji/CJK et sortie tronquée. Ne pas raccourcir un
contexte nécessaire pour obtenir un chiffre bas ; refuser avant dépense si le slot est trop petit.
Les paramètres effectifs viennent des overrides de l'instance, pas du nom Gemini.

Le hook Media AI actuel ne fournit pas de timeout spécifique au client HTTP ; il hérite de
la borne générale du navigateur. Le plan publie donc les délais d'opération Media AI par une
route de métadonnées authentifiée, calculés par `run_bound_seconds`/`llm_call_timeout_seconds`
depuis les slots, comme les assists le font déjà. Le navigateur lit ces délais ; il ne coupe
pas un appel plus tôt que le réglage administrateur. Un transport perdu reste un résultat
inconnu et ne déclenche pas automatiquement un nouvel appel payé.

Toute dépense plateforme répond au quota du compte et au budget de l'instance. Le coût affiché
est celui du clic, ou « réponse conservée » ; échec payé et annulation restent comptabilisés.
Un cache ne dispense jamais des contrôles de capacité et de configuration. Les clés incluent
kind/ID, langue, version du prompt et digest des faits. Les raisons publiques ne promettent
aucune disponibilité ; les offres restent un bloc déterministe à TTL court. Les raisons
personnalisées incluent l'utilisateur et les préférences dans leur clé.

**Idempotence fermée le 01/12 :** le reçu d'un geste est durable en PostgreSQL, unique sur
`(user_id, request_id)`, commis avant tout appel de modèle. Il lie l'empreinte des paramètres
normalisés, un owner et le `run_id` comptable. Lui seul autorise l'exécution logique de
l'opération ; Redis ne garde que sa réponse et les caches publics. Les 64 livraisons
concurrentes éprouvées n'ont admis qu'une exécution, y compris après perte du cache.
Un reçu existant se consulte sans réexécuter, même après expiration du résultat conservé.
Une même identité avec des paramètres différents est refusée avant dépense.

Les états durables sont `admitted`, `succeeded`, `failed`, `unknown`. `admitted` signifie
« opération prise en charge », pas « fournisseur effectivement facturé ». Une perte du
propriétaire ou un délai dépassé peut rendre l'issue inconnue, jamais transmettre l'autorité
à un autre exécuteur. Le propriétaire initial peut encore déposer son résultat tardif sous
son token. Crash après commit mais avant envoi : cette tentative peut rester sans résultat
et sans dépense ; aucune reprise automatique ne devine qu'elle n'a pas été envoyée.
PostgreSQL indisponible ou commit non acquitté : pas d'appel. Une fois l'appel engagé, une
erreur de stockage/comptabilité ne déclenche pas une autre génération.

`request_id` devient obligatoire pour **tous** les clics IA Media, TV/Cinema compris ; un
ancien client sans ID reçoit un refus explicite invitant à recharger, avant modèle. Le
front conserve le même UUID pour le geste en cours, y compris une double activation, un
timeout ou une réouverture. `GET /media/ai/requests/{request_id}` consulte l'issue ; le
polling ne rejoue jamais le POST. Deux nouveaux gestes explicitement distincts peuvent
payer deux opérations ; on retire la coalescence par simples paramètres, qui confondrait
une nouvelle intention avec une livraison répétée. Les comptes restent indépendants.

La réponse personnelle reste en Redis pendant au plus 24 h. Sa disparition donne
`result_available=false` avec l'issue durable ; elle n'efface pas le reçu. Les petits reçus
sans texte personnel restent jusqu'à la suppression du compte, résistent au reset de
conversation et au retrait de Media AI. Les lectures d'issue restent disponibles au
propriétaire lorsque la capacité de produire est coupée. La suppression du compte cascade.
Limiter les admissions au niveau HTTP et observer lignes/octets ; aucune purge par âge
ne recrée une autorisation avec un ancien identifiant.

Le reçu réutilise la comptabilité de `door.py` et `bill_captured_usage`, avec le `run_id`
stable du propriétaire : ce n'est pas un nouveau registre financier. Le replay affiche le
coût connu de l'opération initiale, sans l'additionner à nouveau. Une dépense dont le relevé
est perdu reste inconnue, jamais zéro. La garantie est l'absence de seconde exécution
logique provoquée par un rejeu, pas une garantie d'exactitude de facturation du fournisseur
après crash. Les retries sûrs du SDK restent ceux de la politique native existante.
Contrat complet et cas d'échec : [clôture du 01/12](2026-12-01-media-stream-closure.md).

Pour Ce soir, les plateformes favorites et genres explicites bornent la sélection, sans
profil de goûts supposé. Un candidat est classé d'abord par appartenance à la liste personnelle,
puis par note crédible/votes, avec départage stable. Pas de repli vers une plateforme exclue
sans l'indiquer. Le service reste unique pour Media et la carte d'accueil. L'accueil lit
seulement un instantané Stream frais déjà disponible ; il n'amorce pas 236 appels au chargement
du dashboard. Un clic Media peut préparer le catalogue puis proposer de relancer Ce soir.
La [carte récente](2026-11-30-media-home-card.md) conserve ses priorités TV et ses liens exacts.

## 6. Parcours, mobile et accessibilité

1. **Entrée** : trois onglets dans Media. Aucun provider demandé au compte. Le pays est visible
   et distinct de la langue. Premier écran : contrôles compacts et première rangée d'œuvres.
2. **Choix** : « Toutes les plateformes » ou une plateforme, Films/Séries/Tous, vue ; filtres
   secondaires regroupés dans les primitives existantes. Pas de ruban horizontal de huit logos.
   Plateformes favorites utilisées explicitement pour Ce soir ; aucun filtre caché au catalogue.
3. **Carte** : affiche, titre, Film/Série, note avec votes et plateformes vérifiées. Deux badges
   maximum à première vue, puis « +n » avec toutes les plateformes accessibles dans la fiche.
   Compter les marques après fusion des variantes, pas les abonnements commerciaux.
4. **Fiche** : affiche/synopsis d'abord, offres régionales et fraîcheur, faits et personnes,
   trailer officiel, lien « Voir les offres sur TMDB », attribution TMDB/JustWatch. Pas de
   bouton « Regarder » prétendant ouvrir directement Netflix. Aucun autoplay ni embed tiers
   chargé avant un acte ; lien externe sûr comme le socle existant.
5. **À voir** : action partagée immédiatement entre Cinema, Stream, fiches et accueil. Un seul
   propriétaire du writer au niveau Media, clés typées, rollback visible, dernier souhait
   conservé malgré les réponses inversées. Les lignes indisponibles restent conservées.
6. **IA** : actions distinctes du filtre/recherche ordinaire, état occupé et coût rendu lisibles.
   Les erreurs de quota ne bloquent ni la lecture ni la liste personnelle.
7. **Retour/lien direct** : type+ID+pays de l'offre montrée conservés ; la fiche s'ouvre même
   hors de la page chargée. Un lien avec pays explicite ouvre un contexte régional visible
   sans modifier les préférences durables. Anciens liens film et émission inchangés.

Primitives : `Tabs`, `FittedSelect`, `Segmented`, `MediaImage`, `WatchToggle`, feuille Media,
retry et hooks API existants. Extraire seulement des sous-composants cohérents de la fiche
Cinema ; garder un adaptateur film évite un composant géant conditionnel.

États à concevoir avant le rendu : chargement froid, rafraîchissement gardant les lignes,
sélection vide, filtres sans résultat, source partielle, pays non couvert, clé indisponible,
perte Redis, fiche 404, offres périmées, image cassée, absence de trailer, erreur de conservation.
Un changement pays/langue/filtre rend les réponses en vol obsolètes et ne repeint pas le nouveau
contexte avec l'ancien. Un panneau masqué arrête polling et requêtes évitables.

Qualification requise : 320/390/768/1280 px, 390×844, tailles de texte utilisateur et zoom 200 %,
six langues, titres longs, clair/sombre, clavier et retour de focus exact après fiche. Les
contrôles occupés gardent le focus ; les noms accessibles traduits restent stables. Aucun
contrôle icon-only sans nom, aucun débordement horizontal ou titre tronqué comme seul accès
à l'information. axe complète, sans remplacer, les assertions comportementales. Les preuves
visuelles de Media antérieures ne valent pas validation de ce troisième onglet.

## 7. Impacts et risques

| ID / niveau | Impact et défaut possible | Prévention et preuve attendue |
|---|---|---|
| R01 critique | Film et série de même numéro fusionnés ; suppression erronée | WorkRef partout, unicité triple, deux lignes réelles en PostgreSQL, cartes et URLs distinctes. |
| R02 élevé | Offre payante présentée gratuite ou attribuée à la mauvaise plateforme | Vérification du tuple régional, contre-exemple France.tv, chaînes tierces en fixtures négatives. |
| R03 élevé | Rafale froide multi-workers, timeout puis double construction | Admission globale stricte, partage des places, file bornée, quarantaine de reprise, lease et publication fencées ; preuve Redis isolée puis tests d'intégration produit. |
| R04 élevé | Offres périmées rendues actuelles | Échéance immuable de chaque observation, minimum des dépendances, frontière exacte et CAS ; 120 combinaisons de projection éprouvées. |
| R05 élevé | Alertes TV traitant une série comme un film | Projection movie explicite dans tous les lecteurs, test même ID, absence d'alerte série. |
| R06 élevé | Catalogue vide interprété comme panne ou inversement | Cache d'un vide valide ; sources partielles nommées ; payload malformé refusé ; compte exact borné. |
| R07 élevé | Migration ou downgrade perdant des œuvres | Préservation des UUID, reprise idempotente, downgrade refusé avec séries, replay PostgreSQL. |
| R08 élevé | Séries inaccessibles au planner/ReAct ou contexte perdu | Chaîne complète taxonomie → manifests → registry → contexte → cartes, boot assert et tests des deux moteurs. |
| R09 élevé | IA implicite, double coût ou contexte mutilé | Zéro modèle sur GET, reçu PostgreSQL par compte/geste, commit avant effet, aucun transfert après issue inconnue ; comptabilité et fenêtre natives. |
| R10 moyen | Pays/langue confondus ; tarifs/âge incorrects | Pays explicite, normalisation centrale, données régionales, FR/en et CN/fr croisés. |
| R11 moyen | Onglets et liste optimiste désynchronisés | Writer commun, clés typées, réponses inversées, invalidation des lecteurs et rollback. |
| R12 moyen | Nouvelle génération entre deux pages = doublons/manques | Jeton de génération, ordre total, lecture stable, rechargement explicite si expirée. |
| R13 moyen | Filtre origine/genre éliminant les œuvres inconnues sans le dire | Genres typés, origine réelle, exclusions non vérifiables publiées ; total de sélection seulement. |
| R14 moyen | Régression du dashboard récent ou latence supplémentaire | Stream cache-only dans la carte, picks communs, compteurs et liens typés, tests MediaCard/media-home. |
| R15 moyen | Contrôle illisible sur téléphone ou perte de focus au refresh | Composants existants, parcours réel de trois onglets, images décodées, zoom et tests clavier multilingues. |
| R16 moyen | URLs/texte fournisseur interprétés ou secrets loggés | Proxy existant, allowlist hôtes/chemins, données externes, logs sans titres/requêtes/clés. |
| R17 moyen | Indisponibilité fournisseur/CN cachée par un repli FR | Refus explicite par source/région, pas de repli géographique. |
| R18 moyen | Documentation, cartes de domaines, métriques incomplètes | MAJ des registres, guides et six langues des maps ; panel consommant chaque nouvelle métrique. |

Pas de nouvelle dépendance prévue. Aucun scheduler périodique ni droit OAuth streaming.
Les nouvelles métriques restent bornées : étapes de construction, cache, candidats/rejets,
sources partielles, durée, pertes de lease, âge de génération ; noms d'œuvres, IDs et requêtes
ne deviennent pas des labels. Les mesures sont consommées par le dashboard Media/alertes
pertinentes et exportées à zéro lorsqu'une alerte le requiert.

## 8. Auto-évaluation honnête

| Critère demandé | Verdict de l'analyse |
|---|---|
| Périmètre et arbitrages suffisamment complets pour démarrer | Oui : contrats, identités, fournisseur, parcours et séquence TDD sont explicités. Aucune décision métier bloquante laissée implicite. |
| Hypothèses confrontées au code | Les portes retenues ont été inspectées. Le shaper permissif et l'idempotence Workbench Redis ne portent pas les nouvelles garanties ; les contrats d'admission et de reçu durable sont éprouvés à part. Leur intégration produit reste à créer et à qualifier. |
| Hypothèses fournisseur contre-vérifiées | Oui pour l'échantillon daté : 556 réponses HTTP 200, dont un contre-exemple de filtrage et les sept offres France.tv. Pas une garantie de couverture mondiale ni d'exhaustivité. |
| Tokens, coûts, quotas et registres cadrés | Oui au niveau conception ; dimensionnement local mesuré, pas d'appel IA payé. Prix et modèles effectifs de production non audités. |
| Responsive et accessibilité intégralement qualifiés | Non : critères et scénarios fixés ; aucune UI Stream n'existe à tester. |
| Trois réserves de la revue fermées | Oui au niveau conception : échéance non renouvelable par copie ; admission d'instance avec reprise fermée ; reçu PostgreSQL conservé après perte de Redis. Les simulations incluent leurs contre-exemples. |
| Plan et tests prêts à guider le développement | Oui. L2/L3/L6/L9 portent les nouveaux contrats et leurs tests adverses ; aucun de ces trois arbitrages n'est reporté à l'implémentateur. |
| Généricité et dimensionnement | Identité typée et échéances communes à tous les consommateurs, admission par catégorie de travail, reçu par opération Media. Deux constructeurs évitent le blocage par une source lente ; le débit choisi borne la charge sans prétendre être un optimum universel. |
| Conviction sur cette conception | Oui, avec un périmètre précis : les trois défauts identifiés sont résolus et éprouvés en laboratoire. Aucun résultat de laboratoire ne qualifie une fonctionnalité encore absente pour la production. |

Restent à démontrer pendant l'implémentation : branchement de ces contrats dans le cache et
la porte IA réels, migrations et concurrence des repositories produit, contextes dans les deux moteurs, rendu des six
langues et qualité des raisons sur les slots choisis par l'instance. Les tests existants verts
qualifient le socle inspecté ; ils ne constituent pas une livraison de Stream.
