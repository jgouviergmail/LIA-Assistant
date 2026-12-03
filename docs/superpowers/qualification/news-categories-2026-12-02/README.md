# News categories and advertising — qualification of the decision provider

Dated 2026-12-02, model `jev-1.14.0`. This record supports [ADR-402, amendment (d)](../../../architecture/ADR-402-News-Owned-Evidence-And-Durable-Paid-Work.md): every News article is filed under one or more of fourteen categories and judged advertising or not by one native decision request.

It changes no threshold of another usage, no credential and no quota. The two corpora are invented; no mailbox, calendar or account content was read. A real feed was read for a sanity check and is kept here as aggregates only.

## What is asked

One request per article, fourteen yes-or-no conditions over the title and the lead the reader is shown, in the reader's language: thirteen say what the article is about, one says whether it is advertising or sponsored content. « Miscellaneous » is never asked: it is what remains when no condition holds.

The conditions and their three shared rules are the two lines files `jev_news_conditions.txt` and `jev_news_condition_rules.txt` (`apps/api/src/domains/agents/prompts/v1/`). The questions measured here, words and order, are frozen in [`qualified_questions.json`](../../../../apps/api/tests/fixtures/news_categories/qualified_questions.json); a unit test holds the shipped questions equal to that file.

## Corpora

| Corpus | Articles | Editorial | Advertisements | Languages | Role |
|---|---:|---:|---:|---|---|
| [calibration](../../../../apps/api/scripts/news/labels_corpus/calibration.json) | 68 | 54 | 14 | fr, en, de, es, it, zh | Where a condition or a margin is chosen |
| [holdout](../../../../apps/api/scripts/news/labels_corpus/holdout.json) | 45 | 35 | 10 | fr, en, de, es, it, zh | Written after the conditions were frozen, read once |

Each article declares the categories it must be filed under (`cats`), the ones a reader would also accept (`also`: filing there is no error, missing it is none either) and whether it is advertising (`ad`). Both corpora hold editorial articles ABOUT prices, sales events, product recalls and disguised advertising: the cases that tell an advertising condition from a keyword.

## Results

A condition holds when its probability is at least `1 - margin`.

### Categories (editorial articles)

| Threshold | Calibration recall | Calibration precision | Holdout recall | Holdout precision |
|---:|---:|---:|---:|---:|
| 0.50 | 64/64 (1.00) | 0.85 (11 wrong) | 40/43 (0.93) | 0.93 (3 wrong) |
| 0.60 | 62/64 (0.97) | 0.93 (5 wrong) | 40/43 (0.93) | 0.95 (2 wrong) |
| **0.70** | **62/64 (0.97)** | **0.94 (4 wrong)** | **38/43 (0.88)** | **1.00 (0 wrong)** |
| 0.80 | 59/64 (0.92) | 0.97 (2 wrong) | 37/43 (0.86) | 1.00 (0 wrong) |
| 0.90 | 53/64 (0.83) | 0.98 (1 wrong) | 34/43 (0.79) | 1.00 (0 wrong) |

Shipped: margin 0.30 (a category holds from 0.70). It is the first level where the held-out corpus files no wrong category, and the calibration corpus still finds 62 of 64. At 0.70 no calibration article and 3 of 35 held-out articles are left with no category; they are filed under « Miscellaneous ».

### Advertising

| Threshold | Calibration found | Calibration editorial set aside | Holdout found | Holdout editorial set aside |
|---:|---:|---:|---:|---:|
| **0.50** | **14/14** | **0/54** | **10/10** | **0/35** |
| 0.70 | 14/14 | 0/54 | 10/10 | 0/35 |
| 0.80 | 13/14 | 0/54 | 10/10 | 0/35 |
| 0.90 | 12/14 | 0/54 | 9/10 | 0/35 |

The lowest advertisement scores 0.71 (calibration) and 0.83 (holdout); the highest editorial article scores 0.03 on both. Shipped: margin 0.50 (advertising from 0.50), the low side of the empty interval between 0.03 and 0.71: under curation an advertisement shown costs more than a buying guide set aside, and what is set aside stays one press away.

### A real feed, as a sanity check

78 French articles of a development account's feed, read one by one ([aggregates](real-feed-summary.json)): 77 filed under at least one category at 0.70, one left to « Miscellaneous »; no article reaches 0.50 on advertising, the highest being 0.39 (a buying guide), then 0.12.

One condition changed after this reading, before the holdout was written: « international » filed a foreign company's product under foreign affairs. Its refusal now says that a foreign company, product, service or study does not by itself make an article international; on the same 78 articles it filed 13 instead of 17, at equal recall on the calibration corpus.

### Cost and latency

| Corpus | Billed input tokens per article | Cost per 1,000 articles | Median latency |
|---|---:|---:|---:|
| Calibration | 2,844 | $0.119 | 153 ms |
| Holdout | 2,843 | $0.119 | 155 ms |
| Real feed | 2,895 | $0.122 | 154 ms |

At $0.042 per million input tokens, the tariff the instance reads. The whole qualification — the calibration corpus and the real feed measured twice, the holdout once — cost under $0.05.

### Replayed through the production door

Once the usage was wired, both corpora were asked again by `task news:labels:measure`: the production door (`choose_many_with_jev`, usage `news_categories`), the shipped conditions, the production verdict at the shipped margins, on the proof account, with the usage still switched off for accounts.

| Corpus | Judged | Advertising found | Editorial set aside | Categories found | Wrong among filed | Left to « Miscellaneous » | Cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| Calibration | 68/68 | 14/14 | 0/54 | 62/64 | 4 of 92 | 0 | €0.0076 |
| Holdout | 45/45 | 10/10 | 0/35 | 39/43 | 0 of 52 | 3 | €0.0050 |

The verdicts are the qualification's, one held-out label apart: scores move by a few hundredths between two draws of the same article (the lowest advertisement read 0.71 then 0.70; an « international » at 0.68 then above 0.70). A margin is therefore never set within a few hundredths of a score it must separate.

## Limits

- Both corpora are written by the same hand as the conditions, and are small: 113 articles, 27 of them not in French (ten in English, five each in German and Chinese, four in Spanish, three in Italian). A category recall of 0.88 on 43 expected labels is an interval, not a point.
- The real feed is unlabelled and in one language: it shows plausibility, not accuracy.
- The corpora name Chinese `zh` where an account's language is `zh-CN`. The five Chinese articles were read again under `zh-CN`: no verdict changed and no probability moved by more than 0.05.
- The judgement reads a title and a lead. An advertisement whose title and lead read as reporting is not seen.
- A threshold moved in the administration applies to the articles judged afterwards.

## Measuring again

```bash
task news:labels:measure -- --dry-run
task news:labels:measure -- --split holdout --budget-eur 0.05
```

The script asks through the production door on the proof account, reads the production verdict at the thresholds the administration holds, and needs the `news_categories` usage switched on. The per-article probabilities of this qualification are in [`calibration-results.json`](calibration-results.json) and [`holdout-results.json`](holdout-results.json). A condition, a rule or their order changes only after both corpora are measured again and `qualified_questions.json` is regenerated from what was measured.
