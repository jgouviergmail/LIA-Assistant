# ADR-402: News keeps owned evidence and claims every paid operation

**Status:** Accepted, 2026-12-01; local qualification and remaining external evidence are recorded in the [implementation journal](../superpowers/plans/2026-12-01-news-implementation-evidence.md).

## Context

News combines personal source selection, unreliable publishers, immutable article revisions, translation and optional editorial assistance. A page refresh must never become an unbounded paid act. A language change, source withdrawal, account deletion or lost provider response must not leak content, spend twice or silently invent success.

The [analysis](../superpowers/plans/2026-11-30-news-analysis.md), [implementation plan](../superpowers/plans/2026-11-30-news-implementation-plan.md) and [resolved decisions](../superpowers/plans/2026-12-01-news-decisions-and-proofs.md) describe the alternatives and their measured boundaries.

## Decisions

1. **One owned store, several passive surfaces.** The domain lives outside LangGraph. The feed, saved library, reader, dashboard and assistant tools read the same owned projections. Reads neither fetch a publisher nor start a model. The assistant registers `news_article` / `news_articles`, revalidates persisted context and reads long articles through the existing text-window door.
2. **Public content has one network boundary.** RSS, Atom, JSON Feed, discovered feeds and explicitly admitted HTML sources use the pinned public fetcher. Each redirect is checked and fetched at the checked address. XML, response bytes, decompression, parsing, extraction and image reads are bounded. Publisher instructions are untrusted evidence. There is no authenticated scraping, browser execution or paywall bypass.
3. **Publisher identity and revision identity differ.** Corrections create immutable revisions. Counts and pages share one filtered statement and deterministic ordering. Pausing acquisition preserves records; unsubscribe and expiry withdraw live authority. A kept article is a separately owned copy, including its already prepared translations.
4. **Preserve words already in the reader's language.** Local language classification operates on the content, not merely the publisher's language declaration. Same-language blocks remain byte-for-byte unchanged and require no translation call, tariff lookup or reservation. Other blocks are translated under a complete coverage plan. A missing, refused or partial translation is an explicit state, never foreign words labelled as translated. Excerpt/full-body scope remains visible.
5. **Claim the whole paid plan before dispatch.** PostgreSQL owns command idempotency, canonical work, aliases, fencing and call receipts. Frozen prompts, model configuration and a conservative input/output quote travel with the job. A sent request with unknown outcome is never automatically replayed. A certainly unsent retry receives its own attempt and reservation. Optional feed work cannot consume the interactive allowance.
6. **Native accounting owns the invoice.** News accepts immutable native usage batches and reconciles only after native application. Reported cost, billed cost and open exposure are separate quantities. Missing usage keeps exposure open. Account and platform usage enforcement, decision filing and consultation recording remain native; no parallel billing ledger or memory/RAG ingestion is created.
7. **Evidence and financial retention differ.** Terminal job words expire after the content horizon unless a live translation projection still requires the source snapshot. Settled expired jobs can then disappear; their native invoices remain. Unknown outcomes retain wordless command identities and minimal financial facts indefinitely, until explicitly reconciled. Closed call rows are never purged while their job remains readable, so cleanup cannot turn an old invoice into zero. Housekeeping is bounded and transactional.
8. **Recent editorial history is an indexed read.** Each enabled feed option selects its newest attempt and newest success separately. A failed refresh can show the last valid answer. Two owner/language/operation indexes bound these reads without ranking the entire history. Every returned snapshot still revalidates its evidence and current language.

## Consequences

- The News and News AI capability switches remove future abilities, not the person's existing records. Account preferences independently control acquisition and each automatic assistance.
- The account owns its topic creation allowance, refresh frequency, content and identity horizons, automatic check interval and daily News allowance. Deployment settings supply inherited defaults. The additional News-specific instance ceiling is removed; native account/platform usage limits and invoices remain authoritative.
- Live reading applies each account's horizon immediately. Shared originals follow the longest subscribed horizon, including paused subscribers; unkept translations follow their own reader's horizon. A short global retention fence serializes horizon edits and housekeeping, before owner/content locks. Saved evidence remains independent.
- A short SQL transaction selects and advances one bounded cohort of due accounts. Collection and automatic translation/enrichment receive that same committed cohort. A fixed polling resolution implements personal intervals without per-account scheduler jobs. Manual refresh and admitted interactive jobs do not wait for the account's next automatic check.
- Publication and source removal use short transactions. No database session or transaction spans a publisher/model wait.
- A downgrade cannot reconstruct erased text. The tombstone migration explicitly refuses downgrade while wordless canonical jobs remain, rather than inventing content or deleting uncertain financial obligations.
- Local PostgreSQL, Redis and hermetic browser proofs establish implemented behavior. They do not establish publisher permissions, human translation fidelity, physical-device behavior or production deployment readiness by themselves.

## Amendment 2026-12-01 — the reader's surfaces, and what LIA writes of a feed

Owner review of the first interface, the same day. Nothing above is withdrawn; four points are made precise.

1. **A digest is one operation on two work classes.** The scheduled reading of the feed and « a point » a person asks of the articles a page shows are the same digest: prepared previews only, never a body, each up to its own published bound (`assist_selection` for the scheduled reading; `point_articles` for a point since amendment (j)), each claimed and billed as any act (decision 5). The first runs as optional feed work, the second as an explicit act (`MANUAL_ASSISTS`), so an asked digest never spends the feed's share nor the reverse. A comparison is asked from an event the grouping found, on that event's own articles.
2. **The home shows a retained brief and the feed's pictures.** The dashboard card reads, with its counts, the newest WRITTEN digest reduced to its points (`NewsBrief`: the evidence it was written from stays on the News page) and draws its articles as the feed does. A picture is the browser's own bounded read of the image door (decision 2): cached, refused while the News capability is off, and the only read the home makes of News. Decision 1 stands: the card's data read fetches no publisher and starts no model, and the card remains excluded from the briefing's synthesis.
3. **What narrows a feed is what a reader asks.** Reading state, a named publication period resolved in the account's calendar, sources, subjects, original language and the articles put aside. The translation state, the completeness of a text and the order are not filters; how the list is drawn is the device's choice, never the address's.
4. **A choice is saved as it is made.** The settings hold no « Save »: one writer sends one write at a time under the version the server last gave (the compare-and-set of the preferences is unchanged), puts a refused value back and says so; a refused choice followed by another rides with it.

The French, German and Chinese words of the section address the reader as the rest of the application does (tu, du, 你): the first version wrote them formally.

## Amendment 2026-12-02 — the day's essentials, facts in brief, an explanation that reads the web

Owner review of the assistance itself. Three readings change what they are; the rule « answers use only the selected evidence » is kept for every act but one, which is named.

1. **« The essentials » are the day's.** Every scheduled reading of the feed (digest, grouping, subjects) reads what the sources published over `NEWS_AI_DAY_WINDOW_HOURS`, counted back from the instant of the reading; the count stated with it is that window's (ADR-185), and the window is published (`assist_day_hours`) so the card's title says it. A window holding nothing writes nothing, and a brief written before the window it is shown in says so. The first version read the newest prepared previews whatever their age, so nobody could say what the essentials were the essentials of.
2. **A brief is a line per sentence, beside the picture of what it rests on.** The evidence records whether each article declared an illustration (`has_image`), and the home's brief gives each point the one article it quotes first (`NewsBriefPoint`: its words, that reference, that fact — never the passages). Neither is part of the words a model reads nor of an act's identity: an illustration that arrives buys no new generation.
3. **« In brief » keeps facts.** The prompt asks for the facts, figures, dates and names the article states, one per point, and the validator already admits `reported` points alone for it.
4. **An explanation reads the public web, once, before its plan is frozen.** This withdraws « no external research » for this one act. The server searches the article's own title, in the reader's language, through the person's own Brave key when they connected one, else the instance's search (ADR-382), under the web-search switch (ADR-280). No page is fetched: titles and excerpts only, bounded (`NEWS_AI_WEB_SOURCES_MAX`, published as `assist_web_sources`), the publisher's own pages set aside since an article is not its own context. The pages are numbered after the articles and travel inside the evidence envelope as untrusted words; their addresses never reach the model and are opened by the reader's browser alone. A point of `context` must quote a page, a `reported` or `explanation` point the article, an `outlook` what may follow from a quoted passage. The reading is frozen with the plan — reading the answer again or joining the same act searches nothing, a new attempt searches again — and says what it became: `used`, `empty`, `unavailable`, `disabled`, or `omitted` when the pages found did not fit beside a long article (ADR-292). A failed search never refuses the act, and pages never make an act fail that fits without them. The search runs between the two sessions of the admission (ADR-304) and is filed in the consultation register under the act's own run (`news:{job_id}`, surface `news_manual`).

What is lost, and said on the screen: an explanation is no longer written from the article alone. Its context comes from pages other publishers wrote, which LIA quotes, names and does not verify; and the article's title leaves the instance for the search service. The acts' policy is `cited_evidence_v2`: an answer written under the first policy stays readable in « Already asked » and is not handed back as the answer of a new press.

## Amendment 2026-12-02 (b) — subjects that gather what they name, a page as long as its reader wants

Owner review of the page: « make sure the subjects filter and "My subjects" work and are optimal », a page's length chosen on the page, an article that uses the page's width. Three defects were found in the subjects, each measured or reproduced before it was corrected.

1. **A topic term matches where a word starts, never inside one.** The filter was a literal substring, so « IA » gathered every title holding « média », « eau » every « bureau »: a subject showed what it never named. The rule is written once (`news/topic_terms.py`) and read by the two places that decide a match, the feed's SQL filter and the assistant's evidence: the same pattern goes to PostgreSQL and to Python, and an integration test holds the two engines to one verdict over a corpus in Latin, Greek, Cyrillic and Chinese. A term of at most `NEWS_TOPIC_WHOLE_WORD_MAX_CHARS` characters is a whole word (so short a start opens too many words); a longer one matches a word's start, so a plural or a compound still answers; a script written without word spaces keeps the plain substring, and its characters are an edge for a word written beside them. The bound is published (`topic_whole_word_characters`) and the editor says the rule where terms are typed (ADR-184). What is lost: a term no longer finds the middle or the end of another word — whoever counted on « port » to bring « aéroport » adds that word.
2. **The literal substring narrows before the pattern decides, and the order is load-bearing.** PostgreSQL keeps few compiled patterns per connection; a person's whole set of terms tried as patterns on every row compiles them again row after row. Measured on PostgreSQL 16 over 5,000 prepared rows: 70 terms cost 61 ms with the narrowing first against 2,152 ms with the pattern alone (62 ms for the former substring rule), and the two forms select the same rows at every size tried. The substring is the more permissive of the two (ADR-276): a pattern always holds its term literally, which a unit test pins.
3. **A named topic narrows « my topics » to itself.** The page showed a topic chosen in the filters as applied while the query, asked for « my topics », read every topic: a filter drawn as applied that filtered nothing. Named topics are now the selection; « my topics » alone is all of them.
4. **« My topics » with no topic followed reads no feed.** It said « no article matches » and offered to reset filters that were not the cause; it now leads to where a subject is created.
5. **A page's length is its reader's.** The page offers its lengths up to `NEWS_PAGE_SIZE_MAX`, published as `page_size`; the choice is the device's, like the layout, and another length starts the list over (a cursor continues the length it was cut at). One constant had been standing for three facts: the page a person reads, the page a tool call brings into a turn and the day's articles the feed's readings choose from. Each has its own now (`NEWS_TOOL_PAGE_SIZE_MAX`, `NEWS_AI_FEED_CANDIDATES`), so a longer page for the reader lengthens neither the assistant's context nor what a scheduled reading weighs; the assistant's query is the native one but for that one bound, and a test holds it never wider.
6. **An article's sheet runs the page.** The text keeps the reading width (`--container-reading`); what the window has beyond it goes to LIA's column instead of two empty margins. With no such column the sheet stays the reading width, centred.

## Amendment 2026-12-02 (c) — an explanation that makes the subject understood

Owner review of the first explanation that read the web: « it is a little more than searching the internet for similar articles on other sites ». An explanation must make the SUBJECT understood — its context, the subject itself, then widenings, forecasts and scenarios — from an analysis of complementary web research and of what the model knows itself, that knowledge being « bounded in time, hence fragile for recent news ».

1. **The research has angles.** One search of the title found the same story elsewhere and little else. An explanation now researches three angles, one search each, run one after the other under the one wait (`NEWS_AI_WEB_SEARCH_SECONDS`): what other publications report (the title), the subject's background, and where it may lead — the title followed by a few words of the reader's language that turn a search engine that way (`core/i18n_news_research.py`). Each angle keeps its best pages (`NEWS_AI_WEB_SOURCES_PER_ANGLE`), an address appears once, every page says the angle that found it, and an angle that fails leaves the others their pages: research is « unavailable » only when no angle answered (ADR-292). One after the other, never together: a person's own key may allow a search a second. Still no page is fetched: titles and excerpts.
2. **What the model adds of its own is admitted, and never mixed with what it quotes.** This withdraws « answers use only the selected evidence » a second time, for this act alone. A point still quotes the passage it rests on; what the model knows of the background (`knowledge`) and the evolutions it foresees (`scenario`) are written as *insights*, a separate bounded list (`NEWS_AI_INSIGHTS_MAX`) that quotes nothing. They belong to an explanation only, never stand alone (an explanation with no sourced point is refused), and are held to the reader's language like every authored word. The screen draws them apart, in a frame that says whose words these are and what they are worth: knowledge stops at the model's training date and is not verified here; a scenario is a projection, neither a fact nor a sourced forecast.
3. **Three parts, in the order a subject is understood.** The subject's context (what pages say, then what the model knows), what the article says and means, then the outlook (what the texts support, then the scenarios the model foresees).
4. **An act's prompt carries its own form alone.** The one News prompt listed the form of all seven acts, so each act read and reserved the six others; lengthening one form raised every act's reservation, and an automatic digest stopped fitting its share in a test. The forms are now a lines file (`news_assist_forms.txt`, read by `parse_prompt_sections`), one per act, checked complete when the planner is imported, and a prompt is sent its own (ADR-284: one instruction per context). Measured on the instruction every act shares, before any evidence: 12.3 kB against 16.2 kB.

What is lost, and said on the screen: an explanation may now hold statements no source supports, labelled as the model's; and the title leaves the instance three times instead of once. What is not done: the pages are not read beyond their excerpts, and the new answer schema has not been sent to each provider family yet (`scripts/llm/structured_schema_proof.py`, a paid measurement awaiting its budget). The acts' policy is `cited_evidence_v3`: an explanation written before stays readable in « Already asked », in the new order of parts, and is not handed back as the answer of a new press.

## Amendment 2026-12-02 (d) — articles filed under categories, and advertising set aside

Owner request: every article filed, automatically, under one or more of fourteen categories (News, International, Politics, Economy, Society, Culture, Sport, Planet, Science, Opinion, Technology, Entertainment, Health, Miscellaneous); a filter by category, favourite categories in the settings and a « My categories » view beside « My topics »; and a setting that keeps advertising and sponsored articles, direct or indirect, out of what is shown. « Could the decision provider do it? It is cheap and effective. »

1. **A judgement, not a generation.** One native decision request per article asks fourteen yes-or-no conditions over the title and the lead its reader is shown: thirteen say what the article is about, one says whether it is advertising or sponsored content (`labels/conditions.py`, two versioned lines files). « Miscellaneous » is never judged: it is what remains when no condition holds, so a provider's silence is never read as a category. Advertising is no category — an advertisement about a phone is not technology news — and curation alone reads it. A new decision usage, `news_categories`, carries its switch, its slot and two gates an administrator can move within their bounds (ADR-325, ADR-374): a category holds from 0.70, advertising from 0.50; an answer inside the margin files nothing.
2. **Qualified before it was wired, on words nobody had seen.** Two corpora written for the purpose (68 then 45 articles in the six languages, with advertisements and editorial articles ABOUT prices, sales and sponsorship), then 78 real articles read one by one. A category at 0.70: recall 0.97 then 0.88, precision 0.94 then 1.00. Advertising at 0.50: 24 of 24 advertisements found (lowest 0.71), no editorial article above 0.03 on the corpora and 0.39 on the real feed (a buying guide). About 2,850 billed tokens and 155 ms per article. The conditions shipped are the measured ones, words and order, held by a test (`tests/fixtures/news_categories/qualified_questions.json`); the record is `docs/superpowers/qualification/news-categories-2026-12-02/`. The existing rule-based detector (`shared/commercial_content.py`) is deliberately NOT joined to it: a headline that opens on « Sales: » is advertising for that rule and economic news for a reader, and the decision provider found every advertisement of both corpora without it.
3. **Filed per account, as every paid News projection is.** `news_labels` holds one judgement per account and article revision: the account that reads is the account that pays, and what is judged is what it reads, in its language. Three choices join `news_preferences`: categories on (the default), curation off (the default), favourite categories. A label of another policy (`NEWS_LABEL_POLICY`) is not read and its article is judged again; a threshold moved on the screen judges the articles that come after — an article leaves the feed in days, not years.
4. **One bounded pass, nothing held across a request.** The collection pass judges last (`labels/automatic.py`): for each due account, the newest readable articles of its feed that carry no label, one request each, each answer filed in a transaction of its own. Two bounds hold the spend beside the provider door's own ceilings (ADR-272): `NEWS_LABELLING_BATCH` per pass and `NEWS_LABELLING_DAILY_MAX` per UTC day. An account whose News allowance is « no spend » is never judged: that choice is a promise about everything News asks of a provider. The judgements' spend is NOT counted inside the euro allowance of the durable jobs — its bound is the day's number of articles —, which stays to be arbitrated with the shares of that allowance. A request billed and unusable is filed too, with its attempts, so one article is never paid for without end; a refusal ends the account's pass, counted as skipped. Each billed pass is one run, filed once in the decision register by the composition that owns that door (ADR-263). The reader is told once, by the pass that leaves the account nothing to judge.
5. **One statement still supplies the page, its counts and what it leaves out** (ADR-185). The feed's cohort carries the label; a category filter is an overlap, « my categories » the account's favourites (none chosen selects nothing, never everything), and curation is the account's standing choice, inherited by every reader of the feed — the page, the dashboard card, the assistant's tool, what LIA writes of the feed. Two exact counts say what a selection does not show: the readable articles not judged yet, which no category can match, and the advertising set aside, one press away. An article not judged yet is no advertisement: it stays shown. A continuation is refused when a label arrives only where the selection reads labels.
6. **Offered where an article can be judged.** `/news/limits` publishes `labelling` from the usage's switch and readiness; the page offers the view, the filter and the settings' choices there, and a choice already made can always be withdrawn. An account that switched its categories off reads none, on any surface: the server decides it once. What was filed stays in the records (ADR-280).

What changes for a reader: a fourth view, a filter group, the categories on each article's line, and, under curation, a feed that says how many advertisements it set aside. What is not done: a kept copy carries no label (it outlives the revision a label is filed under); the radio is not wired to this judgement — its newsroom calls no model by decision (ADR-324) and already sets aside labelled advertising and direct pitches by rule; and the judgement reads a title and a lead, never the article's body.

## Amendment 2026-12-02 (e) — a lost call is said, and words already in the reader's language never wait

Owner report, on a development instance: « no AI feature of News seems to work », and « French articles for a French reader always show "being prepared in your language" ». Measured on that instance: one model call was in flight when its worker was killed (a hot reload) and stayed `dispatched` for seven hours; every act the person asked afterwards waited behind it, and no article was prepared any more. Four causes, each in the code.

1. **A dispatched call declares when it is lost.** The executor bounds its request by the slot's own time (ADR-221) and closes the call when that clock ends, at the latest. Nothing closed a call whose worker died: the scheduler serves no work of an account that has a dispatched call, and counts every dispatched call against the instance's concurrency — one lost call held its account for ever, a few of them the whole instance. The dispatch mark now writes `dispatch_deadline_at` (the request's time, then `LLM_RUN_BOUND_MARGIN_SECONDS`) and `close_lost_dispatches`, run before every claim, writes what the executor would have written: the call `unknown`, its job `uncertain`. Decision 5 stands whole: nothing is sent again, the money stays held, a late receipt still wins and is billed exactly; the person is offered the explicit new act, as after any unknown outcome. This replaces « no age-based maintenance marks a call unknown; an operator proves the worker stopped »: the proof is the call's own clock, not an age someone chose.
2. **An unknown outcome is over; it does not hold its function.** An `uncertain` automatic job used to count as work in progress: its function (the digest, the subjects, the events, the titles) was refused for the account for as long as the unknown debt stayed open, which has no end. Only waiting and running work holds a function now. An identical act is still never sent twice: it joins the job that carries its identity.
3. **The titles' pass examines several articles and keeps its place.** It took one article per account and per pass, the newest, and stopped behind a translation that waited or that no budget paid: an article needing no model stayed « being prepared ». It now examines `NEWS_METADATA_SCAN_ARTICLES` articles, resumes after the last one examined (`news_preferences.translation_scan_at`, `translation_scan_id`) and wraps to the newest; the first article that needs a model is offered to the paid door, and once that door holds a translation or says no, the rest is shown where it needs none (`ensure_original`). Paid translation stays one at a time per account.
4. **A headline follows its article.** Measured on that reader's feed: 105 articles, every publisher declaring French, every lead identified as French, and 19 headlines sent to a paid model to be « translated » into French, because the identifier proposed French for them below its verdict's confidence. Where words of the article were positively identified in the reader's language, an unsettled headline follows them; a foreign candidate at the corroboration floor is still translated, a weaker one yields only where the publisher's tag agrees too. After the change the same feed is shown whole with no model call.

Two things an act's quotations gained with it: a quotation that differs from its passage by typography alone (an apostrophe, a non-breaking space, a line break) is that passage, and is stored as the source spells it (`ai/quotes.py`, since 2026-12-05 `core/quote_location.py`, shared with Media); and an answer that was billed and refused says which rule refused it, by its code alone (`news_paid_answer_unusable`).

What stays to be arbitrated, unchanged here: an answer is still refused whole for one quotation its text does not hold (on that instance, 8 paid acts of 31 ended so); and an unknown call's reservation still weighs on every later day's allowance, a reservation being measured at 27 to 200 times the call's real cost.

## Amendment 2026-12-02 (f) — checking the facts of an article

Owner request, with the method written out: eight steps (one testable claim per fact, its domain, two to four of the most specialised reference sources, targeted searches preferring the primary source, cross-checking, dating, a verdict with a confidence, the blind spots), a six-part result (the claim, one verdict among six, the evidence, the context, the confidence, what stays unverified) and a referential of twenty-four sources in six domains.

1. **One gesture, two paid acts.** The claims must exist before anything can be searched for them, so the check is two durable jobs, each with its own frozen plan and its own admission: `claims` lists the article's testable claims, `fact_check` gives them their verdicts and names the first act (`claims_job_id`), whose result alone it reads. The page chains them; claims read again later offer the second act as a press. Decision 5's « one frozen plan per act » holds for each; what changes is that one press starts two.
2. **The referential is declared, and a source's nature is the code's.** Two versioned lines files hold the owner's sources and the reflex of each domain (`factcheck/registry.py`, refused at import when a source is of an unknown domain or nature, or a domain too short to choose from). A source is `primary`, `agency`, `secondary`, `comparison`, `lead` or `index`: a comparison tool, a lead and an index never establish a fact, whatever a model cites. The model chooses sources by key among those of the claim's domains; an invented key is dropped and the domain completes the choice to the floor.
3. **The research runs between the two sessions, and pages are read.** For each claim and each chosen source, one search restricted to that source's site, through the search that serves the person (ADR-382); then the best pages are read through the public fetcher (ADR-326), because an exact value and its date are rarely in what a search shows, and the passages that hold the claim's words and figures are kept. A page that cannot be read leaves what the search showed of it, marked so. An explanation fetches no page; a fact-check does. Twelve searches, eight pages and forty seconds bound it; what a bound leaves out is a named gap, never a silence.
4. **A verdict says no more than its evidence.** `factcheck/settlement.py`, pure rules: a claim whose quotation the article does not hold is withdrawn and counted; a passage its page does not hold, or from a source that establishes nothing, is set aside and counted; « confirmed » and « false » need one primary source or two independent ones, else they are lowered one step and say so; with nothing left the verdict is « unverifiable »; the confidence is capped by the same evidence (the highest needs a page that was read); a date is shown only when its page carries its year. The model's own verdict and confidence are kept beside the code's, so a reader sees what was decided, and by whom.
5. **What it costs is said first.** Two requests, each counted in the person's usage under the News allowance, each in the ledger and the decision register; the searches are filed in the consultation register under the act's run.

A first real check, asked by the owner on a development instance the same day (two claims of a news article, four searches, about 25 seconds and 0.002 € for both acts), ended « unverifiable » twice, and showed two things. The two press agencies refuse an automated reader (one answers 403, the other forbids it in its robots file): an agency's evidence is only ever what the search showed of its page, which the confidence cap already says. And the engine's first link was beside the question: the pages kept are now those whose title and excerpt hold words or figures of the claim, the closest first (`NEWS_FACT_RESULTS_PER_SEARCH`), and a search that returns none says « no result ».

What is not done: the check was not qualified on a corpus (one real run is an observation, not a measurement; a paid measurement awaits its budget); a claim that only agencies report often reads « unverifiable », for the reason above; a figure that lives only in a data table or a PDF is found by no passage and reads « unverifiable »; two publications repeating one dispatch are two sources for the code, which cannot see a dispatch; the owner's fifth selection rule arrived empty, and the four written ones are applied.

## Amendment 2026-12-02 (g) — an article is ready as it arrives, a page never stays stale, a hold is sized on its request

Owner report, the same afternoon and instance: French articles « stay blocked » on « being prepared in your language », read correctly once the article was opened, carry no category; « I do not understand "Automatic checks" »; and a hold measured at 15 to 200 times a call's cost. Measured: that account's sweep period stood at its maximum (fifteen minutes; sixty seconds by default). Thirty articles arrived at 13:47:06; none was prepared before the sweep of 13:57:24, which prepared twenty (its window) and left the rest to the next one; the twenty labels that sweep filed were not told to the open page, told only by the pass that leaves nothing to judge; and a page that is told said « the feed changed » and kept its stale rows until asked.

1. **What needs no model has no cadence.** The pass that settles a source shows, in that same pass, every reader's revisions of it whose words are already in their language (`prepare_arrived_originals`, bounded by `NEWS_ARRIVAL_ORIGINALS_MAX`): neither a model nor a reservation is involved, so the account's sweep period does not apply. The sweep keeps what it paces: the one paid door, and the backlog. « Who waits for which revision » has one spelling (`_unprepared`). A source just chosen makes its account due at the next pass: what a person asks for never waits for a period.
2. **Judged with what arrived, and said as it is filed.** An account that just gained readable articles is judged in that pass, under the same two bounds; and every pass that filed a judgement tells the account's pages, not only the one that drains the feed.
3. **A hint settles what is on screen.** « A hint never moves the list under its reader » stands, and was half a rule: a row on screen stayed stale. The page now takes a second look at its own request (`useNewsFeed`, one look per burst of hints); the same rows in the same order are shown as they now read (words prepared, categories filed), with nothing said; a list that itself changed keeps its rows at their place, each as it now reads, and says so (`lib/news/feed-settle.ts`).
4. **The setting says what it paces.** « Automatic checks » becomes « Background work pace »: the time between two passes over the account for what needs a model, with the two things it never delays said beside it.
5. **A hold is what a request is expected to cost at most, not what its slot could write.** The hold priced the slot's whole output allowance (fifty thousand tokens on that instance) for a headline of fifteen words, and counted the request in bytes. It is now priced on the request as the native tokenizer reads it and an answer as long as that request, never above the allowance (`NewsUnit.reading_tokens`, `pricing._held_tokens`); the call itself is still sent with the slot's allowance, so a model's thinking is never cut to fit a hold. Measured on the 72 paid calls of that instance: a hold stood at 135, 22 and 4 times the invoice (translation, feed assistance, article acts) and stands at 5.7, 4.7 and 3.1; no recorded call exceeds its new hold (the closest keeps 1.9 times its invoice), no answer, thinking included, having reached three quarters of its request. **What is given up:** the hold is no longer a strict ceiling. A call that writes more than it read costs more than was held; its invoice is recorded whole and counted by the next admission and the next dispatch check, so a day's allowance can be exceeded by one call's excess, itself bounded by the slot's allowance. **Why it is worth it:** under the default allowance an optional act's hold exceeded the whole optional share, so the digest, the subjects and the grouping could never be admitted on such a slot; and an unknown call's hold, which no age releases, weighs five to thirty times less on the days that follow. A plan frozen before this keeps the hold it was admitted with.
6. **« My categories » opens on its favourites.** No filter chosen elsewhere follows into the view; the favourites are the categories it shows as chosen; naming exactly them is naming none, so the address stays the view's own.
7. **Categories are chips.** Amendment (d) wrote them at the end of the article's line, after its source and its date, where they were not read. They stand under that line as chips of their own, in the feed and at the top of the article (`ArticleCategories`), in the theme's tint: a live trait, never grey.

What is not done: an article that needs a model still waits for its account's sweep; an open article does not re-read on a hint (its own preparation is polled, a category filed while it is read appears at the next opening); the new hold was replayed on recorded calls, not yet observed on new ones.

## Amendment 2026-12-02 (h) — a section says what its AI cost today, beside the switches that stop it

Owner request: News and Media spend model tokens in several functions, some without a click; a reader must see the day's use by function, in a discreet block that unfolds, and switch a function off or on from there. The aim is control: a budget and switches say nothing of what each switch costs.

1. **The day is read from the ledger, never counted again.** Every paid News call is in `token_usage_logs` under its job's run and every category judgement under the decision usage's name; `news/usage_today.py` reads the day back by function (the job's operation) and by trigger (asked, or done on its own), with the calls, the tokens read and written and the amount billed. A billed call whose job is gone is counted under no function: a count is exact, or it does not exist (ADR-185). Media does the same from its paid gestures' receipts (`media/usage_today.py`, ADR-401 section 15); there every line is a gesture's.
2. **One shape, one block.** `domains/shared/usage_today.py` is the shape every section publishes (`GET /news/usage/today`, `GET /media/usage/today`); `components/usage/UsageTodayPanel.tsx` is the one block, mounted at the foot of each page with the section's own words. Folded, it says the day's total and its calls; unfolded, the lines, the total against the section's allowance where it has one, and when the day starts again.
3. **The day is the allowance's day.** The UTC day the News allowance is counted on: a counter and a ceiling never tell two different days. The block says the reset in the reader's own zone (`resets_at`).
4. **A switch is the settings' own.** Each function News runs on its own (the essentials, the subjects, the grouping, the categories) stands beside its switch, written by the settings' one writer; a function switched off stays listed, unused, so that it can be switched on again. Translation has no switch (the allowance bounds it) and the block says so. What a reader asked for has none: it runs only when asked.

What is not done: no history beyond the day; the block is not mounted elsewhere, though the shape is generic (on the instance measured that day, the inbox analysis cost four times what News did); and 41 calls of that day carried no usage name in the ledger (0.20 €): they belong to no section's block, and are a gap of the ledger to look at on its own.

## Amendment 2026-12-02 (i) — a feed's excerpt carries no mark

Owner decision: « the Excerpt badge makes no sense, remove it ». Decision 4 kept the excerpt/full-body scope visible; on a card and in the reader that was a badge, and nearly every feed gives an excerpt, so it marked almost every article and told a reader nothing they could act on.

1. **The badge is withdrawn**, on the card and in the reader, with its string. An article whose text could not be read still says so (`unavailable`): that is a state a reader acts on.
2. **Nothing else of decision 4 moves.** `content_kind` is still stored and published; an excerpt is still shown as the publisher gave it, never completed; the publisher's link still stands under the text; and what a model read is still said where it matters (an explanation's and a fact check's `excerpt` scope).

What is given up: the page no longer says, article by article, that a text is the feed's excerpt and not the whole article.

## Amendment 2026-12-02 (j) — a point reads the page it is asked on, from a bar that holds one line

Owner requests of the same evening, on the feed's bar and on « a point ».

1. **A point reads every article its page shows.** It read the first twelve, the bound of a scheduled reading, whatever the page held, and its button said « twelve articles shown » over a page of forty. It now has a bound of its own, a page's longest length (`NEWS_AI_POINT_ARTICLES_MAX`, published as `point_articles`): the page's length decides, and the button says that very count. A scheduled reading keeps `NEWS_AI_SELECTION_MAX`, and each explicit act keeps its own ceiling in the one command (`_selection_refusal`). Sized on the development instance without any model call (2026-12-02): twenty previews read 7 400 tokens, thirty-three 9 800, their evidence assembled in 0.2 s; a hundred would read about 22 000. The plan is still refused before anything is sent when it does not fit the slot's window (`PLAN_TOO_LARGE`).
2. **The bar holds one line at every width**: the search, « sum up » and the filters. « Sum up » shows its mark alone, named for a screen reader and saying what it reads as its title. It stays the selection's act (its articles, its lifetime) and is drawn on the bar's line through the bar's published place (`NewsBarSlot`), as the Tools' header does.
3. **How the list is drawn stands in the page's head**, before the way to the settings (`NewsLayoutSwitch`): a choice of the device, beside what sets the page up rather than narrows it.

What is given up: a point's cost follows the page's length (a hundred previews cost about three times twenty), and its answer keeps the same few points for more articles.

## Amendment 2026-12-02 (k) — a pass tells each account once, and a page re-reads at most once per spacing

Owner report, once deployed: each time a source was added, the API's logs filled with errors and the page said « Too many requests », though everything then worked. Measured in production, read only (20:35–21:10 UTC): seven sources added between 20:48 and 20:54 brought 209 articles; each article shown in its reader's language made two commits (bound, then published), each commit a hint, about 420 in six minutes. Every hint had every open News view read the account's preferences, sources and topics again (about fifty reads a minute of each), until the account's read limiter refused 274 reads, its picture limiter 38, and the address's global limiter 32 more on other routes.

1. **A pass tells each account once, when it ends** (`events.news_hints_per_pass`). Inside the scope a commit records its accounts instead of sending; the end, normal or not, sends one hint per account; a commit after the end (a task the pass left running) is sent at once. The collection pass tells after its collection and arrival, then after its metadata and assists, so what arrived is told before a slow decision provider labels it; labelling already tells each account once, as soon as that account is done (gathered with the others', its hint would wait for their provider calls); a model-work claim and the lost-call sweep each tell once, the maintenance pass once. A request, a person's act, still sends its own.
2. **A page re-reads at most once per spacing** (`NEWS_SIGNAL_SPACING_MS`, `NewsSignalGate` at the one door the hints enter by): the first hint of a quiet moment is read at once, the others in one read when the spacing ends, so none is lost. Whatever a producer sends, a tab's background re-reads stay a fraction of the budget the person's own reads share with every tab.
3. **A picture that cannot be shown is an ordinary answer**: still 404, logged as information instead of a warning (thirteen articles whose pictures could not be read had filled the warnings 33 times in one minute).

Kept as they were, and why: the per-account limits (they bound a runaway client; the storm was the defect); APScheduler's « skipped: maximum number of running instances reached » when a pass bringing a backlog outlasts its five-second interval (the next tick waits, nothing is lost); pictures served `private, no-store`, so a page shown again reads its pictures again (a privacy decision). At 20:49 the account's picture budget was spent in 13 seconds: 45 requests refused, for 43 distinct articles of the newly added sources; what made more than 120 picture requests in that minute is not established from the server's records.

## Amendment 2026-12-03 (l) — a labelling pass and a fact-check's pages reach the consultation register

Owner request: every News act traced in the registers, in the right category. Measured on the
development instance, read only: ninety-one durable model acts each filed their decision and
their article read under one run (23 asked, 68 scheduled), and two acts were missing a read:

1. **A labelling pass read the articles in silence.** Nine billed passes had filed their
   decision (`news_labels`, `scheduled`) and no consultation, while the model was given each
   article's title and lead to judge. The pass's filer (`news_decisions.file_label_run`) now
   files `news_scheduled:article` under the pass's run, on the same condition as its decision
   (something was billed), so the two registers never disagree.
2. **A fact-check's research filed its search, not the pages it read.** The closest pages are
   read through the public fetcher (decision (f)): the web-fetch capability, filed as
   `news_manual:page` (`web_fetch`, as the assistant's own tool and a watched page are) beside
   the search; pages asked of which none could be read as an article are filed as unreadable,
   never as an empty read (`PageReads`: asked, opened).

Unchanged: the collection, the pictures and a source's discovery call no model and file
nothing; the person's own settings and clicks write nothing in the registers.

Evidence: `tests/integration/domains/news/test_labels.py` (on PostgreSQL: the pass's read beside
its decision, one run), `test_factcheck.py` (pages asked and opened, filed beside the search, a
page nobody could read filed as unreadable), each red before the change.

## Amendment 2026-12-03 (m) — the magazine is the desk's, and composes its page

Owner request: « la vue magazine pour News n'est pas vraiment satisfaisante, probablement à cause
de la contrainte qu'elle soit également disponible sur téléphone […] une véritable vue magazine,
travaillée et esthétique », then, between keeping the feed's order and sections by category, the
feed's order. Design: [News magazine](../superpowers/specs/2026-12-03-news-magazine-design.md).

1. **The magazine is offered on a wide screen only** (`NEWS_MAGAZINE_QUERY`). Below it the toggle
   is not drawn and a device that chose the magazine draws the cards (`newsLayoutDrawn`); only a
   press writes the device's choice, so a wider window draws the magazine again. Decision 3 stands:
   how the list is drawn is the device's choice, never the address's.
2. **It composes the page in the feed's order** (`lib/news/magazine.ts`, pure): one sheet, its
   stories parted by rules and column rules, the most recent article opening it across two
   columns, side stacks beside it, then a rhythm of feature, pictured columns and text-only
   briefs (set in rows as wide as the sheet) until the page ends; what remains at the end joins
   the briefs. Every article once and in order; the reading order is the visual order. The
   composition reads places, never what a source declares. Rejected: sections by category,
   which reorder the page, move an article when its label arrives and hold two or three articles
   each on a page of thirty.
3. **A wider sheet gains a column, never a larger picture**: three columns, four from
   `NEWS_MAGAZINE_WIDE_QUERY`, so that no picture is drawn wider than the image door serves it
   (`NEWS_IMAGE_EDGE`).
4. **No column ends on a hole**: a story alone in its cell lets its visual grow from 3:2 with the
   height its row leaves, and a stack spreads its stories. Where a place shows a picture and the
   source declares none, a plate in the theme's tint holds the article's kicker and title, never
   the neutral cover; a picture that fails to load keeps the cover in its frame, so nothing moves.
5. **The person's font** (owner rule 2026-11-24): the magazine's hierarchy is size, weight, case,
   tracking and rules; its titles go above the application's dense scale, an exception recorded
   in the design system.

What is given up: no magazine on a phone or a tablet held upright; in the magazine, the pictures
of stacked headlines and of briefs are not shown, and a picture beside a tall column of words is
cropped closer than 3:2.

## Amendment 2026-12-04 (n) — the account's budget is the one lever, and paid work keeps up with a heavy feed

Owner request: size News for a heavy reader, then « the budget can be changed by each user to
their needs: is it generic, optimal, reliable and robust? ». Measured in production, read only
(2026-12-02 to 12-04, one account, fourteen sources, about 350 articles a day after one
subscription brought 1,714 at once), and answered in the code rather than by instance values
tuned to one account: every value the environment templates carry is the code's default again.

1. **Everything News pays for draws on the account's budget, category judgements included.**
   Amendment (d) left it to be arbitrated: judgements were bounded by a count alone
   (`NEWS_LABELLING_DAILY_MAX`, then 1000), outside the euro allowance, while the setting
   promised a ceiling « for everything News asks of a model ». The count was reached two days
   running (323 articles left unfiled) with the account's budget unspent. A judgement is now
   automatic work: `budget.read_exposure` counts the day's judgements at their invoice, read in
   the usage ledger where the decision door files them (`labels/verdict.JUDGED_AS`, the one
   spelling the day's usage block reads too), so every admission sees them; a labelling pass
   reads the automatic room once (`budget.news_room`, the one computation admission and
   labelling share) and takes each billed judgement from it, stopping when it is spent. The
   count stays as a runaway guard the budget cannot see (a tariff read as nothing, a feed
   rewriting every item), its default raised to 10,000. What is given up: under a tight
   budget, categories wait with the translations; the last judgement of a pass may pass the
   share by its own price (a hold is not a strict ceiling, amendment (g)).
2. **Foreign titles are admitted by the window, not one per pass.** Amendment (e) kept paid
   translation « one at a time per account »: a pass admitted one title, so the account's
   background pace was its translation rate, about 51 titles an hour at 60 s. A source's 1,800
   foreign titles took more than a day, and new English articles waited 6 to 24 hours behind
   them (42 of 68). The paid door now admits each foreign title of its window while the budget
   has room, up to `NEWS_TRANSLATION_QUEUE_MAX` waiting per account
   (`admission._check_automatic_backlog`; a reading of the feed stays one at a time, since it
   reads the current corpus); the calls still leave one at a time per account, the person's
   own requests first (`scheduling.claim_due_jobs`). The pace no longer sets the throughput,
   so no instance value has to make up for it. What is given up: up to twenty holds may wait
   together, each priced as before.
3. **A figure is its value, not its spelling.** 88 title translations (4.7 %) and 11 of 44
   whole-article translations were billed, then refused. Every refused title held a figure,
   half of them an English thousands separator against 0.2 % of the accepted ones: the model
   wrote « 10 000 » and « 1,5 » as French does, and the rule compared spellings, refusing the
   typography the reader needs. `translation/validation.figures` reads each figure as the
   values it may stand for (a period or a comma before exactly three digits reads both ways),
   and `same_figures` pairs the source's figures with the answer's, one for one: « 1.5 % »
   written « 15 % » is still refused. A refusal is a `NewsTranslationRefused` whose code
   reaches the logs (`news_paid_answer_unusable`, `refusal`), and the prompt states what the
   rule enforces. What is not done: the refused rows are not retried on their own (a retry is a
   new paid act, which the reader offers), and the change was not replayed on a provider.
4. **A source's archive is not collected.** One feed listed its 1,442 items back to 2015, and
   each was translated and judged: of the account's articles, 769 were more than a year old
   when first seen, nearly all from that source, and they held the translation door for a day. An item a source dates before the
   longest horizon of its subscribers is no longer created (`repository._ingest_batch`; the
   horizon is read with the fenced source row, so collection makes no read of its own for it);
   an item already known keeps being observed, an undated one is created as before, and a
   subscriber who keeps articles longer brings older items in at the next read. What is given
   up: a new source shows nothing published before the horizon.
5. **What a reader is told.** A refused translation said « not available in your language
   yet », though nothing retries it: it now says the translation is unavailable, in the six
   languages. The settings panel and the FAQ say a judgement is paid from the daily budget.
6. **A warning is a problem; a page of pictures can be browsed.** A budget refusal of work
   nobody asked for logs as information (47 warnings a day), and so does a refusal raised
   inside a freshness check (`errors.refusals_answer`: the home card asking whether the feed's
   brief is still current filled the warnings 63 times a day while every request succeeded).
   The picture door allows 250 requests a minute per account, two and a half of the longest
   page, where 120 refused 96 and then 68 pictures within single minutes; it stays under the
   per-address flood backstop with the page's other reads, which a unit test holds.

Kept, and why: APScheduler's « skipped: maximum number of running instances » (21 to 80 a day
for the model work; the next tick waits, nothing is lost, amendment (k)); the default shares
and pace (a person who wants more of a function raises the budget, which raises every share at
once); the hold sized on an answer as long as its request (amendment (g): a thinking model's
answer is not known in advance).

Evidence: `tests/unit/domains/news/test_translation_figures.py` (figures read, paired and
refused), `test_refusal_levels.py`, `test_images.py`; on PostgreSQL,
`tests/integration/domains/news/test_labels.py` (judgements stop with the account's share and
resume when the person raises the budget), `test_budget.py` (the day's judgements in every
admission), `test_metadata_scan.py` (a pass admits its window up to the queue),
`test_news_retention.py` (an archive item is never created, and is when a horizon reaches it).

## Amendment 2026-12-05 (o) — the page reads as the person asked: its views, its rows, its acts

Owner requests of 2026-12-05, each applied where it reads (one ADR, one batch):

1. **The views** are the cinema's modes (`components/ui/segmented.tsx`): chips, the one shown
   pressed, in the order « Latest », « My categories » (where articles are filed), « My
   topics », « Saved », on their own line right above the search (the title's line keeps the
   page's acts), drawn with the bar they choose for; they share one row while their words fit,
   then go two by two, never a label cut. The Radix tabs are gone; the views' region is the
   page's.
2. **« Mark all as read »**, a square before the settings: `POST /news/read-all` marks every
   article the feed lists read at the revision it shows, in ONE statement under the owner's lock
   (`NewsReading.mark_all_read`: `INSERT … SELECT … ON CONFLICT DO UPDATE`, only the live
   articles of the person's subscriptions first seen up to the command, hidden ones included).
   An article already read where it stands keeps its version; every changed state moves its
   version, so a reader holding the former one is refused (CAS). The exact count comes back
   (`NewsReadAllView.marked`), said in a notice; `news_changed` re-reads the open pages. Proven on
   PostgreSQL (`tests/integration/domains/news/test_read_states.py`: a later arrival stays
   unread, a correction is read at its current revision, a second command changes nothing,
   another account is untouched).
3. **LIA's readings** (« the essentials ») stand under the bar, right above the articles,
   mounted outside the selection the bar's filters remount, so a filter never reads them again.
4. **The list**: from `sm` the picture is as tall as the words beside it (a column of 11rem, 13rem
   from `lg`, never under 6.5rem high); on a phone the row is its words alone — no picture is
   even asked for, and keeping or opening the source is done from the article
   (`NEWS_PHONE_QUERY`, asked as a maximum so an unmeasured screen draws the full row).
5. **A card** carries its keep and source icons beside its categories and its source, centred on
   those two lines: the foot under the summary is gone (its marks follow the summary).
6. **The categories read above the source**, in the list, the cards and the reader.
7. **The advertising set aside** is ONE button at the end of the count's line, « Show 17 ads »
   (`news.feed.set_aside_show_*`, plural), the former sentence its tooltip.
8. **The search field** shows « Search » alone; its name keeps « Search the articles ».

Evidence: `NewsPage.test.tsx` (the views' order and pressed state, right above the search and
after the title's acts, the command before the settings and the page read again, the ads'
button on the count's line); on PostgreSQL `test_read_states.py`; in the browser
`news-categories.spec.ts` (order, the ads' button beside the count), `news-feed-controls.spec.ts`
(the views between the title's line and the search, at 390 and 1280 px),
`news-presentation.spec.ts`.

## Amendment 2026-12-05 (p) — « Explain » and « Check the facts » follow the owner's method

The owner's method, verbatim in substance: *explain* — the context the information belongs to
(historical, economic, political, social, technological or any other relevant one); the
information itself for a newcomer as for an expert, with an expert's decoding of what it means
and a reading between the lines; a broadened perspective — its possible outcome, its impacts or
consequences, the events to follow — and an expert's view. *Check the facts* — tell verified,
factual information from opinions, unfounded statements, false information, loaded wording,
attempts at influence and imprecisions in the article, and correct them by cross-checking
trusted sites to deliver the exact information.

1. **The explanation's policy is ``cited_evidence_v4``.** Its research adds a fourth angle,
   ``analysis`` (what analysts make of it, ``core/i18n_news_research``), within
   ``NEWS_AI_WEB_SOURCES_MAX`` = 12 pages and ``NEWS_AI_WEB_SEARCH_SECONDS``. Its form
   (``news_assist_forms.txt``) asks three parts: the CONTEXT, points of kind ``context``
   quoting a page and insights of kind ``knowledge``, each naming its ``dimension``
   (``NEWS_CONTEXT_DIMENSIONS``: historical, political, geopolitical, economic, social,
   technological, scientific, legal, environmental, cultural, other — any other word is
   repaired to ``other``, never a refusal, ADR-184); the INFORMATION, one point of kind
   ``explanation`` for a newcomer, points of kind ``reported``, then points of the new kind
   ``decoding`` — the expert's reading, resting on the article's own words like a reported
   point (``news_ai_point_needs_article``) — and insights of kind ``between_lines``; the
   PERSPECTIVE, points of kind ``outlook`` and insights of kinds ``impact``, ``scenario``,
   ``to_watch`` and one ``expert_view``. ``NEWS_AI_INSIGHTS_MAX`` is 12 (only an explanation
   carries insights); ``NEWS_AI_POINTS_MAX`` stays 8 for every act. An answer written before
   reads as it did.
2. **The explanation's screen** (``NewsAssistAnswer``): the context under one sub-heading per
   dimension, in the listed order (``contextByDimension``) — a context naming no dimension
   (an answer written before) reads as it did, under no « other angles » —; the information
   in its blocks — « in plain words » on a tinted ground, « what the article says », « decoding »
   (``informationBlocks``) — and the model's reading between the lines framed as its own; the
   outlook's frames in a fixed reading order whatever the model's (impact, scenario, to
   follow, its view). Every frame says whose words these are.
3. **The fact-check's first act also flags** (``news_factcheck_claims_prompt``): ``signals``
   of five kinds — ``opinion``, ``unsupported``, ``loaded_wording``, ``influence``,
   ``imprecision`` — each with its block, the article's exact words and why. Read leniently
   and held by the code (``settlement._signal``): kept when its words are in the block it names
   (``core/quote_location``) and its kind is listed — capitals, spaces or hyphens are a
   spelling, mechanically repaired —, its quote the article's own spelling cut on a word to the
   bound the prompt publishes (``NEWS_AI_QUOTE_MAX_CHARS``, its ellipsis saying so), its reason
   cut on a word (``NEWS_FACT_SIGNAL_WHY_MAX_CHARS``); what is set aside is counted (``signals_withdrawn``). At
   most ``NEWS_FACT_SIGNALS_MAX`` are kept, the most telling first as the model lists them; what
   lies beyond the bound is counted and said (``signals_cut``), never silently dropped. An
   imprecision whose exact value can be checked is also listed as a claim. The second act
   carries them (``NewsFactInputs.signals``, ``signals_cut``), so its screen shows them
   beside the verdicts. A signal is never a verdict on its truth.
4. **A verdict corrects**: ``correction`` — the exact information as the passages state it,
   with its value, period and scope — is kept only when the settled verdict is short of
   « confirmed » and still rests on kept passages; a correction with nothing left to rest on
   is dropped, never shown (« false information » is the verdict, the correction its fix).
5. **The fact-check's screen** opens on its summary (verified, to correct, unverifiable,
   passages to read with care — every passage flagged, the ones left out included), gives « the
   accurate information » beside a verdict that has one, and sets the signals apart by kind, in
   the owner's order, each with its words and why, saying how many it left out.
6. **One vocabulary in two languages**: the dimensions, the model's kinds of addition and the
   kinds of flagged passage are the API's; ``test_news_ai_frontend_sync.py`` holds the page's
   copies to them, in order, and each to a name in the six languages.
7. **A reference source holds its path prefix as whole segments**: « ec.europa.eu/eurostat »
   held « /eurostatistics/… » too. One reading now decides whether a page belongs to a declared
   site, for these sources and Media's specialised sites alike
   (``web_content/urls.declared_site_holds``, ``test_declared_site_holds.py``).

No new paid call: each act stays one model call; the explanation's research makes one more
search. Evidence: ``tests/unit/domains/news/test_ai_explanation_web.py`` (decoding rests on
the article and is the explanation's alone, dimensions repaired, the model's own kinds),
``test_factcheck.py`` (signals kept and set aside, a kind repaired, the cut counted, a
correction kept or dropped), ``tests/integration/domains/news/test_fact_check.py`` (the first
act's signals frozen with the second act's plan and shown with its verdicts),
``test_news_ai_frontend_sync.py`` (the vocabularies), ``test_web_context.py`` (four
angles); ``NewsAssistAnswer.test.tsx`` (dimensions, a context naming none, blocks, outlook
order), ``NewsFactCheck.method.test.tsx`` (summary and its exact counts, correction, signals
and their cut in both acts).

## Amendment 2026-12-05 (q) — a picture never makes its row taller than its words

Owner report: « Vue liste : certaines vignettes ont une hauteur qui dépasse le standard que nous
avons fixé » — (o) item 4 set the picture as tall as the words beside it. Two things made a row
taller than that:

1. **The picture sized its frame**: the `<img>` stood in the flow (`h-full` of a frame whose height
   the grid was still computing reads as `auto`), so a portrait or square photograph at 176 px of
   width counted its own height — up to three times the words'. It is now out of the flow
   (`absolute inset-0`, `NewsIllustration`): a frame is sized by its place (its ratio in a card, a
   brief or the reader; the words beside it in a row), never by its picture.
2. **A mark lengthened the words**: what the article's state adds (an advertisement, a correction
   since it was read, an unreadable text) lies on a second line of the row's grid, under the words
   and beside no picture (`ArticleMarks`), the acts centred over both lines.

Evidence: in the browser `news-feed-controls.spec.ts` (every picture served as a portrait
photograph, at 768 and 1280 px: each row's frame within 1 px of its words, or the 6.5rem floor,
the corrected article's mark shown).

## Amendment 2026-12-05 (r) — LIA's help beside an article scrolls on its own

Owner report: « pour scroller vers le bas je dois scroller tout en bas de l'article ». Beside the
text (from `@4xl`) the help stayed in sight but was as tall as its answers, so its end came only
with the article's. It is now held to the window under the header (`max-h: 100dvh − 6rem`) and
scrolls on its own, without carrying the page (`overscroll-contain`), still sticky.

Evidence: `news-assists.spec.ts` (sticky, `overflow-y: auto`, the window's height less 96 px).

## Amendment 2026-12-13 (s) — a feed never proves the whole article; a refusal judges one answer

Two owner reports: articles shown incomplete while the publisher's page holds them whole, and
« En attente de traduction et exclus de la recherche textuelle : 100 », a count that only grew.
Both were measured in production (read only) before anything changed.

1. **A feed's words are an excerpt, whatever the feed declares.** A body made its item `full`
   and the page was never read. Production: of 1,771 revisions declared `full`, 1,108 held a
   picture's caption and 528 a teaser; one source alone gave its articles whole. On 31 public
   feeds an ellipsis ended only 42 of the 373 bodies declared full, and 26 of the 31 such
   articles opened were a teaser, a caption or a part, so no rule read from the feed can tell:
   the publisher's page decides, read at the person's opening
   (`translation/body.py`). A complete page is the article, its blocks keeping the structure a
   feed flattens, unless the feed's own body holds more than `NEWS_FEED_BODY_PAGE_RATIO` times
   its visible characters (twice by default); an unreadable page leaves the feed's own words as an excerpt; a feed that gave only its lead is
   refused, as before. A fingerprint keeps its inputs (`coverage` still says whether a body was
   carried), so this rule makes no revision.
2. **A Media RSS description is never article text.** feedparser reads it as a second
   description: the item's body when a lead came first, its lead when none did, and its detail
   type then decides how an HTML lead is read. The item's own markup, already parsed, says which
   words were a caption (`sources/parsing.py`); a lead or a body the caption repeats is kept.
   Those items change fingerprint once (on 21 feeds measured, exactly the 113 items whose body was
   a caption; none other).
3. **The page's article is chosen by its structure** (`web_content/html.py`). Teaser cards are
   `<article>` elements too: of several top-level ones, the page's holds more than half of the
   paragraph text they hold, else it is the only one holding the page's single `<h1>`; a chosen
   or lone `<article>` must hold that title or more than half of the page's paragraph text (a
   live page's side card is no article). Played on 56 real pages: 9 of the 10 refused for
   ambiguity resolved, each with its lead; the live page refused instead of shown as 55
   characters. Readability as a fallback was measured and rejected: 2 to 8 times less text.
4. **Bodies prepared from a declared body are re-opened** when no model was called for them
   (revision `a3f6c1d9e274`; 21 in production): the next opening reads the page. A paid one and
   every kept copy stay.
5. **A refusal judges one answer, under one rule** (`translation/retry_policy.py`, revision
   `b81e4c7d2f95`). A refused projection was final for the automatic pass: production counted 103
   titles « awaiting translation », all refused, 93 of them by a figure rule corrected on
   2026-12-05 that compared spellings (« 4.3 » against « 4,3 »). A projection now records its
   attempts, the rules version they were judged under and when it is offered again: a refusal
   before any call left is offered again at once; a refused answer (a call left and brought back
   no words, or words a check refused, billed or not) waits the next of
   `NEWS_TRANSLATION_RETRY_WAITS_SECONDS` (an hour, then a day, by default); every call that left
   counts, one attempt plus one per wait, after which only the person retries; an unknown outcome
   is never offered again by itself (ADR-221). Bumping `NEWS_TRANSLATION_RULES_VERSION`, a code
   fact `test_translation_rules_version.py` holds to what the rules decide, offers every
   refusal judged under an older rule again. The revision offers every known refusal of a feed
   article again once, an unknown outcome excepted.
6. **The page says what is true.** `NewsPage.untranslatable` counts, among the unsearchable, what
   nothing will prepare by itself; the feed and the dashboard card say it apart from what waits
   (`lib/news/translation-counts.ts`), in six languages. A record a feed declared « full » reads
   as an excerpt everywhere (`contracts.feed_evidence`, derived in SQL by `selection.py`), and a
   copy kept from it claims no more (`saved_copy.best_copy_evidence`); a copy kept after its page
   was read holds the whole article and says so.

What is given up: a feed that truly gives the whole text is read on its page too, one bounded
request per opening, and its article then carries the page's own chrome (a byline, a partner
block) where the feed's text was clean. A paid refusal may be paid again, once per
configured wait and per rules version. Caption revisions a feed no longer lists
keep their caption until they expire.

Evidence: `test_feed_bodies.py` (fingerprints recorded before the change), `test_article_body.py`,
`test_article_extraction.py`, `test_retry_policy.py`, `test_translation_rules_version.py` (it
fails on the figure rule of v6.1.0), `test_translation_refusals.py`, `test_feed_evidence.py` and
the two migration proofs on PostgreSQL; the cited article read end to
end (4,053 characters instead of 355).

## Amendment 2026-12-24 (t) — a translation's doubts are said beside their blocks

Owner report: « la préparation/traduction de l'article a échoué et ce n'est pas le seul ».
Measured in production (read only), then on a replay of two calls the owner allowed.

1. **What happened.** A Japanese source had been added that day. Its first two whole articles
   were paid for three times and refused three times (`news_translation_numbers`, a code this
   amendment retires), and over seven days 38 of the 39 refused translations carried it. A
   refused answer was kept nowhere, so the first unit of each article was sent again, outside
   every ledger: 193 blocks, each one returned. The rule of amendment (n) point 3 refused 30 of the 67 that hold
   a figure, and each of the 30 was a faithful translation: French writes « tridimensionnel »
   for « 3次元 » (13 blocks), « novembre » for « 11月 », « deux semaines », « un pour un »,
   « partir de zéro ». Behind that rule, the language rule would have refused the same article
   for three questions it quotes in English, kept as written. One block refused a whole
   article: with 45 % of its figure blocks refused, no retry could pass.
2. **A figure is in doubt, no longer paired one for one** (`translation/figures.py`). Figures
   are still read as values and paired by value. What stays unpaired is a doubt only when a
   value seems to have changed (a figure is left on each side) or when a precise figure
   vanished or appeared; a whole number up to `NEWS_TRANSLATION_SMALL_FIGURE_MAX` may be
   written in words by either side (a month, an hour, a rank, a count, « 1 million » and
   « un million »). A figure also reads in the other language's units: a myriad unit is part
   of its figure (« 3万 » is 30,000 and nothing else, so « 3 millions » is a doubt), a scale
   word, its abbreviation or a tenth adds the scaled value (« 7 milliards » and « 70亿 »,
   « $20M » and « 2000万 », « 3割 » and « 30 % »), an afternoon hour its reading on the other
   clock. Two figures that both state a scale meet on the scaled value alone: « 7 billion » is
   not « 7 millions », nor « 5 billion » the French « 5 billions ». Pairs are made on precise
   values first, the small numbers before the precise ones: the verdict does not depend on the
   order of the text. Equal figures are counted together, and the reading runs off the event
   loop (`judgement._figure_doubts`): searched one by one, 400 copies of one figure against
   800, as a model that loops writes them, took 4.7 s, eight times more at each doubling, on
   the loop that serves the conversations (found and fixed on 2026-12-25, before any
   deployment).
3. **A whole article is judged block by block, at publication** (`translation/judgement.py`).
   `validation.validate_unit` keeps what cannot be laid over its source (coverage, an empty
   span): that still refuses a unit when its call comes back, and the units after it are not
   sent. Figures and language are judged once the whole answer is known. For a whole article
   a doubt is a mark of its view (`NewsLocaleView.marks`): the translation stays what is
   shown, and the page says right after the block what was found, the publisher's own words
   under a figure in doubt, the language of words left as written (`NewsBlockNotes.tsx`).
   Words the article quotes in a language that is not its own are kept and named, never
   counted; the article is refused only when more than
   `NEWS_TRANSLATION_UNTRANSLATED_MAX_SHARE` of its own words were left untranslated. A title
   and its lead are refused only when left in another language, a list being read in the
   reader's own; the automatic pass offers them again (amendment (s) point 5).
4. **A doubt in a title is said, never a reason to refuse it** (2026-12-25). This amendment
   first kept refusing a title on one doubt, because a list had nowhere to say it: a faithful
   title was then paid for up to three times and left unavailable, over a figure its reader can
   check in the article. The lists now say it.
   - `news_translations.figures_to_check` names which of the title and the lead holds such a
     figure, beside the words themselves: a list decrypts no view. ONE rule decides what leaves
     an article's page for the lists (`evidence.listed_words`): a part left in another language
     is not given, a figure in doubt is given with its doubt, whether the title was prepared on
     its own or lent by a whole article.
   - Whoever gives these words to somebody gives the doubt with them. The page's layouts, LIA's
     readings of the feed, the passages an answer quotes, the claims of a fact check, the home
     and the feed wear « Figure to check » (`NewsFigureSign.tsx`), beside the part they show and
     no other. LIA's help beside an article, the fact check and the chat's reading of an
     article are given the publisher's own words and told to take the figure from them; the
     chat's search names the part concerned and sends to the article; the heartbeat and a
     proactive discussion are told never to state the figure, and a watching routine's reason
     says it is not verified. The rule is told where a doubt exists and nowhere else (ADR-284).
     In a text a reader may receive cut, the doubt comes before the words it concerns, or
     against them, never after: a cut takes the figure with it, never the doubt alone.
   - Two guards hold the list of those surfaces complete, each module that holds an article's
     words telling the doubt or saying why no reader meets them there:
     `test_figure_doubt_is_said_guard.py` for the server, `figure-doubt.guard.test.ts` for the
     page.
5. **The verdict is said by its facts.** `news_translation_judged` carries, for each answer,
   the spans judged, those holding a figure in doubt, those left in another language, those
   kept as quotations, the untranslated share and the refusing rule's code;
   `news_translation_unpublished` says an assembly that was refused, by the same code. A
   refused title belongs to a job that succeeded: its answer stays with the job until the
   job is cleaned, so the next diagnosis needs no paid replay.
6. **Rules version 2.** Every refusal judged under version 1 is offered again by the automatic
   pass, which prepares titles; a refused article is retried by the person, as before. A title
   already shown passed the stricter rule: it has nothing to check, which is the column's
   default (migration `e5a27c91d4b8`).

What is given up: a small whole number, a small count of millions included, that vanished or
that a translation spelled out wrongly (« 3 » rendered « cinq ») is no longer seen. A precise
figure the source wrote in words and its translation in digits (« quarante-huit heures »,
« 48小时 ») is still a doubt: number words are not read, nor is a unit the rule does not know
(« 3만 », « 5 lakh »). That costs an article a note and a title a sign its figure did not
deserve: of the 26 distinct titles production had refused after payment, a faithful
translation written by hand wears none for 22, the four others hold such a number. An answer
left untranslated is seen once the whole answer is known: the units after it were sent, and
paid. A sign says that a figure is to be checked, never which one: the article's page shows the
publisher's words under it. What a model is told of a doubt is an instruction: nothing reads
its answer back to see whether it was followed.
The prompt is unchanged: it still asks for every figure in digits, and the rule was measured
on the answers it produces; saying in it what the rule tolerates is a change of wording to
measure on a provider first. A view that carries marks is not read by a build from before
them; a view without one keeps its stored form. Going back below the migration keeps a title
published with a doubt on screen, without its sign.

Evidence: `test_translation_figures.py` (the forms measured, and a verdict that does not
depend on the order of the figures), `test_translation_judgement.py`,
`test_translation_marks.py` and `test_figures_to_check.py` without a database, then on
PostgreSQL `test_translation_marks_pg.py` (an article published with its marks, a headline
given to the lists with its doubt and never in another language, a title left in another
language refused then offered again), `test_figures_to_check_pg.py` (what each surface is
given), `test_kept_titles_and_saved_articles.py` (an excerpt cut right after the figure
still tells its doubt) and `test_news_figures_to_check_migration.py`; the two guards of point 4,
`test_translation_rules_version.py`, `test_news_marks_frontend_sync.py`,
`NewsBlocks.test.tsx` and, in the browser, `news-reader-marks.spec.ts` and
`news-figures-to-check.spec.ts` (six languages, both themes, a narrow phone at
the largest text). The rule as written was played on the 193 replayed answers (30 refusals
become no doubt, both first units publish, the three quoted questions named), on the 292
figure-bearing blocks of the translations production had accepted (no doubt), and on errors
injected into the replayed answers (each of 138 precise figures changed or dropped is seen; 73
of 75 small ones changed, none of 75 dropped). The two units no attempt had ever reached were
replayed the next day (117 blocks, no doubt): both articles publish whole.

## Amendment 2026-12-26 (u) — passes overlap, and the limit bounds the instance

**Measured** in production on 2026-12-26: the News model work (every five seconds) was skipped
around each long call (« maximum number of running instances reached »). A pass waited for its
own calls, and APScheduler held the job at one instance, so a slow call held back the jobs of
every other account.

**Decision.**

- **Passes may overlap** (`infrastructure/startup/scheduler_news.py`): the job's `max_instances`
  is `NEWS_LLM_CONCURRENCY`, so a pass waits for its own calls, never for another's.
- **The limit bounds the instance, not the pass** (`scheduling.claim_due_jobs`): under the same
  instance lock as the claim, the jobs other passes hold (running, claim still fresh) take their
  places first, so the calls in flight stay within the setting however many passes run.
- The account's fence is unchanged: a job is claimed only for an account with no job running
  under a fresh claim and no call dispatched, so a person's calls still leave one at a time.

**Guards.** `test_the_limit_bounds_the_instance_when_passes_overlap`
(`tests/integration/domains/news/test_job_fairness.py`, on real PostgreSQL).

## Operational references

- [Technical contracts](../technical/NEWS.md)
- [User journey](../guides/GUIDE_NEWS.md)
- [Recovery and evidence](../runbooks/NEWS_RECOVERY.md)
- [Test matrix](../superpowers/plans/2026-11-30-news-validation.md)

This composes ADR-185 (exact counts), ADR-263 (claims and registers), ADR-272 (account/platform spend), ADR-280 (switches preserve records), ADR-284 (versioned prompts), ADR-304 (no transaction across a wait), ADR-323 (declared language), ADR-325 and ADR-374 (native decisions and their thresholds) and ADR-326 (pinned public fetching).
