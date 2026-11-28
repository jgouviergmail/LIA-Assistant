# Native document editor and persistent tools

## Authorized scope

Implement the approved desktop sticky editing tools and assistant sidebar; a
mobile Format / Insert / LIA dock with retained panels; native paginated paper,
portrait and landscape layout, fit and manual zoom, touch pinch and Ctrl+wheel;
and ordinary DOCX caret placement. Keep saved history immutable, assistance
reviewed, original downloads separate and existing accounting authoritative.
Execution is inline, in the current shared workspace, without Git mutations.

## Qualification ledger

- SuperDoc 2.29.0 uses the separately licensed DOCX Engine 0.28.0. The user
  accepted considering this proprietary dependency after qualification. Its
  notices must travel with the dependency; no engine modification is authorized
  or required by this plan.
- An isolated, self-hosted browser prototype blocks every external request and
  disables telemetry. The supplied DOCX opens in Chromium and Firefox and edits
  its bookmarked paragraph 38 through the public selection API and keyboard.
  The export keeps all body text except that intended edit, both tables,
  drawings, bookmarks, comment ranges and Word fields. The original and export
  both have the same pre-existing Office uniqueness validation error.
- The Windows port of Playwright WebKit lacks worker `OffscreenCanvas` and
  rejects the v2 renderer. Counter-testing in the repository's official Linux
  browser image opens and edits the file successfully. It also passes under
  LIA's unmodified production CSP with only local fonts and no external requests.
  Safari declares this API from 16.4; physical iOS is not qualified by this test.
  Ruling: qualify the native engine with the repository's Linux browser matrix,
  and retain an explicit unavailable state on browsers missing its capabilities.
- SuperDoc 1.47.2 opens on Windows WebKit, but its no-edit export changes body
  text and drops a paragraph and field instructions in the supplied document.
  Ruling: reject v1 for native editing rather than accepting a lossy fallback.
- The current adapter protects ordinary paragraphs containing bookmarks,
  spelling markers or cached page breaks. Simply removing its protection would
  discard those markers through the run-only patch writer. Native package
  editing must preserve them.

## Sequenced implementation and verification

1. Finish browser, licence, export, selection and CSP qualification. Check the
   real supplied document and controlled malformed/external-resource fixtures.
   Pin and self-host the qualified engine, workers and fonts with notices.
2. Test and implement native package saves using existing owner fences, exact
   heads, receipts and storage quotas. Store independent part deltas against an
   immutable native baseline so typing does not duplicate unchanged pictures.
   No parent delta chains; reconstruction happens outside SQL transactions.
   Cover replay, no-op, stale writers, restoration, duplication, rollback,
   ownership, unchanged originals and retained history on PostgreSQL.
3. Wire the native editor through a typed application adapter. Save acknowledged
   packages without remounting its own editor or undo stack. Replace content
   only on external adoption, accepted proposals or restoration. Derive AI scopes
   from exact native paragraph identities and UTF-16 offsets, never text matching.
   Preserve account lifetime, retries, dirty drafts and navigation guards.
4. Reuse application controls for formatting, insertions and layout; make them
   sticky on desktop and retained mobile panels. Implement paper zoom as view
   state, independent of revisions. Keep original size/margins on import and use
   A4 for new Word files. Preserve focus, selection and scroll through controls.
5. Exercise the real browser journeys on Chromium, Firefox and WebKit, narrow
   reflow, zoom, keyboard, picture paste and table insertion. Re-run relevant
   source/test typing, static gates, suites, frozen production Docker build and
   immutable export qualification. Record actual warnings and remaining limits.

Review each completed lot adversarially before starting its successor. Never
weaken a ratchet or claim physical-device or Microsoft Word pagination parity
from browser emulation or schema validation alone.

The independent tools lot was started while renderer qualification ran. Retained
mobile panels and selection lifetime passed the Writing frontend unit suite and
the three-engine browser journey. The user's follow-up puts the panels at the
top, removes the desktop sticky gap, and requires explicit dismissal. A failing
reselection test reproduced the unwanted dismissal and now passes. The updated
browser journey includes top anchoring and clicking the document with a panel
open. The follow-up passed on Chromium, Firefox and WebKit, including retained
assistant drafts and explicit closing. Desktop controls now have internal top
spacing, the caret has a visible minimum width, and the full paper/editing layer
is safely centered without making its leading edge unreachable when zoomed.

## Native persistence and selection rulings

- Open the native editor through an explicit response representation on the
  existing owned read route; retain the current preview representation for
  older callers and immutable history. Return the source and a typed anchor map
  in one private response. No document bytes belong in LLM input or logs.
- Assign deterministic missing paragraph identities only in the editor package,
  leaving normal no-op downloads and originals byte-identical. Map each native
  paragraph to its saved logical block and UTF-16 interval, including exported
  partial-paragraph partitions. Reject ambiguous or mismatched maps; never
  identify a selection by searching for its text.
- A native save reprojects the admitted full package, keeps an independent ZIP
  part delta against its immutable baseline, and rebases once when binary assets
  change. A restored or duplicated snapshot retains its own baseline and delta.
  Assemble and validate packages outside database scopes; commit under the
  existing account fence and receipt authority.
- Acknowledging one's own native save must update anchors without reloading the
  editor or clearing Undo. External adoption replaces its package explicitly.
  View zoom and panel changes never create a saved revision.
