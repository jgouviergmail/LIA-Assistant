# Retrieval bench of the knowledge spaces

A measurement, never a gate. It replays the spaces' retrieval on the repository's PUBLIC
documentation, as frozen on 2026-12-18 for the analysis of
`docs/superpowers/plans/2026-12-18-rag-espaces-analyse.md`, so that a change of the
retrieval (or of a reranker reading its candidates) is measured on the same questions.

## What lives where

- In the repository (`data/`): the 559 frozen questions (`questions_2026_12_18.jsonl`) and
  their right passages (`gold_2026_12_18.json`). `main`: 237 content questions, 77 that name
  their document, 60 on rare identifiers, 60 everyday messages with no answer in the
  corpus; `fresh`: 125 content questions on the public guides in six languages, written
  after the reading was frozen. Public documentation only: no account's data.
- Outside git (`apps/api/.tmp/rag-bench/data/`): what the steps build or buy — the
  corpora, the vectors, the couples and the searches, the spend ledger (`spend_usd.json`).

## Steps

```bash
task rag:bench:corpus                              # free, host: git archive of the pinned commit, cut by the spaces' splitter
task rag:bench:embed -- main --ceiling-usd 1.5     # PAID, dev API image: passages and questions
task rag:bench:embed -- fresh --ceiling-usd 0.2
task rag:bench:pairs -- main                       # free, host: the couples a reranker judges
task rag:bench:pairs -- fresh
```

The vectors bought on 2026-12-18 are kept outside the repository: copying their
`emb_*.npy`, `qvec_*.npy` and `qids_*.json` into the data directory replays the bench
for free. Every paid call is priced at the tariff in base before it is sent, refused past
`--ceiling-usd`, and stopped by the instance's daily ceiling; a stopped run resumes where
it stopped.

The same step writes what the product offers a reranking for a whole search of five and
of ten passages (`jev_searches_<corpus>.jsonl`, `pairs.search_of`): the admitted pool in
the shipped order, the lexical candidates, the nearest passages of the first documents
admitted. The experiment's `search5` and `search10` variants send the product's own
request for them (`jev_rerank.rerank_request`): the shape a version change is requalified
on. `batch15` and `batch25` are the shapes measured before 2026-12-24.

The couples feed the JEV reranking experiment
(`scripts/jev_practices/experiments/rerank.py`, run through `scripts.jev_practices.run
--exp rerank`, always with `--model`).

## What it reproduces, and what it does not

- The corpus is the commit's documentation cut by `processing.split_into_passages`; a
  document past the spaces' per-document limit is left out, as a space refuses it.
  Rebuilt on 2026-12-21: both corpora identical to the 18/12 ones in every field.
- The nearest passages are computed by exact cosine (the spaces read an approximate
  index). Rebuilt on 2026-12-21 from the 18/12 vectors: the same neighbours for every
  question, up to exact ties (duplicated passages) at the last rank.
- The lexical couples are the product's database road computed in memory: the question's
  terms (`lexical_terms.query_terms`), the rare cut and the weights of
  `rag_spaces/lexical` (`rare_cap`, `rare_weight`), the searched corpus as one scope, ties
  in corpus order. On 2026-12-18 they came from an in-memory BM25, since removed: the
  couples of a lexical variant measured before that date are not the ones built now.
  Since 2026-12-22 an apostrophe ends a word (ADR-242 amendment): the couples built
  before read `l'urssaf` as one term. Read on the frozen questions, the right passage
  enters the ten lexical best for eight questions and leaves them for six (documentation:
  six and five; guides: two and one).
- The fresh questions search the documentation AND the guides (the 18/12 « all » bench),
  and a guide's twins in another language than the question's are set aside.
- The gold is held to the questions' quoted evidence before anything is built: a corpus
  rebuilt from another commit, or cut otherwise, is refused.
