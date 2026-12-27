# ADR-428: What a set of documents gives is read from whole documents

**Status:** Accepted, 2026-12-23; built 2026-12-24 and 2026-12-25. Owner request: a page asked on
everything a set of documents gives came out partial in production; find the cause and correct it
in a way that is « générique, fiable et robuste ». Three things he said decided the design. The unit
is never a whole knowledge space, it is « tous les documents identifiés par le RAG ». The person
states a request « sans se soucier de savoir si c'est du RAG ou du document », and « c'est LIA qui
va devoir arbitrer ». The limits had to be met with measurements, « pour garantir le réel », before
anything was built.

Amends [ADR-370](ADR-370-A-Page-The-Model-Writes-Runs-In-The-Chat-In-The-Strictest-Frame.md) (a
page is run before it is shown),
[ADR-390](ADR-390-The-Automatic-Mode-Chooses-The-Engine-Per-Request.md) (a fifteenth reason) and
[ADR-183](ADR-183-Catalogue-Closure.md) (a source sits past the cap). Applies
[ADR-141](ADR-141-Active-Knowledge-Layer.md) (the knowledge spaces as an active capability),
[ADR-400](ADR-400-One-Door-Reads-A-Document-By-OCR-Where-Its-Words-Are-Pictures.md) (one door reads
a document), [ADR-286](ADR-286-Tool-Result-Projected-Per-Item-Under-A-Token-Budget.md) (a result under
its budget, its cut stated),
[ADR-184](ADR-184-Published-Bounds-And-Non-Prescriptive-Verdicts.md) and
[ADR-185](ADR-185-Exact-CRM-Counts-And-Readable-Relayed-Messages.md) (what is enforced is published, a count
is exact), [ADR-303](ADR-303-Tool-Failure-Restitution.md) (a failure is said),
[ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md) and
[ADR-414](ADR-414-A-Provider-Call-Is-Spent-On-What-Changed.md) (what each trigger costs).

Technical document: [WHOLE_DOCUMENTS.md](../technical/WHOLE_DOCUMENTS.md). Plan and journal, with
every measurement: [2026-12-23-documents-entiers-plan.md](../superpowers/plans/2026-12-23-documents-entiers-plan.md)
(French).

## Context

A search returns passages. It answers a question that some passages settle, and that is what the
knowledge spaces were built for. « Every line of every invoice » is another kind of request: the
search only says WHICH documents it is about, and each of them then has to be read whole.

Nothing in LIA made that difference, and nothing failed. The turn, rebuilt and replayed: thirteen
documents held what was asked, the retrieval gave five passages of four of them, and nothing said
they were a sample. The model wrote its page at once from what it had under its eyes, found out
afterwards that there was more, and could not make the page again. It showed 11 values of 247.
Four causes, one per step:

- a search did not say what it covers, so an excerpt read as the content;
- no tool lists the documents a subject is about, and the reader took one document at a time;
- every value a page or a document shows was retyped by a model, which shortens a long list;
- a page nobody ran was announced as finished, broken or not.

A fictional corpus with an exact answer key (`apps/api/scripts/rag_bench/whole_documents_corpus.py`)
reproduced it in real turns: nine evaluation sheets gave a page built on six, showing 18 values of
90; twelve invoices gave a page built on six; and the pipeline made no page at all.

## Decision

**1. A search says what it covers.** The passages a turn is given unasked and the result of the
search tool carry the same coverage, counted inside the search's own snapshot
(`rag_spaces/coverage.py`): passages shown, passages that matched, and for each space touched how
many documents and passages it holds. Each passage says its place in its document. One rendering,
versioned (`prompts/v1/rag_context_format.txt`), says what it means: a sample for a precise
question, never the whole content. A coverage that could not be counted leaves the search serving
and says only what it counted itself.

**2. Documents are identified before they are read.** `list_user_documents_tool` gives the exact
content of a space, or EVERY document ranked by its best passage for a subject, exactly and with no
threshold (`rag_spaces/document_listing.py`). Each comes with its opening words: two people's
documents on the same template carry the same rank and look-alike names, and are told apart by
them alone. The model keeps the ones the request is about; the tool never cuts in its place.

**3. Several documents are read whole, as one text.** `read_user_document_tool` takes several
identifiers and reads by stated windows, each document announced by its name. It is the road of
prose and of narrow requests. More documents than a call takes are refused with the bound.

**4. The data of a set of documents is a dataset, transcribed whole and checked against them.**
`extract_documents_data_tool` (`rag_spaces/datasets/`) decides ONE record type from a sample of
every document, transcribes each document entirely into it, then compares each transcription with
its document in code: a line that holds figures has its figures, a sentence is found again, a value
transcribed is written in the document. One correction per window at fault, kept only when it holds
at least as many lines and invents no more. The transcription never narrows to the request: told
to restrict itself, an extraction lost lines and could no longer tell what it skipped from what it
forgot, so the choice belongs to whoever uses the dataset. What the check could not place is kept
among the remarks, as the document writes it, and said document by document with its first lines
quoted: a count alone sent a turn back to twelve whole documents to find which lines it meant, and
a total of all of them was given to the three documents the person had asked about.

**5. An artefact reads its data by reference.** `generate_interactive_page` and
`generate_document` take `source_dataset`, the reference of a dataset. The page's writer is told
the FORM of the data and writes one data element the host fills (`interactive_pages/data_slot.py`);
the document's writer writes one pattern row per table and the renderer draws it for each record
(`document_generation/dataset_tables.py`). No model copies a value. The weight a page carries is
bounded, refused with its figures before any writer is paid.

**6. A written page is run before it is shown** (ADR-370 amendment of the same day): in the chat's
own frame, cut off from the network, each control pressed, and the text its views really display
compared with what the page declares it shows. A page at fault goes back to its writer once.

**7. An artefact says what it was made from, by the documents it shows.** Its result names them,
with what the check left in each (`agents/tools/dataset_reading.built_on`). A plan takes along
documents nobody asked about: a page holding every value asked for was first announced as
incomplete for theirs, then as one nothing vouches for, to be compared with the statements it
showed line for line. So which documents an artefact shows is ESTABLISHED, by the run of a page
(`interactive_pages/run_check.Seen`) or by the rows of a document's tables, and its result is told
by those (`ReadDataset.shown`). A page is one of whole documents when every value of theirs is read
in its views, and nobody has to doubt it. Built on no dataset, an artefact says how much text its
writer was handed, or quotes the instructions that were all it had
(`agents/tools/source_material.handed_said`): an answer reads the tool's words, never the artefact.
One presented a page holding no data as built on the person's statements; told only that there was
no source, others called empty a document that held every amount the person had just given.

**8. LIA arbitrates on what it knows, never on a signal.** The analysis flags a request for a whole
set about four times out of five: it reinforces, it decides nothing. The loop arbitrates from the
coverage it reads and from what the tools say of themselves. A plan has no such reading, so three
rules give it what the turn knows:

- **what the turn's retrieval found joins its analysis** when the turn builds something that can be
  built on documents (`services/found_documents.py`): the words of a request rarely say where the
  data is, and three analyses of fourteen left the documents out;
- **an « auto » turn that builds something on documents runs in the loop** (ADR-390 amendment):
  which documents belong is judged once they are listed, and nobody judges between two steps of a
  plan;
- **a tool a plan is offered comes with the source of what it requires**, past the cap if every
  seat is held (ADR-183 amendment), and a result a plan chains is received as the manifest tells
  the planner to write it (`source_material.SourceMaterial`, `planner/parameter_repairs.py`).

## What each trigger costs

| Trigger | Provider calls | Why |
|---|---|---|
| Coverage of a search | none | counted in the search's own snapshot |
| Listing a space, or by name | none | one SQL statement |
| Listing by subject | one embedding | the subject is ranked, the person's message is not |
| Reading documents whole | none | text already extracted |
| Transcribing | one call for the record type, one per window of each document, one more per window at fault | nothing else can turn a layout into records |
| A page or a document on a dataset | one call of its writer | the data is not in the call, its form is |
| Running a page | none; a second call of the writer when the run finds it at fault | a browser context of the worker |

Every call is the turn's, on the slot an administrator configures (`document_extraction`,
`interactive_page`, `document_generation`), under both spending ceilings.

## Consequences

- Real turns on the fictional corpus, each page judged on what its views display: the loop shows
  everything the documents give on the seven requests, every record of the sheets, the invoices and
  the statements included. Before, the same requests gave six documents of nine and six of twelve.
- The same chain runs in the pipeline, at a greater cost: nobody chooses between the listing and the
  transcription, so it transcribes the whole page of the ranking (fifty documents where the loop
  kept three, on the statements).
- A precise question is served as it was: the same passages, a hundred tokens or so of coverage
  beside them.
- `scripts/rag_bench/measure_whole_documents.py` replays the proof, on both engines, with real
  turns; `measure_page_runs.py` runs the pages with a planted fault in a real browser. Both need an
  instance and are run by hand; the guards run in CI (`test_search_coverage_guard.py`).
- A new artefact joins by declaring one parameter typed `document_dataset_id`: the planner's hints,
  the loop's choice and the rules of decision 8 read that declaration.

## Limits, stated

- The check proves that every value transcribed is in its document and that no line is left out,
  never that a value stands in the right record. The case met came from the text itself, a table
  read cell by cell, and is corrected there (ADR-400, amendment 2026-12-25).
- A cell that writes several numbers is held to its numbers alone: the words of a dated sentence are
  not checked. Two rules that read them, a line's labels set apart or not, were replayed on 409
  transcriptions (2026-12-25): they found no loss, and called missing 37 to 39 lines whose facts were
  all there (a title whose date is kept, « Le bureau décide de… » written without its opening words).
- A set beyond what one call transcribes is completed by further calls into the same dataset, up to
  what a page may carry; past it the page is refused, never sampled.
- In a forced pipeline, documents of a neighbouring subject enter the dataset. The page filters on
  the request and its result is told by the documents its views show; the person is the one who can
  object to one, or miss one.
- A document is recognised on a page by what only it has. One whose every value is another's too is
  told as shown when its values are on the page: nothing could say it is not.
- Measured on one configuration of the slots, the development instance's.

## Rejected

- **Correcting it by the prompt alone.** Told what it lacked and to be exhaustive, with the tools of
  the day, the loop read every document whole, then retyped a tenth of it into its page.
- **A threshold, or a rule on ranks, to pick the documents.** Over the threshold measured stood two
  hundred documents; the largest gap between two scores took both people's documents on a shared
  template. Which documents belong is a judgement.
- **Handing the whole texts to the page's writer.** It showed three values in four and one long
  sentence in three: a writer that retypes shortens.
- **An extraction restricted to the request.** It lost lines, and the loss could not be told from a
  choice.
- **Wiring on the analysis's signal**, for the instruction or for the engine: one request in five
  would be served as before.
- **A page that marks its own completeness.** The writer declares what the page shows; whether it
  does is established by running it.
