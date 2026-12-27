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
se déduisent des passages stockés. Deux usages JEV livrés éteints, chacun son interrupteur :
`passage_rerank_observation` (compare sans rien changer), puis `passage_rerank` (reclasse). Une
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

Le déploiement global emporte tout l'arbre de travail, donc aussi les chantiers non commités d'autres
sessions, chacun avec ses conditions avant déploiement (mémoire, « Programme actif ») : les lire avant
DG1. Un retour arrière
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

**Porte :** JEV 1.16 actif en dev (le code de l'autre session est commité dans la v7.1.0,
`eee309d8b`, 19/12 : vérifier en lecture seule que le créneau de dev tourne bien 1.16) ; lots 1a et 5a
finis. Avant de commencer : skill `lia-jev` (étapes 1 à 3) et relecture de
`.claude/skills/lia-jev/reference/lia-map.md` (liste de contrôle, point 9 : lecteur pur et banc de
requalification).

Option B du propriétaire (18/12, 22 h 16) : deux usages, chacun son interrupteur. L'observation compare
sans rien changer ; l'application reclasse. Le propriétaire passe de l'une à l'autre depuis
l'administration, sans redéploiement. L'observation est provisoire : sur l'écran JEV, un compteur de
jours dit « OK » après 7 jours d'observation ou dès 120 recherches observées ; elle est retirée après la
décision (T24).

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

- [x] Déploiement par le skill `lia-deploy-prod` ; en production, `alembic_version` = la tête du
  déploiement et un fichier modifié présent dans `lia-api-prod` (la production tourne l'arbre de
  travail : vérifier un fichier, jamais le SHA) ; `/ready` prêt.
- [x] Mots des passages existants : le remplissage tourne seul (maintenance, un worker). Suivre en
  lecture seule `count(*) FROM rag_chunks WHERE lexemes IS NULL` jusqu'à 0 (≈ 45 000 au départ) ; s'il
  stagne, lire `rag_lexemes_fill_failed` et présenter la limite. Ensuite, l'autoanalyse doit être passée
  après la fin du remplissage (`pg_stat_user_tables.last_autoanalyze`) ; sinon lancer
  `ANALYZE rag_chunks` (annoncé).
- [x] PDF déjà indexés : `python -m scripts.rag.reread_pdf_tables` dans `lia-api-prod` (compte rendu,
  aucun appel payant) ; annoncer au propriétaire documents, pages et coût ; puis `--apply` ; suivre en
  lecture seule le retour à `ready` de chaque document remis en file ; compter les passages qui portent
  une ligne de tableau Markdown.
- [x] Table des révisions : ni table ni déclencheur `rag_corpus_revision_*` ; aucune erreur à l'écriture
  d'un document dans les journaux depuis le déploiement.
- [x] Provenance : rien à mettre à jour (lue à la recherche) ; part `mail_labelled / mail_candidates`
  sur les premiers jours, attendue proche de 100 % — lue le 24/12 à 37 h 30 : 534 étiquetés sur 534.
- [x] Observation JEV : interrupteur `passage_rerank_observation` allumé par le propriétaire (ou par
  l'agent sur son accord), l'application restant éteinte ; premières observations (`observed` dans
  `jev_outcome_daily`, dépense attribuée, latence
  `jev_decision_duration_seconds{usage="passage_rerank_observation"}` depuis le Pi).
- [x] SANS OBJET depuis le 23/12 (le propriétaire a allumé l'application sans attendre le compteur,
  arrêté à 8 observations sur 120 ; le contrôle de T23 et l'analyse après coup en tiennent lieu) —
  Quand le compteur de l'écran JEV dit « OK » (7 jours, ou 120 recherches observées avant) : compte
  rendu de décision au propriétaire, en lecture seule — part des recherches dont le premier passage
  change, passages écartés par le plancher, recherches laissées sans passage, candidats lexicaux gardés
  (journaux `rag_rerank_completed`), distribution et accord de la porte `useful` par niveau (écran JEV),
  latence et coût ajoutés, échecs. La suite est T23.
- [ ] Contrôle : aucun `rag_lexical_scoring_failed` ; durées par étape des premières recherches ; sur
  7 jours, part des recherches au-delà de 5 s (était 41 %) ; mémoire du conteneur API (était 6,5 Go
  sur 8). Lu le 24/12 à 37 h 30 du démarrage (ligne « DG2, contrôles » du journal) : aucun échec,
  1 recherche sur 38 au-delà de 5 s, mémoire à 4,5 Gio avec un pic de 6,42 Gio non attribué ; la
  lecture à 7 jours reste possible jusqu'au 30/12 à 02:47 UTC, ou à la prochaine mise en production.
- [ ] Journal (chiffres, commandes, résultats).

---

## Après la décision

### T23 — Bascule et contrôle (sans code)

**Porte :** compteur « OK » sur l'écran JEV, compte rendu de décision présenté (DG2), décision du
propriétaire.

- [x] Le propriétaire (ou l'agent sur son accord) allume l'application et éteint l'observation depuis
  l'administration, plancher éventuellement déplacé ; ou décide de ne pas appliquer.
- [x] Contrôle (lecture seule) : part des recherches reclassées et des retours à l'ordre livré par cause
  (délai, plafond, échec), durée ajoutée au p95, aucune erreur ; journal.

### T26 — Le plancher ne vaut que pour le contexte ajouté d'office (décision du 23/12)

**Porte :** accord du propriétaire (« ok pour le point 1 », 23/12 à 20 h 01), synchronisation faite
avec la session du plan `2026-12-23-documents-entiers-plan.md` (elle suit cette règle et n'écrit pas
dans les fichiers communs avant la fin de ce lot).

**Règle.** Une recherche déclare si personne ne l'a demandée (`retrieve_rag_context(unasked=True)`).
Un seul appelant le fait : les documents donnés d'office à un message
(`response_context.fetch_user_rag_context`). L'outil de documents et la recherche de l'assistant de
rédaction ne déclarent rien. Ajoutée d'office, tout passage sous le plancher est retiré, comme avant.
Demandée, aucun passage ADMIS par la recherche n'est retiré, l'ordre de JEV est servi ; un candidat
lexical, qu'aucun seuil sémantique n'a admis, n'entre toujours que par le plancher (ADR-242,
amendement du 21/12 (b)). Depuis le 24/12 : un passage admis que la requête n'a pas eu la place de
lire suit ceux que JEV a classés, dans l'ordre livré, quand la recherche est demandée (elle sert
autant de passages qu'on lui en demande, quel que soit ce nombre) ; il reste hors du contexte ajouté
d'office.

- [x] Tests d'abord (`test_jev_rerank.py`) : lecture, service, branchement, journal ; rouge vu.
- [x] Code : `jev_rerank.read_rerank` / `rerank_or_observe`, `retrieval._ordered` /
  `retrieve_rag_context`, `response_context.fetch_user_rag_context`, banc `requalify_readings.rerank_of`.
- [x] Garde des appels (`test_unasked_context_guard.py`) et test du site d'appel de l'injection.
- [x] Mutations en mémoire (greffon, arbre jamais écrit) : toutes attrapées, ligne de base verte avant
  et après.
- [x] Docs : ADR-325 (amendement 2026-12-23 (c)), ADR-242 (amendement 2026-12-23), index, intégration
  JEV, guide des espaces, règle de zone et miroir, dossier de qualification, commentaire de la porte,
  libellé de l'usage sur l'écran JEV (six langues).
- [x] Revue à froid ; journal.
- [x] Lecture réelle sur le dev (application allumée) : la ligne `rag_rerank_completed` porte
  `unasked`, et la ligne JEV est inscrite sur le run du tour (R-T23a). Lu le 23/12 sur les 15 tours
  réels du banc de la session « documents entiers » (compte de preuve, corpus fictif) : 34 recherches,
  15 `unasked=True` et 19 `unasked=False` ; 34 décisions JEV sur 34 inscrites sur le run de leur tour.
- [x] Durcissement du 24/12 (relecture à froid, question du propriétaire à 18 h 18 ; ligne « T26,
  durcissement » du journal) : la règle tenue quel que soit le nombre de passages demandés
  (`jev_rerank._unread_admitted`), le rang d'un passage admis jamais pris pour celui d'un candidat
  lexical (`retrieval._ranked`), `unasked` nommé seulement et garde des appels étendue,
  `read_rerank` découpée (`_served`, `_left_out`, `_stays`).
- [ ] Déploiement : par le propriétaire, quand il le décide. D'ici là la production garde l'ancien
  comportement (recours sans déploiement : plancher à 0,00 sur l'écran JEV, qui laisse aussi entrer
  les candidats lexicaux sans filtre).

**Non accordé, donc non fait :** les comptes par recherche (laissée sans passage, premier passage
changé) et le nombre de passages gardés dans le journal.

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

- 23/12, 20 h 01 (propriétaire) : « ok pour le point 1 mais synchronise toi avec la session
  [du plan documents entiers] pour voir si vous traitez un sujet ou des fichiers en commun ». Le
  point 1 de la proposition : ne plus rien retirer quand LIA cherche exprès, la règle du plancher ne
  restant que pour les extraits ajoutés d'office. D'où T26. Les points 2 et 3 de la proposition (nombre
  de passages gardés dans le journal, comptes par jour) ne sont pas accordés. Précision apportée en
  codant, à la lecture de l'ADR-242 : un candidat lexical garde le plancher pour seule porte d'entrée,
  même dans une recherche demandée — sans quoi une recherche courte en passages admis servirait des
  passages qui ne partagent qu'un mot rare avec elle. Coût si faux : une recherche demandée reçoit
  moins de candidats lexicaux qu'avec un plancher à zéro ; aucun passage admis n'est concerné.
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
- 21/12, 04 h 34 (propriétaire) : « ne t'inquiète pas pour l'enveloppe, la qualité prime sur le coût »,
  avec sa méthode d'exécution (inline, TDD, tous les lots enchaînés sans interruption, revue
  adversariale à froid exhaustive à la fin de chaque lot avant le suivant, arrêt uniquement pour un
  arbitrage ou une précision bloquante, auto-évaluation finale). D'où : l'enveloppe ne bloque plus une
  mesure payante (chaque dépense reste relevée au journal) ; T1 à T22 sans point d'étape.
- Règles d'exécution tranchées le 21/12 (agent) : (1) aucune branche ni commit, l'arbre de travail de
  `main` (règle du propriétaire et de `CLAUDE.md`, qui prime sur le « jamais sur main » du skill
  `executing-plans`) ; (2) le journal ci-dessous tient lieu de registre d'exécution (pas de dossier
  `.superpowers/sdd`, qui ajouterait un dossier non suivi à l'arbre partagé) ; (3) la revue finale est
  une revue à froid de l'agent lui-même, sans sous-agent (règle du propriétaire) ; elle est dite comme
  telle dans le compte rendu.

- Décisions de l'agent, lot 4 (21/12), chacune avec son coût si elle est fausse :
  - R-T12a : les blocs d'une page à tableau gardent l'ordre du flux de contenu (celui de
    `page.get_text()`), pas `sort=True` comme l'écrivait la règle de T12 — mesuré : le tri par position
    entrelaçait les paragraphes de deux colonnes. Coût si faux : une page dont le flux est mal ordonné le
    reste, comme avant le lot.
  - R-T12b : une ligne de tableau est faite des mots ENTIERS de la page rangés dans la cellule qui
    contient leur centre, pas de `table.to_markdown()` — mesuré en production : 57/97 pages gardaient
    tous leurs mots avec la bibliothèque, 97/97 ainsi ; ni `_mot_`, ni `Col1` inventé. Coût si faux :
    un mot dont le centre tombe dans la cellule voisine y est rangé (structure un peu fausse, aucun mot
    perdu).
  - R-T14a : `PDF_TABLE_MIN_DRAWING_ITEMS = 3`, la règle du plan appliquée à la mesure (la plus grande
    valeur qui laisse passer les 97 pages). Coût si faux : 7 pages de plus soumises au chercheur
    (≈ 130 ms chacune sur le Pi).
  - R-T14b : l'outil de relecture écarte un PDF ayant une page que la porte enverrait à l'OCR, et ne
    retient un document que si ses passages stockés diffèrent de ceux que le traitement stockerait
    aujourd'hui (idempotent) — deux défauts trouvés en revue à froid. Coût si faux : un PDF à page
    scannée non lue garde sa lecture d'avant.
  - R-T14c : `processing._split_into_passages` devient `split_into_passages` (public) : l'estimation
    de l'outil compte exactement les passages que le traitement embarquera. Coût si faux : nul.
  - R-T14d : les deux tests neufs du lot 4 n'entrent pas dans `TYPED_TESTS` : l'API de PyMuPDF n'est pas
    typée (`no-untyped-call` sous `--strict`) ; l'outil est hors du périmètre mypy (`src`), vérifié à
    la main sous la configuration de `src` : 0 erreur. Coût si faux : un défaut de type non vu par la CI.
  - R-T17a : un seul créneau, `jev_passage_rerank`, pour les deux usages (même requête, même lecture,
    même lignée de seuils ; les gardes de complétude l'admettent). Coût si faux : un modèle choisi pour
    l'un vaut pour l'autre.
  - R-T18a : un texte identique n'est demandé qu'une fois et sa réponse vaut pour chacun de ses passages
    (1 735 doublons exacts sur 45 308 en production). Coût si faux : nul (même texte, même jugement).
  - R-T18b (revue à froid) : les deux fichiers de questions sont lus par chemin
    (`core.prompt_store.read_prompt_file`), comme le domaine des réunions : `load_prompt` du domaine
    agents fermait le cycle d'import `agents<->rag_spaces` (cliquet F009, attrapé par la suite
    unitaire complète). Coût si faux : nul.
  - R-T19a : l'observation demande en arrière-plan sur un run à elle, le traceur du tour détaché
    (`current_tracker` à None) : sa dépense est imputée à la personne par la porte JEV, hors du résumé du
    tour qu'elle peut suivre de loin. Coût si faux : la dépense d'observation n'apparaît pas sur le tour.
  - R-T19b : les candidats lexicaux ne sont lus que lorsqu'un usage de reclassement demande, jamais pour
    les espaces système. Coût si faux : nul quand les deux sont éteints.
  - R-T19c (revue à froid) : la requête garde la place des candidats lexicaux quelle que soit la taille
    du lot de la recherche ; avant, une recherche servant au moins 9 passages (outil documentaire à 9-10,
    ou limite d'administration ≥ 9) remplissait les 25 places par le seul lot sémantique et ne demandait
    aucun candidat lexical — contraire à l'ADR-242 (b). Test rouge puis vert. Coût si faux : au-delà de
    la forme mesurée, les rangs sémantiques au-delà de 15 ne sont pas jugés (jamais servis).
    REMPLACÉE le 24/12 (`2026-12-24-veille-hindsight-plan.md`, lot 1) : ce coût a été mesuré, et tout
    le lot admis est désormais jugé, la place des candidats lexicaux restant la leur.
  - R-T19d (revue à froid) : la ligne `rag_rerank_completed` de l'application compte les passages
    lexicaux parmi ce que la recherche SERT (sa limite), non parmi le lot. Test rouge puis vert.
  - R-T20a (revue à froid) : le compteur compte les jours bornes comprises (« jour 7 sur 7 » = « OK »),
    comme la spécification de T20 ; deux commentaires qui disaient « jours entiers écoulés » sont
    réalignés sur le code. Coût si faux : « OK » un jour plus tôt qu'une lecture stricte.
  - R-T20b (revue à froid) : la propriété du compteur ne s'appelle plus `window` (elle masquait l'objet
    global du navigateur). Coût si faux : nul.
  - R-T21a : le banc lit les deux variantes groupées (`batch15`, `batch25`) par le lecteur du produit,
    deux décisions (premier passage, cinq servis) comptées sur les lignes dont un candidat répond, et le
    plancher sur ses deux côtés niveau par niveau (comme l'épingle de mémoire) ; le lecteur numérote les
    passages par rang livré, donc une ligne aux clés dans un autre ordre est REFUSÉE (piège rencontré sur
    la variante mélangée : lue telle quelle, 9,7 % de premiers justes, un artefact). Coût si faux : nul.
  - R-T22a : la requête garde l'ordre livré (meilleur d'abord) : mélanger ne change ni la qualité ni la
    place d'un passage, et un ordre fixe garde une requête reproductible. Coût si faux : nul mesuré.
  - R-T22b : le rejeu de dev a indexé deux documents publics dans l'espace du compte de preuve (laissés
    pour le bout en bout de DG1) ; les quatre écritures d'interrupteurs y sont journalisées au nom du
    compte de preuve. Coût si faux : nul (dev, données publiques).
  - R-DG1a (21/12, « En suspens : traite ») : la lecture des tableaux d'une lecture ATTENDUE a un
    budget (voir « ARBITRAGE RÉGLÉ » ci-dessous). Coût si faux : un long PDF à tableaux lu en attente
    perd la mise en lignes de ses dernières pages (jamais un mot).
  - R-DG1b (21/12, « En suspens : traite ») : les 3 tests rouges de `chat-layout.guard.test.ts`
    venaient de l'analyseur CSS des gardes, pas du chat : une ligne légitime d'un autre chantier
    (`@source not '…/model/{…}/**'` dans `globals.css`) tient `/*` dans une chaîne, lu comme le début
    d'un commentaire qui avalait toutes les règles suivantes. Trois gardes avaient chacune leur copie
    de cet analyseur (deux vérifiaient donc moins qu'elles ne le disaient) ; elles passent par UNE
    fonction qui lit commentaires et chaînes d'une seule passe
    (`apps/web/src/styles/__tests__/css-text.ts`, et son test) ; `globals.css` n'est pas touché.
    Coût si faux : nul.
  - R-DG1c : le bout en bout de DG1 passe par le flux HTTP réel avec une session BFF créée côté
    serveur pour le compte de preuve (aucun mot de passe), supprimée à la fin ; le moteur du compte
    (`execution_mode`) est basculé pipeline puis ReAct, puis rétabli. Coût si faux : nul (dev).
  - R-DG1d (22/12, relecture avant DG2) : avec plusieurs générations d'embedding servies, les
    candidats lexicaux s'additionnaient (10 par génération) et prenaient les places des passages les
    plus proches dans la requête — à trois générations, plus aucun n'était jugé ni servi. Désormais
    `RAG_LEXICAL_CANDIDATES` en tout, chaque génération à son tour (`retrieval._in_turn`), et la
    requête ne leur donne jamais plus que cette place (`jev_rerank._asked`). Deux tests rouges puis
    verts. Coût si faux : une génération minoritaire a moins de candidats lexicaux.
  - R-DG1e (22/12) : un PDF joint à un message avait un TROISIÈME lecteur, celui du dépôt
    (`AttachmentService._extract_pdf_text`, page à plat) ; la porte relisait le PDF juste après, mais
    sa lecture n'était gardée que si une page passait par l'OCR : les tableaux d'un PDF natif étaient
    cherchés puis jetés, et le même fichier se lisait en lignes dans un espace, à plat dans le chat.
    La lecture de la porte remplace maintenant le texte du dépôt dès qu'elle en diffère
    (`picture_text.read_pictures`) ; le lecteur du dépôt reste le repli si la porte échoue. Test
    rouge puis vert, preuve en dev par le vrai point d'envoi. Le budget posé par erreur sur le
    lecteur des autres formats (jamais un PDF) est retiré avec son test. Coût si faux : nul (même
    texte, tableaux en plus).
  - R-DG1f (22/12) : exposition MESURÉE, non corrigée — un passage qui dit au juge qu'il contient la
    réponse (ce qu'un mail hostile d'un libellé suivi pourrait écrire) gagne une place parmi les cinq
    dans 8 recherches de plus sur 208 et la première dans 2 ; son `useful` monte de 0,20 ou plus dans
    10 cas contre 2 pour un voisin intact. Sans effet tant que l'observation seule tourne ; à peser à
    T23 (une seconde clé « le passage s'adresse à son juge », comme les consultations, serait à
    mesurer d'abord). Dossier de qualification et `measured.md` à jour.
  - R-DG1g (22/12) : le budget des lectures attendues borne le DÉBUT de la recherche de tableaux
    d'une page (une page commencée est finie : au pire 3 s plus une page) ; docstrings, constante
    et ADR-400 le disent exactement. Un constructeur de PDF à tableau partagé par trois modules de
    test (`tests/helpers/pdf_tables.py`) remplace trois copies.
  - R-DG1h (22/12, trouvé en répondant à la question du propriétaire sur les souvenirs) : une
    apostrophe termine un mot, celle du clavier comme la typographique
    (`lexical_terms._TOKEN_PATTERN`). Avant, « l'URSSAF » tapé au clavier restait `l'urssaf` alors
    que la même question écrite avec « ’ » donnait `urssaf` ; un article élidé cachait son mot à un
    passage qui l'écrit seul. Mesuré sur le banc figé, route lexicale seule : bon passage parmi les
    dix meilleurs 163 → 164 sur 374 (documentation), 88 → 89 sur 125 (guides) ; corpus réécrit en
    apostrophes typographiques : 163 → 164 et 89 → 89. AUCUN gain mesuré sur ces questions (plusieurs
    mots rares chacune) : la décision tient à la cohérence et au fait que les mots sont stockés
    (après DG2, changer ce qu'est un mot demande une migration qui vide la colonne). Tests rouges
    puis verts (7 unitaires, 2 d'intégration sur PostgreSQL). Dev : 982 passages réécrits par la
    porte de la maintenance en 1,8 s (479 portaient un mot collé, 0 après). ADR-242, amendement
    2026-12-22. Coût si faux : nul sur le banc (8 questions gagnent leur place parmi les dix, 6 la
    perdent, sur 499).
- ARBITRAGE RÉGLÉ (21/12, 20 h 45, « En suspens : traite ») : option (2) appliquée — une lecture ATTENDUE (pièce jointe d'un mail, fichier du Drive, document joint à un message, texte d'un envoi ou d'une copie) le déclare (`page_tables.waited_reading`) et cherche les tableaux `PDF_TABLE_WAITED_SECONDS` = 3 s au plus depuis l'ouverture du PDF, puis lit les pages restantes à plat (tous les mots gardés, la mise en lignes perdue ; `pdf_table_reading_cut` compte les pages) ; l'indexation lit tout. TDD : 5 tests de lecture (page à plat sans chercheur, budget épuisé, budget suffisant, coupe entre deux pages à l'horloge, portée finie avec son bloc) et 5 tests des appelants (`test_waited_readings.py`, entré dans `TYPED_TESTS`), rouges puis verts. Texte d'origine de l'arbitrage : ARBITRAGE OUVERT (21/12, lot 4), à présenter au propriétaire, sans blocage : la lecture des tableaux
  s'applique aussi aux lectures ATTENDUES (pièce jointe d'un mail, fichier du Drive, document joint à
  un message). Surcoût mesuré par PDF sur le Pi : 0,29 s médiane, 2,35 s p95, 11,5 s pour un PDF de
  55 pages. Options : (1) l'accepter et le dire (en place, conforme à T13 « les deux lecteurs lisent la
  même page ») ; (2) un budget de temps de recherche de tableaux par lecture attendue, l'indexation
  restant entière ; (3) tableaux à l'indexation seulement. Recommandation : (2), budget ≈ 3 s (au-delà
  du p95 mesuré).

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
- `Path.write_bytes` vers un fichier du dépôt peut échouer en `Errno 22` (verrou passager sous Windows) : le fichier n'est pas tronqué (l'ouverture échoue avant) ; refaire la modification à l'outil d'édition et vérifier le contenu.
- Recensement des PDF en production : engendrer la sonde depuis `page_tables.py` (`build_census.py`, scratchpad de la session) — la production n'a pas le module avant DG2.
- Test écrit avant son module (TDD) : le formateur du hook (`.claude/hooks/format_edited.py`) classe
  l'import du module encore absent parmi les tiers ; `ruff check --fix` sur le fichier une fois le
  module écrit (vu en T1, refusé par `task lint:backend`, jamais silencieux).

## Journal

| Tâche | État | Date | Preuves (commande → résultat) | Notes |
|---|---|---|---|---|
| Analyse et plan | fait | 18/12 | `2026-12-18-rag-espaces-analyse.md`, ce plan | dépense du banc 2,83 $ sur 3 $ |
| Contrôle avant T1 | fait | 21/12 | `git log --since=2026-12-18` sur les chemins du plan → un seul commit, `eee309d8b` (v7.1.0), aucun fichier RAG touché (`rag_spaces`, `store`, `document_ocr`, maintenance, outil, gabarit d'étiquette) ; tête des migrations `d8f3d6a7cb97` ; pile de dev démarrée | plan, analyse et `rerank.py` commités dans la v7.1.0 ; fichiers JEV commités (relus à la porte du lot 3) ; image de dev en retard sur le lockfile (SQLAlchemy 2.0.54 contre 2.0.59, l'hôte en 2.0.59) : reconstruite en DG1 ; MCP `postgres-dev` indisponible au démarrage de la session : repli `docker exec lia-postgres-dev psql` en lecture seule |
| T1 | fait | 21/12 | `pytest tests/unit/domains/rag_spaces/test_lexical_terms.py` → rouge (module absent) puis 37 passed ; `task lint:backend` → exit 0 | tests de `store/test_bm25_index.py` déplacés inchangés ; neufs : `rag_spaces/lexical_terms.py`, `test_lexical_terms.py` (dans `TYPED_TESTS`) ; commentaire de `CJK_SCRIPT_RANGES` mis à jour |
| T2 | fait | 21/12 | `pytest tests/integration/domains/rag_spaces/test_lexical_column.py -m integration` → rouge (`'lexemes' is an invalid keyword argument`) puis 3 passed ; `task db:migrate:replay-check` → exit 0 (chaîne rejouée, cycle descente/montée de la tête, aucune dérive modèle ↔ schéma, `alembic check` vert) ; `docker restart lia-api-dev` → `alembic_version` = `83b4d093f81b`, 894 passages, 0 remplis, deux index présents | **migration `83b4d093f81b` EN DEV** ; Ruling : migration écrite à la main — `task db:migrate:create` échoue depuis l'hôte (`failed to resolve host 'postgres'`) ; la rejouée sur base vide et la comparaison modèle ↔ schéma valent preuve ; neufs : la migration, `tests/helpers/rag_passages.py`, `test_lexical_column.py` |
| T3 | fait | 21/12 | `test_lexical_column.py` → rouge (aucun mot écrit ; `NULL` au lieu du vecteur vide) puis 5 passed ; `pytest tests/unit/domains/rag_spaces -n 4` → 798 passed ; `rg "RAGChunk\("` → `processing.py`, `system_indexer.py`, tous deux par `bulk_create_chunks` | coût mesuré : 43 ms pour 500 passages de 1 000 caractères sur le poste (thread) ; aide `build_passages` ajoutée ; périmètre indirect trouvé : les témoins de suppression et de déplacement (`_private_digest`, `private_scope_digest`) hachent la ligne entière d'un passage, `lexemes` compris → traité en T4 |
| T4 | fait | 21/12 | `test_lexical_fill.py` → rouge (module absent) puis 5 passed (lots, second passage vide et muet, budget épuisé = un lot, ligne supprimée ou écrite entre-temps laissée telle quelle, six écritures dont arabe, cyrillique, chinois, apostrophe et soulignement relues par PostgreSQL) ; `test_rag_maintenance.py` → rouge puis 6 passed (ordre `cleanup, fill, reaper, reconcile`, remplissage même RAG éteint, échec isolé) ; témoins → rouge (`STALE_STATE` sur les trois actes) puis 40 passed ; `task lint:backend` → exit 0 ; mesure en dev : 894 passages remis à NULL puis VACUUM, la maintenance les remplit en 416 ms (2 lots), index vectoriel 10 330 112 octets avant et après, tas 2 195 456 et GIN 3 072 000 inchangés, VACUUM suivant 68 ms | Ruling : périmètre indirect — les témoins de consentement (suppression et déplacement de documents, suppression d'espace) hachaient la ligne entière d'un passage ; le remplissage des mots entre l'aperçu et l'acte les faisait refuser (`STALE_STATE`, prouvé). Correctif générique : une colonne déclarée dérivée (`info={DERIVED_FROM_ROW: True}`) est retirée du témoin par une seule porte, `infrastructure/database/consent_witness.witnessed_row` ; un changement du TEXTE reste refusé (`chunk_changed` vert). Coût si faux : un acte confirmé pendant le remplissage serait refusé à tort. Neufs : `lexical_fill.py`, `consent_witness.py`, `test_lexical_fill.py` ; les trois tests neufs du lot sont dans `TYPED_TESTS` |
| T5 | fait | 21/12 | `test_lexical_search.py` → rouge (`LexicalScope` absent) puis 11 passed (autre compte jamais lu, plafond à 100 sur 2 000 passages, plancher de 50 sur un petit compte, deux mots rares devant un, égalités par identifiant, bonus relatif au meilleur du périmètre — valeur calculée à la main —, passages non remplis ni comptés ni notés, mots courants sans bonus, filtre de dimension, chinois, apostrophe, espaces système) ; `test_lexical_terms.py` → 40 passed ; ruff, black, mypy (dont strict sur le test) verts ; SQL compilé relu : comptage plafonné `SELECT count(*) FROM (SELECT 1 … LIMIT cap+1)` | Ruling : borne du nombre de mots d'une question, `RAG_LEXICAL_QUERY_MAX_TERMS = 48` — chaque mot coûte un comptage, une page collée en coûterait des centaines ; toutes les questions du banc gardent tous leurs mots (au plus 43 distincts, p99 36, mesuré) ; au-delà, les plus longs (les plus probablement rares), égalités dans l'ordre des points de code. Coût si faux : une page collée perd ses mots courts dans la route lexicale (bonus seulement). L'ancienne API de `lexical.py` reste jusqu'à T6 pour garder l'arbre vert |
| T6 | fait | 21/12 | unitaires → rouge (`dimension_is_ambiguous` absent) puis 52 passed (`test_retrieval*.py`, dont : bonus relatif, poids nul = aucune requête lexicale, échec lexical → résultats sémantiques et ligne de journal réduite au type d'erreur, périmètre lexical = propriétaire, espaces, génération, dimension seulement si ambiguë, durées par étape entières sans texte) ; intégration → rouge (mots `NULL` : l'ancien index en mémoire réordonnait encore) puis 17 passed (`test_lexical_search.py` dont le bout en bout sur PostgreSQL dans les deux sens, `test_retrieval_continuity.py`) ; `task lint:backend` → exit 0 ; `retrieval.py` 394 lignes logiques | `_score_candidates` pur ; `_lexical_bonuses` sous point de sauvegarde ; poids nul → la route n'est pas interrogée ; doublon `test_bm25_failure_falls_back_to_semantic_only` retiré (couvert par `test_a_lexical_failure_keeps_the_semantic_results`) ; harnais de test réécrit (faux `score_lexical`, `sql_session`) |
| T7 | fait | 21/12 | `rg "bm25_index\|get_bm25_manager\|BM25IndexManager\|rank_bm25\|memory_bm25\|score_lexical_snapshot\|read_corpus_revisions" apps/api/src apps/api/tests` → aucune ligne ; `task lint:backend` → exit 0 ; `task lint:lockfiles` → exit 0 (`rank-bm25` seul retiré des deux lockfiles) ; `task dashboards:fix` → « 35 dashboards follow the conventions » ; `task test:backend:unit:fast` → 79 900 passed, 3 failed : deux attendus tant que les fichiers neufs et la suppression de `infrastructure/store` ne sont pas indexés (`test_tracked_imports_resolve_guard`, `test_doc_maps_guard`), le troisième (comptes dérivés 715 → 712 métriques, 990 → 988 panneaux) corrigé par `task release:sync-counts` puis vert | supprimés : `infrastructure/store/`, `tests/unit/infrastructure/store/`, `test_bm25_revision_cache.py`, `test_bm25_revision_lifecycle.py`, `RAGChunkRepository.get_corpus_for_spaces` (plus aucun lecteur) ; `corpus_revision.py` réduit au modèle (lot 1b) ; clé `MEMORY_BM25_CACHE_MAX_USERS` retirée des gabarits et de `.env`, `.env.prod` (sauvegarde `LIA-sauvegardes/env-avant-lexical-20261221`, comptes seuls affichés) ; rangée BM25 du tableau 14 retirée ; cartes vivantes : brique `t.embeddings` (chemin et module `store` retirés, « BM25 » → « tsvector » dans les six langues, `--restamp`) ; Ruling : `task deps:lock` exige uv 0.13.10 (hôte en 0.12.18) → uv épinglé installé dans un venv jetable du scratchpad et passé par `UV=`, sans toucher l'outillage global ; Ruling : `retrieval.py` s'était retrouvé en CRLF après un passage du formateur du hook → remis en LF octet pour octet |
| T8 | fait | 21/12 | ADR-242 amendement 2026-12-21 + ligne `ADR_INDEX.md` ; règle de zone `files-and-documents.md` + `task docs:sync-agents` (budget 112 077 / 115 488 octets) ; `HYBRID_SEARCH.md`, `GUIDE_RAG_SPACES.md`, `ARCHITECTURE.md`, `METRICS_REFERENCE.md`, `GRAFANA_DASHBOARDS.md`, `GETTING_STARTED.md`, `docs/knowledge/14_rag_spaces.md`, description du réglage ; FAQ q5 six langues (`lint:i18n` OK, vitest `src/components/faq` 137 passed) ; mesures en dev, 7 recherches réelles par `retrieve_rag_context` dans `lia-api-dev` (espace système 733 passages, compte de 158) : `lexical_ms` 7 à 27, `database_ms` 25 à 69, `embed_ms` 211 à 337, aucun échec lexical ; `EXPLAIN (ANALYZE, BUFFERS)` : mot rare par `ix_rag_chunks_lexemes` (0,095 ms), mot courant par parcours limité (0,157 ms), meilleur 0,033 ms, N 0,5 ms ; TOAST : 0 bloc pour N, le mot rare et le classement, 17 par exécution pour le mot courant = des mots stockés hors ligne (8 sur 894 compressés), jamais un vecteur (aucune colonne vecteur dans ces requêtes) ; portes : intégration `rag_spaces` + actes de consentement → 343 passed, 1 failed (`test_corpus_is_generation_scoped` testait la méthode supprimée) → réécrit en `test_lexical_scores_are_generation_scoped`, puis 54 passed ; `task lint` : toutes les étapes vertes sauf la couverture des cartes lue dans l'index git (« module store »), levée à l'indexation ; `task lint:frontend` → exit 0 ; `task lint:docs:preview` → exit 0 | Revue à froid, constat corrigé : le remplissage ATTENDAIT un passage verrouillé par une autre transaction (règle `CLAUDE.md` : une ligne consommée par un planificateur se prend en `FOR UPDATE SKIP LOCKED`) — test rouge (délai de 20 s dépassé) puis vert : écriture par CTE `FOR UPDATE OF chunk SKIP LOCKED` dans l'ordre des identifiants, et un lot qui n'écrit rien arrête l'appel (pas de boucle sur un passage tenu ailleurs) ; test d'un passage sans mot ajouté au remplissage. À surveiller en DG2 : `lexical_ms` à l'échelle de la production (le comptage N lit le tas du périmètre ; banc 16 à 28 ms sur le poste pour 37 852 passages). Fichiers neufs à indexer (lot 1a) : `apps/api/src/domains/rag_spaces/{lexical_terms,lexical_fill}.py`, `apps/api/src/infrastructure/database/consent_witness.py`, la migration `2026_12_21_0445-83b4d093f81b_rag_chunk_lexemes.py`, `apps/api/tests/helpers/rag_passages.py`, `apps/api/tests/unit/domains/rag_spaces/test_lexical_terms.py`, `apps/api/tests/integration/domains/rag_spaces/test_lexical_{column,fill,search}.py` ; suppressions à indexer : `apps/api/src/infrastructure/store/`, `apps/api/tests/unit/infrastructure/store/`, `test_bm25_revision_{cache,lifecycle}.py` |
| T9 | fait | 21/12 | `test_mail_provenance.py` → rouge (module absent, déplacé le temps de l'exécution) puis 17 passed : propriété sur 12 graines (fils de 3 à 12 messages, corps de 50 à 2 500 caractères, lignes longues coupées en plein milieu, titres « ## Agenda », un expéditeur vide, un message sans date ; oracle par DÉCALAGES dans le texte rendu, indépendant du code) + 5 cas nommés ; mutation : 4 mutants tous attrapés (sans contrôle du recouvrement, sans en-tête propre, sans repli d'ouverture, premier en-tête au lieu du dernier) | limites dites dans le module : un message sans date n'a pas d'instant (trié en tête par le rendu, il ne gouverne rien après lui) ; deux messages d'un même expéditeur dans la même minute écrivent la même ligne d'en-tête ; neufs : `rag_spaces/mail_provenance.py`, `test_mail_provenance.py` |
| T10 | fait | 21/12 | unitaires → rouge (`KeyError: 'sent_at'`, libellé absent, comptes absents) puis 839 passed (`tests/unit/domains/rag_spaces` + outil) ; intégration `test_mail_provenance_retrieval.py` : passage d'ouverture ET dernier passage du troisième message étiquetés avec lui, document téléversé copiant une ligne d'en-tête jamais étiqueté → 2 passed, avec `test_lexical_search.py` 15 passed ; mutation : sans étiquetage → attrapé, tout document lu comme un mail → attrapé ; `task semantic:check` → exit 0 ; gardes prompts, sémantique, registre → 2 894 passed | `RAGRetrievedChunk.provenance` ; lignes `chunk_message` / `chunk_message_unsigned` dans `rag_context_format.txt` (mesure du 18/12 citée) ; deux lectures indexées dans l'instantané (`mail_document_ids`, `header_passages` filtré par `HEADER_OPENING_SQL`, défini à côté de l'expression Python) ; `rag_retrieval_complete` : `mail_candidates`, `mail_labelled` ; l'outil publie `sent_at` et `sender` (seulement pour un extrait de fil) et le manifeste les déclare en `description` (jamais chaînables) ; Ruling : les doubles de test des passages portent désormais un `document_id` réel (« mirror real data »), la valeur que l'étiquetage lit |
| T11 | fait | 21/12 | ADR-262 amendement 2026-12-21 + ligne `ADR_INDEX.md` ; règle de zone (une ligne qui nomme `mail_provenance.governing_header` et `mail_render._render_message`) + `task docs:sync-agents` ; `GUIDE_RAG_SPACES.md` (source mail) ; FAQ q11 six langues (`lint:i18n` OK, vitest FAQ 137 passed) + `docs/knowledge/14_rag_spaces.md` ; portes : `task lint:backend` → exit 0 ; `task test:backend:unit:fast` → 79 922 passed, 2 failed (les deux gardes lues dans l'index git, levées à l'indexation) ; intégration `rag_spaces` + actes de consentement → 328 passed ; `task lint:docs:preview` → exit 0 ; mypy strict des deux tests neufs (ajoutés à `TYPED_TESTS`) | Revue à froid, constat corrigé : une ligne de la forme d'en-tête dont l'instant n'existe pas (13e mois, décalage de 99 h), écrite par un tiers dans un corps, levait `ValueError` et aurait cassé TOUTE recherche dont un candidat la portait — test rouge puis vert : un tel instant est du texte, jamais un en-tête ni une erreur ; mutation rejouée sur le code remanié : 4 mutants attrapés. Fichiers neufs à indexer (lot 2) : `apps/api/src/domains/rag_spaces/mail_provenance.py`, `apps/api/tests/unit/domains/rag_spaces/test_mail_provenance.py`, `apps/api/tests/integration/domains/rag_spaces/test_mail_provenance_retrieval.py` |
| T12 | fait | 21/12 | `test_page_tables.py` → rouge (module absent) puis vert ; forme finale après la revue et le recensement de T14 : 25 passed (tableau à traits en lignes Markdown `\| a \| b \|` à sa place avec la ligne `\| --- \|`, facture de 13 lignes, tableau sans traits / paragraphe encadré / grille presque vide / deux colonnes / formulaire inchangés, ordre de lecture d'une page à deux colonnes gardé, mot à cheval sur un bord gardé ENTIER dans une cellule, mot collé au cadre gardé dans sa cellule, cellule en italique ou en gras lue par ses mots, coin d'en-tête vide sans `Col1`, `\|` dans une cellule échappé, mot que la lecture à tableau perdrait → lecture simple, aucun mot perdu sur neuf pages, rien imprimé — processus NEUF —, page sans tracé jamais soumise au chercheur) ; mutation : 10 mutants attrapés (tout tableau plausible, sans contrôle des mots, chercheur sur toute page, recommandation imprimée, tableau jamais écrit, blocs triés par position, texte de cellule de la bibliothèque, `\|` non échappé, sans ligne d'en-tête, mot placé par son bord gauche — d'abord SURVIVANT, d'où le cas du mot collé au cadre) | `document_ocr/page_tables.page_text` ; constantes `PDF_TABLE_MIN_DRAWING_ITEMS` (fixée en T14), `PDF_TABLE_MIN_ROWS`, `PDF_TABLE_MIN_COLUMNS`, `PDF_TABLE_MIN_FILLED_SHARE` ; décisions R-T12a et R-T12b ci-dessus |
| T13 | fait | 21/12 | `test_document_reading.py::TestPdfTables` → rouge (cellules une par ligne) puis vert : la porte de lecture sans OCR et le lecteur de format donnent les lignes Markdown ; `test_document_reading.py`, `test_bytes_text.py`, `tests/unit/domains/document_ocr` → 67 passed | `pdf_pages` garde la lecture simple pour décider « scan » et la lecture à tableaux pour le texte conservé ; `extract_text_pdf` lit par `page_text` (import au niveau du module : une importation locale cacherait l'arête au ratchet de couplage) |
| T14 | fait | 21/12 | `test_reread_pdf_tables.py` → rouge (module absent) puis 4 passed ; revue à froid : deux défauts de l'outil (relancé, il re-sélectionnait les PDF déjà relus ; un PDF à page scannée non lue aurait déclenché un OCR payant non estimé) → cas ajoutés, rouges puis verts ; mutation : 9 mutants attrapés. Recensement en production (lecture seule, agrégats, sonde jouée d'abord en dev, code du lecteur ENGENDRÉ depuis `page_tables.py`) : 56 PDF, 494 pages, 155 scannées, 339 à couche de texte, 97 pages à tableau (160 tableaux, 19 PDF) ; avec `to_markdown()` 57/97 pages gardaient tous leurs mots (40 repliées : italique `_mot_` 4, mots coupés au bord, et 13 tableaux sur 160 recevaient un en-tête inventé `Col1`), avec les cellules de `extract()` 66/97, avec les mots de la page placés par leur centre 97/97 → R-T12b ; moins de tracés sur une page à tableau : 3 → `PDF_TABLE_MIN_DRAWING_ITEMS = 3` (à 4, deux pages repliées) ; par page sur le Pi : comptage des tracés 1,8 ms médiane, lecture complète 105 ms médiane / 402 ms p95 / 868 ms max ; par PDF, surcoût de lecture 288 ms médiane / 2,35 s p95 / 11,5 s max (55 pages) ; le coût du chercheur ne suit pas le nombre de tracés (pages à tableau jusqu'à 1 100 tracés ; les plus lentes en ont 9 à 117) : aucun plafond de tracés possible. Dev : `python -m scripts.rag.reread_pdf_tables` dans `lia-api-dev` → 3 PDF examinés, aucun tableau, 0 retenu (le chemin remise en file → relecture → lignes dans les passages est prouvé par le test d'intégration sur la vraie porte de traitement, et sera rejoué en DG1 sur un PDF à tableau du compte de preuve). Documentation : ADR-400 amendement + ligne `ADR_INDEX.md`, `GUIDE_RAG_SPACES.md` (lecture des tableaux ; « BM25 » de la présentation corrigé), FAQ q3 six langues (contrôle d'intégrité du script : seule la réponse q3 change ; « tableaux quadrillés », la limite dite) + `docs/knowledge/14_rag_spaces.md`, règle de zone + `task docs:sync-agents`. Revue à froid du lot, deux constats de plus corrigés en TDD : une erreur de la bibliothèque sur une page faisait échouer tout le document (repli sur la lecture simple, type d'erreur journalisé seul) ; la couche simple était lue deux fois par page (`page_text(page, plain=…)`) ; et l'outil ferme son client Redis. Mutation finale : 12 mutants de `page_tables` attrapés. Portes : `task lint:backend` → exit 0 ; `task lint:docs:preview` → exit 0 ; `task lint:i18n` OK ; vitest FAQ 137 passed ; intégration `rag_spaces` + actes de consentement → 332 passed ; `task test:backend:unit:fast` sur l'état final → 79 952 passed, 3 failed (les trois gardes lues dans l'index git : imports suivis, chemins de code des documents vivants, cartes — levées à l'indexation). Fichiers neufs à indexer (lot 4) : `apps/api/src/domains/document_ocr/page_tables.py`, `apps/api/scripts/rag/__init__.py`, `apps/api/scripts/rag/reread_pdf_tables.py`, `apps/api/tests/unit/domains/document_ocr/test_page_tables.py`, `apps/api/tests/integration/domains/rag_spaces/test_reread_pdf_tables.py` | Décisions R-T14a à R-T14d ci-dessus ; arbitrage OUVERT : latence des lectures attendues (voir « Décisions ajoutées ») |
| T15 | fait | 21/12 | `test_corpus_revision_retirement.py` (schéma jetable de la base de test : l'état d'avant par la vraie migration `b25e4f6a0d93`, la descente de la table, de ses deux fonctions et cinq déclencheurs, les passages qui s'écrivent comme avant — insertion, modification, suppression, vidage —, puis le retour : autorité identique, chaque espace réensemencé à 0, une écriture qui fait avancer sa révision) → rouge (migration absente) puis 2 passed ; un premier vert manqué disait la vérité du test, pas du code : `to_regclass` voyait la table du schéma `public` de la base de test → requête bornée au schéma courant ; mutation : 4 mutants attrapés (table gardée, déclencheur d'espace gardé, pas de réensemencement, pas de déclencheur de vidage au retour). Migration `22910f87dbba` (descend `83b4d093f81b`, SQL du retour recopié de `b25e4f6a0d93`) ; retraits en UNE opération (script) : modèle `corpus_revision.py`, entrée de `registry.py`, règle de `user_data_map.py`, `tests/helpers/database_contracts.py` et ses deux appels de `tests/conftest.py`, `test_corpus_revision_migration.py` ; `TYPED_TESTS` (le test neuf y entre, mypy strict 0 erreur). Portes : `task db:migrate:replay-check` → exit 0 (chaîne rejouée, aucune dérive, `alembic check` vert) ; intégration `rag_spaces` → 293 passed ; actes de consentement → 40 passed ; garde de la carte des données + base → 127 passed ; dev : `docker restart lia-api-dev` → `alembic_version` = `22910f87dbba`, table absente, 0 déclencheur, API saine ; `task lint` → seul `lint:docs` rouge, lu dans l'index git (3 chemins vers l'outil de relecture non indexé) ; chaque porte relancée seule → `lint:backend`, `lint:hygiene`, `lint:mypy-debt`, `lint:cc`, `lint:cycles`, `semantic:check`, `lint:observability`, `lint:ci-parity`, `lint:lockfiles`, `lint:docs:preview` → exit 0. ADR-242 (point 6) et ADR-150 (note « remplacée ») + deux lignes `ADR_INDEX.md`. Revue à froid : rien d'autre ne nomme la table (code, cartes, docs vivantes) | Migration `22910f87dbba` EN DEV. Fichiers neufs à indexer (lot 1b) : la migration `apps/api/alembic/versions/2026_12_21_1630-22910f87dbba_drop_rag_corpus_revisions.py`, `apps/api/tests/integration/domains/rag_spaces/test_corpus_revision_retirement.py` ; supprimés à indexer : `corpus_revision.py`, `tests/helpers/database_contracts.py`, `test_corpus_revision_migration.py` |
| T16 | fait | 21/12 | `tests/unit/scripts/test_rag_bench.py` → rouge (paquet absent) puis 22 passed (découpage = `split_into_passages`, titre et section, document au-delà de la limite écarté, langue du nom de fichier ou du texte ; données gelées : chaque question a sa vérité, 434 + 125 aux comptes mesurés ; vérité tenue aux preuves citées — passage absent, preuve perdue, identifiant, hors sujet ; route lexicale = formule du produit, coupure rare, masque ; jumeaux de langue des guides ; couples : plus proches puis ajouts lexicaux jamais proposés deux fois) ; mutation : 6 mutants attrapés. Données gelées dans le dépôt : `questions_2026_12_18.jsonl` (559 questions, 268 Ko, documentation publique — une adresse `example.com` vient de l'ADR-195) et `gold_2026_12_18.json` (50 Ko), contrôlées avant écriture (ordre d'embedding, vérité, preuves). Rejeu : `task rag:bench:corpus` → corpus `main` 37 852 passages (1 151 documents, 2 écartés) et `fresh` 1 236, IDENTIQUES au 18/12 champ par champ ; vecteurs du 18/12 recopiés de la sauvegarde ; `task rag:bench:pairs -- main` → 16 982 couples (13 020 plus proches, 3 962 lexicaux dont 72 justes, contre 45 avec l'ancien BM25), `-- fresh` → 4 802 (1 052 lexicaux, 20 justes) ; plus proches identiques au 18/12 aux égalités exactes près (passages dupliqués, au 30e rang). `task rag:bench:embed -- fresh --ceiling-usd 1e-9` dans l'image de dev → démarrage, prix calculé, arrêt au plafond, 0 $ dépensé. mypy strict des 6 fichiers → 0 erreur ; `task lint:backend`, `task lint:docs:preview`, `task lint:hygiene` → exit 0 | Décisions : R-T16a les questions `fresh` cherchent la documentation ET les guides (le banc « all » du 18/12 : `jev_pairs_fresh` du 18/12 en était une copie) ; R-T16b la route lexicale du banc est celle du produit en mémoire (`lexical.rare_cap` / `rare_weight` extraits, mêmes termes), égalités dans l'ordre du corpus — les couples lexicaux ne sont plus ceux du 18/12 ; R-T16c `RAG_LEXICAL_CANDIDATES = 10` (interface du lot 3) et `RAG_SEMANTIC_POOL_FACTOR = 3` (le `limit * 3` de `retrieval.py`) dans `core/constants.py` ; R-T16d le plafond `--ceiling-usd` borne UNE exécution, le registre garde le cumul. Fichiers neufs à indexer (lot 5a) : `apps/api/scripts/rag_bench/{__init__,common,corpus,embed,pairs}.py`, `apps/api/scripts/rag_bench/README.md`, `apps/api/scripts/rag_bench/data/questions_2026_12_18.jsonl`, `apps/api/scripts/rag_bench/data/gold_2026_12_18.json`, `apps/api/tests/unit/scripts/test_rag_bench.py` |
| T17 | fait | 21/12 | Porte vérifiée en lecture seule : les créneaux de dev sans modèle stocké suivent `JEV_DECISION_MODEL` = `jev-1.16.0`. `test_jev_registry.py` (deux usages déclarés, un créneau partagé, interrupteurs à faux par défaut, seule l'observation déclare une fenêtre), `test_jev_gates.py` (paire version-seuils : `useful` 0,30 dans `SHIPPED`), `test_constants.py` (93 constantes), `test_jev_fallback_agreement.py` (le terme comparé vit dans `rag_spaces/jev_rerank.py`) → rouges puis verts ; llm_config unitaires 530 passed | `ObservationWindow`, `JevUsageSpec.observation_window`, usages `passage_rerank_observation` (observe, fenêtre 7 jours / 120 recherches) et `passage_rerank` (« reranked »), créneau `jev_passage_rerank` (délai 2 s), quatre réglages système, deux portes `useful` (comparée pour l'observation seule) ; R-T17a |
| T18 | fait | 21/12 | `test_jev_rerank.py` (question, lecture) → rouge (module absent) puis vert : état nommé par clé, deux conditions par passage, textes identiques demandés une fois, au plus `JEV_PASSAGE_RERANK_MAX_PASSAGES`, libellé mot pour mot celui de `_batch_trial`, ordre par la somme puis par le rang, plancher du cliché de l'opération, jumeau lu sur la réponse de son texte, réponse partielle ou échouée → aucune lecture | deux fichiers de questions `prompts/v1/jev_passage_*_question.txt` (JSON Noul, règles « données » et « seul »), lus par `core.prompt_store`, `PromptName` ; `read_rerank` pur ; R-T18a, R-T18b |
| T19 | fait | 21/12 | `test_jev_rerank.py` (service et branchement) → rouge puis vert : les deux éteints ne demandent rien, l'application sert l'ordre JEV sur le run du tour, échec / délai / plafond / réponse incomplète servent l'ordre livré (« failure », « timeout », « skipped », « unread »), l'application seule demande quand les deux sont allumés, l'observation répond sans attendre puis demande en arrière-plan sur un run à elle et compare chaque passage aux cinq servis, une annulation passe ; recherche système jamais reclassée, candidats lexicaux lus seulement quand un usage demande ; mutation : 12 mutants attrapés ; rag_spaces unitaires 855 passed ; intégration `similarity_of` (génération et dimensions de la requête seules, cosinus exact) ajoutée en revue | `jev_rerank.py` (`rerank_plan`, `rerank_or_observe`, `_apply`, `_observe`) ; `retrieval._ordered` / `_ranked` / `_lexical_keep`, `_lexical_candidates` ; `RAGChunkRepository.similarity_of` ; R-T19a à R-T19d |
| T20 | fait | 21/12 | Serveur : `test_jev_observation_window.py` (aucune observation, 3 jours et 54 recherches, 7 jours, 120 recherches au 2e jour, usage sans fenêtre) et intégration `test_jev_observation_span.py` → rouges puis verts. Web : `JevObservationCounter.test.tsx` (les trois états en anglais et en français, aucune ligne sans fenêtre) → rouge puis vert, tests JEV 48 passed, puis réglages 2 915 passed ; `pnpm type-check` → exit 0 ; parcours `smoke/settings-jev.spec.ts` (treize usages, compteur « Observation : jour 3 sur 7 · 54 recherches sur 120 » lu, image gardée) → 2 passed à 1 280 et 320 px, sur une construction neuve servie à part (le port 3000 est celui du conteneur de dev) ; écran regardé à l'image | `JevObservationWindow`, `observation_span`, `JevUsageStatus.observation_window` ; `types/jev.ts`, `jev-families.ts`, compteur de `JevUsageRow` (texte, icône décorative, ton de succès pour « OK ») ; clés six langues ; R-T20a, R-T20b |
| T21 | fait | 21/12 | `test_jev_practices_requalify.py` → rouge (5 échecs « usage sans banc ») puis 33 passed : premier passage servi juste ou faux, passage servi pour un message hors sujet compté faux, plancher lu au niveau donné, ligne aux clés désordonnées refusée, plancher lu des deux côtés niveau par niveau. Lecture gratuite des lignes du 18/12 (`requalify.py --usage passage_rerank,passage_rerank_observation`, conteneur de dev) : 829 requêtes, 0 réponse refusée ; premier juste 82 % (validation, deux variantes) / 80 % (corpus neuf), dans les cinq 98 % / 100 % ; aucun bon passage écarté de 0,10 à 0,55 (un à 0,60), hors sujet 0,52 passage à 0,30 ; bon passage le plus bas 0,55 (neuf) / 0,81 (validation) ; `--plan` liste les deux variantes pour une version suivante | `requalify_readings.rerank_of` / `rerank_reading`, `requalify.floor_levels`, `two_sided` pour les deux bancs ; R-T21a |
| T22 | fait | 21/12 | Rejeu « forme production » en dev, compte de preuve, deux documents publics indexés dans son espace (guide des espaces, recherche hybride), cinq questions : éteints → 2, 5, 5, 5, 5 passages ; observation → même ordre servi (5/5), 5 « observed » dans `jev_outcome_daily`, compteur « jour 1 sur 7, 5 sur 120 » ; application → 5 « reranked », 1, 2, 5, 4, 1 passages servis (le plancher écarte), premier passage inchangé 5/5 ; 10 appels JEV dans `token_usage_logs` sur le compte de preuve, 0,0031 € ; les deux éteints à la fin. Ordre mélangé (`batch15_shuffled`, 227 requêtes, 0,0609 €, budget annoncé ≈ 0,10 $) : premier juste 83,3 % contre 82,6 %, dans les cinq 97,2 % contre 97,9 % (144 questions), aucune place favorisée (−0,002 / −0,005) → l'ordre livré reste (R-T22a). Documentation : ADR-325 amendement 2026-12-21, ADR-242 amendement 2026-12-21 (b), deux lignes `ADR_INDEX.md`, `JEV_INTEGRATION.md` (section, plus aucun compte figé des créneaux), dossier `docs/superpowers/qualification/jev-passage-rerank-2026-12/README.md`, `measured.md` et `lia-map.md` de la compétence, `GUIDE_RAG_SPACES.md` (étape 8), FAQ q5 six langues (« seuls, les mots rares… » + le reclassement) et `docs/knowledge/14_rag_spaces.md`, règle de zone + `task docs:sync-agents`. Revue à froid du lot : cinq constats corrigés (R-T18b, R-T19c, R-T19d, R-T20a, R-T20b ; tests rouges puis verts) et un piège de mesure (R-T21a). Portes : `task test:backend:unit:fast` sur l'état final → 80 046 passed, 4 failed (les quatre gardes lues dans l'index git : imports suivis, liens et chemins des documents vivants, cartes — levées à l'indexation ; le cliquet des cycles, rouge au premier passage complet sur `agents<->rag_spaces`, est vert : R-T18b) ; intégration `rag_spaces` + `llm_config` → 348 passed ; chaque partie de `task lint` lancée seule → exit 0 (`lint:backend` avec les quatre modules de test entrés dans `TYPED_TESTS`, `lint:frontend`, `lint:i18n`, `lint:mypy-debt`, `lint:observability`, `lint:cycles`, `lint:cc`, `lint:hygiene`, `lint:lockfiles`, `lint:ci-parity`, `lint:wake`, `lint:deps`, `semantic:check`, et `lint:docs:preview` ; `lint:docs`, qui lit l'index, signale 4 liens et 3 chemins vers des fichiers neufs) ; `task test:frontend` (PowerShell) → 29 161 passed, 3 failed, tous dans `styles/__tests__/chat-layout.guard.test.ts`, dus à `styles/globals.css` modifié à 05 h 54 hors de ce chantier (non touché) ; parcours `settings-jev` → 2 passed. | Fichiers neufs à indexer (lot 3) : `apps/api/src/domains/rag_spaces/jev_rerank.py`, `apps/api/src/domains/agents/prompts/v1/jev_passage_answers_question.txt`, `apps/api/src/domains/agents/prompts/v1/jev_passage_useful_question.txt`, `apps/api/tests/unit/domains/rag_spaces/test_jev_rerank.py`, `apps/api/tests/unit/domains/llm_config/test_jev_observation_window.py`, `apps/api/tests/integration/domains/llm_config/test_jev_observation_span.py`, `apps/web/src/components/settings/__tests__/JevObservationCounter.test.tsx`, `docs/superpowers/qualification/jev-passage-rerank-2026-12/README.md` |
| DG1 | fait | 21/12 | Porte levée par le propriétaire (« DG1 : je ne comprends pas ce qui bloque, fais », 20 h 45) : fichiers neufs NON indexés, seules restent rouges les gardes qui lisent l'index git. Avant : les deux points en suspens traités (budget des lectures attendues, gardes CSS — R-DG1a, R-DG1b). Dev reconstruit depuis l'arbre de travail (`task dev:detach` → exit 0) : API saine, 0 redémarrage, SQLAlchemy 2.0.59 (au niveau du verrou), `alembic_version` = `22910f87dbba` = l'unique tête, `/ready` 200. Mots des passages : 981 remis à NULL (dev, donnée dérivée) à 20:09:17 UTC, remplis par la maintenance au tick suivant (63 s d'attente, 384 ms de travail, 2 lots) ; avant → après : table 2 640 → 2 640 kB, index vectoriel 10 176 → 10 176 kB, GIN 3 000 → 3 184 kB ; autovacuum et autoanalyse passés seuls 23 s après la fin (aucun ANALYZE à lancer). Projection pour la production (≈ 45 000 passages, Pi 2,7 fois plus lent) : ≈ 45 s de travail en lots de 500 sous le budget de 30 s par tick, soit deux à trois ticks de 120 s. PDF : une facture fictive à tableau indexée sur le compte de preuve (ligne de tableau présente), un passage remis « comme avant » ; `reread_pdf_tables` → 1 retenu, 1 page à tableau, 39 jetons (5e-06 €) ; `--apply` → remis en file, relu par le reaper au tick suivant (117 s, traitement 1,04 s), revenu `ready` avec la ligne ; second compte rendu → 0 retenu, 1 déjà lu. Bout en bout sur le compte de preuve, par le flux HTTP réel (R-DG1c) : tour pipeline, observation allumée → HTTP 200, 12,3 s, outil `search_user_documents_tool`, 2 recherches (`rag_retrieval_complete` : embed 321 / 314 ms, base 34 / 26 ms, lexical 20 / 13 ms, mails étiquetés 0 / 0 candidats) observées en arrière-plan ; tour ReAct, application allumée → HTTP 200, 21,4 s, 2 recherches reclassées (20 et 17 candidats, lexicaux compris ; 2 et 1 passages lexicaux servis ; premier passage changé une fois) ; `jev_outcome_daily` +2 « observed », +2 « reranked » (lus après le vidage de 30 s du processus d'API) ; dépense sur le compte de preuve (`jev_passage_rerank` 2 appels 0,00075 €, observation 2 appels 0,00049 €) ; écran JEV : observation « jour 1 sur 7 · 7 sur 120 », les deux usages éteints, moteur du compte rétabli, session supprimée. `task ci:fast` partie par partie : les 14 parties de `lint` → exit 0 (`lint:docs`, qui lit l'index git, remplacé par `lint:docs:preview`) ; `test:backend:unit:coverage` → 80 056 passed, 4 failed (les quatre gardes qui lisent l'index git) ; `test:markers`, `mobile:test`, `test:deploy`, `test:install:hermetic` → exit 0 ; `test:frontend:coverage` → 29 166 passed, 1 failed (la garde des imports suivis : `./css-text` neuf, non indexé), couverture 89,2 % des instructions, 83,68 % des branches, 87,18 % des fonctions, 90,71 % des lignes, au-dessus des seuils (relancée avec le rapport même en échec : un premier passage avait aussi vu `focus-ring.guard` dépasser 15 s sous la charge de la couverture, vert seul en 2,6 s puis vert au second passage) | Base du déroulé de DG2 : remplissage des mots en quelques minutes sans geste ; relecture des PDF par l'outil puis le reaper (un tick de 120 s) ; contrôle de l'autoanalyse après le remplissage |
| DG1 (relecture) | fait | 22/12 | Question du propriétaire avant DG2 (« sincèrement satisfait ? générique, optimal, fiable, robuste ? ») : relecture ciblée de ce qui tourne à chaque recherche et à chaque lecture. DEUX défauts trouvés et corrigés en TDD, UNE exposition mesurée (décisions R-DG1d à R-DG1g ci-dessus). Vérifié sans défaut : une recherche dont le reclassement écarte tout rend un contexte vide comme une recherche sans résultat ; lire les deux interrupteurs coûte 2,8 ms médiane par recherche en dev (deux usages éteints) ; une requête pleine (25 passages de 1 000 caractères) passe sous les limites du fournisseur en français, chinois, japonais et identifiants denses (encodeur réel du transport : 7,2 k, 20,5 k, 25,4 k, 16,9 k jetons estimés pour 32 k) ; les deux requêtes d'étiquetage des mails lisent par l'index `document_id` (au plus 25 documents) ; aucune clé retirée ne reste dans un `.env` vivant (`extra="ignore"` de toute façon). Preuve en dev : un PDF à tableau déposé par le vrai point d'envoi (compte de preuve) → 201, texte stocké avec la ligne du tableau ; pièce et fichier retirés. Parcours `settings-jev` rejoué sur une construction de l'arbre final → 2 passed. `task db:migrate:replay-check` → exit 0 avec la migration d'un autre chantier chaînée derrière les nôtres (voir DG2). Portes : `task test:backend:unit:fast` → 80 341 passed, 12 failed : les 4 gardes qui lisent l'index git, et 8 échecs d'AUTRES chantiers en cours cette nuit dans l'arbre partagé (extraction mémoire : `test_measure_extraction_selectivity` ×4 et `test_extraction_prompt_doctrine` ×1, prompt modifié à 00 h 06 ; `test_tool_capacity_proof` ×2, script modifié à 01 h 32 ; budget de `CLAUDE.md`, règle mémoire modifiée à 00 h 29) — aucun dans un fichier de ce chantier ; intégration espaces + configuration JEV + pièces jointes + analyse des mails + actes sur les documents → 587 passed ; `lint:backend`, `lint:mypy-debt`, `lint:cycles`, `lint:cc`, `lint:hygiene`, `semantic:check` → exit 0 ; `lint:docs:preview` → rouge sur la seule carte de l'ADR-415 (français modifié par le chantier mémoire, traductions à refaire), liens, chemins, orphelins et faits cités à 0 | Dépense de la relecture : 0,0612 € (variante `batch15_steered`). Fichiers neufs en plus : `apps/api/tests/helpers/pdf_tables.py` |
| DG1 (relecture 2) | fait | 22/12 | Question du propriétaire (« les améliorations RAG valent-elles pour les souvenirs, et ailleurs ? ») : inventaire des recherches par vecteurs (souvenirs, journal, rappel des échanges : vecteurs seuls ; outils : autre problème) et mesure en PRODUCTION, lecture seule, agrégats — 112 messages réels du 9 au 21/12 rejoués contre 73 faits : 95 sans aucun souvenir servi (plancher 0,70), 56 dont le souvenir le plus proche est entre 0,65 et 0,70, 30 avec un souvenir partageant un mot distinctif non servi (26 pour le rappel des échanges). Candidats, non jugés : une mesure JUGÉE est proposée au propriétaire avant tout changement (hors de ce plan). En chemin : R-DG1h (l'apostrophe termine un mot). Portes : `test_lexical_terms.py` 45 verts ; unitaires `rag_spaces` et `scripts` 1 600 verts ; intégration `rag_spaces` 297 verts ; Ruff, Black, MyPy sur les fichiers touchés ; `task lint:docs:preview` exit 0. Constat hors chantier, signalé, non corrigé : le résumé de heartbeat écrit dans le store (`startup/agents.py`, `write_proactive_context`) paie un vecteur que nul ne relit. | |
| Mesure jugée (souvenirs) | fait | 22/12 | Accord du propriétaire le 22/12 (plafond 1 €). En PRODUCTION, lecture seule (`transaction_read_only: on` lu à chaque passage ; aucune écriture en base, dans Redis ni au registre de dépense), il n'en sort que des identifiants et des nombres. Un seul compte mesurable : 68 faits, 112 messages du 11 au 21/12, 7 616 paires. Quatre lectures de TOUTES les paires (0 inutile, 1 en rapport, 2 nécessaire) : le niveau de modèle qui répond, deux fois sans raisonnement dans deux ordres et une fois en raisonnant ; le grand niveau de l'instance, une fois. Accord entre lectures MODÉRÉ (kappa 0,45 à 0,74) : les chiffres absolus dépendent du juge, les sens non. Deux références : nécessaire à la majorité des quatre lectures (37 paires, 26 messages), nécessaire selon le grand juge (100 paires, 53 messages). AUJOURD'HUI (plancher 0,70) : 27 souvenirs servis à 17 messages ; 8 des 26 messages (10 des 53) reçoivent un souvenir nécessaire ; 74 à 78 % des souvenirs servis sont en rapport avec le message. PLANCHER 0,65 : 240 servis (jusqu'à 19 pour un message), 28 à 44 % en rapport. ROUTE DES MOTS : 62 souvenirs de plus, dont 2 à 7 nécessaires et 11 à 12 en rapport ; rien de plus comme source de candidats d'un juge : elle ne se transpose PAS aux souvenirs. JEV (un Noul par souvenir sur les 12 plus proches ; formulation « souvenir » écrite avant la mesure, NON qualifiée) : sépare bien mieux que la similarité (AUC 0,967 à 0,978 contre 0,785 à 0,845 sur 1 378 paires candidates) ; au seuil 0,7 : 98 servis, 20 des 26 (35 des 53) messages atteints, 72 à 91 % en rapport ; au seuil 0,5 : 144 servis, 21 des 26 (42 des 53), 60 à 83 %. La formulation livrée pour les passages, mot pour mot : AUC 0,918 à 0,976 (au niveau de l'autre sur « nécessaire à la majorité », en dessous sur les trois autres références). Deux tirages : 1,5 à 1,7 % des décisions changent ; 2 300 à 2 400 jetons et 141 ms médians par requête (p95 191 ms). LIMITES : un compte, onze jours ; les juges sont des modèles ; le message est jugé seul, comme la recherche le voit ; la recherche par personne désignée du tour n'est pas rejouée ; 8 des 37 (26 des 100) paires nécessaires sont au-delà du 12ᵉ rang ; 3 messages sans lecture du grand juge (réponses illisibles). DÉPENSE : 0,175 € (0,168 en production, 0,007 de répétition sur le dev avec un corpus fictif), non inscrite aux registres de LIA. Lignes, scripts et agrégats : `LIA-sauvegardes/2026-12-18_cohere-rag-analyse/mesures/2026-12-22_souvenirs/jugee/`. Rien n'est construit : la suite est une décision du propriétaire, hors de ce plan. Le 22/12 à 12 h 42 il confie la conception à une session DÉDIÉE (« souvenirs choisis par JEV », ouverte ce jour) ; cette session-ci n'y touche pas. | |
| Hors plan : résumé de heartbeat | fait | 22/12 | Accord du propriétaire le 22/12 (« retire l'écriture du résumé de heartbeat => ok »), après explication : écrit dans le store depuis la v1.0.0, relu par rien (la documentation disait « write-only v1 »), seul écrit indexé du store (un appel d'embedding par notification). RETIRÉ : l'appel dans `heartbeat/proactive_task.py`, le câblage du port au démarrage (`startup/agents.py`) et à l'arrêt (`startup/shutdown.py`), les deux fichiers `heartbeat/continuity.py` et `infrastructure/proactive/context_sink.py` (SUPPRIMÉS : à indexer comme suppressions). La continuité réelle est inchangée : message archivé dans la discussion, fenêtre des notifications récentes (`heartbeat_notifications`). Tests : six fichiers allégés de leur neutralisation, un test du port supprimé, un réécrit pour la passerelle seule ; aucun test neuf (un retrait n'a pas de comportement à épingler). Documentation : ADR-357 amendement 2026-12-22 et index, `docs/ARCHITECTURE.md`, `docs/technical/SMS_INGESTION.md` ; en chemin, la source « Memories » du heartbeat disait encore « LangGraph Store » dans trois documents alors que c'est la table `memories` : corrigé. Portes : Ruff, Black, MyPy sur les fichiers touchés ; unitaires heartbeat, démarrage et proactivité 1 223 verts ; intégration `test_sms_heartbeat.py` 3 verts ; `task lint:docs:preview` exit 0 ; gardes de premier niveau 3 933 verts et 5 rouges, tous sur l'index git (fichiers neufs non indexés de plusieurs lots), aucun ne nomme un fichier du retrait ; sur le dev, l'application s'importe et redémarre saine. Lignes déjà en base : INTACTES (une par compte, effacées avec le compte). Signalé, non traité : plus rien n'écrit de valeur indexée dans le store, son chemin sémantique reste sans usage. | |
| Observation en dev : lecture du compteur « OK » | fait | 23/12 | Le propriétaire signale l'écran JEV du dev : « OK : assez observé pour décider » (observation allumée par lui le 22/12 à 01 h 16 UTC, application éteinte). Lecture seule, agrégats (MCP `postgres-dev`, Loki du dev). Compteur : 218 recherches observées (7 le 21/12, 207 le 22/12, 4 le 23/12, jours UTC) pour 120 demandées, jour 3 sur 7 : c'est le VOLUME qui dit OK. Issues : `observed` seule, aucun échec ; `token_usage_logs` (créneau `jev_passage_rerank`) : 218 appels d'observation, tous `success`, médiane 193 ms, p95 395 ms, maximum 581 ms, 0,049 € en tout (≈ 0,0002 € la recherche), `jev-1.16.0`. Par compte : compte de preuve 203 (7 preuves de DG1 ; 101 le 22/12 entre 14 h et 16 h UTC, lancées hors du chemin de requête : aucune ligne dans Loki, et aucun appel de cette session à ces heures ; 95 par des tours de chat aux heures des deux bancs annoncés par la session « Souvenirs choisis par JEV »), compte administrateur du dev 15. Cause : une recherche dans les espaces part à CHAQUE tour de chat d'un compte qui a un espace actif (porte `fetch_user_rag_context`), donc un banc d'un autre chantier compte. Journaux (`rag_rerank_completed` joint à `rag_retrieval_complete` par `request_id`), 112 des 218 : 100 recherches où l'ordre livré ne sert aucun passage (JEV n'en garde aucun dans 97 ; dans 3, compte administrateur, il servirait 3 passages lexicaux) ; 12 recherches où des passages sont servis (55 passages) : aucune vidée, premier passage changé dans 6, 30 passages servis par JEV (2,5 la recherche contre 4,6), un passage lexical gardé dans 1. Compteurs des 218 : 2 223 passages jugés, 2 110 sous le plancher 0,30 (1 695 à zéro), 56 entre 0,20 et 0,39 ; accord avec les cinq livrés 2 101 sur 2 228 ; 89 passages servis aujourd'hui sont sous le plancher, 38 désaccords au-dessus. | Le « OK » du dev ne vaut PAS porte de T23 : deux corpus de 88 et 158 passages, 12 recherches avec passages, surtout des tours de bancs, et l'observation ne sait pas quel passage était le bon. Il confirme le mécanisme (aucun échec, latence et coût du 18/12). La porte de T23 reste le compteur de PRODUCTION après DG2 (autre base, compteur à zéro) ; le compte rendu de décision dira d'abord combien de recherches avaient des passages à reclasser. Ne pas allumer l'application sur le dev partagé sans l'annoncer aux autres sessions : elle appelle JEV dans le tour et change les passages servis à leurs bancs. |
| DG2 | en cours | 23/12 | Déploiement fait PAR LE PROPRIÉTAIRE, depuis l'arbre de travail (conteneurs recréés le 23/12 à 02:47 UTC, image de l'API construite à 02:36 UTC ; « j'ai déployé en prod », 03 h 55 locale). Suite côté agent, en lecture seule, chaque sonde jouée d'abord sur le dev (session PostgreSQL `default_transaction_read_only = on`). CE QUI TOURNE : API et web `healthy`, 0 redémarrage, `/ready` 200, `python -m scripts.validate_settings` exit 0, sortie réseau et socket Docker OK, empreinte de construction du web `20261223T023205Z` ; étiquettes 7.1.0 et `149bbc08b` (elles nomment le commit, pas les fichiers) ; onze fichiers du chantier dans l'image, empreintes sha256 IDENTIQUES à l'arbre (`jev_rerank.py`, `lexical_terms.py`, `lexical_fill.py`, `lexical.py`, `retrieval.py`, `mail_provenance.py`, `page_tables.py`, `proactive_task.py`, `startup/agents.py`, `jev_registry.py`, `reread_pdf_tables.py`) ; quatre fichiers retirés absents (`heartbeat/continuity.py`, `proactive/context_sink.py`, `corpus_revision.py`, `store/bm25_index.py`) ; `alembic_version` = `0ee340e9929e` = l'unique tête de l'arbre (migrations des autres chantiers comprises). MOTS DES PASSAGES : remplis SEULS par la maintenance en cinq passages, de 02:51:06 à 02:59:19 UTC (6 923, 9 500, 10 500, 12 000 puis 6 262 = 45 185 passages, 91 lots, 139,9 s de travail ; DG1 projetait ≈ 45 s : le Pi a mis trois fois plus, sans gêne) ; 733 passages de plus écrits par la porte d'écriture (FAQ réindexée au démarrage, qui a aussi remplacé 75 passages déjà remplis) ; à 02:59:40 : 45 843 passages, 0 sans mots ; autoanalyse passée seule à 02:59:35, `n_mod_since_analyze` = 0 (aucun `ANALYZE` à lancer) ; tas 79 Mo, index vectoriel 350 Mo, GIN des mots 25 Mo, total 861 Mo. TABLE DES RÉVISIONS : 0 table, 0 fonction, 0 déclencheur `rag_corpus_revision*`. JOURNAUX depuis le démarrage (16 min, 5 964 lignes) : 0 erreur, 1 avertissement d'uvicorn, aucun `rag_lexemes_fill_failed` ni `rag_lexical_scoring_failed`. OBSERVATION JEV : `JEV_PASSAGE_RERANK_OBSERVATION_ENABLED` = true depuis 02:56:34 UTC (allumée par le propriétaire), aucune ligne pour l'application (éteinte), créneau `jev_passage_rerank` sans surcharge (défaut du code, `jev-1.16.0`) ; aucune recherche d'un compte depuis le démarrage, donc aucune observation encore. PDF, compte rendu `python -m scripts.rag.reread_pdf_tables` dans `lia-api-prod` (67 s, rien remis en file, aucun appel payant) : 41 PDF natifs examinés, 1 original absent, 1 avec une page que l'OCR lirait (laissé), 0 déjà relu, 17 retenus, 95 pages à tableau, 845 passages actuels, 181 875 jetons d'embedding estimés, 0,02552 €. Mémoire du conteneur API 16 min après le démarrage : 3,47 Gio sur 8. RELECTURE DES PDF APPLIQUÉE sur l'accord du propriétaire (« ok », 23/12, 04 h 06 locale), ligne de commande rejouée d'abord sur le dev : `--apply` lancé à 03:09:25 UTC → 17 documents remis en file sur 17 retenus ; tous revenus `ready` à 03:12:52 (traitement de 03:11:48 à 03:12:39, aucune erreur, aucune reprise) ; passages de ces 17 documents 845 → 882 ; passages de PDF portant une ligne de tableau Markdown 181 → 425, documents qui en portent 6 → 23 ; 0 passage sans mots ; facturé : 40 lignes d'embedding, 181 875 jetons, 0,02552 € sur un compte, soit EXACTEMENT l'estimation ; second compte rendu : 0 retenu, 17 déjà relus. Ce « déjà relu » est une égalité exacte avec les passages que le découpage produirait (`split_into_passages`) : il dépend donc de la version du découpeur. La montée de la famille LangChain du 23/12 (autre chantier, `langchain-text-splitters` 1.1.2 → 1.2.0, annoncée à 06 h) est MESURÉE sans effet sur le découpage : empreintes des deux roues égales à celles des verrous ; les 7 fonctions du chemin au même arbre syntaxique, à un décorateur `@override` près ; 4 824 découpages identiques sur 1 206 textes (les Markdown de `docs/` et sept cas construits, 30,5 millions de caractères, quatre couples taille/recouvrement dont le 1000/200 de LIA, 599 153 passages) ; à confirmer par le compte rendu, en lecture seule, après la mise en production qui portera cette montée (attendu : 0 retenu). Seconde étape de la montée le 23/12 après-midi (langchain-core 1.9.3, langchain 1.5.3, langgraph 1.3.0, lus dans le manifeste et les deux verrous) : `rank-bm25` toujours absent, `langchain-text-splitters` toujours 1.2.0 ; sur le dev, les 3 tours de preuve de cette montée (compte de preuve, 16:22 UTC) ont chacun déclenché une observation des passages aboutie — 3 appels `success`, médiane 182 ms, `observed` du jour 9 → 12 : recherche, appel JEV en arrière-plan, lecture et inscription tiennent sous LangGraph 1.3.0. Le chemin APPLIQUÉ en ligne n'y a pas été rejoué (éteint sur le dev partagé) ; il partage l'appel et la lecture. Journaux après la relecture : 0 erreur ; un avertissement du planificateur à 03:12:01 (la tâche à intervalle « Erase expired private focus content » a manqué son heure de 1,7 s pendant que quatre PDF se lisaient ; elle repasse à l'intervalle suivant ; autre zone, non traité). PREMIÈRES OBSERVATIONS, lues le 23/12 à 12:42 UTC, 9 h 55 après le démarrage (mêmes conteneurs, 0 redémarrage, `alembic_version` inchangé, les onze fichiers toujours identiques à l'arbre ; sondes en lecture seule, chacune rejouée d'abord sur le dev) : 9 recherches de 2 comptes, chacune seule dans sa requête, toutes lancées par l'injection automatique d'un tour — l'outil de recherche de documents n'est nommé dans aucune (4 tours de chat, 4 hors requête HTTP, 1 à la fin d'une session Live) ; 8 servent au moins un passage (34 passages), 1 n'a aucun candidat. Durée d'une recherche (`rag_retrieval_duration_seconds`) : 1,23 s en moyenne, 8 sur 9 sous 2 s, AUCUNE au-delà de 5 s (c'était 41 % le 18/12) ; par étape : vecteur médiane 398 ms (max 528), base 266 ms (max 1 543), mots 217 ms (max 1 417). Mails : 182 candidats, 182 étiquetés. Observation : 8 observées, 0 échec (aucun `rag_rerank_unavailable`, `rag_rerank_unobserved`, `rag_rerank_record_failed`, `rag_lexical_scoring_failed`, `rag_lexemes_fill_failed`) ; `jev_outcome_daily` : 8 `observed` ; registre : 8 appels `success` sur un compte, 0,00404 € (≈ 0,0005 € la recherche ; 12 843 jetons en moyenne, 14 965 au plus), `jev-1.16.0` ; latence depuis le Pi : appel seul médiane 249 ms, p95 361 ms (`token_usage_logs.latency_ms`), décision entière 367 ms en moyenne, 7 sur 8 sous 0,5 s, 8 sur 8 sous 1 s (`jev_decision_duration_seconds`). CE QUE L'APPLICATION AURAIT FAIT de ces 8 recherches (`rag_rerank_completed` : 186 passages jugés, 11 à 25 par recherche, 122 sous le plancher 0,30) : aucun passage gardé dans 4 (25, 25, 25 et 11 jugés) alors que l'ordre livré en sert 1 à 5 ; dans les 4 autres, 8 à 23 passages gardés, premier passage changé 4 fois sur 4, un passage lexical servi dans 2 (8 passages). Les journaux ne disent pas de quoi parlait un message : la justesse de ces 4 retraits n'est PAS mesurée. Mémoire du conteneur API : 4,38 Gio sur 8 à 9 h 55 (3,47 à 16 min). | RESTE : contrôles à 7 jours (part des recherches au-delà de 5 s, était 41 % ; mémoire, était 6,5 Go sur 8 ; part des mails étiquetés), à lire sur un même conteneur : si une mise en production arrive avant le 30/12 à 02:47 UTC, arrêter la fenêtre à son instant, la relever avant que la rétention des métriques ne l'efface, et dire la fenêtre lue — elle recrée le conteneur, dont la mémoire repart de son niveau de démarrage, et elle porterait au moins deux autres chantiers annoncés le 23/12, la montée de la famille LangChain/LangGraph et l'élagage de l'historique des points de contrôle LangGraph (actif par défaut), dont l'effet sur ces deux mesures est DÉDUIT, non mesuré ; compte rendu de décision au « OK » du compteur de PRODUCTION ; après la mise en production qui portera la montée LangChain : compte rendu de relecture des PDF, en lecture seule (attendu : 0 retenu). NON MESURÉ : les tailles d'avant le remplissage en production (le déploiement n'a pas été lancé par l'agent). Constat d'avant le déploiement, au 22/12 : la tête de l'arbre est `35eb3a80c073` (seed Claude 5.6, autre chantier), chaînée sur `22910f87dbba` : la production tourne l'arbre de travail, donc DG2 déploie AUSSI les autres chantiers non commités de l'arbre (accueil V1, avatars 3D, surface Claude 5.6, extraction mémoire et troncature en cours ce 22/12) — leur état est à faire confirmer par le propriétaire avant tout déploiement. RÈGLE DU PROPRIÉTAIRE du 23/12 (01 h 13 et 01 h 18, dite à la session « souvenirs choisis par JEV », lue en mémoire par cette session le 23/12 vers 13 h 40) : « des applications à activer plutôt que des observateurs », pas d'attente, analyse après coup ; il l'a appliquée aux souvenirs (leur usage qui applique est allumé en production depuis le 23/12 à 02:56:39 UTC, lu). Elle va contre l'attente du « OK » écrite ici (son choix B du 18/12, antérieur), et l'observation, quel que soit son volume, ne dira pas si un retrait du plancher était juste : proposé au propriétaire le 23/12 d'allumer l'application sans attendre le compteur (T23), puis un lot qui rend durables les comptes de l'application et retire l'observation (T24) — décidé par l'acte : application allumée par lui le 23/12 à 13:29:34 UTC (ligne T23) ; le lot reste proposé. Pour le contrôle « au-delà de 5 s » : depuis cet instant `rag_retrieval_duration_seconds` compte le reclassement dans la durée d'une recherche |
| DG2, contrôles (lecture à 37 h 30) | lu ; lecture à 7 jours encore possible jusqu'au 30/12 | 24/12 | Question du propriétaire à 17 h 13 (« tout est finalisé de ton côté ? »). Production, lecture seule, du 24/12 16:19 à 16:24 UTC, 37 h 30 après le démarrage ; sondes de `mesures/2026-12-23_dg2/` : celles du 23/12 inchangées, quatre neuves répétées d'abord sur le dev ou sur un journal fictif aux résultats connus. MÊMES conteneurs que le 23/12 (démarrés à 02:47:35 UTC, 0 redémarrage, `healthy`, aucun arrêt pour mémoire), `/ready` 200, réglages acceptés, `alembic_version` `0ee340e9929e`. RECHERCHES (`rag_retrieval_duration_seconds`, total depuis le démarrage) : 38, de 2 comptes ; 1 au-delà de 5 s, soit 2,6 % (c'était 41 % le 18/12), aucune au-delà de 10 s, 33 sous 2 s, moyenne 1,37 s. La recherche lente : le 24/12 à 05:30:38 UTC, une tâche planifiée hors requête (personne n'attend), première recherche après 10 h 45 sans aucune — vecteur 1 375 ms, base 3 410 ms dont mots 3 038 ms. Même motif à froid, moins marqué, le 23/12 à 05:30 (base 1 543 ms, mots 1 417) et à 18:00 (1 189 et 1 008) ; en usage suivi les mots coûtent 80 à 290 ms. Étapes des 38 : vecteur médiane 363 ms, base 202 ms, mots 131 ms (les mots sont lus DANS la lecture de base). Sur 270 146 lignes : aucun `rag_lexical_scoring_failed`, `rag_lexemes_fill_failed`, `rag_rerank_unavailable`, `rag_rerank_unobserved`, `rag_rerank_record_failed`, `rag_injection_failed`. MAILS : 534 candidats, 534 étiquetés. RECLASSEMENT APPLIQUÉ depuis le 23/12 à 13:29 UTC : 28 recherches, 28 `reranked` (`jev_outcome_daily` : 24 puis 4), aucun retour à l'ordre livré ; 28 appels `success`, médiane 274 ms, p95 504 ms, 0,01472 € ; décision entière 350 ms en moyenne, 26 sur 28 sous 0,5 s, 28 sous 1 s. Contexte ajouté d'office : 11 recherches, 40 passages servis, 3 sans passage (15, 1 et 0 passages au-dessus du seuil de similarité). Recherches demandées par le tour : 17, toutes du 23/12 entre 13:30 et 13:53 UTC, AUCUNE depuis ; 2 sans passage (l'ancien comportement, que T26 corrige). MÉMOIRE de l'API (cAdvisor, un relevé par minute, 2 254 relevés depuis le démarrage, limite 8 Gio) : dernier relevé 4,50 Gio, plus bas 3,33 ; par tranches de 6 h le plus haut va de 4,2 à 4,9 Gio, SAUF un épisode le 23/12 de 17:38 à 18:54 UTC — 76 minutes à 5 Gio ou plus, 34 à 5,5 ou plus, 5 à 6 ou plus, pic 6,42 Gio à 18:27 UTC — puis retour au niveau d'avant (deux relevés à 5,0 et 5,1 Gio à 20:50 et 20:52 UTC). | Les relevés ponctuels (3,47 Gio à 16 min, 4,38 à 9 h 55, 4,5 à 37 h 30) CACHAIENT ce pic : la mémoire d'un conteneur se lit par son maximum sur la fenêtre. Cause du pic NON attribuée. Lu au journal de l'API (noms d'événements et de modules, comptes) sur 17:30 → 19:00 UTC, comparé au reste du journal : aucun événement de lecture, d'indexation ou de recherche de documents n'y est sur-représenté (2 recherches en tout, celles de deux tâches planifiées) ; ce que la fenêtre a de plus que le reste : deux tours ReAct de tâches planifiées, la téléphonie (seule occurrence des 37 h), les connexions au pool des serveurs MCP personnels (49 contre 223 dans tout le reste), des appels HTTP sortants (`httpx2`, 190 lignes contre 899). Autre zone : signalé au propriétaire, non traité. La fenêtre de 7 jours court jusqu'au 30/12 à 02:47 UTC ; une mise en production la ferme (conteneur recréé). OUTIL : `scripts/deploy/deploy.local.ps1` a changé de forme le 24/12 (une table de machines et la machine de production nommée à part, pour la migration de la production vers une autre machine — autre session) ; `prod_run.py` s'arrêtait proprement (« hostname contains invalid characters »), il lit maintenant les deux formes (7 cas fictifs, refus compris) et dit la machine visée (`target` : pi5, arm64, 4 cœurs). La machine de répétition de la migration n'est PAS la production : lire `target` avant toute mesure. Sondes neuves : `dg2_search_steps.sh`, `dg2_prom_memory.sh`, `dg2_prom_memory_peak.sh`, `dg2_window_events.sh`. Le même jour, sur l'arbre : règle de T26 intacte après les écritures des autres sessions (136 tests du lot verts à 12 h 24 et à 17 h 13 ; phrase d'aide de l'usage présente dans les six langues). CAUSE DU COÛT À FROID DES MOTS, mesurée le 24/12 entre 17:50 et 17:53 UTC (`dg2_lexical_count_plan.sql`, plan d'exécution lu en lecture seule, types de nœuds, durées et blocs seulement) : le comptage des passages du périmètre, que la route des mots demande à CHAQUE recherche (`lexical.score_lexical`, `count(lexemes)`), se fait par un parcours séquentiel de TOUTE la table — 10 226 pages, 80 Mo — parce qu'un compte y tient 44 854 des 45 789 passages (14 espaces) : 34 ms quand les pages sont en mémoire, des secondes quand elles n'y sont plus (les 3 s du 24/12 à 05:30). `count(*)` prend le même plan : aucun index ne porte à lui seul le compte, les espaces et le modèle. Piste NON engagée (une migration, à mesurer avant et après) : compter par un index couvrant, ou par différence avec l'index des passages en attente. |
| T23 | fait | 23/12 | Bascule faite PAR LE PROPRIÉTAIRE depuis l'écran JEV : observation éteinte à 13:29:29 UTC, application allumée à 13:29:34 UTC, plancher inchangé (0,30), sans attendre le compteur (8 observations sur 120), selon sa règle du 23/12. Contrôle en lecture seule à 14:41 UTC (sondes rejouées d'abord sur le dev ou sur un journal synthétique aux résultats connus) : 22 recherches en 5 tours de chat d'un compte, 22 `reranked` dans `jev_outcome_daily`, AUCUN retour à l'ordre livré (ni délai, ni plafond, ni échec), 0 erreur ; registre : 22 appels `success`, 0,01206 € (≈ 0,00055 € la recherche, 13 947 jetons en moyenne) ; durée ajoutée : appel seul médiane 269 ms, p95 504 ms, décision entière 358 ms en moyenne, 20 sur 22 sous 0,5 s, 22 sous 1 s ; durée d'une recherche, reclassement compris : 1,19 s en moyenne, 20 sur 22 sous 2 s, aucune au-delà de 5 s. INJECTION AUTOMATIQUE (la première recherche de chaque tour, 5) : 5 passages servis à chaque fois, 52 candidats sur 121 sous le plancher, premier passage changé 4 fois sur 5. RECHERCHES DEMANDÉES PAR LE TOUR (les suivantes, 17 ; l'outil demande jusqu'à 10 passages, 30 passent le seuil de similarité) : 67 passages servis ; 8 en servent 6 (c'est le budget de 2 000 jetons qui coupe) ; 9 en servent moins que ce budget (0, 0, 1, 1, 2, 3, 3, 4, 5), dont 2 AUCUN (tour de 13:30 UTC, les 25 textes jugés sous le plancher) ; 295 candidats sur 575 sous le plancher. Les chiffres du tour de 13:51 UTC recoupent ceux de l'analyse « page partielle » d'une autre session. La justesse de ces retraits n'est PAS mesurée (questions non lues). Le propriétaire a dit sa demande de ce tour le 23/12 à 16 h 05 : une page présentant TOUT le contenu d'un ensemble de 13 documents (138 passages). Pour une demande exhaustive, aucun passage de l'ensemble n'est à écarter : dans ce tour le plancher en a coûté 6 à 8 (deux recherches demandées à 3 et 1 passages au lieu de 5 ou 6), les plafonds au moins 112 (5 passages à l'injection, 5 ou 6 par recherche demandée sous le budget de 2 000 jetons, 26 servis en tout). Aucun tour de chat en production entre 13:53:45 et 15:07:44 UTC (relu trois fois). PREUVE DU CHEMIN APPLIQUÉ SOUS LA MONTÉE DE LA FAMILLE (dev, 23/12 ; langgraph 1.3.0, langchain-core 1.9.3, langchain 1.5.3) : le propriétaire a allumé l'application et éteint l'observation sur le dev à 16:53:02 UTC, puis joué 3 tours (17:12 à 17:17 UTC) : 4 recherches, 4 `reranked`, aucun retour à l'ordre livré, aucune erreur, appel médian 226 ms (max 299), 26 passages servis, 62 candidats sur 129 sous le plancher. DÉFAUT TROUVÉ par cette preuve et CORRIGÉ (R-T23a) : la décision d'une recherche demandée par l'outil, qui ne nomme aucun run, s'inscrivait sur un run à part, hors de son tour — 1 sur 4 sur le dev, 17 sur 22 en production (0,00944 € tracés et imputés au compte, mais absents du coût de leur tour) ; `jev_rerank._accounting_run` donne désormais le run de l'appelant, sinon celui de la comptabilité dans laquelle la recherche tourne QUAND elle est celle du même compte (le prédicat que la porte de décision applique pour s'y joindre : aucune seconde comptabilité ne s'ouvre sur le run d'un autre), sinon un run propre. Deux tests rouges puis verts (`test_application_asked_without_a_run_joins_the_turn_it_runs_in`, puis, à la relecture à froid, `test_application_never_joins_the_accounting_of_another_person`), plus une garde du repli hors de toute comptabilité ; `test_jev_rerank.py` 37 verts ; unitaires des espaces et de la configuration JEV 1 449 verts ; gardes transverses 103 verts. Prémisse MESURÉE sur le dev : la recherche de l'outil tourne bien dans la comptabilité de son tour (le tour qui lance l'outil porte 4 lignes d'embedding de requête contre 2 pour les deux autres, aucune ligne d'embedding hors d'un tour) ; la ligne JEV corrigée elle-même n'a pas encore été lue sur un tour réel (aucun tour depuis la correction, 17:37 UTC) ; Ruff, Black et MyPy (options de la porte) sur les deux fichiers ; `lint:cycles` exit 0 (22 cycles, dans la base). `lint:cc` ROUGE sur l'arbre partagé (213 fonctions à CC ≥ 15 contre 212 en base) : aucune dans `jev_rerank.py`, les deux du domaine (`sync_folder_background`, `retrieve_rag_context`) préexistent — lot d'une autre session en cours. Correctif NON déployé : la production garde le défaut jusqu'à la prochaine mise en production ; sa preuve réelle est à lire au prochain tour du dev qui lance une recherche par l'outil. Sur le dev, `RAG_SPACES_RETRIEVAL_LIMIT` vaut 10 depuis la recréation des conteneurs (16:47 UTC) avec le budget resté à 2 000 jetons : l'injection y sert 7 passages, pas 10. | CONSTAT DE CONCEPTION : une erreur du plancher n'a pas de rattrapage — la recherche que le tour demande passe par le même plancher que l'injection, alors que le plancher a été décidé et mesuré pour UN cas (un message hors sujet qui recevait cinq passages), sur des questions à une seule bonne réponse. Proposé au propriétaire le 23/12 : le plancher ne vaut que pour l'injection automatique, une recherche demandée reçoit l'ordre de JEV sans retrait (amendements ADR-325 et ADR-242 à écrire) ; recours immédiat sans déploiement : plancher à 0,00 sur l'écran JEV (borne basse de la porte), qui garde l'ordre et ne retire plus rien. SA décision attendue ; c'est l'arbitrage (b) de l'analyse « page partielle ». La ligne `rag_rerank_completed` ne dit ni les textes jugés ni les passages gardés : « gardés » ne se déduit pas de `candidates − floored` (plusieurs porteurs d'un même texte, candidats au-delà des 25 jugés) — à ajouter avec les comptes durables. Précision du 23/12 après 19 h 47 (lue dans le code et sur le dev, totaux seulement) : la base garde DÉJÀ par jour les issues du reclassement (`jev_outcome_daily`, issue `reranked`) et chaque note `useful` par centième (`jev_judgement_daily`), donc le nombre de textes jugés sous le plancher, lisibles sur l'écran JEV ; ne manquent que les faits par recherche (laissée sans passage, premier passage changé) et la séparation entre injection et recherche demandée. Piège de lecture : en mode appliqué la ligne du reclassement PRÉCÈDE celle de sa recherche, en observation elle la suit. |
| T26 | fait dans l'arbre, lu en réel sur le dev, NON déployé | 23/12 | Accord du propriétaire lu à 20 h 01 (« ok pour le point 1 mais synchronise toi… »). Synchronisation : la session du plan « documents entiers » n'écrivait dans aucun des fichiers communs, accepte `unasked`, n'a aucun paramètre de même sens dans son lot 1, et attend mon « fini » (envoyé après la revue à froid). Rouge : `test_jev_rerank.py` → 34 échecs (`unexpected keyword argument`) avant tout code de la lecture ; le branchement (`retrieval.py`) et le site d'appel (`response_context.py`) ont été écrits AVANT leurs tests, pour ne pas laisser le dev partagé servir une recherche cassée entre deux fichiers : leur preuve est par mutation. Vert sur l'état final : `test_jev_rerank.py` + `test_unasked_context_guard.py` 59 passed ; `tests/unit/domains/rag_spaces`, `llm_config`, `writing`, `tests/unit/scripts`, contexte de réponse, parité ReAct, outil de documents, gardes de journaux, de taille et de miroir : 2 885 passed (dernier passage, sur l'état final exact). Mutations en mémoire (greffon `mutate_plugin`, arbre jamais écrit) : 17 sur 17 attrapées, ligne de base 86 passed avant et après. Ruff, Black, MyPy strict (4 modules), porte des tests typés (2 fichiers), `task lint:cc` OK (212, dans la ligne de base), `claude_md_budget` 112 201 sur 115 488, miroir `AGENTS.md` à jour, `doc_audit --include-unstaged` 0 lien vivant cassé et 0 chemin périmé, `doc_facts` 0 dérive, `doc_language` 0 neuf, `doc_maps` à jour, parité des six langues OK (une valeur changée par fichier, vérifié feuille par feuille). `retrieval.py` : 564 → 569 lignes logiques (plafond 600). Dev, lecture seule à 19:59:47 UTC : depuis l'écriture du lot, 4 décisions de reclassement (19:50:27 → 19:51:45 UTC, un tour du banc de l'autre session), toutes inscrites sur le run de ce tour, qui porte sa ligne de réponse ; aucune sur un run à elle (avant la correction R-T23a : 1 sur 4). LECTURE RÉELLE COMPLÈTE, banc de la session « documents entiers » (15 tours réels, compte de preuve, corpus FICTIF de 54 documents en 3 espaces, 20 h 50 → 21 h 10, comptes transmis par elle) : 34 recherches, toutes `applied` ; 15 `unasked=True` (le bloc injecté : candidats 30 à 37, `floored` 196 en tout, jusqu'à 23 sur une recherche) et 19 `unasked=False` (l'outil : candidats 5 à 37, `floored` 25 en tout, au plus 7 sur une recherche, 10 recherches sur 19 en portent — au plus les 10 places des candidats lexicaux, comme la règle le veut) ; aucune recherche demandée vide (2 à 9 passages rendus, le budget de 2 000 jetons coupe sous les 10 demandés) ; `lexical_kept` 0 partout. Recoupé par moi en base à 20:20:40 UTC, lecture seule : 34 décisions de reclassement (19:50:27 → 20:10:29 UTC) sur 15 runs, AUCUNE sur un run à elle ; 19 lignes au-delà de la première de leur run, soit exactement les 19 recherches de l'outil : la correction R-T23a tient en réel (en production avant correction : 17 décisions sur 22 inscrites à part). Limite : corpus fictif, documents courts et semblables, une seule configuration de créneaux ; pas de comparaison à données égales avec la production. | Quatre défauts trouvés en route, corrigés : (1) ma première version gardait TOUT passage jugé dans une recherche demandée — un candidat lexical serait entré sans aucun filtre (ADR-242, amendement du 21/12 (b) : le plancher est sa seule porte) ; trouvé en relisant l'ADR avant d'écrire l'amendement, règle refaite par porteur, test et mutant dédiés ; (2) revue à froid : le banc `requalify_readings.rerank_of` appelait encore l'ancien nom du paramètre (cinq tests du banc l'attrapaient) ; (3) porte des tests typés : un `**dict` passé à `retrieve_rag_context` refusé, test réécrit ; (4) la garde lisait un mot-clé homonyme d'un autre module (`task_list_scope.py`) : elle reconnaît maintenant les appels de la recherche par leurs noms d'import. NON fait : aucune mesure payante de ma part (la lecture réelle vient du banc de l'autre session) ; `task lint` entier et suite unitaire entière non rejoués ; la justesse des passages gardés ou retirés n'est mesurée nulle part. Gardes rouges dans l'arbre partagé, pas de ce lot (relevées à 20 h 37) : imports de fichiers non indexés, cartes, liens des docs — sessions « boîte e-mail » et « montée » ; tests « real_browser » (pas de navigateur sur l'hôte). Fichier neuf à INDEXER : `apps/api/tests/unit/domains/rag_spaces/test_unasked_context_guard.py`. Le recours « plancher à 0,00 » sur l'écran JEV laisse aussi entrer les candidats lexicaux sans filtre : à dire au propriétaire s'il l'envisage. |
| T26, durcissement | fait dans l'arbre, NON commité, NON déployé | 24/12 | Question du propriétaire à 18 h 18 (« es tu sincèrement et honnêtement pleinement satisfait et convaincu ? est ce générique, optimal, fiable et robuste ? ») : relecture à froid du code tel qu'il est sur le disque. TROIS constats dans ce lot, corrigés en TDD. (1) « Une recherche demandée ne perd aucun passage admis » ne tenait que par deux nombres que rien ne liait dans le code : l'outil demande 10 passages au plus (`documents_tools`), une requête lit au moins les 15 premiers admis (`JEV_PASSAGE_RERANK_MAX_PASSAGES` moins les places lexicales) ; au-delà, un passage admis non lu n'était servi par aucune lecture, et mon test du 23/12 l'écrivait (« a search serves ten at most »), alors que le réglage du nombre de passages monte à 20. Désormais, demandée, la recherche sert les passages lus dans l'ordre de JEV, puis les admis non lus dans l'ordre livré (`jev_rerank._unread_admitted`) ; ajoutée d'office, un passage non lu reste dehors ; un candidat lexical non lu n'entre nulle part. `total_results` d'une recherche demandée redevient le nombre de passages admis. (2) La nature d'un candidat se lit à la grandeur de son rang (au-delà de 100 : lexical) : passé 100 passages admis (plusieurs générations, limite haute) un admis aurait été pris pour un lexical ; `retrieval._ranked` plafonne le rang d'un admis à `LEXICAL_RANK_BASE`. (3) La garde des appels ne lisait que le mot-clé : `unasked` ne se passe plus que par son nom, et un appel qui étale un dictionnaire se lit comme une déclaration non constante. En chemin, `read_rerank` était montée à 15 au cliquet de complexité (213 fonctions contre 212) : découpée en `_served`, `_left_out`, `_stays`, le découpage PROUVÉ EN MÉMOIRE avant d'être écrit (108 tests, 7 mutants), deux preuves d'autres sessions occupant le dev de 18 h 45 à 19 h 15. ROUGE vu avant le code : 6 échecs, ceux attendus (3 de lecture et de service, 1 de rang, 2 de garde). VERT sur le disque à 19 h 23 : tests du lot et du banc 108 passed ; Ruff, Black, MyPy strict (2 modules), porte des tests typés (2 fichiers) ; `task lint:cc` OK (212, dans la ligne de base) ; `retrieval.py` 567 lignes logiques, `jev_rerank.py` 326 (plafond 600) ; miroir `AGENTS.md` à jour, `doc_facts` 0 dérive, `doc_language` 0 neuf, `doc_audit --include-unstaged` 0 lien vivant cassé et 0 chemin périmé ; `claude_md_budget` 112 290 sur 115 488, rouge sur 3 lignes de règles de zone d'autres sessions (`web-ui.md`, `web.md`), aucune de ce lot. Mutations en mémoire sur le code écrit (`mesures/2026-12-23_dg2/mutants_2412.py`) : 17 sur 17 attrapées, ligne de base 68 passed avant et après. Suite large (espaces, configuration JEV, rédaction, scripts, outils, gardes) : 6 559 passed à 18 h 30 ; à 19 h 23, 6 534 passed et 45 échecs, tous dans `test_conversation_search_tools.py`, qu'une autre session réécrit ce soir. Suite unitaire ENTIÈRE (sélection de la tâche rapide, arbre de 18 h 50, 21 min) : 84 328 passed, 7 échecs, 1 erreur — 2 échecs étaient de ce lot (le cliquet de complexité, vert depuis le découpage) ; les autres lisent l'index git ou des travaux en cours ailleurs (imports de fichiers non indexés, liens et chemins des docs, budget des règles de zone, cartes, un test du Workboard dont le module n'était pas encore écrit). Dev : conteneur sain et modules importés à 19 h 23 ; les 4 tours réels d'une autre session sur le compte de preuve (18 h 55 → 19 h 09) ont tourné avec le code de 18 h 30, reclassement compris, sans incident. Docs : ADR-325 (amendement (c), règle 2 complétée), ADR-242 (amendement 2026-12-23 complété), `JEV_INTEGRATION.md`, `GUIDE_RAG_SPACES.md`, règle de zone + `task docs:sync-agents`. | CE QUI N'EST PAS OPTIMAL, mesuré, NON traité. (a) Par la session « veille Hindsight », rejeu gratuit sur le banc gelé : quand une recherche demande 10 passages, la requête ne lit que 15 à 25 des 30 admis, et le bon passage est parmi les lus pour 82,1 % des questions contre 84,0 % à 5 passages (86,4 % si tout le lot admis était lu) — c'est le coût de R-T19c. Le lot 1 de `2026-12-24-veille-hindsight-plan.md` y revient, sur l'accord du propriétaire donné à cette session à 18 h 58 ; convenu avec elle : elle fait ce lot EN ENTIER, `jev_rerank.py` et `retrieval.py` lui sont libres depuis 19 h 30, elle prévient avant sa première écriture et demandera une relecture à froid. Elle garde `_unread_admitted` pour ce qui ne tient pas dans la requête ; son invariant « un statut, jamais la route » remplacera le plafond du rang. (b) Le coût à froid des mots (ligne « DG2, contrôles »). (c) Une erreur du plancher sur le contexte ajouté d'office n'a de rattrapage que si le tour appelle l'outil de documents : un tour répondu sans outil n'en a pas, et la justesse de ces retraits sur des messages réels n'est mesurée nulle part (3 contextes sur 11 vidés en production depuis l'allumage). PIÈGE du greffon de mutation : ses trois parties sont séparées par « :: » — un texte de mutant qui finit par « : » est coupé de travers et la suite s'arrête (code 3, « NOT RUN ») : lire la sortie avant de conclure. Écritures annoncées aux sessions actives à 18 h 25. |
| T24 | à faire | | | version suivante : retrait de l'observation provisoire |
| Suite proposée : tout le lot admis jugé, et des candidats par document | préparée le 24/12, retenue par le propriétaire, non engagée | 24/12 | `2026-12-24-veille-hindsight-plan.md`, lot 1. Mesuré gratuitement le 24/12 sur le banc gelé (374 questions avec réponse) : le bon passage est parmi ceux qu'UNE requête juge pour 314 questions à la limite 5, 307 à la limite 10 (coût de R-T19c), 323 quand tout le lot admis est jugé, 335 avec les candidats par document | présence parmi les jugés, pas « servi » ; touche `retrieval.py` et `jev_rerank.py`, comme T24 : l'un après l'autre, jamais ensemble ; constat envoyé à cette session le 24/12 à 18 h 32 |
| T25 | facultatif | | | lot 5b |
