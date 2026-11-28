# Position map, contact groups in the form, whole documents and one OCR door

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** give back the Position map of place answers, move a contact's groups into its create/edit
form (and to the assistant), let LIA read a whole document (Drive and knowledge spaces) instead of a
silent 20 000-character cut, and read every document that has no text (scans, images) through ONE
OCR door whose tokens, euros and register entries reach the person's ledgers.

**Architecture:** four lots, each shippable alone. Lot 1 holds the API and the browser to one oracle
of a place's Google Maps link. Lot 2 adds one door that sets a contact's groups by name, read by the
« Tools » create/update routes and the assistant's confirmed drafts. Lot 3 reads documents by
explicit character windows sized to the slot that reads them, stores each indexed document's whole
text, and adds a tool that reads a space document whole. Lot 4 centralises « document → text »: the
spaces' extractor first, then OCR by a dedicated vision slot, page by page, for what has no text.

**Tech Stack:** FastAPI, SQLAlchemy 2 + Alembic, LangChain/LangGraph 1.x tools, PyMuPDF, Pillow,
Next.js 16 / React 19, vitest, Playwright.

**Spec:** the owner's messages of 2026-11-26 (11:58 and 12:21) and the diagnosis recorded in memory
`project_position_map_groups_doc_read_2026_11_26.md`. Owner rulings, in substance:
- « ok pour tout »: the three fixes proposed for the PV summary, the Position fix, groups in the form;
- A (read a space document whole) and B (OCR) approved; OCR applies to EVERY document type that has
  no reading capability, through a CENTRALISED helper, also used when a document is added to a
  space (« ne peuvent pas être lus et donc vectorisés »);
- « Attention à bien reporter les coûts tokens et euros induits ainsi que le registre des actions IA ».

## Global Constraints

- Root `CLAUDE.md` systemic rules apply in full; the ones this plan meets most: one fact one door,
  a cut is stated (ADR-185), a failure is said (ADR-303), every platform token answers to both
  ceilings (ADR-272), spend roads declared (`LLM_SPEND_ROADS`), out-of-turn surfaces declare their
  consultation recorder and decision filer (ADR-263), prompts in `prompts/v1` (ADR-284), 6 languages.
- Shrink-only ratchets: file size (`google_contacts_tools.py` 1159/1183, `drive_tools.py` 772/788,
  `drafts/service.py` 691/705 SLOC, `workspace_docs_tools.py` 587/600), CC < 15, MyPy strict.
- Work on main's working tree, never commit (owner directive); other sessions edit
  `apps/web/src/components/writing/` and the writing domain at the same time: never touch them.
- Lint/format/test runs name THEIR files (never a list taken from `git diff` in the shared tree).
- Every user-visible feature reaches the FAQ in 6 languages and `docs/knowledge`.

## Review Focus

1. A document indexed before Lot 3 has no stored text: the space reader must still read it whole
   (reconstructed from its passages, overlap removed) — test with two overlapping chunks.
2. A contact saved with a group the provider refuses: the contact exists, the screen and the card
   say which group was not applied, and no second contact is created on retry.
3. A Drive file whose type the door cannot read (an archive, a video): a typed refusal, never the
   provider's 400 read as « invalid input ».
4. OCR refused by a ceiling during indexing: the document says why and can be retried; nothing is
   « failed » that was only « skipped » (ADR-272).
5. A window offset past the end: an empty window that says the end was reached, never an error.

---


## Status — 2026-11-26, evening

All four lots are implemented and verified; nothing is committed (the owner commits). The boxes
below were not ticked as the work went: this status is the record of what is done and proven.

- **Lot 1** — the Position map accepts Google's own place links (web and API on one corpus).
  Proven by unit tests on both sides and a hermetic journey on a production bundle.
- **Lot 2** — a contact's groups are chosen in its form (Tools and assistant), one door applying
  the difference on the three providers; the chooser is the application's suggestion list.
- **Lot 3** — documents are read whole by stated windows; a space document is read from its own
  passages (`read_user_document_tool`).
- **Lot 4** — one reading door with OCR ([ADR-400](../../architecture/ADR-400-One-Door-Reads-A-Document-By-OCR-Where-Its-Words-Are-Pictures.md)):
  engine `domains/document_ocr`, door `rag_spaces/document_reading`, out-of-turn accounting
  `rag_spaces/ocr_accounting` (routes `space_ocr`, `attachment_ocr`), migration `81f9af4b94d7`
  (row figures + the slot started on the vision slot's row), readers: space indexing (pictures
  accepted), chat attachment upload, mail attachments (pictures still by vision), the drive's
  files its drive does not open, the files listing's preview cut stated. Found by the cold review
  and fixed: a page is a scan only when its pictures cover a share of it (a title page's logo is
  not); a scan none of whose pages could be transcribed is not re-read — and re-paid — at every
  Drive sync until its file changes.

Decided otherwise than written above, and why:

- No stored copy of a document's text (Task 3.4): its passages are that text.
- The door is `rag_spaces/document_reading` (not `bytes_text`): the indexing reads files, the tools
  bytes; both through the same core. The format readers moved to `rag_spaces/extraction.py`.
- A chat attachment's scan is read at its UPLOAD (`attachments/picture_text.py`), not in the turn:
  the upload already extracts the text the turn reads.
- Pictures from a Drive folder a space follows are NOT ingested: a followed folder of photographs
  would start paid readings nobody asked for — an owner decision.
- The demonstrator turns OCR off (`DOCUMENT_OCR_ENABLED=false`, both demo templates and live
  files): its uploads and spaces are off, and a page is a paid call.

Left to the owner: `git add` of the new files; deciding the Drive pictures; re-adding the scans that
were refused before OCR existed (their sentence says so); the next Drive sync re-reads the scans
of a followed folder that were in error (once each, billed, shown on their rows).

## Lot 1 — The Position map admits Google's own place links

Root cause (proved 2026-11-26): `build_place_url` hands `googleMapsUri` since 2026-11-25; the browser's
`mapsLink` admitted `www.google.com/maps/place|search/` alone, so `parsePlacePosition` refused the whole
wire and the source list replaced the map.

### Task 1.1: one link oracle, both sides held to it — DONE

**Files:**
- Create: `apps/web/src/lib/__tests__/google-maps-links.json` (accepted / refused links)
- Modify: `apps/web/src/lib/place-position-data.ts` (`GOOGLE_MAPS_HOSTS`, `UNSAFE_LINK_CHARACTERS`, `mapsLink`)
- Modify: `apps/api/src/domains/agents/display/urls.py` (`GOOGLE_MAPS_HOSTS` public, `_google_maps_link` refuses credentials, ports other than 443, blanks, controls, backslashes)
- Test: `apps/web/src/lib/__tests__/place-position-data.test.ts`, `apps/web/src/components/chat/__tests__/MarkdownPlacePosition.test.tsx`, `apps/api/tests/unit/domains/agents/display/test_google_maps_links_contract.py`, `apps/web/e2e/smoke/chat-position-classification.spec.ts` (« Google's own place links keep the Position map »)

- [x] Failing tests written and seen red (7 accepted links refused, component fell back to the list)
- [x] Fix both sides; vitest 97 green, pytest 138 green; 3 in-process mutants caught (old server check, port rule, host list)
- [x] ruff, black, mypy, eslint, prettier clean
- [ ] Run the e2e spec on a production bundle (with Lot 2's specs, one build)
- [ ] One sentence in `docs/technical/HTML_CARDS.md` where the 2026-11-25 place-link change is told, and the ADR-332 amendment of 2026-11-25

---

## Lot 2 — A contact's groups are chosen in its form, and the assistant names them

### Task 2.1: one door that sets a contact's groups by name

**Files:**
- Create: `apps/api/src/domains/connectors/clients/contact_group_membership.py`
- Modify: `apps/api/src/domains/workbench/contacts_groups.py` (its matching moves to the door)
- Test: `apps/api/tests/unit/domains/connectors/clients/test_contact_group_membership.py`

**Interfaces — Produces:**
```python
@dataclass(frozen=True, slots=True)
class GroupsOutcome:
    joined: tuple[str, ...]      # names the contact is now in (a group made when nobody held the name)
    left: tuple[str, ...]        # names it left
    not_applied: tuple[str, ...] # names a provider refused, in the order asked

async def change_contact_groups(
    client: ContactsClientProtocol, contact_id: str, *, join: Sequence[str], leave: Sequence[str]
) -> GroupsOutcome
async def own_groups_of(client: ContactsClientProtocol, contact_id: str) -> list[ContactGroupRef]  # (id, name)
```
Names match as a person would (`fold_name`), a provider's own groups (`groupType != USER_CONTACT_GROUP`)
are never joined or left, the account's groups are listed ONCE per call, each group change is one
`change_group_members` call, and a provider refusal of ONE group (`ConnectorAPIError`) lands in
`not_applied` (logged with the error code, never the name above DEBUG) while the others proceed.

- [ ] Tests: joins an existing group by folded name; makes an unknown one then joins; leaves by name; ignores a provider's own group; one refusal → `not_applied=("Famille",)` and the next group still joined; empty `join`/`leave` → no provider call at all.
- [ ] Implement; workbench `join_group` keeps working through the door until Task 2.3 removes it.

### Task 2.2: the « Tools » create and update routes carry the groups

**Files:**
- Modify: `apps/api/src/domains/workbench/schemas/contacts.py` (`NewContact.groups`, `ContactChange.groups`, `SavedContact`)
- Modify: `apps/api/src/domains/workbench/contacts_service.py`, `contacts_router.py`
- Modify: `apps/api/src/core/constants.py` (`WORKBENCH_CONTACT_GROUPS_MAX = 20`), the tool's published bounds (`groups_max`)
- Test: `apps/api/tests/unit/domains/workbench/test_contacts_service.py` (+ routes test file of the contacts router)

**Interfaces — Produces:**
- `NewContact.groups: list[Name]` (default empty, `max_length=WORKBENCH_CONTACT_GROUPS_MAX`): names to join after the create.
- `ContactChange.groups: list[Name] | None`: the WHOLE set the contact ends in (None = unchanged); a change naming only `groups` is valid.
- `SavedContact(Contact)`: `groups_not_applied: list[str]` — response model of `POST /workbench/contacts` and `PATCH`.
- Create: groups applied INSIDE `run_once`'s act, after the provider create; a group refusal never turns the create into a failure (a replay would make a second contact). Update: fields first (skipped when only groups change), then join = wanted − held, leave = held − wanted (folded).

- [ ] Tests: create with groups calls the door with `join=[…]`; a refused group → 200 with `groups_not_applied`; update with only groups → no `update_contact` provider call; update diff computed against `groups_of_contact`; a 21st group → 422 naming the bound.
- [ ] Implement.

### Task 2.3: the form holds the groups; the detail shows them read-only

**Files:**
- Create: `apps/web/src/components/workbench/contacts/ContactGroupsPicker.tsx` (controlled: chips + field + datalist + « Ajouter »)
- Modify: `ContactEditor.tsx` (groups state; edit reads `/workbench/contacts/member-of` first), `ContactDetail.tsx` (read-only list beside the portrait), `ContactsTool.tsx` (toast for `groups_not_applied`, refresh groups after a save), `apps/web/src/lib/workbench/contacts.ts` (`newContactBody(fields, key, groups)`, `contactChange(id, initial, fields, groups?)`), `lib/workbench/types.ts`
- Delete: `ContactGroupsField.tsx`; API routes `/groups/join`, `/groups/leave`, schemas `GroupJoin`, `GroupLeave`, services `join_group`, `leave_group`, their tests (dead once the form carries the groups)
- Locales (6): `workbench.contacts.groups.field`, `.remove` (« Retirer du groupe {{name}} »), `.not_applied` (« Enregistré, sans le groupe : {{names}} » with plural), `.load_failed`; obsolete keys removed in all six
- Test: `ContactEditor.test.tsx` (new or existing), `ContactsTool.test.tsx`, workbench contacts e2e spec

- [ ] Tests: create sends `groups`; Enter in the group field adds a chip and does not submit the form; edit with an unchanged set sends no `groups`; removing a chip sends the reduced set; a failed `member-of` read disables the picker with its message and the save omits `groups`; detail shows the groups with no button; toast names a group not applied; accessible names in en and fr.
- [ ] Implement; e2e: create a contact in a new group, edit it out, the list's group count follows.

### Task 2.4: the assistant names groups at create and update

**Files:**
- Modify: `apps/api/src/domains/agents/google_contacts/extras.py` (`ContactExtras.groups`, `.add_to_groups`, `.remove_from_groups`), `tools/google_contacts_tools.py` (3 parameters, paid by moving code out — 24 SLOC of margin), `drafts/models.py`, `drafts/contact_factories.py`, `drafts/preview_renderer.py`, `drafts/summary_renderer.py`, `tools/contacts_draft_executors.py`, `google_contacts/catalogue_manifests.py`, backend draft labels (6 languages), `core/i18n_api_messages` (result sentence naming groups not applied)
- Test: the contacts tools / drafts / executors unit tests, `test_model_output_bounds_guard`-style bound publication

- [ ] Tests: `create_contact_tool(groups=["Famille"])` → draft content carries them and the card shows « Groupes : Famille »; update card shows « Ajouter aux groupes » / « Retirer des groupes »; executor calls the door after the provider act; a refused group → `success: True` and the message names it; the manifest publishes `max_items`.
- [ ] Implement.

### Task 2.5: docs

- [ ] ADR-369 amendment 2026-11-26 (groups chosen in the form, join/leave doors removed, the assistant names groups), `docs/technical/WORKBENCH.md`, FAQ entry on contact groups (6 languages), `docs/knowledge` contacts page.

---

## Lot 3 — Documents are read whole, by stated windows

### Task 3.1: one window over a text, sized to the slot that reads it

**Files:**
- Create: `apps/api/src/domains/agents/tools/text_window.py`
- Test: `apps/api/tests/unit/domains/agents/tools/test_text_window.py`

**Interfaces — Produces:**
```python
@dataclass(frozen=True, slots=True)
class TextWindow:
    content: str
    offset: int
    end: int
    total_chars: int
    next_offset: int | None   # None once the end is reached

def window_of(text: str, offset: int, budget_tokens: int) -> TextWindow
def read_window_budget() -> int   # min(slot_tool_result_budget("react_agent"), slot_tool_result_budget("response")) minus the envelope
def window_fields(window: TextWindow) -> dict[str, object]   # what a tool's structured data carries
```
`window_of` keeps the whole rest when it fits; otherwise cuts proportionally to the token count, then
back to the last line break (else blank) within 10 % of the cut, never inside a word; `offset >=
total` → empty content, `next_offset=None`.

- [ ] Tests: fits whole; cut at a line break with `next_offset == end`; no break in reach → cut at a blank; offset past the end; exact `total_chars`; a window never exceeds the budget by more than one line.

### Task 3.2: `read_document_tool` reads by windows; refusals are typed

**Files:** `tools/workspace_docs_tools.py` (window fields, `offset` parameter; the write tools move to `tools/workspace_docs_write_tools.py` to stay under 600 SLOC), its catalogue manifest, `core/constants.py` (remove `WORKSPACE_DOC_READ_MAX_CHARS`)

- [ ] Tests: a 50 000-character document in a 20 000-token budget comes whole; one longer comes as window 1 with `next_offset`, and `offset=next_offset` returns the rest; the message says « characters a–b of N » and how to continue; a PDF or image is read through Lot 4's door (until then: `NOT_THIS_FORMAT`, never the Docs API).

### Task 3.3: knowledge-space excerpts are whole and name their document

**Files:** `tools/documents_tools.py` (drop `_DOCUMENT_EXCERPT_CHARS`, add `document_id`)

- [ ] Tests: a 1 000-character passage reaches the model whole; each excerpt carries `document_id`.

### Task 3.4 — DECIDED OTHERWISE (execution choice, 2026-11-26): no stored copy

Every indexed document already holds its whole text in its passages, which overlap by
`rag_spaces_chunk_overlap`: laid back in chunk order, each overlap removed (`joined_passages`,
`rag_spaces/document_text.py`), they ARE the text the search reads, for every document indexed so far
(the owner's PV included) and for those whose original is gone (ADR-395). No table, no migration, no
second copy to keep in step. Proved with the real splitter (`test_document_text.py`) and on PostgreSQL
(`tests/integration/domains/rag_spaces/test_document_text.py`: owner only, NOT_READY, own generation).

### Task 3.5: `read_user_document_tool` reads a space document whole — DONE

`tools/documents_tools.py` (beside the search, same agent and domain), manifest in
`documents/catalogue_manifests.py` + `program_manifests.py`, treatment label `document`, step label
`execution.steps.read_user_document` (6 languages), offset wording `registry/read_offset.py` (leaf).

### Task 3.6: docs and FAQ for Lot 3 (folded into Lot 4's ADR)

---

## Lot 4 — One document → text door, with OCR for what has no text

Survey (Explore agent, 2026-11-26, every « bytes → text » path) — what decides the design:
- ONE extractor exists (`rag_spaces/processing.extract_text`, 15 formats, bytes door `rag_spaces/bytes_text`),
  already imported by mail attachments, mail analysis, training, attachments; plus a second PDF reader in
  `attachments/service.py:560` and two scan detectors (`processing.py:147`, `attachment_content.py:134`).
- Scan detection is whole-document: a PDF with SOME scanned pages is indexed READY with those pages lost
  silently; image-only DOCX/PPTX/ODF/EPUB end `no_text_content`; images are refused by spaces (415) and
  skipped by Drive sync; a scanned PDF in a linked folder is re-downloaded and re-failed on every sync.
- Chat: a scanned PDF attached to a message reaches the model as NOTHING (not even « a file was attached »).
- Drive: no PDF is readable by the assistant; `get_files_tool` cuts text at 10 000 characters silently.
- The only vision reader is `attachment_content.describe_with_vision` (slot `vision_analysis`, 4 pages, a
  description, not a transcription), reached by the mail attachment tool and the Tools assists.
- Indexing spends embeddings out of turn (per-batch standalone tracking, `NOT_A_TURN` decision filer); a
  quota refusal already DEFERS a document (`processing_admission.pause_processing` → `defer_document`).

Design (execution choices, owner directive 2026-10-02):
- The OCR ENGINE is a domain of its own, `src/domains/document_ocr/` (pages, transcription, outcome), which
  depends on `core`, `infrastructure/llm` and `usage_limits` only; the prompt is read through
  `core.prompt_store` (no edge to `agents`). No new domain cycle (F009 ratchet).
- The DOOR stays where the extractor is: `rag_spaces/bytes_text.py` grows `read_document_bytes(...)`, and
  `processing` reads stored files through the same core (`read_document_file`): text per page for PDFs,
  OCR for the pages with no text that carry an image, embedded images of an Office/ODF/EPUB file with no
  text, images. Every caller that reads a document goes through it; the second PDF reader and the second
  scan detector are removed.
- A dedicated slot `document_ocr` (vision required), declared like `vision_analysis`; prompt
  `prompts/v1/document_ocr_prompt.txt` (transcribe as written, Markdown structure, `[illegible]`, a page
  holding no text described in one sentence, nothing added); one call per page, output bounded per page,
  a truncated page is a stated refusal (ADR-275).
- Spend: in a turn, the caller's `RunnableConfig` (TURN); out of turn, the indexing opens
  `out_of_turn_spend` around the document's OCR and hands its config down; the engine is declared TURN
  with the accountants named in its comment (the `content_generation` precedent). Quota: a background
  caller asks `spend_blocked` first and DEFERS (indexing) or says « skipped » (tools); never « failed ».
- Registers: indexing OCR files ONE decision per document read (`decision_filers.py`) and records the
  consultation through `record_surface_consultations` (surface `space_ocr`, `user_data_readers.py`); in a
  turn, the tool gate already records the consultation and the turn the decision.
- Costs shown: `rag_documents.ocr_pages`, `ocr_tokens`, `ocr_cost_eur` (migration), on the document row
  beside the embedding cost; the account's usage shows the `document_ocr` slot like every slot.
- Bounds as settings (`.env` templates + the 4 live `.env`): `DOCUMENT_OCR_ENABLED` (default true),
  `DOCUMENT_OCR_MAX_PAGES` (default 100; past it the document is refused `ocr_too_many_pages`, stated),
  `DOCUMENT_OCR_RENDER_MAX_EDGE` (default 1568).
- Out of this lot, said to the owner: mail analysis (OCR on every incoming scanned attachment, billed per
  mail), web pages that are PDFs (refused by `web_fetch`), training document previews.

### Task 4.1: the OCR engine

**Files:** create `src/domains/document_ocr/{__init__,pages,transcription}.py`, prompt
`domains/agents/prompts/v1/document_ocr_prompt.txt`, slot `document_ocr` (`llm_config/constants.py`
registry + defaults, capability gate, admin labels in 6 languages), settings module `core/config/` (MRO),
constants, `spend_roads.py` entry, `LLM_CHOKEPOINTS`/instance gate as the guards ask.

**Interfaces — Produces:**
```python
@dataclass(frozen=True, slots=True)
class PageImage:            # one page to read: PNG bytes, its 1-based number
    number: int
    png: bytes

@dataclass(frozen=True, slots=True)
class OcrOutcome:
    texts: dict[int, str]          # page number → transcription
    refused: tuple[int, ...]       # pages the model left unfinished (truncated / empty)
    skipped_quota: bool            # a ceiling stood in the way: nothing more was asked

def pdf_pages_without_text(path: Path) -> list[int]
def render_pdf_pages(path: Path, numbers: Sequence[int], max_edge: int) -> list[PageImage]
def image_pages(data: bytes, max_edge: int) -> list[PageImage]           # TIFF: one per frame
def embedded_images(path: Path, content_type: str, max_edge: int) -> list[PageImage]
async def transcribe_pages(pages: Sequence[PageImage], *, user_id: UUID, language: str,
                           config: RunnableConfig | None) -> OcrOutcome
```

- [ ] Tests (fake vision model): a page per call with its number; a truncated answer → `refused`; `spend_blocked` → `skipped_quota` and no model call; HEIC and multi-frame TIFF rendered; embedded images of a DOCX found in document order; nothing above DEBUG names content.

### Task 4.2: the door, and every reader through it

**Files:** `rag_spaces/bytes_text.py` (`read_document_bytes`), `rag_spaces/processing.py` (per-page PDF text,
OCR merge, `ocr_*` columns, `OCR_TOO_MANY_PAGES`, defer on quota), migration (`rag_documents.ocr_pages`,
`ocr_tokens`, `ocr_cost_eur`), allowed types (images for spaces and Drive/OneDrive sync), `agents/emails/
attachment_content.py` (transcription replaces the 4-page description), `attachments/service.py` (second PDF
reader removed), chat turn (`attachments_injection` / response node: a scanned document attached is read in
the turn), `workspace_docs_tools.read_document_tool` (PDF, images, DOCX on Google Drive through the door),
`drive_tools.get_files_tool` (the silent 10 000 cut stated, the reading pointed to `read_document_tool`),
Tools assists file summary.

- [ ] Integration tests on real PostgreSQL with a fake vision model: a scanned PDF indexes READY with its
  text, `ocr_pages` and costs recorded, one decision and one consultation filed; a PDF with one scanned page
  keeps both texts in page order; a quota refusal defers; past the page bound → `ocr_too_many_pages`.
- [ ] Unit tests per caller: the chat names an attached scan and reads it; the mail tool transcribes all
  pages within the bound; Drive reads a PDF; refusal codes stay typed.

### Task 4.3: screens, docs, FAQ

- [ ] Document row: OCR pages and cost; error texts (`scanned_pdf_no_text_layer` now means « OCR was off or
  failed », new `ocr_too_many_pages`) in 6 languages; ADR-400 « Documents are read whole, and what has no text
  is read by OCR » (lots 3-4) + living maps (6 languages, `task docs:maps`), RAG/attachments technical docs,
  FAQ (6 languages), `docs/knowledge`, `.env` templates and the 4 live `.env`, CLAUDE.md pointer (2-4 lines).
