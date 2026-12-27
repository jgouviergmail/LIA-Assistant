# Whole documents

A question some passages settle is served by a search. A request about what a SET of documents gives
(« every decision of every meeting », « every line this supplier billed ») is served from the documents
themselves: LIA identifies them, reads each one whole, and says what its answer, its page or its
file is built on. The person chooses nothing. The decisions and their measurements are in
[ADR-428](../architecture/ADR-428-What-A-Set-Of-Documents-Gives-Is-Read-From-Whole-Documents.md);
this document is the map of the code.

## From a request to an artefact

```mermaid
flowchart TD
    Q[Person's message] --> R[Retrieval: a few passages, with what they cover]
    Q --> A[Query analyzer: the domains]
    R -->|passages found, something to build| J[found_documents: the documents join the analysis]
    A --> J
    J --> E{Engine}
    E -->|auto, built on documents| L[Loop]
    E -->|pipeline asked| P[Plan]
    L --> D[list_user_documents_tool]
    P --> D
    D -->|prose, a narrow request| W[read_user_document_tool: whole, by windows]
    D -->|the data of a set| X[extract_documents_data_tool: a dataset, checked]
    W --> S[Answer]
    X -->|its reference| G[generate_interactive_page / generate_document]
    X --> S
    G --> C[A page is run before it is shown]
    C --> S
```

## What each step is

| Module (`apps/api/src/`) | Role |
|---|---|
| `domains/rag_spaces/coverage.py` | What a search covers, counted in its own snapshot, and its words (`statement_lines`, `place_lines`) |
| `domains/rag_spaces/retrieved_context.py` | What a search found, and the ONE rendering of it, for the injected block and for the tool |
| `domains/rag_spaces/document_listing.py` | The exact content of a space, or every document ranked for a subject |
| `domains/rag_spaces/document_text.py`, `domains/agents/tools/text_window.py` | Several documents as one text, by stated windows |
| `domains/rag_spaces/datasets/` | The dataset: the record type, the transcription, the check, what is kept |
| `domains/agents/tools/documents_tools.py`, `documents_dataset_tools.py` | The four tools of the documents; `asked_documents.py` is what they share |
| `domains/agents/documents/` | Their manifests, one wording each, read by the manifest AND by the schema the loop binds |
| `domains/agents/tools/dataset_reading.py` | An artefact's side: a dataset read by its reference, and what the result says it is built on |
| `domains/agents/tools/source_material.py` | An artefact built on no dataset: what a plan may chain into it, and what its writer was handed |
| `domains/interactive_pages/data_slot.py`, `domains/agents/interactive_page/page_data.py` | The data element of a page, filled by the host |
| `domains/document_generation/dataset_tables.py` | A pattern row of a table, drawn for each record |
| `domains/shared/artefact_fields.py` | The grammar both artefacts name a field in |
| `domains/agents/services/found_documents.py` | What the turn's retrieval found joins the analysis of a turn that builds something |

A page's run is described in [INTERACTIVE_PAGES.md](INTERACTIVE_PAGES.md).

## The dataset

```mermaid
flowchart LR
    O[An opening of each document] --> T[One record type]
    T --> F[Each document transcribed whole, window by window]
    F --> K{The check, in code}
    K -->|lines missing| U[One correction of the window at fault]
    U --> K
    K --> N[Kept under a reference, for its account]
```

- **One record type for the set**, decided on an opening of every document and the person's own
  words: what one record is, the fields of a record, the fields of the document. The schema of the
  answers is built from it (`record_type.transcript_schema`).
- **The check is code, never a model** (`control.check_transcript`). Every line of the document that
  holds figures or a sentence is looked for in the transcription, every transcribed value is looked
  for in the document. What it finds is NAMED, line by line and value by value: the lines nobody
  accounted for (`unresolved`), the values the document does not write (`unwritten`).
- **What it proves is that everything is there, not that everything is in its place.** WHICH record
  a value belongs to is the transcription's reading of the layout. Two rules were tried on it
  (2026-12-25). One was only measured on documents of a single layout, so nothing says it holds
  elsewhere; the other let a third of the altered figures of the fictional corpus through. Neither
  is in the code. What had misplaced values was the text handed to the transcription, a table read
  cell by cell: it is corrected where a PDF is read
  ([ADR-400](../architecture/ADR-400-One-Door-Reads-A-Document-By-OCR-Where-Its-Words-Are-Pictures.md),
  amendment 2026-12-25).
- **A correction is a new request, sent once** for the window that lacks lines, with those lines
  under its eyes. It is kept only if it holds at least as many and writes no more invented value.
- **A line left is kept, never lost.** What no record holds after the correction, and the
  transcriber did not call page furniture, joins the remarks as the document writes it, with no
  label (`transcription.Transcription.kept`); one the document repeats is kept once. The balance
  after each movement of a statement has no field when a record is a purchase: it is in the data
  all the same. A line is bounded (`windows.LINE_CHARS`), so a text laid out with no line break
  keeps the piece at fault, not the whole.
- **The window folds to the slot**: its output budget and its call's time
  (`transcription.window_chars`). No call starts that could not end within the tool's step; a
  document left for want of time is named, and a further call adds it to the same dataset.
- **Kept, never sent back whole**: a small dataset comes with its records, a large one with its
  counts and a sample. The reference is read for its account alone, for the time
  `RAG_DATASET_TTL_SECONDS` sets.

Its three calls live in `prompts/v1/document_dataset_*.txt`, on the `document_extraction` slot of
admin-llm-config.

## What an artefact says it is built on

The result of a page or of a generated document carries the documents by name, the exact counts and
what the check left, attributed to its documents: the lines their transcription left
(`unresolved_in`), the values not written there as transcribed (`unwritten_in`). It asks the model
to tell the person which documents those are.

**The transcription's own result gives no total of what the check left**
(`dataset_reading.told_by_document`). It says under the name of which document to look, and that
only a gap in a document the person asked about is theirs to hear. A plan transcribes every
document its listing ranked, whatever its kind: told « 4 lines, 13 values » of fifty of them, an
answer gave both to the three statements it was asked about (measured 2026-12-25). Counts are for
the artefact, told by the documents it shows.

**What the check left is quoted, a little of it** (`dataset_reading.left_by_the_check`, one form for
the transcription's result and the artefact's): a count alone cannot be judged. Told of three lines
of forty invoices, a turn read twelve whole documents again to find which, in vain. Quoted, a line is
judged by what it says: the rate of a tax is no gap in a list of amounts. The quotes are the
documents' words, so they are data of the result, marked as external content, never its sentences;
and no sentence holds the reference of the dataset, a word between tools an answer gave to the person.

**An artefact that shows some of the documents is told by those** (`ReadDataset.shown`). A plan
transcribes every document its listing ranked, those of a neighbouring subject included, and the
artefact shows the ones the request is about: told of the fifty, an answer listed them all under a
page of three statements, with the gaps of the forty-seven others. Which ones it shows is
established, never declared:

- **a page**, when it chooses its documents (`part`, or a condition on a field), by its run: a
  document is shown whole when every value held of it is read in the views, in part when a word only
  it has is read, or most of its values and most of those only it has (`run_check.Seen`). The few
  figures of a short document are all read on a page of hundreds, by coincidence: they are not
  enough;
- **a document**, by the documents its tables take their rows from (`TablesFilled.documents`).

The counts and the gaps are then theirs, `documents_in_data` says how many the data holds, and the
documents out of them that gave no record though they say something are named (`nothing_from`): no
artefact can show them. A page in which no document is recognised (totals, a ranking of means) is
told by all the data, and a gap is then for the model to raise only when it is in a document the
person asked about.

**Built on no dataset, an artefact says what its writer had** (`source_material.handed_said`): how
many characters of text, or, with none, the instructions it worked from, quoted as data. The answer
reads the tool's words, never the artefact. Told nothing, it presented as built on the person's
documents a page that held no data. Told « no source » alone, it called empty a document holding
every amount the person had just given. With the instructions under its eyes it says what is missing
when something is (eight answers of eight replayed, 2026-12-25) and nothing of it under a shopping
list (none of eight).

`source_data` is published as text and receives whatever a step returned
(`source_material.SourceMaterial`): a plan chains `$steps.step_1.web_searches`, which is a list. It
is not a union naming a list, because the executor splits a text on its commas for a parameter that
takes one.

## Three rules of a plan

1. **What the turn found is known to its plan.** `with_found_documents` runs between the analysis
   and the choice of the engine. It adds the `document` domain when the turn builds something on
   documents (a tool with a parameter typed `document_dataset_id`), its catalogue holds the tools
   of the documents, and its retrieval served passages. It reads the context prefetched at the
   router's entry: with `RESPONSE_CONTEXT_PREFETCH_AT_ROUTER_ENABLED` off, nothing joins.
2. **A source comes with the tool that needs it** (`services/catalogue/closing.py`), past the cap if
   no seated tool may leave.
3. **What a plan writes in a form its tool refuses is repaired when the plan is built**
   (`services/planner/parameter_repairs.py`), when nothing of it is in doubt: a reference to a list
   wrapped in a list, where the parameter takes an array of plain values; a null for « not
   provided », on an optional parameter of a native tool.

## Configuration

| Setting | Meaning |
|---|---|
| `RAG_SPACES_DOCUMENT_PAGE_MAX` | Documents one call lists, reads or transcribes; published by the tools |
| `RAG_SPACES_DOCUMENT_OPENING_CHARS` | Opening characters a listed document comes with |
| `RAG_DATASET_CONCURRENCY` | Transcription calls at once |
| `RAG_DATASET_WINDOW_CHARS` | Most characters one call reads; the slot may hold it lower |
| `RAG_DATASET_TYPE_EXTRACTS`, `RAG_DATASET_TYPE_EXTRACT_CHARS` | What the record type is decided on |
| `RAG_DATASET_INLINE_CHARS` | Under it, a dataset comes with its records |
| `RAG_DATASET_TTL_SECONDS` | How long a reference is kept |
| `RAG_DATASET_TOOL_TIMEOUT_SECONDS` | What the tool's step waits; two calls of the slot lift it |
| `INTERACTIVE_PAGE_DATA_MAX_BYTES` | Most data a page carries; past it, refused with the figures |

## Adding an artefact built on documents

Declare a parameter typed `document_dataset_id` (`documents/dataset_manifest.DOCUMENT_DATASET_ID`)
on its manifest and read it through `dataset_reading.read_artefact_dataset`. The planner is then
offered the reference, the rule on what the turn found applies, and « auto » hands such a turn to
the loop: the three read the declaration.

## Checking a change

```bash
cd apps/api
.venv/Scripts/pytest tests/unit/domains/rag_spaces tests/unit/domains/agents/documents tests/unit/domains/agents/services/test_found_documents.py tests/unit/domains/agents/orchestration/test_dataset_chain_plan.py tests/unit/domains/agents/orchestration/test_artefact_material_from_a_step.py -v
```

`tests/unit/domains/rag_spaces/test_search_coverage_guard.py` keeps the coverage on every search and
its rendering in one module.

Three benches need an instance and are run by hand, on a fictional corpus whose content is known
exactly (`apps/api/scripts/rag_bench/`):

| Bench | What it proves |
|---|---|
| `measure_whole_documents.py` | Real turns, on both engines: what each page displays and each answer says of the documents asked about, and, for two requests that name none (a game, a shopping list), that nothing of the corpus is in what is made. It files its corpus on the account it is given and removes it at the end |
| `measure_documents_dataset.py` | The transcription alone, against the answer key |
| `measure_page_runs.py` | The run of pages with a planted fault, in the instance's browser |
