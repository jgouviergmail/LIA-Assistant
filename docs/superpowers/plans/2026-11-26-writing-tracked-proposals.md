# Writing proposals reviewed as tracked changes in the document reader

## Authorized scope (owner, 2026-11-26)

The owner reported that summarizing a selection of bullets and sub-bullets showed only the first
bullet in the proposal's Before/After boxes, and that the « bloc » notion has no use for them.
Diagnosis: a Word proposal was one text per existing paragraph (`WordTextChange`), LIA could neither
remove nor add paragraphs (the prompt forbade it), the review showed one paragraph at a time behind a
« Bloc à examiner » list, and the model emptied six bullets to « summarize ». The owner approved,
in this order: structure-capable proposals, then the review « in the document reader » with three
read-only views and a tracked-changes edit mode, for every kind of request, and for every format.

The owner's ruling, verbatim in substance:

- A LIA proposal is shown in the document reader as tracked changes, whatever the request.
- The proposal card keeps its note and « Sources de connaissances · Consultées ».
- « Initial » shows the document before (read-only), « Révision » with the changes in green and red
  (read-only), « Final » after (read-only).
- « Accepter », « Modifier » (renamed from « Retoucher la proposition »), « Écarter ».
- « Modifier » makes the document editable in tracked-changes mode: the person's insertions green, the
  deletions red. Everything else is unchanged.

Execution choices taken here (the « how », owner directive 2026-10-02), each with its reason:

- « Révision » opens by default on the first change; previous/next change navigation, because a change
  on page 17 of a long document is otherwise invisible.
- « Retirer cette modification » rejects the change under the cursor in « Modifier »: the classic way
  to discard one change, replacing the per-block include checkbox.
- The server builds the tracked « révision » package (Word revision markup, author LIA) and the clean
  final from the same construction, so « Final » is exactly what « Accepter » writes.
- TXT and Markdown use CodeMirror 6 (`@codemirror/merge` unified view), lazy-loaded: the native Word
  engine cannot open them and an operator may switch Word authoring off (engine licence).
- The editor's green/red marks left after acceptance are removed: « Révision » replaces them before
  the decision, and history keeps the comparison and the tracked download.
- The history's Before/After comparison is unchanged (« everything else is unchanged »).

## Design

### Model contract

TXT and Markdown keep `replacement` (the whole new passage). Word edits of every scope (selection,
active paragraph, insertion point, whole document) answer with range edits:

```
edits: [{first: <paragraph id>, last: <paragraph id>, paragraphs: [{text: str | null, like: <id>}]}]
```

A range of the passage's paragraphs is replaced by the listed paragraphs; each takes the form (style,
list level, alignment) of the paragraph named by `like`; `text: null` keeps the paragraph `like`
unchanged at that place. Paragraphs outside every range are kept. The model reads each paragraph's
form (heading level, list marker and level, table cell) beside its text.

Mechanical repairs before validation (ADR-184): edits sorted, `\r` normalized, invalid XML characters
removed, an unknown `like` replaced by the range's first editable paragraph, a protected paragraph
left out kept after the range, a protected paragraph given text kept and the text inserted after it,
a cell or a body never emptied (one empty paragraph kept), protected paragraphs kept in their order.
Refused (intent would be invented): a range outside the passage, overlapping ranges, a range crossing
a table cell or the body boundary.

### Révision construction (server)

The current revision's package is rendered; each range of sibling paragraphs (one container: the
body or one table cell) is rebuilt in Word revision markup. Paragraph marks are tokens: the range is
a sequence of words and marks before, of words and marks after (the kept text before and after a
selection included as equal words). Marks are aligned first (original paragraph id against `like`,
protected paragraphs and section breaks as mandatory anchors, the last original mark always paired
with the last result mark so nothing merges into a paragraph outside the range or past a container
end); words are then diffed between consecutive aligned marks. Output paragraphs are cut at marks:
a kept mark keeps its paragraph's properties (a different form is a tracked `w:pPrChange`), a
deleted mark is `w:pPr/w:rPr/w:del` (its paragraph merges into the next), an inserted mark clones the
`like` paragraph's properties without section break and is `w:pPr/w:rPr/w:ins`. Equal words keep
their runs' formatting, deleted words are `w:del`, inserted words `w:ins` with the neighbouring
run's formatting. Revision ids are unique in the part, author `LIA`, dated at the proposal. The
clean final is the acceptance of exactly those ids, the initial their rejection; both are tested to
equal the expected paragraphs and the original package.

### Storage and decisions

The proposal stores the normalized edits; its révision is rebuilt on demand from the immutable base
revision (deterministic). « Accepter » without modification commits the materialized clean package as
a `review` revision (package delta, fresh projection) with the tracked rendition delta for the
« Word avec suivi » download. « Accepter » after « Modifier » uploads the engine's clean export (after
accepting all changes) and its tracked export, admitted like a native save. TXT/Markdown accept the
proposal's replacement, or the person's whole edited text after « Modifier ».

## Lots

1. Server: contract, structure hints, repairs, révision builder, own accept/reject, proposal review
   material endpoint, decisions (unmodified, uploaded packages, whole text), tracked download, prompt.
2. Word in the reader: proposal viewer (native engine viewing and suggesting modes), panel controls,
   navigation, « Retirer cette modification », unsaved-modification guard, removal of the block UI and
   of the post-acceptance marks, phone layout.
3. TXT/Markdown in the reader: CodeMirror viewer and editor, same controls and decisions.
4. Six-language labels and FAQ, knowledge document, WRITING_WORKSPACE, ADR-398 amendment, maps,
   images on desktop and phone, final gates, one or two real model requests on the dev instance.

Each lot ends with a cold adversarial review before the next starts.

## Ledger

### Real-engine qualification, 2026-11-26 (SuperDoc 2.29.0 / docx engine 0.28.0)

A hand-built package in exactly the planned markup (run-level `w:ins`/`w:del`, two whole paragraphs
deleted, one inserted in the sub-bullet form, a merge through a deleted mark, an « Enter at the end »
recorded as Word does — the kept text ends with an inserted mark, the new text with the original
mark —, and the last body paragraph removed through the previous mark plus a `w:pPrChange`) passed
the independent Open XML SDK 3.3.0 validator with 0 errors, then was opened by the real engine in
the production bundle (Chromium, hermetic API mocks):

- `viewing` + `setViewingOptions({trackedChanges})`: `original` showed exactly the 11 original
  paragraphs, `final` exactly the 9 expected ones, `markup` the classic redline (struck deletions,
  marked insertions, struck bullet markers).
- `trackChanges.list({in: 'all'})`: 8 changes, all `author: 'LIA'`, `imported: true`,
  `origin: 'word'`, each with `wordRevisionIds`; replacement pairs grouped, consecutive paragraph
  deletions grouped, the `pPrChange` read as « paragraph formatting ».
- `setUser({name})` then `setDocumentMode('suggesting')`: typed text became a change with the
  person's name, `imported: false`, `origin: 'superdoc'`.
- `ui.selection.getSnapshot().activeChangeIds` names the change under the caret;
  `ui.trackChanges.rejectAsync(id)` removed an inserted paragraph; `navigateNext()` walks changes.
- `export({policies: {trackedChanges: 'final' | 'original'}})` FAILS (« Revision del does not support
  final/original export yet »). `trackChanges.decide({decision: 'accept', target: {kind: 'ids', ids}})`
  then the default export produced the clean package with exactly the expected paragraphs and no
  revision left. Acceptance after « Modifier » therefore decides by id (LIA's and the person's own
  changes, never a pre-existing revision) before exporting.
- Default colours: insertions blue, deletions red; to be set through `trackChanges.semanticColors`.

### Lot 1, server (2026-11-26)

Built: `word_revisions` (writer, resolution of exactly the issued ids, `carries_revision`),
`word_proposal` (the builder), `word_passage` (what the model reads, `normalize_edits`),
`review_scope.passage_slices`, `proposal_word` (one door: read the passage, check at publication,
review material, unmodified and modified acceptance), `review_router` (list, review material,
decision, multipart acceptance), the tracked download from the stored rendition
(`WritingService.review_rendition`), the model contract `WordPassageProposal` for every Word edit
scope, the runner (native source read in the first session, passage on a CPU worker before any
spend, check before publication), and the rewritten writing prompt (no ids in the note; a free
request that changes the passage is an edit).

Decisions taken while building:

- A paragraph carrying another author's pending revision (mark `ins`/`del`/`move*` or a
  `pPrChange`) is held like a protected one, by ONE predicate read by the passage the model sees and
  by the builder. The parser's projection is NOT changed (a new `editable` value would make every
  stored projection disagree with its package and refuse the render).
- A Word passage is authorized paragraph by paragraph: a protected phrase closes the paragraphs it
  meets and only those; the scope is « protected » only when it leaves nothing editable; an edit
  whose passage holds no paragraph the parser admits is refused before anything is spent
  (`writing_word_locked`).
- `paragraph_room` (paragraphs an edit may add before the document's ceiling) is published to the
  model: the publication check refuses a proposal past it (`writing_word_too_many_blocks`).
- The overlay tracked export (`render_word(previous=...)`) is gone: the tracked download is the
  rendition stored with the review revision.

Evidence: writing unit suite 311 passed (with the output-bound, census, Annotated and file-size
guards), writing integration suite on PostgreSQL green, MyPy strict clean on the 35 files of the
lot, complexity ratchet back to its baseline (235), 22 cycles within baseline, 27 builder packages
(9 scenarios: summary of bullets, append, tail delete, merge, protected, section break, cell,
another author's revision, tabs and breaks) with 0 Open XML SDK errors.

Pending for the final gates: `scripts/llm/structured_schema_proof.py --schemas WordPassageProposal`
(paid, real providers) with the one or two real requests of lot 4.

### Lot 1, cold adversarial review (2026-11-26)

Two independent reviewers, the builder read line by line with a 3 000-answer fuzzer, the flow
read for authorization, replay, sessions and spend. Every confirmed finding is fixed and pinned:

- Held paragraphs (protected, or carrying another author's pending revision) close with their
  own mark, always: anchors are taken in reading order on both sides, a free paragraph never
  pairs past a held one, a container's last mark is kept (emptied when nothing may lend it),
  « Enter at the end » after a locked last paragraph is recorded as Word does and refused after
  one carrying a revision. `mark_paragraph`/`change_form` refuse to write over a pending revision.
- Words carry their trailing spaces (no « equal » lone space); a stretch below
  `WRITING_REVISION_DIFF_MIN_SIMILARITY` or past `WRITING_REVISION_DIFF_MAX_PAIRS` is one
  deletion and one insertion (a translation of 3 900 characters: 1 `w:del`, 1 `w:ins`, < 2 s).
- Equal and deleted words are sliced from their runs' own elements (`slice_run`): `w:cr`, `w:br`
  and its attributes come back exactly; new words never copy another author's `w:rPrChange`;
  a form change ignores the mark's own formatting (`same_form`); revision ids stay above the
  ids of headers, footers, notes and comments.
- Every model-caused impossibility is a typed 422 `writing_word_edit_invalid` (never a crash);
  a text-box paragraph is context, `ModelWordEdit.paragraphs` is bounded and stated.
- Publication also admits the revision package (part sizes, paragraph ceiling); the review
  reads build the revision alone (`build_word_revision`).
- Flow: Word passage locked by revisions and over-long passages refused before any source or
  model is paid; stale proposals no longer hold the request quota; decryption and sealing of
  whole packages run on worker threads; the tracked download reads its source once; a modified
  acceptance is refused when it changes nothing (`writing_review_unchanged`) or still holds the
  proposal's own revisions (`writing_review_unresolved`), and its tracked file is kept only when
  it describes the accepted document; `/acceptance` is rate-limited like a document source and
  refuses a text document; a note proposes nothing to accept, even as text.

Residual, by decision: 7 of 6 000 random answers are refused (422) because they move a held
paragraph across a section break or reverse two section breaks: content that cannot move.
Deferred to lot 2 with the panel's contract: the proposal list returns heavy payloads
(`anchor.before`, the change) on every refresh; the reader reads the proposal through
`/review`, so the list will carry a summary only.

Evidence: writing unit suites with the prompt, output-bound, census, Annotated and file-size
guards 1 220 passed; writing integration suite on PostgreSQL 35 passed; MyPy strict clean on 39
files; complexity 235 (baseline); 22 cycles (baseline); Open XML SDK 0 errors on 42 packages.

### Lot 2, Word in the reader (2026-11-26)

Built: a second native instance for the proposal (`lib/writing/native-proposal.ts`), opened from the
review package in `viewing` mode, the person's document kept mounted and hidden with its Undo and
autosave; one review model shared by the panel and the reader (`hooks/useProposalReview.ts`); the
views, the change navigation, « Modifier » (the engine's suggesting mode under the person's name),
« Retirer cette modification » (the change under the caret, LIA's or the person's own), the
unsaved-modification guard (confirmation on closing or switching, navigation held, `beforeunload`),
the controls beside the document from 1024 px and above it, sticky, on a phone. The block review and
the post-acceptance marks are gone.

Found and fixed while proving it on the real engine:

- In `viewing` mode the engine writes `aria-readonly` on its `role="document"` (axe critical
  `aria-allowed-attr`): one helper names both engines' surfaces and withdraws that attribute as the
  engine redraws (`nameNativeSurfaces`).
- After « Modifier », the acceptance decided the interface's change ids: the engine resolves a
  change the person made only by its document address, and passed over it in silence (`success`),
  so the exported « final » kept the person's own `w:ins`. The ids now come from
  `doc.trackChanges.list({in: 'all'})`; the server would have refused that package
  (`writing_review_unresolved`).
- A controlled `Disclosure` the owner refused to close stayed open in React but closed in the DOM.
- The decision reported no outcome: focus moved to the proposal list after a refused decision too.
  `decide` now says whether the proposal was decided; a decision taken above the reader on a phone
  lands the focus on the « Éditer » tab (no virtual keyboard), never on `body`.
- The review material (a Word revision built on the server) was read for decided proposals too:
  only a pending proposal is read now.
- Effects keyed on the translation function re-opened an engine on every render where `t` is not
  stable (the test doubles): the engines are keyed on their labels.

### Lot 3, text and Markdown in the reader (2026-11-26)

Built: the reader contract shared by both engines (`lib/writing/proposal-reader.ts`), a CodeMirror 6
session (`lib/writing/text-proposal.ts`, `@codemirror/{state,view,merge,commands}` pinned to the
releases before 2026-11-25, loaded only with a text proposal) showing the document before, the
changes inline (removed words struck in red, added ones in green, from the semantic tokens) or after,
then edited by the person with Undo; the same controls, guard and decisions as Word (the whole
edited text is sent with the acceptance). The panel's interim comparison and text area are gone.

Decision taken while building: the diff groups every change of neighbouring lines into one chunk,
and a paragraph of prose is one line, so walking and withdrawing work change by change
(`chunk.changes`), never chunk by chunk, as Word does.

Found in passing, outside the proposals: the native editor's mouse-drag test (never replayed
since the night lot) failed 4 times out of 4 whatever the painted text's `user-select`, and passed
4 out of 4 once the drag ended on a short last move and a pause: the engine follows a drag as its
moves arrive and a loaded machine released the button first. The test waits for it now; nothing
in the editor changed.

### Lots 2 and 3, cold adversarial review (2026-11-26)

Two independent reviewers (the reader and its controls; the decision contract client and server).
No blocker; every confirmed finding is fixed and pinned:

- The real engine lists a change the person types in the reader as `imported`, like a revision the
  document held (measured with a probe through React's fiber): the acceptance passed it over and
  the exported « final » kept the person's own `w:ins`. A change is this review's when it is
  LIA's (issued ids, or the proposal's stamp) or written by the modifier since « Modifier »
  (author and date, minute precision); the document's changes are read page after page.
- The server refuses any acceptance package holding a revision its head did not hold
  (`writing_review_unresolved`, whoever left it), keeps a tracked rendition only when it can be
  read as accepted (a rendition whose deleted mark has nothing to merge into is dropped, never a
  500), and refuses a modified text acceptance that gives the document back unchanged
  (`writing_review_unchanged`, as Word does).
- The review material names its proposal (`proposal_id`): material still held from another
  proposal is never shown nor accepted, and « Accepter » waits until the person could see the
  proposal; a failed read offers « Réessayer ».
- The acceptance's size is checked against the limit the material publishes
  (`upload_max_bytes`): the tracked rendition is left out first, a document that cannot fit is
  refused before anything is sent (the body-size middleware's 413 carries no CORS headers, so the
  route-level fallback alone never fired).
- Once the Word packages are taken, the reader shows the accepted document read-only: a retry
  resends them and nothing typed after them is lost in silence; exporting counts as deciding
  (busy controls, an error of its own), « Annuler mes modifications » during the export sends
  nothing, and stays available whatever the head.
- A new proposal arriving no longer replaces the one shown or modified (the selection is pinned);
  the Word preview keeps the proposal reader mounted, hidden; « Réessayer » after an engine
  failure leaves « Modifier » consistently and keeps the focus; refusals « already decided » and
  « document changed » are said and read the list again.
- Text reader: the text is read once, to send it (no per-keystroke copy of the document into
  React state), the comparison is built once, read-only views open no phone keyboard, insertions
  are underlined (colour is never the only sign), changes are walked and withdrawn one at a time.
- Word reader: « Révision » opens on the proposal's first change (not on a revision the document
  held), « Retirer cette modification » also works on the change the keyboard navigation reached,
  nothing is withdrawn outside « Modifier », and a phone can pinch the read-only reader.
- The proposal list is read in one query and its payloads opened on a worker, outside the
  session; one layout query for the writing panels.

Residual, by decision: the browser's Back button is not held over a modified proposal (no
reliable route guard in the App Router; reloads and in-app links are held); `/review` and the
JSON Word decision rely on the global request limits, as the native save does.

### Lot 4, verification on the real model (2026-11-26)

The owner's case on the proof account (`scripts/proof_account.py`), through the production doors
(import, admission, runner, review material, acceptance): a Word document of three bullets and
six sub-bullets, the bullets selected, « Résume ces points. ». The model answered the range
edits natively (`WordPassageProposal`), the revision held 6 insertions and 20 deletions under 27
issued ids, and the accepted document held exactly the three summarized bullets with every
figure kept; 4 450 tokens in, 305 out, 0.011 €. The schema proof
(`structured_schema_proof --schemas WordPassageProposal`) was accepted by the three families:
on the third, one model answered `504 DEADLINE_EXCEEDED` twice (a call failure, which says
nothing of the shape), a current one accepted the shape, an older one returned nothing readable
(`no_answer`). Proof spend 0.005 €.
