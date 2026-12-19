# Le fil — plan d'exécution

> **Pour l'agent qui exécute :** exécuter ce plan tâche par tâche, INLINE, avec
> `superpowers:executing-plans` — jamais de sous-agent (règle du propriétaire). Chaque étape a une case
> `- [ ]` à cocher ; le **journal** en fin de document est la vérité de l'avancement. Si tu reprends ce
> chantier dans une autre session ou sur un autre compte, lis d'abord la section **Reprendre**.

**But :** une page « Fil » (`/[lng]/dashboard/feed`) : une seule liste de cartes, de la plus récemment
ajoutée à la plus ancienne, sur vingt types d'éléments du contexte de la personne et de l'application.

**Architecture :** domaine serveur en lecture seule `apps/api/src/domains/feed/`, sans aucun appel de
modèle. Une **mise à jour** (à l'échéance de l'intervalle choisi pendant que la page est visible, ou par le
bouton) lit les fournisseurs, garde leurs réponses dans Redis et inscrit les clés nouvelles dans la table
`feed_entries` (clé d'occurrence, date d'ajout, retrait). Un **affichage** relit les données propres à LIA en
base, l'une après l'autre, prend les réponses gardées, ne montre que les clés inscrites et non retirées,
puis mélange les catégories à l'intérieur des lots de même heure.

**Pile :** FastAPI, SQLAlchemy 2 async, Alembic, Redis, Pydantic 2 ; Next.js 16, React 19, zod,
react-i18next, vitest, Playwright.

**Spécification (décisions et analyse) :** `docs/superpowers/plans/2026-12-14-le-fil-analyse.md`
(§1 sources et textes, §2 conception, §3 arbitrages du propriétaire). Ce plan l'exécute ; lire les deux.

---

## Contraintes globales

Règles du dépôt (`CLAUDE.md`, `apps/web/CLAUDE.md`) et du propriétaire. Les secondes viennent d'une
mémoire personnelle qu'un autre compte n'a pas : elles sont recopiées ici et valent pour chaque tâche.

**Méthode**
- Inline, sans sous-agent ; aucune action git (le propriétaire indexe et commite : lister les fichiers neufs).
- Travailler sur l'arbre de travail de `main`, sans commit.
- Avant tout contournement laborieux ou tout écart à ce plan : présenter la limite (constat, preuve,
  option simple, option lourde, recommandation) et attendre la décision.
- Avertir quand un changement touche un choix de conception (ADR, règle de `CLAUDE.md`).
- Distinguer le prouvé du supposé ; un compte rendu cite sa preuve (commande, résultat).
- TDD : test rouge, code, test vert. Ne jamais coder en dur dans un test un seuil lu dans `settings`.
- Revue adversariale à froid de chaque fichier touché en fin de lot.
- Une estimation se fait au rythme réel de l'agent (heures continues), jamais en journées humaines.

**Fonctionnel (arbitré)**
- Zéro appel de modèle, zéro jeton. Le seul coût plateforme est la météo, par sa porte déjà comptée.
- Carte : icône du type, titre, heure et date d'AJOUT au fil, descriptif utile (l'heure propre de
  l'élément y figure), illustration (météo, TV, cinéma, Stream, News, santé, image partagée).
- Une fonctionnalité non activée (capacité d'instance ou interrupteur de la personne), lue au moment de
  l'appel : ni carte ni filtre.
- E-mails seulement si l'analyse de boîte est active ; priorité lue par `mail_analysis/panel.judged`
  (jamais la colonne brute), urgent ou important.
- Notifications proactives (initiatives, moments compris), discussions et intérêts : cartes NON cliquables.
- Santé : une carte par JOUR CLOS. Stream : sortie TMDB dans la profondeur ; non préparé → le dire.
- Mélanger les catégories : aucune voisine du même type quand c'est évitable.
- Retrait : bouton au bureau, glissement neutre au téléphone, « Annuler », retirés retrouvables dans les
  réglages. Repère « Nouveau depuis ta dernière visite ». Types masqués : jamais lus.
- Écartés : regroupement des rafales, actions rapides, pouce haut ou bas.

**Technique**
- ADR-304 : aucune session ouverte pendant un appel fournisseur ; sources locales l'une après l'autre.
- ADR-317 : les journaux portent des faits (comptes, codes, identifiants), jamais un texte.
- ADR-185 : totaux exacts, coupures dites. ADR-292 : `used | empty | unavailable`, jamais confondus.
- ADR-280 : capacité lue à l'appel. ADR-323 : aucun texte traduit côté serveur (`label_key` + valeurs).
- JSONB : toujours un NOUVEAU dict, jamais une mutation en place.
- Toute valeur réglable : constante dans `core/constants.py`, champ de `Settings`, gabarits `.env*.example`
  ET les quatre fichiers vivants (`.env`, `.env.prod`, `.env.demo-instance`, `.env.demo-instance.prod`),
  sans jamais afficher une ligne de ces fichiers.
- Six langues (en, fr, de, es, it, zh) ; `zh` duplique `_one` ; espaces insécables françaises avant
  « : ; ? ! » ; tutoiement en fr, de, zh. Toute fonctionnalité visible a sa section de FAQ dans les six.
- Interface : téléphone d'abord (390×844, premier contenu au premier écran) ; en-tête sur UNE ligne ;
  filtres repliés (`ui/list-toolbar.tsx`), aucune rangée en défilement horizontal ; titre + icône
  `text-primary` ; panneaux `rounded-surface`, contrôles `rounded-lg` ; aucune `font-family` ; image en
  tête pleine largeur au téléphone ; preuve À L'IMAGE (390, 320, 1280 px × clair, sombre, OLED, contenu
  réel et long) avant tout compte rendu.
- Preuves runtime dans l'environnement Docker de dev, sur le compte de preuve, jamais celui du propriétaire.
- vitest se lance depuis PowerShell (sous Git Bash, `vi.mock` est ignoré). Les tests d'intégration se
  lancent sur l'hôte (PostgreSQL + Redis jetable sur /15), jamais dans `lia-api-dev`.

## Points d'attention

Les cinq situations que les tests des tâches doivent couvrir en priorité (chaque ligne a son test dans la
tâche qui possède le code) :

1. Compte presque vide (rien de connecté) : page vide qui explique quoi activer, jamais un blanc (T18).
2. Sources bavardes (centaines de SMS ou d'articles) : plafonds par source, `cut` dit, mélange lisible,
   réponse bornée (T7, T11, T12).
3. Minuit et changement d'heure : jour clos de santé, météo aujourd'hui/demain, tâches à date seule ;
   prouvé en Europe/Paris aux dates de changement et dans un fuseau éloigné d'UTC (T12, T14, T15).
4. Boîte mail changée (autre compte ou fournisseur) : aucune ligne de l'ancienne boîte (T11).
5. Page laissée ouverte des heures ou Redis indisponible : au plus une mise à jour par intervalle ; Redis
   en panne → sources distantes `unavailable` à l'affichage, jamais un appel fournisseur par affichage (T7).

---

## Carte des fichiers

Serveur (neuf), sous `apps/api/src/domains/feed/` :
`constants.py` (`FeedKind`, formats de clés), `schemas.py`, `models.py` (`FeedEntry`), `repository.py`,
`preferences.py`, `kept.py` (réponses gardées), `mixing.py`, `service.py`, `router.py`, `sources/base.py`,
`sources/registry.py`, une source par module : `initiatives.py`, `interests.py`, `discussions.py`,
`routines.py`, `reminders.py`, `workboard.py`, `meetings.py`, `sms.py`, `mail.py`, `news.py`,
`health.py`, `peers.py`, `calendar.py`, `tasks.py`, `birthdays.py`, `weather.py`, `tv.py`, `cinema.py`,
`stream.py`. Plus `apps/api/src/core/config/feed.py`, `apps/api/src/domains/users/feed_preferences_columns.py`,
la migration, `apps/api/tests/unit/domains/feed/**`, `apps/api/tests/integration/domains/feed/**`.

Serveur (modifié) : `core/constants.py`, `core/config/__init__.py`, `feature_switches/registry.py`,
`system_settings/models.py`, `api/v1/routes.py` (inclusion + `features.feed_enabled`),
`users/models.py` (mixin), `users/user_data_map*.py`, `users/user_column_map.py`,
`users/account_deletion_service.py`, `infrastructure/database/registry.py`,
`infrastructure/cache/key_families.py`, `infrastructure/startup/registries.py`,
`shared/consultation_surfaces.py`, `agents/effects/user_data_readers.py`,
`agents/effects/direct_client_callers.py`, éventuellement un lecteur ajouté dans
`proactive_discussions` et dans `peers` si aucun n'existe pour « reçus depuis ».

Web (neuf), sous `apps/web/src/` : `app/[lng]/dashboard/feed/page.tsx`, `types/feed.ts`,
`lib/feed/{schemas,availability,kinds,targets,schedule,days}.ts`, `hooks/useFeed.ts`,
`hooks/useFeedPreferences.ts`, `hooks/useFeedDismissal.ts`,
`components/feed/{FeedPage,FeedCard,FeedIllustration,FeedFilters,FeedNewMarker}.tsx`,
`components/settings/FeedSettings.tsx`, tests à côté (`__tests__`), `apps/web/e2e/smoke/feed-*.spec.ts`,
`apps/web/e2e/fixtures/feed.ts`.

Web (modifié) : `lib/dashboard-nav.ts`, `lib/dashboard-nav-icons.ts`,
`components/dashboard/offered-destinations.ts`, `styles/globals.css` (`--breakpoint-dock` si S1 l'exige),
`components/ui/swipe-row.tsx`, `lib/settings-sections.ts`, `lib/settings-search.ts`,
`lib/settings-section-icons.ts`, `components/settings/settings-section-registry.tsx`,
`lib/answer-origins.ts`, `locales/*/translation.json`, la FAQ.

Documentation et configuration : `docs/architecture/ADR-422-*.md`, `docs/architecture/ADR_INDEX.md`,
`docs/technical/FEED.md`, `docs/INDEX.md`, `docs/knowledge/`, `apps/web/src/data/maps/*.json`,
`CLAUDE.md` (pointeur) puis `AGENTS.md` (généré), `infrastructure/observability/grafana/dashboards/25-briefing.json`,
gabarits `.env*.example` et les quatre `.env` vivants.

---

## Interfaces partagées (définies une fois, utilisées partout)

```python
# domains/feed/constants.py
class FeedKind(StrEnum):  # ordre = ordre d'affichage des filtres et départage du mélange
    EMAIL = "email"; EVENT = "event"; TASK = "task"; SMS = "sms"; REMINDER = "reminder"
    BIRTHDAY = "birthday"; WEATHER = "weather"; TV = "tv"; CINEMA = "cinema"; STREAM = "stream"
    NEWS = "news"; MEETING = "meeting"; WORKBOARD = "workboard"; HEALTH = "health"
    INITIATIVE = "initiative"; DISCUSSION = "discussion"; INTEREST = "interest"; ROUTINE = "routine"
    PEER_MESSAGE = "peer_message"; PEER_SHARE = "peer_share"
FEED_ITEM_KEY_MAX_LENGTH: Final = 512
SELF_RECORDING_KINDS: Final = frozenset({FeedKind.WEATHER})  # leur porte s'inscrit déjà au registre
NOT_CLICKABLE_KINDS: Final = frozenset({FeedKind.INITIATIVE, FeedKind.DISCUSSION, FeedKind.INTEREST})

# domains/feed/schemas.py (Field(description=…) sur chaque champ)
SourceStatus = Literal["used", "empty", "unavailable"]
class FeedFact(BaseModel): label_key: str; values: dict[str, str | int | float | bool | None]
class FeedIllustration(BaseModel):
    type: Literal["image", "weather", "health_series", "platforms"]; url: str | None; data: dict[str, JsonValue]
class FeedTarget(BaseModel):
    type: Literal["calendar_event", "mail", "task", "sms", "reminders", "contact", "weather", "media",
                  "news_article", "meeting", "workboard_ticket", "health", "routines", "peer_messages",
                  "peer_share"]
    params: dict[str, str]
class FeedCardDraft(BaseModel):
    kind: FeedKind; item_key: str; variant: str | None; occurred_at: AwareDatetime | None
    title: str; excerpt: str | None; facts: list[FeedFact]
    illustration: FeedIllustration | None; target: FeedTarget | None
class FeedCard(FeedCardDraft): added_at: AwareDatetime
class FeedKindTotal(BaseModel): kind: FeedKind; status: SourceStatus; total: int | None; truncated: bool
class FeedResponse(BaseModel):
    cards: list[FeedCard]; totals: list[FeedKindTotal]; built_at: AwareDatetime | None
    next_refresh_at: AwareDatetime | None; seen_at: AwareDatetime | None
    refresh_minutes: int; depth_days: int; cut: bool
class FeedEntryRef(BaseModel): kind: FeedKind; item_key: str  # max_length=FEED_ITEM_KEY_MAX_LENGTH
class FeedSeenRequest(BaseModel): up_to: AwareDatetime
class FeedDismissedResponse(BaseModel): cards: list[FeedCard]

# domains/feed/sources/base.py
@dataclass(frozen=True, slots=True)
class SourceContext:
    user: User; zone: ZoneInfo; language: str; now: datetime; since: datetime; preferences: FeedPreferences
@dataclass(frozen=True, slots=True)
class SourceResult:
    kind: FeedKind; status: SourceStatus; cards: tuple[FeedCardDraft, ...]; total: int | None; truncated: bool
def capped(kind: FeedKind, drafts: Sequence[FeedCardDraft], total: int, cap: int) -> SourceResult: ...
class FeedSource(Protocol):
    kind: ClassVar[FeedKind]
    remote: ClassVar[bool]            # True : `prepare` atteint un fournisseur, à la mise à jour seulement
    async def available(self, ctx: SourceContext) -> bool: ...
    async def prepare(self, ctx: SourceContext) -> JsonValue: ...   # sources distantes : réponse gardée
    async def read(self, ctx: SourceContext, kept: JsonValue | None) -> SourceResult: ...
```

Clés d'occurrence (`item_key`, ≤ 512 caractères) : initiative `hb:{id}` ; intérêt `in:{id}` ; discussion
`di:{id}` ; passage de routine `run:{run_id}` ; routine à venir `next:{action_id}:{instant ISO}` ; rappel
`{id}:{échéance ISO}` ; workboard `{ticket_id}:{event_id}` ; réunion `{id}` ; SMS `{id}` ; e-mail
`{provider}:{binding}:{message_id}` ; News `{article_id}` ; santé `{date locale}` ; message de pair `{id}` ;
partage `img:{id}` / `cap:{id}` / `acc:{id}` ; RDV `{provider}:{calendar_id}:{event_id}` (occurrence) ;
tâche `{provider}:{list_id}:{task_id}` ; anniversaire `{contact_id}:{année}` ; météo `day:{date}:today`,
`day:{date}:tomorrow`, `official:{id}`, `lia:{firing_id}` ; TV `{broadcast_id}` ; cinéma `{tmdb_id}` ;
Stream `{kind}:{tmdb_id}`.

Fenêtres : passé = instant propre ≥ `ctx.since` (maintenant − profondeur) ; à venir = jusqu'à
`now + settings.feed_upcoming_hours` (cinéma : `feed_cinema_days`) ; santé = jours clos de la profondeur.

Tons et icônes web (repris des cartes de l'Accueil) : e-mail emerald, RDV violet, tâche teal, SMS sky,
rappel amber, anniversaire rose, météo sky, TV / cinéma / Stream / News indigo, réunion indigo, workboard
orange, santé red, initiative / discussion / intérêt / routine fuchsia, pairs rose.

---

## Phase A — Socle serveur

### T1 — Constantes, réglages, capacité, drapeau publié

**Fichiers :** modifier `apps/api/src/core/constants.py`, `core/config/__init__.py`,
`domains/feature_switches/registry.py`, `domains/system_settings/models.py`, `api/v1/routes.py` ;
créer `core/config/feed.py` ; tests `apps/api/tests/unit/domains/feed/test_feed_settings.py`.

**Produit :** `settings.feed_enabled`, `feed_source_cap`, `feed_response_cards_max`,
`feed_source_timeout_seconds`, `feed_forced_refresh_min_interval_seconds`, `feed_upcoming_hours`,
`feed_cinema_days`, `feed_entries_retention_days`, `feed_kept_grace_seconds` ;
`PlatformCapability.FEED` ; `features.feed_enabled` dans `/config`.

- [ ] Écrire `test_feed_settings.py` : les défauts valent les constantes (`FEED_REFRESH_MINUTES_DEFAULT == 60`,
  `FEED_DEPTH_DAYS_DEFAULT == 14`, `FEED_REFRESH_MINUTES_CHOICES == (15, 30, 60, 240, 720, 1440)`,
  `FEED_DEPTH_DAYS_CHOICES == (1, 7, 14, 30)`) ; chaque champ refuse hors bornes ;
  `CAPABILITY_SPECS[PlatformCapability.FEED].route_enforced is True` et `env_flag == "feed_enabled"`.
- [ ] Lancer : `cd apps/api && .venv/Scripts/pytest tests/unit/domains/feed/test_feed_settings.py -q` → échec.
- [ ] Constantes (`FEED_*_DEFAULT`, choix, `FEED_CACHE_PREFIX = "feed:v1"`, `RATE_LIMIT_FEED_READS_PER_MINUTE`,
  `RATE_LIMIT_FEED_WRITES_PER_MINUTE`) ; `FeedSettings` sur le modèle de `core/config/activity.py`, ajouté
  au MRO ; `SystemSettingKey.CAPABILITY_FEED_ENABLED` (vérifier sur la migration qui a ajouté
  `capability_news_enabled` si une clé exige une migration) ; `CapabilitySpec(family="media",
  env_flag="feed_enabled", setting_key=…, route_enforced=True)` ; `"feed_enabled"` dans le bloc
  `features` de `/config` à côté de `activity_timeline_enabled`.
- [ ] Relancer → vert ; `task lint:backend` vert (gardes de capacités comprises).

### T2 — Table des entrées, colonne de préférences, migration, RGPD

**Fichiers :** créer `domains/feed/models.py`, `domains/users/feed_preferences_columns.py`, la migration
`apps/api/alembic/versions/2026_12_..-<rev>_feed_entries_and_preferences.py` ; modifier
`domains/users/models.py` (mixin dans `User`), `infrastructure/database/registry.py`,
`users/user_data_map.py` (ou un module `user_data_map_*.py` thématique), `users/user_column_map.py`,
`users/account_deletion_service.py` ; tests `tests/integration/domains/feed/test_feed_entry_model.py`.

**Produit :** `FeedEntry(Base, UUIDMixin)` : `user_id` FK `users.id` `ondelete="CASCADE"`,
`kind` `String(32)`, `item_key` `String(512)`, `added_at` et `dismissed_at` `DateTime(timezone=True)`,
`UniqueConstraint("user_id", "kind", "item_key", name="uq_feed_entries_item")`,
`Index("ix_feed_entries_owner_added", "user_id", "added_at", "id")` ; `User.feed_preferences`
(`JSONB`, nullable).

- [ ] Test d'intégration : insérer deux fois la même clé lève `IntegrityError` ; supprimer l'utilisateur
  supprime ses entrées ; `feed_preferences` NULL par défaut.
- [ ] Lancer (`task test:backend:integration` ciblé sur le fichier) → échec.
- [ ] Modèle, mixin, migration (descend de la tête du moment : `alembic heads` ; aujourd'hui
  `b81e4c7d2f95`), enregistrement, classement RGPD (table purgée, export exclu avec la raison « état
  d'interface sans contenu », colonne `_PREFERENCE`), instruction de purge.
- [ ] Relancer → vert ; `task db:migrate:replay-check` vert ; `test_user_data_map_guard` vert.

### T3 — Préférences, routes, câblage, famille Redis

**Fichiers :** créer `domains/feed/constants.py` (`FeedKind` et les constantes du domaine, voir
« Interfaces partagées »), `domains/feed/preferences.py`, `domains/feed/router.py` ; modifier
`api/v1/routes.py`, `infrastructure/cache/key_families.py` ; tests `test_preferences.py`, `test_router_preferences.py`.

**Produit :**
```python
class FeedPreferences(BaseModel):  # frozen
    refresh_minutes: int; depth_days: int; hidden_kinds: tuple[FeedKind, ...]; seen_at: AwareDatetime | None
class FeedPreferencesUpdate(BaseModel):  # extra="forbid"
    refresh_minutes: int | None; depth_days: int | None; hidden_kinds: list[FeedKind] | None
def read_feed_preferences(raw: Mapping[str, Any] | None) -> FeedPreferences      # tolérant
async def save_feed_preferences(user_id: UUID, update: FeedPreferencesUpdate) -> FeedPreferences
async def advance_seen(user_id: UUID, up_to: datetime) -> None                    # monotone
router = APIRouter(prefix="/feed", tags=["Feed"],
                   dependencies=[*capability_dependencies(PlatformCapability.FEED), Depends(feed_read_rate)])
GET /feed/preferences -> FeedPreferences ; PUT /feed/preferences -> FeedPreferences
```
Limiteurs : `create_user_rate_limiter` (`infrastructure/rate_limiting/user_limiter.py`), modèle
`news/api_access.py`.

- [ ] Tests : `read_feed_preferences(None)` rend les défauts ; une valeur hors choix stockée est
  remplacée par le défaut ; un type inconnu stocké est ignoré ; `FeedPreferencesUpdate` refuse un
  intervalle hors choix (422) et une clé inconnue ; `save` écrit un nouveau dict (garde JSONB) ;
  `advance_seen` ne recule jamais ; routes : 200 propriétaire, capacité coupée → refus, auth requise.
- [ ] Lancer → échec.
- [ ] Implémenter ; inclure le routeur sous `if getattr(settings, "feed_enabled", False)` ; déclarer
  `"feed:v1": KeyScope.USER_CACHE`.
- [ ] Relancer → vert ; `test_redis_key_family_guard` vert ; `task lint:backend` vert.

## Phase B — Cœur

### T4 — Types, schémas, protocole des sources, registre

**Fichiers :** créer `domains/feed/schemas.py`, `sources/__init__.py`, `sources/base.py`,
`sources/registry.py` (`FeedKind` vient de T3) ; tests `test_schemas.py`, `test_source_base.py`.

**Produit :** les interfaces partagées ci-dessus ; `FEED_SOURCES: dict[FeedKind, FeedSource]` (vide,
rempli par T8 à T16) ; `capped(...)`.

- [ ] Tests : `capped` garde les `cap` premières cartes, `total` exact, `truncated` vrai au-delà, statut
  `empty` sans carte ; `FeedCardDraft` refuse un `item_key` de 513 caractères ; `FeedEntryRef` idem.
- [ ] Lancer → échec ; implémenter ; relancer → vert.

### T5 — Mélange

**Fichiers :** créer `domains/feed/mixing.py` ; test `test_mixing.py`.

**Produit :** `order_cards(cards: Sequence[FeedCard]) -> list[FeedCard]`.

Règle : lots = cartes de même `added_at`, du plus récent au plus ancien. Dans un lot, glouton : parmi
les types restants, prendre celui qui a le plus de cartes et diffère du type de la carte précédemment
placée (y compris la dernière du lot précédent) ; départage par l'ordre de `FeedKind` ; dans un type,
`occurred_at` décroissant (absent en dernier) puis `item_key`.

- [ ] Tests : même multiensemble en sortie ; `added_at` jamais croissant ; lot `{A:2, B:2}` → aucune
  voisine identique ; lot `{A:5, B:1}` → les A étalés au mieux (au plus 4 voisinages A-A) ; frontière :
  dernier du lot N de type A et lot N+1 commençant par un autre type quand il en a un ; deux appels sur la
  même entrée → même sortie.
- [ ] Lancer → échec ; implémenter ; relancer → vert.

### T6 — Dépôt des entrées

**Fichiers :** créer `domains/feed/repository.py` ; test `tests/integration/domains/feed/test_feed_entries.py`.

**Produit :**
```python
@dataclass(frozen=True, slots=True)
class EntryState: added_at: datetime; dismissed_at: datetime | None
class FeedEntryRepository(BaseRepository[FeedEntry]):
    async def register(self, user_id: UUID, keys: Sequence[tuple[FeedKind, str]], at: datetime) -> None
    async def states(self, user_id: UUID, keys: Sequence[tuple[FeedKind, str]]) -> dict[tuple[FeedKind, str], EntryState]
    async def dismiss(self, user_id: UUID, ref: FeedEntryRef, at: datetime) -> bool
    async def restore(self, user_id: UUID, ref: FeedEntryRef) -> bool
    async def dismissed_keys(self, user_id: UUID) -> set[tuple[FeedKind, str]]
    async def purge_before(self, user_id: UUID, cutoff: datetime) -> int
```
`register` : `pg_insert(...).on_conflict_do_nothing(...)` par lots.

- [ ] Tests (PostgreSQL réel) : la première date est gardée ; deux `register` concurrents (deux sessions)
  → `states` rend la même date ; `dismiss` deux fois → idempotent ; `restore` efface ; un autre compte ne
  voit ni ne retire les entrées ; `purge_before` ne touche que le compte et l'âge visés.
- [ ] Lancer → échec ; implémenter ; relancer → vert.

### T7 — Réponses gardées, service, routes du fil, registre des consultations

**Fichiers :** créer `domains/feed/kept.py`, `service.py` ; modifier `router.py`,
`shared/consultation_surfaces.py` (surface `"feed"`), `agents/effects/user_data_readers.py`
(`CONSULTATION_RECORDERS["feed"] = "domains/feed/service.py"`) ; tests `test_service.py`, `test_kept.py`,
`test_router_feed.py`.

**Produit :**
```python
class KeptFeed(BaseModel): built_at: AwareDatetime; answers: dict[FeedKind, JsonValue]
async def read_kept(user_id: UUID) -> KeptFeed | None
async def write_kept(user_id: UUID, kept: KeptFeed, ttl_seconds: int) -> None
async def forced_too_soon(user_id: UUID, min_interval_seconds: int) -> bool   # pose la marque sinon
class FeedService:
    def __init__(self, user: User) -> None
    async def read(self) -> FeedResponse        # met à jour d'abord si rien n'est gardé ou si c'est plus vieux que l'intervalle
    async def refresh(self) -> FeedResponse     # forcé ; trop tôt → raise_rate_limit_exceeded(...)
    async def dismissed(self) -> FeedDismissedResponse
GET /feed ; POST /feed/refresh ; POST /feed/entries/dismiss ; POST /feed/entries/restore ;
GET /feed/dismissed ; POST /feed/seen   (écritures : feed_write_rate)
```
Mise à jour : sources disponibles et non masquées ; `prepare` des distantes en parallèle sous
`asyncio.timeout(settings.feed_source_timeout_seconds)` ; `read` de toutes (locales l'une après l'autre,
chacune dans son `get_db_context()` court) ; `register` des clés à l'instant de la mise à jour ;
`purge_before(now - feed_entries_retention_days)` ; `write_kept` (TTL = intervalle + grâce) ; consultations
inscrites UNE fois par mise à jour (`record_surface_consultations(surface="feed", …)`, sauf
`SELF_RECORDING_KINDS`), jamais à l'affichage. Coalescence : `run_shared_flight` sur
`feed:v1:{user_id}:update`. Affichage : `read` de toutes avec les réponses gardées, `states`, cartes
retirées ôtées, `order_cards`, plafond `feed_response_cards_max` (`cut`). Redis indisponible : sources
distantes `unavailable`, aucune mise à jour déclenchée par un affichage.

- [ ] Tests (sources factices injectées dans le registre) : un affichage sans réponse gardée déclenche une
  mise à jour ; dans l'intervalle, aucune ; une source en échec → `unavailable`, les autres servies ;
  délai dépassé → `unavailable` ; type masqué → source jamais appelée ; source non disponible → absente
  des totaux et des cartes ; une clé apparue après la mise à jour n'est pas montrée avant la suivante ;
  un élément disparu de sa source disparaît à l'affichage suivant ; retrait effectif aussitôt ; plafond →
  `cut` ; Redis en panne → aucun `prepare` appelé par l'affichage ; refresh deux fois → le second refusé ;
  une ligne de registre par source lue à la mise à jour, aucune à l'affichage, aucune pour la météo.
- [ ] Lancer → échec ; implémenter ; relancer → vert ; `task lint:backend` vert (gardes de consultations).

## Phase C — Sources locales

Patron de chaque tâche : une classe `<Nom>Source(FeedSource)` (`remote = False`) dans
`domains/feed/sources/<nom>.py`, une fonction PURE `card_of(row, ctx) -> FeedCardDraft` testée sur des
objets légers, la requête bornée par `ctx.since`, `settings.feed_source_cap` et un total exact, son
inscription dans `FEED_SOURCES`, un test d'intégration PostgreSQL (propriété, fenêtre, ordre terminé par
la clé primaire, plafond, total, source non disponible). Commandes : unitaires
`.venv/Scripts/pytest tests/unit/domains/feed -q`, intégration ciblée sur le fichier de la tâche.

### T8 — Initiatives, intérêts, discussions

- `initiatives.py` : `heartbeat_rows_stmt(user_id, since, cap)` (`activity/repository.py`) ; titre =
  début du contenu, `excerpt` = suite tronquée, `target=None` ; disponible si la capacité HEARTBEAT est
  ouverte et la proactivité de la personne active.
- `interests.py` : `interest_rows_stmt(...)` ; contenu NULL toléré ; capacité INTERESTS.
- `discussions.py` : ouvertures publiées (`proactive_discussions/models.DiscussionOpening`, état publié ou
  délivré, `created_at ≥ since`) ; titre = sujet (générique si `sensitive_context`) ; ajouter un lecteur au
  domaine s'il n'en existe pas ; capacité PROACTIVE_DISCUSSIONS.
- [ ] Tests : clés `hb:`/`in:`/`di:` ; `target is None` ; sujet sensible jamais affiché ; fenêtre ; capacité
  coupée → non disponible. → échec ; implémenter ; → vert.

### T9 — Routines, rappels

- `routines.py` : passages `ScheduledActionRunRepository.list_since(user_id, since)` (variante `run`,
  issue en fait, clé `run:{id}`) ; à venir : actions activées à horloge, `next_trigger_at ≤ now + 24 h`
  (variante `next`, clé `next:{action_id}:{instant}`), la prochaine seulement ; cible `routines`.
- `reminders.py` : `ReminderService.list_pending_for_user(user_id, fires_between=(now, now + 24 h))` ;
  clé `{id}:{échéance}` ; cible `reminders`.
- [ ] Tests : une routine horaire ne donne qu'UNE carte à venir ; un rappel récurrent réarmé (même id, autre
  échéance) donne une clé nouvelle ; issues de passage en faits. → échec ; implémenter ; → vert.

### T10 — Workboard, réunions

- `workboard.py` : dernier `WorkboardTicketEvent` par ticket visible (`board_queries.visible_predicate`),
  acteur LIA ou pair (jamais la personne), `created_at ≥ since`, `RUN_STARTED` exclu ; clé
  `{ticket_id}:{event_id}` ; faits = ce qui a changé (`payload` from/to) et l'acteur ; capacité WORKBOARD.
- `meetings.py` : réunions `ready`, `stopped_at ≥ since` ; faits = durée, premier point de
  `report_current` ; cible `meeting` ; capacité MEETINGS.
- [ ] Tests : une seconde mise à jour du même ticket donne une clé nouvelle ; l'action de la personne
  elle-même n'apparaît pas ; un ticket non visible n'apparaît pas. → échec ; implémenter ; → vert.

### T11 — SMS, e-mails

- `sms.py` : `SmsDisplayReader(db).list(owner, SmsDisplayQuery(from_ts=since, sort="recent", …))`,
  sens entrant ; titre = nom affiché, `excerpt` = extrait ; disponible si `settings.sms_enabled`, capacité
  SMS et lecture autorisée (`sms/read_authority.require_read` ne lève pas).
- `mail.py` (`remote = True` pour la seule résolution de la boîte) : `prepare` ouvre le client
  (`connectors/active_client.open_active_client("email", user_id)`) et rend
  `{"provider": …, "binding": …}` via `mail_analysis/source.source_of` — aucune requête au fournisseur ;
  `read` : `MailAnalysisItemRepository.shown(user_id, MailSource(...))`, `received_at ≥ since`,
  `panel.judged(row, today=…, zone=…)`, gardé si priorité urgente ou importante, `panel.still_shown`,
  mots par `repository.words` puis `panel.row_out` ; faits = résumé, date limite, réponse attendue ;
  disponible si l'analyse de la personne est active (`MailAnalysisPreferences.enabled`) et le service ouvert.
- [ ] Tests : le lecteur SMS d'affichage est le seul utilisé (aucun consentement d'assistant demandé) ; une
  priorité brute « normal » devenue pressante par sa date limite est montrée (passe par `judged`) ; une
  ligne d'une AUTRE boîte n'apparaît jamais ; aucune requête HTTP pendant `prepare` (transport simulé) ;
  mots illisibles → carte sans texte, jamais d'erreur. → échec ; implémenter ; → vert.

### T12 — News, santé

- `news.py` : `async with news_snapshot() as db:` `read_news_page(db, owner, NewsQuery(my_categories=True,
  …), language=…)`, parution ≥ since ; illustration = image (proxy News) ; cible `news_article` ;
  capacité NEWS et au moins une source suivie.
- `health.py` : `HealthMetricsService.compute_kind_daily_breakdown(user_id, "steps" | "heart_rate",
  days=depth, zone=zone)`, JOURS CLOS seulement ; clé = date locale ; faits = pas, FC moyenne, écart à la
  moyenne des jours de la fenêtre ; illustration `health_series` ; disponible si
  `settings.health_metrics_enabled` et l'interrupteur de la personne.
- [ ] Tests : le jour en cours n'apparaît jamais ; un jour sans mesure ne fait pas de carte ; bascule de
  jour exacte en Europe/Paris aux deux changements d'heure et dans un fuseau éloigné d'UTC ; News : seules
  les catégories favorites quand la personne en a ; plafond et total sur 300 articles. → échec ; implémenter ; → vert.

### T13 — Pairs

- `peers.py` : messages relayés reçus et délivrés (`peers/history_queries`, sens « reçu ») ; partages
  reçus : `PeerImageShare` (illustration = l'image par le proxy des pièces jointes), `PeerCapabilityTransfer`,
  `PeerDomainShare` (accès ouvert par un pair) ; noms par la jointure existante ; capacité PEERS. Ajouter
  au domaine un lecteur « reçus depuis » s'il n'existe pas (pas de requête dans le fil).
- [ ] Tests : un pair bloqué n'apparaît pas ; un message expiré sans texte reste une carte sans extrait ;
  clés `img:`/`cap:`/`acc:`. → échec ; implémenter ; → vert.

## Phase D — Sources distantes

Patron : `remote = True` ; `prepare` fait la lecture fournisseur (session close avant l'appel) et rend un
JSON ; `read` est PUR sur ce JSON. Modules qui importent un client : déclarés dans
`agents/effects/direct_client_callers.CLIENT_CALL_RECORDERS` (valeur `"feed"`).

### T14 — Agenda, tâches, anniversaires

- `calendar.py` : `open_active_calendar(user.id)` + `read_owned_events(client, calendar_id,
  [(now, now + 24 h)], bound=CALENDAR_WINDOW_READ_MAX, fields=[…, "created"])` ; aucun appel JEV ; cible
  `calendar_event` (`day`, `cal`, `event`).
- `tasks.py` : `read_every_task_list` + `briefing/tasks_card.in_window` ; échéance aujourd'hui ou demain
  (date seule) ; cible `task`.
- `birthdays.py` : `briefing/fetchers.fetch_birthdays(user=…, user_tz=…, horizon_days=1)` ; clé
  `{contact_id}:{année}` ; cible `contact`.
- [ ] Tests : un RDV de demain 10:00 est dans la fenêtre ce jour à 11:00, pas un de après-demain ; une
  occurrence de série a sa propre clé ; tâche à date seule autour de minuit local ; compte d'appels par
  mise à jour borné par un test (ADR-414) ; aucun appel quand le type est masqué. → échec ; implémenter ; → vert.

### T15 — Météo

- `weather.py` : `prepare` appelle `briefing/weather_page_service.read_weather_days(user)` et
  `read_weather_page_alerts(user)` (leur lieu : `get_effective_location`, géolocalisation > domicile >
  aucun ; ces portes s'inscrivent elles-mêmes au registre et facturent), plus les alertes de LIA
  (`weather_alerts/repository.page_for_user`) ; `read` rend « aujourd'hui » et « demain » (clés par jour et
  rôle), alertes officielles actives et alertes de LIA de la fenêtre ; illustration `weather`.
- [ ] Tests : clés `day:{date}:today` et `day:{date}:tomorrow` distinctes et stables dans la journée ;
  sans lieu → non disponible ; le fil n'inscrit pas la météo au registre. → échec ; implémenter ; → vert.

### T16 — TV, cinéma, Stream ; registre complet

- `tv.py` (locale) : `async with guide_snapshot() as db:` `read_guide(db, GuideQuery(country=…,
  view=TvView.PRIME, channels=frozenset(favorite_channels), genres=frozenset(favorite_tv_genres), …),
  now=now)` ; sans chaîne favorite : les chaînes principales du guide, comme Média ; image de l'émission ;
  capacité MEDIA et pays servi.
- `cinema.py` (distante) : `read_cinema_view(CinemaView.UPCOMING, country_code=…, language=…,
  genre_ids=frozenset(favorite_cinema_genres))`, sortie ≤ `now + feed_cinema_days` ; affiche.
- `stream.py` (locale, cache seul) : `media/stream_cache.read_snapshot(...)` + la sélection `recent` de
  `media/stream_selection`, plateformes et genres favoris, sortie ≥ `since` ; instantané absent → statut
  `empty` avec la variante « non préparé » ; logos et affiche.
- Registre : `FEED_SOURCES` couvre tous les `FeedKind` ; `assert_feed_registry_completeness()` appelée
  dans `infrastructure/startup/registries.py`, lève `StartupCompletenessError`.
- [ ] Tests : vue prime filtrée par chaînes ET genres ; film hors fenêtre exclu ; Stream non préparé dit ;
  la garde de complétude échoue sur un registre amputé (prouvée) et passe sur le vrai. → échec ;
  implémenter ; → vert ; `task test:backend:unit:fast` complet vert.

## Phase E — Web

### T17 — Types, lecture, destination d'en-tête, route

**Fichiers :** créer `types/feed.ts`, `lib/feed/schemas.ts`, `lib/feed/availability.ts`,
`app/[lng]/dashboard/feed/page.tsx` ; modifier `lib/dashboard-nav.ts` (segment `'feed'` entre `''` et
`'chat'`, `labelKey: 'navigation.feed'`, `feature: 'feed_enabled'`), `lib/dashboard-nav-icons.ts`
(`feed: Rows3`, déjà au catalogue d'icônes), `components/dashboard/offered-destinations.ts`,
`lib/answer-origins.ts`, `apps/api/tests/unit/test_web_closed_lists_guard.py` (le `z.enum` des types
déclaré contre `FeedKind`).

**Produit :** `feedResponseSchema`, `feedPreferencesSchema`, `FEED_KINDS`, `feedAvailable(config)`
(`capabilityEnabled(config?.capabilities, 'feed', config?.features?.feed_enabled)`).

- [ ] S1 : jouer `e2e/smoke/dashboard-header-dock.spec.ts` et `dashboard-header-reachability.spec.ts` à
  1184, 1280, 1536 px avec la nouvelle destination ; relever `--breakpoint-dock` si la vague touche le logo
  ou les contrôles ; noter la mesure au journal.
- [ ] Tests vitest : `feedAvailable` (capacité coupée, configuration inconnue → faux) ; ordre de la rangée ;
  décodage d'une réponse portant un type inconnu → `AnswerRefused`.
- [ ] Lancer depuis PowerShell (`pnpm vitest run src/lib/feed src/lib/__tests__`) → échec ; implémenter ; → vert.

### T18 — Page, carte, filtres, jours, repère

**Fichiers :** créer `hooks/useFeed.ts`, `lib/feed/{kinds,schedule,days}.ts`,
`components/feed/{FeedPage,FeedCard,FeedIllustration,FeedFilters,FeedNewMarker}.tsx` + tests ; clés
`feed.*` et `navigation.feed` dans les six `locales/*/translation.json`.

**Produit :** `useFeed(): { feed, loading, refreshing, error, refresh, retry }` (via `useApiQuery` +
`decode`) ; `nextReadDelayMs(nextRefreshAt: string | null, nowMs: number): number | null` ;
`groupByAddedDay(cards, zone, language)` ; `FEED_KIND_LOOK: Record<FeedKind, { icon; tone: DomainTone }>`.

- [ ] Tests : premier chargement → squelette ; relecture en place → `aria-busy`, contenu gardé ; erreur
  gardée + `RetryButton` ; page vide → `EmptyState` avec action vers les réglages et connecteurs (point
  d'attention 1) ; filtre sans résultat ; repère placé entre les cartes ajoutées après `seen_at` et les
  autres ; une carte par type : nom accessible, date d'ajout via `formatDate` dans la langue de
  l'application, carte non cliquable pour initiative/discussion/intérêt ; programmation : lecture à
  `next_refresh_at`, rien quand la page est masquée, reprise au retour si dépassée, abandon au démontage ;
  affichage par tranches ; à la sortie (page masquée ou démontée), UN `POST /feed/seen` avec le plus récent
  `added_at` affiché, jamais avant que les cartes aient été montrées.
- [ ] Lancer → échec ; implémenter (téléphone d'abord, `ListToolbar`/`ListFilters` repliés, en-tête sur
  une ligne, `UpdatedAtBadge`, image en tête au téléphone, `DOMAIN_ICON_TONE`) ; → vert ;
  `task lint:frontend` vert.

### T19 — Glissement neutre, retrait, annulation

**Fichiers :** modifier `components/ui/swipe-row.tsx` (+ ses tests) ; créer `hooks/useFeedDismissal.ts`.

**Produit :** `SwipeRow` accepte `look?: 'delete' | 'neutral'` (défaut `'delete'`, inchangé) et
`markIcon?: LucideIcon` ; `useFeedDismissal(): { dismiss(ref), restore(ref) }` (optimiste, retour arrière
si l'écriture échoue).

- [ ] Tests : variante neutre sans fond rouge ni corbeille ; défaut inchangé (tests existants verts) ;
  retrait par `RowActions` au clavier, focus rendu (`useHandOnLeave`) ; « Annuler » rétablit ; échec
  d'écriture → la carte revient et l'erreur est dite.
- [ ] Lancer → échec ; implémenter ; → vert.

### T20 — Réglages › Fil, liens

**Fichiers :** créer `components/settings/FeedSettings.tsx`, `hooks/useFeedPreferences.ts`,
`lib/feed/targets.ts` ; modifier `lib/settings-sections.ts`, `lib/settings-search.ts`,
`lib/settings-section-icons.ts`, `components/settings/settings-section-registry.tsx`.

**Produit :** `feedTargetHref(target: FeedTarget | null, ctx: { lng: Language; zone?: string; config:
AppConfig | null }): string | null`, qui réutilise `lib/briefing-tools.ts` (`eventHref`, `mailHref`,
`taskHref`, `birthdayHref`), `card-pages.ts`, `remindersHref`, les pages `news/[articleId]`,
`meetings/[id]`, `workboard/[id]`, le lien d'adresse de Média, la page SMS (paramètre de
`SmsFocusedMessage`, à confirmer), `health`, `weather`, Réglages › Actions planifiées.

- [ ] Tests : chaque type de cible → l'adresse attendue ; page non offerte → `null` ; réglages :
  `OptionCard` intervalle et profondeur, types masqués, éléments retirés avec « Remettre », un seul
  écrivain sans bouton « Enregistrer », `busy` sur le contrôle qui enregistre.
- [ ] Lancer → échec ; implémenter ; → vert ; `task test:frontend:coverage` et
  `pnpm exec tsc --noEmit --incremental false` verts ; cliquets a11y, react-hooks, cc, double-cast verts.

## Phase F — Finitions

### T21 — Métriques et Grafana

- Métriques : `feed_update_duration_seconds`, `feed_source_status_total{kind,status}`,
  `feed_refresh_total{forced}`, `feed_dismissals_total` (exportées à zéro si une alerte les lit) ;
  incrémentées dans `service.py`.
- Panneaux : une rangée « Fil » dans `infrastructure/observability/grafana/dashboards/25-briefing.json`
  (`w`, `h` seulement), puis `task dashboards:fix` et `task lint:observability`.
- [ ] Test : chaque métrique incrémentée sur son chemin ; `test_metric_coverage_ratchet_guard` vert.

### T22 — Documentation

- ADR-422 (« Le fil : une mise à jour inscrit, un affichage relit »), `ADR_INDEX.md`, `docs/technical/FEED.md`,
  `docs/INDEX.md`, FAQ (`faq.sections.*` dans les six langues, câblée dans la FAQ), `docs/knowledge/`,
  cartes vivantes (`apps/web/src/data/maps/*.json` : brique du domaine `feed`, entrée de l'ADR, six
  langues, `task docs:maps`), pointeur de 2 à 4 lignes dans `CLAUDE.md` (`task docs:budget`, au besoin
  `-- --raise "<raison>"`) puis `task docs:sync-agents`.
- [ ] `task lint:docs` vert (sinon `task lint:docs:preview` tant que les fichiers neufs ne sont pas indexés).

### T23 — Fichiers d'environnement

- Chaque `Field(` ajouté × les huit fichiers : quatre gabarits (`.env.example`, `.env.prod.example`,
  `.env.demo-instance.example`, `.env.demo-instance.prod.example`) et quatre vivants ; capacité FEED dans
  la section CAPABILITIES OFFERED du démonstrateur, avec sa raison ; recensement par script, sans afficher
  de ligne.
- [ ] `test_env_template_parity_guard` vert.

### T24 — Parcours navigateur et passe à l'image

- `apps/web/e2e/smoke/feed-page.spec.ts` et `feed-gestures.spec.ts` (API simulée,
  `apps/web/e2e/fixtures/feed.ts` qui reflète ce que le serveur envoie) : 390, 320, 1280 px ; ouverture par
  l'en-tête et par le menu du logo ; filtres ; rafraîchissement ; glissement tactile et bouton ;
  « Annuler » ; retirés retrouvés ; clavier ; clic vers la page cible ; source en échec ; axe ; clair,
  sombre, OLED.
- Passe à l'image : captures regardées, contenu réel et long ; défauts corrigés avant de rendre compte.
- [ ] Specs vertes ; mémoire libre vérifiée avant le build e2e.

### T25 — Mesures réelles, calage, portes finales, revue

- En dev (Docker, compte de preuve) : une vraie mise à jour, latence par source, appels par route
  (`connector_api_requests_total{operation}`), lignes de registre par mise à jour, volumes par source à 1,
  7, 14 et 30 jours, poids de la réponse au téléphone ; caler `FEED_SOURCE_CAP_DEFAULT` et
  `FEED_RESPONSE_CARDS_MAX_DEFAULT` sur ces chiffres (et les fichiers d'environnement).
- `task lint`, `task test:backend:unit:fast`, intégration du domaine, `task test:frontend:coverage`,
  `task ci:fast` ; revue adversariale à froid de chaque fichier ; liste des fichiers neufs à indexer remise
  au propriétaire.
- [ ] Tout vert, chiffres consignés au journal.

---

## Reprendre (autre session, autre compte)

1. Lire ce plan en entier, puis `docs/superpowers/plans/2026-12-14-le-fil-analyse.md`, puis `CLAUDE.md`
   et `apps/web/CLAUDE.md`. Les contraintes globales ci-dessus remplacent la mémoire personnelle de la
   session d'origine : les appliquer toutes.
2. `git status` : les fichiers du chantier sont dans l'arbre de travail de `main`, non commités (le
   propriétaire indexe). Sur une autre machine ou un autre clone, ils n'existent que si le propriétaire les
   a commités et poussés : demander avant de continuer.
3. Ouvrir le journal ci-dessous : reprendre à la première tâche non terminée ; rejouer d'abord la
   vérification de la dernière tâche terminée.
4. Mettre le journal à jour à la fin de chaque tâche (date, ce qui est fait, commande et résultat, écart au
   plan et sa raison). Une décision nouvelle du propriétaire s'ajoute à la section « Décisions ajoutées ».
5. Ce document prévaut sur `C:\Users\jgouv\.claude\plans\calm-strolling-shamir-*.md` (brouillon de la
   session d'origine, invisible d'un autre compte).

## Décisions ajoutées en cours de route

- 14/12 (exécution) : les lots A, B… se valident comme un tout (une garde lie la capacité au routeur
  de T3 : T1 n'est vert qu'avec T3).
- 14/12 (T11) : SMS proposés sur la seule décision d'instance (`is_capability_enabled(SMS)`, dont
  `sms_enabled` est le plafond), comme la page SMS et sa destination d'en-tête ; `require_read` reste
  dans la lecture (le lecteur d'affichage la fait). L'appeler dans `available()` lisait une panne de
  lecture de la capacité (`SERVICE_UNAVAILABLE`) comme « non proposé ». `SmsDisplayQuery.received_only`
  ajouté (dans l'empreinte du curseur) : le fil ne lit que ce qui est ARRIVÉ.
- 14/12 (T11) : e-mails jugés par le panneau lui-même (`panel.shown_at`, nouvelle porte publique qui
  délègue à sa lecture privée) ; `MailAnalysisItemRepository.shown(..., since=)` borne la fenêtre ;
  `feed/sources/mail.py` déclaré dans `NOT_A_CAPABILITY_READ` (la garde des appelants directs suit
  aussi `active_client`).
- 14/12 (T10) : réunion = premier point du compte rendu (`meetings/render.first_point`, hors
  transcription), compteurs dérivés du compte rendu, colonnes lourdes jamais chargées (`load_only`
  + `raiseload`). Workboard : faits d'un VOCABULAIRE FERMÉ (`_FACT_KEYS`), jamais un identifiant
  (personne, passage) ; nom de l'auteur quand c'est une personne.
- 14/12 (T12) : News = articles LISIBLES (`translation="ready"`) ; favorites seulement si la personne
  en a ET ses catégories actives (sinon `my_categories` ne rend RIEN) ; fenêtre par `read_news_page(...,
  since=)` (nouveau paramètre transmis : un article sans date est placé à sa première observation) ;
  proposé si la personne suit une source. Illustration `news` (la référence, dessinée par
  `NewsIllustration`). Santé : proposée si `health_metrics_enabled` et au moins un échantillon reçu —
  PAS `health_metrics_agents_enabled`, qui est l'accord donné à l'ASSISTANT (agents, Heartbeat,
  journal) ; carte par jour clos, semaine dessinée (`FEED_HEALTH_SERIES_DAYS`).
- 14/12 (T14) : « connecté » = `sources/connected.connected(user, catégorie)` (résolution en cache des
  connecteurs, aucune requête fournisseur) ; agenda par `read_owned_events` (clé = id + début, aucun
  identifiant d'agenda brut stocké, `calendar.py` déclaré dans `CLIENT_CALL_RECORDERS`) ; tâches par
  `fetch_tasks(whole_page=True)` (date d'échéance gardée, « aujourd'hui/demain » recalculé à l'affichage) ;
  anniversaires : `date_iso` est la date de NAISSANCE — le jour vient de `days_until` ; clé sans nom en
  clair. Toute réponse gardée est relue par un modèle Pydantic figé (malformée → indisponible).
- 14/12 (T15) : météo par les portes de la page Météo (elles s'inscrivent et facturent : le fil ne
  réinscrit pas) + alertes de LIA (`WeatherAlertFiringRepository.fired_since`, nouveau) ; avertissements
  illisibles → total absent et coupe dite ; proposée si l'instance sert la météo ET un lieu existe.
- 14/12 (T16) : TV comme « ce soir » de Média (favorites sinon principales, + genres favoris) ; cinéma
  = `THIS_WEEK` (sorties du jour) + `UPCOMING` (la vue commence demain), listes en cache ; Stream par
  `stream_tonight.stream_candidates` (extrait de `_pick_kind`, même comportement) vue `recent` + fenêtre ;
  catalogue ou guide non préparé → `note: not_prepared` (nouveau champ fermé de `FeedKindTotal`) ;
  `SourceContext.language` typé `Language` ; `assert_feed_registry_completeness` au démarrage
  (`init_feed_sources`). Démonstrateur : `FEED_ENABLED=true` décidé (gabarits + vivants), routes `/feed*`
  exposées (Caddyfile + liste figée), table des routes par capacité régénérée (+7 routes `/feed`).
- 14/12 (T17-T20) : schémas et types inférés ensemble dans `lib/feed/schemas.ts` (pas de
  `types/feed.ts`) ; illustration décodée en union discriminée avec `.catch(null)` (une image illisible
  n'est jamais un fil refusé) ; type d'illustration `news` (la référence dessinée par `NewsIllustration`).
  Repère = jalon « Ta dernière visite » entre les cartes ajoutées depuis (au-dessus) et les autres.
  Retrait : `RowActions` (icône dès `sm`, « ⋮ » dessous) + `SwipeRow look="neutral"` ; l'action est UN
  nœud dans la ligne du type et de l'heure. Liens : les adresses des sections (Média par son propre
  lecteur de liens, SMS `?message=`, routines → Réglages, messages relayés → centre des alertes).
  Réglages › Fil dans le groupe Notifications & communication (`feedEnabled` = état effectif).
  Libellés des types = ceux de l'application (notifications proactives, actions planifiées…).
  Travail : `from_user`/`to_user` envoyés comme PRÉSENCE (booléens) pour `eventLabelKey`.
- 14/12 (T13) : lecteur `peers/received_queries.py` (messages délivrés, images, capacités installées
  ou partielles, accès ouverts) ; deux sources (`peer_message`, `peer_share`) ; un nouveau niveau
  d'accès est une carte nouvelle (`acc:{id}:{level}`) ; proposées si la personne a une connexion
  acceptée.

- 14/12 (revue à froid du lot E) : sept défauts corrigés, chacun avec un test qui échoue sans sa
  correction : (1) un échec du bouton restait affiché sous une mise à jour plus récente (dérivé de
  l'update à l'écran) ; (2) double appui sur un réglage = deux PUT (gardes par `useRef`, test) ;
  (3) remettre une carte : identité par `feedCardKey`, compte vérifié ; (4) lecture des cartes
  retirées en échec affichée « aucune » (ADR-303) → `ReadFailure` + squelette ; (5) focus clavier perdu
  au retrait d'une carte (page et réglages) → `focusKeyProps` + `useFocusKeeper` (mutation prouvée
  sous `emulateChromeBlur`) ; (6) membre de vocabulaire inconnu affiché comme sa clé → `memberOf`
  (docstring tenue) ; (7) `SHARES[kind]` lisait les clés héritées (`constructor`) → `Object.hasOwn`.
  Aussi : jonction localisée des types (`formatList`, nouvelle porte de `lib/format.ts`), un type
  choisi qui n'est plus proposé revient à « Tout », commentaire de `FeedCard` rendu exact,
  `FeedPage` décomposé (cliquet de complexité : 22, la base).

- 14/12 (T25, mesure réelle) : TV = chaînes FAVORITES seulement, filtrées par les genres favoris
  quand il y en a ; proposée si Média est ouvert ET la personne a nommé des chaînes (owner :
  « chaînes favorites + genres favoris »). Le repli sur les chaînes principales était un choix
  d'exécution : mesuré sur la pile de dev, il faisait 27 cartes TV sur 43. Règle commune : la
  personne choisit l'ensemble des sources (chaînes, sources News suivies), les genres et catégories
  filtrent quand elle en a. FAQ q5 ×6, `FEED.md`, `52_feed.md` le disent.

- 14/12 (T25, chiffres) : mesure réelle sur la pile de dev, compte de preuve (lifespan sans
  planificateur, script par stdin dans `lia-api-dev`, faits seulement) : 9 sources proposées sur 20
  (aucun connecteur) ; mise à jour forcée 68 ms, affichage 47 ms ; lecture par source 1 à 13 ms
  (TV 92 ms : le guide ; cinéma 243 ms au premier appel, cache TMDB froid, puis servi) ; 9 lignes
  de registre pour 9 sources lues ; 43 cartes = 31,7 Ko, soit ~740 o par carte. Plafonds GARDÉS
  (100 par source, 500 par réponse) : 500 cartes ≈ 370 Ko bruts, la page en dessine 30 à la fois ;
  l'API ne compresse pas (Cloudflare le fait en production). Limite : volumes d'un compte riche non
  mesurés (le compte de preuve est presque vide ; les comptes réels n'ont pas été lus).

- 14/12 (retours du propriétaire sur les premiers écrans, ADR-422 amendement du 14/12) :
  filtres repliés sous « Filtres » à toute largeur (`ListFilters collapse="always"`, une puce par
  type qui a des cartes) ; icône + type en haut à gauche de chaque carte ; en-tête sur une ligne
  (`accessory`) ; couleur de fond PAR TYPE choisie dans Réglages › Fil (aucune, bleu, vert, rouge,
  orange, violet, jaune clairs ; une liste native par rubrique, sans aperçu : « plus simple et plus
  lisible »), rétroactive, défauts = premières demandes (notifications proactives et rappels en
  rouge, discussions en bleu), seuls les choix stockés, action planifiée en échec toujours rouge ;
  texte ENTIER des cartes qui n'ouvrent rien + synopsis cinéma/Stream ; sources d'un intérêt en
  liens au nom du site ; e-mail : reçu le… + badge « Répondu » (`answered_at` durable, ADR-379) ;
  cinéma : genres, titre original, votes (`FactValue` accepte une liste de mots) ; échec de lecture
  au standard (`ReadFailure`). Incident : la page du propriétaire a affiché « Le fil n'a pas pu être
  lu » le temps que le schéma web suive le contrat serveur (l'API de dev recharge l'arbre) : un
  contrat se change des DEUX côtés dans le même geste.

- 14/12 soir (seconde vague, ADR-422 amendement points 9 à 12) :
  - couleurs : la liste de chaque rubrique montre les COULEURS (pastilles aux classes mêmes des
    cartes, « aucune » barrée), leur nom gardé pour les technologies d'assistance (le propriétaire
    voulait moins de traduction : les noms restent, cachés, par l'exigence d'un nom accessible) ;
    deux colonnes dès `sm` ; liste de l'application (`ui/select`), une `<option>` native ne
    portant que du texte ;
  - coût : le fil n'appelle aucun modèle ; sa seule lecture payante est la météo (au plus une
    requête Google Weather facturée pour les prévisions et une pour les alertes par mise à jour,
    caches partagés par point : 30 et 10 min). Les portes météo lisent la facture de leur acte
    (`WeatherReading.cost`, `domains/shared/run_cost.RunCost`, consolidation du compteur du chat),
    tolérantes (un coût illisible laisse la lecture entière) ; le fil la garde avec la mise à jour
    et l'affiche sur les cartes du jour et des alertes (`FeedCard.cost`, ligne `UsageLine`) ;
  - défilement infini à la place de « Afficher plus » (`hooks/useScrollNearEnd`, sentinelle à un
    écran d'avance, réarmée à chaque tranche, sans observateur tout est dessiné ; prouvé par
    mutation) ; clé `feed.more` retirée des six langues ;
  - « En préparation : Streaming » MENTAIT : le fil ne lance aucune préparation et seul l'onglet
    Stream de Média prépare le catalogue (gardé 24 h). Deux notes déclarées par le serveur :
    `preparing` (guide TV dont la première lecture court) et `not_prepared` (Stream, lien vers la
    page qui le prépare). QUESTION OUVERTE au propriétaire : le fil doit-il entretenir lui-même ces
    catalogues (préparer Stream, compter comme lecture du guide TV, rafraîchi 14 j après la
    dernière lecture de Média) ?
  - cartes vivantes : l'icône `rows-3` manquait à `components/maps/map-icons.tsx` (rattrapé par la
    couverture frontale).
  - icône du type de chaque carte à 20 px (on la voyait à peine à 16), libellé inchangé, les deux
    sur un même axe (mesuré par le parcours : écart des centres ≤ 1 px) ;
  - coins au vocabulaire (garde `surface-radius`) : pastille en pilule (`rounded-full`, un jeton),
    logos des plateformes `rounded-lg`.

- 14/12 nuit (troisième vague, décisions du propriétaire) :
  - le fil PRÉPARE ce qu'il lit de Média (« la préparation se déclenche sur la première des deux
    pages visitées ») : la mise à jour appelle `prepare` de toute source proposée ; la TV note sa
    lecture du guide (`tv_ingestion.note_read_and_refresh`, porte publique désormais partagée avec
    les diffusions), Stream programme le catalogue absent ou vieilli
    (`stream_service.prepare_catalogue`) ; l'affichage ne demande toujours rien : un catalogue
    encore absent dit « en préparation » tant que sa construction est en file ou en cours
    (`catalogue_preparing`), sinon « illisible ». `SourceNote` = `preparing` seul ; la note
    `not_prepared`, son lien et ses deux clés ×6 retirés (plus de producteur) ;
  - page Météo : coût de sa lecture affiché en bas (`UsageLine`, `RunCost` partagé
    `lib/run-cost.ts`) ; vérification « sans adresse, géolocalisation seule » : le chat marche
    (position en direct de chaque message), la page/le fil/le briefing exigent « Mémoriser ma
    dernière position » (fraîche 24 h, poussée ≤ toutes les 30 min). Défaut CORRIGÉ : de retour
    après la fraîcheur, la page lisait avant l'envoi de la position et restait sur « Aucun lieu » ;
    elle relit désormais à son arrivée (`locations` annoncé par `useLastKnownLocationSync`), et
    seulement si elle n'avait trouvé aucun lieu. QUESTION au propriétaire : la page Météo doit-elle
    lire la position en direct du navigateur, sans la mémoriser, comme le chat ?
  - SMS (bonus) : réponse à un expéditeur NOMMÉ (ce que donne l'iPhone pour un contact connu) =
    l'unique ligne mobile que trouve ce nom, déjà choisie (`useSmsSoleRecipient` ; plusieurs, une
    liste coupée ou aucune → recherche, jamais une devinette) ; après remise, une notification dit
    ce qu'est devenue la réponse (« remis à ton iPhone ») et la page revient à son affichage normal
    (message mis en avant retiré, `?message=` et `?reply=` quittent l'adresse, clavier sur
    l'archive) ; le résultat en place et « répondre encore » retirés.

- 15/12 (oui du propriétaire) : la page Météo lit la position EN DIRECT du navigateur quand sa
  géolocalisation est active, jamais mémorisée (ADR-219 amendement 2026-12-14) :
  `GET /briefing/weather?lat=&lon=` (les deux ou aucun, bornés, 422 sans écho), `LivePosition`,
  `_open_weather(live=)` (les lieux mémorisés non lus), source `live` (« Ta position actuelle »
  ×6) ; position arrondie à 2 décimales côté page (`WEATHER_LIVE_POSITION_DECIMALS`, ~1 km) :
  relecture seulement quand le point change. UNE lecture par ouverture : la lecture attend
  `useGeolocation().initialized` (nouveau champ), qui se ferme sur la réponse du navigateur
  quand le démarrage l'interroge sans position en cache, et ne se rouvre JAMAIS (les reprises
  du hook effacent leur échec : une page qui attendait sur cet état remettait son squelette
  et relisait, facturé, à chaque reprise — défaut trouvé en revue à froid, test rouge puis
  vert) ; un stockage illisible se lit « coupé », le démarrage se termine toujours. Une
  lecture synchrone du réglage dans `localStorage` a été MESURÉE non fiable dans un vrai
  navigateur (deux lectures) et retirée. Le fil et le briefing lisent toujours les lieux
  mémorisés (lecture côté serveur).

## Pièges rencontrés (pour la session qui reprend)

- `Path.write_text` sous Windows écrit des CRLF : éditer en octets (`read_bytes`/`write_bytes`) ou par
  l'outil d'édition ; vérifier `git ls-files --eol`.
- `lia-api-dev` tourne avec `--reload` : une édition du modèle `User` avant la migration produit des
  erreurs « colonne absente » passagères ; des éditions en rafale ont coïncidé avec une boucle de
  redémarrages (erreurs de segmentation de la VM Docker, témoin d'import complet 4/4 sain).
- Sous Git Bash, `docker exec -w /app` est réécrit en chemin Windows : `export MSYS_NO_PATHCONV=1`.
- `task db:migrate:replay-check` (pas le script direct) : il charge le `.env` (utilisateur PostgreSQL).
- Tests : `news_enabled` et `peers_enabled` sont FAUX par défaut en test : une assertion « non proposé »
  passe alors pour une mauvaise raison. Ouvrir le drapeau (`monkeypatch.setattr(settings, …, True)`)
  avant d'éprouver une règle de disponibilité.
- `apps/api/src/domains/news/queries.py` est en CRLF dans l'arbre de travail (index LF, `eol=lf`) :
  éditer en conservant ses fins de ligne.
- `test_tracked_imports_resolve_guard` reste ROUGE tant que les fichiers neufs ne sont pas indexés (un
  module suivi importe un fichier que git ne connaît pas) : c'est au propriétaire d'indexer, jamais un
  contournement.
- La suite unitaire complète (`task test:backend:unit:fast`, ~10 min) dépasse le délai d'une commande au
  premier plan : la lancer en arrière-plan et lire son fichier de sortie.

## Journal

| Tâche | État | Date | Preuves (commande → résultat) | Notes |
|---|---|---|---|---|
| T1 | fait | 14/12 | unitaires feed + feature_switches + capabilities + users → 976 passés ; `/config` en dev → `feed_enabled: true`, capacité `feed` active | FEED hors de la carte des capacités (fenêtre sur d'autres nœuds, comme Activité) ; `family="media"` |
| T2 | fait | 14/12 | intégration `tests/integration/domains/feed` → 5 passés ; `task db:migrate:replay-check` → OK (rejouable, équivalence structurelle, `alembic check` sans écart) ; migration `379b36849bad` appliquée en dev | la ligne `users` est nettoyée, jamais supprimée : `feed_entries` purgé explicitement (groupe 2) |
| T3 | fait | 14/12 | unitaires feed → 34 passés ; mypy strict des tests feed OK ; `GET /api/v1/feed/preferences` sans session → 401 en dev | revue à froid : lecteur tolérant cassant sur un élément non hachable → corrigé + test ; tests feed ajoutés à `TYPED_TESTS` |
| T4 | fait | 14/12 | `test_schemas.py` vert | `facts` est un tuple (modèle figé) ; bases `LocalSource` / `RemoteSource` ; registre vide jusqu'à T8 |
| T5 | fait | 14/12 | `test_mixing.py` vert (7 cas, dont déterminisme et frontière de lots) | glouton « le plus nombreux, différent du précédent » |
| T6 | fait | 14/12 | intégration → 7 passés (dont 300 clés × 4 tours en ordres opposés) | DÉFAUT trouvé : deux enregistrements en ordres opposés s'interbloquaient (`deadlock detected`, 1 fois sur 4) → ordre canonique des clés ; prouvé par mutation (le test renforcé échoue avec l'ancien code) |
| T7 | fait | 14/12 | unitaires feed → 70 passés ; gardes effects/shared → 2020 passés ; en dev, `FeedService.read()` pour le compte de preuve : mise à jour gardée, seconde lecture sur la même | revue à froid : un attendant refusait la mise à jour publiée par un autre worker (datée de son début) → accepte toute mise à jour encore dans l'intervalle ; une offre illisible lit « indisponible » (ADR-292) sans ligne de registre ; consultations inscrites une fois par mise à jour ; `user_data_map_feed.py` créé (le fichier principal dépassait son plafond de 600 lignes logiques d'une ligne) |
| T8 | fait | 14/12 | intégration `test_notification_sources.py` verte ; unitaires feed verts | clés `hb:`/`in:`/`di:`, cartes non cliquables ; l'ouverture montre le message que LIA a posté (vu par la personne), jamais un sujet interne |
| T9 | fait | 14/12 | intégration `test_routine_and_reminder_sources.py` → 2 passés | une routine = SA prochaine occurrence (clé avec l'instant), passages `FIRED_OUTCOMES` seulement ; rappel clé `{id}:{échéance}` |
| T10 | fait | 14/12 | intégration `test_workboard_and_meeting_sources.py` → 2 passés | revue à froid : faits du workboard = vidage du `payload` (identifiants de personnes, `run_id`) → vocabulaire fermé + nom de l'auteur, prouvé ; réunion : premier point, aucune colonne lourde |
| T11 | fait | 14/12 | intégration `test_sms_and_mail_sources.py` → 3 passés ; unitaire `test_mail_source.py` → 4 passés (aucune requête au fournisseur, boîte absente → illisible) ; suites SMS + analyse : 102 intégration, 470 unitaires | garde des appelants directs : `mail.py` déclaré ; une priorité « normal » devenue urgente par sa date limite est montrée |
| T12 | fait | 14/12 | intégration `test_news_and_health_sources.py` → 3 passés ; `test_queries.py` + `test_labels.py` verts | jour en cours exclu dans un fuseau éloigné d'UTC (Auckland) ; favorites sans catégories actives → tout |
| T13 | fait | 14/12 | intégration `test_peer_sources.py` → 1 passé (bloqué absent, message expiré sans extrait, `img:`/`cap:`/`acc:`, nouveau niveau = nouvelle carte, pair sans nom absent) | revue du lot C : 6 défauts trouvés et corrigés (voir « Décisions ajoutées ») ; portes : unitaires feed + réunions + pairs 851, intégration 62, gardes + effects/shared 2103, mypy strict des tests |
| T14 | fait | 14/12 | unitaires `test_provider_sources.py` → 7 passés (une lecture par mise à jour, fenêtre demandée, occurrences, RDV terminé écarté, coupe sans total, minuit local, anniversaire daté par `days_until`) | garde des appelants directs : `calendar.py` déclaré |
| T15 | fait | 14/12 | unitaires `test_weather_source.py` → 4 passés ; intégration `test_weather_firings.py` → 1 passé | rôle du jour dans la clé, avertissement levé écarté, illisibles dits |
| T16 | fait | 14/12 | unitaires `test_media_sources.py` → 4 passés, `test_registry.py` → 4 passés ; suites media + startup + effects + briefing : 3 257 passés ; intégration feed 27 ; `task test:backend:unit:fast` : 78 852 passés, 4 échecs → 3 corrigés (table des routes, démonstrateur ×2), le 4e = fichiers neufs non indexés (propriétaire) | revue du lot D : aucun défaut bloquant ; mypy strict des tests OK |
| T17 | fait (S1 → T24) | 14/12 | garde des listes fermées (`lib/feed/schemas.ts` déclaré) → verte ; `tsc --noEmit --incremental false` → 0 erreur (10 montages de test complétés de `feedEnabled`) ; suites nav/en-tête/réglages corrigées (ordre décidé : Accueil, Fil, Chat) | S1 (seuil du dock avec une 12e icône) mesuré avec les parcours Playwright de T24 |
| T18 | fait | 14/12 | vitest : `feed-contract` 3, `feed-wording` 7 (vraies langues FR/EN, fuseaux Paris/Auckland), `useFeed` (programmation, page masquée — mutation prouvée), `FeedPage` 10 | i18n : 6 langues à parité (`validate_translations.py`), passe d'intégrité propre |
| T19 | fait | 14/12 | `swipe-row` 13 (dont défaut « supprimer » et variante neutre) ; `useFeedDismissal` (optimiste, annulation, refus → retour + erreur dite) | |
| T20 | fait | 14/12 | `feed-targets` 7 (dont Média lu par son lecteur, archive News toujours ouvrable) ; `FeedSettings` 5 ; `useFeedPreferences` 3 | `task lint:frontend` : voir revue du lot E |
| T21 | fait | 14/12 | `metrics_feed.py` (3 métriques ; le `_count` de l'histogramme compte les mises à jour, pas de compteur `feed_refresh_total` en double) ; rangée « Feed (ADR-422) » de `25-briefing.json` (1 stat + 4 courbes) ; `task dashboards:fix` + `task lint:observability` verts ; 4 gardes de métriques (229 tests) ; test de comptage dans `test_service.py` (18 verts) | aucune alerte : rien d'exporté à zéro |
| T22 | fait | 14/12 | ADR-422, `FEED.md` (coût par déclencheur vérifié source par source), `ADR_INDEX`, `INDEX` (doc + analyse + plan), FAQ `feed` ×6 (6 questions, 137 tests FAQ verts, parité i18n), `docs/knowledge/52_feed.md`, cartes vivantes (`f.feed`, `t.feed`, entrée 422, ×6, empreintes posées), comptes réalignés (`bump_surfaces --counts-only`, `release:check` vert), pointeur `CLAUDE.md` (+ plafond relevé avec sa raison), `AGENTS.md` régénéré ; `task lint:docs:preview` vert | `task lint:docs` tant que rien n'est indexé : 5 constats « absent de l'index » des cartes (route, domaine, composants, fichier ADR) |
| T23 | fait | 14/12 | bloc `[106]` FEED (prod) / `[108]` (dev) dans `.env.example`, `.env.prod.example` et les deux vivants correspondants, sommaire compris ; démonstrateur : `FEED_ENABLED` seul (réglages = défauts du code) ; 6 gardes d'environnement vertes (80) | |
| T24 | fait | 14/12 | `e2e/fixtures/feed.ts` (réponses du serveur, champ pour champ) + `e2e/smoke/feed-page.spec.ts` (5 parcours : place dans l'en-tête et le menu du logo, jours et repère, notices, axe en clair/sombre/OLED, filtres repliés, rafraîchissement et refus « trop tôt », retrait clavier + focus + Annuler, glissement tactile, retrouvés dans les réglages, couleur d'un type rétroactive, 320 px sans débordement) ; S1 : dock et atteignabilité à 12 icônes verts à 1184/1280/1536 px (seuil 74rem gardé) ; 39/39 verts sur le bundle de production (`.next-e2e`, port 3100) | passe à l'image faite (390, 320, 1280 × clair, sombre, OLED, réglages) ; le haut de page sombre (scène violette, notices peu contrastées) relève des composants partagés et de la bascule de thème du test, pas du fil |
| T25 | fait | 14/12 | mesures réelles (dev, compte de preuve) consignées ; portes du 14/12 soir sur l'état final : lint (toutes les sous-portes, docs en aperçu) 0, `test:markers`, `mobile:test`, `test:deploy` (208), `test:install:hermetic` (101) 0 ; unitaires serveur 78 870 verts ; couverture frontale 27 821 verts, seuils tenus ; parcours 40/40 sur bundle de production ; revues adversariales à froid faites à chaque vague (défauts corrigés, chacun avec un test qui échoue sans lui) | rouges tant que les 107 neufs ne sont pas indexés : `test_tracked_imports_resolve_guard`, `test_doc_audit_adr_link_guard`, `test_doc_maps_guard`, `tracked-imports.guard` (web) ; leurs variantes « aperçu » vertes |

Estimation (rythme réel de l'agent) : 12 à 15 h de travail continu, dont 4 à 5 h de portes et de preuves.
