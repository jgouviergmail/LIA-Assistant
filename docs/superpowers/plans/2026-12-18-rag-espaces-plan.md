# RAG des espaces — plan d'exécution

> **Pour l'agent qui exécute :** exécuter ce plan tâche par tâche, INLINE, avec
> `superpowers:executing-plans` — jamais de sous-agent (règle du propriétaire). Chaque étape a une case
> `- [ ]` à cocher ; le **journal** en fin de document est la vérité de l'avancement. Si tu reprends ce
> chantier dans une autre session, sur un autre compte ou avec un autre modèle, lis d'abord la section
> **Reprendre**.

**But :** des recherches dans les espaces de connaissances rapides et plus justes. La route lexicale
passe en base, les mails disent de qui et quand, JEV reclasse les passages, les tableaux des PDF se
lisent comme des tableaux.

**Architecture :** une colonne `tsvector` sur `rag_chunks`, remplie par le découpeur de l'application,
lue dans le même instantané que la recherche sémantique. La date et l'expéditeur d'un passage de mail
se déduisent des passages stockés. Un nouvel usage JEV `passage_rerank`, d'abord observateur. Une
lecture de page PDF commune aux deux lecteurs.

**Pile :** FastAPI, SQLAlchemy 2 async, asyncpg, PostgreSQL 16 + pgvector 0.8.6, Alembic, PyMuPDF
1.28.2, JEV (TypeSafe System One) ; Next.js 16, react-i18next, Playwright pour l'écran JEV.

**Spécification :** `docs/superpowers/plans/2026-12-18-rag-espaces-analyse.md` (§3 faits de production,
§5 mesures, §6 décisions par lot, §9 risques). Ce plan l'exécute ; lire les deux.

---

## Contraintes globales

Règles du dépôt (`CLAUDE.md`, règles de zone `.claude/rules/areas/files-and-documents.md`,
`models.md`, `operations.md`) et du propriétaire. Les secondes viennent d'une mémoire personnelle ;
elles sont recopiées ici et valent pour chaque tâche.

**Méthode**
- Inline, sans sous-agent. Aucune action git : le propriétaire indexe et commite (tenir la liste des
  fichiers neufs à indexer). Travailler sur l'arbre de travail de `main`, sans commit.
- Avant chaque lot : relire sa section ici et la décision correspondante de l'analyse (§6), puis
  vérifier dans le code chaque fichier et chaque nom cités : le dépôt bouge (autres sessions).
- Avant tout contournement laborieux ou tout écart à ce plan : présenter la limite (constat, preuve,
  option simple, option lourde, recommandation) et attendre la décision.
- Avertir quand un changement touche un choix de conception (ADR, règle de `CLAUDE.md`).
- TDD : test rouge, code, test vert. Ne jamais coder en dur dans un test un seuil lu dans `settings`.
- Distinguer le prouvé du supposé ; un compte rendu cite sa preuve (commande, résultat).
- Revue adversariale à froid de chaque fichier touché en fin de lot, ligne par ligne.
- Estimer au rythme réel de l'agent (heures continues), jamais en journées humaines.
- Mesure payante : annoncer le budget et attendre l'accord ; jamais raisonner sur un fournisseur ou un
  modèle nommé (les modèles sont en base, interchangeables).
- Production : lecture seule, agrégats et identifiants seulement, jamais un texte ; toute sonde jouée
  d'abord en dev. Jamais afficher une ligne d'un `.env` vivant.
- **Un seul déploiement, global, une fois tous les lots finalisés : d'abord en DEV (répétition, DG1),
  puis en production (DG2)** (décision du propriétaire, 18/12, 22 h 03). Aucun déploiement entre les lots.
- **Au déploiement, l'agent lance lui-même toutes les mises à jour de données** (DG1 en dev, DG2 en
  production), pour que l'existant profite pleinement de ce qui a été livré (consigne du propriétaire,
  18/12, 21 h 49) : chacune est annoncée avant (ce qu'elle fait, combien de lignes ou de documents,
  coût), répétée en dev, exécutée dans `lia-api-prod` par le chemin du skill `lia-deploy-prod` (jamais
  par le harnais de lecture seule), puis prouvée par une lecture seule.

**Fonctionnel (arbitré par le propriétaire)**
- Seuil cosinus 0,62 inchangé. Modèle d'embedding inchangé. Cohere écarté.
- Le plancher sur le verdict JEV est accepté : c'est le seul cas où un verdict JEV écarte un passage.
- Un nouvel usage JEV est livré éteint, en observation d'abord ; l'application vient sur décision.
- Toute fonctionnalité visible a sa phrase de FAQ dans les six langues (en, fr, de, es, it, zh).

**Technique**
- ADR-304 : aucune session ni transaction ouverte pendant un appel réseau ou un travail CPU long ;
  découpage en mots dans `asyncio.to_thread`.
- ADR-317 : journaux de faits (comptes, durées, codes, identifiants), jamais un texte de passage, une
  question, un expéditeur ou un nom de fichier.
- Constantes dans `apps/api/src/core/constants.py` ; une valeur réglable par l'opérateur va aussi dans
  `Settings`, les gabarits `.env*.example` et les quatre `.env` vivants (`.env`, `.env.prod`,
  `.env.demo-instance`, `.env.demo-instance.prod`).
- Fichiers de tests neufs ajoutés à `TYPED_TESTS` (`Taskfile.yml`) ; un fichier supprimé en sort.
- 600 lignes logiques au plus par fichier (`scripts/audit/measure_sloc.py`) : extraire un module plutôt
  que grossir `retrieval.py` ou `repository.py`.
- Une migration suit le skill `lia-migration` ; un amendement d'ADR suit le skill `lia-adr` ; les six
  langues suivent le skill `lia-i18n` ; un usage JEV suit le skill `lia-jev`.

## Points d'attention

Les cinq situations qu'une personne rencontrera et que les tests doivent tenir (chaque ligne a son test
dans la tâche qui possède le code) :

1. Une question faite de mots courants (« est-ce que c'est bon ? ») : aucun bonus lexical, l'ordre
   sémantique tient, aucune lenteur (T5 `test_a_question_of_common_words_gives_no_bonus`).
2. Une recherche pendant le remplissage qui suit le déploiement : les passages non remplis ne comptent
   ni dans les scores ni dans le périmètre, jamais une erreur (T5
   `test_unfilled_rows_are_neither_scored_nor_counted`).
3. Un petit compte (une quarantaine de passages) : ses mots fréquents gardent leur poids (plancher de
   50) (T5 `test_a_small_scope_keeps_its_frequent_words`).
4. Une personne au plafond de dépense pendant l'observation JEV : aucun appel, aucune erreur, recherche
   inchangée (T19 `test_a_person_at_the_ceiling_is_not_asked`).
5. Une question en chinois : les bigrammes se rencontrent des deux côtés (T5
   `test_a_chinese_question_meets_its_passage`).

## Ordre, portes et estimation

Tous les lots sont finalisés dans l'arbre de travail et prouvés en dev, puis un déploiement global
(décision du propriétaire, 18/12, 22 h 03).

| Étape | Contenu | Porte d'entrée | Estimation |
|---|---|---|---|
| Lots, dans l'ordre | 1a, 2, 4, 1b, 5a, 3 (T1 à T22) — chacun vert en dev et revu à froid | feu vert du propriétaire sur ce plan | 1a ≈ 4 h, 2 ≈ 2 h, 4 ≈ 2 h 30, 1b ≈ 1 h, 5a ≈ 1 h 30, 3 ≈ 7 h |
| DG1 | déploiement global en DEV : répétition chronométrée de toutes les mises à jour de données, contrôles de bout en bout | tous ces lots finis ; fichiers neufs indexés par le propriétaire | ≈ 1 h 30 |
| DG2 | déploiement global en production, mises à jour des données et contrôles, lancés par l'agent ; l'observation JEV démarre | DG1 vert ; feu vert du propriétaire | ≈ 1 h |
| T23 | bascule de l'observation à l'application, depuis l'administration (sans code ni déploiement) | compteur « OK » sur l'écran JEV, décision du propriétaire | ≈ 30 min |
| T24 | retrait de l'observation provisoire | part avec le déploiement suivant | ≈ 1 h |
| T25 | lot 5b, facultatif | — | ≈ 1 h |

Total ≈ 21 h jusqu'à la bascule (T24 et T25 non compris). Ce qui allonge le calendrier sans être du
temps de travail : les validations, l'indexation des fichiers, le déploiement et l'observation (7 jours,
ou moins si 120 recherches sont observées avant).

Le déploiement global emporte tout l'arbre de travail, donc aussi les chantiers d'autres sessions (JEV
1.16 notamment, avec ses propres conditions avant déploiement) : les lire avant DG1. Un retour arrière
après le déploiement passe par la descente des migrations avant de remettre l'image précédente.

---

## Carte des fichiers

**Lot 1a.** Neufs : `apps/api/src/domains/rag_spaces/lexical_terms.py`, `lexical_fill.py`, la migration
`apps/api/alembic/versions/2026_12_..-<rev>_rag_chunk_lexemes.py` ; tests
`tests/unit/domains/rag_spaces/test_lexical_terms.py`,
`tests/integration/domains/rag_spaces/test_lexical_column.py`, `test_lexical_fill.py`,
`test_lexical_search.py`. Réécrit : `domains/rag_spaces/lexical.py`. Modifiés :
`domains/rag_spaces/{models,repository,retrieval,corpus_revision}.py`,
`infrastructure/scheduler/rag_maintenance.py`, `core/constants.py`, `core/config/agents.py`,
`infrastructure/observability/metrics.py`, `apps/api/requirements.txt` et les deux lockfiles,
`apps/api/pyproject.toml`, `Taskfile.yml`, tests `tests/unit/domains/rag_spaces/{retrieval_harness,
test_retrieval,test_retrieval_system,test_retrieval_fusion}.py`,
`tests/unit/infrastructure/scheduler/test_rag_maintenance.py`,
`infrastructure/observability/grafana/dashboards/14-registry-checkpoints.json`, gabarits `.env.example`,
`.env.prod.example` et les quatre `.env` vivants, `docs/technical/{HYBRID_SEARCH,METRICS_REFERENCE}.md`,
`docs/guides/GUIDE_RAG_SPACES.md`, `docs/GETTING_STARTED.md`, `docs/architecture/ADR-242-*.md`,
`docs/architecture/ADR_INDEX.md` et les cartes vivantes si `lia-adr` le demande, FAQ six langues.
Supprimés : `apps/api/src/infrastructure/store/` (paquet entier), `tests/unit/infrastructure/store/`,
`tests/integration/domains/rag_spaces/test_bm25_revision_cache.py`, `test_bm25_revision_lifecycle.py`.

**Lot 1b.** Neuve : la migration `..._drop_rag_corpus_revisions.py`. Supprimés :
`domains/rag_spaces/corpus_revision.py`, `tests/helpers/database_contracts.py`,
`tests/integration/domains/rag_spaces/test_corpus_revision_migration.py`. Modifiés :
`infrastructure/database/registry.py`, `domains/users/user_data_map.py`, `tests/conftest.py` (deux
appels), `Taskfile.yml`, `docs/architecture/ADR-242-*.md`, `ADR-150-*.md`.

**Lot 2.** Neufs : `domains/rag_spaces/mail_provenance.py`, tests
`tests/unit/domains/rag_spaces/test_mail_provenance.py`,
`tests/integration/domains/rag_spaces/test_mail_provenance_retrieval.py`. Modifiés :
`domains/rag_spaces/{retrieval,repository}.py`, `prompts/v1/rag_context_format.txt`,
`domains/agents/tools/documents_tools.py`, `docs/architecture/ADR-262-*.md`,
`docs/guides/GUIDE_RAG_SPACES.md`, FAQ six langues.

**Lot 4.** Neufs : `domains/document_ocr/page_tables.py`, `apps/api/scripts/rag/reread_pdf_tables.py`
(et `scripts/rag/__init__.py` s'il manque), tests `tests/unit/domains/document_ocr/test_page_tables.py`,
`tests/integration/domains/rag_spaces/test_reread_pdf_tables.py`. Modifiés : `domains/document_ocr/pages.py`,
`domains/rag_spaces/extraction.py`, `core/constants.py`, `docs/architecture/ADR-400-*.md`,
`docs/guides/GUIDE_RAG_SPACES.md`, FAQ six langues.

**Lot 5a.** Neufs : `apps/api/scripts/rag_bench/` (`__init__.py`, `common.py`, `corpus.py`, `embed.py`,
`pairs.py`, `data/questions_2026_12_18.jsonl`, `data/gold_2026_12_18.json`, `README.md`), test
`tests/unit/scripts/test_rag_bench.py`. Modifiés : `Taskfile.yml` (tâches `rag:bench:*`),
`scripts/jev_practices/experiments/rerank.py` (chemins).

**Lot 3.** Neufs : `domains/rag_spaces/jev_rerank.py`, questions
`prompts/v1/jev_passage_answers_question.json` et `jev_passage_useful_question.json`, tests
`tests/unit/domains/rag_spaces/test_jev_rerank.py`, qualification
`docs/superpowers/qualification/jev-passage-rerank-2026-12/README.md`. Modifiés :
`domains/llm_config/{jev_registry,jev_gates,constants,jev_admin,jev_statistics_repository}.py`,
`domains/system_settings/{models,registry}.py`, `infrastructure/llm/factory.py`,
`domains/agents/prompts/prompt_loader.py`, `core/constants.py`, `domains/rag_spaces/{retrieval,lexical}.py`,
`scripts/jev_practices/requalify_readings.py`, `apps/web/src/types/jev.ts`,
`apps/web/src/lib/jev-families.ts`, `apps/web/src/components/settings/JevUsageRow.tsx` et son test,
`apps/web/e2e/smoke/settings-jev.spec.ts`, locales six langues, `docs/technical/JEV_INTEGRATION.md`,
`docs/architecture/ADR-325-*.md`, `ADR-242-*.md`, `.claude/skills/lia-jev/reference/measured.md`, FAQ six
langues.

**T24 (version suivante).** Une migration (lignes `system_settings` des clés retirées) ; retraits dans les
fichiers du lot 3 qui portent l'usage d'observation et sa fenêtre.

---

## Interfaces partagées (définies une fois, utilisées partout)

```python
# core/constants.py
RAG_LEXICAL_TERM_MAX_CHARS: Final = 100      # au-delà : un blob encodé que personne ne tape
RAG_LEXICAL_RARE_SHARE: Final = 0.05         # un mot rare est dans au plus 5 % du périmètre…
RAG_LEXICAL_RARE_FLOOR: Final = 50           # …et au moins 50 passages (petits comptes)
RAG_LEXICAL_FILL_BATCH_SIZE: Final = 500
RAG_LEXICAL_FILL_BUDGET_SECONDS: Final = 30.0
RAG_LEXICAL_CANDIDATES: Final = 10           # lot 3 : meilleurs passages lexicaux proposés à JEV
JEV_PASSAGE_RERANK_MAX_PASSAGES: Final = 25  # lot 3 : forme mesurée
JEV_OBSERVATION_WINDOW_DAYS: Final = 7       # lot 3 : « OK » après 7 jours d'observation…
JEV_PASSAGE_RERANK_OBSERVED_SEARCHES: Final = 120  # …ou dès 120 recherches observées

# domains/rag_spaces/lexical_terms.py
def tokenize_text(text: str) -> list[str]                 # déplacé tel quel de infrastructure/store
def lexical_terms(text: str) -> tuple[str, ...]           # distincts, triés, ≤ RAG_LEXICAL_TERM_MAX_CHARS
def tsvector_literal(terms: Iterable[str]) -> str         # "'a' 'b'" ; "" pour aucun mot
def tsquery_literal(terms: Iterable[str]) -> str          # "'a' | 'b'" ; ValueError sans mot
def lexeme_literals(texts: Sequence[str]) -> list[str]    # tsvector_literal(lexical_terms(t)) par texte

# domains/rag_spaces/lexical.py
@dataclass(frozen=True, slots=True)
class LexicalScope:
    user_id: UUID | None          # None : espaces système
    space_ids: tuple[UUID, ...]
    model: str
    dimensions: int | None        # posé seulement si le nom du modèle ne désigne pas la génération
@dataclass(frozen=True, slots=True)
class LexicalScores:
    bonuses: dict[UUID, float]    # candidat → score / meilleur score du périmètre, dans (0, 1]
    best: tuple[UUID, ...]        # meilleurs passages lexicaux du périmètre, au plus `keep`
async def score_lexical(
    db: AsyncSession, scope: LexicalScope, query: str, candidate_ids: Collection[UUID], *, keep: int
) -> LexicalScores

# domains/rag_spaces/lexical_fill.py
async def fill_pending_lexemes(*, batch_size: int, budget_seconds: float) -> int   # lignes remplies

# domains/rag_spaces/mail_provenance.py (lot 2)
@dataclass(frozen=True, slots=True)
class MailProvenance:
    sent_at: datetime             # aware, UTC, tel que le fil le stocke
    sender: str | None
def governing_header(passage: str, earlier: Sequence[str]) -> MailProvenance | None

# domains/llm_config/jev_registry.py (lot 3)
@dataclass(frozen=True, slots=True)
class ObservationWindow:
    days: int                     # « OK » après ce nombre de jours depuis la première observation…
    operations: int               # …ou dès ce nombre d'opérations observées
# JevUsageSpec gagne `observation_window: ObservationWindow | None = None` (après KW_ONLY)

# domains/rag_spaces/jev_rerank.py (lot 3)
@dataclass(frozen=True, slots=True)
class RerankCandidate:
    chunk_id: UUID
    text: str
    cosine_rank: int              # 1..15 pour les plus proches, 101.. pour un candidat lexical seul
@dataclass(frozen=True, slots=True)
class RerankReading:
    order: tuple[UUID, ...]       # gardés par le plancher, meilleur d'abord
    floored: tuple[UUID, ...]     # écartés par le plancher
def rerank_state(question: str, candidates: Sequence[RerankCandidate]) -> dict[str, JsonValue]
def rerank_questions(count: int) -> dict[str, NoulQuestion]   # answers_p01.., useful_p01..
def read_rerank(
    attempt: DecisionAttempt, candidates: Sequence[RerankCandidate], usage: JevUsage
) -> RerankReading | None         # None sauf succès avec toutes les réponses
async def rerank_or_observe(
    user_id: UUID, run_id: str | None, question: str,
    candidates: Sequence[RerankCandidate], shipped: Sequence[UUID],
) -> Sequence[UUID]               # l'ordre à servir ; ne lève jamais (une annulation passe)
```

Requêtes SQL de la route lexicale (forme imposée, mesurée ; la forme « une requête, mots joints » prend
plus d'une seconde) :

```sql
-- périmètre P : user_id = :u (ou IS NULL), space_id = ANY(:spaces), embedding_model = :model
--               [ AND vector_dims(embedding) = :dims ]   -- seulement si scope.dimensions
SELECT count(lexemes) FROM rag_chunks WHERE P;                                   -- N
SELECT count(*) FROM (SELECT 1 FROM rag_chunks WHERE P AND lexemes @@ CAST(:q AS tsquery)
                      LIMIT :cap_plus_one) s;                                     -- une par mot
SELECT id, (CASE WHEN lexemes @@ CAST(:q1 AS tsquery) THEN :w1 ELSE 0 END + …) AS score
  FROM rag_chunks WHERE P AND lexemes @@ CAST(:any AS tsquery)
 ORDER BY score DESC, id LIMIT :keep;                                             -- meilleurs
-- même somme pour id = ANY(:candidates) AND lexemes @@ CAST(:any AS tsquery)      -- candidats
```

---

## Lot 1a : recherche lexicale en base

### T1 — Mots indexables

**Fichiers :** créer `apps/api/src/domains/rag_spaces/lexical_terms.py` ; créer
`apps/api/tests/unit/domains/rag_spaces/test_lexical_terms.py` en y déplaçant tous les tests de
`tests/unit/infrastructure/store/test_bm25_index.py` ; modifier `core/constants.py`
(`RAG_LEXICAL_TERM_MAX_CHARS`) et `Taskfile.yml` (`TYPED_TESTS`).

**Interfaces :** produit `tokenize_text`, `lexical_terms`, `tsvector_literal`, `tsquery_literal`,
`lexeme_literals` (voir « Interfaces partagées »).

- [ ] Écrire les tests neufs (les tests déplacés restent inchangés, importés du nouveau module) :
  ```python
  def test_terms_are_distinct_sorted_and_lowercased():
      assert lexical_terms("Le contrat, le CONTRAT et l'avenant") == ("contrat", "et", "l'avenant", "le")
  def test_a_term_longer_than_the_bound_is_left_out():
      kept, dropped = "a" * RAG_LEXICAL_TERM_MAX_CHARS, "b" * (RAG_LEXICAL_TERM_MAX_CHARS + 1)
      assert lexical_terms(f"{kept} {dropped}") == (kept,)
  def test_tsvector_literal_quotes_each_term():
      assert tsvector_literal(["l'avenant", "contrat"]) == "'contrat' 'l''avenant'"
      assert tsvector_literal(["a\\b"]) == "'a\\\\b'"
  def test_tsvector_literal_of_nothing_is_the_empty_vector():
      assert tsvector_literal([]) == ""
  def test_tsquery_literal_is_an_alternative_of_quoted_terms():
      assert tsquery_literal(["l'avenant", "contrat"]) == "'contrat' | 'l''avenant'"
  def test_tsquery_literal_refuses_no_term():
      with pytest.raises(ValueError):
          tsquery_literal([])
  ```
- [ ] Lancer `cd apps/api && .venv/Scripts/pytest tests/unit/domains/rag_spaces/test_lexical_terms.py -q`
  → échec à l'import.
- [ ] Implémenter le module (le découpeur est copié à l'identique, docstring et mesure de 2026-08-22
  comprises ; guillemet simple et barre oblique inverse doublés à l'intérieur des guillemets, comme
  l'exige l'entrée `tsvector` de PostgreSQL). Supprimer `tests/unit/infrastructure/store/test_bm25_index.py`.
- [ ] Relancer → vert ; `task lint:backend` vert.
- [ ] Journal ; fichiers neufs notés.

### T2 — Colonne, index, migration

**Fichiers :** modifier `domains/rag_spaces/models.py` ; créer la migration ; créer
`tests/integration/domains/rag_spaces/test_lexical_column.py`.

**Interfaces :** produit `RAGChunk.lexemes: Mapped[str | None]` (`TSVECTOR`, nullable, commentaire « Words
of the passage for the lexical road, from the application's tokenizer »), et dans `__table_args__` :
`Index("ix_rag_chunks_lexemes", lexemes, postgresql_using="gin")`,
`Index("ix_rag_chunks_lexemes_pending", "id", postgresql_where=lexemes.is_(None))`.

- [ ] Écrire le test d'intégration (sur le modèle des fixtures de
  `tests/integration/domains/rag_spaces/test_retrieval_continuity.py`) :
  ```python
  async def test_a_literal_reads_back_as_the_array_postgresql_would_build(db):
      terms = ("az4471", "contrat", "l'avenant", "谷歌")
      same = await db.scalar(
          text("SELECT CAST(:lit AS tsvector) = array_to_tsvector(CAST(:arr AS text[]))"),
          {"lit": tsvector_literal(terms), "arr": list(terms)},
      )
      assert same is True
  async def test_a_row_without_terms_is_pending_and_a_filled_one_is_not(db, chunk_factory): ...
      # deux passages, lexemes NULL et '' : seul le premier sort de « WHERE lexemes IS NULL »
  ```
- [ ] Lancer `cd apps/api && .venv/Scripts/pytest tests/integration/domains/rag_spaces/test_lexical_column.py -m integration --no-cov -q`
  → échec (colonne absente).
- [ ] Modèle, puis migration par le skill `lia-migration` : tête du moment (commande de l'étape 1 du
  skill), `task db:migrate:create -- "rag chunk lexemes"`, ne garder que les trois opérations
  (`ADD COLUMN lexemes tsvector NULL`, les deux index), `downgrade()` leur inverse exact. Docstring : la
  colonne est remplie par la porte d'écriture et par la maintenance, jamais par la migration (une seule
  transaction pour toutes les migrations ; budget de démarrage de 180 s).
- [ ] Relancer → vert ; `task db:migrate:replay-check` vert ; `docker restart lia-api-dev` puis
  `alembic_version` lu (MCP `postgres-dev`) = la nouvelle révision.
- [ ] Journal (révision, « migration <rev> EN DEV »).

### T3 — Les mots écrits à la création d'un passage (une porte)

**Fichiers :** modifier `domains/rag_spaces/repository.py` (`bulk_create_chunks`) ; étendre
`test_lexical_column.py`.

**Interfaces :** consomme `lexeme_literals` (T1). Produit : `bulk_create_chunks(chunks: list[RAGChunk])
-> int` inchangé en signature ; chaque passage créé porte ses mots (littéraux calculés dans
`asyncio.to_thread`, une fois pour tout le lot).

- [ ] Tests :
  ```python
  async def test_bulk_created_chunks_carry_their_terms(db, chunk_factory):
      await RAGChunkRepository(db).bulk_create_chunks([chunk_factory(content="Le contrat AZ4471")])
      found = await db.scalar(text("SELECT count(*) FROM rag_chunks WHERE lexemes @@ CAST(:q AS tsquery)"),
                              {"q": tsquery_literal(["az4471"])})
      assert found == 1
  async def test_a_chunk_without_a_word_gets_an_empty_vector_not_null(db, chunk_factory):
      # content="?! …" → lexemes IS NOT NULL et = ''::tsvector
  ```
- [ ] Lancer → échec ; implémenter ; relancer → vert.
- [ ] Vérifier qu'aucun autre chemin ne crée de passage : `rg -n "RAGChunk\(" apps/api/src` ne montre que
  `processing.py` et `system_indexer.py`, tous deux par `bulk_create_chunks`.
- [ ] Journal.

### T4 — Remplissage des passages existants par la maintenance

**Fichiers :** créer `domains/rag_spaces/lexical_fill.py`,
`tests/integration/domains/rag_spaces/test_lexical_fill.py` ; modifier
`infrastructure/scheduler/rag_maintenance.py`, `core/constants.py`,
`tests/unit/infrastructure/scheduler/test_rag_maintenance.py`.

**Interfaces :** consomme `lexeme_literals` (T1). Produit `fill_pending_lexemes(*, batch_size: int,
budget_seconds: float) -> int`.

Fonctionnement (non déterminé par la signature) : boucle de lots ; une session courte lit
`SELECT id, content FROM rag_chunks WHERE lexemes IS NULL ORDER BY id LIMIT :batch` (index partiel) ;
les littéraux sont calculés dans un thread hors session ; une seconde session courte écrit
`UPDATE rag_chunks AS c SET lexemes = CAST(v.lexemes AS tsvector) FROM unnest(CAST(:ids AS uuid[]),
CAST(:literals AS text[])) AS v(id, lexemes) WHERE c.id = v.id AND c.lexemes IS NULL`. Arrêt quand une
lecture ne rend rien ou que le budget est dépensé (vérifié après chaque lot, donc au moins un lot).
Journal `rag_lexemes_filled` (filled, batches, duration_ms) seulement si au moins une ligne.

- [ ] Tests d'intégration :
  ```python
  async def test_fills_every_pending_row_by_batches(pending_rows):   # 1 203 lignes NULL
      assert await fill_pending_lexemes(batch_size=500, budget_seconds=60) == 1203
      assert await count_pending() == 0
  async def test_a_second_pass_finds_nothing(pending_rows):
      await fill_pending_lexemes(batch_size=500, budget_seconds=60)
      assert await fill_pending_lexemes(batch_size=500, budget_seconds=60) == 0
  async def test_a_spent_budget_stops_after_one_batch(pending_rows):
      assert await fill_pending_lexemes(batch_size=500, budget_seconds=0) == 500
  async def test_a_row_deleted_or_filled_meanwhile_is_left_alone(pending_rows): ...
      # supprimer une ligne et en remplir une autre entre la lecture et l'écriture (point de couture
      # interne `_write_batch`) : 2 lignes non écrites, aucune erreur
  ```
- [ ] Tests unitaires de la maintenance (adapter le fixture `tick`) :
  ```python
  assert tick.order == ["cleanup", "fill", "reaper", "reconcile"]
  tick.fill.assert_awaited_once_with(batch_size=RAG_LEXICAL_FILL_BATCH_SIZE,
                                     budget_seconds=RAG_LEXICAL_FILL_BUDGET_SECONDS)
  # RAG éteint : cleanup ET fill attendus (donnée stockée, pas un travail neuf), reaper et reconcile non
  # fill qui lève : reaper et reconcile tournent, aucune exception ne sort
  ```
- [ ] Lancer → échec ; implémenter (la moitié « fill » placée après le nettoyage, AVANT le test
  `rag_spaces_enabled`, best-effort, `logger.exception("rag_lexemes_fill_failed")`) ; relancer → vert.
- [ ] Mesure en dev (agrégats seulement, MCP `postgres-dev`) : laisser passer une maintenance ;
  consigner lignes remplies par seconde, `pg_relation_size` du tas, de l'index vectoriel et du GIN avant
  et après, durée du VACUUM suivant. Attendu : l'index vectoriel ne grossit pas (§5 de l'analyse) ; s'il
  grossit, s'arrêter et présenter la limite.
- [ ] Journal.

### T5 — Recherche lexicale dans l'instantané

**Fichiers :** réécrire `domains/rag_spaces/lexical.py` ; modifier `core/constants.py`
(`RAG_LEXICAL_RARE_SHARE`, `RAG_LEXICAL_RARE_FLOOR`) ; créer
`tests/integration/domains/rag_spaces/test_lexical_search.py`.

**Interfaces :** consomme `lexical_terms`, `tsquery_literal` (T1), la colonne (T2). Produit
`LexicalScope`, `LexicalScores`, `score_lexical` (voir « Interfaces partagées » et les requêtes imposées).

Calcul (non déterminé par la signature) : mots = `lexical_terms(query)` ; aucun → `LexicalScores({}, ())`
sans requête. N = `count(lexemes)` du périmètre ; plafond = `max(ceil(N × RAG_LEXICAL_RARE_SHARE),
RAG_LEXICAL_RARE_FLOOR)` ; df d'un mot = comptage plafonné à plafond + 1 ; rare si `1 ≤ df ≤ plafond` ;
poids `ln((N − df + 0.5) / (df + 0.5) + 1)` ; aucun mot rare → `LexicalScores({}, ())` ; score = somme
des poids des mots rares présents ; `bonuses` = score / meilleur score du périmètre (le premier des
meilleurs, `keep ≥ 1`) pour les candidats qui ont au moins un mot rare.

- [ ] Tests d'intégration (corpus semé dans le test, vecteurs quelconques de petite dimension) :
  ```python
  async def test_another_account_is_never_read(two_accounts): ...
      # même mot rare chez A et B : seuls les passages de A sortent ; df compté chez A seulement
  async def test_a_word_beyond_the_cap_gives_nothing_and_one_at_the_cap_counts(scope_of_2000): ...
      # plafond = 100 : un mot dans 101 passages ne pèse rien, un mot dans 100 pèse
  async def test_a_small_scope_keeps_its_frequent_words(scope_of_40): ...
      # un mot présent dans 30 passages sur 40 garde un poids (> 0)
  async def test_two_rare_words_outrank_one_and_ties_follow_the_id(scope): ...
  async def test_bonuses_are_relative_to_the_best_of_the_scope(scope): ...
      # le meilleur vaut 1.0 ; un candidat sans mot rare est absent de bonuses
  async def test_unfilled_rows_are_neither_scored_nor_counted(scope_with_nulls): ...
  async def test_a_question_of_common_words_gives_no_bonus(scope): ...
  async def test_the_dimension_filter_separates_two_generations_of_one_model(scope_768_and_1536): ...
  async def test_a_chinese_question_meets_its_passage(scope): ...      # « 谷歌日历 » / « 如何连接我的谷歌日历 »
  async def test_an_apostrophe_word_meets_its_passage(scope): ...      # « l'avenant »
  async def test_system_spaces_are_their_own_scope(system_scope): ...  # user_id None
  ```
- [ ] Lancer → échec ; implémenter ; relancer → vert.
- [ ] Journal.

### T6 — La recherche branchée sur la route en base

**Fichiers :** modifier `domains/rag_spaces/retrieval.py` (extraire un module si le plafond de 600
lignes logiques l'exige) ; adapter `tests/unit/domains/rag_spaces/{retrieval_harness,test_retrieval,
test_retrieval_system,test_retrieval_fusion}.py` ; les tests d'intégration de `rag_spaces` restent verts.

**Interfaces :** consomme `LexicalScope`, `score_lexical` (T5). Produit : `retrieve_rag_context(...)`
inchangé ; `_ReadSpace` gagne `stored: tuple[EmbeddingGeneration, ...]` (toutes les générations
stockées de l'espace, lues dans le même instantané) ; `dimension_is_ambiguous(stored:
Sequence[EmbeddingGeneration], generation: EmbeddingGeneration) -> bool`.

Changements : dans `_consistent_search`, après les candidats sémantiques d'une génération, `score_lexical`
dans la MÊME session, sous `async with db.begin_nested()` ; une exception y donne des bonus vides et
`logger.warning("rag_lexical_scoring_failed", error_type=…)`. `_score_candidates` devient pur (prend les
bonus). Disparaissent : `read_corpus_revisions`, `CorpusChangedError`, `score_lexical_snapshot`. En 1a,
`keep=1`. `rag_retrieval_complete` gagne `embed_ms`, `database_ms`, `lexical_ms` (entiers).

- [ ] Tests unitaires :
  ```python
  def test_a_dimension_is_ambiguous_only_when_one_model_holds_two():
      assert dimension_is_ambiguous((G("m", 768), G("m", 1536)), G("m", 1536)) is True
      assert dimension_is_ambiguous((G("m", 1536), G("n", 768)), G("m", 1536)) is False
  async def test_a_lexical_failure_keeps_the_semantic_results(harness): ...
      # score_lexical lève RuntimeError → mêmes passages qu'avec des bonus vides, événement journalisé
      # avec error_type="RuntimeError" et rien d'autre
  async def test_the_fusion_formula_is_unchanged(harness): ...       # cos + poids × bonus, arrondi 4
  async def test_the_retrieval_log_carries_its_stage_durations(harness): ...
  ```
- [ ] Test d'intégration (dans `test_lexical_search.py`) : deux passages au même vecteur, un seul porte
  le mot rare de la question → il sort premier ; avec leurs mots NULL → ordre sémantique, aucune erreur.
- [ ] Lancer → échec ; implémenter ; relancer → vert ; `task lint:backend` vert.
- [ ] Journal.

### T7 — Retrait de l'index en mémoire, du réglage, de la dépendance, des métriques

**Fichiers :** voir « Carte des fichiers », lot 1a, Supprimés et la seconde moitié des Modifiés.

- [ ] Supprimer `apps/api/src/infrastructure/store/`, `tests/unit/infrastructure/store/`,
  `test_bm25_revision_cache.py`, `test_bm25_revision_lifecycle.py` (une opération : arbre partagé).
- [ ] `corpus_revision.py` : ne garder que le modèle `RAGCorpusRevision`, docstring : gardé jusqu'au
  lot 1b pour qu'un retour à l'image précédente trouve sa table à jour.
- [ ] Retirer `memory_bm25_cache_max_users` (`core/config/agents.py`) et `MEMORY_BM25_CACHE_MAX_USERS_DEFAULT`
  (`core/constants.py`) ; retirer la clé des gabarits `.env*.example` qui la portent et des quatre `.env`
  vivants (chercher par le NOM de clé, n'afficher aucune ligne) ; `docs/GETTING_STARTED.md`.
- [ ] Retirer les trois métriques `memory_bm25_*` (`metrics.py`), leurs panneaux et leur rangée
  (`14-registry-checkpoints.json`, puis `task dashboards:fix`), leurs lignes de `METRICS_REFERENCE.md`.
- [ ] Retirer `rank-bm25` de `requirements.txt`, puis `task deps:lock` ; retirer `"rank_bm25.*"` de
  l'override MyPy de `pyproject.toml`.
- [ ] `Taskfile.yml` `TYPED_TESTS` : retirer les fichiers supprimés, ajouter les quatre tests neufs.
- [ ] Vérifier : `rg -n "bm25_index|get_bm25_manager|BM25IndexManager|rank_bm25|memory_bm25|score_lexical_snapshot|read_corpus_revisions" apps/api/src apps/api/tests`
  → aucune ligne ; `task lint` vert (ratchet des métriques, parité des gabarits, lockfiles, docs).
- [ ] Journal.

### T8 — Documentation, FAQ, mesures en dev, portes, revue

- [ ] ADR-242 : amendement daté (route lexicale en base, coupure des mots courants avec son plancher,
  remplissage par la maintenance, lecture dans l'instantané sous point de sauvegarde, prédicat de
  dimension conditionnel, table des révisions retirée au lot 1b) par le skill `lia-adr`.
- [ ] `docs/technical/HYBRID_SEARCH.md`, `docs/guides/GUIDE_RAG_SPACES.md` : la route lexicale décrite
  telle qu'elle est.
- [ ] FAQ `faq.sections.rag_spaces.questions.q5.answer`, six langues (skill `lia-i18n`) : « BM25 breaks
  ties » devient « Les mots rares départagent » — les mots de la question présents dans peu de vos passages
  ajoutent un bonus borné ; le reste du texte est inchangé.
- [ ] Mesures en dev, compte de preuve : cinq recherches réelles par le chat ; `rag_retrieval_complete`
  montre `database_ms` et `lexical_ms` ; `EXPLAIN (ANALYZE, BUFFERS)` des comptages et du classement sur
  le plus grand périmètre de dev (MCP `postgres-dev`, agrégats) : index GIN utilisé pour un mot rare,
  aucune lecture du TOAST des vecteurs. Consigner les chiffres.
- [ ] Portes : `task lint` ; `task test:backend:unit:fast` (en arrière-plan, ~10 min) ; intégration
  `cd apps/api && .venv/Scripts/pytest tests/integration/domains/rag_spaces -m integration --no-cov -q` ;
  `task db:migrate:replay-check`.
- [ ] Revue adversariale à froid de chaque fichier touché ; liste des fichiers neufs à indexer remise au
  propriétaire.

---

## Lot 2 : date et expéditeur d'un passage de mail

### T9 — Provenance d'un passage (fonction pure)

**Fichiers :** créer `domains/rag_spaces/mail_provenance.py`,
`tests/unit/domains/rag_spaces/test_mail_provenance.py`.

**Interfaces :** produit `MailProvenance`, `governing_header(passage, earlier)` ; `earlier` = les passages
antérieurs du document qui portent un en-tête, dans l'ordre du document (le plus proche en dernier).

Règle (non déterminée par la signature) : l'en-tête est une ligne de la forme stricte écrite par
`mail_render._render_message` : `^## (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}[+-]\d{2}:\d{2})(?: (.+))?$`
(multiligne). Si le passage commence par un en-tête, c'est le sien. Sinon, remonter `earlier` du plus
proche au plus lointain et, dans chacun, ses en-têtes du dernier au premier : le premier dont la ligne
n'est PAS dans le passage (recouvrement de 200 caractères) gouverne son premier caractère. Rien trouvé
→ le premier en-tête du passage s'il en a un (passage d'ouverture : titre puis premier message), sinon
`None`.

- [ ] Tests :
  ```python
  @pytest.mark.parametrize("seed", range(12))
  def test_every_passage_of_a_rendered_thread_gets_the_header_of_its_first_character(seed):
      # oracle : fil synthétique (3 à 12 messages, corps de 50 à 2 500 caractères, un expéditeur vide,
      # un message sans date) rendu par mail_render.render_thread, découpé par
      # processing._split_into_passages ; vérité = dernier en-tête dont le DÉCALAGE dans le texte complet
      # précède le début du passage ; governing_header doit être d'accord pour chaque passage
  def test_a_markdown_heading_in_a_body_is_not_a_header(): ...            # « ## Agenda »
  def test_a_body_line_imitating_a_header_is_read_as_one(): ...           # comportement documenté
  def test_a_sender_less_header_gives_no_sender(): ...
  ```
- [ ] Lancer → échec ; implémenter ; relancer → vert.
- [ ] Journal.

### T10 — Provenance lue dans l'instantané et portée par l'étiquette

**Fichiers :** modifier `domains/rag_spaces/retrieval.py`, `repository.py`,
`prompts/v1/rag_context_format.txt`, `domains/agents/tools/documents_tools.py` ; créer
`tests/integration/domains/rag_spaces/test_mail_provenance_retrieval.py` ; étendre `test_retrieval.py`.

**Interfaces :** consomme `governing_header` (T9). Produit `RAGRetrievedChunk.provenance: MailProvenance |
None = None` ; `RAGChunkRepository.header_passages(document_ids: Sequence[UUID], embedding_model: str)
-> dict[UUID, list[tuple[int, str]]]` (passages dont le texte porte un en-tête, filtre
`content ~ '(^|\n)## [0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}[+-][0-9]{2}:[0-9]{2}'`, ordonnés par
`chunk_index`) ; clés `chunk_message|Message sent {sent_at} by {sender}` et
`chunk_message_unsigned|Message sent {sent_at}` ; `sent_at` écrit `isoformat(timespec="minutes")` en UTC.

Dans `_consistent_search`, même instantané : une requête pour les documents de type `mail` parmi les
candidats, une pour leurs passages à en-tête ; provenance calculée pour chaque candidat de ces documents.
`rag_retrieval_complete` gagne `mail_candidates` et `mail_labelled` (des comptes, rien d'autre) : la
preuve de DG2 en production.

- [ ] Tests :
  ```python
  def test_the_label_carries_the_message_line_when_known(): ...    # to_prompt_context, ligne sous Source
  def test_the_budget_counts_the_message_line(): ...               # truncate_to_token_budget
  async def test_a_passage_of_the_third_message_is_labelled_with_it(indexed_thread): ...
  async def test_a_document_that_is_not_mail_gets_no_provenance(indexed_upload_with_same_heading): ...
  async def test_the_tool_publishes_sent_at_and_sender(tool_harness): ...
  async def test_the_retrieval_log_counts_mail_candidates_and_labels(harness): ...
  ```
- [ ] Lancer → échec ; implémenter ; relancer → vert ; `task lint:backend` vert.
- [ ] Journal.

### T11 — Documentation, FAQ, portes, revue

- [ ] ADR-262 : amendement (l'étiquette lue par le modèle porte la date et l'expéditeur du message ; le
  nom affiché reste le sujet ; un en-tête imité dans un corps a la confiance du passage).
- [ ] `GUIDE_RAG_SPACES.md` (source mail) ; FAQ `q11` six langues : une phrase — LIA sait de qui vient
  chaque passage d'un fil suivi et quand il a été envoyé.
- [ ] Portes (comme T8) ; revue à froid ; fichiers neufs notés.

---

## Lot 4 : tableaux des PDF

### T12 — Lecture d'une page avec ses tableaux (fonction pure)

**Fichiers :** créer `domains/document_ocr/page_tables.py`, `tests/unit/domains/document_ocr/test_page_tables.py` ;
modifier `core/constants.py` (`PDF_TABLE_MIN_ROWS = 2`, `PDF_TABLE_MIN_COLUMNS = 2`,
`PDF_TABLE_MIN_FILLED_SHARE = 0.5`, `PDF_TABLE_MIN_DRAWING_ITEMS = 4` provisoire, valeur définitive
fixée en T14).

**Interfaces :** produit `page_text(page: Any) -> str`.

Règle : `import pymupdf` dans la fonction puis `pymupdf.no_recommend_layout()` (sinon une ligne sur la
sortie standard) ; si les tracés vectoriels de la page (`page.get_cdrawings()`, éléments ligne et
rectangle) sont moins de `PDF_TABLE_MIN_DRAWING_ITEMS` → `page.get_text()` ; sinon `page.find_tables()`,
tableaux plausibles gardés ; blocs `page.get_text("blocks", sort=True)` ; un bloc inclus dans le cadre
d'un tableau gardé est remplacé, au premier bloc de ce tableau, par `table.to_markdown()` ; si un mot de
`page.get_text()` y manque (compté avec ses répétitions) → `page.get_text()`.

- [ ] Tests (PDF synthétiques construits dans le test avec PyMuPDF, aucun fichier versionné) :
  ```python
  def test_a_ruled_table_reads_as_markdown_rows(): ...           # 4 × 3 → lignes « | a | b | c | »
  def test_a_thirteen_row_invoice_keeps_every_row(): ...
  def test_a_borderless_table_reads_as_before(): ...            # limite dite : get_text()
  def test_a_framed_paragraph_two_columns_and_a_form_read_as_before(): ...
  def test_no_word_is_ever_lost(): ...                          # sur les six documents
  def test_nothing_is_printed(capsys): ...
  def test_a_text_page_skips_the_table_finder(monkeypatch): ...  # find_tables jamais appelé
  ```
- [ ] Lancer → échec ; implémenter ; relancer → vert.
- [ ] Journal.

### T13 — Les deux lecteurs lisent la même page

**Fichiers :** modifier `domains/document_ocr/pages.py` (`pdf_pages` : la décision « scan » garde
`page.get_text()`, le texte gardé vient de `page_text`), `domains/rag_spaces/extraction.py`
(`extract_text_pdf` lit par `page_text`).

- [ ] Test : un PDF à tableau lu par `read_document_bytes` (OCR éteint) et par `extract_text_from_bytes`
  donne les lignes Markdown dans les deux cas ; les suites `tests/unit/domains/rag_spaces/test_document_reading.py`,
  `test_bytes_text.py` et celles de `document_ocr` restent vertes.
- [ ] Lancer → échec ; implémenter ; relancer → vert.
- [ ] Journal.

### T14 — PDF déjà indexés : outil de relecture, vérification sur les PDF réels, documentation

**Fichiers :** créer `apps/api/scripts/rag/reread_pdf_tables.py`,
`tests/integration/domains/rag_spaces/test_reread_pdf_tables.py` ; documentation ci-dessous.

**Interfaces :** consomme `page_text` (T12) et `RAGJobsRepository.requeue_documents_for_reindex(
document_ids, *, include_errors=False)` (existant : `READY` → `PENDING` en une transaction ; la reprise
`rag_job_reaper` relit ensuite chaque document par `process_document`, ses passages échangés
atomiquement, sans reconstruction de génération). Produit la commande
`python -m scripts.rag.reread_pdf_tables [--apply]` (sans `--apply` : compte rendu seul).

Sélection : documents `application/pdf`, `status = ready`, `ocr_pages = 0` (un PDF lu par OCR réutilise
ses passages stockés : rien à gagner), original présent (`stored_file_path`), et au moins une page dont
`page_text` diffère de `page.get_text()`. Fichiers lus dans un thread, aucun appel payant. Compte rendu :
documents retenus, pages à tableau, passages actuels de ces documents, coût d'embedding estimé au tarif
du modèle d'embedding en base ; des comptes, jamais un nom de fichier. La dépense de la relecture est
comptée au propriétaire de chaque document, comme pour la réindexation existante.

- [ ] Tests d'intégration :
  ```python
  async def test_only_native_pdfs_whose_reading_changes_are_selected(seeded_documents): ...
      # retenu : un PDF à tableau ; écartés : PDF sans tableau, PDF lu par OCR, PDF sans original,
      # fil de mail, document en erreur
  async def test_without_apply_nothing_changes(seeded_documents): ...
  async def test_apply_requeues_exactly_the_selection(seeded_documents): ...      # statut PENDING
  async def test_a_requeued_document_is_read_again_with_its_tables(seeded_documents): ...
      # process_document sur le document remis en file : ses passages portent des lignes « | … | » ;
      # ses anciens passages servent jusqu'à l'échange (aucun instant sans passage)
  ```
- [ ] Lancer → échec ; implémenter ; relancer → vert.
- [ ] Rejouer en dev puis en production (lecture seule, agrégats, harnais habituel ; sonde jouée d'abord
  en dev) le recensement des PDF avec le contrôle préalable : fixer `PDF_TABLE_MIN_DRAWING_ITEMS` à la
  plus grande valeur qui laisse passer les 97 pages à tableau ; consigner mots conservés et durée par page.
- [ ] En dev : `--apply` sur les PDF de dev ; chaque document revient à `ready`, lignes de tableau
  présentes dans ses passages.
- [ ] ADR-400 : amendement ; `GUIDE_RAG_SPACES.md` (formats) ; FAQ `q3` six langues (les tableaux des
  PDF sont lus comme des tableaux).
- [ ] Portes (comme T8) ; revue à froid ; fichiers neufs notés.

---

## Lot 1b : retrait de la table des révisions

### T15 — Migration et nettoyage

**Porte :** lot 1a fini (T8 vert). Les lots 1a et 1b partent dans le même déploiement : un retour
arrière passe de toute façon par la descente des migrations, et celle du 1b recrée la table et ses
déclencheurs.

- [ ] Relire `apps/api/alembic/versions/2026_11_21_2355-b25e4f6a0d93_rag_corpus_revisions.py` : noms
  exacts des déclencheurs, de la fonction et de la table.
- [ ] Test d'intégration : à la tête, ni la table ni un déclencheur `rag_corpus_revision_*` n'existent ;
  insérer et supprimer des passages fonctionne.
- [ ] Migration (skill `lia-migration`) : `upgrade()` retire déclencheurs, fonction, table ;
  `downgrade()` les recrée comme la migration d'origine.
- [ ] Supprimer le modèle et `corpus_revision.py`, l'entrée de `registry.py`, la règle de
  `user_data_map.py`, `tests/helpers/database_contracts.py` et ses deux appels dans `tests/conftest.py`,
  `test_corpus_revision_migration.py` ; `TYPED_TESTS`.
- [ ] Portes : `task db:migrate:replay-check`, intégration `rag_spaces`, `test_user_data_map_guard`,
  `task lint` ; ADR-242 et ADR-150 : une ligne d'amendement chacun ; revue à froid ; journal.

---

## Lot 5a : banc rejouable dans le dépôt

### T16 — Corpus, embeddings, couples question-passage

**Fichiers :** voir « Carte des fichiers », lot 5a. Source : `apps/api/.tmp/rag-bench/`
(`build_corpus.py`, `embed.py`, `prepare.py`, `retrieve.py`, `common.py`) et la sauvegarde hors dépôt.

- [ ] Figer les questions et le jeu de vérité du 18/12 en données du dépôt (documentation publique
  seulement) ; le corpus se reconstruit depuis la documentation au commit `013cc1e5d` (`git archive`).
- [ ] Scripts typés et lintés, journaux structlog ; toute étape payante exige `--ceiling-usd` et tient
  un registre de dépense ; les données vont sous `apps/api/.tmp/rag-bench/data/`.
- [ ] Tâches `rag:bench:corpus`, `rag:bench:embed`, `rag:bench:pairs` dans `Taskfile.yml` ;
  `experiments/rerank.py` lit les couples produits.
- [ ] Test unitaire des parties pures (découpage, correspondance de vérité, construction des couples sur
  données factices) ; `task lint` vert ; journal.

---

## Lot 3 : reclassement JEV — observation, puis application, deux interrupteurs

**Porte :** JEV 1.16 actif en dev (fait le 18/12 par une autre session ; il part avec le déploiement
global) ; lots 1a et 5a finis. Avant de commencer : skill `lia-jev` (étapes 1 à 3) et relecture de
`.claude/skills/lia-jev/reference/lia-map.md` (liste de contrôle, point 9 : lecteur pur et banc de
requalification).

Option B du propriétaire (18/12, 22 h 16) : deux usages, chacun son interrupteur. L'observation compare
sans rien changer ; l'application reclasse. Le propriétaire passe de l'une à l'autre depuis
l'administration, sans redéploiement. L'observation est provisoire : sur l'écran JEV, un compteur de
jours dit « OK » après 7 jours d'observation ou dès 120 recherches observées ; elle est retirée après la
décision (T25).

### T17 — Deux usages déclarés, éteints, et la fenêtre d'observation

**Fichiers :** `domains/llm_config/{jev_registry,jev_gates,constants}.py`,
`domains/system_settings/{models,registry}.py`, `infrastructure/llm/factory.py`, `core/constants.py`.

**Interfaces :** produit
- `JevUsage.PASSAGE_RERANK_OBSERVATION = "passage_rerank_observation"` : interrupteur
  `JEV_PASSAGE_RERANK_OBSERVATION_ENABLED`, seuils `JEV_PASSAGE_RERANK_OBSERVATION_THRESHOLDS`,
  `concluded_outcomes=frozenset({"observed"})`, `observes=True`,
  `observation_window=ObservationWindow(days=JEV_OBSERVATION_WINDOW_DAYS,
  operations=JEV_PASSAGE_RERANK_OBSERVED_SEARCHES)`.
- `JevUsage.PASSAGE_RERANK = "passage_rerank"` : interrupteur `JEV_PASSAGE_RERANK_ENABLED`, seuils
  `JEV_PASSAGE_RERANK_THRESHOLDS`, `concluded_outcomes=frozenset({"reranked"})`.
- `@dataclass(frozen=True, slots=True) class ObservationWindow: days: int; operations: int` et le champ
  `JevUsageSpec.observation_window: ObservationWindow | None = None` (après `KW_ONLY`).
- Constantes `JEV_OBSERVATION_WINDOW_DAYS = 7` et `JEV_PASSAGE_RERANK_OBSERVED_SEARCHES = 120` (le volume
  de 7 jours mesuré en production le 18/12).
- Une porte `useful` par usage : `JevGate("useful", GateKind.PROBABILITY, Decimal("0.30"),
  Decimal("0.00"), Decimal("1.00"), GateScope.EACH, r"useful_p\d+", compared=…)`, `compared=True` pour
  l'observation, `False` pour l'application (un échec n'y laisse aucune réponse à comparer) ;
  commentaire qui cite les mesures (§5 de l'analyse : 0,55 plus bas d'un bon passage, mouvement p95
  0,11, hors sujet 0,59 à 0,30).
- Créneau : un seul, `jev_passage_rerank`, partagé par les deux usages si `assert_jev_registry_complete`
  et `test_jev_registry.py` l'admettent (même modèle, même lignée de seuils) ; sinon deux créneaux.

- [ ] Tests : les deux gardes de complétude passent ; les deux interrupteurs valent faux par défaut ;
  `test_jev_gates.py` (paire version-seuils) vert ; seul l'usage d'observation déclare une fenêtre.
- [ ] Lancer → échec ; implémenter ; relancer → vert ; journal.

### T18 — Questions et lecteur pur

**Fichiers :** `prompts/v1/jev_passage_answers_question.json`, `jev_passage_useful_question.json`,
`domains/agents/prompts/prompt_loader.py` (`PromptName`), `domains/rag_spaces/jev_rerank.py` (partie pure),
`tests/unit/domains/rag_spaces/test_jev_rerank.py`.

**Interfaces :** produit `RerankCandidate`, `RerankReading`, `rerank_state`, `rerank_questions`,
`read_rerank` (voir « Interfaces partagées »), commun aux deux usages. Formulation : celle de
`experiments/rerank.py::_batch_trial`, mot pour mot (`passages.pNN`, règle de contenu non fiable, règle
« juger le passage nommé seul »). Tri : `answers + useful` décroissant, puis `cosine_rank` croissant ;
plancher : `gate_passes(attempt.thresholds, usage, "useful", useful)`.

- [ ] Tests :
  ```python
  def test_the_reading_orders_by_the_sum_then_by_cosine_rank(): ...
  def test_the_floor_leaves_out_a_passage_below_it(): ...         # seuil lu dans attempt.thresholds
  def test_a_partial_answer_reads_as_none(): ...                  # une clé manquante → None
  def test_identical_texts_are_asked_once(): ...                  # rerank_state dédoublonne
  def test_no_more_than_the_measured_number_of_passages(): ...    # JEV_PASSAGE_RERANK_MAX_PASSAGES
  ```
- [ ] Lancer → échec ; implémenter ; relancer → vert ; journal.

### T19 — Branchement : application en ligne, observation en arrière-plan

**Fichiers :** `domains/rag_spaces/jev_rerank.py` (`rerank_or_observe`), `domains/rag_spaces/retrieval.py`,
`tests/unit/domains/rag_spaces/test_jev_rerank.py`.

**Interfaces :** consomme T17, T18, `score_lexical(..., keep=RAG_LEXICAL_CANDIDATES)` (T5). Produit
`rerank_or_observe` (voir « Interfaces partagées ») : l'ordre à servir.

Fonctionnement : instantanés des deux usages (`load_jev_snapshot`).
- Application demandée : `choose_many_with_jev` en ligne, sur l'identifiant de passe du tour (dépense
  jointe au tour) ; lecture `read_rerank` → ordre JEV avec plancher ; tout le reste (échec, délai,
  `UsageLimitExceededError`, lecture `None`) → ordre livré ; une annulation passe. `record_action` et
  `count_jev_outcome` (`reranked`, ou la cause du retour à l'ordre livré).
- Sinon, observation demandée : la même requête en tâche d'arrière-plan, sur un identifiant de passe
  propre (comptabilité hors tour, attribuée à la personne) ; l'ordre livré est servi sans attendre ;
  plafond → rien, compté `skipped` ; `record_action(..., action="observed",
  target="rag_order_unchanged")` ; pour chaque passage `compare_with_fallback(UnappliedAnswer(
  JevUsage.PASSAGE_RERANK_OBSERVATION, "useful", useful, gardé_par_JEV_dans_ses_cinq),
  dans_les_cinq_livrés)`.
- Sinon : rien, ordre livré, aucune lecture de plus.
- Toujours : jamais en mode système ; les candidats lexicaux et leurs textes ne sont lus que si l'un des
  deux usages est demandé ; journal `rag_rerank_completed` en comptes seulement (mode, candidats,
  gardés par le plancher, premier passage changé, candidats lexicaux gardés), la matière du compte rendu
  de décision.

- [ ] Tests :
  ```python
  async def test_both_switched_off_asks_nothing(): ...
  async def test_application_serves_the_jev_order_with_its_floor(): ...
  async def test_application_falls_back_on_failure_timeout_and_ceiling(): ...   # trois cas
  async def test_application_wins_when_both_are_on(): ...                       # une seule requête
  async def test_observation_answers_before_its_call_ends(): ...
  async def test_a_person_at_the_ceiling_is_not_asked(): ...                     # point d'attention 4
  async def test_an_observation_failure_never_reaches_the_search(): ...
  async def test_each_observed_answer_is_compared_with_the_shipped_five(): ...
  async def test_system_retrieval_is_never_reranked_nor_observed(): ...
  async def test_a_cancellation_is_not_swallowed(): ...
  ```
  Un double de test qui reçoit une coroutine la possède (l'attendre ou la fermer, règle du dépôt).
- [ ] Lancer → échec ; implémenter ; relancer → vert ; journal.

### T20 — Écran d'administration : deux usages et le compteur d'observation

**Fichiers :** serveur `domains/llm_config/jev_admin.py` (`JevUsageStatus.observation_window`),
`domains/llm_config/jev_statistics_repository.py` (premier jour observé, total) ; web
`apps/web/src/types/jev.ts`, `apps/web/src/lib/jev-families.ts` (`passage_rerank_observation:
'observation'`, `passage_rerank: 'turn'`), `components/settings/JevUsageRow.tsx` et son test, locales
six langues, `apps/web/e2e/smoke/settings-jev.spec.ts`.

**Interfaces :** produit côté serveur `class JevObservationWindow(BaseModel)` : `first_day: date | None`,
`days: int`, `required_days: int`, `operations: int`, `required_operations: int`, `ready: bool`, chacun
avec `Field(description=…)`. Lu sur `jev_outcome_daily` (issue `observed` de l'usage) : premier jour
observé, jours UTC entiers depuis ce jour (aujourd'hui compris), recherches observées ; `ready` = jours ≥
requis OU recherches ≥ requises ; `None` pour un usage sans fenêtre déclarée. Compter depuis la première
observation, et non depuis l'interrupteur : sept jours sans observation (interrupteur général éteint)
ne disent pas « OK ». Le type web reflète le modèle (garde des formes strictes si le schéma web en est
une).

Affichage sous l'usage d'observation, en texte (jamais la couleur seule), icône décorative :
- rien d'observé : « Observation : aucune recherche observée pour l'instant » ;
- en cours : « Observation : jour {{day}} sur {{days}} · {{count}} recherches sur {{needed}} » ;
- prêt : « OK : assez observé pour décider » (ton de succès de `lib/status-tone.ts`).
Clés : `settings.admin.jev.observation.{none,progress,ready}` et, pour chaque usage, ses clés
`llmConfig.types.*`, `jev.usages.*`, `jev.usageHelp.*`, `jev.gates.*.useful` (plus
`jev.fallbackBasis.passage_rerank_observation.useful`), six langues (skill `lia-i18n`).

- [ ] Tests serveur : aucune observation → `first_day=None`, `ready=False` ; 3 jours et 54 recherches →
  `days=3`, `ready=False` ; 7 jours → `ready=True` ; 120 recherches au 2e jour → `ready=True` ; un usage
  sans fenêtre → `None`.
- [ ] Tests web : les trois états rendus en anglais et en français ; aucune ligne pour un usage sans
  fenêtre ; parité des six langues.
- [ ] Parcours e2e de l'écran JEV : les deux usages listés, le compteur lu.
- [ ] Lancer → échec ; implémenter ; relancer → vert (`task test:frontend` depuis PowerShell,
  `task lint`) ; journal.

### T21 — Banc de requalification

**Fichiers :** `scripts/jev_practices/requalify_readings.py`, `tests/unit/scripts/test_jev_practices_requalify.py`.

- [ ] Un banc pour chacun des deux usages, une même lecture : `read_rerank` sur les lignes de
  l'expérience `rerank` (variantes `batch15`, `batch25`) ; le test de requalification passe ; journal.

### T22 — Mesure, documentation, portes, revue

- [ ] Rejeu « forme production » en dev (compte de preuve) : cinq recherches avec l'observation allumée
  (`observed`, compteur à jour sur l'écran), puis cinq avec l'application allumée (`reranked`, ordre
  servi = ordre JEV) ; dépense attribuée au compte ; les deux éteints à la fin.
- [ ] Mesure de l'ordre mélangé des candidats sur le banc (budget à annoncer, ≈ 0,10 $).
- [ ] ADR-325 : amendement (un usage qui observe avant d'appliquer porte deux interrupteurs et une
  fenêtre d'observation provisoire ; exception du plancher décidée par le propriétaire) ; ADR-242 :
  amendement (application allumée : des candidats lexicaux entrent, admis par le plancher JEV) ;
  `docs/technical/JEV_INTEGRATION.md` ; qualification
  `docs/superpowers/qualification/jev-passage-rerank-2026-12/README.md` ; `measured.md` ; FAQ `q5` six
  langues (le reclassement, quand l'administrateur l'allume).
- [ ] Portes (T8 + `task test:frontend`) ; revue à froid ; fichiers neufs notés.

---

## Déploiement global

### DG1 — Déploiement global en DEV : répétition des mises à jour de données, contrôles (agent)

**Porte :** T1 à T22 finis, revus à froid ; fichiers neufs indexés par le propriétaire. Lire avant les
conditions de déploiement des autres chantiers présents dans l'arbre (mémoire, « Programme actif »).

- [ ] Environnement de dev reconstruit depuis l'arbre final (images reconstruites, `task dev:detach`) ;
  `alembic_version` = la tête ; aucun redémarrage en boucle ; `/ready` prêt.
- [ ] Mots des passages, répétition chronométrée : remettre à NULL les mots de la base de dev (donnée
  dérivée, dev seulement, annoncé), laisser la maintenance les remplir jusqu'à 0 ; consigner la durée et
  les tailles du tas, de l'index vectoriel et du GIN avant et après ; même contrôle d'autoanalyse qu'en DG2.
- [ ] PDF : `python -m scripts.rag.reread_pdf_tables` (compte rendu) puis `--apply` ; chaque document
  revient à `ready` ; lignes de tableau présentes.
- [ ] Bout en bout, compte de preuve : recherches réelles dans le chat (pipeline et ReAct) ;
  `rag_retrieval_complete` avec durées par étape et comptes de mails étiquetés ; outil de recherche
  documentaire ; écran JEV : les deux usages et le compteur, l'observation allumée (observations
  enregistrées, compteur à jour, dépense attribuée), puis l'application (ordre servi = ordre JEV), puis
  tous deux éteints ; `task ci:fast` vert ; parcours e2e concernés verts.
- [ ] Journal : durées mesurées, base du déroulé de DG2.

### DG2 — Déploiement global en production : mises à jour des données, contrôles (agent)

**Porte :** DG1 vert ; feu vert du propriétaire au déploiement.

- [ ] Déploiement par le skill `lia-deploy-prod` ; en production, `alembic_version` = la tête du
  déploiement et un fichier modifié présent dans `lia-api-prod` (la production tourne l'arbre de
  travail : vérifier un fichier, jamais le SHA) ; `/ready` prêt.
- [ ] Mots des passages existants : le remplissage tourne seul (maintenance, un worker). Suivre en
  lecture seule `count(*) FROM rag_chunks WHERE lexemes IS NULL` jusqu'à 0 (≈ 45 000 au départ) ; s'il
  stagne, lire `rag_lexemes_fill_failed` et présenter la limite. Ensuite, l'autoanalyse doit être passée
  après la fin du remplissage (`pg_stat_user_tables.last_autoanalyze`) ; sinon lancer
  `ANALYZE rag_chunks` (annoncé).
- [ ] PDF déjà indexés : `python -m scripts.rag.reread_pdf_tables` dans `lia-api-prod` (compte rendu,
  aucun appel payant) ; annoncer au propriétaire documents, pages et coût ; puis `--apply` ; suivre en
  lecture seule le retour à `ready` de chaque document remis en file ; compter les passages qui portent
  une ligne de tableau Markdown.
- [ ] Table des révisions : ni table ni déclencheur `rag_corpus_revision_*` ; aucune erreur à l'écriture
  d'un document dans les journaux depuis le déploiement.
- [ ] Provenance : rien à mettre à jour (lue à la recherche) ; part `mail_labelled / mail_candidates`
  sur les premiers jours, attendue proche de 100 %.
- [ ] Observation JEV : interrupteur `passage_rerank_observation` allumé par le propriétaire (ou par
  l'agent sur son accord), l'application restant éteinte ; premières observations (`observed` dans
  `jev_outcome_daily`, dépense attribuée, latence
  `jev_decision_duration_seconds{usage="passage_rerank_observation"}` depuis le Pi).
- [ ] Quand le compteur de l'écran JEV dit « OK » (7 jours, ou 120 recherches observées avant) : compte
  rendu de décision au propriétaire, en lecture seule — part des recherches dont le premier passage
  change, passages écartés par le plancher, recherches laissées sans passage, candidats lexicaux gardés
  (journaux `rag_rerank_completed`), distribution et accord de la porte `useful` par niveau (écran JEV),
  latence et coût ajoutés, échecs. La suite est T23.
- [ ] Contrôle : aucun `rag_lexical_scoring_failed` ; durées par étape des premières recherches ; sur
  7 jours, part des recherches au-delà de 5 s (était 41 %) ; mémoire du conteneur API (était 6,5 Go
  sur 8).
- [ ] Journal (chiffres, commandes, résultats).

---

## Après la décision

### T23 — Bascule et contrôle (sans code)

**Porte :** compteur « OK » sur l'écran JEV, compte rendu de décision présenté (DG2), décision du
propriétaire.

- [ ] Le propriétaire (ou l'agent sur son accord) allume l'application et éteint l'observation depuis
  l'administration, plancher éventuellement déplacé ; ou décide de ne pas appliquer.
- [ ] Contrôle (lecture seule) : part des recherches reclassées et des retours à l'ordre livré par cause
  (délai, plafond, échec), durée ajoutée au p95, aucune erreur ; journal.

### T24 — Retrait de l'observation provisoire (version suivante)

**Porte :** T23 fait. Part avec le déploiement suivant, quel qu'il soit.

- [ ] Retirer l'usage d'observation : registre, porte, membres `SystemSettingKey` (une migration
  supprime d'abord leurs lignes `system_settings` : la colonne lit une énumération, une valeur stockée
  qui n'en fait plus partie casserait sa lecture), clés de traduction (six langues), types et famille
  web, parcours e2e, banc ; retirer la fenêtre d'observation si plus aucun usage ne la déclare. Les
  lignes de statistiques (`usage` en texte) restent comme historique.
- [ ] Si le propriétaire a décidé de ne pas appliquer : retirer aussi l'usage d'application et ce qui
  n'a plus de lecteur.
- [ ] Portes ; revue à froid ; journal.

---

## Lot 5b (facultatif)

### T25 — Le reste du banc

- [ ] Questions, juges, réponses et provenance du banc en tâches `rag:bench:*` (étapes payantes
  plafonnées, budget annoncé au propriétaire) ; journal.

---

## Reprendre (autre session, autre compte, autre modèle)

1. Lire ce plan en entier, puis `2026-12-18-rag-espaces-analyse.md`, puis `CLAUDE.md` et la règle de
   zone `.claude/rules/areas/files-and-documents.md`. Les contraintes globales ci-dessus remplacent la
   mémoire personnelle de la session d'origine : les appliquer toutes.
2. `git status` : les fichiers du chantier sont dans l'arbre de travail de `main`, non commités tant que
   le propriétaire ne les a pas indexés. Sur une autre machine, ils n'existent que s'il les a commités et
   poussés : demander avant de continuer.
3. Ouvrir le journal ci-dessous : reprendre à la première tâche non terminée ; rejouer d'abord la
   vérification de la dernière tâche terminée. Relire la porte d'entrée de la tâche suivante.
4. Mettre le journal à jour à la fin de chaque tâche (date, fait, commande → résultat, écart et sa
   raison). Une décision nouvelle du propriétaire s'ajoute à « Décisions ajoutées », datée.
5. Aucun déploiement avant la fin des lots ; au déploiement global, DG1 (dev) puis DG2 (production)
   sont dus, et c'est l'agent qui lance les mises à jour de données (consignes du propriétaire) : si un
   déploiement a eu lieu, vérifier dans le journal que sa tâche DG est faite avant toute autre chose.
6. Le banc et ses vecteurs payés vivent hors git : `apps/api/.tmp/rag-bench/` et la sauvegarde
   `LIA-sauvegardes/2026-12-18_cohere-rag-analyse/` ; recopier `data/emb_main.npy` (221 Mo) pour rejouer,
   le retirer après (l'arbre est synchronisé par Google Drive).

## Décisions ajoutées en cours de route

- 18/12, 21 h 49 (propriétaire) : « quand on aura déployé en production il sera indispensable que tu
  lances toutes les tâches de mise à jour des données afin d'exploiter pleinement tout ce que nous aurons
  mis en œuvre. » D'où la règle ajoutée aux contraintes globales, les mises à jour de données de DG1
  et DG2, et l'outil de relecture des PDF déjà indexés (T14), qui remplace la question « relire ou
  attendre ».
- 18/12, 22 h 03 (propriétaire) : « on fera un déploiement global en DEV puis en production une fois
  tous les lots finalisés. » D'où : aucun déploiement entre les lots ; le lot 1b sans attente de trois
  jours (même déploiement que le 1a) ; le lot JEV construit sur JEV 1.16 actif en dev ; DG1 (répétition
  en dev) et DG2 (production) remplacent les contrôles par vague.
- 18/12, 22 h 16 (propriétaire), sur la livraison de l'application du reclassement : « B → comme c'est
  du provisoire sur l'écran JEV mettre un compteur de jour qui affichera ok après 7 jours OU quand le
  volume de données traitées sera suffisant ». D'où : un seul lot 3 (T17 à T22) avec deux usages et
  deux interrupteurs, observation puis application, la bascule faite depuis l'administration sans
  redéploiement (T23) ; le compteur de l'écran JEV (T20), « OK » après 7 jours depuis la première
  observation ou dès 120 recherches observées (le volume de 7 jours mesuré le 18/12) ; le retrait de
  l'observation provisoire à la version suivante (T24). Écartés : A (un déploiement de plus) et C
  (appliquer sans observer).
- Les corrections de la dernière passe (remplissage par la maintenance, prédicat de dimension
  conditionnel, plancher de 50) sont intégrées à l'analyse, §6.

## Pièges connus (pour la session qui reprend)

- Écrire les fichiers avec les outils d'édition, jamais `Path.write_text` (fins de ligne CRLF sous
  Windows) ; vérifier `git ls-files --eol` en cas de doute.
- Tests d'intégration sur l'hôte (`.venv`, testcontainers, `--no-cov`), jamais dans `lia-api-dev`.
- vitest se lance depuis PowerShell (sous Git Bash, `vi.mock` est ignoré).
- Sous Git Bash, `docker exec`/`compose run` réécrit les chemins : `MSYS_NO_PATHCONV=1`.
- La suite unitaire complète (~10 min) dépasse le délai d'une commande au premier plan : la lancer en
  arrière-plan et lire son fichier de sortie.
- `test_tracked_imports_resolve_guard` reste rouge tant que les fichiers neufs ne sont pas indexés :
  c'est au propriétaire d'indexer, jamais un contournement.
- Harnais JEV : `MSYS_NO_PATHCONV=1 docker compose -f docker-compose.dev.yml run --rm --no-deps -T
  --entrypoint python api -m scripts.jev_practices.run --exp rerank … --model jev-1.16.0` ; toujours
  passer `--model` (un créneau de dev peut être resté sur une version antérieure).
- La base de dev contient des données personnelles : mesures en agrégats seulement.
- Production : harnais de lecture seule, agrégats ; une sonde lancée en production sans avoir été jouée
  en dev a tourné plusieurs minutes le 18/12 (arrêtée par sa ligne de commande exacte).
- PyMuPDF imprime une recommandation sur la sortie standard au premier `find_tables()` :
  `pymupdf.no_recommend_layout()`.
- Arbre partagé avec d'autres sessions : relire la tête des migrations au moment d'écrire ; déplacer
  ou supprimer plusieurs modules en une opération (sinon la collecte pytest des autres casse).

## Journal

| Tâche | État | Date | Preuves (commande → résultat) | Notes |
|---|---|---|---|---|
| Analyse et plan | fait | 18/12 | `2026-12-18-rag-espaces-analyse.md`, ce plan | dépense du banc 2,83 $ sur 3 $ |
| T1 | à faire | | | |
| T2 | à faire | | | |
| T3 | à faire | | | |
| T4 | à faire | | | |
| T5 | à faire | | | |
| T6 | à faire | | | |
| T7 | à faire | | | |
| T8 | à faire | | | |
| T9 | à faire | | | |
| T10 | à faire | | | |
| T11 | à faire | | | |
| T12 | à faire | | | |
| T13 | à faire | | | |
| T14 | à faire | | | |
| T15 | à faire | | | porte : T8 vert |
| T16 | à faire | | | |
| T17 | à faire | | | porte : JEV 1.16 actif en dev, 1a et 5a finis |
| T18 | à faire | | | |
| T19 | à faire | | | |
| T20 | à faire | | | |
| T21 | à faire | | | |
| T22 | à faire | | | |
| DG1 | à faire | | | déploiement global en dev : répétition chronométrée des mises à jour de données |
| DG2 | à faire | | | déploiement global en production : mises à jour des données, contrôles, observation |
| T23 | à faire | | | après DG2 : compteur « OK », décision, bascule depuis l'administration |
| T24 | à faire | | | version suivante : retrait de l'observation provisoire |
| T25 | facultatif | | | lot 5b |
