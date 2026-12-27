# Living maps

Three maps that explain LIA to someone who has never opened the code — and that
cannot silently stop being true.

| Map | What it answers |
|---|---|
| Functional map | What LIA does: every functional brick grouped in families, its role, its goal, what it relies on, what relies on it, and ten commented journeys (a request becoming an action, a ReAct question, LIA taking the initiative, a live voice session…). |
| Technical map | How LIA is built: ten layers from the screen to the database, each brick with its stack, its paths in this repository and its dependencies, and seven technical journeys (a chat message, a model call, a background job, a live session, a delivery, an incident…). |
| Decision history | Why LIA is the way it is: every architecture decision told in a few plain sentences, filed under one of twelve themes, grouped in chapters, placed among the releases, and linked to the bricks it shaped. |

They are published twice, from ONE set of data:

- **On the public site**, in the six languages of the site and in the one the
  reader chose: the "Maps" section of the site header opens `/maps`, the home of
  the section, then `/maps/functional`, `/maps/technical` and `/maps/history`
  (React components in `apps/web/src/components/maps/`, pages in
  `apps/web/src/app/[lng]/maps/`).
- **Here, as three self-contained French documents** —
  [functional-map.html](functional-map.html),
  [technical-map.html](technical-map.html) and
  [adr-history.html](adr-history.html) — offline presentation material that
  needs nothing but a browser.

Both are interactive (search, focus, animated journeys, filters, deep links such
as `#f.memory` on a map or `#adr-305` on the history) and follow the reader's
light or dark theme.

## Where the content lives

Everything is **generated or checked** from the data. Never edit an `.html` file
by hand. The data lives with the web application, because the web container
sees nothing else of the repository:

| Path | Holds |
|---|---|
| `apps/web/src/data/maps/functional.json` | The STRUCTURE of the functional map: families, bricks (icon, backend domains, screens, dependencies), journeys (the bricks they cross). |
| `apps/web/src/data/maps/technical.json` | The structure of the technical map: layers, bricks (repository paths, backend domains, infrastructure modules, dependencies), journeys. |
| `apps/web/src/data/maps/history.json` | The twelve themes, the chapters, and one entry per ADR (date, theme, the bricks it shaped). |
| `apps/web/src/data/maps/text/<map>.<lang>.json` | The WORDS, one file per map and language: names, roles, goals, stacks, journey steps, theme and chapter names, and each decision's title and plain summary. French (`fr`) is the source. |
| `apps/web/src/data/maps/facts.json` | GENERATED: the version, the release date and milestones, the counts (backend domains, infrastructure modules) and the file of every ADR — computed from the tree, never typed. |
| `templates/` | The French documents' skeleton, stylesheet, script, LIA mark and vendored Lucide icons (`icons.json`). |

`scripts/audit/doc_maps.py` checks the data against the tree, writes
`facts.json`, and renders the three French documents.

## Keeping them true

`task lint:docs` runs the same script as a gate, and fails when:

- an ADR file has no history entry, or an entry names neither a file nor, in
  `nofile`, the reason it has none;
- a backend domain (`apps/api/src/domains/*`) or an infrastructure module
  (`apps/api/src/infrastructure/*`) is claimed by no brick, or a brick claims one
  that no longer exists;
- a repository path a technical brick points at, or a screen a functional brick
  names, does not exist;
- a reference between bricks, families, layers, themes, chapters and journeys
  does not resolve, or an icon of the documents is not vendored, or is vendored
  without a shape;
- a unit of text is missing from one of the six languages, or names nothing in
  the structure;
- a translation is **stale**: every non-French unit carries `src`, the
  fingerprint of the French it translates, and a French sentence that changed no
  longer matches it;
- a translation is the French sentence copied as is;
- `facts.json` or a document is not exactly what the data renders;
- a data file is not byte for byte in the layout Prettier keeps (`dump_json`): a
  script that writes an entry with `json.dumps` passes every other check and reds
  `pnpm format:check`.

So the rule for every commit is short:

1. A new ADR gets its entry in `history.json` (date, theme, the bricks it
   shaped) and its words in the six `text/history.<lang>.json` — a title and two
   or three plain sentences, the French first.
2. A new backend domain or infrastructure module is claimed by the brick it
   belongs to (or a new brick, with its role and its dependencies, in the six
   languages).
3. Run `task docs:maps`: it puts every data file back in Prettier's layout, stamps
   the fingerprint of every unit translated for the first time, rewrites
   `facts.json` and the French documents. Commit everything.

When a French sentence changes, its translations become stale and the gate names
them. Translate them again, then accept them explicitly — a stale fingerprint is
never refreshed implicitly:

```bash
python scripts/audit/doc_maps.py --restamp history/entries/263 functional/bricks/f.memory
```

`task docs:maps` also re-vendors the documents' icons when the data names a new
one, or when one is held without a shape (`--refresh-icons`, which reads
`apps/web/node_modules`). A renamed icon is read from the file its alias names;
an icon the installed package does not yield is said, and nothing is written.
The site draws the same icon concepts through the account-style facade in
`components/maps/map-icons.tsx`, whose test fails on an icon it does not know.
`release:bump` and `release:sync-counts` run
`task docs:maps` themselves, because a release moves the version stamp and the
release milestones.

## The architecture plan

A fourth document stands on the maps: the whole system on one interactive page.
A global technical diagram, one sub-architecture per perimeter (the agent turn,
manifests and catalogue, semantics and ontology, tools, models, data, voice,
security, deployment…), the two brick maps, the doctrine with its doors in the
code, and inventories read from the repository (backend domains, infrastructure
modules, tables, services, scheduled jobs, decisions) — with search, journeys
played step by step, a detail panel, deep links and a light or dark theme.

The site serves it at
[`/architecture-plan.html`](https://lia.jeyswork.com/architecture-plan.html):
ONE self-contained French file, `apps/web/public/architecture-plan.html`,
**generated** — never edit it by hand.

| Path | Holds |
|---|---|
| `architecture/plan.json` | Written by hand: the page's title, the navigation, the doctrine (principles and doors), the CLAIMS — which sub-architecture answers for each package of the agents domain (`agentsPackages`), each entry of `core/` (`coreRules`, first matching pattern), each zone of the repository (`repoAreas`, closest path; `=…` declares a zone outside the running system), each domain folder no brick claims (`domainPlan`) — and the WORDS of what is generated (`words`): the column titles of each generated table, the sentence of each line of the coverage view, the word for a service every start runs. |
| `architecture/plans/<id>.json` | Written by hand, one sub-architecture each: its diagrams, its rules, the bricks of its perimeter, the generated tables it shows. |
| `architecture/page.html`, `plan.css`, `plan.js` | The page's skeleton, stylesheet and script. |
| `architecture/icons.json` | The Lucide icons the page draws, vendored like the maps' own: an icon already held keeps its shape. |
| `scripts/audit/architecture_plan.py` | The generator: it checks the plan against the repository, then writes the page. `architecture_claims.py` says who answers for what, `architecture_page.py` assembles the page. |
| `scripts/audit/architecture_measure.py` | Everything NOT written by hand: the inventories and the counts. It asks `architecture_readers.py` which files the repository holds and what a file declares, `architecture_code.py` what the server's code declares (routes, tables, manifests, scheduled jobs, startup steps…), and the repository's metric instrument (`measure_metric_coverage.py`) how many metrics the code defines; the bricks, journeys and decisions come from the living maps (`architecture_maps.py`). No word of the page lives in these modules. |
| `scripts/audit/architecture_plan_smoke.mjs`, `architecture_plan_layout.mjs` | The two checks of the generated page: every view under jsdom, every diagram in a real browser. |

**What counts as the repository.** Git decides, never a walk of the disk: the
files git tracks that are still there, plus the new files it does not ignore —
what a commit of the whole working tree would hold. A folder left behind with
nothing but caches, or a local folder an ignore rule hides, is not part of the
repository: it is not counted, a box that cites it is refused, and the measure
never opens it — nothing of a local, ignored file can reach the page. Python is
read by its syntax, never as text: a name in a comment or in a docstring declares
nothing.

### Updating it at a release

```bash
task docs:maps            # its bricks, journeys and decisions come from the maps
task docs:architecture    # check, regenerate, prove the page renders
```

Counts and inventories follow the repository by themselves. What needs a hand is
said by the run, which stops by name and **writes nothing** when:

- a plan file is not valid JSON, or one of its objects lacks a key the page
  draws it from (a box without its column, an arrow without an end);
- a box, a rule or a door cites a path, a symbol or a decision that no longer
  exists — a path git does not hold counts as gone;
- an arrow, a zone or a scenario names a box nobody drew;
- a brick of the living maps is drawn by no sub-architecture, or a technical
  brick is absent from the global diagram;
- a backend domain, an infrastructure module, a package of the agents domain, an
  entry of `core/` or a zone of the repository is claimed by nobody (a `HOLE`);
- a generated table of rows has no column titles in `words.tables`, or not one
  per column; a line of the coverage view has no sentence in `words.coverage`,
  or its sentence names a count nobody measures;
- a source could not be read exactly — a count is exact, or it does not exist. A
  registry filled in a way no reader follows, a scheduled job whose id is
  computed, a job the agenda does not label, a model slot the administration
  screen does not label, a list that comes back empty or a count of zero (its
  source moved), a file that is not valid Python (somebody is editing it), a
  source file that is gone: each is named, with the file. The function to adapt
  is then the one that names the source, in `architecture_measure.py` or
  `architecture_code.py`.

Each finding names the plan and the box at fault, or the thing nobody draws. A
new brick becomes a box (or joins the `bricks` of an existing box) in the
sub-architecture it belongs to, and on the global diagram when it is technical;
a new package, core entry or zone gets its claim in `plan.json`. Run the task
again until it writes. Its last step opens the page under jsdom and fails when a
view does not render what the data holds, when a control does not answer or when
the script raises.

After editing a **diagram**, measure it in a real browser — boxes that touch, an
arrow through a box, a label on a zone title are only seen laid out:

```bash
task docs:architecture:layout                                    # the generated file
task docs:architecture:layout -- https://localhost:3000/architecture-plan.html   # as a site serves it
```

It measures with and without the page's web fonts, because the text decides the
size of a box. Given an address, whatever the browser refuses (a content policy
that blocks the page's script) is a failure too.

Neither command is a commit gate: the counts move with every file added, so the
page is regenerated when a release is cut, not on every commit. The generator
needs git and the API's interpreter (the task uses it): the metric instrument it
asks reads YAML.

### Reading a plan file

A diagram is a grid, and the page lays it out itself.

- A **box** (`nodes`) has an `id`, a column `c` and a row `r` (fractions
  allowed), a title `t`, a subtitle `s`, an `icon`, an optional look `kind`
  (`ext`, `store`, `svc`, `hitl`, `accent`) and a short ordered list `lst`,
  shown inside it and in its detail. Its detail panel shows `d` (a paragraph),
  `out` (its exits as read in the code; without it, where its arrows lead),
  `path` (repository paths, checked), `adr` (decision numbers, checked) and the
  bricks of the living maps it stands for (`brick`, then `bricks`).
- An **arrow** (`edges`) goes from `a` to `b` (a box id, or `z:<zone id>`), may
  carry a label `l`, and takes layout hints: `k` (`dash`), `frm` / `to` (the side
  it leaves and enters: `t`, `r`, `b`, `l`), `fx` / `tx` (where along that side,
  from 0 to 1), `arc` (how far it bows), `lt` (where along it the label sits).
- A **zone** (`zones`) frames the boxes named in `nodes` under a title `t`;
  `outer` makes it a frame around other zones, `plan` turns its title into a
  link to a sub-architecture, `id` lets an arrow reach it.
- A **scenario** (`scenarios`) highlights one path: an `id`, a title `t`, the
  `nodes` it goes through, a `note`.
- The diagram takes a `title`, a `caption` and grid hints: `nw` (the width of a
  box), `gx` (the gap between two columns), `gy` (the pitch from one row to the
  next) and `top` (where the first row starts); `journeys` (`t` or `f`) plays
  the maps' technical or functional journeys on it.
- A **rule** (`rules`) states a constraint: a title `t`, a sentence `d`, the
  `door` in the code, its `file` and the symbols `sym` it must hold (both
  checked), its `adr`.
- `facts` pairs a measured count with its label; `tables` names a generated
  table by `key`; `bricks` lists the perimeter the sub-architecture answers for.

Text is typed plainly: the generator writes the French typography. No count is
written in prose — the page shows the measured one.
