# CI/CD Pipeline

> Continuous Integration et automatisation qualite pour le projet LIA.

**Fichiers sources** :

- `.github/workflows/ci.yml` — Pipeline CI principale
- `Taskfile.yml` — **l'implementation reelle de tous les gates** (voir ci-dessous)
- `.github/workflows/security.yml` — Scans de securite (CodeQL, Trivy, SBOM)
- [`.github/actions/setup-pnpm/action.yml`](../../.github/actions/setup-pnpm/action.yml) — Provisionnement Node/Corepack commun, pin racine et cache pnpm
- `.github/workflows/release.yml` — artefacts candidats, promotion des digests qualifiés et GitHub Release
- `.github/workflows/a11y-matrix.yml` — Matrice navigateurs hebdomadaire (AC-002) : rejoue la suite E2E/axe sur Chromium, Firefox et WebKit par la tache de la suite (`task test:e2e:browsers`), rapports archives 30 jours
- `.github/hooks/pre-commit` — Hook Git pre-commit local
- `.github/hooks/pre-push` — Hook Git pre-push : le scan de secrets de la CI (gitleaks) sur ce que le push envoie
- `scripts/audit/check_ci_parity.py` — Garde : les workflows (`ci.yml`, `security.yml`, `a11y-matrix.yml`) orchestrent, ils n'implementent pas
- `.github/dependabot.yml` — Mises a jour automatiques des dependances (alertes seules pour pip, delais de carence partout — ADR-331)
- `.github/workflows/dependency-watch.yml` — Veille hebdomadaire des dependances (ADR-331) : tient UNE issue `dependency-watch` a jour

---

## Principe : le workflow orchestre, le Taskfile implemente (ADR-151)

Chaque etape `run:` de `ci.yml` est un appel `task <nom>`. La logique vit dans
`Taskfile.yml`, jamais dans le YAML du workflow. **La CI execute donc
litteralement la commande que le developpeur lance.**

Ce n'est pas une convention de style : c'est ce qui rend un gate exécutable
avant le push. Un gate ecrit inline dans le workflow est un gate que personne ne
peut jouer en local, et qui se decouvre par un build rouge apres un local vert —
ce qui est arrive au gate de couverture par markers, au ratchet de complexite
frontend, aux seuils de couverture par fichier et a tout le bloc code-hygiene.

Les exceptions CI-only sont motivées dans le dictionnaire `CI_ONLY` de
`scripts/audit/check_ci_parity.py`, qui reste leur autorité. Les parcours suivants
illustrent les différences de provisionnement entre un runner et le poste local :

| Etape CI-only                                           | Raison                                                                      | Equivalent local                                            |
| ------------------------------------------------------- | --------------------------------------------------------------------------- | ----------------------------------------------------------- |
| Overcommit Redis sur le runner | le noyau appartient au runner CI jetable | les taches locales conservent la configuration du noyau développeur |
| Replay des migrations (bash, dans le conteneur)         | le wrapper bash ne tourne pas sur l'hote Windows                            | `task db:migrate:replay-check` (portage Python, F048)       |
| Gate 3.10 de l'installateur (`tests_py310.py`, ADR-215) | doit tourner sous l'interpreteur 3.10 nu de setup-python, hors venv du repo | n'importe quel python >= 3.10 execute le meme fichier       |

Le reste des `run:` est du provisionnement de runner (checkout, venv, `pnpm
install`). `task lint:ci-parity` echoue sur toute etape qui n'est ni un appel de
tache, ni un provisionnement declare, ni une exception motivee.

Le composite commun prépare Node 24 puis active, avec Corepack fourni par Node,
la version de pnpm déclarée dans le `packageManager` racine. Les shims et le cache
Corepack restent dans le répertoire temporaire du runner ; les contrôles de
signature et d’intégrité restent actifs. La version effective est contrôlée
avant et apres la restauration du store pnpm. La clé du cache inclut le lockfile
et la définition du composite, pour suivre aussi les changements de bootstrap.
Les installations frozen et les gates restent exécutés par leurs tâches habituelles.

---

## Architecture

```
Poste de developpement                   GitHub Actions
========================                 ========================

git commit                               push to main / PR
    |                                        |
    v                                        v
hook pre-commit (~5 min)                 ci.yml — chaque etape appelle une `task`
    |                                        |
    +-- .bak, secrets, infra reelle          +-- Lint Backend .......... task lint:backend lint:mypy-debt
    +-- Ruff / Black / MyPy                  +-- Lint Frontend ......... task lint:frontend
    +-- tests unitaires rapides              +-- Test Backend .......... task test:backend:unit:coverage
    +-- patterns critiques                   |                          task test:backend:agents
                                             |                          task test:markers
    +-- parite des cles i18n                 +-- Test Backend Integr. .. task test:backend:integration
    +-- conflits de migration                +-- Backend Coverage ...... task test:backend:coverage / diff-coverage
    +-- completude .env.example              +-- Migration Replay ...... (CI-only, cf. tableau)
    +-- ESLint / TypeScript                  +-- Test Frontend ......... task test:frontend:coverage
                                             +-- E2E + a11y (Playwright) task test:e2e
    task ci:fast (sans service)              +-- Code Hygiene .......... task lint:hygiene / lint:i18n
    task ci       (+ PG, Redis, Docker,      |                          task test:deploy / lint:docs
                   navigateur)               |                          task lint:cycles / lint:cc
                                             |                          task lint:lockfiles / lint:ci-parity
                                             +-- Observability Config .. task lint:observability + promtool
                                             +-- Docker Build .......... images API + Web (smoke)
                                             +-- Installateur 3.10 (ADR-215) (CI-only)
                                             +-- Secret Scan ........... Gitleaks
```

**`task ci:fast`** est le gate d'avant-push : tout ce que la CI verifie sans
service externe. Sa durée dépend de la machine et de la taille des suites.
Le hook pré-commit est volontairement plus étroit : il saute les ratchets,
le gate de markers, les tests de déploiement et les seuils de couverture
frontend.

---

## Pre-commit Hook

**Fichier** : `.github/hooks/pre-commit`

Installe via `task setup:hooks` (configure `git config core.hooksPath .github/hooks/`).

Le hook ne s'execute que sur les fichiers stages et s'adapte au type de fichier modifie :

| #   | Check                                                                     | Declencheur                | Bloquant |
| --- | ------------------------------------------------------------------------- | -------------------------- | -------- |
| 0   | `.bak` files                                                              | Toujours                   | Oui      |
| 1   | Secrets (grep)                                                            | Toujours                   | Oui      |
| 1.5 | Infos d'infrastructure/personnelles reelles (denylist locale git-ignoree) | Toujours                   | Oui      |
| 2.1 | Ruff (`src/ tests/`)                                                      | `.py` stages               | Oui      |
| 2.2 | Black (`src/ tests/`)                                                     | `.py` stages               | Oui      |
| 2.3 | MyPy (`src/`)                                                             | `.py` stages               | Oui      |
| 2.4 | Fast unit tests                                                           | `.py` stages               | Oui      |
| 2.5 | Critical patterns (sync Store, Redis setex)                               | `.py` stages               | Oui      |
| 3   | i18n keys sync (EN vs fr/de/es/it/zh)                                     | `locales/` stages          | Oui      |
| 4   | Alembic migration conflicts (date prefix)                                 | `alembic/versions/` stages | Oui      |
| 5   | `.env.example` completeness                                               | `.py` stages               | Oui      |
| 6.1 | ESLint                                                                    | `.ts/.tsx` stages          | Oui      |
| 6.2 | TypeScript check                                                          | `.ts/.tsx` stages          | Oui      |
| 7   | Miroirs `AGENTS.md`, jugés sur l'index du commit (`agents_mirror.py --staged`) | un `CLAUDE.md`, un `AGENTS.md` ou une règle de zone stagés | Oui      |

### Pre-push Hook

**Fichier** : `.github/hooks/pre-push` (installe par `task setup:hooks`, comme le pre-commit).

Le Secret Scan de la CI tourne APRES le push, quand un secret arrive sur le depot distant et ne peut
plus etre repris : le 2026-10-02, deux valeurs factices lues comme des cles y sont arrivees ainsi.
Le hook lance `task security:secrets` — le meme gitleaks que la CI, sa configuration
(`.gitleaks.toml`, `.gitleaksignore`) — sur les commits que le push envoie, reference par
reference : `distant..local` pour une reference existante, tout ce qu'aucun distant n'a pour une
nouvelle, rien pour une suppression. Un constat, l'absence de Docker ou de Task refusent le push
(`test_pre_push_hook.py`). Le parcours suit TOUS les parents entrants (`--diff-merges=first-parent`,
plus `--first-parent`) : les commits d'une branche fusionnée et le contenu ecrit en resolvant un
conflit sont scannes eux aussi — mesure au merge des cartes HTML du 2026-10-04, ou l'ancien
parcours ne voyait que le commit de fusion (`test_secret_scan_merge_lineage.py`).

### Cross-platform

Le hook detecte Windows (Git Bash) et adapte les chemins des binaires :

- Windows : `.venv/Scripts/python.exe`, `python -m ruff`, etc.
- Linux/Mac : `.venv/bin/ruff`, etc.

### Bypass (urgences uniquement)

```bash
git commit --no-verify
```

---

## CI Workflow (`ci.yml`)

**Declencheurs** : `push` sur `main`, `pull_request` vers `main`

### Jobs et dependances

```
lint-backend ──> test-backend
             ├─> test-backend-integration
             └─> migration-replay
lint-frontend ─> test-frontend
e2e-frontend   (independant)
code-hygiene   (independant)
observability  (independant)
docker-build   (independant)
secret-scan    (independant)
```

Les jobs de test attendent que leur lint respectif passe avant de s'executer. Les autres sont independants et tournent en parallele. `e2e-frontend` ne depend pas de `lint-frontend` : il tourne dans l'image Playwright officielle (glibc) et construit l'application lui-meme, donc rien ne serait gagne a le serialiser.

**`migration-replay`** (F007) rejoue toute la chaine Alembic (`alembic upgrade head`) sur une base PostgreSQL **vide** (service `pgvector`, extensions `vector`/`uuid-ossp`/`pg_trgm` creees), verifie qu'elle atteint le head unique, puis fait un cycle downgrade/upgrade de la derniere revision. Le job unitaire construit son schema via `create_all()` et ne rejoue jamais les migrations : seule une execution from-scratch attrape une migration non rejouable (disaster recovery, nouvelle region). En local : `task db:migrate:replay-check` (base jetable dans le PostgreSQL dev). Le script partage : `scripts/db/check_migrations_replay.sh`.

### Concurrence

```yaml
concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true
```

Un nouveau push annule le run CI en cours sur la meme branche.
Le lancement manuel accepte aussi une branche de release :
`gh workflow run ci.yml --ref codex/release-v2-6-1`. Il execute les memes taches
que le push, sans changer leurs seuils. Avant de taguer, verifier le `headSha`
et la conclusion de ce run : une CI verte sur un autre commit ne qualifie pas
la release. Cette voie conserve son perimetre quand `main` avance en parallele.

### Permissions

```yaml
permissions:
  contents: read
```

Principe du moindre privilege : le `GITHUB_TOKEN` n'a acces qu'en lecture
par defaut. Les rapports de couverture sont des artifacts GitHub Actions ;
leur archivage ne demande ni identité OIDC ni secret de service externe.

### Jobs detail

Chaque ligne « Commande » est **litteralement** ce que contient le workflow.
Pour savoir ce que fait un gate, lire la tache dans `Taskfile.yml`.

#### Lint Backend

| Step         | Commande                           |
| ------------ | ---------------------------------- |
| Lint backend | `task lint:backend lint:mypy-debt` |

`lint:backend` = Ruff + Black + MyPy sur `src/` et `tests/`. `lint:mypy-debt`
est le ratchet F020 : il fige la surface `disable_error_code` en paires
(module, code) et echoue sur toute **nouvelle** exemption — simple lecture de
`pyproject.toml`, sans relancer MyPy.

MyPy lit son cache au format JSON (`fixed_format_cache = false` dans
`apps/api/pyproject.toml`). Jusqu'à MyPy 2.2.0, le cache binaire qu'il écrit par
défaut depuis la 1.20 perd `TypeForm` d'une signature relue, qui revient
`type[T]` ; pydantic 2.14 type ainsi l'argument de `TypeAdapter`. Sur un cache
chaud, `mypy src` rendait alors une erreur `arg-type` par
`TypeAdapter(<alias d'union>)` — 13 mesurées le 2026-11-24, à chaque passage
jusqu'à la suppression du cache — pendant qu'un passage à froid, celui de la CI,
restait vert. `test_mypy_cache_format_guard.py` exige ce réglage tant que le MyPy
verrouillé est inférieur à 2.2.0 et le refuse ensuite.

#### Lint Frontend

| Step          | Commande             |
| ------------- | -------------------- |
| Lint frontend | `task lint:frontend` |

ESLint, puis les ratchets shrink-only, puis `tsc --noEmit --incremental
false`. Les ratchets figent la dette existante pour qu'elle ne grossisse pas :
violations `jsx-a11y` (F012/F013/F021), `react-hooks`/immutabilite (F021),
les fonctions a CC >= 15 avec empreinte par fichier (F011) — une nouvelle
fonction complexe echoue meme sous le plafond global d'ESLint — et les doubles
assertions `as unknown as` par fichier, tests, E2E et production compris
(AC-037 ; `--update` abaisse, n'ajoute jamais). Le typecheck est
**non incremental** volontairement : `tsconfig.json` pose `"incremental": true`
et `*.tsbuildinfo` est git-ignore, donc un run local sur cache pourrait passer
la ou le runner, a froid, echoue. C'est la seule verification de types qui lit
les tests : `next build` (jobs E2E et Docker Build) verifie
`apps/web/tsconfig.build.json`, le code livre. Depuis Next 16.5, le build lance
le `tsc` du projet sur la configuration qu'on lui nomme, en entier : tests
compris, il depassait le tas par defaut du runner (environ 4 Go) le 2026-12-19.

#### Test Backend

Services containers : PostgreSQL (pgvector) + Redis, sur les images exactes de la production (une reference par image, tenue par `test_self_host_compose_contract.py`).

| Step                                  | Commande                          |
| ------------------------------------- | --------------------------------- |
| Tests unitaires + données de couverture | `task test:backend:unit:coverage` |
| Suite agents                          | `task test:backend:agents`        |
| Gate de couverture par markers (F006) | `task test:markers`               |

Ce job mesure sans plancher : le plancher porte sur les deux suites ensemble,
dans le job Backend Coverage (AC-030b). Le seuil de couverture est **88 %**, et il
a **une seule source de verite** : `apps/api/pyproject.toml` (`--cov-fail-under`),
dont le `Taskfile.yml` reprend la valeur dans la tâche qui l'applique
(`test:backend:coverage`, `coverage report --fail-under`). Deux gardes la
tiennent, chacune sur son versant :

- `test_task_ci_pytest_parity_guard.py::test_coverage_threshold_has_a_single_source_of_truth`
  compare les fichiers de **configuration** entre eux ;
- `scripts/audit/doc_facts.py` (`task lint:docs`) compare ce que la
  **documentation** annonce a cette source.

La seconde a ete ecrite le 2026-08-27 apres avoir mesure six documents citant
six valeurs fausses differentes — dont ce paragraphe, qui annoncait 60 % tout en
certifiant l'unicite de la source.

Quand un plancher bouge : la doctrine est écrite une seule fois, dans
[GUIDE_TESTING](../guides/GUIDE_TESTING.md#doctrine-des-planchers-de-couverture-cliquet).
Les seuils bloquants restent ceux des tâches et de leur configuration de couverture.

**Limites de temps.** Chaque job de chaque workflow porte un `timeout-minutes`
(AC-033a, garde `test_ci_job_timeouts_guard.py`). La valeur vaut environ deux fois
le plus long run réussi récent (mesure du 2026-10-23), sans jamais descendre sous
dix minutes : c'est un détecteur de blocage, pas un objectif de performance. Dans
le job, `faulthandler_timeout` borne chaque test : au-delà, la pile de chaque thread
est écrite et le test échoue au lieu de geler la suite.

Relevé du 19 décembre 2026 sur les six derniers CI réussis de `main` : jusqu’à
[115,1 minutes pour les unités backend et 32,5 minutes pour le frontend](https://github.com/jgouviergmail/LIA-Assistant/actions/runs/47594976023),
[128,2 minutes pour l’intégration](https://github.com/jgouviergmail/LIA-Assistant/actions/runs/49269746785).
Les budgets des deux suites backend dans [le workflow CI](../../.github/workflows/ci.yml)
sont redimensionnés à environ deux fois ces durées, selon AC-033a ; celui du frontend
tient déjà le double de la sienne.

Les jobs archivent les rapports avec `actions/upload-artifact`, épinglée au
commit déclaré dans le workflow : `backend-coverage` contient le
`apps/api/coverage.xml` des deux suites ; `frontend-coverage` contient
`coverage/coverage-final.json` produit sous `apps/web`.
Les artifacts sont téléchargeables depuis le run pendant sept jours, y compris
après un échec des tests (`if: always()`). Une absence de rapport fait échouer
l’archivage (`if-no-files-found: error`) ; une erreur de test reste bloquante.
Aucun compte ni jeton de service externe n’est nécessaire. Les fichiers de données
des deux suites (`backend-coverage-unit`, `backend-coverage-integration`) ne
servent qu'au job Backend Coverage du même run : un jour de conservation.

`task test:markers` (F006) ferme un angle mort du garde-fou par chemins : un
fichier de test peut vivre sous une racine executee en CI et rester
**entierement deselectionne** par l'expression de markers du job. Le gate
collecte chaque nodeid avec ses markers et echoue si un test ne tourne dans
**aucun** job sans figurer dans l'allowlist justifiee et shrink-only
(`apps/api/tests/marker_coverage_allowlist.json`).

La suite agents a ete cablee en 2026-07 apres l'audit : elle avait pourri en
silence (83 echecs) faute de gate. Il n'y a **plus de liste `--ignore`** — les
tests exigeant une vraie base portent le marker `integration`.

#### Test Backend Integration

| Step                | Commande                        |
| ------------------- | ------------------------------- |
| Tests d'integration | `task test:backend:integration` |

Mêmes services PostgreSQL + Redis, mais la base est consommée directement. La
tâche exige un Redis jetable explicite, puis enchaîne le préflight AC-001 et
**deux collections** :
`tests/integration/`, et les tests marques `integration` qui vivent
physiquement sous `tests/unit` ou `tests/agents` (F006) — ce job equipe de
services est leur seul foyer.

Le job pose `TEST_DATABASE_URL=postgresql+asyncpg://test:test@localhost:5432/test_db` —
seule variable DB qui survit au `load_dotenv(.env.test, override=True)` du
conftest ; elle route les fixtures vers le service PostgreSQL au lieu de
Testcontainers (`tests/conftest.py::_detect_environment`). Les credentials du
service reproduisent volontairement `.env.test` pour que les tests lisant
`settings.database_url` en direct (checkpointer LangGraph) atteignent la
meme base. La suite mesure sa couverture dans son propre fichier de données
(`.coverage-integration`, la seconde collection s'y ajoute), que le job Backend
Coverage combine avec celui des tests unitaires (AC-030b).

Le job fournit aussi `TEST_REDIS_URL=redis://localhost:6379/15` : cette URL
vise la DB 15 du service Redis jetable du runner. Elle ne possède aucun défaut
dans `.env.test` et n'est pas un réglage de l'application. La ligne vide
`TEST_REDIS_URL=` de `.env.example` sert uniquement de documentation : elle ne
provisionne rien et ne fournit aucun cache de secours aux fixtures World.
Au bootstrap des tests, seuls les endpoints non vides `TEST_DATABASE_URL` et
`TEST_REDIS_URL` déjà présents dans le processus sont sauvegardés avant la purge
des clés du `.env` racine, puis restaurés après le chargement de `.env.test`,
sans modification de leur valeur. Les exports explicites sont ainsi préservés,
tandis que les autres réglages développeur restent nettoyés. Le préflight
[`integration_preflight.py`](../../apps/api/scripts/integration_preflight.py)
réutilise le validateur
[`tests.redis_test_url`](../../apps/api/tests/redis_test_url.py) : schéma
`redis`/`rediss`, hôte et `/15` explicites, aucun fragment ni surcharge de base
par paramètre `db`. Il refuse l'absence, une URL invalide ou un port TCP
injoignable **avant pytest et avant la stratégie PostgreSQL**, avec un diagnostic
`REDIS-PREFLIGHT: FAILED` sans URL complète ni identifiants. Son succès
`REDIS-PREFLIGHT: explicit-db`, puis le `DB-PREFLIGHT`, ne remplacent pas la
validation Redis `AUTH`/`PING`/TLS par le healthcheck et les fixtures : le
préflight ne teste qu'une connexion TCP bornée.

Les jobs `test-backend` et `test-backend-integration` configurent le noyau de
leur runner Ubuntu éphémère avant les suites avec
`sudo sysctl -w vm.overcommit_memory=1` (provisionnement `CI_ONLY`).
Ce réglage concerne l'hôte du conteneur Redis ; il n'ajoute aucune variable à
`Settings`, aux templates applicatifs ou au déploiement. Les services démarrant
avant les étapes du job, leur journal peut garder un avertissement antérieur à
ce réglage.

**`LIA_REQUIRE_DB=1`** (pose par la tache et par le job, F019) : ce job
_promet_ une base, donc une base injoignable doit faire **echouer** le job, pas
skipper silencieusement des groupes entiers de tests. Un vert obtenu par skips
massifs est le pire des resultats.

En local, démarrer d'abord un Redis dédié et jetable puis définir
`TEST_REDIS_URL` vers sa DB 15. Une base PostgreSQL externe est également
JETABLE (les fixtures suppriment toutes les tables) ; sans `TEST_DATABASE_URL`,
la stratégie PostgreSQL peut utiliser Testcontainers, mais Redis reste
explicite. Le [guide de tests](../guides/GUIDE_TESTING.md#préparer-un-redis-jetable-pour-lintégration)
donne les commandes POSIX et PowerShell, depuis la racine du dépôt.

#### Backend Coverage

| Step                                  | Commande                          |
| ------------------------------------- | --------------------------------- |
| Plancher sur les deux suites          | `task test:backend:coverage`      |
| Couverture du diff (AC-030a)          | `task test:backend:diff-coverage` |

Le plancher porte sur ce que les tests unitaires **et** les tests d'intégration
exécutent ensemble (AC-030b, décision du propriétaire du 2026-10-23). Mesuré le
2026-10-23 : les tests unitaires seuls couvraient 78,98 % de `src`, et les
domaines adossés à PostgreSQL restaient loin sous le plancher (sms 53,6 %,
discussions proactives 70,7 %), alors que leurs tests d'intégration, sur un vrai
PostgreSQL, les couvraient à 92,1 % et 82,4 %. Les y monter en unitaire aurait
exigé de simuler PostgreSQL, ce que les règles de test interdisent.

- Le job attend les deux suites (`needs`), télécharge leurs fichiers de données
  (`backend-coverage-unit`, `backend-coverage-integration`) et les combine
  **strictement** : un fichier absent est une erreur, jamais un total partiel.
- Les fichiers des suites restent hors du motif implicite `<fichier>.*` de
  coverage : chaque commande de rapport de coverage 7 combine de tels fichiers
  sans le dire et sans contrôle, puis les efface (garde
  `test_coverage_union_guard.py`).
- Le `coverage.xml` est écrit avant le plancher, pour rester lisible quand il
  n'est pas atteint. Il a la racine des rapports de pytest-cov parce que
  `[tool.coverage.run] source` nomme l'arbre mesuré : sans elle, la CLI de
  coverage écrit des chemins absolus sous une racine vide, que la porte du diff
  refuse.

**Couverture du diff (AC-030a).** Le plancher est global : du code nouveau peut
passer dessous sans que le total le montre (mesuré le 2026-10-22 : −1,7 point en
19 jours, des domaines neufs à 53,6 % et 70,2 %). L'étape suivante mesure les
lignes que la modification ajoute ou change sous `apps/api/src`, et que l'une ou
l'autre suite compte comme exécutables, contre ce même plancher
(`scripts/audit/diff_coverage.py`).
- **Base** : la base de la pull request, ou le commit d'où part le push, passés
  dans `DIFF_COVERAGE_BASE`. Le checkout superficiel ne la contient pas : le
  script la récupère seule (`--depth=1`).
- **Lancement manuel** : la variable est vide ; la porte le dit et passe.
- **En local** (`task ci`, après les deux suites ; `task ci:fast`, sans
  services, ne tient ni le plancher ni cette porte) : la base est le point où la
  branche a quitté `origin/main`, modifications non commitées et nouveaux
  modules compris.
- **Rapport périmé** : un `coverage.xml` plus ancien que la modification est
  refusé, parce que ses numéros de ligne ne décrivent plus le code. Le rapport de
  l'union est daté de sa combinaison, non de la mesure : en local, après une
  modification, relancer les deux suites (`task ci` le fait) avant de s'y fier.

#### E2E + a11y smoke (Playwright)

| Passe | Commande | Artifact HTML |
| --- | --- | --- |
| Suite E2E + axe | `task test:e2e` | `playwright-report-base` |
| Showroom, télémétrie OFF | `task test:e2e:showroom` | `playwright-report-showroom-off` |
| Showroom, télémétrie ON | `task test:e2e:showroom:telemetry` | `playwright-report-showroom-on` |

Les trois tâches partagent `apps/web/e2e/playwright-report`. Le workflow archive
chaque rapport immédiatement après sa tâche, avant la passe suivante, sous un
nom distinct. L'archivage suit une tâche effectivement exécutée, y compris son
échec ou son annulation ; une tâche ignorée ou non exécutée ne produit aucun
artifact. Un rapport absent pour une tâche exécutée est une erreur. La rétention
reste de sept jours.

F031. Tourne dans l'image Playwright officielle (glibc) : le conteneur de dev
Alpine ne peut pas executer les navigateurs embarques de Playwright, d'ou une
suite en **package isole** (`apps/web/e2e`, hors du workspace pnpm, dependances
figees par `package-lock.json` et installees avec `npm ci`).

Chaque spec intercepte `/api/v1/**` et sert des payloads fixes : aucun backend,
aucun LLM, aucun fournisseur payant n'est contacte. Playwright construit et sert
l'application lui-meme. Smoke Chromium sur PR pour la vitesse ; la **meme**
suite rejoue chaque semaine sur Firefox/WebKit via `a11y-matrix.yml` (AC-002, `task test:e2e:browsers`),
et la campagne manuelle NVDA/VoiceOver est dans `docs/a11y/AT_CAMPAIGN.md`.

Chaque contexte navigateur utilise aussi une garde de transport locale : les
assets passent normalement, une API HTTP hors interception reçoit `501`, les
tunnels CONNECT sont refusés, puis la fin du test bloque les nouveaux flux avant
la destruction du contexte. Cette frontière couvre les notifications de sortie
qui survivent aux routes de page et au mode hors ligne de Chromium. Le document
reste disponible pour les captures et traces d'échec ; les callbacks différés
finissent dans leur test et les attentes externes sont annulables.

La police Material Symbols est [auto-hébergée par l’application](../../apps/web/public/fonts/material-symbols/README.md),
épinglée avec sa provenance et sa licence. Les tests la chargent depuis le vrai
serveur sans interception des fichiers, afin de détecter un asset absent de
l’image déployée. Les scans mesurent les vrais glyphes sans appeler le CDN.
Le `postinstall` E2E applique un
[patch axe contrôlé](../../apps/web/e2e/scripts/patch-axe-transfer.cjs) aux exports
CJS et ESM : blocs d’au plus 1 048 576 unités de code UTF-16, longueur et empreinte vérifiées avant
assemblage, fermeture de la page même en cas d’échec. Une version ou source
inconnue est refusée avant toute écriture. Toutes les règles et données axe sont
conservées ; `task test:e2e` vérifie aussi les contrats de ce patch.

Les tests d'animation suspendent l'horloge avant navigation. Le geste de
lecture intervient apres le montage de l'historique, dans la fenetre de
stabilisation controlee ; l'alignement final est mesure apres ses deux peintures.
Les captures de cartes interviennent apres les controles fonctionnels et axe :
leur viewport ne grandit que si la carte le requiert, puis revient a sa taille
auditee. Ces synchronisations conservent les seuils geometriques et les regles
d'accessibilite sur les trois moteurs.

L'environnement (serveur gere, IPv4, URLs d'API relatives) vit **dans la
tache** : ce ne sont pas des reglages CI mais la facon dont la suite fonctionne,
et les garder dans le workflow faisait diverger le run local du job.

#### Test Frontend

| Step                | Commande                      |
| ------------------- | ----------------------------- |
| Contrats des générateurs natifs | `task mobile:test` |
| Vitest + couverture | `task test:frontend:coverage` |

La tache appelle le script dedie `pnpm test:coverage`, jamais
`pnpm test -- --coverage` : pnpm transmet le `--` litteral a vitest, qui ignore
silencieusement le flag — aucun rapport n'est produit (piege corrige en
v1.21.26, ADR-116). Elle applique les **seuils de couverture ratchet** de
`apps/web/vitest.config.mts` (reducers/sse-handlers/stores verrouilles a 100 %,
hooks aux valeurs mesurees, plancher global) et archive
`coverage/coverage-final.json` dans l’artifact
GitHub Actions `frontend-coverage`.

Le pool de workers est borné dans `apps/web/vitest.config.mts` pour limiter
la contention CPU et mémoire pendant les imports instrumentés sur les hôtes
à nombreux cœurs. Ce budget conserve le comportement des petits runners ;
il ne modifie ni les assertions, ni les délais, ni les seuils de couverture.

La tache **vide `NEXT_PUBLIC_API_URL`**. Ce Taskfile declare `dotenv: - .env`
globalement, donc chaque tache herite de l'environnement du developpeur, que le
runner n'a pas. L'ecart n'est pas cosmetique : mesure le 2026-07-25,
`voice-input-service.ts` tombe a 80 % de couverture de branches contre un
plancher de 83 % **uniquement** parce que cette variable est posee — le code lit
`process.env.NEXT_PUBLIC_API_URL || ''` et la branche vide cesse d'etre
exercee.

Le test de symetrie SSE (`sse-symmetry.test.ts`) reparse le Literal backend
depuis `apps/api/` — un nouveau type d'evenement SSE backend fait echouer ce job
tant que le frontend n'a pas pris de decision explicite (handler ou non-gestion
documentee).

#### Code Hygiene

| Step                                    | Commande                             |
| --------------------------------------- | ------------------------------------ |
| Hygiene de code                         | `task lint:hygiene -- --github`      |
| Parite des cles i18n (F027)             | `task lint:i18n`                     |
| Tests des chemins de deploiement (F008) | `task test:deploy`                   |
| Derive doc, cycles, complexite          | `task lint:docs lint:cycles lint:cc` |
| Lockfiles Python (ADR-112)              | `task lint:lockfiles`                |
| Parite CI/local (ADR-151)               | `task lint:ci-parity`                |

Les six controles de `task lint:hygiene` vivent dans
`scripts/audit/check_code_hygiene.py` — en Python et non en bash parce que la
machine de dev est sous Windows et le runner sous Linux : un controle bash-only
est un controle qu'un seul des deux peut jouer. `--github` (drapeau explicite,
et non lecture de `GITHUB_ACTIONS`) bascule la sortie en annotations
`::error::`/`::warning::`.

| Check                    | Severite | Description                                                                                                                                                          |
| ------------------------ | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `.bak` files             | Error    | Detecte les fichiers backup oublies                                                                                                                                  |
| Sync Store calls         | Error    | `runtime.store.put()` au lieu de `store.aput()` = deadlock                                                                                                           |
| Alembic heads            | Error    | Detecte les heads multiples (parsing statique des revisions)                                                                                                         |
| Redis setex              | Warning  | `setex()` sans `json.dumps()` = crash serialisation                                                                                                                  |
| Raw HTTPException raises | Warning  | `raise HTTPException` hors de la taxonomie centralisee `src/core/exceptions.py` (regle #18, ADR-124) — 0 site tolere ; bascule en Error prevue a la release suivante |
| `.env.example`           | Warning  | Variables dans `src/core/config/` absentes de `.env.example`                                                                                                         |

Les severites sont **inchangees par le portage** depuis le bash inline : les
trois controles consultatifs le restent. En promouvoir un est une decision
deliberee (un booleen dans le script), pas un effet de bord.

#### Observability Config

| Step                                         | Commande                            |
| -------------------------------------------- | ----------------------------------- |
| Validation structurelle (F025), producteurs  | `task lint:observability`           |
| promtool check/test rules                    | binaire natif — **CI-only declare** |
| Matrice Alertmanager (A07)                   | `task test:alertmanager`            |

Validation deterministe et sans serveur : JSON/YAML valides, cles de dashboard
requises, uids uniques, requetes de panels non vides, crochets PromQL
equilibres ; et chaque serie qu'un panneau Prometheus ou une regle chargee lit a
un producteur — une metrique du code, une regle d'enregistrement ou un
producteur externe declare dont le job de collecte est configure
(`measure_metric_coverage.py --producers`, AC-006 : quatre panneaux lisaient des
series que rien ne produisait). Les deux etapes promtool utilisent la **meme version v3.0.0** que
`task test:alerts` sur les **memes fichiers** — binaire natif ici, conteneur en
local. Le mecanisme differe, l'artefact verifie non.

> **Le pin promtool doit suivre l'image Prometheus** de `docker-compose.{dev,prod}.yml`.
> Le moteur PromQL a change entre les majeures : mesure du 2026-07-28, memes regles,
> memes donnees, `SUCCESS` sur 2.53.2 et `FAILED` sur 3.0.0. Valider sur un autre
> moteur que celui de la production n'est pas valider — une regle pouvait franchir
> la CI et se comporter autrement sur le Raspberry Pi.

#### Installer Python 3.10 floor (ADR-215)

CI-only declare : import de chaque module du wizard d'installation self-host
sous l'interpreteur 3.10 **nu** (`python -B scripts/install/tests_py310.py`),
hors venv du repo — toute syntaxe ou API 3.11+ echoue ici plutot que sur la
machine d'un operateur.

> Le job `python-compat` (F041, sous-ensemble unitaire sur Python 3.13) a ete
> retire par l'ADR-241 : sous le contrat mono-version (`>=3.14,<3.15`), il ne
> reste aucun second interpreteur a prouver — `test-backend` execute la meme
> selection sur 3.14. La garde
> `tests/unit/test_python_runtime_surfaces_guard.py` verrouille depuis toutes
> les surfaces de version (pyproject, Dockerfiles, flags uv, sandbox skills,
> workflows).

#### Docker Build

Build smoke test (pas de push) avec cache GitHub Actions :

| Image                  | Context      | Dockerfile                 |
| ---------------------- | ------------ | -------------------------- |
| API                    | `./apps/api` | `Dockerfile.prod`          |
| Bac a sable des skills | `./apps/api` | `Dockerfile.sandbox`       |
| Web                    | `.` (root)   | `apps/web/Dockerfile.prod` |

L'image du bac a sable (ADR-327 lot 2) est en plus **chargee** sous le tag
`lia-skill-sandbox:local` (le tag que lisent les fichiers compose) pour que
l'etape suivante puisse la DEMARRER :

| Step                            | Commande                       |
| ------------------------------- | ------------------------------ |
| Sandbox image holds its promise | `task sandbox:libraries:check` |

L'image est demarree comme une execution la demarre (sans reseau, uid 65534,
racine en lecture seule) : chaque bibliotheque promise s'importe, chaque
commande declaree est presente (`skills/sandbox_toolbox.py`), et ni le client
Docker ni le code applicatif n'y sont. Les tests unitaires tiennent la
declaration aux entrees de construction ; seule l'image prouve une execution.

#### Secret Scan

[Gitleaks](https://github.com/gitleaks/gitleaks) sur l'historique complet (`fetch-depth: 0`).
Sa version est ecrite (`GITLEAKS_VERSION`) et tenue egale a celle de `task security:secrets`, son
jumeau local que lance le hook pre-push (`test_one_value_one_owner_guard.py`). Un faux positif se
traite par `# gitleaks:allow` en fin de ligne, ou par empreinte exacte dans `.gitleaksignore`
quand la ligne est deja commitee. Une empreinte historique comporte le commit,
le fichier, la règle et la ligne, avec le motif de la revue : elle ne peut
masquer une nouvelle valeur dans un autre commit. Le lancement manuel scanne
tout l’historique ; le hook scanne les commits effectivement envoyés. Après
une revue historique, `task security:secrets RANGE=--all` vérifie le registre
et une valeur synthétique nouvellement commitée doit encore être refusée.

---

## Security Workflow (`security.yml`)

**Declencheurs** : `push` sur `main`, `pull_request`, schedule hebdomadaire (lundi 9h UTC), `workflow_dispatch` — avec groupe `concurrency` (annulation des runs obsoletes). Le trigger `push` garantit que la baseline d'alertes code-scanning de `main` se rafraichit a chaque merge, pas seulement une fois par semaine.

**Permissions** : `contents: read`, `security-events: write`, `actions: read`. La derniere est requise par `codeql-action`/`upload-sarif` (lecture des metadonnees de workflow run) : sans elle, les runs echouent avec "Resource not accessible by integration" et la baseline d'alertes reste figee (incident corrige en v1.21.24 apres deux mois de baseline gelee).

| Job              | Description                                                                                                                                                                                                                                                                                                                                                                                                                         |
| ---------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| CodeQL           | Analyse statique en quatre langages — Python, JavaScript/TypeScript, les workflows (`actions`) et le Java du shell Android (`java-kotlin`, sans build) —, queries `security-and-quality` + `security-extended`, config `.github/codeql/codeql-config.yml`                                                                                                                                                                              |
| Dependency Audit | `task security:scan:backend` (pip-audit a la version epinglee dans `Taskfile.yml`, lance isole par uv, sur les **trois** lockfiles runtime, dev et sandbox, transitifs inclus — ADR-112) + `pnpm install --frozen-lockfile` + `task security:scan:frontend` (`pnpm audit --audit-level=high`). **Bloquants.** La liste d'exceptions vit dans le Taskfile, plus dans le workflow : le developpeur lance exactement la meme commande. |
| Trivy            | Scan filesystem des vulnérabilités et des secrets, **bloquant sur tout résultat**, sans seuil de sévérité ; résultats SARIF                                                                                                                                                                                                                                                                                                         |
| SBOM             | `task security:sbom:backend` : CycloneDX depuis `requirements.lock.txt` (cyclonedx-bom epingle dans le Taskfile ; versions exactes embarquees, artifact conserve 90 jours)                                                                                                                                                                                                                                                          |

**`pnpm audit` a longtemps tourne avec `continue-on-error: true`** : l'etape signalait les
advisories et le job passait quand meme. C'est ainsi qu'une advisory **critique**
(`websocket-driver`, GHSA-xv26-6w52-cph6) a vecu des mois sur `main` sous un pipeline vert.
Le flag a ete retire — corriger l'advisory ou epingler un override (voir plus bas), jamais
restaurer le flag.

**Trivy ne s'installe pas par `trivy-action`.** Le script de l'action prend l'archive sur
`get.trivy.dev`, hors de GitHub. Ce nom a quitté le DNS le 2026-11-03 : tout run sans le binaire
en cache sortait sur le code 6 de `curl`. Le job SBOM y passait à chaque run, car `cache: "false"`
coupe aussi ce cache, et le job Trivy ne tenait que par une entrée déjà évincée une fois. Ces deux
contrôles sont requis sur `main`. Ils lancent donc `task security:trivy:install`, qui prend
l'archive sur la release GitHub et la tient à `TRIVY_SHA256`, puis l'action avec
`skip-setup-trivy` (`test_trivy_install_guard.py`). `TRIVY_VERSION` et sa somme bougent ensemble
et à la main, car Dependabot ne lit pas le Taskfile, et une montée change le moteur d'un scan
bloquant. L'image de `security:scan:docker` lit la même version : le dépôt n'a qu'un Trivy.

**Le job Trivy bloque sur tout résultat, sans seuil.** Pour un rapport SARIF, `trivy-action`
retire `severity` tant que `limit-severities-for-sarif` ne vaut pas `true`, et `exit-code` répond à
ce qui reste : toutes les sévérités, avec ou sans correctif, et les secrets, que `trivy fs`
cherche aussi par défaut. Le step déclarait `severity: CRITICAL,HIGH` sans que rien ne
l'applique : trois avis MEDIUM suffisaient déjà à faire échouer le job. Retirer cette ligne n'a
rien changé, mesuré le 2026-11-04 : ce que Trivy reçoit et son rapport sont identiques avec et
sans elle. Cette rigueur est le choix du dépôt : `test_trivy_install_guard.py` refuse donc
`severity`, `limit-severities-for-sarif` et `ignore-unfixed` sur ce step. Deux conséquences : le
job peut échouer sur un avis que `pnpm audit --audit-level=high` laisse passer, et le seuil
HIGH/CRITICAL ne vaut que pour `security:scan:docker`, qui scanne les images avec `--severity`
(`test_container_security_gate_contract.py`).

### Perimetre analyse par CodeQL

`paths` couvre ce qui est livré ou tourne pour l'exploitant (ADR-326) : `apps/api/src/**`,
`apps/api/scripts/**`, `apps/web/src/**`, `apps/mobile/**` (scripts du shell et sources Java du
shell Android), `infrastructure/**`, `scripts/deploy`, `scripts/install`, `scripts/release` et
les workflows ; `paths-ignore` en retire les tests, artefacts de build, migrations et
documentation. Le Swift du shell iOS n'est pas analysé : il ne compile que dans le projet Xcode
que `cap add` génère, sur un runner macOS.

Piege a connaitre : **`**/tests/**`ne matche pas`**tests**`**. Les 31 repertoires de tests
frontend etaient donc analyses malgre l'intention affichee, ce qui produisait des alertes sur
du code de test (cookies sans `Secure` dans un test jsdom, stubs de navigateur). Le motif
`**/__tests__/**` est desormais liste explicitement. Cote backend l'exclusion fonctionne par
construction : les tests vivent hors de `apps/api/src`, donc `paths` les ecarte deja.

---

## Release Workflow (`release.yml`)

**Déclencheurs** : un push de tag `v*` construit un **candidat non qualifié** ; la
publication demande ensuite deux identifiants de runs dans un déclenchement
manuel. Le candidat ne crée ni tag d'image SemVer ni GitHub Release.

| Job                          | Description                                                                                                                                                                                                                                    |
| ---------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Require green CI**         | **Gate (F008)** : refuse le candidat si `ci.yml` n'a pas conclu `success` pour le SHA tagué.                                                                                                                                                   |
| **Build candidates**         | Construit API et web pour `linux/amd64` et `linux/arm64`, puis enregistre leurs digests immuables.                                                                                                                                             |
| **Assemble candidate**       | Produit le bundle auto-hébergé, son SHA-256, le manifeste candidat et les SBOM API/web.                                                                                                                                                        |
| **Qualification disposable** | `installer-disposable-smoke.yml`, lancé manuellement sur le run candidat, installe depuis zéro sur les quatre parcours architecture × mode (`local`/`prebuilt`) ; chaque preuve est liée au hash du manifeste.                                 |
| **Promote**                  | Le run manuel de `release.yml` vérifie les deux identifiants, les quatre preuves et leurs hashes, passe le manifeste à `qualification: passed`, attache les tags SemVer aux **mêmes digests**, puis publie la GitHub Release et ses artefacts. |

Une version `v1.2.3` ne génère les tags Docker `1.2.3`, `1.2`, `1` et
`latest` qu'après cette promotion, sans reconstruction. Une réussite du
build seule ne prouve pas l'installabilité.

**Deploiement (F008)** — strategie choisie = **build local sur le Pi avec provenance equivalente** (pas d'images GHCR par digest ; le pipeline Windows→Pi build localement). Elle est rendue tracable + reversible :

- **Contenu du bundle, tel que la CI le construit** (amendement de l'ADR-033, 24/11/2026) : `apps/web` voyage tel que git le tient (fichiers suivis ou nouveaux, jamais ignorés), plus ce que l'exploitant dépose dans `public/` et que git ignore (page de vérification de la Search Console), moins les chemins que `.dockerignore` écarte du contexte de build ; une règle `!` qui réintègre un fichier le fait voyager, lue comme Docker la lit. Chaque `*dockerignore` suivi voyage avec son contexte. La préparation s'arrête si git ne répond pas, si ce que cette exécution a copié ne tient pas `apps/web/package.json`, ou si git liste un dossier comme une seule entrée (un sous-module). Mesure du 24/11 : six déploiements cassés depuis le 01/10 par un fichier absent des listes recopiées dans le script, et aucun filtre dans le bundle, donc des images construites sur des contextes non filtrés (l'image web de production servait 661 Mo de médias de développement). Bundle : 1 126 Mo → 385 Mo. Tests : `deploy-prod.Tests.ps1` (« ships apps/web as git holds it », « carries the filter of each build context »).
- **Provenance injectee** : `prepare-prod.ps1` capture `APP_VERSION` (package.json), `GIT_COMMIT_SHA` (`git rev-parse HEAD`) et `BUILD_DATE` au moment du prepare, les ecrit dans `provenance.env` (embarque au bundle) ; `docker-compose.prod.yml` les passe en **build args** (api) → `Dockerfile.prod` les fige en ENV → exposes a `/api/v1/health` et dans la resource OTel/Langfuse (F030).
- **Manifeste de release** : a la reussite readiness, `release-manifest.json` est ecrit (version, commit, build date, IDs d'images api/web, timestamp), l'ancien rotant en `.previous` — l'artefact effectivement execute est prouvable.
- **Rollback operationnel** (plus seulement textuel) : les services `api`/`web` ont un **tag d'image explicite** (`lia-api:local` / `lia-web:local`) ; avant le build, `capture_rollback_point` sauve l'image courante en `:__rollback` ; si `/ready` echoue apres deploiement, `run_readiness_gate` **restaure automatiquement l'image precedente** (`up --force-recreate --no-build`) et **revalide `/ready`**, puis sort non-zero (deploiement echoue mais service restaure), ou signale une intervention manuelle si le rollback echoue aussi.
- **Logique testee** : `scripts/deploy/lib/deploy_readiness_gate.sh` (source par le `deploy.sh` genere) + tests hermetiques `scripts/deploy/lib/test_deploy_readiness_gate.sh` (succes / readiness rouge → rollback → revalide / rollback impossible). **A valider par un smoke deploiement reel sur le Pi** (le rollback docker ne peut etre exerce que la).

Le délai de grâce de la sonde API couvre le chemin de démarrage mesuré sur le
Pi : migrations dans l'entrypoint, lancement des workers, puis lifespan. Sa
valeur reste déclarée dans `docker-compose.prod.yml`, avec le test qui la tient.
Un échec de `/health` pendant cette grâce ne rend pas prématurément malsain un
démarrage encore en cours ; un démarrage bloqué échoue après cette borne.
`/health` reste une sonde de vie et `/ready` vérifie PostgreSQL/Redis : allonger
la grâce ne remplace ni l'attente de disponibilité ni le verdict de rollback.

Garde statique : `apps/api/tests/unit/test_release_workflow_gate_guard.py` (le gate ne peut pas etre retire silencieusement).

---

## Branch Protection

**Etat reel au 2026-07-25 : `main` n'est protegee par aucune regle.** Verifie
par `gh api repos/{owner}/{repo}/branches/main/protection` (404 « Branch not
protected ») et `gh api repos/{owner}/{repo}/rulesets` (liste vide). Ce
paragraphe decrivait auparavant un jeu de regles — reviews obligatoires, status
checks requis, force-push interdit — qui n'a jamais existe cote GitHub.

Ce qui bloque reellement aujourd'hui :

| Point d'application                               | Ce qu'il garantit                                                                                                                      |
| ------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| Hook pre-commit local                             | Rien pour qui clone sans `task setup:hooks` ou passe `--no-verify`                                                                     |
| `ci.yml` sur push/PR vers `main`                  | Signale un echec, mais **n'empeche pas** le push                                                                                       |
| Gate « Require green CI » de `release.yml` (F008) | **Bloque la release** si `ci.yml` n'a pas conclu `success` pour le SHA taggue — garde statique : `test_release_workflow_gate_guard.py` |

Autrement dit : une CI rouge n'empeche pas un commit d'atterrir sur `main`, mais
elle empeche ce commit d'etre publie en release. Pour un depot a un seul
mainteneur qui pousse directement, c'est un choix tenable ; il devient
insuffisant des la premiere contribution externe. Activer la protection
demanderait d'exiger au minimum chaque job de `ci.yml` comme status check —
**decision du proprietaire du depot**, non prise a ce jour.

### Merge settings

Verifie par `gh api repos/{owner}/{repo}` le 2026-07-25 :

| Option                 | Valeur     |
| ---------------------- | ---------- |
| Squash merge           | Oui        |
| Merge commit           | Oui        |
| Rebase merge           | Oui        |
| Delete branch on merge | Oui (auto) |
| Allow update branch    | Oui        |
| Allow auto merge       | Oui        |

---

## Dependabot

**Fichier** : `.github/dependabot.yml`

| Ecosystem      | Directory                 | Frequence            | Groupes                     |
| -------------- | ------------------------- | -------------------- | --------------------------- |
| pip            | `/apps/api`               | Hebdomadaire (lundi) | minor + patch groupes       |
| npm            | `/` (racine du workspace) | Hebdomadaire (lundi) | minor + patch groupes       |
| Docker         | `/apps/api`, `/apps/web`  | Mensuelle            | —                           |
| GitHub Actions | `/`                       | Hebdomadaire         | Toutes les actions groupees |

Les updates mineures/patch sont groupees en une seule PR pour reduire le bruit.

L'ecosysteme npm cible la **racine** et non `/apps/web` : `pnpm-lock.yaml` vit a la racine
du workspace, donc une PR scopee sur `/apps/web` bumperait `package.json` sans le lockfile
et ne pourrait jamais passer `pnpm install --frozen-lockfile`.

### Limites connues des PR Dependabot

Deux classes de PR Dependabot ne sont **pas rattrapables par un rebase** dans ce depot.
Les reconnaitre evite de rejouer indefiniment `@dependabot rebase`.

**1. Ecosysteme pip — lockfiles non reproductibles.** Dependabot regenere
`requirements*.lock.txt` avec son propre resolveur, alors que le depot les compile avec
`uv pip compile --universal --generate-hashes` (ADR-112). Les lockfiles produits sont
insolubles : la CI echoue des l'installation sur `ResolutionImpossible`, avant le moindre
test. Constate sur 9 PR consecutives (#197-#204, #211). **Depuis le 2026-10-02 (decision D5,
ADR-331), l'ecosysteme pip ne garde que ses alertes** (`open-pull-requests-limit: 0`) : Python
avance par `task deps:refresh` (apres le delai de carence, jamais en arriere) et un correctif
par `task deps:upgrade -- <paquet>` avec son plancher dans le manifeste.

**2. Ecosysteme npm — collision override / version workspace.** Tout paquet a la fois
epingle dans `pnpm.overrides` (racine) **et** declare dans `apps/web/package.json` produit
un blocage : Dependabot ne lit pas les overrides de la racine quand il bumpe un membre du
workspace, les deux valeurs divergent, et chaque job faisant
`pnpm install --frozen-lockfile` echoue sur `ERR_PNPM_LOCKFILE_CONFIG_MISMATCH`.
Constate sur #195 puis #210 (`vite` 8.1.5 cote workspace contre 8.1.3 cote override) — un
rebase resout le conflit git sans corriger la contradiction. **Conduite a tenir** : rejouer
le lot en alignant l'override sur la nouvelle version et en **regenerant** le lockfile
(jamais en le fusionnant). Paquet concerne aujourd'hui : `katex`. `vite` est devenu au lot 4
un plancher, aligne sur la declaration du workspace (a confirmer au premier passage de
Dependabot) ; `postcss` en est sorti au lot 8, son override n'ayant plus de raison.

### Dependency Vulnerability Remediation (pnpm Overrides)

When a transitive dependency has a known CVE but the direct dependency hasn't released a fix, use **pnpm overrides** in the root `package.json` to force a safe version:

```json
{
  "pnpm": {
    "overrides": {
      "brace-expansion": "2.0.2"
    }
  }
}
```

**Rules:**

- Prefer an **exact version**; a caret range (`^x.y.z`) is acceptable — and preferable —
  when the advisory names a minimum patched version rather than a single fixed release.
  An exact pin becomes a liability once upstream patches again: `brace-expansion` was
  frozen at `2.0.2` by this very table while the fix shipped in `2.0.3`, so **our own
  override was pinning a vulnerable version**. Re-read the pins when auditing.
- Scope the key when only one major line is affected: `"minimatch@9": "^9.0.7"` patched the
  vulnerable 9.x without touching the `3.1.5` that ESLint depends on (removed on 2026-10-02,
  once no 9.x copy was left to patch). An unscoped `"minimatch"` key would force ESLint onto
  v9 and break it.
- Never override a package that `apps/web/package.json` also declares without aligning both
  — see _Limites connues des PR Dependabot_ above (`ERR_PNPM_LOCKFILE_CONFIG_MISMATCH`).
- Run `pnpm install --lockfile-only` to regenerate the lockfile, then verify with
  `pnpm why <package>` (use `--prod` from `apps/web/` to tell a runtime dependency from a
  dev-only one — the distinction drives the real severity).
- Weigh the blast radius: an override that removes a package and its platform binaries from
  the graph for a _low_ advisory on an unused tool is not worth it (tried and reverted for
  `esbuild`, which Vite 8/rolldown does not execute).
- Document the CVE in the commit message and CHANGELOG.
- Remove the override once the direct dependency updates its own dependency.

**Current overrides** — `package.json` (`pnpm.overrides`) is the only source of their
versions; this register records why each exists and which commit brought it, so that one
can be removed the day its reason is gone (a table that restated the versions had drifted
from the file: rows missing, pins stale).

| Package                                           | Why                                                                                                                                                                                                                                                                              | Introduced by                             |
| ------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------- |
| `eslint-config-next>typescript-eslint`            | A floor for TypeScript 6: typescript-eslint accepts it from 8.58 on (its `typescript` peer range), while eslint-config-next still declares a range that admits older releases — the lockfile held 8.52.0 until v2.0.0. Remove when eslint-config-next's own range starts at 8.58 | `79a07125`, dependency lot 8 (2026-10-02) |
| `flatted`                                         | Pinned with `picomatch` (four Dependabot alerts). Moved to 3.5.0 for GHSA-362p-2g6x-jgj9, GHSA-2pmx-fqfh-7m9p and GHSA-rpvg-j7px-h4mj (high: unbounded recursion and crashes of `parse()` on crafted input), found by the dependency watch on 2026-12-03; then to 3.6.1 for GHSA-w3xw-5r53-33f3 (medium: unbounded recursion in the Go `Parse()` the package ships beside its JavaScript, never executed by Node), found by the dependency watch on 2026-12-05. Reached through `flat-cache` (lint tooling) | `d6612921`, v6.1.0 (2026-12-03), v6.2.0 (2026-12-05) |
| `rimraf>glob` | GHSA-3g3m-2fjr-6pw4: aborting a walk must stop traversal. The patched major also replaces the affected minimatch optimizer reached through the mobile CLI. Named glob APIs used by rimraf stay compatible; native generator and CLI preparation checks qualify this override. Floor raised for GHSA-qxr8-q827-836c (`ignore` patterns outside the brace-expansion limit), found by the dependency watch. Floor raised to 14.0.9 for GHSA-hp5p-9wvv-f553 and GHSA-c2rc-mfgr-7g6v (low: an absolute `ignore` pattern dropped when the root holds braces or a literal backslash), found by the dependency watch on 2026-12-13. Floor raised to 15.0.5 for GHSA-ph72-6qx5-m2gq (low: an ignore pattern built from an unescaped directory name, under `includeChildMatches: false`, leaked the children and hid the siblings), found by the dependency watch on 2026-12-19. Pinned to 15.0.14 for GHSA-w4g8-mp59-hhc3 (low: `childrenIgnored()` bypassed for literal path prefixes), found by the dependency watch on 2026-12-27; pinned to that exact release because the next one was published a few hours before the watch, inside any cooldown. | release v4.3.0, floor raised in v5.0.0, v7.0.0 (2026-12-13), v7.1.0 (2026-12-19), v7.2.0 (2026-12-27) |
| `minimatch@>=9 <11` | GHSA-g3hv-75wg-m249: replace affected optimizer generations, including the TypeScript ESLint parser's copy, with the patched named-export API. Leave the different CommonJS function API used by legacy ESLint callers intact. Full lint and TypeScript checks qualify the parser path. Floor raised for GHSA-cf2h-pxjq-68xw, GHSA-hqmv-qgp3-jx75 and GHSA-c859-jr93-m5j4 (quadratic compile time, unbounded pattern cache, `escape()` output), found by the dependency watch. Floor raised to 11.0.10 for GHSA-3924-r96c-gp9w (low: a prototype key bypassed the shared matcher cache's weighting), found by the dependency watch on 2026-12-03. Floor raised to 11.0.12 for GHSA-2mvf-44v5-7m6v and GHSA-49wm-jrhm-7jr8 (low: two collisions of the cache key `optionsKey()` builds, which let one matcher's options serve another), found by the dependency watch on 2026-12-13. Floor raised to 11.0.14 for GHSA-x3pc-7mcg-p4r2 (medium: the cache weight ignored the rows `optimizationLevel: 2` expands, about 50 MB kept per 144-byte pattern until the heap ran out), found by the dependency watch on 2026-12-19. Pinned to 11.0.25 for GHSA-69rp-mmxg-f33g and GHSA-p9q2-3w37-w9wr (medium: DFA cache eviction bypassed for fixed patterns, superlinear compile time in `mergeRows`), found by the dependency watch on 2026-12-27; pinned to that exact release because the next one was published a few hours before the watch, inside any cooldown. | release v4.3.0, floor raised in v5.0.0, v6.1.0 (2026-12-03), v7.0.0 (2026-12-13), v7.1.0 (2026-12-19), v7.2.0 (2026-12-27) |
| `minimatch@>=11 <12` | GHSA-3924-r96c-gp9w (low): the same floor for the packages that declare minimatch 11 below the fix (glob 14 and 15, through `rimraf`), found by the dependency watch on 2026-12-03; the floor moved to 11.0.12 on 2026-12-13 and 11.0.14 on 2026-12-19. On 2026-12-27 the selector took the whole 11 line, pinned to 11.0.25 for GHSA-69rp-mmxg-f33g and GHSA-p9q2-3w37-w9wr: glob 15.0.14 declares a range that resolved to 11.0.28, published the same night. | v6.1.0 (2026-12-03), v7.0.0 (2026-12-13), v7.1.0 (2026-12-19), v7.2.0 (2026-12-27) |
| `picomatch`                                       | ReDoS through extglob                                                                                                                                                                                                                                                            | `d6612921`                                |
| `brace-expansion`                                 | Three Dependabot alerts; the patched copy is declared in `patchedDependencies` (ADR-157)                                                                                                                                                                                         | `ad61235b`                                |
| `vite`                                            | One vite for the workspace and vitest. A floor since dependency lot 4, moved with the workspace's own declaration: the exact pin collided with every Dependabot bump of the workspace (#195, #210). Floor raised for GHSA-p4f5-76q4-ffq7 (critical, code execution through a virtual module of the development server); vite runs here under vitest only, never as a server. | `7d1c7cf4`, dependency lot 4 (2026-10-02), floor raised in v5.0.0 |
| `protobufjs`                                      | CVE-2026-54269; floor raised for GHSA-85hq-9rm8-3w8q and GHSA-vr58-973w-rrxh (malformed input decoded across field boundaries, unbounded recursion in `Any.fromObject`), found by the dependency watch on 2026-12-03 | `0868cc98`, v6.1.0 (2026-12-03) |
| `uuid`                                            | One copy for the advisories Dependabot reported                                                                                                                                                                                                                                  | `89e3cc40`                                |
| `dompurify`                                       | GHSA-p98j-92pf-mc4p                                                                                                                                                                                                                                                              | `f27f9ef6`                                |
| `@grpc/grpc-js`                                   | GHSA-m9gg-hp2v-232j                                                                                                                                                                                                                                                              | `ca88a27f`                                |
| `@babel/core`                                     | CVE-2026-49356 (low)                                                                                                                                                                                                                                                             | `0868cc98`                                |
| `@babel/generator`                                | GHSA-3fx7-qvcv-cffr (high): minifying a JSX attribute string could turn an HTML entity into executable syntax. Reached through `@babel/core` and `@babel/traverse` (build and test tooling); the same floor is an `overrides` entry of `tools/lia-motion/package.json`, found by the dependency watch on 2026-11-28 | v6.0.0 (2026-11-28)                       |
| `browserslist`                                    | Advisory on ≤ 4.28.6, through Babel (the react-hooks plugin of eslint-config-next, the styled-jsx of next)                                                                                                                                                                       | `9c662451`                                |
| `electron-to-chromium`                            | Exact: the `browserslist` floor made this data table float on every install                                                                                                                                                                                                      | `ba98aa02`                                |
| `websocket-driver`                                | GHSA-xv26-6w52-cph6 (critical) and GHSA-mp7j-qc5w-4988, through firebase; unreachable at runtime. Floor raised for GHSA-v36f-rjg3-3v46 (critical), GHSA-9g4r-f5gq-qjrr and GHSA-c4gv-fww2-jp3r (a server driver crashed by a draft-76 handshake or a pong frame), found by the dependency watch on 2026-11-23; it brings `websocket-extensions` 0.2.0 with it. Floor raised to 0.8.1 for GHSA-v674-7268-hvqh and GHSA-7487-9gcw-9w8w (high: memory exhaustion by data buffered after close or by zero-length fragments), found by the dependency watch on 2026-11-28. Floor raised to 0.8.3 for GHSA-j7r2-xppq-m353, GHSA-x2cx-5r9c-953q, GHSA-pgmr-8h6h-x8vv and GHSA-mxfr-rg9v-vp3c (high: memory exhaustion and a server crash on crafted frames), found by the dependency watch on 2026-12-03 | `37049474`, v6.0.0 (2026-11-28), v6.1.0 (2026-12-03) |
| `js-yaml` | GHSA-5p4m-2wfm-xmqj, then `maxTotalMergeKeys` not bounding time; floor raised to 4.3.3 for GHSA-2xrw-5p2q-h55j (high: uncontrolled resource consumption), found by the dependency watch on 2026-12-13 in `tools/lia-motion` (pulled by cosmiconfig), where the same floor is an `overrides` entry; the workspace lockfile holds no js-yaml today | `c020ec9f`, `65c6f24b`, v7.0.0 (2026-12-13) |
| `nanoid`                                          | GHSA-2v37-7h3g-55p8                                                                                                                                                                                                                                                              | `c020ec9f`                                |
| `sharp`                                           | GHSA-wq5f-xc86-pv6w (librsvg, high), found by the dependency watch; libheif vulnerabilities before it. Reached through `next`                                                                                                                                                    | `65c6f24b`, dependency lot 4 (2026-10-02) |
| `undici`                                          | Denial of service through unrequested responses (< 7.29.1); through jsdom, tests only. Floor raised to 7.30.4 for thirteen advisories its repository published on 2026-12-04 (seven high: four denials of service in the HTTP/1.1 and HTTP/2 paths and the cache, a TLS validation bypass on cross-origin redirects, a cache poisoning through a protocol-relative redirect, `EnvHttpProxyAgent` dropping the target's TLS options), found by the dependency watch on 2026-12-05 | `1dd556e2`, v6.2.0 (2026-12-05) |
| `@humanfs/node`                                   | A recursive copy followed symbolic links                                                                                                                                                                                                                                         | `2910cee2`                                |
| `katex`                                           | One KaTeX: `rehype-katex` rendered with 0.16 while the layout served the 0.18 stylesheet; exact because 0.18.11 is deprecated upstream                                                                                                                                           | dependency lot 1 (2026-10-02)             |
| `@ungap/structured-clone`                         | 1.3.0 is deprecated upstream (« Potential CWE-502 »); production code through react-markdown and the rehype plugins                                                                                                                                                              | dependency lot 1 (2026-10-02)             |
| `source-map-js`                                   | GHSA-68fv-2mgg-jv7q: indexed source-map offsets can block the event loop. The fixed patch applies to every consumer.                                                                                                                                                             | release v2.6.1                            |
| `@tailwindcss/typography>postcss-selector-parser` | GHSA-rj75-hqrm-r3gf: flat selectors can exhaust CPU; then GHSA-67xj-gfww-g738 (quadratic selector parsing, 7.1.8, found by the dependency watch). The override is limited to typography; its parser API and compiled project styles are qualified before release. | release v2.6.1                            |
| `re2js`                                           | GHSA-gg6h-894w-4m9c (high): quadratic-time lookbehind matching, found by the dependency watch. Reached through `firebase` → `@firebase/firestore`, which LIA never imports (only `firebase/app` and `firebase/messaging`); the patched line is inside Firestore's own `^2.8.3` range Pinned to 2.13.0 for GHSA-9f37-r769-8qmh (high: unbounded code-point loop at compile time) and GHSA-frmr-2xh4-93x3 (medium: a crafted pattern overflowed the stack), found by the dependency watch on 2026-12-27. | release v3.2.0, v7.2.0 (2026-12-27) |
| `tldts`                                           | GHSA-mf82-cgp5-3vmq (medium): wrong public-suffix rule selected, found by the dependency watch. Reached through `jsdom` → `tough-cookie` in the test environment only; the patched line is inside tough-cookie's own `^7.0.5` range. | release v5.0.0 |
| `tar` | GHSA-ph3c-p786-j4rp (medium): a non-finite PAX size bypassed validation; then twenty-nine advisories published from 2026-11-28 to 2026-12-03: twenty-eight fixed only in the 8.x line (the last one in 8.1.1), and GHSA-276f-qhr9-5cp8, which names no patched release and keeps its dated acceptance in `dependency_watch_accepted.json` (8.1.2 refuses the shape it describes, measured). Reached only through `@capacitor/cli` (the native shells' command line), which declared `^7.5.3` on every release until 8.7.1 and 9.2.0 moved it to `^8.0.2` (2026-12-11): the floor forced the major until then, and now forces the patched release. Qualified by running the toolchain, not by reading ranges: the CLI's only two extraction calls (`dist/util/template.js`, `dist/util/spm.js`) lay its five bundled templates down identically under 7.5.24 and 8.1.2, on Linux and on Windows (file by file: path, size, mode, SHA-256), and the Mobile Shell builds run on every change of the root lockfile. Floor raised to 8.1.3 for GHSA-9pfw-68pj-348w (low: a PAX record key with leading whitespace, honoured by GNU tar and ignored by node-tar, gave the two an entry-name differential), found by the dependency watch on 2026-12-05; 8.1.3 lays neither link of GHSA-276f-qhr9-5cp8's shape down, measured. Floor raised to 8.1.6 for GHSA-qxp6-2fh7-hvwj (high: a gzip stream failing partway threw from the codec's data handler and ended the process), GHSA-5vw7-xqq4-x9hg and GHSA-q6pp-gp3x-fc7h (medium) and GHSA-2h56-6pjq-xv8m (low), found by the dependency watch on 2026-12-13; 8.1.8 refuses the chained link of that shape (`sub/x`, `TAR_ENTRY_ERROR`), which 7.5.24 lays down resolving to `/`, measured. Floor raised to 8.1.9 for GHSA-4fq2-59rh-c7cw (low: a symbolic link pointing outside the extraction directory, on Linux and macOS), found by the dependency watch on 2026-12-19. Pinned to 8.2.1 for GHSA-q375-c72j-q2hj (low: a Windows drive root bypassed `preservePaths: false`), found by the dependency watch on 2026-12-27; pinned to that exact release because the next one was published a few hours before the watch, inside any cooldown. | v6.0.0 (2026-11-28), moved to the 8.x line after v6.1.0 (2026-12-03), 8.1.3 in v6.2.0 (2026-12-05), 8.1.6 in v7.0.0 (2026-12-13), v7.1.0 (2026-12-19), v7.2.0 (2026-12-27) |
| `cross-spawn` | GHSA-ghv9-86vm-4v8m and GHSA-w3gc-668g-rf8f (high), GHSA-m6qr-m48x-3xhh (medium): command and argument injection on Windows when spawning batch files. Reached through `eslint` (lint tooling only); the same floor is an `overrides` entry of `tools/lia-motion/package.json`, beside `ws` and `terser` there; found by the dependency watch on 2026-12-03 | v6.1.0 (2026-12-03) |
| `path-scurry@>=3 <3.0.2` | GHSA-86h8-372j-hxmj (low): `stream()` and `iterate()` followed symbolic links despite `follow: false` once the realpath cache was warm. Reached through glob 14 (`rimraf`), found by the dependency watch on 2026-12-03 | v6.1.0 (2026-12-03) |
| `semver@>=6 <6.3.2` | GHSA-rfgr-cjwv-66j6 (medium: a regular-expression denial of service in range parsing): the patched release of the 6.x line the lockfile holds, found by the dependency watch on 2026-12-19; the same floor is an exact `overrides` entry of `tools/lia-motion/package.json`. Remove when every dependant declares the patched release | v7.1.0 (2026-12-19) |
| `semver@>=7 <7.8.6` | GHSA-rfgr-cjwv-66j6 (medium: a regular-expression denial of service in range parsing): the patched release of the 7.x line the lockfile holds, found by the dependency watch on 2026-12-19; the same floor is an exact `overrides` entry of `tools/lia-motion/package.json`. Remove when every dependant declares the patched release | v7.1.0 (2026-12-19) |
| `parse5@>=7 <8.1.1` | CVE-2026-133245 (high): two consecutive low surrogates in HTML threw a `RangeError` out of the parser. Reached through `rehype-raw` (`hast-util-raw`), so a chat answer carrying them stopped rendering, and through jsdom (tests). `hast-util-raw` 9.2.2 and `hast-util-from-html` 2.1.0, which declare parse5 8, move with it. Found by the CI's Trivy scan. Remove when no dependant declares a range below 8.1.1 | 2026-12-26 |
| `glob@>=15 <15.0.14` | GHSA-w4g8-mp59-hhc3 (low): the same pin as `rimraf>glob` for any other dependant of glob 15 below the fix, found by the dependency watch on 2026-12-27. | v7.2.0 (2026-12-27) |
| `inline-style-parser` | GHSA-wpgp-r9j3-rqqg (high): a crafted declaration value was parsed in time proportional to the square of its length. Reached through `style-to-object` and `style-to-js`, which read the style attributes of rendered Markdown; found by the dependency watch on 2026-12-27. Remove when `style-to-object` declares a range starting at 0.2.11 | v7.2.0 (2026-12-27) |
| `@isaacs/nonrecursive-glob-match` | GHSA-5prq-qm3m-j776 (low): `Sim.addRun` did not enforce its work limit, so a pattern could block the event loop repeatedly. Reached through minimatch 11; found by the dependency watch on 2026-12-27 | v7.2.0 (2026-12-27) |
| `es-toolkit`                                      | GHSA-9qjg-mfqr-5gqq and GHSA-mc5p-3gj7-h877 (high), GHSA-2h47-xrv3-xpjm and GHSA-hmqc-2jxx-4392: prototype pollution and code injection in its `compat` helpers, found by the dependency watch. Reached through `mermaid` and `recharts`, on the 1.x line both declare. |

The 27 October 2026 release security update raises the manifest floors for
`grpcio` to 1.84.1 ([GHSA-2xm2-c8xx-p9vh](https://github.com/grpc/grpc/security/advisories/GHSA-2xm2-c8xx-p9vh))
and `pyasn1` to 0.6.5 (GHSA-2qm8-x737-gmw5, GHSA-fm9c-5rcf-2q5p,
GHSA-mm57-4v3p-rchx and GHSA-9m75-vc3g-4x39). The targeted canonical compile
changes only these two packages in the application/development locks;
`grpcio-status` stays compatible and the sandbox lock is unchanged.
The local CPython 3.14 Windows gRPC wheel's TLS trust store was inspected: the affected
emSign ECC G3 and AAA Certificate Services roots are absent. Updating an OS
or certifi store alone does not repair gRPC's separate bundled store.

The 14 November 2026 release (v5.0.0) raises the manifest floors for `cbor2` to
6.3.0 (GHSA-ffh5-vwcq-7ccw, which the advisory still lists as unpatched while the
release carries its fix) and `soupsieve` to 4.1 (GHSA-f3mv-fm3p-593v). The
canonical compile changes only these two packages in the application and
development locks, and `soupsieve` alone in the sandbox lock.

The lock writer also moves to uv 0.13.4 for
[GHSA-hq85-5cpj-mr62](https://github.com/astral-sh/uv/security/advisories/GHSA-hq85-5cpj-mr62).
`UV_VERSION` in `Taskfile.yml` remains its source; workflow and development-image
copies are guarded against it. The watch now inventories this tool pin as well
as the Python locks. The portable `check_uv_version.py` precondition invokes the
selected binary through an argument vector, enforces its exact version and a
bounded timeout, and requires no `grep` or custom CA workaround.

The 16 November 2026 release (v5.1.0) raises the Python security floors to
`caldav>=3.3.2,!=3.4.0` ([GHSA-5h4q-xm57-3mh5](https://github.com/python-caldav/caldav/security/advisories/GHSA-5h4q-xm57-3mh5))
and `soupsieve>=4.1.1` ([GHSA-98qm-p6jx-5wj2](https://github.com/facelessuser/soupsieve/security/advisories/GHSA-98qm-p6jx-5wj2)).
The excluded CalDAV release is still affected by the same advisory. The
targeted compile retains the CalDAV patch line and all unrelated pins;
the sandbox lock receives the soupsieve fix as well. The expired CalDAV
acceptance is removed. The pnpm override and lock move DOMPurify to 3.4.18
for [GHSA-qm7q-q8h9-jg8q](https://github.com/cure53/DOMPurify/security/advisories/GHSA-qm7q-q8h9-jg8q).

The same release advances `i18next` and its compatible `react-i18next` binding
to the security floors in [the web manifest](../../apps/web/package.json), for
[GHSA-q76c-gcvw-89x9](https://github.com/i18next/i18next/security/advisories/GHSA-q76c-gcvw-89x9).
The publisher excludes configurations using `supportedLngs`; LIA already uses
that allowlist, so a working application exploit is not claimed. The dependency
is updated without an advisory exemption. The [major-version migration](https://www.i18next.com/misc/migration-guide)
changes the empty-string default: shared options explicitly preserve intentional
empty translations, with real catalogue and malformed-language contracts covering
the six languages. Text-only helpers share the library's two supported call shapes
through [TextTranslator](../../apps/web/src/i18n/types.ts): a key alone, or a key
with defined options. Object-valued translations keep the full library contract.
The lockfile, cold type check and production build qualify the pair.

The 28 November 2026 release (v6.0.0) raises the Python security floors to
`asyncssh>=2.24.2` ([GHSA-fc6g-2vwf-pcv6](https://github.com/advisories/GHSA-fc6g-2vwf-pcv6), critical, and the
22 advisories published with it), `lxml>=6.2.0` in the application and sandbox manifests
([GHSA-27mw-m39x-fm32](https://github.com/advisories/GHSA-27mw-m39x-fm32), GHSA-p8vp-2pg3-qf7w and
GHSA-23p9-v872-36p9) and `lxml_html_clean==0.4.7` (GHSA-vfhw-gfwp-vxfj and GHSA-5gvf-7wqf-r4cv, two
sanitiser bypasses). The canonical compile with uv 0.13.10 moves only these three packages in the three
locks. The pnpm overrides add `@babel/generator` and `tar` and raise `websocket-driver` to 0.8.1; the
mobile shells move to Capacitor 8.6.3 ([GHSA-jjx3-p5hf-mvvc](https://github.com/advisories/GHSA-jjx3-p5hf-mvvc),
GHSA-2wpp-cw6c-mj9q), checked by `task mobile:test`. superdoc, the Word editor of Writing, declares
`pdfjs-dist` an optional peer on the 5.x line while the Tools' PDF reader pins 6.4.299: an exact-version
peer rule allows it, with its dated acceptance, since LIA never hands a PDF to superdoc.

The 3 December 2026 release (v6.1.0) settles the twenty-one findings of that day's dependency watch.
It raises the Python floors to `msgpack>=1.2.4` ([GHSA-j8c6-9vc5-hj6x](https://github.com/advisories/GHSA-j8c6-9vc5-hj6x),
high) and `soupsieve>=4.1.4` (GHSA-6c29-59v4-26r3); the canonical compile with uv 0.13.10 moves only these two
packages in the three locks, and msgpack alone in the wake-word GPU lock, whose two locks stay a fixed point. The
pnpm overrides raise `flatted`, `minimatch`, `protobufjs` and `websocket-driver` and add `cross-spawn` and
`path-scurry`; `tools/lia-motion` takes the `cross-spawn` floor too, with `ws` and `terser`, and its audit
reads zero. The tar advisories fixed only in tar 8.x, which no Capacitor CLI declares, are accepted with a dated
review, and the eighteen GitHub rates high are muted by their GHSA in `pnpm.auditConfig.ignoreGhsas`.

The same day, after the release, that acceptance is withdrawn and the fix adopted: the `tar` override moves
to the 8.x line, the eighteen muted advisories leave `pnpm.auditConfig.ignoreGhsas` (the block is gone) and
twenty-seven of the twenty-eight dated acceptances leave the register, with a twenty-ninth advisory the watch
had found that evening (GHSA-hjrx-998g-jwmr, fixed in 8.1.1). The twenty-eighth follows the pin: GHSA-276f-qhr9-5cp8
names no patched release, so no version leaves its range — measured, 8.1.2 refuses the chained link 7.5.24 laid
down, and only the watch's network run named it again. A security fix does not wait for a cooldown (decision D4), and
an exception needs a fix that cannot be installed — proven by running the toolchain, which here showed the
opposite: Capacitor's command line lays its five templates down identically on tar 7.5.24 and 8.1.2. `pnpm
audit` reads no advisory at all, ignored or not.

The 5 December 2026 release (v6.2.0) settles the advisories of that day's dependency watch, published by
each project's own repository while `pnpm audit` and pip-audit read none. It raises the Python floors to
`sqlalchemy[asyncio]==2.0.59` ([GHSA-r8f3-r58r-x62g](https://github.com/sqlalchemy/sqlalchemy/security/advisories/GHSA-r8f3-r58r-x62g),
high: the compiler replaced its placeholder tokens inside quoted identifiers) and `httpx2>=2.18.0`
(GHSA-5r6f-m46c-mphm, GHSA-3w8q-h8jv-vvhw, GHSA-9333-m6rv-gmq9); the canonical compile with uv 0.13.10 moves
only them and `httpcore2` in the application and development locks. The pnpm overrides raise `undici` to
7.30.4 (thirteen advisories, seven high), `tar` to 8.1.3 (GHSA-9pfw-68pj-348w) and `flatted` to 3.6.1
(GHSA-w3xw-5r53-33f3); the acceptance of GHSA-276f-qhr9-5cp8 follows the pin, measured again on 8.1.3.

The 13 December 2026 release (v7.0.0) settles the sixteen findings of that day's dependency watch. The mobile
shells move to Capacitor 8.7.1 ([GHSA-7h4g-wwcm-g79w](https://github.com/ionic-team/capacitor/security/advisories/GHSA-7h4g-wwcm-g79w),
critical: the iOS bridge took a message from any frame, sandboxed iframes included, and wrote its replies as
JavaScript from the request's own values; the cookie and media channels checked their caller no better on
Android), checked by `task mobile:test`. LIA draws exactly such frames (MCP Apps, skill frames, interactive
pages), which that bridge must refuse. The pnpm overrides raise `tar` to 8.1.6 (four advisories, one high),
`glob` through `rimraf` to 14.0.9 and both `minimatch` floors to 11.0.12; `js-yaml` takes 4.3.3
(GHSA-2xrw-5p2q-h55j, high) in `tools/lia-motion`, where cosmiconfig pulls it, and at the root. The wake-word
toolbox's two manifests raise `filelock` to 4.4.2 (three low advisories); the canonical compile with uv 0.13.10
moves filelock alone in both locks. The acceptance of GHSA-276f-qhr9-5cp8 follows the pin to 8.1.8, measured
again with the kernel resolving each link: Node's JavaScript `realpath` resolves a link target lexically, the
very flaw the advisory describes, and reads both links as inside. Two CodeQL `py/undefined-export` alerts are
dismissed on GitHub as false positives, with their reason: CodeQL 2.27.6 does not read a PEP 695 `type`
statement as a definition, and an import check resolves every exported name. `pip-audit` skips four `orjson`
advisories (PYSEC-2026-4403 to 4406, critical, unpatched in every release through 3.13.0), each with its dated
acceptance: no path LIA runs reaches them (psycopg decodes and writes the PostgreSQL Store with the standard
library; measured on the real Store, put, get, search and list make no orjson call), and the dependency watch
now reads such a skip at OSV and asks for its removal once a release fixes it.

On 26 December 2026 two advisories blocked every pull request. `parse5` takes a floor of 8.1.1 (the register
above). `pip-audit` skips GHSA-rr9w-vmjp-9cg9 (CVE-2026-137940, `pillow`), unpatched in 13.0.0, the latest
release, with its dated acceptance: it needs an `ImageMath` division, which neither LIA nor what it installs
beside Pillow calls.

**Muted gates** — what silences a dependency gate is a dated decision, never a date in a
table cell. An advisory with no installable fix, or a demonstrably unaffected dependency caught
by an overbroad range, is accepted by its GHSA in `pnpm.auditConfig.ignoreGhsas` (root
`package.json`), never by a softer `--audit-level`; an advisory `pip-audit` reports with no
fixed release is skipped by its id (`--ignore-vuln`) in `task security:scan:backend`, never by
leaving a lockfile out; a peer range a publisher does not declare
yet is allowed in `pnpm.peerDependencyRules.allowedVersions`, for an exact version; an update
Dependabot must not propose is held by an `ignore` entry of `.github/dependabot.yml`; an alert
is dismissed on GitHub. Each has its entry — reason, owner, review date — in
[`dependency_watch_accepted.json`](../../scripts/audit/dependency_watch_accepted.json), the one
register of the dependency watch (ADR-331), beside the advisories accepted from GitHub's
global catalogue alone.

Two halves hold it. Without the network, in every pull request (`test_dependency_watch.py`):
a mute with no dated acceptance, a peer rule naming no version of the lockfile, a hold naming
no package of its lockfiles, and a gate muted where nobody reads — a setting (`ignoreCves`,
`allowAny`), the same settings written in `pnpm-workspace.yaml`, a package extension that
rewrites a peer range, a hold outside npm and pip — are refused; so is a tracked dependency
file the watch's inventory does not read. With it, weekly and at every release (`task
deps:watch`): each ignored, dismissed or accepted advisory is read in the global database (one
`pip-audit` skips, at OSV, the database it reads); an
ignored one that mutes nothing — withdrawn, unknown there, or with no locked version left in
its range — is to remove, never to accept; an acceptance past its review date fails the run,
and one within fourteen days of it is announced. An acceptance carries what can change: a peer
rule the range it allows (`ref`), a hold everything it holds back and the major the lockfile
resolved (`npm:eslint@10`) — widen the rule or cross the major, and the reason goes back to be
read. A source that does not answer is named unread and fails the run, and nothing is said
« to delete » in a run that did not read everything. The same run reads the code-scanning
alerts left open on `main` (amendment 2026-12-03): each is to fix, or to dismiss on GitHub with
its written reason — the register accepts none. An id kept past its reason would keep
`pnpm audit` silent the day the package is pinned back to an affected version: on 2026-11-23
two had muted nothing since 23 October and 4 November respectively, their review dates written
in this document, under a green weekly run. An acceptance of an advisory names the files that hold
its version (`where`): move the version between lockfiles, and the reason goes back to be read.
One run makes about 1,100 GitHub requests, above the 1,000 an hour the workflow's token is
granted: the watch waits for the quota to come back (65 minutes at most, the workflow allows 90).

ESLint 10 compatibility: the web configuration wraps the imported Next.js
plugin configurations with the official `@eslint/compat` adapter, as described
in [ESLint's migration guide](https://eslint.org/docs/latest/use/migrate-to-10.0.0).
The root `pnpm.peerDependencyRules.allowedVersions` declares application-adapted
ESLint 10 compatibility for the exact legacy React, JSX accessibility and import
plugin versions wrapped by that adapter. Other peer checks stay enforced. This is conditional on keeping that adapter: none of their rules is
disabled to upgrade. The release comparison checks the configured rules and
diagnostics against ESLint 9, followed by the full lint and ratchets. Remove a
compatibility entry when its publisher declares native support; remove the adapter after
all imported plugins support the current rule API. Each entry is a dated acceptance of the
register above: its review date lives there, where the watch reads it.

The release WebSocket security floor closes
[GHSA-6m5v-9gmr-5665](https://github.com/python-websockets/websockets/security/advisories/GHSA-6m5v-9gmr-5665),
which permits unlimited buffering of empty message fragments. The Google and
LangGraph SDK floors in `apps/api/requirements.txt` are required to accept the
fixed protocol library; the Google baseline also removes Python 3.14 deprecated
union-type imports, so the exact import-warning exemption in pytest is retired.
The adopted Gemini transport forwards the SDK's per-request retry control while
retaining LIA's single relaunch budget and refusal to resend an unknown outcome.
The SDK's obsolete unawaited-response warning exemption is also retired.
The GPU voice toolbox carries the same security floor in
its own manifest. The canonical locks retain unrelated pins. Qualification
checks rejection of excessive fragments, Gemini Live setup/receive over trusted
local TLS, and the actual Uvicorn SansIO handshake, message and close. No service
or mandatory deployment setting is added.

The API, development and skill-sandbox Dockerfiles declare matching
`PIP_VERSION`, `PIP_WHEEL_SHA256` and `NPM_VERSION` inputs, checked by the existing
single-owner guard. pip's bootstrap wheel is hash-verified too. These tools carry
their own vendored libraries: updating the application's
`certifi` cannot repair pip's certificate bundle, and a workspace override cannot
replace npm's bundled dependencies. Qualify the built images as well as the
application locks. A passing lockfile audit is not a clean container-image scan;
unresolved image findings must remain visible and be assessed separately from
application readiness. The owner may carry documented upstream findings when
there is no technical or functional regression; required CI, Security and
disposable-installer gates remain blocking. No scan threshold is changed.
The [v4.3.0 image qualification](../superpowers/qualification/2026-11-01-v4-3-0-container-images.md)
records the measured fixes, remaining upstream findings and release exit conditions.

### Alertes du kit vocal hors production

Les alertes globales de Dependabot complètent les avis publiés dans les dépôts
que lit `task deps:watch`. Le kit GPU du mot d'éveil a une exception distincte
de celles de pnpm : [GHSA-379c-qx7v-6h59](https://github.com/advisories/GHSA-379c-qx7v-6h59)
vise les constructeurs de datasets à partir de dossiers et de métadonnées non
fiables. [VoxCPM](https://pypi.org/pypi/voxcpm/json) impose une génération de
`datasets` incompatible avec le correctif publié ; forcer sa résolution rendrait
le lockfile contraire au contrat du fournisseur.

Cette dépendance est limitée au
[lock GPU](../../scripts/wake-word/requirements-gpu.lock.txt), jamais à l'API,
au Pi ou au bundle d'auto-hébergement. Le
[synthétiseur](../../scripts/wake-word/wakeword/clone.py) utilise le modèle et
ses fichiers locaux ; le kit n'appelle ni les constructeurs de dossiers,
ni `save_to_disk`, ni `push_to_hub`. Cette limite a été consignée ici sous
responsabilité du mainteneur, avec réexamen au 31 octobre 2026 : une date que
rien ne lisait, et qui est passée sans réexamen. L'avis vient du catalogue
global de Dependabot ; depuis le 23 novembre 2026, `deps:watch` relit dans ce
catalogue tout avis accepté par écrit ou dont l'alerte a été écartée sur
GitHub, et celui-ci est une entrée de
[`dependency_watch_accepted.json`](../../scripts/audit/dependency_watch_accepted.json),
qui porte sa date de revue. Il a été réexaminé ce jour-là : VoxCPM 2.0.3 reste
la dernière version publiée et impose toujours `datasets<4`.
Tout ajout de ces parcours exige de résoudre
l'alerte avant usage. Retirer l'exception dès qu'une version compatible de
VoxCPM permet le paquet corrigé. Le mainteneur a demandé le 26 octobre 2026
de fermer l'alerte GitHub avec un commentaire d'exclusion du périmètre
production : apprentissage du mot d'éveil et développement uniquement.
Ce classement ne signifie pas que le paquet a été corrigé.

### GPU toolbox advisory review: 26 October 2026

The GitHub default-branch review initially reported 43 open advisories against the GPU
toolbox lock: 41 for Pillow, one for fsspec and the datasets advisory above.
The existing Pillow decision covers an audio-only developer tool; this review
records 19 additional global advisory references individually, with a
31 October 2026 review date under the maintainer's responsibility in this
document. Like the datasets advisory above, these additional references come
from GitHub's global catalogue, which the automated registry did not read at
the time: it rejected every entry its repository sources did not report. Since
23 November 2026 it reads there each advisory accepted in writing or dismissed
on GitHub, and a review date lives in
[`dependency_watch_accepted.json`](../../scripts/audit/dependency_watch_accepted.json)
alone. That day's reading found the condition every Pillow decision waited for
already met: Gradio 6.32.0, published on 12 November, accepts Pillow 13. The
toolbox's lock moved to it and to Pillow 13.0.0, and all the Pillow acceptances
left the register; the image built from that lock was checked without a GPU
(hashed install, `pip check`, imports, the toolbox's entry point), a synthesis
run on the GPU was not replayed.
At the maintainer's explicit request on 26 October 2026, all 43 GitHub alerts
were dismissed with individual comments identifying the development/training-only
scope and absence from production application images and self-host bundles.
Their recorded reason is `tolerable_risk`, not a claim that the packages were
fixed or the advisories inaccurate. Reassess before any production use. These
decisions do not establish a vulnerability-free toolbox, and the existing
repository-advisory watch remains enabled.

[VoxCPM metadata](https://pypi.org/pypi/voxcpm/2.0.3/json) requires
`gradio>=6,<7` and `datasets>=3,<4`. On 26 October all 37 published stable
Gradio 6 versions capped Pillow below the patched generation; 6.32.0 (12 November)
lifted that cap, and the lock now holds Pillow 13.0.0. All 13 published datasets 3
versions still cap fsspec below its fix, so the graph cannot take that one. The
resolver and package constraints remain enforced.

The kit is absent from application images and both self-host bundle allowlists.
Its clone path loads a pinned local model with `load_denoiser=False`, then
generates audio from text and local WAV input. Targeted inspection of the
official VoxCPM wheel confirms that this path avoids dataset training and the
optional ModelScope denoiser. Our tool calls no image decoder, Gradio UI,
ReferenceFileSystem or dataset folder builder. This is static reachability
evidence; a new GPU runtime measurement was not performed. Adding image input,
a UI service or those dataset paths requires resolving their advisories first.

On 27 October, [GHSA-654x-cwwv-5j9c](https://github.com/python-pillow/Pillow/security/advisories/GHSA-654x-cwwv-5j9c)
also became an individually scoped decision in
[`dependency_watch_accepted.json`](../../scripts/audit/dependency_watch_accepted.json),
owned by the maintainer and reviewed by 31 October. Thus 18 of the 19 references
below remain global-only; the dated total of 43 alerts is unchanged.
This advisory requires image-to-Arrow export with `PILLOW_ALIGNMENT>1`.
The GPU lock includes pyarrow, but the supported audio path invokes no image
export and configures no allocator override (Pillow's default is 1).
This is a static reachability decision, not a new GPU runtime measurement.
Reassess before adding either condition; remove it when the compatible
VoxCPM/Gradio graph permits Pillow 13. Application/dev/sandbox locks already
carry that fixed generation. The GitHub alert remains open.

Additional Pillow references recorded by this review:

- [GHSA-22hg-r758-rrw9](https://github.com/advisories/GHSA-22hg-r758-rrw9)
- [GHSA-254f-3936-288h](https://github.com/advisories/GHSA-254f-3936-288h)
- [GHSA-462x-pgg6-55fp](https://github.com/advisories/GHSA-462x-pgg6-55fp)
- [GHSA-4rr5-89j8-mwwm](https://github.com/advisories/GHSA-4rr5-89j8-mwwm)
- [GHSA-5xm2-6676-qcp9](https://github.com/advisories/GHSA-5xm2-6676-qcp9)
- [GHSA-654x-cwwv-5j9c](https://github.com/advisories/GHSA-654x-cwwv-5j9c)
- [GHSA-74r2-7ff9-mjj2](https://github.com/advisories/GHSA-74r2-7ff9-mjj2)
- [GHSA-78g4-xqwv-q3g8](https://github.com/advisories/GHSA-78g4-xqwv-q3g8)
- [GHSA-cp9v-662q-vvx9](https://github.com/advisories/GHSA-cp9v-662q-vvx9)
- [GHSA-f2g6-542v-9j58](https://github.com/advisories/GHSA-f2g6-542v-9j58)
- [GHSA-fc9g-5qg7-mf45](https://github.com/advisories/GHSA-fc9g-5qg7-mf45)
- [GHSA-g4qv-2jxx-769h](https://github.com/advisories/GHSA-g4qv-2jxx-769h)
- [GHSA-g7cr-3p24-7wf7](https://github.com/advisories/GHSA-g7cr-3p24-7wf7)
- [GHSA-gg2r-wvfm-q9rx](https://github.com/advisories/GHSA-gg2r-wvfm-q9rx)
- [GHSA-j4m9-6w36-pw47](https://github.com/advisories/GHSA-j4m9-6w36-pw47)
- [GHSA-p4wg-p73j-c528](https://github.com/advisories/GHSA-p4wg-p73j-c528)
- [GHSA-rfgq-q3w2-pmv2](https://github.com/advisories/GHSA-rfgq-q3w2-pmv2)
- [GHSA-vx6w-vv9f-6gvg](https://github.com/advisories/GHSA-vx6w-vv9f-6gvg)
- [GHSA-w889-685w-c8fh](https://github.com/advisories/GHSA-w889-685w-c8fh)

### Gardes de dependances (sans reseau)

Quatre gardes du programme dependances (lot 3), dans `apps/api/tests/unit/`, tournent avec la
suite unitaire :

- `test_imports_are_declared_guard.py` : tout paquet tiers que `src/` importe est declare dans
  `requirements.txt` — un paquet seulement transitif disparait le jour ou celui qui le tire
  change d'avis.
- `test_build_inputs_pinned_guard.py` : dans ce que la production construit et lance (chaine
  compose du deploiement, compose du demonstrateur, Dockerfiles de la release), chaque image a
  une version et une empreinte, chaque installation globale une version, chaque telechargement
  une somme de controle. La dette mesuree au lot 3 (32 entrees) est soldee aux lots 6 et 7 ;
  reste une seule exception ecrite et motivee (`_UNPINNABLE` : le fichier mensuel de DB-IP).
- `test_one_value_one_owner_guard.py` : pnpm, promtool et uv ont un seul proprietaire, et chaque
  copie lui est tenue egale ; l'image de dev de l'API telecharge exactement ce que celle de
  production telecharge, le repli Testcontainers lance la base de production, et le Node de
  l'image API suit celui du bac a sable, que Dependabot fait avancer.
- `test_self_host_compose_contract.py` : une image tierce porte une seule reference dans tous
  les compose et tous les workflows (services et conteneurs), et le catalogue
  d'auto-hebergement epingle ce que la production lance.

---

### Veille des dependances (ADR-331)

Les barrieres d'une pull request lisent une seule base d'avis ; `task deps:watch`
(`scripts/audit/dependency_watch.py`, reseau) lit ce qu'elles ne voient pas, contre chaque version
epinglee : les avis publies par le depot de chaque dependance, les fins de vie (endoflife.date),
les faits de registre (image disparue ou sans arm64 la ou la production la lance, version npm
depreciee, version PyPI retiree) et le Chromium que Debian livre face aux majeures que Chrome
soutient. Depuis le 23 novembre 2026, elle lit aussi ce que le dépôt fait taire lui-même (voir
« Muted gates » plus haut) : les avis que `pnpm audit` ignore, les plages de pairs autorisées,
les mises à jour que Dependabot retient, les alertes écartées sur GitHub et les avis acceptés
depuis le seul catalogue global ; une exception qui ne fait plus rien taire est à retirer, jamais
à accepter, et une revue qui arrive à échéance est annoncée quatorze jours avant. Depuis le
25 décembre 2026, elle lit aussi l'âge des registres de modèles vendorisés (ADR-244) : passé
un mois, le constat nomme les commandes qui les rafraîchissent. Chaque constat est corrige ou accepte dans
`scripts/audit/dependency_watch_accepted.json` (motif, proprietaire, date de revision) ; une
acceptation echue ou qui ne correspond plus a rien fait echouer, et une source muette est nommee.

| Ou                                       | Quand                                                                                            |
| ---------------------------------------- | ------------------------------------------------------------------------------------------------ |
| `.github/workflows/dependency-watch.yml` | Chaque lundi : ouvre ou reecrit UNE issue `dependency-watch`, la ferme au premier passage propre |
| `lia-release`                            | A chaque release : on publie sur « rien a decider » et « 0 non lu »                              |
| Jamais                                   | Dans une barriere de pull request (ADR-112 : une reponse reseau ne rougit jamais une PR)         |

`task deps:refresh` (`scripts/refresh_requirements_lock.py`) deplace tout ce que les manifestes
permettent apres son delai (correctif 5 jours, mineure 14, majeure 60 — decision D4, les memes
valeurs que le cooldown npm de Dependabot, tenues egales par un test) et refuse toute version plus
basse qu'avant : la fenetre d'un paquet ne finit jamais avant le dernier artefact de la version
qu'il tient, et un echec restaure les trois lockfiles a l'octet pres. `task lint:deps` garde ces
outils (Ruff, Black, MyPy strict).

## Supply Chain Security

Toutes les GitHub Actions sont **pinnees par SHA** (pas par tag) pour se proteger des attaques supply-chain :

```yaml
# Exemple
- uses: actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5 # v4
```

Le commentaire `# v4` sert de reference humaine. Le SHA garantit l'immutabilite.

### Lockfiles Python (ADR-112)

Les dependances backend sont installees partout (Dockerfile.prod, Dockerfile.dev, CI,
venv local) depuis des **lockfiles compiles** avec hashes SHA256 :

- `apps/api/requirements.txt` / `requirements-dev.txt` — **manifestes d'intention**
  (pins souples autorises) ;
- `apps/api/requirements.lock.txt` / `requirements-dev.lock.txt` — lockfiles
  universels compiles par `uv pip compile --universal` (un seul fichier pour
  linux/amd64, linux/arm64, Windows, Python >= 3.14), installes par pip vanilla
  avec `--require-hashes`.

Deux builds du meme commit embarquent donc exactement les memes versions, verifiees
par empreinte. Workflow : editer le manifeste → `task deps:lock` → committer manifeste
et lockfiles ensemble (le check _Python lockfiles sync_ du job code-hygiene echoue
sinon). Bumps explicites : `task deps:upgrade -- <pkg>` (un correctif, tout de suite, avec
son plancher dans le manifeste) ou `task deps:refresh` (tout le reste, apres son delai de
carence, jamais en arriere — ADR-331).
Details et pieges (metadonnees de wheels incoherentes, hashes multi-arch) :
[ADR-112](../architecture/ADR-112-Python-Dependency-Locking.md).

---

## Alignement hook / `task ci:fast` / CI

Trois filets, du plus rapide au plus complet. Le hook pre-commit garde les
commits rapides ; **`task ci:fast` est le gate d'avant-push** ; la CI ajoute ce
qui exige des services ou un environnement particulier. Si quelqu'un bypass le
hook (`--no-verify`) ou clone sans installer les hooks, la CI rattrape.

| Check                                                                   |                     Hook                     |         `task ci:fast`          |    CI    | Notes                                                                 |
| ----------------------------------------------------------------------- | :------------------------------------------: | :-----------------------------: | :------: | --------------------------------------------------------------------- |
| Ruff / Black / MyPy (`src/ tests/`)                                     |                      ✓                       |                ✓                |    ✓     | Aligne                                                                |
| Ratchet MyPy-debt (F020)                                                |                      —                       |                ✓                |    ✓     | Meme tache                                                            |
| Tests unitaires                                                         |         ✓ (rapides, xdist, sans cov)         | ✓ (+ cov, plancher du Taskfile) |    ✓     | Le hook troque la couverture contre le parallelisme                   |
| Gate de markers (F006)                                                  |                      —                       |                ✓                |    ✓     | Meme tache                                                            |
| ESLint                                                                  |                      ✓                       |                ✓                |    ✓     | Aligne                                                                |
| TypeScript                                                              |                      ✓                       |                ✓                |    ✓     | Non incremental des le script `type-check`                            |
| Ratchets a11y / react-hooks / complexite                                |                      —                       |                ✓                |    ✓     | Inclus dans `lint:frontend`                                           |
| Couverture frontend (seuils par fichier)                                |                      —                       |                ✓                |    ✓     | Meme tache, `NEXT_PUBLIC_API_URL` vide des deux cotes                 |
| `.bak`, Store sync, setex, HTTPException, heads alembic, `.env.example` |                 ✓ (partiel)                  |                ✓                |    ✓     | Le hook n'en fait qu'une partie, sur les fichiers stages              |
| Parite des cles i18n                                                    |                ✓ (si stages)                 |          ✓ (toujours)           |    ✓     | La CI couvre tout                                                     |
| Derive doc / cycles / complexite backend                                |                      —                       |                ✓                |    ✓     | Memes taches                                                          |
| Lockfiles Python (ADR-112)                                              |                      —                       |                ✓                |    ✓     | Meme tache                                                            |
| Parite CI/local (ADR-151)                                               |                      —                       |                ✓                |    ✓     | Meme tache                                                            |
| Tests de deploiement (F008)                                             |                      —                       |                ✓                |    ✓     | Hermetiques, sans Docker ni reseau                                    |
| Secrets                                                                 | grep + denylist infra ; gitleaks au pre-push |                —                | Gitleaks | Le pre-push lance le meme scanner que la CI (`task security:secrets`) |
| Suite agents                                                            |                      —                       |       — (dans `task ci`)        |    ✓     | Necessite ~1 min                                                      |
| Tests d'integration                                                     |                      —                       |       — (dans `task ci`)        |    ✓     | Necessitent PostgreSQL + Redis                                        |
| Replay des migrations                                                   |                      —                       |       — (dans `task ci`)        |    ✓     | Necessite PostgreSQL                                                  |
| E2E + a11y (Playwright)                                                 |                      —                       |       — (dans `task ci`)        |    ✓     | Necessite un navigateur                                               |
| Regles Prometheus (promtool)                                            |                      —                       |       — (dans `task ci`)        |    ✓     | Conteneur en local, binaire natif en CI                               |
| Build Docker                                                            |                      —                       |                —                |    ✓     | CI-only (trop lent en local)                                          |
| Installateur 3.10 (ADR-215)                                             |                      —                       |                —                |    ✓     | CI-only (interpreteur 3.10 nu)                                        |

**Limite assumee** : cette iso porte sur les **commandes**, pas sur
l'**environnement**. Le hote de dev est Windows, le runner est Linux ; une
divergence de shell, de casse de systeme de fichiers ou de permissions ne sera
toujours pas attrapee en local. Corriger cela demanderait d'executer les gates
sensibles a la plateforme dans un conteneur Linux.

---

## Secrets GitHub

| Secret            | Usage                                         |
| ----------------- | --------------------------------------------- |
| `TEST_FERNET_KEY` | Encryption key pour les tests backend         |
| `GITHUB_TOKEN`    | Auto-genere, utilise par Gitleaks et releases |

---

## Commandes locales equivalentes

Elles ne sont pas « equivalentes » : ce sont **les memes commandes**. La CI les
appelle (ADR-151).

```bash
# Equivalent du pre-commit hook
task pre-commit

# Gate d'avant-push : tous les gates CI sans service externe
task ci:fast

# Le scan de secrets de la CI sur ce qu'un push enverrait (Docker ; le hook pre-push le lance)
task security:secrets

# CI complete en local (PostgreSQL + Redis + Docker + navigateur)
# TEST_DATABASE_URL doit pointer vers une base JETABLE
task ci

# Linters seuls
task lint                   # tout : backend, frontend, i18n, docs, ratchets, hygiene, lockfiles, parite CI
task lint:backend           # Ruff + Black + MyPy
task lint:frontend          # node_modules = verrou pnpm, ESLint + Prettier (épinglé) + ratchets a11y/hooks/CC + tsc non incremental
task lint:hygiene           # les 6 controles d'hygiene de code
task lint:ci-parity         # le workflow orchestre, il n'implemente pas

# Tests seuls
task test:backend:unit:fast     # rapide, xdist, sans couverture (perimetre du hook)
task test:backend:unit:coverage # la suite unit de la CI et ses donnees de couverture
task test:backend:coverage      # le plancher, sur unit + integration (les deux suites d'abord)
task test:markers               # gate F006 : aucun test ne tourne dans zero job
task test:frontend              # Vitest
task test:frontend:coverage     # + les seuils de couverture par fichier
task test:e2e                   # Playwright + axe (hermetique)
task test:alerts                # promtool sur les regles Prometheus vivantes
task test:alertmanager          # rendu + routage Alertmanager, image de production (A07)

# Format auto
task format                 # Black + Prettier

# Dependances Python (lockfiles — ADR-112)
task deps:lock              # Regenere les lockfiles apres edition d'un manifeste
task deps:upgrade -- <pkg>  # Bump cible d'un ou plusieurs paquets
task deps:refresh          # Tout ce que les manifestes permettent, apres le delai de carence, jamais en arriere
task deps:watch            # Ce que les barrieres ne voient pas (reseau ; hebdomadaire et a chaque release)
task security:scan:backend  # pip-audit epingle sur les trois lockfiles (runtime, dev, sandbox)
task security:scan:frontend # pnpm audit --audit-level=high
task security:sbom:backend  # SBOM CycloneDX du lockfile runtime
```

On Windows, the pytest, Black and MyPy tasks run through
`.venv/Scripts/python -m <module>`, matching the pre-commit hook. This uses the
selected interpreter directly when a newly generated console-script launcher is
refused, while retaining the same command options and coverage policy.

`task security:scan:docker` scanne les images construites, avec un échec sur les
alertes HIGH/CRITICAL, y compris sans correctif publié. Ses valeurs par défaut
correspondent à `task build:api` et `task build:web` (`lia-api:latest` et
`lia-web:latest`). Après le build Compose de `task build`, préciser ses tags,
ou les identifiants exacts des images à qualifier :

```bash
task security:scan:docker API_IMAGE=lia-api:local WEB_IMAGE=lia-web:local
```

Un audit des lockfiles ne remplace pas celui des composants embarqués par
l'image : outils installés globalement, paquets système et dépendances vendored
doivent aussi être examinés. Une alerte sans correctif reste un constat à traiter,
pas une raison pour modifier silencieusement la politique du scan.

Les gestionnaires de paquets possèdent leurs propres bibliothèques embarquées :
mettre à jour le `urllib3` de l'application ne met pas à jour celui de pip. Les
pins pip (avec le SHA-256 du wheel) et npm sont communs aux trois Dockerfiles API,
contrôlés par `test_one_value_one_owner_guard.py`. Le binaire et l'image de Trivy
lisent la même version dans `Taskfile.yml`, qui fixe aussi le SHA-256 de l'archive
du binaire. Une mise à jour conserve les options et les seuils du scan.

Une alerte d'inventaire demande aussi d'identifier le code effectivement livré.
La [politique officielle de pip](https://github.com/pypa/pip/blob/26.3/src/pip/_vendor/README.rst#modifications)
ne conserve que `pkg_resources` de setuptools, alors que
[CVE-2025-47273](https://github.com/pypa/setuptools/security/advisories/GHSA-5rjg-fvgr-3xxf)
concerne `setuptools.package_index.PackageIndex.download`. La qualification
vérifie l'absence de `package_index.py` dans le wheel et l'image mesurée, avec
leurs empreintes. De même, la présence d'un module Go ne prouve pas celle du
package ou des symboles visés : l'analyse du binaire complète le scan. Ces
preuves documentent la portée d'un constat ; elles ne créent aucune exclusion
et ne rendent pas vert un scan qui reste en échec.

---

## Troubleshooting

### Pre-commit echoue sur Black

```bash
task format              # Auto-fix formatting
git add -p               # Re-stage fixed files
git commit               # Retry
```

### CI echoue sur un gate quelconque

Rejouer **la meme commande** que le job : ouvrir `.github/workflows/ci.yml`,
lire l'appel `task ...` de l'etape rouge, le lancer en local. C'est tout
l'interet de ADR-151 — il n'y a pas de traduction a faire.

### CI echoue sur i18n

Les cles i18n sont desynchronisees entre `en` et une autre langue :

```bash
task lint:i18n
```

Le script signale, par langue, les cles manquantes et les cles en trop. Rappel :
`zh` n'a pas de pluriel selon CLDR — dupliquer quand meme la valeur en `_one`
pour que la parite passe.

### CI echoue sur Alembic

Conflit de migration (heads multiples). Resoudre avec :

```bash
cd apps/api
alembic heads                              # Voir les heads
alembic merge -m "merge heads" head1 head2 # Fusionner
```

### Docker build echoue en CI

Le Dockerfile ne builde plus. Tester localement :

```bash
docker build -f apps/api/Dockerfile.prod apps/api/
docker build -f apps/web/Dockerfile.prod .
```
