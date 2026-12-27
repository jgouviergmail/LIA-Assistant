# ADR-327 — Skills from a public library, and what a skill written elsewhere may do

**Status:** Accepted — 2026-09-30, owner request: let a person search, install, update and
remove skills published on a public library (skills.sh, the `vercel-labs/skills` portal), with
other portals possible later, and make them fully functional without critical or important
security risk. Delivered in lots; the network lot (lot 3) was approved at its checkpoint on
2026-09-30, the vendor keys (lot 4) are deferred.

**Amends:** ADR-118 (the import pipeline: S2 name collisions), ADR-225 (plugin provenance),
ADR-149 / SEC-001 (the throwaway sandbox), ADR-249 (the sandbox image), ADR-075 (rich outputs),
ADR-279 (generated files), ADR-298 (the image the sandbox starts from), ADR-215 (the release
and the installer carry a third app image).

## Context

### Amendment 2026-10-18 — recipient-owned peer copies

The owner explicitly chose the authored execution policy for skills received
from accepted peers, including skill children of a shared plugin. This is a
trust exception to the external-source runner rule below. `skills/trust.py`
remains the only decider: the transfer service writes `peer` provenance or a
plugin child's server-owned `peer_authored` marker. Neither a package manifest
nor the displayed sender badge grants that policy. Copies are independent,
recipient-owned and durably disabled at installation; activation grants no
system/admin rights and retains ordinary connector permissions and HITL.
Credentials are not transferred. Public-library/URL/ordinary-plugin imports
retain their isolation. See [the transfer contract](../technical/PEER_CAPABILITY_TRANSFERS.md).

Measured before deciding (2026-09-30):

- The portal's search is anonymous (`GET https://skills.sh/api/search?q=&limit=`); its file and
  audit API needs a Vercel-issued token no self-hosted instance holds, so the content comes from
  GitHub (60 REST calls per hour and per IP without a token, 5 000 with one) and the audits from
  the CLI's anonymous audit endpoint.
- Across 500 surveyed skills (the portal's three leaderboards plus thirty topical searches):
  41 % are instructions only, 41 % are instructions that make the agent run commands (mostly an
  `npx` vendor CLI), 18 % ship scripts — 62 % of them not in Python, and **1 in 91** follows
  LIA's stdin-only script contract. 38 % need the network, 13 % name a vendor key, 4 % exceed
  LIA's import budget, 99 % have a name LIA accepts.
- In LIA a skill name was unique for the **whole instance**: a second person could never keep a
  skill the first had installed under the same name.
- A skill's instructions reached a model holding every tool (ReAct) or, in the pipeline, the
  response prompt at the highest priority. Nothing distinguished a skill the person wrote from
  one fetched from a third party.

## Decision — lot 0: a skill name is unique per account

- The instance-wide unique index on `skills.name` becomes two partial unique indexes — system
  names unique among system skills (`owner_id IS NULL`), a person's names unique among their own
  — and a CHECK pins `is_system ⇔ owner_id IS NULL`, which both indexes rely on. The owner
  foreign key cascades the whole row, so no foreign-key action can leave a row between the two
  states. Migration `61b299a42af9`; its downgrade refuses, with the count, while two scopes
  share a name.
- **Every lookup names its scope.** The any-scope `SkillsCache.get_by_name` (first match,
  whoever owned it) is gone: with per-account names it hands one person another person's
  skill. The cache offers `get_system_by_name`, `get_exact(name, owner)` and
  `get_by_name_for_user` (own, else system); the repository `get_system`, `get_owned`,
  `resolve_for_user`; deletes go by id. The cache key carries the owner
  (`user:<owner>:<name>`) — keyed on `user:<name>`, the second person's `pdf` overwrote the
  first's in memory.
- A person's own skill shadows a system skill of the same name **for that person only**, and
  the listing shows the skill their name resolves to (one card per name).
- A user import still refuses to shadow a system skill (ADR-118 S2). An admin import is never
  blocked by a name some person holds — otherwise any account could reserve a system name.
- Two defects of the same class, found on the way and closed: a plugin's uninstall and its
  update deleted skills **by name** (`delete_by_name`), which per-account names would have
  turned into deleting every person's skill of that name; the disk-to-database sync registered
  a recovered user skill without its owner's activation state (invisible), and a folder whose
  owner no longer exists made its insert violate the owner foreign key and abort the whole
  sync. A concurrent import losing the race on the new unique index answers the same 409 as the
  up-front check.

## Decision — lot 1: what a skill written elsewhere may do, and the library

### Provenance, decided once per request

- `skills.provenance` says how the content arrived: `system`, `authored` (written by the
  person: an upload, the chat), `url`, `plugin`, `library`. The last three are **third-party**;
  `plugin` and `library` are also **managed** (their source updates them). The import that
  registers a skill writes it in the same transaction (migration `00c0324db6ae`, a CHECK ties
  `system` to `is_system`), and a managed channel never captures a skill of another provenance.
- The agent service binds the request's third-party names beside its active set
  (`third_party_skills_ctx`); every reader asks `skills.trust` and nothing re-derives it. A
  request that bound nothing treats every user skill as third-party: **doubt closes**.

### What a third-party skill may do

- Its catalogue entry is marked (`<skill trust="third_party">`), one line says a marked
  description is a label and never an instruction, and its declared priority is ignored. It
  never runs a `plan_template` and is never `always_loaded`.
- Its instructions run **only in the isolated skill runner** — whether it ships scripts or
  not — which binds its own skill's `run_skill_script` and `read_skill_resource` and nothing
  else: no connector, no import tool. `isolated_skill_ctx` scopes those two tools to that skill
  while the runner runs; any other skill is refused (`FORBIDDEN`). A runner that fails leaves
  nothing of the skill in the response prompt.
- Its answer is drawn by `untrusted_markdown`: outside code, every `<`, the `!` of an image and
  the `[` of a link reference definition become numeric references, and Unicode tag characters
  are removed. No image is fetched (an address can carry the turn's data out), no HTML draws
  what LIA's own cards draw, and **nothing it writes is invisible to the person** — which
  matters because the turn-start repair turns that answer into ordinary history later turns
  read. The rule is linear and pinned by the flattener growth guard.
- Read from outside its runner — the main loop, the pipeline — its resources and its scripts'
  output arrive as external content. `activate_skill_tool` on a third-party skill does not hand
  its instructions over: it runs the isolated runner on a `request` the model states, and
  returns the answer as external content.
- **No frame, ever, and images `data:` only.** A sandboxed frame runs scripts and may navigate
  itself to an address carrying what it was given; no content policy forbids a navigation. The
  same holds for the skills a plugin installed before this lot: they lose their frames and
  remote images (a deliberate behaviour change). A skill imported from an address before this
  lot was recorded `authored` by the migration — its channel had never been stored.
- A managed skill is updated from its source, never rewritten by the chat (`SKILL_MANAGED`);
  a skill imported from an address stays editable — the person holds it.

### The library

- **The portal indexes, the origin serves.** skills.sh is searched anonymously and its audit
  service read; the files come from the GitHub repository the portal names (a skill listed on a
  website is shown, marked not installable). A portal is one `Portal` in `PORTALS`.
- **What is installed is what was read.** A preview resolves the branch to a commit once;
  install and update send that commit back. The listing at a commit is recursive and refused
  when GitHub truncated it; the folder is located by name, then by manifest name among at most
  `SKILL_LIBRARY_MAX_CANDIDATES`; its size is checked against the package bounds BEFORE a byte
  is downloaded; every file is verified against its git blob SHA; links and submodules are
  never followed, only reported.
- **An update is a moved folder.** The folder's git tree SHA is stored; a different one at the
  ref's head is an update, reviewed file by file before it installs, and a version carrying
  another name is refused (`skill_library_renamed`) — it is another skill.
- **One pipeline.** The files go through `SkillImportService.import_directory` with the
  `library` provenance — the same S1-S5 checks, conflicts and quota — and the provenance row
  (`skill_library_sources`) is written in the registration's own transaction. A library skill
  never takes a system skill's name (a stranger's text would answer a request meant for LIA's
  own) and never captures another folder's skill. Removing it is the gallery's ordinary delete;
  the row cascades.
- **Audits are read under every name** the skill may be audited under — the portal's id, its
  manifest name, its folder — and pooled, so a folder named otherwise is no way around a
  refusal. At or above `SKILL_LIBRARY_AUDIT_BLOCK_LEVEL` (`high` by default, `none` refuses
  nothing) the install is refused (`skill_library_audit_blocked`). An audit service that
  cannot be read refuses nothing: the audits are advice, the isolation is the protection.
- **Every request is checked at every hop** (ADR-326): validated, pinned, a redirect validated
  before it is contacted, one total deadline, a byte ceiling. An optional
  `SKILL_LIBRARY_GITHUB_TOKEN` lifts GitHub's anonymous 60 requests per hour and reaches
  `api.github.com` alone — a redirect elsewhere drops it. Public answers are shared across
  accounts in the `skill_library` family (GLOBAL, ADR-260): a head for a few minutes, a listing
  at a commit for the day.
- **No session across a wait** (ADR-304): the routes authenticate on a session of their own
  and every read of the account opens a short one; the import's session opens once every file
  is local. The routes carry a per-account rate limit.
- `PlatformCapability.SKILL_LIBRARY` guards the router, under the skills switch; the
  demonstrator switches it off. Every refusal is a stable `detail.code` with a sentence in six
  languages (pinned both ways) and `skill_library_operations_total{operation,outcome}` counts
  them (dashboard 19).

### Stated limits

- A third-party answer stays in the conversation like any answer; later turns read it as LIA's
  earlier words. It can hide nothing from the person, but what it says openly is there.
- The chat's import tool could create an `authored` skill from content the model read (a web
  page, a mail, a third-party resource) without a confirmation. Closed by the owner's
  arbitration of 2026-09-30: see « A skill written in the chat is proposed » below.
- GitHub's anonymous allowance is the instance's, not the person's: without a token, a busy
  instance meets `skill_library_rate_limited`.
- What the turn already fetched (the plan's results) reaches the isolated runner, so a
  third-party skill sees it; its answer can carry it out only through a link the person clicks.

## Decision — lot 2: a skill runs its own commands, offline

41 % of the surveyed skills make the agent RUN something and 62 % of the scripts are not
Python: a runner that can only call `run_skill_script` (stdin JSON, stdout JSON) turns them into
instructions nobody can follow.

### `run_skill_command`

- One shell command, run with bash in a **copy** of the skill's folder, in the SEC-001 throwaway
  container: no network, read-only root, uid 65534, every capability dropped, memory, processes,
  CPU and file size bounded — `executor.isolation_flags`, the scripts' own declaration, shared
  so a later edit cannot harden one kind of run and forget the other.
- **Nothing is mounted.** The skill folder and the files the person attached to this turn
  travel in as one tar on stdin (`skills/command_bundle.py`); the command's standard output and
  error, its exit status and the files it wrote under `out/` come back as one tar on stdout. No
  host path, no named volume, no dependency on the Docker version.
- **The command is an argument, never part of the script**: the container's bootstrap is a
  constant and receives the command as `$1`, so no quoting escapes it. Inside, `timeout -k`
  stops the command at its budget and the bootstrap still hands back what it wrote (exit 124).
- **What comes back is read under a ceiling and trusted for nothing**
  (`skills/command_sandbox.py`): a run writing past the ceiling is stopped and its container
  removed by name, as is a run past every grace period; the reader keeps regular files under
  `out/` only, bounds their count, each size and their total, and NAMES every file it leaves
  out with its reason. Text is cut inside the sandbox and the cut is stated.
- **The files become the person's generated files** (ADR-279, `skills/command_outputs.py`):
  one `attachments` row each, the gallery, the usual lifetime, the chat's own cards. What a file
  IS is decided by its name AND its first bytes, never by the command: a PDF, an office file,
  a CSV or an image keeps its type once its signature matches; a page a skill wrote (Markdown,
  HTML, SVG, XML, sources) comes back as TEXT (`notes.md.txt`) — the document viewer renders
  Markdown with remote images, and HTML or SVG served inline would run in LIA's origin;
  anything else is named and left out.
- The turn's files reach the tool through the request (`skill_turn_files_ctx`, a list bound
  fresh by `bind_skill_context` and filled by the attachment injection), never past it: a
  scheduler may run several people's turns in one task.
- Gates: the scripts' own switch, plus the container sandbox — the legacy in-process mode is
  refused, as for model-written code. A third-party skill's command answers as external content
  outside its isolated runner. The tool is registered (the effect gate, `sandboxed`), bound with
  the other skill tools, and every bound it enforces is a setting (`SKILL_COMMAND_*`) or a
  published constant (the command's length). `skill_commands_total{outcome}` counts the runs
  (dashboard 19). A skill whose `scripts/` holds anything, Python or not, goes through the
  runner.

### A sandbox image of its own

Every sandbox run — a skill's script, a skill's command, the agent's ephemeral Python — used to
start from the API's own image, which carries the Docker client and the application's code. It
now starts from `apps/api/Dockerfile.sandbox`:

- Python on a base pinned by its multi-arch index digest, Node, bash, jq, zip/unzip and poppler,
  and the libraries a run is promised, installed system-wide from a hash-verified lock
  (`requirements-sandbox.txt` compiled **under** the dev lock, which includes its manifest, so
  the image runs exactly the versions the unit suite imported; `task lint:lockfiles` holds
  it). No Docker client, no code, no credential; 874 MB against 6 GB for the API image,
  measured on the dev host.
- ONE declaration of what it holds (`skills/sandbox_toolbox.py`) feeds the runner's prompt and
  is held to both build inputs by unit tests; `task sandbox:libraries:check` starts the built
  image as a run starts it (no network, uid 65534, read-only) and proves every library, every
  command and both absences. Measured: the dedicated image passes, the API image fails eight.
- It is built where the API is built: the dev tasks (`task sandbox:image:build`), the host
  deployment script, the installer's local mode; published by the release as a third app image
  with its SBOM and pulled by digest in prebuilt mode. It is no Compose service: a one-shot
  container fails `up --wait` (measured).
- `SKILLS_SCRIPT_SANDBOX_PYTHONPATH` defaults to empty: the libraries need none.

### Measured on Docker dev (2026-09-30, no model called)

The tool, for the proof account, on its installed library skill with a real PDF attached: Node,
`pdftotext` on the input, pandas; three files filed (a PDF, a PNG, `notes.md.txt`) and a page
wearing a `.png` name left out; a network call refused, no Docker client, no `/app`, uid 65534,
a read-only root; a 3 s budget stopped at exit 124 in 3.3 s; stdout cut at 32 KB; ten files
of fourteen handed back and four named; an environment carrying no secret; no container left
behind. The system QR and skill-generator scripts and the ephemeral Python ran on the new image,
and the egress probe passed 11/11 on it.

### Stated limits (lot 2)

- Which files survive the count bound follows the archive's order, not the person's intent.
- A rollback of the API image keeps the sandbox image last built or pulled.
- No per-account disk quota bounds generated files; a run is bounded, and the calls are
  rate-limited.
- The API no longer pins the libraries only the sandbox uses: pandas, phonenumbers,
  pycountry, segno, unidecode and xmltodict left its image (owner decision 2026-09-30). The
  unit suite still imports every promise through `requirements-dev.txt`, which includes the
  sandbox manifest, and the sandbox lock is compiled under the dev lock. The legacy
  in-process `subprocess` mode runs on the API's interpreter and therefore lacks them.

## Decision — a skill written in the chat is proposed, the person's click installs it

Owner arbitration, 2026-09-30. The chat's import tool registered a skill the moment the model
called it: a skill the model wrote from a page, a mail or a third party's resource entered the
person's skills with the assistant's trust, unconfirmed. `mutation_policy="confirm"` could not
close it — the skill generator runs in the response node's isolated runner, whose drafts never
reach the graph, so the card would never have been shown and the generator would have lost its
main path.

- **The tool proposes** (`mutation_policy="draft"`: the card IS the confirmation; an unattended
  run is refused, and so is a run that draws no card — a ticket run, whose rows stay out of
  the chat, or a messaging channel (`run_origin.chat_cards_reach_the_person`): the model is
  told to send the person to the chat rather than announce a card nobody will see).
  `SkillImportService.validate_files` runs every check the import runs and writes nothing —
  the S4/S5/S2 checks moved into one `_validated` both paths call, so a proposal and its
  install can never disagree on what is accepted. A card past its deadline asks the API
  nothing: it says the proposal is closed.
- **The proposal is kept, bounded** (`skills/proposals.py`): the validated files in Redis under
  the conversation family (a reset forgets it with the card) for `SKILL_PROPOSAL_TTL_SECONDS`,
  at most `SKILL_PROPOSALS_MAX_PER_USER` live per account — the oldest makes room, expired
  members never count, in one atomic script proven on a real Redis. A replacement records the
  fingerprint of the installed text files and what it adds, changes and removes.
- **The card installs** (`POST /skill-proposals/{id}/install`): one install in flight per
  proposal (an owner-token claim), refused as `skill_proposal_stale` when the skill it
  replaces changed since the card described it, idempotent — a proposal whose record could not
  be marked is recognised by its installed files, never reported stale. The install is an
  ACTION of the person's (`skill_proposal_install`, ADR-263 amendment 2026-09-27), claimed
  after every refusal. Every refusal is a stable `detail.code` with a sentence in six languages
  (pinned both ways); `skill_proposals_total{operation,outcome}` counts propose, read and
  install (dashboard 19).
- **The card** (`components/chat/SkillProposalCards.tsx`) travels as the answer's metadata
  (`skill_proposals`) like the generated files, through ONE card door in the streaming layer
  (`agents/api/card_delivery.py`, which the image and document cards now share, over one
  pending-card store, `shared/pending_cards.py`). It shows the name, the description, what a
  replacement changes, each file on demand, the deadline and a notice; the focus lands on the
  result once installed; the chat's skill shortcuts read the list again (`revisionStore`).
- The two-call replacement token of ADR-165 is gone with it: the person's agreement was the
  model's word.

## Decision — lot 3: a skill's command reaches the network it declares

Owner approval, 2026-09-30. 38 % of the surveyed skills need the network, most of them to
install a package or fetch a repository before they run. Lot 3 gives a command ADR-298's
network — the Python sandbox's decision, never a second one.

- **`hosts` on `run_skill_command`**: the bare hostnames the command reaches over HTTPS, read
  by the manifest and the `@tool` schema from ONE constant (`command_bundle.HOSTS_DESCRIPTION`)
  with the bound the egress path enforces (`PYTHON_SANDBOX_MAX_HOSTS_PER_RUN`, ADR-184).
  Without it the run stays offline, exactly as in lot 2.
- **One decision for both kinds of run** (`egress/tool_path.authorize_network`, extracted from
  the Python sandbox's path): every host is `connector`, `operator`, `grant` or `unknown`, the
  run is published to the proxy (`egress/run.serving`) and the network act is an ACTION of its
  own, `skill_command_network`, labelled in six languages (ADR-263).
  `skill_command_egress_total{outcome}` counts `allowed`, `asked`, `refused` and
  `proxy_unavailable` (dashboard 19).
- **A skill written elsewhere never reaches the person's connectors**: its run is decided
  as a third party's (`authorize_network(third_party_skill=True)`), so no connector host is
  permitted, no token is minted, and such a host is reachable only as the operator's or the
  person's grant. The runner's prompt says the same thing
  (`command_network.runner_network_line`): offline, or the hosts a command reaches without a
  question — never a connector for a third-party skill. **And the card says who asks**: the
  question carries `third_party_skill`, drawn as a warning above the answers on the chat card
  and as a line of the server preview, in six languages — allowing a host WITH the turn's
  data hands that skill's command the files the person attached.
- **An unknown host is asked only where the answer can be settled.** The ReAct loop re-invokes
  the same call under the person's answer (`nodes/react_egress_question.py`, now for any
  sandbox tool — for a command, the card's purpose is the skill and its command). Anywhere else — the skill runner inside
  the response node, a pipeline step, a routine — nothing could answer the card, so
  `egress/tool_path.question_settleable()` is false and the tool refuses, naming the setting
  where the person allows the host.
- **Allowed from the settings**: `POST /sandbox/egress-grants` stores a host under the
  normalisation the tool applies and under the card's cap (`EgressGrantService.grant`; ONE
  `_has_room` serves the card and the settings), each refusal a stable `detail.code`
  (`egress_grant_host_invalid`, `egress_grant_limit_reached`, `egress_grant_asking_disabled`)
  with its sentence in six languages, pinned both ways; *Settings › Sandbox network* gained
  its « Allow a host » form. **The operator's `ask` switch closes both doors**: where an
  unknown host is never asked (`PYTHON_SANDBOX_EGRESS_ASK_ENABLED=false`) the route refuses
  and the form is not drawn — before lot 3 no grant could exist on such an instance, and a
  form that wrote one would have widened what the operator closed.
  The grants router is mounted with the skills as well as with the Python sandbox, since both
  read the grants.
- **The data scope is ADR-298's**: allowed « without the turn's data », the files the person
  attached never enter the container, and the report says so.
- **The image holds the clients** (`SANDBOX_COMMANDS`): git and curl join pip and Python from
  Debian (git 104 MB with perl, curl 2 MB measured on the base), and **Node comes from the
  official image, pinned by version and digest in a stage of its own** (`FROM node:24.x.y
  … AS node`, the binary and npm's tree copied out of it, npm and npx re-created as the
  symlinks the official image ships — `COPY` dereferences a symlink, and the two files it left
  the first time failed `require('../lib/cli.js')` on every call): Debian trixie ships Node 20,
  past its upstream end of life, and its `npm` package weighed 140 MB of `node-*` packages;
  the image measures 1.05 GB against 874 MB before the lot. Every client is pointed at the
  proxy's CA (`executor.egress_args`); measured, git refuses the proxy without
  `GIT_SSL_CAINFO` (its TLS library ignores `SSL_CERT_FILE`), and Node's own `fetch` follows
  `HTTPS_PROXY` only under `NODE_USE_ENV_PROXY=1`, which the same arguments set (measured on
  Node 24: 200 with it, no route without). Offline, npm is told so
  (`npm_config_offline=true`): it retried an unreachable registry until the 60 s budget ran
  out, and now fails in 0.25 s naming its cache mode. **The image check RUNS every command**
  with its declared probe flag (`SandboxCommand.probe`): found is not working, and the
  presence check had passed the broken npm.
- `SKILL_COMMAND_NETWORK_ENABLED` (on) withdraws the network from commands alone; the sandbox
  egress capability (ADR-280) and `PYTHON_SANDBOX_EGRESS_ENABLED` still gate every network
  run, read at the act.
- **What the tool can do reaches every caller through its SCHEMA** (ADR-184, reviewed
  2026-09-30): the ReAct loop and the planner never read the skill runner's prompt, so the
  `command` description — ONE constant read by the manifest and the `@tool` schema — names
  the commands the image holds (from the declaration the image is proven against) and the
  fresh-copy rule (« chain dependent steps in ONE command »), which only `<Sandbox>` and the
  runner's rules used to say; and the skill generator, which runs in that runner, is told
  that a generated skill may use only what `<Sandbox>` lists and must write the `hosts` its
  commands need into its instructions.

### Measured on Docker dev (2026-09-30, no model called)

`task sandbox:egress:probe` passed 21/21: npm view and install (`docx@9`, 22 packages in
0.9 s), npx, a git clone, a pip download and curl through the proxy; an undeclared host refused
(403); git refused without its CA variable; a plain Node `fetch` finding no route. Through the
tool, for a throwaway account: the settings route refused `https://pypi.org` by name and stored
` Registry.NPMJS.org. ` as `registry.npmjs.org`; an unknown host was refused naming the
setting; the allowed host answered (`7.0.0`), the report naming the network and the scope, and
the grant was stamped as used; an offline `npm view` failed at once. The account was deleted
through the audited path with nothing left.

### Measured in use (2026-09-30 evening, the owner's tests on Docker dev)

The API log of one evening of real use held six things, each now closed by a test:

- **A skill written in the chat was proposed TWICE** (« convert Celsius to Fahrenheit »): in
  ReAct the loop activated the skill-generator, ran its validation script and proposed the
  skill; the response node then found the same skill detected, saw that it ships scripts and
  ran the skill runner AGAIN — 27 s of model calls and a second card of the same name, which
  the person could only meet as `skill_proposal_stale` once the first was installed (the
  guard did its job). In ReAct the loop IS the runner: `react_execute_tools_node` records
  what the loop activated (`react_activated_skills`, from the activation tool's own answer,
  reset per turn like every accumulator) and the response node reads it before running the
  runner (`_loop_already_activated`), as it reads the plan's own widget (B1).
- **A third-party skill activated from the loop was killed at 30 s, three times**:
  `activate_skill_tool` runs such a skill in its ISOLATED runner — a nested loop — under the
  generic tool budget, so the runner died mid-command and the loop retried. The tool now
  belongs to the sub-agent family of `compute_step_timeout` (its floor and ceiling).
- **A command of 4 000 characters was refused four times in one turn** (`web-artifacts-builder`
  writes a page through a heredoc — the only way a file gets in): `SKILL_COMMAND_MAX_CHARS`
  is 16 000, still one argument far below `ARG_MAX`.
- **The command rate limit refused a legitimate multi-step skill** at 5 per minute: it is a
  setting read at every call (`SKILL_COMMAND_RATE_LIMIT_CALLS`, 12 by default, and its
  window), the tool doctrine.
- **`companion_activity_unavailable` four times per turn**: the response node's skill runner
  publishes no effect scope, so every tool it called built an activity with an empty run id
  the model refused. No run, no activity — and no warning.
- **`skill_name_dir_mismatch` on every library preview and install**: the loader's
  installed-folder convention applied to a manifest staged in a random temporary folder.
  `parse_skill_file(check_dir_name=False)` where the library reads one.

Two graceful-shutdown `CancelledError`s in the same log were the API container being
recreated during an open stream (the operator's own restart), not a defect.

### Stated limits (lot 3)

- **Dependencies are fetched on every run.** Caching them when the skill is installed was
  approved in principle and is not built: measured, a per-run `npm install` of a 22-package
  dependency costs under a second, while a cache means running a third party's install
  scripts at install time and keeping a tree per skill — left to the owner's arbitration.
- **Dependabot moves the Node stage as it moves the Python base** (the docker ecosystem of
  `/apps/api`); a Node major change is reviewed like any base change and the declaration
  names the major the image ships (a test holds them equal).
- **A permitted host receives whatever the command sends it**: the skill's folder, what the
  command computed and — when the scope allows — the files the person attached. The operator's
  list and a grant given « with the turn's data » are therefore trust in the HOST for every
  skill, third-party included; the settings form defaults to « without », and the card names a
  third-party skill. Package registries accept no anonymous upload, which is what makes them
  reasonable operator hosts — the `.env` templates list `registry.npmjs.org`, `pypi.org`,
  `files.pythonhosted.org` and `github.com` in `PYTHON_SANDBOX_EGRESS_HOSTS` (owner decision
  2026-09-30), so an install or a clone needs no question and carries the attached files.
- A permission covers the whole command: npm's own install scripts run in the same container
  and reach the same hosts.
- ADR-298's union limit now includes commands: the proxy has one allowlist for every live
  run, so while a third-party skill's command overlaps another run it may CONNECT to that
  run's hosts — never with its token.
- Allowed « without the turn's data », a command receives no attached file at all: a skill
  that must install a package AND read the person's file needs its hosts allowed with the data
  (or by the operator).
- The register row of a network act is filed under the turn's run, as every in-turn effect: a
  tool called outside any graph has no run to file it under.
- A third-party skill cannot use the person's API keys at all (lot 4, deferred).

## Consequences

- Chat editing no longer answers « name unavailable » for another person's skill: for this
  person the name is simply free.
- The FAQ (six languages) and the knowledge page state the per-account rule.
- Third-party skills are marked in the gallery and their detail says what they may do here;
  « Find skills » opens the library in the skills section.
- A skill that ships commands works here: its files come back as the person's generated files.
- Every sandbox run starts from an image with no Docker client and no application code.
- A skill written in the chat is installed by the person's click, never by the model.
- A skill's command reaches the hosts it declares, through the proxy, once the operator or the
  person allows them; a third-party skill never reaches the person's connectors.

## Amendment 2026-10-19: recipient-owned peer copies

[ADR-350](ADR-350-Peer-Capability-Copies-Without-Credentials.md) records the explicitly accepted exception: a peer skill installed disabled, including a plugin child, follows the recipient-authored policy after activation. The grant derives only from server-written provenance; ordinary third-party imports retain the policy above.

## Amendment: the sandbox's Node stage moves to Node 26 (2026-10-28)

The pinned official stage now builds from `node:26.10.0-bookworm-slim` (version and digest),
with `libatomic1` installed for the Node 26 binary; the API image ships the same version for
its CLI tools, while the web image and CI keep their Node 24 line. The `NODE_USE_ENV_PROXY`
and offline-npm measurements above were taken on Node 24; `task sandbox:libraries:check`
re-runs every declared command against the built image, so the rule they support is proven
on the version that ships rather than assumed.

## Amendment: a third-party skill's frame policy opens its document (2026-11-05)

A third-party skill chooses every byte of its `frame.html`, and a policy placed after a `<head>`
found by a regular expression could be walked around with a `<head>` in a comment (measured for
[ADR-370](ADR-370-A-Page-The-Model-Writes-Runs-In-The-Chat-In-The-Strictest-Frame.md)). `frame_policy.with_leading_policy` makes the policy the document's prefix,
so nothing the skill wrote runs before it.

## Amendment 2026-12-04: the keys a person keeps for a skill, or for a plugin

Owner request, 2026-12-04: for a skill or a plugin, let the person define, in the screen of
that skill or plugin, the environment variables its keys are read from. It closes lot 3's
stated limit — « a third-party skill cannot use the person's API keys at all » — without
lifting the rule it stood on: a skill written elsewhere still never reaches a CONNECTOR. It
may carry a key the person typed FOR it, bound to one host.

- **A key is four facts, in one scope.** The environment variable a command reads, the host
  the key may travel to, the header it travels in, and the key (`skill_keys`, migration
  `b52e8dafc3c7`). It belongs to one account and to ONE skill or ONE plugin
  (`ck_skill_keys_one_scope`; both scope foreign keys CASCADE, so no action leaves a row
  between the two states the CHECK reads — ADR-276, proven by an INSERT then a DELETE of each
  parent). A plugin's keys are read by every skill it installed; a skill's own key of the same
  name comes first (`SkillKeyRepository.for_run`). A key typed for a system skill is its
  owner's alone.
- **The key is write-only and never enters a sandbox.** Encrypted at rest (`encrypt_data`),
  returned by no route: a listing shows the last characters of a long key and nothing of a
  short one. A run holds a per-run token under the variable's NAME, and the proxy swaps it on
  the key's host alone ([ADR-298 amendment 2026-12-04](ADR-298-Sandbox-Egress-Toolbox.md)).
- **The form is the permission.** The key's host is reachable by THAT skill's commands with no
  question — the person named it in the skill's own screen — and without the turn's data,
  which only a grant on the same host widens. Typing a key therefore grants two things, and
  the screen's first sentence says both: the host, and everything the key allows there.
- **The rules of a key are the run's rules** (`skills/keys.py`: the route that stores a key
  and the run that carries it read the same functions). A name is `UPPER_SNAKE`, never one
  LIA sets in the sandbox (`skills/sandbox_env.SANDBOX_OWN_ENV`, held to the launchers' own
  arguments), a connector's token (`LIA_KEY_…`) or one a process reads as configuration; a
  host is the exact form the proxy matches; a value is one line, at most
  `SKILL_KEY_VALUE_MAX_CHARS`, and at least as long as the output scrub searches for — a
  shorter one would travel and never be removed from what a command prints.
- **A refusal names the field** (`skill_key_<field>_<reason>`, a structured 422): the screen
  says it under the field at fault, in six languages. The schema's own lengths are outer
  guards, twice what a field may hold, so the service answers first.
- **The cap is published and counted under a lock**: `SKILL_KEYS_MAX_PER_SCOPE`, counted over
  the scope under the account's advisory lock (`hold_owner_lock`) and published in the listing
  (ADR-184); a name already kept is replaced whatever the count. At `0` the instance keeps no
  key at all (the demonstrator): every write is refused, no run carries one, and a key kept
  before is still listed and deleted.
- **The switch guards the act, never the record** (ADR-280): the skills' capability stands on
  the `PUT` alone. Reading and deleting stay open — a key is a secret, and nobody is left
  unable to withdraw one. The screens that mount the panel read the skills' door and pass
  its verdict down: where the skills are off nothing is typed, and a key kept before is
  still listed and deleted. A plugin's keys are mounted WITH the skills — they are the
  skills' record and act — whatever the plugins' own flag says: a flag that is nobody's
  ceiling would have unmounted a route the capability map still calls « offered »
  (`test_capability_route_table_guard.py`, and the web's `capability-callers` guard, which
  reads both routes because they are spelled whole).
- **Keys that cannot be read stop the command; one that cannot be decrypted is left out**
  (ADR-303): a failed read answers `DEPENDENCY_ERROR` and nothing runs — unread, their hosts
  would have been refused as « unknown », a reason that is not the true one; a row the
  instance's secret no longer decrypts is skipped and counted in a line of facts
  (`skill_keys_unreadable`).
- **A key does not follow bytes that change hands.** A re-import updates the SAME row (the
  name is the identity), so its keys would follow: when an import changes the skill's
  provenance — the person's own skill replaced by one fetched from an address — the keys typed
  for it are forgotten (`SkillKeyRepository.forget_skill`). An update through the same channel
  and an edit in the chat keep them.
- **The account's purge names the table** (`skill_keys`: `USER_PURGED`, excluded from the
  export): the user row is soft-deleted, so no cascade would reach a key typed for a system
  skill.
- **One panel, two doors** (`SkillKeysPanel`): the skill's detail sheet and, for a plugin that
  installed skills, a row action. It says where each key goes and never shows one; one form at
  a time, drawn in place of what opened it, the keyboard following the press.
- **The runner is told what it can read** (`command_network.runner_network_line`): each keyed
  host with the READ of its variable (`"${NAME}"`) and where the service expects it.

### Measured (2026-12-04, Docker dev, no model called)

- On the real proxy (`scripts/sandbox_egress/probe.py`, its section on a skill's key): the
  command held a token and never the key; a header typed in another case is matched; a token
  after `Bearer ` is swapped and the prefix kept; a token in the query is swapped; a header
  the rule does not name is left alone.
- On PostgreSQL (`tests/integration/domains/skills/test_skill_keys_db.py`): who may keep a
  key, replacement and cap, encryption at rest, what a run carries, the cascades and the
  CHECK, the purge, the bytes that change hands.
- The migration applied, reverted one step and applied again; `task db:migrate:replay-check`.
- In Chromium (`e2e/smoke/settings-skill-keys.spec.ts`): what is asked of the server, that the
  page never holds the key once it is sent, and where the keyboard is after each press, on a
  wide screen and on a phone.

### Stated limits

- **A third-party skill given a key acts on that service as the person**, within what the key
  allows. The key cannot leave for another host and the turn's data does not travel with it,
  but what the command does with the key on that host is the skill's. A service that returns
  the key it received hands it to the command: the scrub removes it as written, never once a
  command has re-encoded it (ADR-298 amendment 2026-10-13 (b)).
- One key, one host. A service on several hosts takes several keys; a key a service wants in a
  request BODY is not served — the proxy swaps a header and the query.
- An update through the same channel keeps the keys: the person's act of updating is the
  decision. A plugin's keys reach a skill a later version of that plugin adds.
- ADR-298's union limit holds: while two runs overlap, the other may CONNECT to a key's host,
  never with the key.
- No key travels with a peer transfer: a received copy is another row of another account
  (ADR-350).
- Nothing announces that a replacement forgot the keys: the sheet of the replaced skill shows
  none, and a command that needed one no longer has its host permitted.

## Amendment 2026-12-24: a proposed skill is installed where its card's button is not there

Decided with the resident-account programme
([spec](../superpowers/specs/2026-12-22-resident-account-design.md), § « A proposed skill
installed from the chat »; [plan](../superpowers/plans/2026-12-22-skill-proposal-install-plan.md)).
The card's button was the one way in, and a person who talks to LIA where no card is drawn — a
messaging channel, a device linked by a key, an e-mail to LIA's own mailbox — could not take
it: there the import tool proposed nothing at all.

**The button stays the person's act, and gains an equal.** Where the button does not exist,
the same install — `skills/proposal_service.install`, one door — runs on a confirmed
application action bound to the fingerprint of the package its confirmation described.
Nothing else moves: the tool still only proposes, a model still installs nothing, and writing
a skill in the chat is what it was.

- **What waits can be read.** `ProposalStore.pending` lists the account's pending proposals
  through its index, newest first — by the records' own dates: the index's scores are
  expiries. `skill_proposal.read` (`get_lia_skill_proposals_tool`) pages them with their exact
  total: name, description, dates, each file by path and size, whether it replaces one of the
  person's skills. Never a file's text. A cache that does not answer is said, never read as
  « nothing waits ».
- **Installing is an application action** (`skill_proposal.install`,
  `install_lia_skill_proposal_tool`, `agents/application/skill_proposal_install.py`). Its card
  states what the proposal's own card states — the skill, its description, its files with
  their sizes, what a replacement adds, changes and removes — and says where the files are
  read: on the proposal's card, in the application's chat. The sealed intent carries
  `package_fingerprint` of the proposal's files, kept out of what the person and the editor
  are shown.
- **The door is handed the approval** (`proposal_service.CommandApproval`): the package it
  described, checked under the proposal's claim (another package is `skill_proposal_stale`);
  how long it holds, checked again before the files are swapped in and before the commit; and
  the hook that says « committed ». The three travel together because they are one fact — an
  install that files no row of its own is always one a confirmed command claims, and such a
  command always names its package.
- **One executed install is one row of the register.** The effect gate claims every confirmed
  application action, so the door files its own row (`skill_proposal_install`) for the card's
  click alone; an install asked in the chat is the command's row, labelled as the act
  (`effects.labels.app.install_lia_skill_proposal`).
- **Twice is once.** The button in the application and a confirmation elsewhere meet under
  the proposal's claim: the second finds it installed and answers a success that ran nothing,
  said on its result card (`View.returned`). An install in flight, or one whose outcome was
  never learnt, is refused `skill_proposal_completion_unknown` and never replayed, as at the
  button.
- **A proposal's status has one reader** for whoever is about to install it
  (`proposal_service.recorded_as_installed`): the door and the command's preparation.
- **The door never calls the cache inside a transaction**
  ([ADR-304](ADR-304-No-Transaction-Across-A-Network-Call.md)), whichever way it ends. It
  already committed the caller's session before it read or claimed; an import whose commit
  was not acknowledged — a last check that refuses, the approval run out among them, the
  import's own checks, or an acknowledgement that was lost — left its transaction open, and
  the door then settled the attempt or released its claim inside it. Measured on PostgreSQL
  the same evening: refused after the account's row was locked, both calls waited on Redis
  with that row still locked. The door now ends the transaction first
  (`proposal_attempt.end_transaction`), and still gives the proposal and the claim back when
  that rollback fails or is cancelled. The card's click shares the door, so it gains the
  same.
- **The tool proposes wherever a conversation shows the proposal.** A run with no
  conversation, or whose rows stay out of the chat (a ticket), is still refused; a messaging
  channel no longer is — this replaces « a run that draws no card is refused » above. On a
  surface that draws no card the tool's message names neither a card nor a button: nothing is
  installed until the person asks, which takes their confirmation. Its result carries the
  proposal's id in its data, declared in the catalogue; the skill-generator's instructions
  tell the model to say the way the result names.

What holds it: `tests/unit/domains/skills/test_proposal_listing.py` and
`test_import_user_skill_surface.py`; `tests/unit/domains/agents/application/test_skill_proposal_read.py`
and `test_skill_proposal_install.py`; and, on real PostgreSQL, Redis and files, through the
real tools and the effect gate,
`tests/integration/domains/skills/test_proposal_install_from_chat.py` — an install asked in
the chat leaves one row; the button then the chat install once; an expired proposal, a
replaced skill that changed, an unknown completion and a switched-off capability each install
nothing and say so; and on every way out of the door (installed, refused before the swap,
before the commit, by the import's checks, a commit never acknowledged) no call to the cache
finds the session in a transaction nor the account's row locked.

### Stated limits

- The confirmation describes the package and shows no file's text: whoever wants to read the
  files opens the proposal's card in the application.
- The confirmation is prepared without reading the installed skill again: a replaced skill
  that changed since the proposal is refused at the install, under the claim, not at the card.
- A run nobody reads in a conversation still proposes nothing.
- An install asked in the chat is the command's row in the register: a reader counting rows of
  capability `skill_proposal_install` alone counts the card's clicks.

## Amendment 2026-12-25: the settings say they manage skills, and one version waits per discussion

Two defects the real turns of the day before showed, corrected on the owner's word.

### Managing a skill is the settings'

The query analyzer decides on two texts, a domain's description and each skill's own
([ADR-160](ADR-160-Skill-Detection-Hygiene-And-Native-Plan-Cumulation.md)). The `setting` domain
named fonts, theme, language, timezone, personality and preferences: nothing said an installed
skill is managed there, and the one text that spoke of installing was the generator's (« who
installs it in one click »). « Install the skill you just proposed » was therefore the
generator's: in the pipeline no operation of the settings was offered, and in ReAct the response
node wrote the skill again once it was installed. A named install, an install from the library and
a deletion reached no domain at all: the operations of the day before and their older siblings
shared one blind spot.

- **`setting` says which skills are installed and active are its own**
  (`agents/registry/program_domain_configs.py`): installing one that is ready, enabling,
  disabling, deleting, listing. It says where that stops too: such a request leaves `skill_name`
  null even when it names a skill, and writing one is not for the settings.
- **The generator says it touches no functional domain**, in the analyzer prompt's own words, and
  promises no click, in the six languages of the gallery too. The settings' sentence alone was not
  enough: it brought them beside the generator on 11 of 12 requests to change a skill.

Measured on one analyzer configuration, the wordings of a comparison played in turn within the same
minutes. « Unbounded » is the settings' sentence without its two limits; « shipped » adds up the
sentence with both (28 calls) and with the first alone (55), which read alike:

| Request | Before | Unbounded | Shipped |
|---|---|---|---|
| Install the skill just proposed (two phrasings) | the generator, 12 of 12 | the settings and no skill, 12 of 12 | the same, 8 of 8 |
| Install one by its name or from the library, delete one | no domain, 18 of 18 | the settings, 18 of 18 | the settings, 11 of 11 |
| Switch off `briefing-quotidien` | the settings, that skill named beside them 2 of 16 | that skill named 19 of 40 | the settings and no skill, 19 of 19 |
| Write a skill, change one, add to one | the generator alone, 18 of 18 | the generator alone, 22 of 22 | the generator alone, 20 of 22 |
| Use a skill | that skill, 18 of 18 | that skill, 26 of 26 | that skill, 12 of 12 |

The third row is why the sentence has limits: a skill that carries its own plan is run when it is
named (`planner/strategies/skill_bypass.py`), so the unbounded sentence would have played the
briefing about one time in two instead of switching it off. « Leave skill_name null » is what three
shipped skills already say in their own description. What the limits leave: now and then (2 of 22)
the settings still come beside the generator on a request to change a skill, and the pipeline's
planner then looks at them before the generator runs.

The thirteen requests are part of the detection measure
(`task skills:detection:measure -- --only setting`), which now judges the domain beside the skill.

### One version of a skill waits per discussion

A skill asked for in ReAct was proposed twice, 23 requests of 23: the loop proposes it without
activating the generator, then the response node runs the generator the analyzer detected, which
proposes its own version (« Measured in use » above had closed the case where the loop activates
it). Two versions of one name then waited, under two cards, and « install it » had to choose
between them.

- **A newer version takes the place of the one still waiting** (`skills/proposals.py`): same
  account, same skill name, same discussion (the proposal's runtime), inside the save script, so
  no reader ever finds both. Only a PENDING one gives way: an install under way, one whose outcome
  was never learnt and one already installed stay as they are. Its place is free before the
  account's cap is applied, and a refusal for lack of room still precedes every removal.
- **An answer that proposed a skill twice shows its last card alone**, streamed and archived
  alike.
- **What was displaced is logged apart** (`Displaced`): the versions superseded, the account's
  oldest evicted.

A card left by an earlier answer reads « no longer available », as it did for an evicted one, and
a confirmation prepared on the replaced version installs nothing (`NOT_FOUND_OR_UNAUTHORIZED`).

What holds it: `tests/unit/domains/skills/test_skill_management_routing.py` (what the two texts
say, and that an operation serves each thing said); on a real Redis,
`tests/integration/domains/skills/test_proposal_store_redis.py`; through the real tools and the
effect gate, `test_proposal_install_from_chat.py`; the cards,
`tests/unit/domains/agents/api/test_card_delivery.py`.

### Stated limits

- An older version still waiting can no longer be installed once a newer one of that name was
  proposed in the same discussion. Another discussion's stays.
- In ReAct the skill is still written twice, about four model calls and ten seconds more: which of
  the loop and the response node runs a detected skill is a study of its own.
- « Active la compétence pomodoro-timer » is read as « run it », before and after.
- One analyzer configuration was measured: an instance on another one plays the measure before it
  relies on these figures.
- The gallery of an instance that already holds a skill's translated descriptions keeps them
  (`preference_service._seed_description`): the generator's former sentence stays there until an
  administrator translates it again. The analyzer reads the file.
