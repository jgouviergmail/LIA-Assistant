# Scripts - LIA

**Dernière mise à jour** : 2025-11-14

---

## 📁 Organisation

```
scripts/
├── README.md                    # Ce fichier
├── _old/                        # Scripts obsolètes (archivés)
├── grafana/                     # Scripts Grafana dashboards
├── monitoring/                  # Scripts observabilité
├── agents/                      # Scripts agents (inventory, etc.)
└── optim/                       # Scripts d'optimisation et d'analyse
    └── utils/                   # Utilitaires partagés
```

---

## 📂 Scripts par Catégorie

### 🗄️ `_old/` - Scripts Obsolètes

Scripts ONE-TIME déjà exécutés ou obsolètes. Archivés pour référence.

| Script | Description | Raison Archivage |
|--------|-------------|------------------|
| `add_hitl_panels.py` | Ajoute panels HITL au dashboard Grafana | ONE-TIME (déjà exécuté) |

---

### 📊 `grafana/` - Scripts Grafana

Scripts pour gestion des dashboards Grafana.

| Script | Description | Usage |
|--------|-------------|-------|
| `publish_grafana_dashboards.py` | Publie dashboards vers Grafana | `python scripts/grafana/publish_grafana_dashboards.py` |
| `validate_dashboards.py` | Valide JSON dashboards | `python scripts/grafana/validate_dashboards.py` |
| `analyze_dashboards.py` | Analyse structure dashboard | `python scripts/grafana/analyze_dashboards.py` |

**Prérequis** :
- Grafana API accessible
- Credentials configurés

---

### 🔍 `monitoring/` - Scripts Observabilité

Scripts pour validation et monitoring de l'observabilité.

| Script | Description | Usage |
|--------|-------------|-------|
| `validate_langfuse_integration.py` | Valide intégration Langfuse v3 | `python scripts/monitoring/validate_langfuse_integration.py` |

**Prérequis** :
- Langfuse API credentials dans `.env`
- Au moins 1 LLM call généré (traces)

**Note** : Cache hits ne génèrent pas de traces Langfuse (by design).

---

### 📏 `audit/` - Instruments d'Audit 360°

**Localisation** : `scripts/audit/`

**Mesures** (produisent un chiffre, alimentent les ratchets) :

| Script | Description | Usage |
|--------|-------------|-------|
| `measure_sloc.py` | SLOC logiques par fichier (tokenize + AST) — sémantique du ratchet CI | `python scripts/audit/measure_sloc.py` |
| `measure_cc.py` | Complexité cyclomatique par fonction (AST strict) | `task lint:cc` |
| `measure_coupling.py` | Couplage Ca/Ce/instabilité par domaine + cycles bidirectionnels (colonnes `_rt` runtime) | `python scripts/audit/measure_coupling.py` |
| `measure_mypy_debt.py` | Ratchet F020 : fige la surface `disable_error_code` en paires (module, code), échoue sur toute **nouvelle** exemption | `task lint:mypy-debt` |
| `update_file_size_baseline.py` | Recalcule la baseline du ratchet de taille de fichiers (ne peut que baisser) | `task ratchet:update` |

**Gardes** (verdict binaire, appelées par la CI via une tâche) :

| Script | Description | Usage |
|--------|-------------|-------|
| `doc_audit.py` | Dérive de **navigation** : liens relatifs cassés, chemins code obsolètes, et documents vivants **orphelins** (aucun lien entrant) — classés LIVING/HISTORICAL/ROADMAP | `task lint:docs` |
| `doc_facts.py` | Dérive de **contenu** : toute version ou tout seuil cité doit égaler sa source (manifestes, `pyproject.toml`, `Taskfile.yml`, compose). Un document choisit sa précision, jamais d'être précis et faux | `task lint:docs` · réparation `task docs:fix-facts` |
| `agents_mirror.py` | Chaque `AGENTS.md` est un **miroir généré** de son `CLAUDE.md` (paires déclarées dans `agent_rules.py`, racine et `apps/web/`) ; celui de la racine porte aussi chaque règle de zone de `.claude/rules/areas/`. Une seule source d'instructions pour les agents, jamais deux copies qui divergent ; un `CLAUDE.md` qu'aucune paire ne déclare est refusé | `task lint:docs` · hook pre-commit (`--staged`, sur l'index du commit) · régénération `task docs:sync-agents` |
| `doc_maps.py` | Les cartes vivantes connaissent chaque ADR, domaine backend et module d'infrastructure, dans les six langues du site, sans traduction périmée ; chaque fichier généré est le rendu de ses données | `task lint:docs` · régénération `task docs:maps` |
| `findings_register.py` | Le registre des constats d'audit (`docs/audit/findings_register.json`) concorde avec chaque rapport : identifiants stables, alias déclarés, titres, preuves qu'un lecteur peut ouvrir. Un P1 ouvert dont l'horizon est échu est un avertissement, et un échec de `release:check` (`--strict`) sauf report daté et motivé | `task lint:docs` · `task release:check` |
| `doc_language.py` | Langue de la documentation (AC-039a) : tout nouveau document est en anglais ; la liste figée des documents français (`doc_language_baseline.json`) ne fait que décroître | `task lint:docs` · retrait `task docs:language:update` |
| `claude_md_budget.py` | Budget de `CLAUDE.md`, lu en entier à chaque session : plafond de taille, longueur maximale d'un bloc, et titre que Codex doit atteindre avec sa configuration par défaut (`claude_md_budget.json`). Il tient aussi les règles de zone (`.claude/rules/areas/`, lues par `agent_rules.py`) : chacune déclare ses `paths:`, chaque motif touche un fichier suivi, chaque ligne nomme le code qu'elle régit (un chemin ou sa fin, un module ou l'un de ses membres, un fichier de la racine par son nom), dont au moins un fichier que ses chemins couvrent, et tout fichier chargé à la demande reste sous la taille qu'une fenêtre de 200 K reçoit entière (`oversized` consigne les dépassements connus, en décroissance seulement). Il arrête la croissance non dite, jamais un ajout justifié : lever une limite coûte une commande et une phrase, conservée dans le fichier | `task lint:docs` · aperçu du prochain commit (fichiers encore à indexer compris) : `--include-unstaged`, dans `task lint:docs:preview` · `task docs:budget -- --update` (resserre), `-- --raise "<pourquoi>"`, `-- --allow "<début du bloc>" "<pourquoi>"` |
| `diff_coverage.py` | Couverture du diff (AC-030a) : les lignes qu'une modification ajoute ou change sous `apps/api/src` sont couvertes au moins au plancher de `pyproject.toml`, lues dans le `coverage.xml` frais des deux suites (AC-030b) | `task test:backend:diff-coverage` (après `task test:backend:coverage`) |
| `check_code_hygiene.py` | 6 contrôles d'hygiène : `.bak`, appels Store synchrones sur chemin async, `setex` sans sérialisation, `raise HTTPException` brut (règle #18), heads Alembic multiples, complétude `.env.example`. `--github` bascule en annotations de workflow | `task lint:hygiene` |
| `check_ci_parity.py` | Les workflows `ci.yml` et `security.yml` orchestrent, ils n'implémentent pas (ADR-151) : échoue sur toute étape `run:` qui n'est ni un appel de tâche, ni un provisionnement déclaré, ni une exception motivée dans `CI_ONLY` | `task lint:ci-parity` |
| `check_test_marker_coverage.py` | Gate F006 : collecte chaque nodeid avec ses markers et échoue si un test ne tourne dans **aucun** job CI (allowlist justifiée, shrink-only) | `task test:markers` |

**Générateur** (lancé à chaque release, jamais dans une barrière de commit : ses comptes bougent à chaque fichier ajouté) :

| Script | Description | Usage |
|--------|-------------|-------|
| `architecture_plan.py` | Le plan d'architecture servi par le site (`/architecture-plan.html`) : contrôle les schémas écrits à la main (`docs/maps/architecture/`) contre le dépôt, puis écrit UNE page autonome. Il s'arrête, en nommant chaque constat et sans rien écrire, sur un chemin, un symbole ou une décision cités qui n'existent plus, sur une brique des cartes vivantes que personne ne dessine, sur un domaine, un module, un paquet, une entrée du socle ou une zone du dépôt que personne ne revendique, sur une source qu'il n'a pas pu lire exactement (liste revenue vide, compte à zéro, fichier Python invalide ou disparu). Le dépôt est ce que git tient (jamais une marche du disque) et le Python est lu par sa syntaxe. Mesures : `architecture_measure.py` (fichiers et lecteurs dans `architecture_readers.py`, code du serveur dans `architecture_code.py`, cartes vivantes par `architecture_maps.py`, métriques par `measure_metric_coverage.py`) ; revendications : `architecture_claims.py` ; assemblage de la page : `architecture_page.py` ; les mots de la page sont dans `docs/maps/architecture/plan.json` | `task docs:architecture` (après `task docs:maps`) · contrôle seul : `-- --check` |
| `architecture_plan_smoke.mjs` | La page générée ouverte sous jsdom : chaque vue dessine ce que portent ses données, chaque contrôle répond, aucune erreur de script. Attentes dérivées des données de la page | dernière étape de `task docs:architecture` |
| `architecture_plan_layout.mjs` | La page dans un vrai navigateur (le Chromium du paquet e2e) : boîtes qui se touchent, flèche à travers une boîte, étiquette sur un titre de zone, avec et sans les polices web. Avec une adresse, tout blocage par la politique de contenu est un échec | `task docs:architecture:layout` (après retouche d'un schéma) |

**Veille** (réseau, jamais dans une barrière de pull request — ADR-331) :

| Script | Description | Usage |
|--------|-------------|-------|
| `dependency_watch.py` | Ce que les barrières ne voient pas, contre chaque version épinglée : avis publiés par le dépôt de chaque dépendance, fins de vie, faits de registre, moteur du navigateur, âge des registres de modèles vendorisés. Chaque constat est corrigé ou accepté dans `dependency_watch_accepted.json` (motif, propriétaire, date de révision) ; une source muette est nommée | `task deps:watch` (hebdomadaire et à chaque release) |

Hors de `audit/`, le rafraîchissement des verrous Python : `scripts/refresh_requirements_lock.py`
(`task deps:refresh`) déplace tout ce que les manifestes permettent après le délai de carence de
chaque classe de montée (5, 14, 60 jours) et restaure les trois verrous à l'octet près si une
version redescendait ; `scripts/check_requirements_lock.py` (`task lint:lockfiles`) vérifie que les
verrous suivent leurs manifestes. Les trois sont gardés par `task lint:deps`.

Les gardes sont écrites en **Python et non en bash** délibérément : la machine
de développement est sous Windows et le runner sous Linux — un contrôle
bash-only est un contrôle qu'un seul des deux peut jouer.

> Protocole complet : [AUDIT_PROTOCOL.md](../audit/AUDIT_PROTOCOL.md)
> Pipeline CI : [CI_CD.md](../technical/CI_CD.md)

### 🤖 `agents/` - Scripts Agents

Scripts pour analyse et inventaire des agents.

| Script | Description | Usage |
|--------|-------------|-------|
| `list_tools.py` | Inventaire automatique des tools LangChain | `python scripts/agents/list_tools.py` |

**Output** :
- `docs/agents/tool_inventory.json`
- `docs/agents/tool_inventory.md`

**Méthode** : AST parsing des décorateurs `@tool`

---

### 🧠 `patterns/` - Scripts Pattern Learning

Scripts pour la gestion et l'entraînement du système Plan Pattern Learning.

| Script | Description | Usage |
|--------|-------------|-------|
| `manage_plan_patterns.py` | CLI gestion patterns (list, stats, delete, export, import, seed) | `python apps/api/scripts/manage_plan_patterns.py --help` |
| `train_pattern_learner.py` | Entraînement via queries automatiques | `python apps/api/scripts/train_pattern_learner.py --help` |

---

#### Commandes de Gestion (manage_plan_patterns.py)

```bash
# Lister patterns
task patterns:list              # Tous les patterns (triés par confiance)
task patterns:list:suggerable   # Patterns suggérables (≥75% confiance)
task patterns:list:bypassable   # Patterns bypassables (≥90% confiance)

# Détails et statistiques
task patterns:stats             # Statistiques globales
task patterns:show -- "get_contacts→filter"  # Détails d'un pattern

# Gestion
task patterns:delete -- "PATTERN_KEY"        # Supprimer un pattern
task patterns:reset                          # ⚠️ Supprimer TOUS les patterns

# Import/Export
task patterns:export -- output.json          # Export JSON
task patterns:import -- input.json           # Import JSON

# Seeding manuel
task patterns:seed -- "get_contacts→filter --domains contacts --intent search"
```

---

#### Commandes d'Entraînement (train_pattern_learner.py)

**Prérequis** :
```bash
task patterns:train:auth        # Vérifier authentification API
```

**Entraînement manuel** :
```bash
task patterns:train -- -q "recherche jean" -q "trouve marie" --repeat 20
task patterns:train:file -- queries.txt --repeat 10
```

**Entraînement par domaine (SAFE - queries read-only)** :

| Commande | Domaine |
|----------|---------|
| `task patterns:train:contacts` | Contacts Google |
| `task patterns:train:emails` | Emails Gmail |
| `task patterns:train:calendar` | Calendar Google |
| `task patterns:train:tasks` | Tasks Google |
| `task patterns:train:drive` | Drive Google |
| `task patterns:train:places` | Places/Maps |
| `task patterns:train:routes` | Routes/Itinéraires |
| `task patterns:train:weather` | Météo |
| `task patterns:train:perplexity` | Recherche Perplexity |
| `task patterns:train:wikipedia` | Wikipedia |
| `task patterns:train:multi` | Multi-domaines |

**Entraînement groupé** :
```bash
task patterns:train:mono        # Tous mono-domaines (SAFE)
task patterns:train:all         # Tous domaines (SAFE)
task patterns:train:all -- --repeat 50  # Avec répétition personnalisée
```

**Entraînement avec mutations (⚠️ UNSAFE - modifie données réelles)** :

| Commande | Action |
|----------|--------|
| `task patterns:train:contacts:unsafe` | Crée/modifie/supprime contacts |
| `task patterns:train:calendar:unsafe` | Crée/modifie/supprime événements |
| `task patterns:train:tasks:unsafe` | Crée/modifie tâches |
| `task patterns:train:multi:unsafe` | Multi-domaines avec mutations (envoie emails!) |
| `task patterns:train:all:unsafe` | ⚠️ TOUS domaines avec mutations |

---

#### Prérequis

- **Redis** : Patterns stockés en Redis (hash `plan:patterns:*`)
- **API** : LIA API en cours d'exécution (pour training)
- **Auth** : Token d'authentification valide (`task patterns:train:auth`)
- **Variables `.env`** : Voir configuration dans [PLAN_PATTERN_LEARNER.md](../technical/PLAN_PATTERN_LEARNER.md)

**Documentation complète** :
- [PLAN_PATTERN_LEARNER.md](../technical/PLAN_PATTERN_LEARNER.md) - Architecture et API
- [PATTERN_LEARNER_TRAINING.md](../technical/PATTERN_LEARNER_TRAINING.md) - Système d'entraînement

---

### 🔧 `optim/` - Scripts d'Optimisation

Scripts pour analyse exhaustive du code et optimisation.

**Créés durant Phase 0-1 de l'optimisation (2025-11-14).**

| Script | Description | Output | Durée |
|--------|-------------|--------|-------|
| `analyze_unused_files.py` | Détecte fichiers non importés | `docs/optim/01_UNUSED_FILES.md` | ~1h |
| `analyze_unused_code.py` | Détecte fonctions/classes non utilisées | `docs/optim/02_UNUSED_CODE.md` | ~2-3h |
| `analyze_constants.py` | Audit constantes (utilisées/inutilisées) | `docs/optim/03_UNUSED_CONSTANTS.md` | ~1h |
| `analyze_magic_values.py` | Détecte magic strings/numbers | `docs/optim/08_MISSING_CONSTANTS.md` | ~1h |
| `analyze_code_duplication.py` | Détecte code dupliqué (pylint) | `docs/optim/05_CODE_DUPLICATION.md` | ~1-2h |
| `analyze_env.py` | Audit .env (clés inutilisées/manquantes) | `docs/optim/09_ENV_AUDIT.md` | ~30min |
| `analyze_performance.py` | Détecte opportunités optimisation | `docs/optim/07_OPTIMIZATION.md` | ~1-2h |

**Prérequis** :
- Python 3.14
- Environnement virtuel activé (`apps/api/.venv`)
- Dépendances : `pylint`, `radon` (optionnel)

**Utilisation Typique** :
```bash
# Activer environnement virtuel
cd apps/api
source .venv/bin/activate  # Linux/Mac
.venv\Scripts\activate     # Windows

# Exécuter analyses
python ../../scripts/optim/analyze_unused_files.py
python ../../scripts/optim/analyze_unused_code.py
# ... etc.

# Chaque script écrit son rapport sur la sortie standard : rediriger vers un
# fichier de travail si besoin. Ces rapports ne sont pas versionnés — les
# mesures qui font autorité sont celles des instruments de `scripts/audit/`
# (SLOC, complexité, couplage, dette MyPy), câblés dans `task lint`.
```

---

### 🛠️ `optim/utils/` - Utilitaires Partagés

Utilitaires génériques réutilisables par les scripts d'optimisation.

| Fichier | Description | Fonctions Principales |
|---------|-------------|----------------------|
| `ast_parser.py` | Parsing AST générique | `parse_file()`, `extract_functions()`, `extract_classes()`, `extract_constants()` |
| `grep_helper.py` | Opérations grep cross-platform | `grep_in_directory()`, `count_occurrences()`, `find_files_importing()` |
| `report_generator.py` | Génération rapports markdown | `generate_markdown_table()`, `generate_finding_report()` |

**Philosophie** :
- Simples (stdlib Python seulement)
- Réutilisables (pas de logique métier)
- Bien documentés (docstrings)
- Testés (si possible)

---

## 🎯 Workflow d'Optimisation

Ces scripts **proposent** des candidats ; ils ne décident jamais. Le cycle est
toujours le même, et l'étape 2 n'est pas facultative :

1. **Analyser** — lancer le script pertinent de `scripts/optim/`.
2. **Vérifier chaque finding à la main** — classer en SAFE_TO_DELETE / KEEP /
   UNCERTAIN. Les scripts `verify_*.py` du même dossier existent précisément
   pour contre-vérifier un candidat avant toute suppression.
3. **Agir**, puis prouver par les gates (`task lint`, suites de tests).

Ce qui fait autorité sur la qualité n'est pas ce dossier mais les instruments
versionnés de `scripts/audit/` (SLOC, complexité, couplage, dette MyPy, dérive
documentaire), qui tournent en CI via `task lint` avec des cliquets
non-régressifs.

---

## ⚠️ Principes Importants

### Avant d'Exécuter un Script
1. ✅ Comprendre ce que le script fait
3. ✅ Vérifier prérequis (environnement virtuel, dépendances)
4. ✅ Backup si modification de code (git branch)

### Avant de Supprimer du Code
1. ✅ Analyse automatisée d'abord
2. ✅ Vérification manuelle OBLIGATOIRE
3. ✅ Tests passent à 100%
4. ✅ Coverage maintenu ou amélioré
5. ✅ Si doute → KEEP (pas de suppression hasardeuse)

### Versions Figées
**CRITIQUE** : Aucun upgrade de dépendances durant optimisation.

Utiliser versions validées :
- `langfuse==3.9.0`
- `langchain==1.1.2`
- `langchain-core==1.1.1`
- `langgraph==1.0.4`
- etc.

---

## 🤝 Contribution

### Ajouter un Nouveau Script

1. **Choisir catégorie** : `grafana/`, `monitoring/`, `agents/`, `optim/`
2. **Créer script** avec docstring claire
3. **Ajouter entrée** dans ce README.md
4. **Documenter usage** et prérequis
5. **Tester** avant commit

### Archiver un Script Obsolète

1. **Déplacer** vers `_old/`
2. **Mettre à jour** ce README.md
3. **Documenter** raison archivage
4. **Commit** avec message explicite

---

## 📞 Support

Pour questions ou problèmes avec scripts :
1. Lire documentation dans script (docstring)
2. Consulter `/docs/optim/00_METHODOLOGY.md`
3. Vérifier prérequis et environnement

---

**Auteur** : Claude Code (Sonnet 4.5)
**Maintenance** : Développeur solo
**Dernière révision** : 2025-11-14
