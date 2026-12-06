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

## Figures LIA produces for a Word document amendment — 2026-12-04

Owner request: in Writing, ask for an image at the caret from a description (the configured
image model), and select a table or a series of figures and ask for a chart of them.

- **A figure is a job of the assists' own table, never a proposal.** `writing_assist_jobs.kind`
  says what a job produces (`assist`, `image`, `chart`) and `figure_attachment_id` names the
  picture of a finished figure (`SET NULL`, served by a partial index: the file follows the
  generated files' lifetime, the receipt outlives it). One admission for both products: the
  account's one awaited request, the day's requests and reserved euros, the instance's
  concurrent calls, the same usage history. An image reserves its exact price
  (`ImageGenerationPricingService`; a key nobody prices is refused), a chart the slot's
  envelope. The assists' receipt and listing never show a figure (`proposal_id` is a
  proposal's alone).
- **Admitted at once, produced out of the request.** `POST /writing/{id}/figures` answers 202;
  an image takes minutes, longer than a request through a reverse proxy lasts. The editor reads
  the receipt until it names the picture. A request whose answer never came is asked again as
  the SAME command (`useWritingFigure`): the server replays the receipt it has, and nothing is
  produced or billed twice.
- **Every refusal that costs nothing is given before anything is reserved**: Word authoring
  off, image generation not offered or switched off by the person, a selection that states no
  number at all (`figure_chart.require_figures`; the editor does not even offer the command).
- **The picture is kept before the job is asked whether it may still publish.** It is a
  generated file of the account (ADR-279): an image paid for is never lost to a request that
  timed out or was withdrawn, and one the editor cannot place where it was asked for stays on
  hand and is inserted at the caret on request. The wall clock bounds the vendor's calls alone
  (the image tool's own rule, ADR-221: the image family's time, lifted by the slots called);
  the image the vendor delivered is then written in the person's format and stored under no
  clock.
- **The image is the image domain's** (ADR-305, ADR-315): the configured model and its offer,
  the person's quality, size and format mapped by the one resolver, their prompt-enhancement
  opt-in, the one billed call. Writing adds the door's own gates: the capability's effective
  state, the person's own switch, both usage ceilings before the vendor is asked
  (`enforce_usage_limit`), the image tools' rate limit.
- **A chart is drawn by the renderer, never by the image model, and states only what the
  selection holds** (ADR-185, ADR-274). The `writing_assist` slot reads the selection and says
  what it IS (labels, series, kind and unit, what the chart shows); it supplies no number. Three
  structural rules decide a refusal of the WHOLE chart (`writing/figure_chart.py`): every value
  is a plain number the selection states under a plausible reading; in a selection of table
  cells the values of one point stand in one row or one column (a figure moved is as wrong as a
  figure invented); every word of a label is a word of the selection. The chart engine picks
  the form (`charts.chart_form`) and draws the title in the picture
  (`draw_chart(headed=True)`), since no caption accompanies a picture in a text.
- **What a written number may mean is read once** (`writing/figure_numbers.py`). The
  document's language is not known, so `1,234` reads both ways. A table CELL stands apart from
  its neighbours: `12 345` or `1,234,567` there is one figure. Selected WORDS may be a
  sentence, a list or a row copied as text: a space or a comma between digits may group one
  figure or separate two, and both readings stand (`12,15,18` is three values, never one). A
  dash opens a number after a space or a separator and joins two things after a figure, a unit
  or a Latin word (`2020-2021`, `5%-10%`); after a word of a script that writes no space both
  readings stand. A figure glued after a Latin letter is a code (`A4`, `v2`).
- **A cut is said, never made in silence.** A selection holding more measures or more items
  than a chart takes is refused (`writing_selection_too_long`): the model is told to choose
  none, and says so (`ModelChartReading.overflow`). The one repair is mechanical: a cell of
  prose longer than a cell's bound is cut between two words (a figure is never read from half
  of its digits) instead of refusing its whole table.
- **Selected cells are read live, cell by cell** (`lib/writing/native-table-data.ts`, from the
  editor's own table node): a selection of whole cells is no text range, and the saved text
  would not hold what was typed since. Neighbouring runs continue each other (a number may be
  split across two); what the page shows apart — a tab, a line break, the paragraphs of a cell,
  the items of a list, a nested table — is read apart, so that no figure nobody wrote is ever
  glued together. A field is read as what it shows (a computed total). Any other selection
  travels as its words.
- **Registers** (ADR-263): the run opens its own accounting on the job's run (the usage history
  reads it), files its act once (routes `writing_image`, `writing_chart`, the person's
  authorship) and, for a chart, the document it read (`writing:document`). An image reads
  nothing of the person's: its description is their request.
- **Word documents only.** Text and Markdown carry no picture; the commands continue the Word
  formatting bar's insertions.

Left, and said: a figure asked for while the editor is replaced (an accepted proposal, a
restored version, a reload) is not inserted — its picture stays among the generated files; a
figure under way cannot be withdrawn, its wall clock is the bound; a figure glued after a Latin
letter (`CHF100`) is read as a code, so a chart of such values is refused rather than guessed;
the legacy projection editor offers neither command.

Guards: `tests/unit/domains/writing/test_figure_numbers.py`, `test_figure_chart.py`,
`test_figure_jobs.py`, `test_figure_register.py`,
`tests/integration/domains/writing/test_figure_jobs.py` (PostgreSQL: admission, the foreign
key, and the whole road of a paid image to the document's usage), the bounds guard
(`test_model_output_bounds_guard.py`); on the web `native-table-data.test.ts`,
`useWritingFigure.test.tsx`, `WordFigureTools.test.tsx`, and the real engine in
`e2e/smoke/writing-native.spec.ts` (an image where the caret stood when it was asked for, a
chart of the selected cells after their table, a refusal closed from the keyboard).

## One formatted page, its changes always marked, shown as it opens amendment — 2026-12-04 (b)

Owner request: the history sometimes showed a Word version twice, as raw words and as its
formatted page; it must only ever show the formatted page with what changed, even when only the
formatting changed. And the workspace, editing as well as reading the history, was neither fluid
nor reactive: find the causes and remove them, degrading nothing.

**Why the words appeared, measured on the engine.** Amendment (c) showed the saved page "as it
is", with the changes told in words beside it, whenever the engine could not mark them. Probed
change by change on the engine's own exports (pinned SuperDoc and DOCX engine, production
bundle): text, bold, italic, underline, colour, highlight, size, alignment, line spacing and
indentation are written as revisions; a heading (a paragraph style), a list (numbering
definitions), a picture, a table and a link make `applyEligibility.tracked` `blocked`
(`family-apply-lane-unavailable`, `definition-replay-tracked-unsupported`); a page orientation is
applied with no revision to list. Each of those versions showed its words beside its page — the
same words twice over when only the formatting had changed.

**What replaces them.** The page alone, always. Where the engine writes revisions, the page of
the version before carries them, as before. Where it cannot, the saved page outlines the
paragraphs that changed or were added with render-only decorations (`ui.decorations.highlight`,
`scope: 'block'`: never written in the document, never exported): an orange bar and tint for a
changed paragraph, green for an added one (`native-word.css`); the walk steps through them. The
engine's own formatting revisions take that orange, in the history and in a proposal's reader
alike (`.writing-review-palette`, beside `REVIEW_COLOURS`, which has no formatting colour; its
default gold barely reads on the paper), so one legend holds for both: green added, red struck
removed, orange changed. The engine reads it from `--sd-tracked-changes-format-border`, which its
sheet resolves at `:root` from `--sd-track-format-border`: overriding the latter below `:root`
left the underline gold (measured), the former is what a page sets. What a page cannot show is
said beside it: how many paragraphs were removed, that the page layout or the
styles changed, or that no paragraph changed, in its words or its formatting. A version whose page cannot
open says so, with a retry; a Word version is never told in words, nor shown as an earlier
preview of its paragraphs (`WordPreview` is gone with that fallback). A page is announced once:
the engine writes, inside every page and in every mode, an unnamed semantic copy of the document
(`data-v2-print-semantics`, for assistive reading and print), which `nameNativeSurfaces` named
like the page until a read-only page read as two documents « Version 2 » (measured); it now
stays unnamed.

**Which paragraphs changed** is read from the two packages the history already holds
(`lib/writing/version-outline.ts`): the main part's paragraphs, followed from one version to the
next by their `w14:paraId`, which the editor keeps, each printed so that what an exporter
rewrites without changing what is read prints the same — revision-save identifiers, `w14:textId`,
attribute order, proofing marks, renumbered bookmark, revision and drawing ids, a run split
inside one formatting. Measured on the engine's exports: not one paragraph of an unchanged
document told as changed (the fixture, a 550-paragraph document, one written by python-docx as
LIA creates them, one written by Word), and every probed change told on its own paragraph, the
orientation on the section, the link's new style on `styles.xml`. The engine's structured read
(`doc.get`) was measured first and rejected: it carries neither run formatting nor links. The
archive is read by the browser's `DecompressionStream`, with no new dependency; where it cannot
be, the engine is asked anyway and a page it cannot mark says that its changes could not be told.
The outline's cut is stated, never hidden: it reads the main part's paragraphs, the page layout
and the styles part; headers, footers, notes and a table's own geometry (its widths, borders,
shading) lie outside it, so a version that changed only those says that no paragraph changed,
never that nothing did.

**Shown as it opens.** The saved page is handed over once laid out, and marked behind it; a
version that changed no paragraph never opens the page of the version before. The engine writes
about one revision every 70 to 90 ms, and no setting changes it (a hidden host, a narrower page
virtualization, the editor closed: measured). On a 550-paragraph document, a version of 131
revisions showed nothing for 15.1 s; its page now shows in 3.1 to 4.6 s on the same machine. When
the revisions are not written within `PROVISIONAL_OUTLINE_MS` (`lib/writing/native-version.ts`),
the changed paragraphs are outlined meanwhile, and the revisions replace the outline once
written: a version that changed little is marked precisely before the delay and never flickers.
The last versions opened (`KEPT_VIEWS`, `WritingHistory.tsx`) stay laid out, hidden: going back to
one shows it at once, where its walk stood (54 to 110 ms, where it took 14.6 s).

**Editing.** Measured per keystroke before the change: the whole workspace rendered again, in two
passes — 168 components in a Word document, 230 in a text one; in a 69 000-character Markdown note,
31 keystrokes out of 39 took more than 16 ms to handle, and 48 to 80 ms with the processor slowed
four times. Now the native draft renders when it becomes unsaved, not on each change, and the
autosave's idle delay listens to the changes rather than to the renders (same quiet delay and same
ceiling, `useWritingDraft.ts`); a selection told again sets nothing (`useWritingSelection`); a text
keystroke tells its words and its caret in one render; the editor's state is not published again
when nothing in it changed; the header with its menus, the tabs, the closed confirmations
(`useConfirm`, for every screen), the text formatting bar and the usage panel no longer render with
the words typed. Measured after, for the same 39 keystrokes: 39 renders instead of 88 in Word, 40
instead of 79 in the note, and 2 slow keystrokes instead of 31.

Guards: `version-outline.test.ts` (a real Word package, the prints, the archive),
`native-version.test.ts` (each phase, the provisional outline, failures, a version closed while it
is marked), `NativeWordVersion.test.tsx` (what each phase says, the walk, a page the person took
over, a retry), `WritingHistory.test.tsx` (a Word version never in words, the kept views, let go
with their page), `useWritingNativeDraft.test.tsx` and `useWritingDraft.test.tsx` (no render per
change, the idle delay without renders), `useWritingSelection.test.tsx`, `WritingEditorContent.test.tsx` (one
render per keystroke), `native-editor.test.ts`, `native-open.test.ts` (the semantic copy unnamed);
in the browser, `e2e/smoke/writing-proposal.spec.ts` (revisions on the page) and
`e2e/smoke/writing-native.spec.ts` (a heading outlined, never words, one document named).

## The Format panel on a phone, and the content's header on the zoom's row amendment — 2026-12-05

Owner requests: « on a phone, arrange the Format buttons more aesthetically », then « no need to
show the sections' titles, they cost height; centre the Insert buttons », and, on a computer,
« Content and its label (no capital) side by side, left-aligned, on the zoom's row ».

- **A Word document's Format panel on a phone** (`WordFormatBar.PhoneFormat`) lays its commands
  in rows of cells of one size across the panel: the text's eight (four on the narrowest phone),
  its three lists, the paragraph's six, its two lists, then the insertions, centred. The groups
  are named for the ear alone (a visible caption took the panel's height). The history and the
  zoom run across the panel's top, history at the start, zoom at the end, a line under them; every
  command is a 40 px target. A Markdown or text document's panel is one grid of equal cells (two
  rows of seven).
- **On a computer, a Word document's header joins the zoom's row** (`WritingToolbarLead`): the
  content's name and its saving state side by side at the row's start, read as one phrase (the
  state starts in lower case), the history and the zoom keeping the bar's middle where it is wide
  enough. A phone keeps the header above its page.

Evidence: `WritingEditorTools.test.tsx`, `WordFormatBar` tests; in the browser
`e2e/smoke/writing-native.spec.ts` (the phone's panel).

## A phone's Format panel shows two lines amendment — 2026-12-05 (b)

Owner request: « format a trop de hauteur … entre le menu de format et le clavier, il ne me reste
qu'une toute petite bande de visibilité sur le texte. Je propose que format n'affiche que deux
lignes et que cela soit scrollable. » On a phone the Format panel's commands stand in a region two
lines of 40 px tall (`WritingToolSlot`, `data-format-lines`, 100 px with the room that keeps a
focus ring whole), the rest a scroll away; in the native editor those two lines are the history
and the zoom, then the first commands (their divider tightened to 6 px). The other panels keep
their height.

Evidence: `writing-native.spec.ts` (the region 100 px tall and scrolling, the panel under 200 px).
