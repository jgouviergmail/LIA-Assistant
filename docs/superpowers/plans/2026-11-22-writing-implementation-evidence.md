# Writing workspace implementation evidence

## Lot 0 · navigation baseline

Chromium ran the five hermetic mobile navigation scenarios against the Docker web frontend. The original count assertions saw ten entries where they expected eight and nine where they expected seven. The new assertions read the visible menu roles and the expected labels in order, including operator policy. All five passed after the baseline repair. Desktop logo and mobile sticky behavior remain exercised by the same suite.

## Lot 1 · DOCX engine qualification

Selected the existing `python-docx` and `lxml` dependencies for a local, package-preserving OOXML adapter with a bounded editing surface. The installed and locked versions in the qualification were `python-docx 1.2.0` (MIT) and `lxml 6.1.3` (BSD-3-Clause). The .NET Open XML SDK 3.3.0 (MIT) served as an independent validator in a scratch directory. The runtime acquires no new service or license. [Python license](https://github.com/python-openxml/python-docx/blob/v1.2.0/LICENSE), [XML license](https://github.com/lxml/lxml/blob/lxml-6.1.3/LICENSE.txt), [validator license](https://github.com/dotnet/Open-XML-SDK/blob/v3.3.0/LICENSE), [Word validation API](https://learn.microsoft.com/en-us/office/open-xml/word/how-to-validate-a-word-processing-document).

SuperDoc's engine has its own agreement. EigenPal puts the review and automated editing APIs in Pro packages. Neither was installed. The existing document generation corpus and a synthetic file with separate comment, revision, formatting, header and table markers provided independent evidence. [SuperDoc engine license](https://docs.superdoc.dev/resources/docx-engine-license/), [EigenPal package matrix](https://github.com/eigenpal/docx-editor).

| Operation | Evidence and qualification |
| --- | --- |
| Read generated Word documents | The installed library reopened all eight files in the synthetic native corpus. Its plain-text view omits some Office constructs. |
| Edit a body run | A targeted XML change kept the run formatting and all 18 non-main-part payloads byte for byte. The existing comment anchor, table and native revisions remained in the main part. |
| Open native changes | The independent Open XML validator reported zero defects on the original, edited and tracked files. It read one existing insertion/deletion pair and two pairs in the tracked candidate. |
| Edit arbitrary Office objects | Scope requires a separate interoperability proof. The adapter preserves unsupported objects and protects their source. |
| Desktop Word rendering and its review UI | Word for Windows opened `qualified-product-tracked.docx` in compatibility mode after an interactive open. The review pane in **All Markup** showed five entries. It attributed the deletion of `mixed` and insertion of `precise` to LIA, and listed the original insertion, deletion and comment under their original authors. The header, heading, mixed formatting and table cells were visible. |

The integrated adapter produced two further files from the synthetic marked original. The independent validator reported zero errors on `qualified-product-clean.docx` and `qualified-product-tracked.docx`. It found the original insertion/deletion pair on the editorial copy and that pair plus the LIA revision on the tracked copy. The interface labels those original marks and stops external publication while the Word review is unresolved. The Word review-pane check used the synthetic tracked copy. DOCX activation is an explicit operator choice while representative documents and physical devices still need qualification.

## Lots 2 to 8 · local review findings

| Lot | Failure mode exercised and resulting authority |
| --- | --- |
| 2 | PostgreSQL resolves simultaneous saves at one acknowledged head. Replaying a committed command returns the pinned revision. The account owns encrypted content and originals. Provenance and reservations follow the applicable lifecycle when a document is deleted. The full migration chain replayed on a disposable PostgreSQL instance. The new head downgraded to its predecessor and upgraded to the same schema. |
| 3 | Browser tests keep the user's in-memory draft and focus after an independent write. The autosave retry keeps an ambiguous command id and replaces a definitively refused command with the corrected source. The literal find operation and Markdown section navigation share UTF-16 positions. |
| 4 | Package preservation uses the validated, bounded parser. Protected structural spans stay locked at the application boundary. The Word gate inventories revisions across parts, including a synthetic header, and authenticates generated-file imports with the same ownership check as the gallery. |
| 5 | A proposal on one of two identical substrings changes only the captured range. Unicode split boundaries, altered source, adjacent edits near protected phrases and stale heads are checked separately. An acceptance adds a revision. A restore also adds a revision. |
| 6 | A paid dispatch has one receipt, one reservation and one deadline from the model slot. Unknown provider outcomes and user withdrawal never authorize an additional attempt. Deleting a draft preserves that day's reservation. Accounting follows the shared token tracker and the decision and consultation registers. |
| 7 | Tests exercise the selected knowledge scope and absence of egress without explicit permission. Bounded verification declares a partial reading. A rewrite that cannot fit its submitted scope is refused. Protected phrases keep overlapping operations in review-note mode. |
| 8 | Frozen revisions drive downloads and copies. Tests probe an acknowledgement loss, RAG processing status, and a OneDrive create-only session with credential-free PUT. Provider delivery and billing were assessed with controlled responses. |

## Lot 9 · verification boundaries

The final isolated browser matrix passed 54 cases on Chromium, Firefox and WebKit. It covered mobile navigation, autosave correction and conflict recovery, proposal acceptance after retouching, revision-specific publication with knowledge indexing, the Word publication block for original marks, and generated-file gallery behavior. A refused import now retains keyboard focus so the next activation can open the draft. Chromium reproduced the focus loss with a natively disabled control before the change. All three browsers passed after the action adopted the existing loading button. An earlier development server produced a corrupt generated prerender manifest. All 28 independently checked source JSON files were valid, and a fresh isolated container restored the dashboard routes. Browser runs used mocked API traffic. Physical mobile input and real provider delivery require separate qualification.

The document audit supports an unstaged preview. The linked new ADR and domain document are found by `task lint:docs:preview`. The regular index-only guard requires those files to be present in the index. This work did not change the shared Git index.

### Repository verification

| Control | Measured result |
| --- | --- |
| Backend feature, real PostgreSQL and Redis, connector and guard suite | 229 passed, two skipped for capabilities deliberately off in the demonstrator. A later targeted replay passed 78 writing and OneDrive cases after the explicit collision classification change. |
| Full fast backend unit suite | 61,377 passed, 30 skipped, and three failures. The two index-only documentation checks match the unstaged preview finding above. The third was an e-mail linearity measurement on the concurrent run. All 11 cases in that measurement passed on its isolated replay. |
| Full backend integration sweep | `task test:backend:integration` ran all 7,225 selected cases. It reported 7,219 passed, including all nine Writing scenarios, and six failures. Five were Windows subprocess setup errors in the knowledge-space recovery tests. One was a timed-out lock observation in a conversation test. The only warning concerned Gemini's experimental token API. The independently executed second collection passed its selected test, with two POSIX-only tests skipped on Windows. |
| Backend static checks | `task lint:backend` passed. Ruff and Black checked the repository. MyPy reported no errors in the source tree or the typed test cohort. Separate strict analysis checked 35 writing and adjacent files, including the new tests. |
| Windows integration replay | 17 passed on an independent PostgreSQL and Redis pair, including five knowledge-space crash recovery scenarios, three conversation creation scenarios and nine Writing scenarios. The crash recovery module opts in to the existing subprocess-capable Windows loop after reproducing five `NotImplementedError` failures with the selector loop. A disposable PostgreSQL probe reproduced an observer that kept reporting zero waiters when both contenders were blocked. The conversation test now makes each observation in autocommit so a late contender is visible on the next read. |
| Frontend static checks | `task lint:frontend` passed, including the accessibility, complexity and double-assertion ratchets, the world catalogue check and a non-incremental TypeScript check. The dedicated Playwright package also passed its type check with the shared typed Writing capability fixture. |
| Frontend feature and guards | The final targeted Vitest command passed all 129 cases. It included the gallery, navigation order, capability availability, translated and accessible control names, Markdown offsets, and Tailwind source coverage. The scoped ESLint complexity check passed at a ceiling of 14 after decomposing the state, controls and read models. |
| Generated-file gallery | 41 passed with the signed-in test context. The new cases exercised format availability, retry with the same request identity, and suppression of a late redirect after switching accounts. The measured import hook passed its new scoped coverage thresholds. |
| Full frontend coverage | `task test:frontend:coverage` exited successfully with 23,767 tests in 1,738 files. The measurement was 88.04% statements, 82.28% branches, 85.56% functions and 89.45% lines. All configured floors held, including the new import coverage floor. |
| Cross-cutting gates | Backend complexity and import-cycle ratchets passed at their existing ceilings. The six locales passed key parity. `task test:markers` collected 69,797 cases and found no new cases excluded from all jobs. `task mobile:test` passed all 15 native-shell contract cases. |
| Documentation | `task lint:docs:preview` passed. It reported zero drifting facts and current living maps in all six languages. |

## History integrity and selection formatting · 2026-11-23

The reported restoration defect was reproduced at the presentation boundary: historical comparisons used the mutable head as their After value. Each comparison now fetches its own selected revision and immediate predecessor and rejects a response carrying another revision number. PostgreSQL tests retain every earlier snapshot after restoration and reopen the same historical pair. Exactly one comparison is expanded directly below its dated row.

The append boundary checks content equality under the existing writer fence. Unchanged saves, restores and accepted proposals preserve the head and its stored bytes. Archive/unarchive retains its internal concurrency receipt but leaves the editorial history and its exact aggregate. Title, protection and formatting-only edits remain inspectable. No existing revision is rewritten or purged.

Typing checkpoints wait for five seconds of inactivity, with a thirty-second maximum during continuous input. An explicit save, changing workspace tabs, backgrounding the page or following an internal link also flushes the draft. Internal links wait for the acknowledgement; a refused save keeps the editor and its draft. A native unload uses the unsaved-change warning. Browser Back/Forward and operating-system termination are not claimed as durable-save guarantees.

The toolbar uses the application icon facade and conventional formatting geometry in every declared icon style. Character styles use disjoint UTF-16 ranges; paragraph alignment, headings, numbering and spacing remain separate. Browser tests exercise selection, keyboard emphasis, font size, typing, undo/redo, reflow and delayed navigation on all three engines. The inspected mobile capture shows the toolbar without horizontal overflow. Physical mobile keyboards were not exercised in this pass.

### Adversarial export findings

- Explicit RGB colors must remove inherited theme-color attributes; otherwise Word keeps the theme color. The regression test failed before the fix.
- Applying a style across a deletion containing tabs or line breaks initially erased deleted words and shifted surviving styles. A failing native tracked-file test established the defect. The visible-text reader now excludes deleted and moved-from controls; the deletion remains intact.
- Reopening through `python-docx` accepted three invalid property orders. The independent Open XML SDK rejected the combined-style fixture. A single ordered property inserter now preserves surrounding properties while respecting the schema. Original, clean and tracked synthetic documents all validate with zero errors; the tracked fixture retains its native deletion. This pass did not repeat the desktop Word visual qualification recorded above.
- Omitted formatting values and API-emitted nulls originally made an acknowledged save look dirty. A failing hook test reproduced repeated saving. Normalized comparisons and merged adjacent equivalent style spans eliminate this source of redundant revisions.
- The additional frontend files reached the Tailwind dependency ceiling. The threshold was not raised. The scan now excludes the type-contract directory; an independent before/after compilation measured 2,500 versus 2,454 dependencies and byte-identical CSS (774,273 characters). The source-scope guard enforces that exclusion.
- The final export review also replaced repeated span scans with binary searches over the validated sorted intervals. A paragraph at the character limit, with dense formatting across fragmented original runs, retains every unformatted gap and its original italic style.

### Current verification

Fresh commands, counts and remaining shared-tree gate failures are recorded below; the earlier lot evidence is retained as historical evidence rather than relabelled as current.

| Command or probe | Result |
| --- | --- |
| Writing unit tests and `test_writing_document_lifecycle.py` on disposable PostgreSQL/Redis | 46 passed, exit 0. Includes immutable ancestors, no-op restoration/acceptance, native range formatting, Unicode boundaries and Office property ordering. |
| Remaining Writing integration modules (review authority, exports, admission, usage and generated imports) | Nine passed, exit 0. The final native-formatting replay passed all 40 unit cases after adding the dense-range case; combined current coverage is 56 Writing cases. |
| `task test:frontend --` Writing components, draft/navigation hooks, writing utilities, icon catalogue, Tailwind scope and chat-layout guards | 1,879 passed in eleven files on the final replay, exit 0. |
| `task test:frontend:coverage --` writing utilities with the accepted-edit/formatting include set | 24 passed, exit 0; 96.98% statements, 93.61% branches, 96.66% functions, 100% lines. The scoped floors were raised with the required margin and the command passed again. |
| Independent Open XML SDK validator | Zero errors for the original, clean and tracked combined-formatting fixtures. |
| Production browser build | Frozen dependency installation and isolated Next.js production build passed. Mocked API traffic exercises the real compiled frontend. |
| Playwright `smoke/writing.spec.ts`, isolated production server, Chromium/Firefox/WebKit | 48 passed, exit 0. The final CSS source-scan adjustment produces the identical stylesheet; no browser implementation changed after the qualified build. |
| `task lint:backend` | Passed: repository Ruff/Black, MyPy over 4,617 source files and the 223-file strict test cohort. The two changed backend test files also pass a separate strict MyPy invocation. |
| `task lint:frontend`, dedicated E2E TypeScript check and scoped complexity check | Passed, including the cold application type check and all existing frontend ratchets. |
| `task lint:cc`, `task lint:cycles`, `task lint:i18n`, `task lint:docs:preview` | Passed at the existing baselines; no complexity, cycle, scan-count or coverage floor was weakened. |

The full fast backend sweep reported 61,392 passed, 31 skipped and five failures. Two documentation guards cannot see the new Writing files until they enter the Git index; the unstaged documentation preview passes. The other failures concern the concurrent weather-alert route census, deployment fixture packaging, and a Git subprocess configuration environment. The shared index and unrelated changes were preserved.

The first full frontend coverage sweep reported 23,793 passed and three failures: the unrelated proactive-alert availability test, plus the icon-facade and component failures observed while the new catalogue was being generated. The latter two pass in the fresh targeted suite. This failed sweep does not establish a passing global coverage gate.

The second full frontend sweep reported 23,841 passed and five failures. Four concerned the Tailwind dependency ceiling and the chat-layout guard's parsing of the first exclusion spelling. The final exclusion uses the directory spelling instead of a trailing glob: fresh replay passes all scope and chat-layout cases, with byte-identical CSS. Only the proactive-alert availability assertion still fails on that replay (13 passed, one failed). The full repository is therefore not declared green. Temporary proof and disposable Redis containers were removed after their final tests; the shared development services were left running.

### Selection and toolbar qualification, 2026-11-23

The Word regression fixture selects the middle word of a single original paragraph. Microsoft Word opened the saved fixture read-only and reported three paragraphs. The middle paragraph had outline level 2, centered alignment and one-and-a-half line spacing. Both surrounding paragraphs retained body outline level and left alignment. The native package tests also cover inherited character properties, section-local numbering, tracked insertions across style boundaries in a table cell and preservation of a leading page break.

The PostgreSQL lifecycle tests reload the selected paragraph properties after commit, replay the same formatting without adding a revision, restore the original and read the styled ancestor back. The browser journeys check the saved range and preview, keyboard selection, reusable palette colors, the save icon on the Content row and switching between active and archived documents. The layout test measures two formatting rows at 1024, 1280 and 1440 CSS pixels and checks viewport containment at 320 and 390 pixels.

The focused runs passed 45 backend unit tests, 16 database integration tests, 50 frontend unit tests and all 18 Chromium writing journeys. Selection and palette interactions also passed in Firefox and WebKit. The full frontend suite passed 23,847 tests and failed the proactive-alert availability test. Eight of the eleven full backend suite failures passed on replay. The remaining three concerned the demo weather route and two documentation checks against the Git index. The documentation checks that include working-tree files passed.

### Continuous Word editing and imported layout

The browser journey spans original paragraphs 20 and 21, checks the exact scope sent for assistance, applies character formatting and reopens the saved selection. A retained Office package supplies display properties to both the editor and the preview, independently of immutable revision content. The parser tests cover inherited paragraph and character styles, direct overrides, list depth and a restarted numbering instance.

The imported document used for local visual qualification had 123 paragraphs, 18 headings and 93 list items, including 60 nested items. Its retained original matched the supplied file by SHA-256. On the opening passage, desktop Word measured 33 points between the first two titles, 42 points from the second title to the list and 13.5 points between successive list rows. The editor and preview in Docker Chrome measured 44.06, 56.13 and 18 CSS pixels respectively at 96 CSS pixels per inch. The browser journey also verifies that the editable text contains no list marker and that a trailing soft break occupies its own line in both views.

The focused runs passed 48 API unit tests, 16 tests with disposable PostgreSQL and Redis, 34 frontend unit tests, and 57 browser journeys across Chromium, Firefox and WebKit. The browser measurements above used the existing document on the Docker development server.

### Deployment limits and editorial prompts, 2026-11-23

Document and synthesis capacity now reads `WRITING_MAX_TEXT_CHARS`; ordinary review comments read `WRITING_MAX_REVIEW_NOTE_CHARS`. Both accept zero to remove their character ceiling. The environment files and their templates expose the settings. Request and native model schemas publish positive bounds and omit the corresponding bound at zero. Retained revisions and proposal payloads remain readable when an operator lowers a write ceiling. Selection coordinates and Word downloads no longer inherit the former document character constant.

The editorial prompt combines common rules with the requested operation's guidance alone. It receives authoritative Unicode selection coordinates, distinguishes insertion from replacement, preserves factual qualifications and Word block authority, and separates passage coverage from supplementary-context and evidence coverage. Summaries receive the complete requested passage in one call or fail before dispatch. Missing, unknown, duplicated and empty operation guidance refuses startup.

| Verification on the final code | Result |
| --- | --- |
| Writing unit tests, environment parity, native response schemas and prompt contracts | 604 passed, exit 0. Includes isolated boots with positive and zero character limits, retained content, user retouches, Unicode scopes and invalid editorial registries. |
| `task test:backend:unit:fast` | 61,427 passed, 30 skipped, exit 0. The completion run used stable source files and an isolated Git subprocess configuration. |
| Writing integration suite on disposable PostgreSQL and Redis | 22 passed, exit 0. Includes reads after lowering a ceiling and successful writing after setting it to zero. |
| `task lint` | Exit 0, including repository formatting, strict backend types, frontend ratchets, a cold TypeScript check, configuration hygiene and documentation checks. No baseline was weakened. |
| Additional strict typing for the changed Writing test modules | Three modules passed, exit 0. |
| Docker development runtime | The API loaded both character ceilings at zero and the configured token defaults. Its HTTPS health endpoint returned 200; Alembic reported the Writing token-budget migration at head. |

The negative boot matrix and the editorial-registry fixtures were observed failing before their implementation and passing afterward. Provider response qualification used the native schema boundary with controlled replies; no paid provider generation was needed for this verification.

### Production build contract regression, 2026-11-23

The reported production log failed in the TypeScript phase, at the two navigation
test fixtures. The draft save operation now returns its acknowledged snapshot for
native insertions. Navigation consumes only its completion and the independently
acknowledged draft state. Its narrower callback contract therefore accepts an
unused result. The fixtures incorrectly continued to declare the complete draft's
save type while supplying callbacks returning no value.

A cold `pnpm exec tsc --noEmit --incremental false` reproduced both `TS2322`
errors. The fixtures now derive their input type directly from
`Parameters<typeof useWritingNavigation>[0]`, keeping their doubles subject to the
actual consumer contract. No cast, ignored diagnostic, excluded test or relaxed
compiler setting was added. The targeted navigation, draft and insertion suites
passed all ten cases; formatting checks passed too. The repeated cold TypeScript
check exited successfully. A fresh build through `apps/web/Dockerfile.prod`,
including its frozen dependency installation, Next.js compilation, TypeScript
phase and standalone runtime assembly, exited successfully on local amd64. The
built image answered HTTP 200 on the login route in a disposable container with
network access disabled. The production arm64 deployment was not relaunched.
The documentation preview also passed without staging any files. The complete
`task lint:frontend` gate passed, including the installed lockfile check, ESLint,
all existing ratchets and a further non-incremental TypeScript check. No baseline
was weakened. Temporary runtime containers were stopped; the development services
and production deployment were left to their existing owners.

### Native paginated editing and persistent tools, 2026-11-23

The native editor replaces the lossy paragraph-only editing surface for new native
responses. The retained legacy projection still serves historical comparisons and
older clients. The supplied complex Word file was qualified independently: its
bookmarked body paragraph could be edited without dropping either table, Word
fields, comments or drawing relationships. A no-edit export retained body text and
the same pre-existing Open XML uniqueness finding. Native wrapping and image
anchoring remain Word properties, rather than being converted to inline pictures.
This establishes supported-document preservation, not Word-identical pagination.

The application uses the engine's public API and an unmodified, self-hosted runtime.
Its integrity manifest is verified before copying workers, modules, fonts and
licence notices. Telemetry is disabled. The production build's external-module
boundary uses Webpack explicitly. The SDK's AGPL wrapper is compatible with LIA's
AGPL licence. The separately licensed engine is proprietary: the user's approval
to evaluate it does not establish third-party redistribution rights. Section 3.1(d)
of the [vendor licence](https://docs.superdoc.dev/resources/docx-engine-license/)
requires clarification before public Docker distribution. No deployment, push or
public image publication was performed.

Native saves reuse owner fences, exact-head checks, storage budgets and command
receipts. ZIP validation, raster checks, semantic comparison and reconstruction
run outside SQL transactions. Text-only checkpoints retain independent changed-part
deltas against an immutable baseline. New binary assets create one new baseline;
subsequent text checkpoints do not duplicate unchanged pictures. Original imports,
historical exports, restored revisions and duplicates retain their own source.
No database table or model-spend path was added.

Adversarial review found and covered case-insensitive duplicate paragraph IDs,
zero IDs, stale editor callbacks, adoption during a pending export, saving before
an asynchronous formatting command finishes, and a refused upload being retried
after the user corrects it. A known 415 refusal now allows a fresh package and
command identity, while a lost acknowledgement still retries the identical
package and identity. Native autosaves use the existing global HTTP flood guard;
they do not consume the separate creation/import allowance.

Desktop tools sit flush below the measured header. Mobile panels sit below the
header and retain their live contents. A new failing reselection test reproduced
the unwanted outside-click dismissal before its removal. Selection and scrolling
now leave the panel open; close, toggle, Escape or selecting another panel dismiss
it. Fit, percentage zoom, Ctrl+wheel and pinch are local view state. Normal wheel
and one-finger gestures retain scrolling. An acknowledged save retains the native
editor and Undo stack. Restoration is an explicit external adoption.

| Verification | Measured result |
| --- | --- |
| Writing unit cohort with the real token vocabulary cache | The final cohort passed all 93 cases, including native admission and nonzero signed-range Word paragraph identities. |
| Complete Writing integration cohort on disposable PostgreSQL/Redis | 26 passed. The subsequently expanded native module passed all three scenarios, including a real raster baseline, no-op after rebasing, restored historical exports and duplication. |
| Native frontend rules, draft retry and persistent-panel tests | 33 passed in eight files. The measured six-module scope reached 98.07% statements, 92.36% branches and 100% functions/lines. New scoped floors of 96/90/98/98 passed without changing any existing floor. |
| Complete frontend coverage suite | 24,058 tests passed in 1,756 files. Measured coverage was 87.41% statements, 81.55% branches, 84.94% functions and 88.88% lines; every configured global and scoped floor held. The final selection/draft replay passed 11 cases and the persistent-tool replay passed three cases. |
| Native HTTP fixture | Nine tests passed, including exact binary bytes, explicit PUT admission, dynamic acknowledgement, malformed/oversized bodies, quarantine and interrupted-reader cleanup. |
| Frozen no-cache `apps/web/Dockerfile.prod` build | Passed through compilation, cold TypeScript, page generation and standalone assembly. Vendor CSS emitted optimisation warnings for custom highlight selectors; the engine was not modified or its diagnostics suppressed. |
| Production runtime with `--network none` | Login, engine entry, document worker, integrity manifest and proprietary licence all returned HTTP 200. No backend or paid model was needed. |
| Backend static checks | Ruff, Black and strict MyPy passed, including 4,635 source files and the established 223-file test cohort on that snapshot. |
| Final frontend static gate | `task lint:frontend` exited 0: all 72 direct dependencies matched the lockfile, ESLint and every existing ratchet passed, followed by non-incremental TypeScript. |
| Full fast backend sweeps | The first sweep reported 61,767 passed, 31 skipped and four failures; three checks passed on isolated replay after removing the broken inherited Git subprocess configuration and rechecking the derived counts. The final repeat completed with two failures: the unchanged-index documentation guard and a source-census CWD comparison. The latter passed an unchanged isolated replay. The index-based guard remains red because the user explicitly retained the index; the working-tree preview passes. No Writing test failed in either full sweep. |
| Working-tree documentation preview | Passed: no living broken link, no drifting quoted fact, current maps in six languages and no new French document. |

Browser qualification receives actual multipart bytes on an owned loopback HTTP
socket. WebKit's Playwright request-body projection omits file contents and cannot
serve as the upload oracle. Firefox also removes files from constructed untrusted
clipboard events; the controlled paste fixture supplies the native event payload
and asserts that the real application handler accepts it. Its export is then
inspected independently as OOXML. These are test-transport distinctions, not
application fallbacks. A single real keystroke verifies Undo without assuming that
different engines group a slow multi-key sequence into one history operation.

The production-image browser cohorts passed native editing/Undo/zoom and mobile
panel persistence on all three engines, selection formatting and native
table/image/paste/orientation on all three engines, immutable restoration on all
three engines, and exact native selection delivery to LIA with an explicit
whole-document alternative on all three engines. Desktop/mobile tool reachability
and draft retention also passed in the three-engine matrix. Chromium's real
multi-touch input protocol verified one-finger scrolling, paper pinch, unchanged
browser scale and no saved revision. These are distinct recorded cohorts, not a
claim that the earlier failing combined flows passed unchanged. The long combined
format/insert flow was separated into independent focus-owned journeys, keeping
its OOXML preservation assertions.

A final large-document review reproduced quadratic selection projection with
20,300 identity reads for 200 paragraphs. The projection now builds one identity
map. Its regression test bounds the same operation to at most 800 identity reads,
without a wall-clock threshold. The same exact-range assertions still pass.

The final synthetic source and tracked-revision fixture both passed independent
Open XML schema validation without errors. That check exposed an invalid
paragraph-property order in the test fixture and unsigned-range paragraph IDs in
the application's missing-ID generator. The fixture now follows the schema. A
new regression test failed before the generator correction and passed afterward;
existing imported identities and original bytes remain retained. A newly typed
native paragraph was saved and then addressed by LIA's exact captured range in
all three browser engines, without replacing the editor. All three actual
exported packages passed the independent Open XML validator without errors.

The follow-up presentation changes keep the complete paper/editing layer
centered, retain its leading edge when zoom requires horizontal scrolling, give
the native caret a visible minimum width and add internal spacing above desktop
controls. Browser measurements located the paper's center within a fraction of
a pixel of its window's center. Direct mouse placement followed by a keystroke
still edits the expected first character; the test does not reposition the caret
with a keyboard shortcut to conceal a hit-testing error.

The final valid-source browser cohort passed eight of nine journeys initially;
the WebKit editing/Undo/zoom/mobile journey reached its total timeout during a
settling wait. Its unchanged isolated replay passed, including the pointer,
export, Undo, no-extra-revision, mobile-panel and accessibility assertions. The
four updated legacy mobile journeys also passed on all three engines (12
cases). E2E TypeScript and presentation-file formatting checks passed. Only the
owned proof servers were stopped; shared development services were retained.

Physical iPhone/Android keyboards, VoiceOver/NVDA and arbitrary unsupported Office
structures were not qualified by browser emulation. Native input operations call
no model; existing assistance quotas, accounting and reviewed publication remain
authoritative.

### Mobile formatting alignment, 2026-11-24

The retained desktop disclosure kept its border and inset after its summary was
hidden in the mobile panel. The browser regression reproduced a 13 px offset
between the panel heading and both formatting rows. The mobile presentation now
removes that redundant frame and inset while retaining the same live controls.
All three browser engines passed alignment and overflow checks at 320, 390 and
606 px, plus the existing two-row desktop checks at 1024, 1280 and 1440 px. The
Writing frontend cohort passed 69 tests in 16 files, including retained panels
and selection formatting. E2E TypeScript and formatting checks passed.
ESLint on the changed component passed without warnings, including the strict
complexity rule; the cold application TypeScript check also exited 0. The full
`task lint` attempt stopped at the index-based documentation audit, which still
cannot see the files the user chose not to stage. The working-tree documentation
preview exited 0. No Git state or quality baseline was changed.
