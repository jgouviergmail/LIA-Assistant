# ADR-398 · Writing proposals need revision authority

**Date** 2026-11-22

**Status** Accepted for the local implementation

The writing workspace is a private document domain. PostgreSQL owns each document's encrypted head, original and immutable revisions. A saved revision number is the authority for human edits, model proposals and exports. Model work reads a pinned source and only publishes a proposal. Accepting it checks the owner, head and original range in the same transaction as the edit. Restoring a version appends its content at a higher revision number.

TXT and Markdown keep linear source text. DOCX keeps an immutable OOXML package and stable paragraph identities. Model proposals expose only the qualified projection subset. The exporter changes admitted runs and preserves unrelated package parts. It can emit native Word insertion and deletion markup for a single review acceptance. Manual editing now also has the native paginated path described below.

Generation and transfer commands claim a receipt before leaving PostgreSQL. A retry reads that receipt. The model does not receive external-action tools, and the browser does not receive publication authority. A provider result closes the corresponding record. The original, a clean download, and an explicitly chosen export remain independent of the chat lifecycle.

[Writing workspace](../technical/WRITING_WORKSPACE.md), [technical plan](../superpowers/plans/2026-11-22-document-coauthoring-system-analysis.md).

## Native structure and inserted objects

The original presentation is a transient typed tree referencing paragraph IDs within a native source generation. Legacy editing and historical previews share that application-owned DOM renderer for table grids, merged cells, inherited cell styles, raster pictures and tab leaders. On that path, XML, arbitrary CSS and external image relationships never become browser markup or network requests. A text-projection version distinguishes retained imports whose tab definitions were counted as words; their stored revisions remain unchanged and their presentation hides those legacy controls.

An explicit image or table insertion on the legacy path materializes the acknowledged text and formatting outside a database transaction. The cursor follows the same paragraph partition used by the exporter. The owner fence then checks the head and commits one encrypted native package with its revision and receipt. Later edits reference that immutable package revision; they do not repeat its bytes. Restoration, duplication, downloads and outgoing copies resolve the chosen version's package. The original upload remains separate. A new source generation resets local editor undo; insertions remain reversible through the durable history. No model, spend or long-term memory is involved in these manual operations.

## Historical comparison and editing checkpoints

An editorial revision is an immutable transition from its immediate predecessor, never a comparison against the live head. Restoration appends a new transition and cannot retarget earlier comparisons. Content equality is checked under the writer fence before append, including accepted proposals and restores. Archive receipts retain their revision fence but do not enter the editorial history. The browser groups typing into idle/maximum-wait checkpoints; explicit saving retains the same idempotent command contract.

Word character formatting is represented by disjoint UTF-16 spans validated against the exact paragraph, including surrogate boundaries. Paragraph settings remain separate. Export splits native runs at those boundaries, preserving unrelated run properties and package parts; plain-text editing rebases those spans on both sides of the API. Deleted and moved-from controls do not advance the visible-text offsets. The browser compares normalized formatting values so omitted properties and explicit nulls cannot cause repeated saves. All imported XML parts pass the same bounded parser. Direct run and paragraph properties are inserted in schema order; reopening with the editing library alone is not an interoperability proof, so qualification also uses the independent Open XML validator.

## Native paginated editing amendment — 2026-11-23

The earlier presentation tree remains the historical/legacy preview and model-projection renderer. It cannot supply Word pagination or preserve floating-image placement as an editing surface. Manual native editing therefore uses the pinned SuperDoc interface and its proprietary DOCX engine through public APIs. Missing or ambiguous paragraph identities are repaired only in the editor copy. Native selections map to acknowledged logical blocks by identity and exact UTF-16 text; a mismatch is never repaired by searching for similar words.

The native save door validates packages on a CPU worker outside SQL scopes, then commits under the same ownership, head, receipt and storage fences as existing edits. Each snapshot carries its own changed-part delta against an immutable baseline, with a new baseline only when binary parts change. Restoration cannot change the meaning of a previous delta. Duplicate copies retain their own baseline and original. Native image/table growth observes the existing settings, including unlimited operational ceilings, without invalidating previously imported assets.

An own-save acknowledgement updates bindings without replacing the editor or its Undo stack. External adoption replaces it explicitly. Hidden retained editors wait for visible layout before starting their worker. Zoom is view state; a plain wheel scrolls, Ctrl+wheel and two-finger pinch zoom the paper. Desktop tools sit directly below the measured header. Phone panels sit at the top and dismiss explicitly, retaining drafts and selections.

The runtime is self-hosted and integrity checked; telemetry is off and the engine remains unmodified. The production build uses Webpack to leave it as an external same-origin module. Local integration acceptance is not a redistribution grant: the [engine licence](https://docs.superdoc.dev/resources/docx-engine-license/) restricts third-party distribution. Public image publication requires separate vendor-rights qualification. Physical iOS and exact Microsoft Word pagination are not established by Linux browser tests. See the [implementation and qualification plan](../superpowers/plans/2026-11-23-writing-native-editor.md).

## Proposals reviewed as tracked changes amendment — 2026-11-26

A proposal was one text per existing paragraph: LIA could neither remove nor add a paragraph, and the review showed one paragraph at a time behind a block list, so a summary of bullets showed its first bullet only. The owner ruled that every proposal, whatever the request and the format, is reviewed in the document reader as tracked changes, with three read-only views (before, revisions, after), « Accepter », « Modifier » and « Écarter ».

A Word proposal is a list of range edits over the passage's paragraphs, each new paragraph taking the form of a named one. The server builds one revision package from it: deletions and insertions as Word revision markup, author `LIA`, dated at the proposal, ids above those of every other part. The clean final is the acceptance of exactly those ids, checked when the proposal is published, so « Final » is what « Accepter » writes. A paragraph that is protected, or carries another author's pending revision, is held by one predicate read by the passage the model sees and by the builder; a model answer that would cross one is a typed refusal, never a crash. TXT and Markdown keep the whole replaced passage.

The reader opens the proposal in an instance of its own, the person's document staying mounted with its Undo and autosave. « Modifier » turns it into the engine's suggesting mode under the person's name, or an editable comparison for text. Accepting a modified Word proposal accepts, by their document addresses, LIA's revisions of this proposal and the person's own, never a revision the document already held, and uploads the resulting package with its tracked rendition. The engine may list a change the person typed as an imported revision (measured), so the person's own are told by their author and date. The server refuses a package that changes nothing or holds any revision its head did not hold (the engine may skip a decision in silence), and keeps the tracked rendition only when it reads as the accepted document; the rendition is left out when both packages would not fit the request limit the review material publishes. A modified text proposal is sent as the whole text, and refused when it gives the document back unchanged. Changes are walked and withdrawn one at a time in both formats.

The block review, the per-block inclusion and the editor's marks after an acceptance are gone; the history's comparison is unchanged. TXT and Markdown use CodeMirror 6, loaded only with a text proposal, because the Word engine cannot open them and an operator may switch Word authoring off. See the [plan and its ledger](../superpowers/plans/2026-11-26-writing-tracked-proposals.md).

## One text per version, no preview, and the place a person comes back to amendment — 2026-11-26 (b)

Four owner requests of 2026-11-26, each with what it gives up.

**The Preview tab is withdrawn.** For a Word document it showed the paper the editor already shows, in viewing mode. For Markdown it was the only rendered view: that view is no longer offered, Markdown is read as its source, and its sanitising renderer left with the tab. The workspace has two tabs, the document and its history.

**The history reads one text.** The « before » pane repeated what the marks of the « after » pane already say. A version now opens as one text, additions in green and removals struck through, on its first change, with a position counter and previous and next buttons that wrap around; the first version shows its bare text. The text scrolls inside its own box, so the page never moves under the list of versions. The sentence above, « the history's comparison is unchanged », stops being true here: an editorial revision is still an immutable transition from its immediate predecessor, only its display changed. A comparison shows words and no page, so its read asks for `representation=text`: the server opens no base package and lays out no page for it, and the page keeps the versions it has read, which never change. Walking the changes only means something if they are told apart: two versions too long to align word by word (the alignment table is capped) were told as one passage struck and written again, from the first correction to the last. They are now cut at the words both hold exactly once, in the order both give them, and compared between the cuts.

**A proposal opens where the person stands, and an acceptance hands the document back on its first change.** « The reader reacts as if the page were at its top » had two causes, both measured in the browser. First, the document was taken off the page before the reader had a height: the page fell from 6 486 px to 1 000 px and `scrollY` from 1 680 to 0. The reader is now laid out under the document, in the same grid cell, and takes its place only once laid out; the editor's block holds its height while its package is replaced. Second, an open list re-anchored every sticky bar ([ADR-171](ADR-171-Sticky-Positioning-Repair.md), amendment of the same day). After an acceptance, the first difference between the two saved versions (`lib/writing/first-change.ts`, the words alone) is brought to the middle of the free band and the caret is placed there. The focus is never taken on a touch screen, where it would raise the keyboard over the place being shown, nor from a field the person is typing in elsewhere.

**The Word tools are one bar.** Inserting an image, inserting a table and the page's orientation are icon buttons of the formatting bar, the current orientation pressed. Every button of that bar stands on its first row and every selector on its second (owner request of the same evening); the fold of the bar is the workspace's, so an editor replaced under it finds it as it stood. The phone's « Insert » panel remains for Markdown alone.

## A Word version on its own page in the history amendment — 2026-11-26 (c)

The owner asked, the same evening, that the history show the document formatted as the main screen does. A text told in words loses what a Word version is: its headings, its tables, its pictures. A Word version therefore opens on a page of its own, in the engine that shows the document, and the words-only reading of amendment (b) remains for text and Markdown, whose main screen is their source.

The marks are the engine's, measured before anything was built on them (pinned SuperDoc and DOCX engine, production bundle, the two saved versions of the proposal fixture): `doc.diff.capture()` 153 ms, `compare` 191 ms, `apply` in tracked mode 486 ms, five changes recognised, no blocker. The saved version is captured, the version before it is told apart from it, and the differences are written as revisions on the page of the version before, shown as markup. They are signed with the version's name, so a revision the document already held is never counted as a change of this version. Nothing is exported from that page: it is read and let go.

The page shown is always one the engine vouches for. When the two pages are the same, or when the differences cannot be written as revisions (the engine says so before applying), the saved version's own package is shown as it is and the changes are told in words beside it; when the engine cannot open at all, the words stand alone, with a retry.

What it costs, which amendment (b) had saved: a Word version read in the history is read with its package (`representation=native`), the one before it too, and two engines open for the time of the comparison, one of them let go as soon as the page is chosen. The page keeps fewer Word versions on hand than texts.

## Copies of what the person holds, and a link in a Word document amendment — 2026-12-03

The owner asked for two imports beside the device — a document of a knowledge space and a file
of the drive, as the chat's « + » offers them — and for « Open in Writing » on the eligible
documents of a space and of the Tools' Files.

- **Two doors, one import.** `POST /writing/from-knowledge-document` reads the space's STORED
  original (never its extracted text), the space and the document being the person's (`404`
  otherwise, `document_file_missing` when the original is gone, ADR-395), under the spaces'
  switch; `POST /writing/from-drive` reads through the Tools' download, under the Tools' switch,
  no session held while the drive answers (ADR-304). Both then go through the import's own door
  (`_import_file`): its byte ceiling, its formats (text, Markdown, Word where offered), its
  command identity — a retry after a lost answer replays the same command and opens the same
  draft.
- **One reading of what Writing opens.** `writingOpens(name, config)` (`lib/writing/availability.ts`)
  is read by every door that offers a copy: the library's file input (`writingExtensions`), the
  pickers (a name Writing does not open is listed with its reason, never ticked — a PDF, a Google
  document, Word where it is not offered), a space's row and the Files' detail. A PDF is not
  converted: Writing opens the formats it edits.
- **The library's « Import »** stays one press to the device's picker where it is the only
  source; it becomes a menu (« From this device », « From a knowledge space », « From your storage
  (Files) ») as soon as another source is offered. The pickers are the chat's
  (`components/pickers`, [ADR-295](ADR-295-Knowledge-Documents-As-Message-Attachments.md)
  amendment 2026-12-03) with an act of their own: ONE pick, handed to the library, which imports
  it, says a refusal through `lib/writing/source-refusal.ts`, offers to retry only where trying
  can succeed, and opens the draft.
- **« Open in Writing »** is a row action of a space's document, left of its download (never on
  a lost original), and the first of an open file's downloads in the Tools. One hook serves every
  such door (`hooks/useOpenInWriting.ts`): one command per file while its answer is unknown, a
  second press refused while one is under way, only the file being opened said busy.
- **A link in a Word document.** « Link » in the Word formatting bar wraps the selected words in
  a link, or writes linked words at the caret (the address itself when no words are given); on a
  link already there it shows pressed and changes the address or takes the link off, its words
  kept. The engine makes the link (SuperDoc's `link` command, its active address read from the
  toolbar's state); the address is read as the mail composer reads it (`lib/link-address.ts`,
  moved there from the composer: a scheme added where none was typed, `javascript:`, `data:` and
  their kind refused). Markdown keeps its own insertion of a link (`[words](address)`).

Guards: `tests/integration/domains/writing/test_writing_imports.py` (both doors on PostgreSQL),
on the web `WritingLibrary.test.tsx`, `WritingImportPickers.test.tsx`, `useOpenInWriting.test.tsx`,
`availability.test.ts`, `WordLinkDialog.test.tsx`, `native-formatting.test.ts`,
`DocumentRow.test.tsx`, the space page and `FilesTool.test.tsx`.
