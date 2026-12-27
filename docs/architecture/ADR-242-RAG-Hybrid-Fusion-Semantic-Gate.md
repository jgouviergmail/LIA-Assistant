# ADR-242: RAG hybrid fusion — gate on the semantic score, BM25 as a bounded bonus

**Status**: Accepted (2026-08-22)
**Deciders**: LIA core team
**Technical story**: embedding-stack review 2026-08-22 (gemini-embedding-2 evaluation), which found a live production defect in the RAG fusion instead

## Context

RAG Spaces scored a chunk as `alpha * semantic + (1 - alpha) * bm25_normalised`
(prod: `alpha = 0.7`), then dropped anything below `RAG_SPACES_RETRIEVAL_MIN_SCORE`
(prod: `0.55`). Two properties of that formula combined into a severe defect.

**1. BM25 was normalised by the corpus-wide maximum.** `score / max(scores)`
awards `1.0` to the best lexical match in the space *whatever its absolute
quality*. On a query whose language does not match the documents — the normal
case for LIA, whose FAQ corpus is English and whose users write French — BM25 is
pure noise, and that noise still received the full `1 - alpha = 0.30`.

**2. The threshold was compared against an alpha-shrunk score.** A chunk with no
lexical overlap tops out at `0.7 * semantic`, so passing a threshold documented
as `0.55` actually required `0.55 / 0.7 = 0.786` in cosine terms — well above the
median of a *correct* answer (0.733 measured). Measured on the real `lia-faq`
corpus: **36% of correct answers cleared the semantic threshold and were then
pushed under it by the fusion.**

Reproduced on the live production database on 2026-08-22, running the production
code path:

```
Q: « C'est quoi un espace de connaissances ? »
   semantic top-1 = "What are Knowledge Spaces?"   sem=0.683   ← the answer
   fusion          [DROP] hyb=0.478 (sem=0.683 bm25n=0.000)
                   [KEPT] hyb=0.660 (sem=0.575 bm25n=0.857)  "How LIA sees you…"
   → retrieve_rag_context returned 1 chunk: the wrong one.

Q: « Est-ce que mes données sont chiffrées ? »
   the 5 relevant chunks all [DROP] at hyb 0.438-0.473, bm25n=0.000
   → retrieve_rag_context returned 0 chunks.
```

A third, independent defect compounded it for one of the 6 supported languages:
`tokenize_text` matched `[\w']+`, and `\w` matches Han characters, so an entire
Chinese sentence tokenized to **one** token. BM25 degenerated into
exact-sentence matching and scored 0 on every real query, while the
max-normalisation still handed `1.0` to an arbitrary chunk.

## Decision

**1. `min_score` gates on the semantic score, before any lexical signal.** The
setting recovers the meaning its name and documentation always claimed, and it
means the same thing whether or not the query shares vocabulary with the
documents. Gating first also skips the BM25 index build entirely on a turn that
matched nothing — the common case, since user-document RAG runs on every turn.

**2. BM25 becomes a bounded re-ordering bonus**: `score = semantic + beta * bm25n`
with `RAG_SPACES_BM25_BONUS_WEIGHT = 0.05` replacing `RAG_SPACES_HYBRID_ALPHA`.
It can promote an exact-term match over a near-tie; it can never admit or evict
a chunk. Max-normalisation is kept — a chunk's lexical bonus should express its
standing in the whole space — but it is now bounded by `beta` instead of
deciding relevance.

**3. `RAG_SPACES_RETRIEVAL_MIN_SCORE` moves 0.55 → 0.62**, recalibrated on the
raw semantic axis.

**4. `tokenize_text` splits space-less scripts into character bigrams**
(CJK ideographs, kana, hangul), leaving space-separated scripts untouched.

**5. One global threshold, not a per-language table.** The optimum is flat across
all six languages (the 10th percentile of a correct answer's score spans
0.610-0.696 over 12 measured corpus/language combinations), so six constants
would add drift risk for no gain — and they would be unkeyable anyway, since a
document's language and a query's language are independent.

### Rejected: admitting chunks on strong lexical evidence alone

A union branch (`semantic >= gate OR bm25 >= 0.6 * max`) recovers +14 points on
artificial rare-token queries, but it re-creates the very defect being fixed one
scope down: on an off-topic turn the corpus-wide BM25 maximum is itself noise.
Measured injection per irrelevant turn: 1.05 → 2.75 (`lia-faq`) and 0.30 → 3.60
(`how.fr.md`). Rejected.

## Consequences

Measured through the shipped code path, on the real `lia-faq` corpus (356
chunks) and per-language prose corpora, with 740 native queries:

| Scenario | before | after |
|---|---|---|
| FAQ (EN docs), fr queries | 0.525 | **0.867** |
| FAQ, en | 0.883 | **0.950** |
| FAQ, de | 0.533 | **0.883** |
| FAQ, es | 0.425 | **0.867** |
| FAQ, it | 0.450 | **0.842** |
| FAQ, zh | 0.208 | **0.817** |
| FR documents, fr queries | 0.707 | **0.827** |
| DE documents | 0.608 | **0.873** |
| ES documents | 0.662 | **0.896** |
| ZH documents | 0.075 | **0.887** |
| chunks injected per off-topic turn | 1.25 | **0.88** |

Recall rises in all six languages and noise falls, so the change is strictly
better on both axes. Two costs are accepted and stated:

- **Rare-token exact-term queries lose ~5 points** (0.820 → 0.770 measured on
  three-rare-token queries). That class is the least representative of a
  conversational assistant, and `search_documents` covers explicit document
  search.
- **Turns that legitimately match now inject more chunks** (they previously
  injected too few, or none). `RAG_SPACES_MAX_CONTEXT_TOKENS` still caps the
  prompt budget.

`RAG_SPACES_HYBRID_ALPHA` is deleted rather than deprecated: leaving a setting
that no longer influences anything is the failure mode the codebase already
forbids for dead code.

The debug panel now publishes the threshold it enforced — `min_score` is drawn
as a tick on every score bar and named in the empty-result message — so "why was
this chunk dropped" is answerable from the panel alone. The `relevance` score
tiers move 0.70/0.50 → 0.75/0.68, because nothing below the gate can reach a bar
any more and the old boundaries left the `low` tier unreachable.

## Alternatives considered

- **Reciprocal Rank Fusion.** Scale-free, and the best of the classic fusions
  measured (FAQ-FR 0.783 vs 0.525 for the old formula), but still below a plain
  semantic gate (0.883) because it lets a noisy lexical ranking reorder a sound
  semantic one.
- **Normalising BM25 over the candidates instead of the corpus.** Measured
  0.517 on FAQ-FR — the same lie, one scope down.
- **Dropping BM25 entirely.** Simpler, and best on paraphrase queries, but it
  gives up the case BM25 exists for: exact-term search, where BM25 alone scores
  1.000 against 0.720 for semantic-only.
- **Migrating to `gemini-embedding-2`.** Evaluated in the same review and
  rejected: it ignores `task_type` entirely (identical vectors for
  `RETRIEVAL_QUERY` and `RETRIEVAL_DOCUMENT`), costs 33% more, is ~9% slower,
  requires re-embedding every vector and re-calibrating nine thresholds, and
  measured *worse* than `gemini-embedding-001` on monolingual French prose
  (R@5 0.800 vs 0.950) — the shape of most user documents in production.

## Amendment 2026-12-21 — the lexical road reads the passages' words in the database

**Why.** Measured in production on 2026-12-18 (read-only aggregates): 41 % of the
searches of seven days took more than five seconds, 30 % more than ten. Every API
worker rebuilt an in-memory BM25 index of a whole space before scoring, after each
published document and at each worker start: the BM25 cache counters read 43
builds for 58 reuses over the same seven days, a cold search took 10 to 12 s
against 0.6 to 1 s warm, and an index weighed about 240 MB per worker (dev
measure). The bench of 2026-12-18 (37,852 passages of the public documentation,
plan `docs/superpowers/plans/2026-12-18-rag-espaces-analyse.md`) measured the
road below at 16 to 28 ms per question on the workstation, with a recall equal to
or better than the in-memory index.

**Decision.**

1. A passage stores its words: `rag_chunks.lexemes`, a `tsvector` written by ONE
   door, `RAGChunkRepository.bulk_create_chunks`, from the application's own
   tokenizer (`rag_spaces/lexical_terms.py`, Decision 4's bigrams included).
   PostgreSQL's text-search parser is not used: it splits identifiers and has no
   Chinese (recall 25 % on identifier questions, bench). The database stores and
   matches the terms, never parses them.
2. A word weighs only when it is RARE in the searched scope (one owner's spaces
   of one generation): held by at most a share of the scope's passages
   (`RAG_LEXICAL_RARE_SHARE`), never fewer than a floor (`RAG_LEXICAL_RARE_FLOOR`),
   so a small account keeps its frequent words. A passage scores the sum of the
   inverse document frequencies of the rare words it holds; a candidate's bonus is
   its score over the best of the scope — Decision 2's normalisation over the
   whole space, kept. Measured on 24 corpus sizes: as good as or better than the
   in-memory BM25 in 23.
3. The counts run in the semantic search's own REPEATABLE READ snapshot
   (`rag_spaces/lexical.score_lexical`), under a savepoint: a failure leaves the
   semantic results serving and logs the error's TYPE alone (an SQL error's text
   quotes the question's words, ADR-317). The query forms are the measured ones:
   one capped count per term, then one CASE sum filtered by the rare words; a
   question keeps at most `RAG_LEXICAL_QUERY_MAX_TERMS` terms (every bench
   question whole; a pasted page keeps its longest terms). A weight of zero asks
   nothing of the database.
4. The dimension predicate (`vector_dims`, which reads every vector of the scope)
   is written only when a model name holds two dimensions in the searched spaces.
5. The migration adds the column empty; the passages stored before it are filled
   by the leader's maintenance tick (`rag_spaces/lexical_fill.py`), in batches
   under a time budget, never by the migration (every pending migration runs in
   one transaction, inside the container's start budget). A pending passage is
   neither counted nor scored; a passage without a word holds the EMPTY vector.
   Measured in dev: 894 passages in 416 ms; the vector index kept its size (an
   update that leaves a vector unchanged adds a heap reference to its existing
   pgvector element).
6. Removed: the in-memory index (`infrastructure/store`), the `rank-bm25`
   dependency, `MEMORY_BM25_CACHE_MAX_USERS`, the three `memory_bm25_*` metrics and
   their dashboard row. Where a search spends its time is the `embed_ms`,
   `database_ms` and `lexical_ms` fields of the `rag_retrieval_complete` line.
   The per-space corpus revisions that kept that index fresh (ADR-150, owner
   decision 2026-11-21) are dropped by migration `22910f87dbba`, with their two
   functions and five triggers; its downgrade restores them as `b25e4f6a0d93`
   created them, every space seeded.
7. A column the row's own content derives is declared on it
   (`info={DERIVED_FROM_ROW: True}`) and left out of a consent's witness
   (`infrastructure/database/consent_witness.witnessed_row`): the maintenance
   writing the words between a confirmation's preview and its act made deleting
   or moving a document or a space refuse as stale (ADR-263, measured in the
   integration suite); a change of the passage's TEXT still requires new consent.

## Amendment 2026-12-21 (b) — with the Jev reranking on, lexical candidates enter under its floor

**Why.** Read on the bench, the lexical road's best passages added to the fifteen
nearest raised the right passage within the five from 80.8 % to 84.8 % once a Jev
request ordered them (ADR-325 amendment 2026-12-21,
[record](../superpowers/qualification/jev-passage-rerank-2026-12/README.md)).

**Decision.** When a reranking usage asks (`rag_spaces/rerank_offer.reranking_asks`), the
search also reads the lexical road's best passages outside the semantic pool
(`RAG_LEXICAL_CANDIDATES`), in the same snapshot, and hands them to Jev beside the
admitted passages. They pass no semantic gate: Jev's floor alone admits them. They are
`RAG_LEXICAL_CANDIDATES` in all: a space serving several embedding generations offers each
generation's best in turn (`rerank_offer.merged`), and the request never gives them more
than that room (`jev_rerank.rerank_request`) — unasked, the nearest passages would not be
served.
Switched off, nothing changes — Decision 1's gate, Decision 2's bonus, the served five. A search of
the system spaces is never reranked.

## Amendment 2026-12-22 — an apostrophe ends a word

**Why.** The tokenizer kept the keyboard's apostrophe inside a word (`l'urssaf`) and cut
on the typographic one (`l’urssaf` gave `urssaf`): one question was searched by different
terms depending on what typed it, and an elided article or a possessive hid its word from
a passage that writes it alone (a table cell, a heading). Read on the frozen bench, lexical
road alone: the right passage is among the lexical best for 163 then 164 of the 374
questions of the documentation and 88 then 89 of the 125 of the guides (with the corpus
rewritten in typographic apostrophes: 163 then 164, 89 then 89). No gain is measured on
these questions, which carry several rare words each: the change is made for what the
bench does not hold — a short question whose rare word follows an elision — and because
the terms are stored.

**Decision.** Both apostrophes end a word (`lexical_terms._TOKEN_PATTERN`): `l'urssaf` is
stored and searched as `urssaf`, `john's` as `john`. It is made before any instance stored
a word (amendment 2026-12-21, Decision 5): a later change of what a word is leaves every
stored passage unmatched until its words are written again, and takes a migration that
empties the column.

## Amendment 2026-12-23 — a search asked for loses none of the passages it admitted

**Why.** With the Jev reranking applied, its floor left passages out of every search
alike. Read in production on 2026-12-23, the day it was switched on: 2 of the 17 searches
the turns asked for through the documents tool served no passage, every text their
request judged being under the floor — and a search asked for has nothing to ask again
with (ADR-325 amendment 2026-12-23 (c)).

**Decision.** When somebody asked for the search, Decision 1's gate is again the only one
an admitted passage passes: reranked, the passages the semantic gate admitted are all
served, in Jev's order, none left out — the ones a request had no room to read follow, in
the shipped order. The floor leaves an admitted passage out of one
context alone — the documents a message is given unasked, which their caller declares
(`retrieve_rag_context(unasked=True)`). Amendment 2026-12-21 (b) stands whole: a lexical
candidate passed no semantic gate, so Jev's floor alone admits it, in a search asked for
as in a context added unasked (`rag_spaces/jev_rerank.read_rerank`).

## Amendment 2026-12-24 — a reranked search also reads the nearest passages of its first documents

**Why.** A question that names its document is often answered by a passage the semantic
search ranks far in the corpus and near within its document: the pool admits the
document's opening, and the reranking never saw the passage that holds the answer. Nor did
one request judge the whole pool of a search of ten passages, so asking for more judged
less. Read on the frozen bench (374 questions with an answer), the right passage was among
the texts one request judged for 314 questions at a search of five and for 307 at a search
of ten; with the whole pool judged and the document candidates below, for 328 and 335.

**Decision.** When a reranking usage asks (`rag_spaces/rerank_offer.reranking_asks`):

1. **A third road of candidates.** The search reads, in the same snapshot, the passages
   nearest to the question in the first documents of the passages it admitted
   (`rag_spaces/document_candidates`): `RAG_DOCUMENT_CANDIDATE_DOCUMENTS` documents,
   `RAG_DOCUMENT_CANDIDATES_PER_DOCUMENT` passages of each that the search does not hold
   yet. One statement a generation, under the semantic search's own predicates (owner,
   spaces, generation); the ranking is exact, no approximate index orders it. A road whose
   read fails, this one or the lexical one, is rolled back to its savepoint and costs the
   search that road alone.
2. **What admitted a passage decides its fate, never the road it came by.** Every candidate
   declares its road (`jev_rerank.CandidateRoad`). A document candidate passed no semantic
   gate: as a lexical one (amendment 2026-12-21 (b)), Jev's floor alone admits it, asked
   for or not. A passage two roads found is asked once and keeps the better one's status.
3. **The whole admitted pool is judged**, as far as one request holds it (ADR-325 amendment
   2026-12-24, which gives the order of the places: this replaces « after every admitted
   passage » in the amendment 2026-12-21 (b)).
4. **No read of a search loads a passage's vector.** Its 1,536 numbers were parsed for
   nobody: thirty passages took 43 ms with them and 19 without, ten by identifier 16 and 7
   (development database). The document read costs 16 ms for a document of 734 passages:
   a reranked search spends less time in the database than before this amendment.

Switched off, nothing changes and no statement is added; the system spaces are never
reranked. What a result says it matched (ADR-428) is what the search admitted and the
candidates the reranking let in beside it (`rag_spaces/rerank_offer.matched_count`): one
of them, served, takes the place of an admitted passage, and a count of the admitted ones
alone would say that every match is shown.

**Measured.** On 90 questions written after the bench was frozen — 50 that name their
document, in six languages, 35 on a fictional person's papers, 5 on content —, the right
passage was served for 84 against 76 at a search of ten, none lost. Then the 323 held-out
questions with an answer, each asked before and after in the same run: 301 against 287 at
ten passages, none lost; 291 against 282 at five, two right passages leaving the five and
staying within the ten ([record](../superpowers/qualification/jev-passage-rerank-2026-12/README.md)).

**Limits.** Technical documentation, its guides and one small fictional corpus of personal
papers: the share of real questions that name their document is not measured. A document
the pool does not admit at all, or admits third, gives no candidate. What the road brings to
real searches is counted (owner decision, 2026-12-25): `document_candidates_returned` on the
`rag_retrieval_complete` line, taken after the limit and the token budget, since a passage
placed and then cut never reached the answer. A road that returned none would be withdrawn.

**Rejected, by the measure.** A third document and eight passages a document (less gained
than judged); a wider semantic pool without the documents' road; the document's title in
the vector, which would embed every passage again.

## References

- `apps/api/src/domains/rag_spaces/retrieval.py` — the fusion
- `apps/api/src/domains/rag_spaces/lexical_terms.py` — the tokenizer and the literals
- `apps/api/src/domains/rag_spaces/lexical.py` — the lexical road (amendment 2026-12-21)
- `apps/api/src/domains/rag_spaces/lexical_fill.py` — the maintenance fill
- `apps/api/src/domains/rag_spaces/document_candidates.py` — the first documents' nearest
  passages (amendment 2026-12-24)
- `apps/api/src/domains/rag_spaces/rerank_offer.py` — what a search offers a reranking
- `apps/api/tests/unit/domains/rag_spaces/test_retrieval_fusion.py` — the contract
- `apps/api/tests/unit/domains/rag_spaces/test_lexical_terms.py` — tokenizer guards
- `apps/api/tests/integration/domains/rag_spaces/test_lexical_search.py` — the road on PostgreSQL
- ADR-055 (RAG Spaces architecture), ADR-058 (system RAG spaces)
- ADR-184 (an enforced constraint must be published to whoever reads the value)
