# ADR-400: One door reads a document — whole, by stated windows, and by OCR where its words are pictures

**Date:** 2026-11-26  
**Status:** Accepted. Implemented; proven by unit tests over real bytes (PDFs, multi-page TIFFs,
Word files of pasted scans built in the tests), by the indexing pipeline's own tests, by a
PostgreSQL integration test of the ledgers (`token_usage_logs`, the decision register), by a
migration replay from an empty database, and by a hermetic browser journey of the document row.

## Context

On 2026-11-26 the owner asked LIA to summarise the minutes of a 2017 general assembly kept in a
knowledge space. The answer said the Word file stopped in the middle of resolution 11-3 and that
the PDF of the same name « could not be read »; the original goes to resolution 11-4. Measured in
production (read-only): two separate defects met on one question.

- **A document was read through a fixed cut.** The drive's reader cut a document at 20 000
  characters (`WORKSPACE_DOC_READ_MAX_CHARS`), the space search returned excerpts cut at 400
  characters, and nothing said either cut to the model.
- **A document whose words are pictures was read nowhere.** The PDF was a scan: the space had
  refused it (`scanned_pdf_no_text_layer`, with a remedy sending the person through Google Docs).
  The same scan joined to a chat message reached the model as NOTHING, a warning in a log the only
  trace; a PDF or a picture on the drive was « binary »; only a mail's attachment was looked at,
  by the vision slot, four pages at most.

The owner asked for both: read a document whole, and « apply OCR to every document type that cannot
be read, through ONE central helper, also when a document is added and vectorised — reporting the
tokens and euros it costs, and the AI actions register ».

## Decision

### 1. A document is read whole, by windows sized to its reader, every cut stated

`agents/tools/text_window.py` cuts a text into windows sized to the budget of the slots that read
it (`read_window_budget`: the smaller of the loop's and the response's tool-result budgets, minus
the envelope), at a line break or a blank, and says where it stands: « characters a–b of N; the
text continues: call again with offset=X ». `read_document_tool` reads a drive's document by these
windows (an `offset` parameter, never a fixed cut). A knowledge space's search returns whole
passages with their `document_id`, and `read_user_document_tool` reads a space's document whole,
by the same windows. Its text is the document's own passages, joined on their overlap
(`rag_spaces/document_text.py`): every indexed document already holds its whole text, those whose
original is gone included ([ADR-395](ADR-395-Storage-Roots-Declared-And-Mounted.md)); no second
copy to keep in step.

### 2. One door above the format readers

`rag_spaces/extraction.py` holds the format readers (moved out of the indexing pipeline, unchanged:
`extract_text`, the one table of MIME types, the inflation ceiling). `rag_spaces/document_reading.py`
is the door every reader of a document takes (`read_document_file`, `read_document_bytes`): the
format's reader first, then, for the words it cannot see, OCR. It returns a `DocumentReading`: the
text in reading order, or a typed refusal (`no_text`, `ocr_disabled`, `too_many_pages`, `quota`,
`ocr_failed`, `ocr_refused`), and the pages OCR read, failed, refused, left past the bound, or left
because it is off.

- A PDF is judged PAGE BY PAGE (`document_ocr/pages.pdf_pages`, one opening): a page with almost no
  text layer and a picture is a scan; only scans are sent, the other pages keep their text, in page
  order. A PDF with one scanned page used to be indexed with that page lost in silence.
- An image is read whole (every page of a multi-page TIFF; an animation's frames are not pages).
- A zipped document (Word, PowerPoint, OpenDocument, EPUB) whose reader found NO word has its
  embedded pictures read in the order its container stores them, icons and the container's own
  preview of its first page left out.

Pages are counted before any is rendered, a page is rasterised under a pixel bound before its
bitmap exists, and every rendering runs in a worker thread.

### 3. The OCR engine is a domain of its own, on a slot of its own

`domains/document_ocr/` (pages, transcription) depends on `core`, `infrastructure` and
`usage_limits` only; the door lives in `rag_spaces`, so no domain cycle closes. One call per page
on the `document_ocr` slot (vision required; prompt `prompts/v1/document_ocr_prompt.txt`: the page
as written, in its own language, its structure in Markdown, `[illegible]` rather than a guess, one
bracketed sentence for a page with no text). Each answer is bounded by the slot's output budget,
and a page that goes unread is named for WHY: its call FAILED (the provider raised: a later attempt
may read it) or its answer was REFUSED (cut at the budget, or empty: it would be again,
[ADR-275](ADR-275-Truncated-Structured-Output-Is-A-Refusal.md)). Migration
`81f9af4b94d7` starts the slot on the vision slot's row (the model an instance already pays to see
pictures), its output cap held to a floor a dense page needs; the reference seed carries the row.

### 4. Two page policies, the cut always said

A knowledge space never holds part of a file in silence: a document with more pages of pictures
than `DOCUMENT_OCR_MAX_PAGES` (default 100) is refused whole (`ocr_too_many_pages`). A reading
someone waits for — the assistant reading a file, a document joined to a message — reads the first
`DOCUMENT_OCR_TURN_MAX_PAGES` (default 8) and names the rest in one line at the end of the text
(« Pages 9-23: not read in this reading… », spans). A page that could not be transcribed stands in
the text as a line of its own (`prompts/v1/document_reading_lines.txt`), so the search, the whole
read and the model all see the gap; a document none of whose words were read tells the model why
instead of reaching it as nothing.

### 5. Every euro reaches the person's ledgers, every act the register

- In a turn, the door takes the turn's `RunnableConfig`: the turn's tracker sees every page
  (`LLM_SPEND_ROADS`: TURN, as the vision reading of a mail's attachment).
- Out of a turn, `rag_spaces/ocr_accounting.billed_reading` opens a capture around the reading and
  bills it through the out-of-turn funnel: `token_usage_logs` and the account's statistics, under
  the `document_ocr` slot, and one row in the decision register, routed `space_ocr` (a space's
  indexing; `source` `user` for an upload, `scheduled` for what a source the space follows brought
  in) or `attachment_ocr` (a document joined to a message). A reading that fails or is cancelled
  after a paid call is billed all the same and filed `failed`. A reading that read no picture spends
  nothing and files nothing. OCR opens no source of the person's: the document is already in hand
  (`NOT_A_READER` in `effects/user_data_readers.py`, whose guard now reads the route an
  `OutOfTurnOcr` request names).
- Both ceilings stand before every page ([ADR-272](ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md)):
  a ceiling in the way is `quota`, never « no text »; the indexing then DEFERS the document, the
  same pause an embedding's ceiling causes.
- A space's document row says what reading its pictures read and cost (`ocr_pages`,
  `ocr_unread_pages`, `ocr_tokens`, `ocr_cost_eur`), shown beside the embedding's cost.

### 6. A scan is never paid for twice

A reindex (a change of the space's embedding model) re-encodes the passages a document already
holds when OCR read it, never its pictures again. A replacement of the file (a source's newer
version) is read anew.

### 7. Every reader takes the door

- **Knowledge spaces**: the indexing reads through `ocr_indexing.read_for_indexing`; a space
  accepts pictures of pages (JPEG, PNG, WEBP, GIF, HEIC, TIFF, BMP) beside the formats it extracts.
- **A document joined to a message**: its upload keeps its text extraction; a document that may hold
  pages of pictures is read once more by the door right after it is stored
  (`attachments/picture_text.py`), its stored text becoming the whole reading, capped.
- **A mail's attachment**: a document through the door, its scans transcribed by OCR in the turn; a
  picture is still SEEN by the `vision_analysis` slot, which answers the reader's question, and so
  is a scan while reading pictures is switched off, as before
  ([ADR-296](ADR-296-Mail-Attachments-Read-By-Text-Or-Vision.md)).
- **The drive**: `read_document_tool` asks the drive's own reader for what it opens (a Google Doc, a
  Word file on OneDrive, a text: `connectors/clients/workspace_content.opened_by_its_drive`) and the
  door for the rest — a PDF, a picture, a Word file on Google Drive — downloaded under the office
  bound (`agents/tools/drive_file_reading.py`). A listing's preview of a file states its cut and
  points a PDF to `read_document_tool`, where it stopped at 10 000 characters in silence.

### 8. Switches remove the capability, never the record

`DOCUMENT_OCR_ENABLED` off (the demonstrator: uploads and spaces are off there, and a page is a paid
call) reads every document as before: its text layer, its pictures said unread
(`ocr_disabled`). The rows keep their figures. `scanned_pdf_no_text_layer` is no longer written: the
rows that carry it were refused before OCR existed, and their sentence now tells the person to add
the file again.

## Consequences

- The minutes of the incident are read whole: the Word file by windows, the scanned PDF by OCR once
  added again.
- Adding a scan to a space costs one model call per page, shown on its row and in the account's
  usage, filed in the register; a document past the page bound says so instead of indexing a part.
- A turn that reads a long scan reads its first pages and says which it left: the person can add it
  to a space to have it read whole.
- `processing.py` lost its format readers (they moved, unchanged) and its scan classifier (the door
  judges page by page): the patch targets of tests followed them.
- Pictures from a Drive folder a space follows are NOT indexed: a followed folder of photographs
  would start paid readings the person never asked for. Opening them is an owner decision.

## Alternatives rejected

- **A stored copy of each document's text**: the passages already are that text, for every
  document indexed so far; a second copy would be a second truth to keep in step.
- **One model call per document**: one page per call bounds each answer by the slot's own output
  budget, names the page that failed, and keeps what was read.
- **A local OCR engine**: a system dependency in every image, a model per language to ship, and no
  rendering of a page's structure (tables, headings), where the vision models an instance already
  pays for read a page as a person does — and are accounted like every slot.
- **Retrying a whole document when one page failed**: every page read would be paid again; the page
  is named in the text and counted on the row instead, and only a document of which NOTHING was read
  is retried by the durable job.

## References

- Plan of record: `docs/superpowers/plans/2026-11-26-position-map-contact-groups-document-reading-ocr.md`
- Technical descriptions: [ATTACHMENTS_INTEGRATION.md](../technical/ATTACHMENTS_INTEGRATION.md),
  [LLM_CONFIG_ADMIN.md](../technical/LLM_CONFIG_ADMIN.md)
- Builds on [ADR-185](ADR-185-Exact-CRM-Counts-And-Readable-Relayed-Messages.md) (a cut is stated),
  [ADR-263](ADR-263-Execution-Authority-Chain-And-Effect-Register.md) (the registers),
  [ADR-272](ADR-272-Every-Platform-Paid-Token-Answers-To-Both-Ceilings.md),
  [ADR-275](ADR-275-Truncated-Structured-Output-Is-A-Refusal.md),
  [ADR-284](ADR-284-Prompt-States-What-The-Code-Enforces.md),
  [ADR-296](ADR-296-Mail-Attachments-Read-By-Text-Or-Vision.md),
  [ADR-395](ADR-395-Storage-Roots-Declared-And-Mounted.md)
