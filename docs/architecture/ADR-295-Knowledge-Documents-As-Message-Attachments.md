# ADR-295 — A knowledge-space document attaches to a message as a copy, paused space or not

**Date**: 2026-09-17
**Status**: Accepted
**Amends**: ADR-279 (generated assets and the reset's origin filter), ADR-280 (one switch per capability), ADR-286 (a cut is stated), ADR-185 (a count is exact or does not exist)

## Context

The chat's retrieval reads the ACTIVE knowledge spaces alone
(`rag_spaces/retrieval.py`, `get_active_for_user`), and so does the
`search_user_documents` tool. A document indexed in a space the person paused
was therefore unreachable from a question — the only way to ask about it was
to re-activate the whole space, or to re-upload the file. The owner asked for
the composer's « + » to offer, beside the file picker, the documents of the
knowledge spaces, *even the inactive ones*.

Three facts decided the shape:

- the upload pipeline accepts images and PDF only (`ATTACHMENTS_ALLOWED_*`
  defaults) and extracts text from PDF alone, while a knowledge space holds
  fifteen formats and keeps the stored file on disk
  (`document_access.document_file_path`) — so a knowledge document cannot go
  through the upload door as it is;
- what reaches the model is `current_turn_attachments` → `build_vision_message`
  at the response node, in BOTH execution modes, and the metadata is popped at
  the end of the run — the attachment mechanism already carries a document's
  text for one turn without bloating the checkpoint;
- the chunks of a document overlap (`RAG_SPACES_CHUNK_OVERLAP_DEFAULT`), so a
  text rebuilt from `rag_chunks` would repeat itself.

## Decision

**A knowledge document attaches as a COPY, through the attachment mechanism,
and the space is never touched.** `POST /attachments/from-knowledge-document`
(`attachments/knowledge_copy.py`) copies the stored file under a fresh UUID
name in the attachments store, extracts its text through the knowledge
spaces' own pipeline (`rag_spaces.processing.extract_text` — the fifteen
formats, not the upload's allowlist) under `attachments_max_pdf_text_chars`,
and creates a row with `origin = upload`: a conversation reset removes it like
anything the person put in (ADR-279's filter), the TTL sweep expires it, and
the knowledge document keeps its space, its index and its file.

- **Only a `ready` document is offered** — its extraction is proven; anything
  else answers `409 {code: document_not_ready}`, translated by the frontend.
  A document of another account, or of a system space (which belongs to
  nobody), does not exist for the caller (`owned_document`).
- **Both switches must be on**: the route carries the ATTACHMENTS guard (it
  puts a file in) and the RAG_SPACES guard (it reads a space) — the
  route-wiring guard now names the two doors that put a file in.
- **The listing is one statement, page and exact total**
  (`GET /rag-spaces/documents`, mounted BEFORE `/{space_id}` so the literal is
  never read as an id): the `ready` documents of every space the person owns,
  active or not, the space named beside each, a name needle whose LIKE
  wildcards are escaped, the page bound published (`max_limit`).
- **The « + » becomes a menu as soon as it has a second entry**, and only
  then: a browser keeps its one-click file picker when the spaces are off
  (ADR-259's decision), the Android shell keeps its camera entry, and the
  knowledge entry joins last. The picker lists the documents with their space,
  badges a paused space rather than hiding it, searches by name, and bounds
  the selection by the room left in the message
  (`useFileUpload.addServerAttachment` honours the per-message cap and refuses
  a duplicate).
- **A cut is stated to the model**: the document block the response node
  injects (`llm_content._append_document_content`) says « the first N
  characters of the document » when the extracted text sits at the cap — for
  every document attachment, uploads included, which used to be cut in
  silence.

Two defects found on the way and corrected: the attachment hint labels lived
inline in Python and were keyed `zh` where the backend canonical is `zh-CN`,
so every Chinese reader got the English hint — they now come from
`APIMessages.attachment_hint_labels` through `normalize_language`.

## Consequences

- One new edge `attachments → rag_spaces` (no cycle: `rag_spaces` imports
  nothing from `attachments`), confined to `knowledge_copy.py`.
- The turn pays the document's text once, in the response prompt, bounded by
  the existing cap; no model call at attach time.
- The ReAct loop itself still sees only the hint (as for uploads): the
  document text reaches the synthesis, not the tool loop. Measured on dev
  2026-09-17: a `.docx` of a PAUSED space, attached through the endpoint, its
  figure quoted exactly in the answer in pipeline AND in react mode; a reset
  removed the copy (`404`) and left the space document in place.

## Rejected

- **A reference in the message** (a `document_refs` field): every surface the
  attachment path already serves — the hint, the archive metadata, the bubble
  chip, the reset semantics — would have been written a second time.
- **A targeted retrieval over the chosen documents**: bounded to
  `rag_spaces_max_context_tokens` and driven by similarity, it answers « what
  is relevant » where the person asked « read this ».
- **A new `AttachmentOrigin`**: the copy IS what the person put in; a new
  origin would have escaped the reset's `upload` filter for no reason.

## Amendment 2026-10-24 — a kept answer and a generated file come back the same way

**Owner request.** Bring back into the current discussion what LIA already gave:
a bookmark, a generated image or document.

**Decision.** Two more doors, the same shape: `POST /attachments/from-bookmark`
attaches a kept answer as the Markdown its knowledge document reads
(`render_bookmark`, ADR-291), whatever its projection state; `POST
/attachments/from-generated` copies a live generated file of the caller (kept, or
before its deadline — ADR-319), an image as an image within the upload's bounds, a
document with its text. Every copy is an `upload`; the three doors share ONE copy
store (`attachments/copy_store.py`: the fresh name, the disk work off the loop, the
commit that withdraws an orphan file). The composer's « + » offers them through ONE
picker (`AttachSourcePickerDialog`), the knowledge picker now one of its sources; and
« Use in the discussion » on the bookmarks and gallery pages is a plain link to the
chat's `?attach=<kind>:<id>`, consumed once (dropped from the address on arrival,
like `?draft=`): a replay can only attach another copy, never send. The « + » stays a
single click where no other source is on. Not measured yet: whether the ReAct loop,
which sees an attachment's hint and not its text (above), misses a kept answer's
text on a follow-up needing tools.


## Amendment 2026-11-12 — the composer takes by upload what it takes by copy

A copy from a knowledge space brought any of the fifteen formats into a message; the
upload beside it still refused everything but an image and a PDF, so a Word document on
the person's desktop had to be put in a space first. The upload now takes the same
formats.

- **One list for the two doors.** `EXTRACTABLE_DOCUMENT_TYPES_DEFAULT` is the default of
  both `ATTACHMENTS_ALLOWED_DOC_TYPES` and `RAG_SPACES_ALLOWED_TYPES`; each stays its
  operator's to narrow. `attachments/document_formats.DOCUMENT_FORMATS` names each format
  once, and an import-time assert refuses one no reader of the spaces can extract
  (`rag_spaces.processing.EXTRACTABLE_CONTENT_TYPES`).
- **The type is what the file IS.** The request's declared type is never read. A signed
  format is recognised by its bytes; the Office and OpenDocument archives open on the
  same four bytes, so an archive is told apart by what it contains (the part an Office
  file is built around, the `mimetype` member an OpenDocument or EPUB file declares
  itself with) — read from the member NAMES and one member of a few dozen bytes, nothing
  inflated. An unsigned format (text, Markdown, CSV, HTML, JSON, XML) is named by its
  extension once its content is proven to be text: a NUL byte refuses it, a legacy
  encoding does not. The decision needs the whole content — an archive names itself at
  its end — so it runs after the bounded read, off the event loop.
- **Published to the composer** (ADR-184): `/config` carries `attachments.image_types`
  and `attachments.document_extensions`, and the picker and the drop zone filter on the
  NAME — a browser reports no type for a `.md` and a spreadsheet's for a `.csv`.
- **A text that cannot be extracted costs the text, never the upload**, as a scanned PDF
  always did; the failure is logged by its type.
- **A zipped document is not read past what it declares it inflates to.** A file sent
  small can inflate large, and its readers inflate whole parts in memory, inside the
  upload request. The sum an archive declares in its directory is a real bound (a zip
  reader never inflates a member past its declared size) and is read without inflating
  anything: past `ATTACHMENTS_MAX_INFLATED_MB` the reader is never started — the file is
  kept, its text is not read, the fact is logged. This bound is the composer's upload's: a
  knowledge space keeps its own limits, on a file's size and on the chunks it indexes.
- **A text file is read in the letters it was written in** (same day). A text file names
  no encoding, and every reader of a text format opened it as UTF-8 with replacement: a
  spreadsheet export from a French Windows desktop reached the model, and a space's
  index, with U+FFFD for every accent, and a « CSV UTF-8 » kept its byte-order mark as
  the first letter of its first cell. The readers now ask ONE door,
  `core/text_decoding.decode_text`: a UTF-16 mark is believed, bytes that are UTF-8 are
  UTF-8, and bytes that are not are told apart by what they mostly are — a UTF-8 text
  with a damaged byte loses that byte alone, a text of single-byte accents is read in
  Windows' letters (cp1252). No other legacy encoding is guessed. The Tools' preview
  (`workbench/previews.py`), which held the rule first, reads the same door. Line ends
  are `\n` as text mode always gave them.

**Operator note.** The environment templates used to state
`ATTACHMENTS_ALLOWED_DOC_TYPES=application/pdf`. An instance whose `.env` kept that line
keeps PDFs alone — the environment overrides the constant: remove the line, or update it.

**Left as it was.** A served upload keeps `Content-Disposition: attachment` unless it is
an image or a PDF: an uploaded HTML file is downloaded, never rendered on the API's
origin. A text Windows writes as UTF-16 holds a NUL byte in every ASCII letter, the byte
that refuses a binary: its byte-order mark says what it is, and the composer accepts it
when what follows the mark decodes whole and holds no NUL character
(`document_formats._is_utf16_text`); its readers read it through the same door.

Guards: `tests/unit/domains/attachments/test_document_formats.py` (real files written by
the libraries their readers use), `tests/unit/core/test_text_decoding.py`,
`tests/unit/domains/rag_spaces/test_text_readers_encoding.py` (each text reader on a
Windows file, and an AST guard refusing a reader that decodes by itself),
`test_document_upload.py`,
`tests/unit/api/test_client_config_flags.py`, and on the web
`src/lib/__tests__/attachment-formats.test.ts` and `ChatInput.test.tsx`.

## Amendment — every reader is bounded, each by its own ceiling (2026-11-14)

The inflation bound of the chat's attachments lived beside one caller; a knowledge space, a mail's
attachment read by the assistant and a copy into the chat reached the same reader without it. The
measure now lives in the reader's own door (`rag_spaces/processing.extract_text`, which raises
`InflatesTooFar` before a zipped document's reader starts; the archive's declared size is read by
`rag_spaces/inflation.py`, without inflating anything), and every caller declares its ceiling
(the keyword `max_inflated_mb` has no default): the composer, a mail's attachment and a copy read
`ATTACHMENTS_MAX_INFLATED_MB`; a space reads `RAG_SPACES_MAX_INFLATED_MB` (200, ten times its
default upload) and says its refusal by the code `inflates_too_far`. A copy past its ceiling is kept
without its text, as an upload is.

## Amendment 2026-11-19 — the picker opens on the spaces

**Owner request.** « + » → « Document from a knowledge space » first presents the knowledge
spaces, then, once one is chosen, its files to select and add. A flat list of every document of
every space buried a space's files under the others' — a followed Drive folder or Gmail label
alone fills it.

- **Two steps, one dialog.** The picker opens on the person's spaces (`GET /rag-spaces`), each
  with the number of its INDEXED documents (`ready_document_count`), a paused one named and
  badged, never hidden. That number is exactly the rows the next step lists, a lost original
  among them (listed with its reason, never ticked): « ready » would have promised an
  attachability the count cannot vouch for (ADR-185). Choosing one lists ITS documents, searched within it, the focus
  on « All spaces », which goes back and returns the focus to the space just left. A name typed
  before choosing searches every space at once, the space named beside each document. The
  selection is kept from one space to the next, still bounded by the room left in the message.
- **The narrowing is the server's.** `GET /rag-spaces/documents` takes `space_id`: the same one
  statement, page and exact total (ADR-185), filtered on the space AND the caller, so a space of
  another account, or a system space, lists nothing and reveals nothing. The browser never filters
  a page it was given: a page narrowed client-side would state a total that is not the space's.
- **One picker, a stage.** `AttachSourcePickerDialog` takes a `stage` (what stands in place of the
  list before it applies: here, the spaces) and a `searchKey` (the identity of a search, so a page
  read for one space is never shown under another). The bookmarks' and the generated files'
  pickers set neither and are unchanged.
- **A document whose original is lost stays listed, with its reason, without a checkbox**
  ([ADR-395](ADR-395-Storage-Roots-Declared-And-Mounted.md) §6).

Guards: `tests/unit/domains/rag_spaces/test_documents_router.py`,
`tests/integration/domains/rag_spaces/test_documents_listing.py` (one's own space alone, another
account's and a system space listing nothing), on the web `KnowledgeDocumentPickerDialog.test.tsx`
(the two steps, the focus at each, the search across spaces, the selection kept),
`useAttachableSpaces.test.ts`, `useAttachableDocuments.test.ts`, and the hermetic journey
`e2e/smoke/chat-knowledge-attachment.spec.ts` (1280 and 390 px: the spaces first, the paused one
badged, the documents read for the chosen space alone).

## Amendment 2026-12-03 — a file of the person's drive, and one dialog for every caller

- **The « + » offers the drive's files (owner request).** Where the Tools are on and the
  attachments too (`composerFeatureFlags.driveFilesEnabled`: each file becomes an upload, so both
  switches close it), « File from your storage (Files) » follows the knowledge spaces' entry. The
  picker reads the Tools' own listing (`/workbench/files`): the top of the drive, a folder opening
  IN the list with a way back that names where the person stands, a search over the whole drive,
  the next page read when asked (a drive states no total, so no hint quotes one). A picture, a
  document whose extension the instance publishes, or a Google document whose FIRST export format
  is one, can be ticked; any other file is listed with its reason (`chatRefusalOf`). With no drive
  connected the picker says so and links the connectors. Each pick is copied through
  `POST /workbench/files/to-chat` ([ADR-369](ADR-369-Workbench-The-Persons-Own-Door-To-Their-Services.md)
  amendment 2026-12-03): read whole by the Tools' download, then filed as the person's upload.
- **One dialog, its act its caller's.** `components/pickers/SourcePickerDialog.tsx` searches a
  source, states a cut page, bounds the selection by its act and hands the picks over; a row
  either is picked or OPENS a step (`openOf`), and a source may read its next page on demand
  (`more`). It calls no route: `AttachSourcePickerDialog` (the chat) attaches each pick as a copy,
  Rédaction opens ONE pick as a draft ([ADR-398](ADR-398-Writing-Proposals-Need-Revision-Authority.md)
  amendment 2026-12-03). The two sources are shared — `components/pickers/knowledge-source.tsx`,
  `components/pickers/drive-source.tsx`.
- **The spaces' door is read where the copy route is spelt, and handed down** (ADR-280). The
  route that copies a space's document (`/attachments/from-knowledge-document`) is closed by the
  spaces' switch, so the module that calls it reads the door and passes the verdict to the source
  (`SpacesDoor`); the source reads nothing before it is known, says an unreadable configuration,
  and stops every read once the switch is off. `capability-callers.guard.test.ts` holds it: a
  module reaching a closed route with no door on its import chain fails the build — it caught
  both the first draft of this split (the spaces' door had moved below the route) and a writing
  picker that reached an attachments route through the chat's dialog.

Guards: `DriveFilePickerDialog.test.tsx` (the folder, the way back and its focus, the copy, a
refusal by its reason, the next page, the search, no drive, each switch off), `chat-composer-capabilities.test.ts`,
`ComposerAttachmentsControl.test.tsx` (the entry's place and focus return),
`KnowledgeDocumentPickerDialog.test.tsx` and `OwnedSourcePickers.test.tsx` (unchanged
behaviour), `tests/unit/domains/workbench/test_files_to_chat.py`.
