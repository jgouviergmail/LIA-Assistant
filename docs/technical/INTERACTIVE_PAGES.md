# Interactive pages

A person asks LIA to make something they will use (a game, a quiz, a calculator, a small page) and
gets it running in the conversation, with its `.html` file below it and its source behind one
button. The decisions and their measures are in
[ADR-370](../architecture/ADR-370-A-Page-The-Model-Writes-Runs-In-The-Chat-In-The-Strictest-Frame.md);
this document is the map of the code.

## From a request to a running page

```mermaid
flowchart TD
    Q[Person's message] --> A[Query analyzer]
    A -->|make it| T[generate_interactive_page]
    A -->|show its code| C[Conversation: code in the answer]
    T --> B{Mode}
    B -->|create, revise| W[Writer: interactive_page slot]
    B -->|show, code| S[page_sources: the page this turn made, else the messages]
    D[A dataset, by its reference] -->|the host fills the data element| K
    W --> K[Checks: refusal_of]
    S --> F
    K --> X{Run, before it is shown}
    X -->|at fault, once| W
    X --> F[store_document: the .html file]
    X --> R[PAGE_APP registry item]
    S --> R
    R --> E[SSE registry_update]
    E --> M[Sentinel: lia-page-app]
    M --> P[PageAppWidget: sandboxed frame]
```

## Backend

| Module | Role |
|---|---|
| `domains/interactive_pages/document.py` | The policy, the frame runtime, the checks; `page_frame`, `page_file`, `refusal_of` |
| `core/map_tile_providers.py` | The map tile sources a page may load, and what each must be |
| `domains/interactive_pages/service.py` | `produce_page`: writes or fetches, checks, runs, files; `map_tile_sources`: the list the writer reads |
| `domains/interactive_pages/data_slot.py` | The data element a page built on a dataset reads, filled by the host |
| `domains/interactive_pages/page_run.py`, `run_check.py`, `figures.py` | The run of a written page, and what its views show of what it declares |
| `domains/interactive_pages/verdict.py`, `run_note.py` | The closed vocabulary of what a run finds, and what the writer is told of it |
| `infrastructure/browser/offline.py`, `framed_run.py` | A context that reaches nothing, lent by the browser pool, and the frame explored in it |
| `domains/interactive_pages/schemas.py` | `PageMode`, `PageContent`, `PageSource` |
| `domains/agents/interactive_page/page_sources.py` | Finds the page a mode works from: the last one the turn under way made, by its file, else the newest in the messages |
| `domains/agents/interactive_page/catalogue_manifests.py` | The wording shared by the manifest and the `@tool` schema |
| `domains/agents/interactive_page/page_data.py`, `run_said.py` | The dataset a call names, held to what a page carries; what the result says of the run |
| `domains/agents/tools/interactive_page_tools.py` | The tool: the capability, the inputs, honest failures |
| `domains/agents/nodes/react_context.py` | On a turn making a page, the loop reads no skill catalogue and is told to call the tool |
| `domains/agents/display/components/page_app_sentinel.py` | The empty sentinel the host writes |
| `domains/agents/data_registry/message_widgets.py` | Keeps the page with its message, recomposes it on read |
| `domains/shared/frame_policy.py` | A frame's policy, as a document prefix (pages and skills) |

The writer runs on the `interactive_page` slot: its model, output budget and timeout are set apart
from a document's in admin-llm-config. Its rate limit and step family are those of documents. Its
spend belongs to the turn (`SpendRoad.TURN`); `node_name` tells it apart in the ledger.

## Frontend

| Module | Role |
|---|---|
| `components/chat/PageAppWidget.tsx` | The frame, the poster, the code view, restart |
| `hooks/usePageFrameBridge.ts` | Hears three notifications from one frame, and nothing else |
| `lib/frame-height.ts` | The height a frame reports, bounded; shared with the skills' bridge |
| `lib/message-widgets.ts` | Marks a widget read back from history as `restored` |
| `lib/markdown-source.ts` | Keeps the lines of a `<pre>` through Markdown |
| `lib/remark-literal-html.ts` | A person's HTML stays words |

## The frame's contract

The payload of a `PAGE_APP` item: `title`, `html_content` (policy, runtime, page), `source_offset`
(where the page's own bytes start, ASCII before it) and `initial_view` (`page` or `code`).
The code view shows the source whole, the data of a page built on some included; past
`CodeBlock.COLOURED_MAX_CHARS` it is drawn without colours, which would freeze the tab.

The runtime posts `ui/notifications/size-changed` with `{height}`, `ui/notifications/error` with
`{message}` and `ui/notifications/blocked` with `{directive}`. The host accepts them from
`event.origin === 'null'` and from its own frame's window only, and bounds what it is told.

A refusal of the policy is silent in a browser: a blank where the page meant something. The
runtime tells the DIRECTIVE that refused, once each and never the address, and the widget reads it
as one of three kinds (`frame`, `image`, `resource`) to say it in the person's language.

`apps/api/tests/unit/domains/interactive_pages/page_frame_prefix.json` is the prefix the browser
journey runs, composed for the default map sources. `test_document.py` holds it equal to
`page_frame`: after a change to the policy, the runtime or the default sources, regenerate it from
`page_frame("").document` under `INTERACTIVE_PAGE_MAP_PROVIDERS_DEFAULT`.

## What a page may load: map tiles, and nothing else

A page holds everything it shows, with one exception: the tiles of a map, which no page can
carry. They load as images, from the sources `core/map_tile_providers.py` declares and
`INTERACTIVE_PAGE_MAP_PROVIDERS` allows.

```mermaid
flowchart LR
    S[INTERACTIVE_PAGE_MAP_PROVIDERS] --> T[core/map_tile_providers.py]
    T -->|origins| P[page_frame: img-src of the policy]
    T -->|name, pattern, zoom, credit| W[map_tile_sources: the writer's list]
    W --> G[The page draws its map]
    P --> G
```

- **One setting, two readers.** The policy and the writer's prompt are built from the same
  list, so a source the writer is told about loads, and no other does.
- **Keys, never hosts.** The setting names entries of the table. An unknown key refuses the
  settings, which a deployment validates before it switches.
- **Images only.** `img-src` gains the origins; `connect-src`, `frame-src` and `script-src` gain
  nothing. A page still makes no request of its own and embeds no document.
- **The page draws the map.** No library loads: the prompt carries the Web Mercator recipe, and
  a place is drawn only from coordinates the loop handed over in `source_data`.
- **An empty list** leaves the policy naming no host, and tells the writer that no tile loads.

A page that embeds another document (`iframe`, `frame`, `frameset`, `object`, `embed`) is refused
by `refusal_of` (`PageRefusal.EMBEDDED_DOCUMENT`): the policy would show a blank in its place.
Adding a source is one entry of the table, held by `tests/unit/core/test_map_tile_providers.py`
to what a policy and a prompt can read.

## A page built on data

A page that presents what documents give takes the reference of a dataset (`source_dataset`,
[WHOLE_DOCUMENTS.md](WHOLE_DOCUMENTS.md)). The writer is told the form of the data and writes one
element, `<script type="application/json" id="lia-data"></script>`; the host fills it, so no model
copies a value. A revision keeps the data the page carries, unless it names another dataset.

Beside it, the writer declares what its page shows, in `<script type="text/plain" id="lia-shows">`:
nothing for everything, `{field} {field=value}` for some fields of some records (the grammar of
`domains/shared/artefact_fields.py`), `part` for what its own code chooses or computes. The data is
bounded (`INTERACTIVE_PAGE_DATA_MAX_BYTES`), refused with its figures before any writer is paid,
and so is a page heavier than what a message keeps.

## A page is run before it is shown

A page that was just written runs once in the instance's browser: the chat's own frame, in a context
that reaches no network, each control pressed as a person would, a control that still brings
something new pressed again. The browser only presses and renders; the comparison is Python
(`run_check.py`), on the text the views DISPLAY: numbers by their value, texts without accents or
case, every number of one value in one view.

| What a run may find (`PageDefect`) | |
|---|---|
| `LOAD_FAULT`, `PRESS_FAULT` | a script failed, on load or under a control |
| `STUCK`, `LEFT`, `BLANK` | the page stops answering, leaves, or shows nothing |
| `BLOCKED` | the frame's policy refused what it tried to load |
| `UNKNOWN_FIELD`, `MISSING` | it declares what the data does not have, or does not display what it declares |
| `OVERFLOW` | it is wider than a phone's screen |

A page at fault goes back to its writer ONCE, with the facts and never the content; the better of the
two versions is shown. The verdict is said in every case, « not run » included, by the tool's result
(`run_said.py`): the model tells the person, who can ask for a revision. A run that reaches its
budget says what was established until then and claims nothing of the rest. Without a browser, the
page is shown as before and said unchecked.

A page that declares a `part` is held to nothing, and is still looked at to its end, each control
serving as the context of the others: which documents it shows whole, and which in part, is what its
result is told by ([WHOLE_DOCUMENTS.md](WHOLE_DOCUMENTS.md)). A part made of whole documents is said
so; pieces of documents, or figures the page computes, are said with nothing to vouch for them.

`interactive_page_runs_total`, `interactive_page_run_defects_total` and
`interactive_page_run_duration_seconds` feed the browser dashboard.

## Configuration

| Setting | Meaning |
|---|---|
| `INTERACTIVE_PAGE_ENABLED` | The deployment offers pages; the administrator's switch is `PlatformCapability.INTERACTIVE_PAGES` |
| `INTERACTIVE_PAGE_MAX_BYTES` | Ceiling of a page, published to the writer |
| `INTERACTIVE_PAGE_SOURCE_LOOKBACK_MESSAGES` | How far back a mode looks for a page |
| `INTERACTIVE_PAGE_DATA_MAX_BYTES` | Most data a page carries beside its code |
| `INTERACTIVE_PAGE_RUN_CHECK_ENABLED` | Whether a written page is run before it is shown |
| `INTERACTIVE_PAGE_RUN_CHECK_SECONDS` | The budget of one run |
| `BROWSER_OFFLINE_MAX_CONCURRENT_RUNS` | Contexts one worker lends at a time for such runs |
| `INTERACTIVE_PAGE_MAP_PROVIDERS` | Map tile sources a page may load, by key (comma-separated; empty for none) |

The writer's model is the **Interactive Page** entry of the LLM configuration, whose code default
is a document's. Its reasoning depth decides how long a person waits: at `high`, two models out of three spent 30,000 output tokens
on a page of 8,000.

## Checking a change

```bash
cd apps/api && .venv/Scripts/pytest tests/unit/domains/interactive_pages tests/unit/domains/agents/interactive_page tests/unit/core/test_map_tile_providers.py -v
cd apps/web && npx vitest run src/components/chat/__tests__/PageAppWidget.test.tsx
```

`apps/api/scripts/rag_bench/measure_page_runs.py` runs a table of pages with a planted fault in the
browser of an instance, and `test_page_run_real_browser.py` a part of it in CI.

The sandbox, the policy and the layout are the engine's own: `e2e/smoke/chat-page-app.spec.ts`
proves them in a real browser, on the production bundle (see `apps/web/e2e/README.md`).
