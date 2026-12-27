# ADR-331 — Dependency watch, and a refresh that waits and never goes back

**Status:** Accepted — 2026-10-02. Lot 4 of the dependency programme
(`docs/superpowers/specs/2026-09-30-dependency-lifecycle-design.md`); owner
decisions D4 (cooldowns: patch 5 days, minor 14, major 60, never applied to a
security fix) and D5 (Dependabot for pip: keep the alerts, stop the
version-update pull requests).

**Amends:** ADR-112 (`task deps:upgrade:all` is replaced by `task deps:refresh`;
a security fix lives in its manifest, never in a lockfile alone), ADR-151 (the
watch's own workflow orchestrates and the Taskfile implements, like every gate).

## Context

Measured before anything changed:

1. **The gates read a database the fixes are not in.** A scan of the security
   advisories each dependency's OWN repository publishes, against the exact
   locked versions, found twenty whose range held a locked version on
   2026-09-30 — none of them in GitHub's global advisory database, so
   `pip-audit`, `pnpm audit`, Trivy and Dependabot all answered « no known
   vulnerability ». Fifteen were still invisible on 2026-10-02, the Capacitor one
   32 days after its publication.
2. **The update pipeline had stalled since 2026-07-20.** Of the 107 pull
   requests Dependabot opened from July to September, 101 were closed unmerged:
   the pip ecosystem rewrites the uv universal lockfiles into files nothing can
   install, and only advisories GitHub's database shows were fixed by hand.
3. **A cooldown can move a fix backwards (F7).** `uv pip compile --upgrade
   --exclude-newer` with a 14-day window took `pyjwt` from 2.15.1 back to
   2.14.0: the security bump of `01b374f5` lived in the lockfile alone.
4. **A scheduled job nobody reads is not a gate (F9).** `a11y-matrix` had failed
   on every weekly run since 2026-07-20, eleven in a row.
5. **Production ran end-of-life lines** — Grafana 11.3, Prometheus 3.0, Loki 3.2
   — and nothing said so.

## Decision

### 1. `task deps:watch` reads what the gates cannot see

`scripts/audit/dependency_watch.py`, standard library plus `packaging` and
`pyyaml`, against every version the repository pins: the five Python lockfiles
(the API's three and the wake-word toolbox's two, which no audit read before),
`pnpm-lock.yaml`, the e2e suite's `package-lock.json`, the Dockerfiles'
`npm install -g` (since lot 7: the API image's Claude Code CLI reaches no
lockfile, so no other gate reads it), every image of every compose file,
Dockerfile and workflow, and the product lines the repository
pins — each derived from the file that pins it, through `doc_facts` where it
already reads it. Four sources:

- **the repository's own advisories** (GitHub's API), each range read against
  the locked version;
- **end of life** (endoflife.date);
- **registry facts**: an image that no longer exists, an image without arm64
  where production runs it (a Raspberry Pi), a deprecated npm release, a yanked
  PyPI release;
- **the browser engine**: the Chromium a build installs from Debian (decision
  D8, ADR-059) against the majors Chrome still supports.

Every finding is **fixed or accepted in writing** in
`scripts/audit/dependency_watch_accepted.json` — kind, subject, advisory,
reason, owner, review date. The run fails on an unaccepted finding, on an
acceptance past its date and on one that matches nothing. **A source that does
not answer is named with what it did not read, and fails the run**: a partial
scan is never reported as a clean one.

**Ranges are written by hand, and read the way their authors meant them.** The
first real run reported 94 findings; read the way their authors write them, the
ranges left 21 — one fixed at once (`sharp`), twenty accepted. Measured shapes,
each now a test fixture: an open range
(« every version from X on », `*`, `8+`) is how a maintainer writes « until
the fix » when the fix is in the patched field — a version at or past the fix
of its OWN release line is no hit, the line being its major and minor, else its
major (`v16.0.7, v15.5.7, v15.4.8` lists one fix per line); `||` separates
alternatives, `11.0.x` is a line; an npm prerelease (`14.3.0-canary.77`)
sorts before its release (amendment of 23 November); `^4.0.0`, `~1.2`,
`~=1.4.2` and `1.0.0 - 1.2.3` are written out as the bounds they mean (second
cold review of 24 November); a fix announced but not released (`16.3.?`) patches
nothing on its line; a local build (`torch 2.14.1+cpu`) is its public release.
What still cannot be read is kept, for a person.

It is read **where the owner already looks**: weekly in
`.github/workflows/dependency-watch.yml`, which keeps ONE issue labelled
`dependency-watch` (opened or rewritten while something is left to decide,
closed by the first clean run), and at every release (`lia-release`, the gates
`ci:fast` does not run). **Never inside a pull-request gate** (ADR-112: a
network answer must never turn a pull request red). One run: about ten
minutes and 2,950 requests, 1,083 of them to GitHub's API, spaced half a second
apart (measured 24 November 2026); that API needs a token (`GITHUB_TOKEN`,
`GH_TOKEN` or `gh auth token` — anonymously it answers sixty requests an hour).

### 2. `task deps:refresh` moves Python under the cooldown, never backwards

`scripts/refresh_requirements_lock.py` replaces `deps:upgrade:all`, which moved
everything at once with no cooldown. uv's window filters ARTIFACTS by their
upload time, so:

- the window of a locked package never ends before the last artifact of the
  version it holds — a window can hold a version back, never take it back;
- every package is resolved under the patch window; one that moves by a minor
  or a major gets that kind's window and the three locks are resolved again,
  until no move asks for more than it was resolved under;
- a final plain `task deps:lock` keeps those versions and lists every artifact
  of each (the result is what `deps:lock` writes), then the age of every new
  version is checked against its kind from PyPI's own dates;
- any failure, and any version lower than before, restores the three lockfiles
  byte for byte.

Measured on the real locks: 75 changes in two passes, 17 seconds, no version
lower than before, and `lint:lockfiles` green on the result. The compile
commands keep ONE owner: `deps:lock` takes the refresh's arguments through
`UV_EXTRA` (empty, it writes byte for byte what it wrote before). Python versions
now move through three doors and no fourth: `deps:lock` (a manifest change),
`deps:upgrade -- <pkg>` (a fix, at once, with its floor) and `deps:refresh`.

### 3. A security floor lives in its manifest

Ten fixes adopted in a lockfile alone (`anyio`, `click`, `icalendar`,
`langgraph-sdk`, `mako`, `maxminddb`, `multidict`, `pyasn1`, `soupsieve`,
`urllib3`; PyJWT joined with lot 3) became floors in `requirements.txt`, each
naming who pulls the package and the advisory it clears. The locks moved no
version.

### 4. Dependabot follows the same doctrine

`.github/dependabot.yml`: pip keeps its alerts with `open-pull-requests-limit:
0` (D5); npm (the workspace and, new, `apps/web/e2e`) waits 5/14/60 days by kind
of move — held equal to the refresh's constants by a test; Docker images and
the new `docker-compose` ecosystem (`/`, `/infrastructure/docker`,
`/scripts/install/tests/runtime`, one pull request per image across them) wait
5 days, GitHub Actions 14 (a compromised action runs with the repository's
token). The `vite` override becomes a floor (`^8.1.5`), the form
`docs/technical/CI_CD.md` already called preferable.

### 5. The first findings

The first run found what it was built for: `sharp` 0.35.4 under
GHSA-wq5f-xc86-pv6w (librsvg, high), fixed by its override's floor
(`^0.35.5`); `fsspec` 2025.3.0 under GHSA-27vj-qcqg-25rc (high) in the wake-word
GPU toolbox, held by `voxcpm` → `datasets` 3.6.0 and accepted (it never opens a
ReferenceFileSystem and never runs in production); five Next.js advisories whose
fix is announced as `16.3.?`, each verified not to apply (no `remotePatterns`,
no Pages Router, no catch-all route, no metadata image route; one is `next dev`
only). Twenty acceptances, each dated to the lot that lifts it.

### 6. The tools are gated like code

`task lint:deps` — Ruff, Black and strict MyPy over the lock check, the refresh
and the watch — joins `task lint` and the CI's backend lint step.

## Consequences

- A finding no gate could see now reaches an issue within a week, and a release
  waits on « nothing to decide » and « 0 not read ».
- An acceptance is a dated decision, never a silence: past its date, or once it
  matches nothing, the run fails until someone reads it again.
- The first Python refresh (lot 8) moves about 75 packages under the cooldown,
  ten across a major older than 60 days, each read line by line.
- **Stated limits.** A package whose next major is younger than 60 days is held
  entirely — its minors and patches with it — until the major is old enough or
  a manifest caps it. Forty packages publish no GitHub repository: their own
  advisories cannot be read, and the report counts them. Tempo, Alloy and
  cAdvisor are not tracked by endoflife.date. The watch reads what a build
  would install, never what production runs: the deployed engine is as fresh as
  the last image build.

## Amendment 2026-10-02 — python-jose leaves (lot 5)

Every JWT LIA signs or reads goes through PyJWT, which the repository already carried. The
verifier's decisions were written down first, as a seventeen-row table of provider identity
tokens; one row changed on purpose — an identity token with no audience is refused, OpenID Connect
requires `aud` and python-jose skipped the check when it was absent. Decision D3 keeps the rest:
`iat` is not verified (a provider clock ahead of ours never fails a connector link), `nbf` and
`exp` hold at zero leeway, and `at_hash` is checked by LIA itself, as python-jose did and PyJWT
does not. A password-reset link minted by python-jose before the deploy opens after it (a recorded
token is the test). The resolution drops `python-jose`, `ecdsa`, `rsa` and two stub packages and
moves nothing else; the last pip-audit exemption (CVE-2024-23342) and the watch's ecdsa acceptance
go with them. See `docs/technical/AUTHENTICATION.md`.

## Amendment 2026-10-02 — the browser matrix runs the suite's own task (lot 9e, F9)

`a11y-matrix.yml` ran an `npx playwright test` of its own, with its own environment: a second
definition of the suite that nobody ran before it went red. It now runs `task test:e2e:browsers`
on the Playwright 1.63 `noble` image `ci.yml` uses, and the parity guard reads it (ADR-151). Its
eleven red weeks were read in that image, the three engines against a production build, and every
cause was MEASURED before it was touched: a service worker routing WebKit's requests around the
mocks, a CSP refusing zod's compilation probe (a JavaScript error in Firefox), a mocked `204`
failing every EventSource, races read as durations (media queries settle after two frames,
hydration wipes what was typed before it), and capabilities an engine here lacks — the fake
microphone, audio output in headless Firefox, `navigator.credentials.create` and video looping
in Playwright's WebKit — each skipped by name with its measurement, never weakened. Two were
product defects: the chat's « back to the bottom » button sat at the end of the thread, off
screen, and the personality selector missed its 44 px touch target in WebKit by 0.03 px. The
measurements are in the programme's spec (§ 5, lot 9e).

## Amendment 2026-10-31 — retire the ESLint 9 acceptance through a tested adapter

The legacy plugin chain still publishes peer ranges ending at ESLint 9. Staying
on that end-of-life line produced an installation deprecation. The official
`@eslint/compat` adapter now wraps every imported Next.js plugin configuration;
exact-version peer compatibility entries describe this application adaptation,
not native support claimed on the plugins' behalf. Removing the adapter while
keeping those entries is invalid.

The selected ESLint minor has cleared the existing cooldown. Its effective
configured rules and deliberately invalid React, accessibility and TypeScript
probes must match the previous configuration, and the full lint, three
shrink-only ratchets and typecheck must pass. No rule, threshold or unused-disable
check is relaxed. The old end-of-life and deprecation acceptances are removed.
The earlier workaround bypassed React version auto-detection; it did not adapt
the complete rule API. The official adapter does, and metadata alone remains
insufficient. Native plugin support will retire each temporary compatibility
entry; review the remaining entries by 2026-11-30 (a date the register holds since
the amendment of 23 November). The implementation and the
upstream migration reference live in `docs/technical/CI_CD.md`.

## Alternatives rejected

- **A `uv.lock` project so that Dependabot can update Python**: ADR-112 weighed
  it; the refresh and the watch close the gap without moving the declarations.
- **Renovate**: a second writer of the same files, and a third-party application
  with repository access nothing here requires.
- **The watch inside `ci:fast`**: a network answer must never turn a pull
  request red.
- **One cooldown for every kind of move**: a 14-day window adopts a major at 14
  days; the iteration costs one pass when a minor or a major moves.
- **Dropping the ranges a parser cannot read**: a silent miss is the defect the
  watch exists to remove; they are kept for a person.

## Not verified

- Dependabot's behaviour after these changes — the cooldown keys, the
  `docker-compose` ecosystem with `group-by`, the `vite` floor — is observable
  only on its next run.
- The weekly workflow's first issue, on its first scheduled or dispatched run.
- The browser matrix on GitHub's runner: it was measured in the same image locally, and its
  first green scheduled run is the proof.

## Implementation references

- `scripts/audit/dependency_watch.py`, `scripts/audit/dependency_watch_accepted.json`,
  `apps/api/tests/unit/test_dependency_watch.py`
- `scripts/refresh_requirements_lock.py`, `apps/api/tests/unit/test_requirements_refresh.py`
- `Taskfile.yml`: `deps:watch`, `deps:refresh`, `deps:lock` (`UV_EXTRA`), `lint:deps`
- `.github/workflows/dependency-watch.yml`, `.github/dependabot.yml`
- `apps/api/requirements.txt` (the security floors), `package.json` (`vite`, `sharp`)
- the release procedure (`lia-release`): the watch is a gate `ci:fast` does not run

## Amendment — 1 November 2026: bootstrap tools have their own dependencies

A package manager is another supply-chain boundary. The application's certifi
does not replace pip's vendored certificate store; a workspace npm override
does not replace the global npm executable's bundle. The API, development and
skill-sandbox Dockerfiles therefore declare matching pinned `PIP_VERSION`,
`PIP_WHEEL_SHA256` and `NPM_VERSION` inputs, held equal by the existing single-owner
guard. The bootstrap wheel is hash-verified before installation. A security
correction follows the original cooldown exemption, while ordinary tool moves
retain their cooldown. Qualify the rebuilt image and its promised runtime
commands as well as the application lockfiles. A publisher's latest stable
tool can still carry unresolved dependencies; its version alone is no security
verdict. The [image qualification report](../superpowers/qualification/2026-11-01-v4-3-0-container-images.md)
records the measured v4.3.0 results and the owner's decision to wait for
upstream corrections.

## Amendment — 16 November 2026: remove unused Docker CLI plugins

The API requires the Docker CLI for sandbox `run` and `rm` operations and local
DevOps commands. It does not require Compose or Buildx: the mounted
`infrastructure/claude-cli/CLAUDE.server.md` explicitly directs the local agent to
Docker commands, while Compose files and deployment configuration remain on the
host. Remote DevOps runs against the remote host's own tools.

Docker's CLI package recommends both plugins, so installing the CLI alone also
introduced their independent dependency graphs. The production image now removes
both recommended plugins in the existing package-cleanup step; the development
image declines recommendations only when installing the Docker CLI. The Docker
CLI and supported sandbox commands stay available. Host deployment commands are
unchanged. Image qualification verifies both the promised commands and the absence
of the unused plugins.

This removes unused executable code, not a scanner finding by policy: the image
scan retains its severity threshold, failure exit code and treatment of unfixed
findings. A module appearing in a binary's build metadata is not proof that every
package in it was compiled; package and symbol analysis supplements the image
report, without creating an implicit exception.

## Amendment — 23 November 2026: what the repository mutes is read too

**Measured.** On 23 November `pnpm.auditConfig.ignoreGhsas` held two advisories that muted
nothing: GHSA-vfj7-8cjw-p6xm (`braces`) had been withdrawn on 23 October, and
GHSA-g3hv-75wg-m249 (`minimatch`) had seen its range corrected on 4 November to one the
lockfile had left. The weekly run of 16 November was green: the watch did not read the list.
Their review dates, 14 and 30 November, stood in a table cell of `docs/technical/CI_CD.md`. So
did the 31 October review date of nineteen advisories accepted for the wake-word GPU toolbox
from GitHub's global catalogue, three weeks past, and the 30 November one of three peer rules.
The twentieth advisory of that group sat in the watch's register, with a date of its own.
Read that day, the condition those nineteen waited for had arrived eleven days earlier (Gradio
6.32.0 accepts Pillow 13), and above a Dependabot hold a comment still said « ESLint 10 crashes
the eslint-config-next 16.2.x plugin chain at config load » while the workspace ran ESLint 10. A muted gate never reports again, so
nothing says when its reason ends; and a date nothing reads is not a review.

**Decision.** A muted gate is a dated acceptance of the watch, and the watch asks at the source
whether it still mutes anything.

- **A fifth source, what the repository itself mutes**: the advisories `pnpm audit` is told to
  skip, the peer ranges `pnpm.peerDependencyRules.allowedVersions` allows, the updates
  `.github/dependabot.yml` holds back, the Dependabot alerts dismissed on GitHub — by a person
  or by a triage rule, which has a state of its own — and the advisories accepted in writing
  that no repository source reported. Each advisory is read in GitHub's global database
  (`GET /advisories/<ghsa>`), through the one range reader.
- **What mutes nothing is removed, never accepted.** An ignored advisory that is withdrawn,
  unknown to the database or left with no version of `pnpm-lock.yaml` inside its range, a peer
  rule naming no exact locked version and a hold naming no package of its ecosystem's
  lockfiles are findings of a kind no acceptance can carry (`unused-exception`).
- **What still mutes is dated, on a key that holds what can change.** Every locked version an
  ignored, dismissed or accepted advisory still names is an `advisory` finding like any other;
  a peer rule is a `peer-rule` one referenced by the range it allows, a hold an `update-hold`
  one referenced by everything it holds back, an engine a `browser-engine` one referenced by
  the Debian release it is installed on. A rule widened, a hold extended, a second image on
  another release: each is another decision, which the old acceptance does not cover.
- **A hold is written for the major it holds at** (`npm:eslint@10`), the one its lockfile
  resolved in the directory the hold is written for — a specifier names none (`>=9 <11`). The
  day the workspace crosses that major the written reason no longer names what is held, and is
  read again; a package on two majors is two holds.
- **The offline half is a pull-request gate** (`undated` and the inventory, read by
  `test_dependency_watch.py`). It refuses a mute with no dated acceptance — for an ignored
  advisory, an acceptance naming a version `pnpm-lock.yaml` holds — and a gate muted where the
  watch does not read: a setting (`ignoreCves`, `allowAny`, `ignoreMissing`), the same settings
  written in `pnpm-workspace.yaml` (pnpm reads them there and lets that file win), a package
  extension that rewrites a peer range, a hold in an ecosystem the inventory does not hold
  (npm and pip are read). And it refuses a tracked dependency file the inventory does not
  read (`READ_FILES`).
- **Doubt never removes**: an advisory the database does not answer for, a list of alerts the
  token cannot read or whose rows are not alerts, and an alert dismissed on a file the
  inventory does not hold are named unread and fail the run; none becomes « to remove » or
  « nothing dismissed ». An acceptance no finding matched is « to delete » only in a run that
  read everything: in a partial one its finding may sit behind the source that did not answer.
- **A review coming due is announced** (`Reviews due within 14 days`): fourteen days ahead the
  report names it, without failing. It is read where the report is printed — every release, and
  the weekly issue whenever the run is red for another reason.
- **The prose registers are gone**: the « Accepted advisories » table of `CI_CD.md`, the
  review date of the peer rules, the review date of the GPU toolbox's global advisories, the
  reasons that lived in comments of `dependabot.yml` alone.

**Defects of the browser-engine source, found by the same reading.** The engine was judged on
the first Debian line of the inventory — the wake-word toolbox's bookworm base, which installs
no browser — instead of the release of the image that installs it (`chromium_bases`); and on
the stable channel alone, where a major ends the day its successor ships, while one milestone
in four keeps receiving security builds on Chrome's Extended Stable channel (`extended_majors`,
read from chromiumdash: 152, then 156). On 23 November Debian 13 shipped 156.0.8078.108 that
very day and the watch called the engine twenty days out of support. A major that channel
leaves is supported until its last build there (`extended_left`): Debian's days to follow are
counted from that day, and the report prints it. An install the reader does not recognise
would have left no engine to judge — « 0 of 0 read », a complete run. An inventory with no
engine now names chromium unread, and the run fails.

**The cold review of 24 November.** An independent adversarial reading of the change, each
suspicion confirmed by experiment before it was reported, found thirteen defects in it; every
item above that says « referenced by », « where the watch does not read », « in a run that read
everything » or « named unread » for a file answers one of them. Two more were older than the
change and now decided what it removes: an npm prerelease was read as its release
(`2.0.0-next.7` stood outside `< 2.0.0`; `1.2.3-0` was PEP 440's POST-release), and a 404 on a
later page of a listing filed its repository as gone. Two lockfiles were tracked and read by
none of the repository's gates — `tools/lia-motion/package-lock.json` (302 packages at the
time) and the wake-word toolbox's
pinned reference: both are in the inventory, and the first reading of the first one named an
advisory no gate had shown (`postcss-selector-parser` 7.1.6 under css-loader,
GHSA-67xj-gfww-g738), fixed that day. The wiring of the new sources into the run had no test:
twenty-five mutants of the script, written outside the repository, are each killed by a
failing test of the suite (`scan` handing the alerts over, the run failing on an unread
source, the day a review date ends).

**The second cold review of 24 November.** A second independent reading of the whole script
found four defects of behaviour, and nine mutants the suite let live.

- **A repository GitHub no longer serves counted as read.** An advisory accepted from it alone
  was filed « delete them » in a complete run. It is now kept (`Verdict.unverifiable`), and
  the report tells a repository that answers 404 from none published.
- **A short comparator was read as one exact version.** `^4.0.0` was « exactly 4.0.0 » and
  missed 4.2.0, and `!=` was skipped in silence. `^`, `~`, `~=` and `A - B` are written out as
  the bounds they mean; any other sign is kept for a person.
- **A package's key named no file.** An acceptance written « development tooling only » kept
  matching the day its version entered the application's lock. A package finding now names the
  files that hold its version (`where`, in its key), every advisory acceptance carries them,
  and a pull request fails when they move (`test_every_advisory_acceptance_names_the_files_that_hold_its_version`).
- **What the images install and are built on was half read.** The pip every API image
  bootstraps reached no lockfile and was read by nothing. A Debian release was read from
  `python` images alone, so the database's and the sandbox's bookworm were judged through a
  development toolbox, and the sandbox's Node 26 not at all. Each is now read
  (`dockerfile_pip`, `_IMAGE_LINES`), and a guard holds the lists of Dockerfiles and compose
  files complete.

The same reading found smaller defects, each fixed with its test:

- an acceptance past its review date was hidden among « not judged » in a partial run;
- a hold was « known » by any lockfile of its ecosystem, a wildcard always, and a dependency of
  a dependency was held at no major. A hold is now read in its own directory and ecosystem;
- a peer rule every locked peer already satisfies muted nothing and stayed a decision. It is
  now removed, read against the range the package declares in `pnpm-lock.yaml`;
- a `|` in a reference broke its table row;
- an unlisted Debian codename was reported « StopIteration: » and nothing else.

Measured the same day on a real run: about ten minutes, 2,950 requests, 1,083 of them to
GitHub — above the 1,000 an hour the workflow's token is granted, so the weekly run would have
left its last ones unread. GitHub's quota, once spent, is now waited out (at most 65 minutes;
the workflow allows 90), every worker with the one that hit it. A transient 401 (3 of the
1,083) is asked once more.

**The third cold review of 25 November** read the fixes above and proved, by experiment, what
no test held. The quota's two waits added up: a worker slept holding the pacer's lock, and the
next hold, taken after it, added its whole wait to the first, past the workflow's 90 minutes.
A pacer now reserves its start under the lock and sleeps outside it, and a hold reads its
deadline before taking the lock. A comparator before a wildcard was dropped (`< 3.x` read « the
3 line »); it now compares with the line, as node-semver reads it. A prerelease after `^` or
`~` landed on the upper bound (`^5.0.0-rc.0` read `<6.0.0-rc.0`); it now stays on the lower
one, and an upper bound excludes the next line's prereleases (`<6.0.0-0`). A package's two
spellings (`Pillow`, `pillow`) are one, and the Debian image's own tag and a fully qualified
reference (`docker.io/library/python`) name their lines. Each fix carries its test; twelve
mutants of the night's code, written outside the repository, each fail one.

**Not verified.** The weekly workflow reads the dismissed alerts with `vulnerability-alerts:
read`. GitHub's workflow syntax documents the key (« For Dependabot alerts, use the
vulnerability-alerts permission », read 24 November); what only its next run exercises is the
read itself, and the wait for the quota: a token that cannot read them answers 403, which the
report names. The listing was read on 23 and 24
November with a personal token (46 alerts dismissed by a person, all on the GPU toolbox's
lock; none by a rule).

**Not covered.** `pnpm.overrides` keeps its register of reasons in `CI_CD.md`: an override pins
or floors a version, it mutes no gate. Scanner flags written in the Taskfile (`--audit-level`,
a Trivy severity) and settings of `.npmrc` are not exceptions of a list and are not read. A
hold in an ecosystem other than npm and pip is refused, not read. Between two labels PEP 440
does not know (`canary`, `next`), prereleases of one release are ordered by label, then by
number: close to semver, not semver.


## Amendment — 3 December 2026: the alerts nobody opened are read, and an exception leaves the day its fix installs

**Measured.**

1. **Twenty-two code-scanning alerts sat open on `main`**, thirteen for five days (ADR-326,
   amendment of the same day). The ruleset of `main` requires the analyses to RUN, not to be
   clean, and a push by the owner passes it: nothing read the open list.
2. **An acceptance had been written from ranges.** That morning's release accepted twenty-eight
   advisories of `tar` 7.5.24 — « fixed only in the 8.x line, a major outside the CLI's declared
   range, under the 60-day major cooldown » — and muted the eighteen GitHub rates high. A
   cooldown never applies to a security fix (D4), and the bar for an exception is a fix that
   cannot be installed, « proven by running the toolchain, not by reading version ranges »
   (SECURITY.md). Run that evening: Capacitor's command line calls node-tar at two places, both
   `extract({ file, cwd })` on its own bundled templates, and its five archives land identically
   under 7.5.24 and 8.1.2 — on Linux and on Windows, file by file (path, size, mode, SHA-256).
   The watch, read again, already named a twenty-ninth advisory (GHSA-hjrx-998g-jwmr): accepting
   one by one on a line that publishes one a day never ends.
3. **Of fourteen open Dependabot pull requests, none could merge as proposed.** Two were
   overtaken by `main`; two moved a runtime line that is a migration of its own (the web image's
   Node 26 has no Corepack, the application declares Python `<3.15`); the rest were incomplete
   by construction (below) or grouped against themselves — `vitest` 5 and `@vitest/coverage-v8`
   5 each red alone, the e2e group proposing the TypeScript 7 and `@types/node` 26 the workspace
   holds back.

**Decision.**

- **A sixth source: the code-scanning alerts left open on the default branch**
  (`open_code_scanning_alerts`). Each is a finding of a kind no acceptance can carry
  (`code-scanning-alert`, outside `KINDS` like `unused-exception`): it is fixed, or dismissed on
  GitHub with its written reason, after which it is no longer open. A listing the token cannot
  read is named unread and fails the run; the workflow reads it with `security-events: read`.
- **The `tar` exception leaves the day it was written.** The override moves to `^8.1.2`,
  `pnpm.auditConfig` is gone, `pnpm audit` reads no advisory at all, and twenty-seven of the
  twenty-eight acceptances leave the register. The twenty-eighth follows the pin instead:
  GHSA-276f-qhr9-5cp8 names no patched release, so no version ever leaves its range. Measured on
  the shape it describes (a link whose target passes through an earlier link of the archive),
  7.5.24 lays the link down and the kernel resolves it outside `cwd`; 8.1.2 refuses it. Only the
  run that reads the network said so: the guards were green with all twenty-eight gone, and the
  first full run named it again.
- **The shells are built on every change of the root lockfile** (`mobile-shell.yml`): an
  override that moves the command line's own dependencies changed those builds without touching
  `apps/mobile`, and nothing ran them.
- **Dependabot proposes what can pass.** `vitest` and `@vitest/*` move as one group, majors
  included; `/apps/web/e2e` carries the workspace's two holds under the same acceptances.

**Not covered.** A hold outside npm and pip is still refused, so a runtime line an image pins
keeps being proposed monthly and is closed by hand with its cause. A pull request on an image
stays incomplete by construction: the versions the documentation quotes, the self-host
catalogue, the CI's service images, `NODE_VERSION` and its digests each have one owner, which
Dependabot does not write. It signals; the lot is made by hand.

**Not verified.** The read of the open alerts by the workflow's own token, and the first Mobile
Shell builds on `tar` 8: both start with the push. An alert a release's own push raises is read
by the next run, never by the run that precedes that push.

## Amendment — 25 December 2026: the age of the model registries is read too

**Measured.** The model catalogue vouches for what a model can do from two public registries
vendored in the tree ([ADR-244](ADR-244-LLM-Catalogue-Truth.md)), and nothing refreshes them. On
24 December the copy was 123 days old. One warning existed, in the unit suite, from the 120th
day: it was read by the session that happened to run the suite, which told the owner. Four of
the models production still offered had passed the retirement date their vendor announced.

**Decision.** A seventh source, read offline: the age of that copy (`registry_snapshot_finding`).
Past a month it is a finding of its own kind, `registry-snapshot`, which names the three commands
that settle it: `task llm:catalogue:fetch`, `task llm:catalogue:sync` and
`task llm:catalogue:correct`. It is settled like the others: refreshed, or postponed in
`dependency_watch_accepted.json` with a reason and a review date. Its reference is the day the
copy was fetched, so a postponement never covers the next one. A copy that no longer says when it
was fetched fails the run.

**Why here.** A refresh moves what the catalogue vouches for, and a person reads its diff: what
was missing is the reminder, and this run already reaches the owner where they look, weekly and
at every release.

**Not verified.** The first weekly run that names it: a copy fetched on 24 December is due from
24 January.
