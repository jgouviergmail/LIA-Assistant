# Accès externe (Audio Direct) — plan d'exécution côté LIA

> **Pour l'agent qui exécute :** exécuter ce plan tâche par tâche, INLINE, avec
> `superpowers:executing-plans` — jamais de sous-agent (règle du propriétaire). Chaque étape a une
> case `- [ ]` à cocher ; le **journal** en fin de document est la vérité de l'avancement. Si tu
> reprends ce chantier dans une autre session, lis d'abord la section **Reprendre**.

**But :** une section de réglages « Accès externe (Audio Direct) » qui génère une clé, et une porte
`/assistant/live` par laquelle l'appareil qui détient cette clé tient une session Live direct du
compte, exactement comme le navigateur.

**Architecture :** un genre de clé de plus dans le domaine `external_access` (mêmes tables, même
format de secret), ses routes de réglages, et un routeur d'appareil qui résout la clé en compte puis
appelle `LiveService` tel quel. Deux ajouts au service Live : un fournisseur nommé à l'ouverture, et
la clé d'origine gardée dans l'enregistrement de session. Aucune règle d'autorité propre : le relais
de fin de session est celui d'une session du navigateur.

**Pile :** FastAPI, SQLAlchemy 2 async, Alembic, Redis, Pydantic 2 ; Next.js 16, React 19,
react-i18next, vitest, Playwright.

**Spécification :** `docs/superpowers/specs/2026-12-15-companion-device-live-direct-design.md`
(§ 5). Ce plan l'exécute ; lire les deux. Plan jumeau :
`docs/superpowers/plans/2026-12-15-companion-firmware-plan.md`.

---

## Contraintes globales

- **Aucune régression :** la porte est éteinte par défaut (`EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED`),
  les suites existantes de `live` et `external_access` restent vertes sans modification de leurs
  attendus.
- **Décision du propriétaire (15/12) :** la section ne fait que générer la clé ; ni niveau, ni
  option, ni interrupteur propre ; la session se comporte comme un Live direct de LIA.
- **Règles du dépôt** (`CLAUDE.md`, `apps/web/CLAUDE.md`) : typage strict, raisers centralisés,
  structlog, six langues, constantes centralisées, documentation et ADR, garde des guides.
- **Règles du propriétaire :** aucune action git ; tout inline ; les fichiers `.env` vivants suivent
  (noms et états seulement, jamais une ligne affichée) ; toute fonctionnalité utilisateur entre dans
  la FAQ en six langues ; cartes `/maps` à jour ; `CLAUDE.md` : ajout minimal.
- **Compétences à charger à l'exécution :** `lia-migration` (L1), `lia-design` et `lia-i18n` (L7),
  `lia-adr` (L8).
- **Noms figés :** genre `audio_direct_key` ; réglage `EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED` ;
  routes de réglages sous `/external-access/audio` ; porte sous `/assistant/live` ; drapeau publié
  `external_access_audio_direct_enabled` ; section web `external-audio-access` ; clés de traduction
  sous `settings.external_audio_access`.

## Points d'attention

1. Une clé API présentée à la porte audio, ou une clé audio à la porte texte : le même 401 qu'une
   clé inconnue (L2).
2. Une clé révoquée en pleine session : l'appel suivant est refusé, la session expire à son
   plafond, rien ne reste réservé (L6).
3. Le navigateur ouvre une session pendant que l'appareil en tient une, et l'inverse : la première
   est close « remplacée », l'appel suivant de son détenteur lit `session_not_found` (L6).
4. Une clé tente de piloter une session qu'elle n'a pas ouverte (celle du navigateur, ou celle
   d'une autre clé) : `session_not_found` (L6).
5. L'opérateur ferme la capacité `external_access` ou `live` pendant qu'une clé existe : la porte
   se ferme, la clé reste listée et révocable (L4, L6).
6. Retour arrière de la migration avec des clés audio présentes (L1).

## Carte des fichiers

```
apps/api/src/core/constants.py                         (+ défaut du réglage)
apps/api/src/core/config/external_access.py            (+ external_access_audio_direct_enabled)
apps/api/alembic/versions/<date>-<rev>_external_access_audio_direct_keys.py
apps/api/src/domains/external_access/
    vocabulary.py  models.py  repository.py  keys.py  authentication.py  principal.py   (modifiés)
    audio_schemas.py  audio_settings_router.py                                          (créés)
    live_schemas.py  live_door.py  live_router.py                                       (créés)
apps/api/src/domains/live/{service.py,session_start.py,session_store.py}                (modifiés)
apps/api/src/api/v1/routes.py                           (montage + drapeau publié)
apps/api/src/infrastructure/observability/metrics_external_access.py   (libellés de route)
apps/api/tests/unit/domains/external_access/{test_audio_keys.py,test_audio_settings_router.py,test_live_router.py}
apps/api/tests/integration/domains/external_access/{test_audio_keys_db.py,test_live_door_flow.py}
apps/api/tests/unit/domains/live/test_session_store.py  (aller-retour du nouveau champ)
apps/web/src/types/external-audio-access.ts
apps/web/src/hooks/useExternalAudioAccess.ts
apps/web/src/components/settings/{ExternalAudioAccessSettings.tsx,ExternalAudioAccessKeyRow.tsx}
apps/web/src/components/settings/settings-section-registry.tsx   apps/web/src/lib/{settings-sections,settings-search,settings-section-icons,capability-sections,capability-availability}.ts
apps/web/src/hooks/useSettingsAvailability.ts   apps/web/src/types/app-config.ts
apps/web/locales/{en,fr,de,es,it,zh}/translation.json
apps/web/src/components/settings/__tests__/ExternalAudioAccessSettings.test.tsx
apps/web/e2e/smoke/external-audio-access-settings.spec.ts
docs/architecture/ADR-423-*.md  docs/technical/{EXTERNAL_ACCESS,LIVE_MODE}.md  docs/knowledge/51_external_access.md
docs/INDEX.md  docs/architecture/ADR_INDEX.md  CLAUDE.md  AGENTS.md  .env*.example  cartes
```

## Interfaces partagées

**Contrat de la porte** (spécification § 5.2) — requêtes et réponses JSON, refus en texte brut avec
`X-LIA-Error`, authentification `Authorization: Bearer lak_…` :

| Route | Requête | Réponse |
|---|---|---|
| `POST /assistant/live/sessions` | `{provider, discussion?, create?}` | 201 `{session_id, provider, connection, audio_transport, credential, connect_within_seconds, setup, expires_in_seconds, session_max_minutes, extension_minutes, extension_prompt_seconds, turn_text_max_chars, lookup_failed_line}` |
| `POST …/sessions/{id}/tools` | `{name, arguments}` | 200 `{text, ok, activity: {family, outcome} \| null}` |
| `POST …/sessions/{id}/turns` | `{user_text?, assistant_text?}` | 204 |
| `POST …/sessions/{id}/extend` | — | 200 `{expires_in_seconds}` |
| `POST …/sessions/{id}/end` | `{outcome, detail?, provider_conversation_id?}` | 200 `{relay, duration_seconds}` |

Les durées sont RELATIVES (secondes) : un appareil n'a pas toujours l'heure juste. Les horodatages
d'un tour sont posés par le serveur.

**Côté Python :**

```python
class CredentialKind(StrEnum):            # vocabulary.py
    PERSONAL_KEY = "personal_key"
    AUDIO_DIRECT_KEY = "audio_direct_key"

@dataclass(frozen=True, slots=True)
class AudioDirectPrincipal:               # principal.py
    user_id: UUID; grant_id: UUID; language: str; timezone: str

async def authenticate_audio_key(authorization: str | None) -> AudioDirectPrincipal   # authentication.py
async def issue_audio_key(db: AsyncSession, owner_id: UUID, *, label: str) -> IssuedAudioKey   # keys.py
# repository : count_active(owner_id, kind), owned_active(owner_id, key_id, kind), active_with_prefix(owner_id, kind)
# LiveService.start(..., provider_id: str | None = None, external_grant_id: UUID | None = None)
# LiveSessionRecord.external_grant_id: uuid.UUID | None = None
```

---

## Phase A — La clé

### L1 — Genre de clé, modèle, migration

**Fichiers :** `vocabulary.py`, `models.py`, `repository.py`, la migration, tests
`tests/integration/domains/external_access/test_audio_keys_db.py`.

- [x] Charger la compétence `lia-migration`.
- [x] Tests d'intégration d'abord (PostgreSQL) : une clé `audio_direct_key` sans niveau est
  acceptée ; avec un niveau elle est refusée par la contrainte ; une clé `personal_key` sans niveau
  est refusée ; `count_active` et `active_with_prefix` ne mélangent pas les genres.
- [x] Migration : `ck_external_access_grants_kind` admet les deux genres ; `access_level` devient
  nullable ; `ck_external_access_grants_level` devient « clé personnelle avec un niveau, ou clé
  audio sans niveau ». Retour arrière : les clés audio et leurs secrets sont supprimés (dit dans la
  migration), puis les contraintes d'origine sont rétablies (point d'attention 6, testé).
- [x] `repository.py` : le genre devient un paramètre obligatoire de `count_active`,
  `owned_active`, `active_with_prefix` ; les appelants existants passent `PERSONAL_KEY`.
- [x] Preuve : tests verts, `task db:migrate:replay-check`, une seule tête Alembic.

### L2 — Vie de la clé, authentification par genre

**Fichiers :** `keys.py`, `authentication.py`, `principal.py`, `audio_schemas.py`, tests
`tests/unit/domains/external_access/test_audio_keys.py`.

- [x] Tests d'abord : `issue_audio_key` rend un secret une fois et ne stocke que son empreinte ;
  rotation et révocation ne touchent que le genre demandé (une clé API n'est ni tournée ni révoquée
  par les routes audio, et inversement : 404) ; point d'attention 1 dans les deux sens ;
  `authenticate_audio_key` ne lit pas l'interrupteur de la personne (propre à l'API) et refuse si
  la capacité `external_access` est fermée.
- [x] Implémenter. Le plafond de clés (`external_access_max_keys_per_user`) se compte par genre.
- [x] Preuve : tests verts ; la suite existante `tests/unit/domains/external_access` verte.

## Phase B — Réglages serveur

### L3 — Réglage, drapeau publié

**Fichiers :** `core/constants.py`, `core/config/external_access.py`, `api/v1/routes.py`, les
modèles `.env*.example`, les quatre `.env` vivants, test
`tests/unit/core/config/test_external_access_settings.py`.

- [x] `EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED` (défaut faux) ; le drapeau publié par `/config` vaut
  ce réglage ET `live_enabled` (ET `external_access_enabled` : voir le ruling du journal).
- [x] Modèles d'environnement : la clé avec sa valeur par défaut et son commentaire ; garde
  `test_env_template_parity_guard.py` verte. Fichiers vivants : la clé ajoutée (développement :
  activée ; production : la valeur du modèle, à activer par le propriétaire au déploiement).
- [x] Preuve : tests verts, `task lint:hygiene`.

### L4 — Routes des réglages

**Fichiers :** `audio_settings_router.py`, `audio_schemas.py`, `routes.py`, tests
`tests/unit/domains/external_access/test_audio_settings_router.py`.

- [x] Tests d'abord : `GET /external-access/audio` rend l'adresse de la porte et les clés (jamais un
  secret) avec `Cache-Control: no-store` ; `POST /keys` et `POST /keys/{id}/rotate` exigent une
  ré-authentification récente et la capacité ouverte ; `DELETE /keys/{id}` reste possible capacité
  fermée (point d'attention 5) ; la clé d'un autre compte lit 404 ; limite d'écriture par minute.
- [x] Schémas : `AudioKeyView {id, label, prefix, created_at, last_used_at}`,
  `IssuedAudioKeyView {key, secret}`, `AudioDirectView {live_url, keys}`,
  `AudioKeyCreateRequest {label}` (mêmes bornes de libellé que la clé API, champs inconnus refusés).
- [x] Montage sous le drapeau de L3 ; gardes de câblage des capacités à jour
  (`test_capability_route_wiring.py`, `test_capability_coverage.py`).
- [x] Preuve : tests verts.

## Phase C — La porte

### L5 — Service Live : fournisseur nommé, clé mémorisée

**Fichiers :** `live/service.py`, `live/session_start.py`, `live/session_store.py`, tests
`tests/unit/domains/live/test_session_store.py` et un test d'admission.

- [x] Tests d'abord : l'aller-retour JSON de l'enregistrement couvre `external_grant_id` (absent
  d'un enregistrement d'avant : lu `None`) ; `_admit` avec un fournisseur nommé ouvre sur son
  connecteur même quand le compte en préfère un autre, et répond `connector_missing` sans lui ;
  sans fournisseur nommé, comportement d'aujourd'hui inchangé.
- [x] Implémenter, sans toucher aux formes reflétées par les types web.
- [x] Preuve : tests verts ; toute la suite `tests/unit/domains/live` verte.

### L6 — Routeur de l'appareil

**Fichiers :** `live_schemas.py`, `live_door.py`, `live_router.py`, `routes.py`,
`metrics_external_access.py`, tests `test_live_router.py` (unitaire) et `test_live_door_flow.py`
(intégration, fournisseur simulé).

- [x] Tests d'abord :
  - ouverture : le mode est toujours `direct` ; `provider` obligatoire ; discussion résolue comme
    sur la porte texte (principale, identifiant, nom, création) ; la réponse porte chaque champ du
    contrat, en durées relatives ; les refus du service Live sortent en texte avec leur code
    (`connector_missing`, `session_in_progress`, `instance_busy`, `mint_rate_limited`,
    `mode_unsupported`, `agent_not_ready`, `provider_refused`) ;
  - admission : fenêtres par clé et par compte à l'ouverture seulement, fermées en cas de panne du
    compteur (503 avec `Retry-After`) ; plafonds du compte et de l'instance ;
  - outils : le texte et l'activité réduite à `{family, outcome}` ; budget de consultations
    respecté ; un outil non déclaré rend la phrase de refus, `ok` faux ;
  - tours : gardés dans l'enregistrement, horodatés par le serveur, 204 ;
  - prolongation : le plafond bouge, durée relative rendue ;
  - clôture : carte et relais programmés comme pour le navigateur ; `relay` vaut `scheduled` ou
    `empty` ;
  - points d'attention 2, 3, 4 et 5.
- [x] Implémenter : classe de route qui rend les refus en texte brut avec `X-LIA-Error` et compte
  chaque requête (`external_access_requests_total{route,status}` avec les libellés `live_start`,
  `live_tool`, `live_turn`, `live_extend`, `live_end`) ; dépendances de capacité `live`.
- [ ] Preuve : tests verts ; sur l'instance de développement, parcours réel au `curl` avec une clé
  de preuve : ouverture puis clôture (aucune salle rejointe : non facturée). — tests verts FAITS ;
  le parcours réel touche le fournisseur sur la clé du propriétaire : à son accord.

## Phase D — Web

### L7 — Section « Accès externe (Audio Direct) »

**Fichiers :** ceux de la carte, partie web. Charger `lia-design` et `lia-i18n`.

- [x] Tests d'abord (vitest) : la section liste les clés ; « Créer la clé » demande un nom
  d'appareil, passe par la ré-authentification, montre le secret une fois avec son annonce
  `role=status` ; rotation et révocation ; capacité fermée → clés listées et révocables, aucune
  création ; erreurs dites ; noms accessibles en anglais et en français.
- [x] Section placée après « Accès externe (API) », même icône de famille, mêmes primitives
  (`SettingsSection`, `StepUpDialog`, `RetryButton`, `Skeleton`) ; aucun sélecteur de niveau, aucune
  option.
- [x] Enregistrement de la section : registre, sections, recherche, icônes, disponibilité, types de
  configuration ; six langues à parité stricte (`task lint:i18n`).
- [x] Parcours hermétique Playwright sur le modèle de `external-access-settings.spec.ts`
  (1280 clair, 360 sombre).
- [x] Preuve : `task lint:frontend`, `task test:frontend`, le parcours vert ; l'écran regardé à
  l'image aux deux largeurs. (`task lint:frontend` complet et la suite entière : en L9.)

## Phase E — Documentation et portes

### L8 — Documentation

- [x] Charger `lia-adr` ; ADR-423 (la décision, ce qu'elle étend d'ADR-420, ce qu'elle réutilise
  d'ADR-299/300/301/393, ce qui est écarté et pourquoi) ; index des ADR ; cartes en six langues
  (`task docs:maps`). — numéro réel : **ADR-424** (423 pris par un autre chantier).
- [x] `docs/technical/EXTERNAL_ACCESS.md` (la porte audio, ses codes, son admission) et
  `LIVE_MODE.md` (une session ouverte par clé) ; page de connaissance ; `docs/INDEX.md` (aucun
  document technique nouveau : rien à y ajouter).
- [x] FAQ en six langues : une question de plus dans la section d'accès externe, compteur à jour.
- [x] `CLAUDE.md` : une puce de deux à quatre lignes sous « Platform, accounts and surfaces », puis
  `task docs:sync-agents` ; budget tenu (`task docs:budget`).
- [x] `task release:sync-counts` ; `task lint:docs:preview` vert.

### L9 — Portes

- [x] `task lint` ; `task test:backend:unit:fast` ; intégration `external_access` et `live` ;
  `task test:frontend` ; `task db:migrate:replay-check` ; `task ci:fast` — chaque étape jouée (voir
  le journal) ; restent rouges les seules gardes qui lisent l'index git (`lint:docs`, deux gardes
  d'imports suivis, `doc_audit`, cartes), jusqu'à l'indexation des fichiers neufs ;
  `lint:docs:preview` et les instruments `--include-unstaged` verts. Non rejoués : la variante
  séquentielle `test:backend:unit:coverage` et la couverture d'écart (`ci` complet).
- [x] Revue à froid exhaustive de chaque fichier touché (règle du propriétaire).
- [x] Liste des fichiers neufs à indexer, remise au propriétaire (`to_index.txt`, 27).

---

## Reprendre

1. Lire la spécification § 5, puis le journal.
2. Vérifier la tête Alembic et l'état de l'arbre (`git status --short apps/api/src/domains/external_access`).
3. La porte reste éteinte en production tant que le propriétaire ne l'active pas.

## Journal

- 2026-12-15 — plan écrit, rien d'implémenté.
- 2026-12-16 — **Feu vert implicite du propriétaire** : « LIA_DEVICE_KEY j'attends que tu
  implémentes dans LIA » (après « config renseignée pour PROD » du compagnon). Exécution inline.
  **Note :** le numéro ADR-423 du plan a été pris entre-temps par un autre chantier (parité des
  surfaces) : L8 prendra le prochain numéro libre (`lia-adr`).
- 2026-12-16 — **L1 fait.** Migration `df366dd4c359` (après `16a8d8aae1a9`, lot JEV d'une autre
  session) : genre `audio_direct_key`, `access_level` nullable, contrôle de niveau « clé API avec
  son niveau, ou clé audio sans niveau ni option concise », commentaires de colonnes recopiés du
  modèle (sans quoi `alembic check` rougit). **Défaut trouvé par le test et corrigé :** la première
  écriture du contrôle laissait passer une clé API sans niveau — un `CHECK` n'échoue que sur FAUX
  et `NULL IN (…)` vaut NULL ; `access_level IS NOT NULL` est maintenant écrit. Le dépôt nomme le
  genre partout, `resolve` compris (une clé audio présentée à la porte texte lit le 401 d'une clé
  inconnue) ; `vocabulary.api_key_level` lit le niveau d'une clé API et refuse son absence (plus
  de `AccessLevel(None)` possible). Preuves : `test_audio_keys_db.py` (4) et
  `test_audio_keys_migration_pg.py` (retour arrière avec clés présentes : clés audio et secrets
  supprimés, clés API gardées, contrôles d'origine rétablis, puis montée) verts ;
  `test_keys_db.py` (appels de `resolve` complétés du genre, attendus inchangés) vert ;
  intégration `external_access` 56/56, unitaires 161/161 ; `task db:migrate:replay-check` vert
  (chaîne, aller-retour de la tête, structure, `alembic check`) ; tête unique ; **migration
  `df366dd4c359` EN DEV** (`lia-api-dev` redémarré, `alembic_version` lue).
- 2026-12-16 — **L2 fait.** `keys.py` : un chemin commun par genre (`_issue`, `_rotate`,
  `_revoke`), les fonctions de la clé API inchangées dans leur comportement, celles de la clé audio
  ajoutées (`issue_audio_key`, `rotate_audio_key`, `revoke_audio_key`, `list_audio_keys`) ; le
  journal de chaque acte porte le genre. `authentication.authenticate_audio_key` : capacité d'abord
  (porte fermée = aucune lecture), genre audio seul, aucun interrupteur de la personne ; principal
  `AudioDirectPrincipal`. `schemas.clean_key_label` partagé par les deux genres ; `audio_schemas.py`
  créé (vue, clé émise, vue de section, demande de création). **Ruling :** les tests de L2 sont
  d'intégration (PostgreSQL) et non unitaires comme le nommait le plan — la vie des clés API est
  déjà prouvée ainsi (`test_keys_db.py`, `test_entry_door_db.py`) et une transition de
  persistance se prouve sur la vraie base (CLAUDE.md, Assurance) ; coût si faux : aucun, un test
  unitaire n'ajouterait qu'un double du dépôt. Preuves : `test_audio_keys_db.py` (9) et
  `test_audio_entry_door_db.py` (5) verts ; `api_key_level` testé (`test_vocabulary.py`) ;
  **mutations 8/8 tuées** (porte audio sur clés API, plafond compté sur l'autre genre, révocation
  soumise à la capacité, rotation gardant l'ancien secret, rotation/révocation audio atteignant une
  clé API, émission sans capacité, porte audio lisant l'interrupteur API) ; unitaires
  `external_access` 162/162, intégration 66/66 ; Black, Ruff, MyPy verts.
- 2026-12-16 — **L3 fait.** **Ruling :** la spécification (§ 5.1) dit à la fois « ne dépend pas
  du drapeau de la porte texte » et « la porte répond aux capacités `external_access` et `live` » ;
  or la capacité `external_access` a pour plafond de déploiement `EXTERNAL_ACCESS_ENABLED`
  (`feature_switches/registry.py`, `env_flag`). Les deux phrases ne tiennent ensemble que si la
  section et la porte exigent aussi ce plafond : sinon une section s'afficherait dont la création
  de clé échouerait toujours. Décidé : UN prédicat, `external_access/audio_availability.
  audio_direct_deployed()` = `EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED` ET `LIVE_ENABLED` ET
  `EXTERNAL_ACCESS_ENABLED`, lu par le montage des routes et par `/config`
  (`external_access_audio_direct_enabled`). Ce qui reste indépendant : l'interrupteur de la
  personne de la porte texte (une personne peut avoir l'API éteinte et l'audio en service). Coût
  si faux : un opérateur qui voudrait l'audio sans la porte texte doit ouvrir
  `EXTERNAL_ACCESS_ENABLED`, ce qui ne publie que la section des clés API (chaque personne garde
  sa porte texte fermée tant qu'elle ne l'allume pas). À dire dans l'ADR. Fichiers : constante
  `EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED_DEFAULT`, réglage, prédicat, `/config` ; quatre gabarits
  (texte complet dans `.env.example` / `.env.prod.example`, raison du « non » dans ceux du
  démonstrateur) ; **quatre vivants** écrits par script (noms et états seulement ; tous en CRLF,
  ancre unique, python-dotenv : seule la clé ajoutée, aucun `\r\r\n`) : `.env` vrai, `.env.prod`
  FAUX (à allumer par le propriétaire au déploiement), démonstrateur faux ×2 ; sauvegardes
  `C:\Users\jgouv\LIA-sauvegardes\env-avant-audio-direct-20261216`. Preuves : tests du réglage et
  du prédicat (8) verts ; gardes d'environnement et du démonstrateur 439 verts (2 sauts
  préexistants) ; `task lint:hygiene` vert. Le type web `app-config.ts` est une interface à champs
  optionnels (pas de décodeur strict) : le nouveau champ ne casse rien avant L7.
- 2026-12-16 — **L4 fait.** `audio_settings_router.py` (préfixe `/external-access/audio` : `GET`,
  `POST /keys`, `POST /keys/{id}/rotate`, `DELETE /keys/{id}`), limiteur d'écriture propre
  (`external_access_audio_settings_write`, même plafond par minute que la section API, pour que
  les deux sections ne s'affament pas), capacité `external_access` sur créer et tourner SEULS,
  ré-authentification récente sur ces deux actes, `no-store` partout ; `settings_view.
  live_door_url()` ; montage sous `audio_direct_deployed()`. Les gardes de câblage
  (`test_capability_route_wiring.py`, `test_capability_coverage.py`) mappent un routeur par
  capacité : inchangés et verts ; l'emplacement des gardes du routeur audio est épinglé dans son
  propre test. Preuves : `test_audio_settings_router.py` (14 : vue et actes sans cache, chaque
  acte nommant le compte de la session, porte fermée dite avant la ré-authentification, liste et
  révocation porte fermée, 7 demandes malformées refusées, gardes sur les deux actes seuls,
  limiteur sur les trois écritures, adresse de la porte) ; `test_audio_availability.py` (5, dont
  le montage rechargé prédicat vrai puis faux) ; intégration : la clé audio d'un autre compte lit
  404 (`test_audio_keys_db.py`, 10) ; gardes de capacités et du démonstrateur 341 verts ; Black,
  Ruff, MyPy (28 fichiers) verts.
- 2026-12-16 — **L5 fait.** `LiveSessionRecord.external_grant_id` (aller-retour JSON, absent =
  `None`) ; `LiveConnectorService.active_connector_of(user_id, provider_id)` (le connecteur actif
  d'UN fournisseur ou rien ; `connector_of` le lit désormais, comportement inchangé) ;
  `LiveService._admit(…, provider_id=None)` ouvre sur le connecteur nommé, sinon le choix du
  compte ; `start(…, provider_id=None, external_grant_id=None)` les passe à l'ouverture, qui
  écrit la clé dans l'enregistrement. Aucune forme reflétée par les types web ne bouge
  (`LiveSessionStartResponse` intacte). Preuves : aller-retour (`test_session_store.py`, 26) ;
  fournisseur nommé contre le choix du compte, fournisseur nommé sans connecteur →
  `connector_missing` sans réservation ni frappe, sans nom → choix du compte et aucune clé
  (`test_service.py`) ; suite unitaire `live` 566/566 ; Black, Ruff, MyPy (43 fichiers), cliquet
  de taille verts. L'avertissement `orphan_work_recovery_failed` des tests du service est
  préexistant (il sort sur un test non touché).
- 2026-12-16 — **L6 fait (code et tests ; parcours réel au propriétaire).** Fichiers :
  `device_route.py` (socle partagé par les deux portes, déplacé SANS changement de comportement de
  `router.py` : langue retenue, compteur, 422), `live_schemas.py` (contrat propre à l'appareil, les
  schémas du navigateur ne bougent pas ; motif d'identifiant de conversation rendu public dans
  `live/schemas.py`), `live_door.py`, `live_router.py` (`LiveDoorRoute` : refus Live avec leur
  phrase déjà traduite, autres refus par `render_refusal`, 422 commun, `X-LIA-Status: ok` +
  `no-store` sur toute réponse réussie), `LiveService.require_key_session` (UN contrôle : la
  session nommée est celle que la clé a ouverte), `authentication.refuse_key` rendu public,
  `admission.require_external_admission` accepte les deux principaux (la fenêtre du compte est
  commune aux deux genres), métriques : routes `live_*`, statut `ok`, codes de refus Live
  atteignables ; montage sous `audio_direct_deployed()`. **Rulings :** (1) l'ouverture n'accepte
  que les fournisseurs à connexion par jeton (Gemini, ElevenLabs, Fish Audio), dérivés de leur
  déclaration : un fournisseur à offre échangée (OpenAI) exigerait la route d'échange, absente de
  cette porte — 422 `external_access_request_invalid` ; (2) la prolongation rend AUSSI le nouveau
  jeton quand le fil en exige un (connexion par jeton sur socket), sinon `null` : sans lui une
  prolongation serait inutile sur ce fil — coût si faux : un champ ignoré par le micrologiciel
  Fish Audio ; (3) une discussion réinitialisée pendant l'ouverture (`ExecutionRevoked`,
  `ResourceConflictError`, `ResourceNotFoundError`) dit `discussion_changed` (409, code existant
  de la porte texte) ; un worker qui s'arrête (`AdmissionsClosed`) dit `instance_busy` (503), pas
  une discussion perdue — côté navigateur ces deux cas finissent aujourd'hui en 500 (aucun
  gestionnaire) : constat préexistant, hors périmètre, à signaler ; (4) le point d'attention 2 :
  une clé révoquée est refusée (401) à sa requête suivante ; la session abandonnée se comporte
  comme un onglet fermé sans clôture : l'enregistrement expire à son plafond et la réservation
  inactive est retirée par l'ouverture suivante (`prepare_live_retirement.retire_idle`) — rien de
  propre à l'appareil. Preuves : `test_live_router.py` (38 : ouverture directe sur le fournisseur
  nommé avec durées relatives, discussion nommée résolue comme la porte texte, 7 refus Live en
  texte avec leur code et leur compteur, discussion changée, worker qui s'arrête, 6 ouvertures
  injoignables refusées sans acte, admission à l'ouverture SEULE, refus d'admission avec
  `Retry-After`, interrupteur Live fermé sans lecture de clé, clé refusée 401 + défi, consultation
  réduite à `{family, outcome}`, session d'une autre clé → `session_not_found` sur les quatre
  routes, tour horodaté par le serveur, prolongation avec ou sans jeton, clôture, 6 corps
  malformés, identifiant trop long, forme de la porte) ; **mutations 21/21 tuées** ;
  `test_service.py` (la clé seule pilote sa session ; mutation tuée) ;
  `test_live_door_flow.py` (4, vraie base + vrai Redis, fournisseur simulé : ouvrir → tour gardé
  dans Redis → prolonger → clore → rouvrir ; une autre clé audio → 404, la clé API → 401 ; le
  navigateur remplace la session de l'appareil et l'inverse ; clé révoquée → 401) ; 2 mutations du
  service tuées par ce parcours ; suites `external_access` unitaires + `live` + gardes 839 vertes,
  intégration `external_access` 71/71 ; Black, Ruff, MyPy (75 fichiers) verts.
- 2026-12-16 — **L7 fait.** `hooks/useDeviceKeyActs.ts` (la mécanique commune aux deux sections :
  un acte à la fois, relecture en place, ré-authentification, secret en mémoire seulement) ;
  `useExternalAccess` y est branché SANS changement de comportement (ses 16 tests et son parcours
  Playwright verts) ; `useExternalAudioAccess`, `types/external-audio-access.ts`,
  `lib/external-audio-access/availability.ts` (la porte du drapeau publié : section montée,
  actes ouverts = drapeau ET interrupteur `external_access`), `ExternalAudioAccessSettings.tsx`
  (adresse, secret une fois annoncé, phrase « quiconque parle à l'appareil parle en ton nom »,
  clés, formulaire réduit au nom), `ExternalAudioAccessKeyRow.tsx` (nouveau secret, révocation) ;
  enregistrement : sections, registre, recherche (drapeau `externalAudioAccessEnabled`), icône
  `Podcast` (libre, exportée par la façade), disponibilité, type de configuration ; 11 fixtures
  typées complétées par script ; compte figé des sections 82 → 83 ; six langues
  (`settings.external_audio_access`, phrases communes recopiées de la section API de CHAQUE langue,
  aller-retour octet exact vérifié avant écriture) + mots-clés de recherche. **Ruling :** le plan
  disait « même icône de famille », mais chaque section porte son glyphe (doc de
  `settings-section-icons.ts`) : `Podcast`. Preuves : `ExternalAudioAccessSettings.test.tsx`
  (14, dont les noms accessibles rendus pour de vrai en anglais et en français) ; **mutations
  8/8 tuées** ; dossiers settings/lib/hooks/world : 10 013 tests verts après correction des deux
  attentes touchées (compte 83 ; test de disponibilité rendu significatif : la configuration
  publie le drapeau, et un cas prouve qu'une API sans lui ne liste pas la section) ; ESLint,
  Prettier, `tsc --noEmit --incremental false`, typage du paquet e2e verts ; parcours
  `external-audio-access-settings.spec.ts` (1280 clair, 360 sombre) ET celui de la section API :
  4/4 dans l'image Playwright officielle contre un paquet de production `.next-e2e` reconstruit
  (l'ancien, construit en `root` à 01 h 08 UTC par une autre session, empêchait l'utilisateur
  `node` de le remplacer : supprimé, sortie ignorée et régénérable) ; les deux lignes
  `.next-e2e` ajoutées au `tsconfig.json` par la construction retirées (garde verte, fichier
  identique à HEAD) ; serveur de preuve arrêté (PID à lui). Écran regardé à l'image : 1280 clair
  (vide, puis clé faite avec son secret), 360 sombre (clé faite ; capacité fermée : la phrase en
  tête, la clé révocable par son menu) — rendu cohérent avec la section API.
- 2026-12-16 — **L8 fait.** ADR-424 (`docs/architecture/ADR-424-Audio-Direct-…`), son entrée
  d'index, cartes vivantes (`history.json` + titre et deux-trois phrases dans les six langues,
  écrites, pas recopiées), `task docs:maps` + `release:sync-counts` (421 fichiers ADR, ADR-424 le
  dernier) — leurs constats « ADR-423/424 names no ADR file » ne tiennent qu'à l'index git (deux
  ADR non indexés) : re-rendus avec `--include-unstaged`, verts ; `EXTERNAL_ACCESS.md` § Audio
  Direct + table des données ; `LIVE_MODE.md` § clé d'un appareil ; page de connaissance
  `51_external_access.md` ; FAQ q7 en six langues (compte 6 → 7, gardes FAQ vertes) ; puce
  `CLAUDE.md` (budget 158 399 / 160 730), `AGENTS.md` régénéré ; `task lint:docs:preview` vert
  (vivants : 0 lien cassé, 0 chemin périmé, 0 orphelin ; faits : 0 dérive).
- 2026-12-16 — **Revue à froid et L9 (portes).** Constats de la revue, tous corrigés avec leur test :
  (1) `live_door._account` ne vérifiait pas la suppression du compte (`deleted_at`), que
  `repository.resolve` vérifie : aligné, trois cas en test (absent, inactif, supprimé → 401) ;
  (2) le nœud de capacité `external_access` comptait aussi les clés audio sur la carte de la
  section **API** : filtré par genre (`capabilities/service.py`), test d'intégration (1 clé API + 2
  audio → 1 ; mutation tuée) ; (3) **défaut préexistant** : une ouverture Live du NAVIGATEUR dont
  la réservation est révoquée pendant la préparation chez le fournisseur (discussion
  réinitialisée, autre ouverture) levait `ExecutionRevoked` sans traduction → 500. Corrigé à la
  racine (`session_start.start_session` → `session_not_found`, la convention de `session_work`),
  test rouge → vert ; **ruling (3) de L6 amendé** : la branche `AdmissionsClosed` de la porte était
  inatteignable (l'ouverture Live ne passe pas par la porte d'admission du graphe) — code mort
  retiré avec son test ; la porte garde `discussion_changed` pour une discussion nommée
  réinitialisée ou supprimée avant la réservation (409/404 de `resolve_target`) ; ADR-424,
  `EXTERNAL_ACCESS.md`, `LIVE_MODE.md` corrigés en conséquence ; (4) **régression de mon fait** au
  cliquet de complexité : `LiveSessionRecord.from_json` 14 → 15 avec le nouveau champ ; décomposé
  (`_stored_uuid`, 12), cliquet revenu à 219. Portes : `task lint` vert sauf `lint:docs`, rouge
  du seul fait de l'index git (ADR-423/424, fichiers JEV d'une autre session et mes fichiers
  neufs non indexés) — `task lint:docs:preview` vert ; intégration `live` + `external_access`
  112 + 1 ; unitaires `external_access` + `live` 790 ; parcours Playwright 4/4. `task ci:fast`
  s'arrête sur `lint:docs` tant que les fichiers ne sont pas indexés : ses autres étapes sont
  lancées une à une (résultats ci-dessous). Fichiers neufs à indexer (26) :
  `.superpowers/sdd/2026-12-15-external-access-audio-direct-plan/to_index.txt`.
- 2026-12-16 (après-midi) — **L9, suite : la suite unitaire complète a trouvé trois défauts de mon
  fait, corrigés avec leurs tests.** Suite `task test:backend:unit:fast` : 79 306 réussis, 8 échecs,
  6 erreurs. (1) **La garde de la table des routes par capacité** (`test_capability_route_table_guard`)
  ne lisait pas `if audio_direct_deployed():` dans `routes.py` (elle n'accepte que des lectures de
  drapeaux). L'écrire en drapeaux ne suffisait pas : la garde, puis le web
  (`CAPABILITY_ROUTER_FLAGS`), lisent un drapeau qui monte une route fermée par une capacité sans
  être son plafond comme un drapeau qui ferme TOUTE la capacité sur le web — éteint par défaut,
  `EXTERNAL_ACCESS_AUDIO_DIRECT_ENABLED` aurait masqué le mode Live et les clés API de chaque
  déploiement. **Ruling (amende L3 et L6) :** les routes des réglages audio sont montées avec
  celles des clés API, sous `EXTERNAL_ACCESS_ENABLED` ; créer et renouveler demandent
  `audio_direct_deployed()` (dépendance `_offered`, en tête, avant la ré-authentification) et
  refusent par la réponse même du garde de capacité (`feature_switches.guard.
  raise_capability_disabled`, extrait de `require_capability` sans changement de comportement) ;
  lire et révoquer restent ouverts (une clé faite avant un retrait reste visible et révocable,
  ADR-280). La porte Live demande ses deux capacités dans la lecture de la clé
  (`authenticate_audio_key`, `live` y rejoint `external_access`), comme la porte texte, et reste
  montée sur les trois drapeaux écrits dans la forme que la garde lit ; un test tient ce montage
  égal au prédicat sur les huit combinaisons. Table régénérée : seules mes quatre routes de
  réglages s'ajoutent, aucun drapeau de montage nouveau, aucune famille `/assistant`. Coût si faux :
  la fermeture de la porte par `live` est dans le code et non une dépendance nommée — la table
  (la carte du web) ne connaît aucune porte d'appareil, ce qui était déjà le cas de la porte texte.
  (2) **La section n'était pas classée côté serveur** (`test_layout_preferences` :
  `settings_surface.PERSONAL_SETTINGS_SECTION_TOKENS`) : l'épingler dans le dock aurait été refusé.
  Ajoutée. (3) **Le compte des questions de FAQ** cité par `README.md` et `GETTING_STARTED.md`
  (687) ne comptait pas ma q7 (688 = 680 à HEAD + 7 du « fil » + 1) : `bump_surfaces.py
  --counts-only`, seule cette valeur a bougé. **Et un défaut de forme :** mes 7 fichiers de test
  neufs portaient 13 `type: ignore` ou `Any`, que la règle des tests interdit : harnais typés
  (`_App` déclare ses doubles, `httpx2.Response`, `Callable`, `Session`, `CueDialect`,
  `LiveSessionRecord`), MyPy strict vert, et les 7 inscrits dans `TYPED_TESTS` pour n'en plus
  sortir. Preuves : tests rouges puis verts (réglages, porte, montage) ; **mutations 4/4 tuées**
  (l'offre retirée des deux actes, Live retiré de la lecture de la clé, Live oublié du montage,
  un drapeau de moins dans le prédicat) ; garde web de la table : mutant tué (la porte de capacité
  retirée de `externalAudioAccessActsOpen` rougit `capability-callers.guard`) ; `external_access`
  + `live` + `feature_switches` + gardes de capacité 1 352 verts ; Black, Ruff, `mypy src` (5 393)
  verts ; instruments de documentation verts sur l'arbre. Restent rouges à cause de l'index git
  seul (attendu jusqu'à l'indexation) : `test_tracked_imports_resolve_guard`, deux tests de
  `doc_audit`, `test_doc_maps_guard`. Deux instabilités préexistantes, étrangères au lot, vertes
  seules : `test_place_route_accounting[timeout]` (rouge sous charge, MyPy tournait en parallèle)
  et `test_pricing_sheet_round_trip` (`openpyxl`, ordre des tests). **Panne internet du
  propriétaire (13 h 56)** : Docker indisponible — intégration, `db:migrate:replay-check` et
  Playwright à rejouer à son retour.
- 2026-12-16 (14 h 25-14 h 45) — **Docker revenu : les preuves qui l'exigent.**
  `db:migrate:replay-check` vert (chaîne rejouée depuis une base vide, équivalence de structure,
  `alembic check`). Intégration `external_access` + `live` (+ orphelins Live, réglages Live) :
  133 réussis, **4 échecs dans `test_audio_entry_door_db.py`, conséquence directe du ruling
  ci-dessus** : la lecture de la clé demande désormais aussi la capacité Live, et le déploiement
  simulé du fichier n'ouvrait que l'accès externe. Mise en place complétée (`live_enabled`), le
  cas « interrupteur fermé, aucune clé lue » paramétré sur les deux capacités ; intégration
  `external_access` 73/73 ; mutant « Live retiré de la lecture » tué sur la vraie base.
  Couverture web (`task test:frontend:coverage`) : 27 911 réussis, 1 échec — la garde web jumelle
  `tracked-imports.guard.test.ts` (mes trois imports et ceux du lot JEV, non indexés) ; un test
  rouge empêche vitest de publier la couverture, donc les seuils restent à juger (relance avec
  `--coverage.reportOnFailure`). Playwright non rejoué : depuis le parcours 4/4 du matin, le code
  web n'a changé que d'un commentaire (`availability.ts`). **Contrôle de fin de tour** :
  `json_valid` lisait `apps/web/tsconfig.json` (JSONC, identique à HEAD) en JSON strict — faux
  positif corrigé dans `.claude/hooks/end_checks.py` (configurations TypeScript lues en JSONC,
  lignes conservées), deux tests rouges puis verts, inventaire `.claude/README.md`.
- 2026-12-16 (14 h 46-16 h 15) — **Portes finales.** Suite unitaire backend complète : 79 408
  réussis, 4 échecs — les quatre gardes de l'index git (`test_tracked_imports_resolve_guard`, deux
  de `doc_audit`, `test_doc_maps_guard`), chacune de leurs 28 cibles vérifiée présente sur le
  disque et absente de l'index ; les deux instabilités du matin ne sont pas revenues.
  `lint:frontend` vert (ESLint, Prettier, cliquets, `tsc` non incrémental) ; Ruff sur tout
  `src` et `tests` vert. Couverture web relancée avec `--coverage.reportOnFailure=true` : 27 911
  réussis, seule la garde web de l'index rouge, **aucun seuil manqué** (88,88 % des instructions,
  83,35 % des branches, 86,8 % des fonctions, 90,41 % des lignes). Lecture par fichier : la
  mécanique commune `useDeviceKeyActs.ts` (extraite en L7) n'avait jamais exercé quatre
  comportements que sa doc promet — l'acte ignoré pendant qu'un autre est en route, la relecture
  en échec qui ne fait pas échouer l'acte, la fermeture du secret, une réponse sans secret :
  `hooks/__tests__/useDeviceKeyActs.test.ts` (5 tests), **mutations 4/4 tuées**, `tsc` propre.
  Fichiers neufs à indexer : 27 (`to_index.txt`).
