# The Claude CLI as LIA's operations intermediary — Implementation Plan

> **For agentic workers:** executed INLINE by the owner's request (no subagent), lot by lot, TDD,
> with a cold adversarial review at the end of every lot. No git action (the owner commits).
> The journal at the end of this file is the resume point after a context loss: read it first.

**Goal:** an administrator drives the production host from the chat (phone included) through the
Claude CLI: read anything, analyse in depth, act (restart, relaunch, clean) under a confirmation
that shows the exact commands, and never lose an answer — even when the action restarts LIA.
An administration screen sets the CLI's credential and updates the CLI.

**Origin:** the production incident of 2026-12-06 (three confirmed DevOps tasks, the CLI ran, the
person got « Action executed » and no answer) and the owner's reframing of the feature. Analysis,
evidence and decisions: memory `project_devops_cli_output_dropped_2026_12_06.md`.

**Owner decisions (2026-12-08):**

- Q1 — a read-only inspection runs WITHOUT a confirmation card (revises FN-1, ADR-149 §4).
- Q2 — a dedicated host account is created by LIA's install script; the procedure is documented in
  the installation guide; no password, key or address in git, documents or scripts.
- Q3 — the hard list is accepted (nothing destructive, no secret read), EXCEPT rebooting the host,
  which stays possible under confirmation.

## 1. What lot 0 measured (CLI 2.1.287, production container, 2026-12-08)

| # | Fact | Evidence |
|---|---|---|
| M1 | `--restricted --tools "Bash,Read,Grep,Glob"` leaves exactly those four tools, ignores user/project/local settings, keeps `--settings` | probe A, `init.tools` |
| M2 | A `PreToolUse` hook given by `--settings` runs in print mode; it receives `tool_input.command`, `tool_use_id`, `session_id`, `cwd`; it inherits the CLI's environment (a policy travels in an env var) | probe A, hook log |
| M3 | A hook answering `permissionDecision: "allow"` runs a command NO allow rule matches, simple or compound, matched by exact string | probe B, calls 1-2 |
| M4 | A hook answering `deny` blocks a command an allow rule matches; the call is listed in the result's `permission_denials` beside the native refusals | probe B, call 3 |
| M5 | A `--disallowedTools` rule beats a hook `allow` | probe B, call 4 |
| M6 | A native refusal is a `system/permission_denied` stream event and a `permission_denials` entry carrying the exact command and the model's own `description` | probes A-B |
| M7 | `--include-hook-events` adds `system/hook_started` / `hook_response` (stdout, exit code) to the stream | probes A-B |
| M8 | `--session-id <uuid>` then `--resume <uuid>` continue one session | probes A-B |
| M9 | The stream carries `rate_limit_event` (status, window, utilization, reset instant) | probes A-B-E |
| M10 | `--max-turns` is accepted but absent from `--help` (undocumented); `--max-budget-usd` exists, not characterised (the probe stayed under its ceiling) | probes B, E |
| M11 | `claude auth status` answers `loggedIn: true` from the mere presence of the token: it proves nothing about validity | probe E |
| M12 | Non-JSON notices can precede the stream on stdout (missing `~/.claude.json`) | probe A |
| M13 | Host: Debian 13, Python 3.13, passwordless sudo for the operator, sshd `Include` drop-ins + `AllowUsers`, `KillUserProcesses` default (no), the deployment directory is `0700` and its `.env` `0600` (unreadable by another account), monitoring ports on loopback | host inspection |
| M14 | The API container reaches the host's sshd through the Docker bridge | probe of 2026-12-06 |

Earlier probes (2026-12-06): a refused command comes back in `permission_denials` with
`subtype: success`; resuming the session with the command allowed runs it.

## 2. Target architecture

```
chat turn ── inspect tool (read, no card) ──┐
          └─ act tool (draft: exact commands) ─ confirm ─┐
                                                          ▼
                              DevOpsRunService (API)  ── devops_runs row (durable)
                                                          │  gate protocol (JSON lines)
                              local subprocess (dev)  /  SSH forced command (host)
                                                          ▼
   host kit (root-owned): gate ─ start → detached runner ─ claude -p … (hook = policy)
                                 follow / result / info / cli-update / selftest
```

**Host kit** (`infrastructure/claude-cli/host/`, installed root-owned under `/opt/lia-ops`;
standard library only, proven on Python 3.10, 3.11 and 3.14):

- `lia_ops/gate.py` (`bin/lia-ops-gate`) — the ONE entry (SSH `ForceCommand`, or a local
  subprocess in dev). Verbs: `info`, `start` (request on stdin, credential included, never on
  argv or disk), `selftest`, `follow <run> <offset>` (progress events as they come, then the
  verdict; `more` + offset when its window ends), `result <run>`, `check` (hard commands, added
  patterns), `cli-update [version]`. Answers are JSON lines; a refusal is a code and a field,
  never the refused content.
- `lia_ops/runner.py` (`bin/lia-ops-run`) — the detached runner: one run bounded by its wall
  clock, the credential scrubbed from every stored line and from the verdict, `verdict.json`
  written whole or not at all. It inherits the run lock (`lock.py`, `flock`): « busy » and « is
  it alive » have no stale answer.
- `lia_ops/hook.py` (`bin/lia-ops-hook`) — the `PreToolUse` hook, declared `onFailure: block`.
  Two answers only: hard rule → deny (never approvable); exact approved string → allow. Anything
  else gets no answer (the CLI's own engine applies the read rules); a tool that is not Bash is
  denied; any failure answers deny.
- `lia_ops/stream.py` — the ONE reader of the CLI's stream: progress events and the verdict.
- `lia_ops/selftest.py` — four harmless canaries, one per outcome (read rule, approval, native
  refusal, hard refusal). The host remembers the result with the CLI version and the kit's
  fingerprint (R23); the gate starts no run until THIS kit has passed on THIS CLI.
- `lia_ops/get.py` (`bin/lia-ops-get`) — one GET to a loopback service, read-allowed; `curl` is
  not.
- `policy.json` — read rules (the CLI's syntax), hard regexes with a reason, deny rules as a
  second layer (each one a hard class). The API only ADDS (extra read patterns, checked;
  per-run approved commands, each refused when hard).
- `context.md` — the CLI's operating context, appended to its system prompt on every run.
- `install.sh` — idempotent, root: account (no password), kit swapped in whole, sshd drop-in
  (`AllowUsers` only on a host that already names its accounts; `Match User`: `ForceCommand`,
  root-owned `AuthorizedKeysFile`, no TTY, no forwarding, no rc), sudoers for the reboot alone,
  LIA's key pair and the pinned host key written to a directory the operator names, the CLI's
  native install at `CLI_VERSION` when the account has none. It records what its first run was
  told (`/etc/lia-ops/install.conf`): run again with no argument, it updates that installation.
- `update.sh` — what a deployment runs, as the operator: nothing when the installed kit is the
  shipped one, else the installer with no argument (R27). Ends on one word for its caller.

**Why a hook and not allow rules for approvals:** an allow rule is a glob (`*` over-matches, the
rule syntax owns the escaping) and its semantics are the CLI's; a hook compares the exact string
and its code is ours, tested offline. The read decision stays the CLI's (it decomposes compound
commands; re-implementing a shell parser would be the risk).

**What a verdict states** (the kit is the ONE producer, the API the reader): `status`
(`succeeded | failed`), `error_code` (`auth | rate_limited | provider | timeout | cli_error |
policy_inactive | launch_failed | interrupted`), `report` (withheld when the policy was not
enforced), `session_id`, `commands` (`ran | failed | refused | never | unknown`), `denied`
(`approvable` only when the hook met the command and let it pass AND an approval could carry it
as typed; else a rule: a hard one, `cli-refused`, `unchecked`, `not-one-line`, `too-long`),
`refused_tools`, `duration_ms`, `cli_version`, `model`, `stderr_tail` on a failure, `selftest`
on a self-test. It also states `rate_limit` and `cost_usd`, which the API neither reads nor
keeps (R21).

**API side** (`domains/devops/` for persistence/admin, `domains/agents/devops/` for the tools):

- `devops_runs` — one row per run, written before the launch, settled from the verdict; report and
  commands encrypted at rest.
- Recovery — a run whose follower died (boot attested dead, ADR-378) or detached is settled from
  the host's verdict by a leader job, and its result delivered durably (archived message +
  notification). A run unknown to the host settles `lost`: said, never guessed.
- Tools — `claude_server_inspect_tool` (policy `read`, direct) and `claude_server_act_tool`
  (policy `draft`: the card lists the exact commands; the executor resumes the session with them
  approved). One report card for both paths.
- Draft results — every draft type DECLARES its result channel (`act | body | step_report`),
  boot-asserted; the body is drawn on the card and read by the model through a bounded view.

## 3. Lots

### Lot 0 — measurements (done above; host items S3-S6 join lot 2's host bring-up)

### Lot 1 — a draft's result always arrives (transport-independent)

- [x] 1.1 Result channel declared per draft type beside `DraftSourcePolicy`; boot assert; DEVOPS_TASK
      = body.
- [x] 1.2 `ResultSpec` body: drawn by the HTML card (native disclosure, monospace, wraps) and the
      Markdown surface; nothing clipped.
- [x] 1.3 Bounded model view of a result body (token budget setting, stated cut).
- [x] 1.4 The CLI result is read whole: `is_error`, `subtype`, `permission_denials`, non-JSON
      preamble (M12); a failure is a failure (ADR-303); the session id is shown and reusable.
- [x] 1.5 Post-response extractions skip an operations report.
- [x] 1.6 `requires_admin` is read by the turn catalogue (D5).
- [x] 1.7 The reattach race after a HITL question (D6).
- [x] 1.8 Cold adversarial review, gates, journal.

### Lot 2 — host kit, gate transport, durable runs

- [x] 2.1 Kit: policy + hook (offline tests over a command corpus).
- [x] 2.2 Kit: runner (fixture streams from lot 0) + gate verbs.
- [x] 2.3 Kit: `install.sh`, `CLAUDE.md`; host bring-up; S3-S6 measured for real.
- [x] 2.4 API: gate client (local / SSH, host key pinned), protocol version check.
- [x] 2.5 API: `devops_runs` model, migration, repository (integration tests on PostgreSQL).
- [x] 2.6 API: run service (launch, follow, settle), progress on the side channel (D7).
- [x] 2.7 API: recovery job + durable late delivery.
- [x] 2.8 The CLI leaves the production image; compose, deploy script, Pester.
- [x] 2.9 Cold adversarial review, gates, journal.

### Lot 3 — tiers

- [x] 3.1 Inspect tool (direct, read) + report card (registry item).
- [x] 3.2 Act tool (draft with exact commands) + executor (resume, approved commands).
- [x] 3.3 Catalogue, taxonomy, effect labels, treatment labels, timeouts, i18n.
- [x] 3.4 Prompts: tool descriptions, run task templates (versioned files), host `CLAUDE.md`.
- [x] 3.5 Cold adversarial review, gates, journal.

### Lot 4 — administration, observability, documentation

- [x] 4.1 Credential (write-only, encrypted, DB over env), test run (the host's self-test, R31).
- [x] 4.2 CLI version / update + self-test; host kit status; effective policy. Extra read
      patterns: supported by the kit, not exposed (R32).
- [x] 4.3 Run journal (exact count, paged).
- [x] 4.4 Web: admin section, hook, six locales, phone first.
- [x] 4.5 Metrics, panel, alert.
- [x] 4.6 ADR, guides (installation included), INDEX, ADR index, maps (six languages), FAQ,
      env templates and the four live files (the demonstrator's four too, R51), CLAUDE.md budget.
- [x] 4.7 Cold adversarial review, gates, journal.

### Lot 5 — final review and proofs

- [x] 5.1 Whole-change adversarial review (self-review: inline by the owner's instruction).
- [x] 5.2 `task lint`, unit fast, agents, frontend, migrations replay, deploy tests.
- [x] 5.3a Proofs that cost nothing: the kit on a real host (lot 2.3: read, approval, hard
      refusal, detach across a disconnection, token invisible), the hermetic installer, the
      hermetic browser journey, the real application in the development container.
- [ ] 5.3b The two PAID proofs, waiting for the owner's word: a real self-test of the reference
      host, then a real journey from the chat (an inspection, a confirmed action, an action
      that restarts LIA).

### Lot 6 — the owner's red line (2026-12-09)

The owner, after a database read was asked for approval and never reached a card (08/12
23:37, journal): « la seule chose sur laquelle je suis prêt à faire des concessions c'est se
prémunir de suppression et tout ce qui peut être destructeur → ligne rouge ; souple sur toutes
les lectures et credentials ». Then: non-destructive acts keep their card; no masking of
secrets (only administrators reach the tools: verified, the domain's `requires_admin`, the
tool's gate, the confirmed card's gate). Rulings R60-R66.

- [x] 6.1 Kit `lia_ops/reads.py`: a read is judged on the command's STRUCTURE — every simple
      command of a compound one (pipes, lists, `$(…)`, backticks, `docker exec`, `sh -c`,
      `xargs`, `find -exec`) a read-only program called a read-only way, no redirection that
      writes a file; what it cannot parse is not a read. Tested both ways.
- [x] 6.2 Kit hook: hard list (on a proven read, its skeleton, quoted data blanked; writes-only
      rules skipped) → approved string → proven read ALLOWED → no answer. The CLI's own read
      rules leave `--allowedTools` (`Bash(ip *)` let `ip link set` through); what the gate
      publishes as « runs with no approval » comes from `reads.py`.
- [x] 6.3 Kit policy: `secret-read` withdrawn; `self-tamper` judges writes only; every `rm`,
      `rmdir`, `unlink`, `truncate` is destruction; destructive `git` and package removal join
      the list; `INSERT INTO` leaves `data-write` (a card, R63).
- [x] 6.4 Kit self-test: the hard canary becomes a removal under the kit's directory (absent,
      root-owned: harmless should the net be down), refused by `filesystem-destroy`.
- [x] 6.5 Kit: `sql_reader_roles` in the policy; `psql` under such a role is a read (the server
      refuses every write), its client meta-commands held to a read-only set.
- [x] 6.6 API: migration creating the reader role (`pg_read_all_data`, `pg_monitor`), skipped
      with a notice where the migrating account may not create it (`b8f3c61d2e47`, applied in
      development, down and up again: reads, refused writes, refused `CREATE`).
- [x] 6.7 Kit `context.md`: reads and credentials are free, the database through the reader
      role, an act waits for its card, destruction never runs.
- [x] 6.11 The owner, 2026-12-09 01:02: « le principe vaut pour tout l'environnement et
      briques techniques ». The judge reads each brick's own reading tools (`alembic`,
      `promtool`, `amtool`, `logcli`, archives listed, `sysctl`, `smartctl`…; `sqlite3`
      withdrawn by R67), and the red line covers what destroys through a service's API (an
      HTTP DELETE, Prometheus' and Loki's deletions), the host's network configuration and
      backups.
- [x] 6.8 API: an inspection whose run ends on approvable commands returns their card itself,
      in both engines (the pipeline cannot chain the act tool after the fact).
- [x] 6.12 The cold review's adversarial probe (R67, R68): what passed as a read while
      writing or running, and what destroyed without a hard refusal, closed.
- [x] 6.13 The owner's « es-tu pleinement satisfait ? », answered by a third salvo aimed at
      what a read reaches beyond the host's files (R69): curl's byte protocols, data sent
      out, files written by options, raw connections.
- [x] 6.9 ADR-408 amendment, guide, FAQ (six languages) and knowledge sheet, journal, memory.
- [x] 6.14 The owner's « traite » (2026-12-09): every remaining deny-list becomes an
      allow-list (R70), computed words and the shell's own variables included.
- [ ] 6.10 Gates: kit lint (Python 3.10), kit tests Windows and Linux, devops and API suites,
      the fast unit suite, `lint:docs:preview`, a cold review.

## 4. Rulings

- R1 — Lot order regrouped by layer (lot 1 = LIA core, lot 2 = transport) so nothing written in
  lot 1 is thrown away by lot 2; the only throwaway is the old parser's few lines. Cost if wrong:
  lot 1 alone would not carry D7 (progress), which lands with the gate protocol in lot 2.
- R2 — No `--max-turns` (undocumented, M10) and no `--max-budget-usd` setting (not characterised):
  a run is bounded by its wall clock. The dead `max_turns` configuration key is removed. Cost if
  wrong: a runaway run burns subscription quota for at most the configured timeout.
- R3 — The policy's source of truth is the kit's `policy.json` (root-owned on the host); the API
  holds no rule list and reads the effective policy through `info`. Cost if wrong: changing a
  default rule needs a kit re-install, not an API setting.
- R4 — Approvals are exact strings enforced by the hook; `permission_denials` is the list of what
  may be approved, minus what the hook refused as hard. Cost if wrong: a command the model retypes
  differently is refused again (safe side).
- R5 — No cancel verb: a run is never killed mid-action; it ends by itself or by its wall clock.
- R6 — The credential is passed per run on the gate's stdin and scrubbed from stored output; it is
  never at rest on the host.
- R7 — Item 1.4 (the CLI's result read whole: `is_error`, refusals, a noisy stdout) is delivered by
  lot 2's verdict: the runner becomes the ONE reader of the CLI's stream, and the old parser is
  deleted there rather than rewritten first. Cost if wrong: between the two lots (never deployed in
  that state) a CLI error still reads as a success.
- R8 — A returned answer is shown under the card as untrusted Markdown (`untrusted_markdown`), not
  as a card block: a report has headings and command output, a block would show its source. The
  model reads a window of it as external content, under the budget ONE tool result may take
  (`read_window_budget`), through the archived message's model view — no new setting. Cost if
  wrong: a report longer than that budget is read in part by later turns (the cut is stated).
- R9 — The reattach race (D6) is closed at its reader: a stream that said `done` on a page is never
  rejoined by that page. The server's execution lifecycle (ADR-378) is left alone. Cost if wrong:
  none seen — a stream id is one invocation's, minted per admission.
- R10 — `startup/registries.py` had crossed its size cap (another lot's additions); the four draft
  asserts moved to `startup/registry_drafts.py` (behaviour kept, tested). `response_node.py` returns
  under its cap by extracting what a card-answered turn says (`card_answer_text`).
- R11 — The kit does NOT set `CLAUDE_CODE_SUBPROCESS_ENV_SCRUB`. On Linux it puts every command in
  the CLI's sandbox (documented, and measured: it needs bubblewrap): an isolated PID namespace
  (`ps`, `top` blind to the host), no privilege change (no `sudo reboot`), filesystem isolation no
  setting lifts — the reads and the one privileged act the owner asked for. So the tools'
  environment holds the credential. What protects it: the hard rule refuses the recognisable reads;
  the runner replaces the literal credential in everything it stores or returns; nothing reaches
  the network without the administrator's approval of the exact text — and a command that carries
  the credential can never be approved, since LIA only ever sees it redacted. Cost if wrong: a
  prompt-injected run could show the model its own credential; it leaves the host only through a
  transformed form an administrator approves.
- R12 — No guarded class in the policy (dropped from the first design): two answers of the hook
  only. A read rule the CLI applies is a read; everything else waits for an approval.
- R13 — A run is offered Bash alone. `--restricted` confines the file tools to the working
  directory (documented), so they add nothing an operations task needs, and one tool means one
  place where a call is judged.
- R14 — A refused command is approvable only when the hook met it and let it pass (measured: the
  hook is called before the CLI's own rules, for every call). No hook line → `unchecked`, never
  offered: a broken kit says it is broken instead of asking for approvals that change nothing.
- R15 — The Claude CLI is installed for the operations account by the vendor's native installer
  at the kit's `CLI_VERSION`, never downgraded by a re-install; an update is the CLI's own
  (`claude update`, `claude install <version>`), followed by a self-test before any run. The apt
  repository (a root-owned binary) was set aside: Debian-family only, and an update would need
  root. Cost if wrong: the account can replace its own CLI — through an approved command only,
  and the hard list refuses the recognisable spellings.
- R16 — `--max-turns` is documented (the first reading, from `--help`, was wrong) and still not
  used: it would cut a deep analysis at an arbitrary count. R2's bound stands: the wall clock.
- R17 — Live progress keeps the product's rule « counts, never words » (owner request
  2026-10-24): one `execution_step` per command the CLI starts, under the tool's label, which
  the client already adds up. The commands themselves are shown by the result. No new block in
  the chat. Cost if wrong: during a long run the person sees a count, not the command.
- R18 — Two tools, both `tool_category="readonly"`: `claude_server_inspect_tool`
  (`mutation_policy="read"`, owner decision Q1) and `claude_server_act_tool` (`draft`, listed in
  `ACTING_WITHOUT_MUTATING_CATEGORY` like the tool it replaces). They keep the live-step label
  `claude_server_task`. Cost if wrong: the semantic validator treats the act tool as a read — its
  confirmation is the draft itself, as before.
- R19 — A run's late outcome goes through the notification door (`NotificationDispatcher`,
  `require_durable=True`, task type `devops_run`, declared outside the per-event grid): archived
  in the discussion it was asked from, pushed, shown live. No channel of its own.
- R20 — `devops_runs` and `devops_credentials` are instance records (GLOBAL in the user data
  map, like the admin audit log): an administrator's export does not carry a host's reports.
  The account's deletion still takes its runs (FK CASCADE).
- R21 — What a run SPENT is recorded nowhere (cold review). The CLI runs on the administrator's
  own Claude credential; owner rule 2026-09-16: the platform never records the cost or the usage
  of a service a person pays with their own key. The verdict's `cost_usd` and `rate_limit` are
  not read by the API; no column holds them. Cost if wrong: the administration screen cannot
  show the subscription window between two runs — a `rate_limited` run still says so.
- R22 — A run told IN its turn is marked delivered in the transaction that closes it (one
  write: the late pass never sees it « closed and untold », so no answer is told twice). The
  price: a worker lost between that commit and the answer reaching the page leaves the outcome
  in the journal only — the general orphaned-turn recovery says the turn was interrupted. The
  case the incident was about (the run restarts LIA) dies BEFORE the close and is told late.
- R23 — The host keeps its self-test with the CLI version AND the kit's fingerprint
  (`lia_ops.kit_fingerprint`: policy, prompts, sources, entries; line endings normalised). A kit
  a deployment replaced owes a new proof, run automatically before the next task. Cost: one
  small-model run of four canaries after each kit change.
- R24 — The hard list was reread adversarially and hardened (each case test-first):
  - closed, reachable WITH NO APPROVAL: `docker inspect --format json` (and `-f json`,
    `{{println .}}`, `{{. | json}}`, `{{.Config | json}}`…) printed a container's environment —
    a format must now be a template, a bare dot or `.Config`/`.Spec` alone is refused;
    `lia-ops-get` on a path that makes a service act (Loki and Tempo stop or flush on a plain
    GET; both are published on the host's loopback);
  - closed, under approval: `sh -c 'env'` in a container, `docker compose … config`,
    `rm --recursive/--force` and options after operands, `find … -delete`/`-exec rm`,
    `journalctl --vacuum-*`, `docker compose up/run/create`, `docker-compose`, plugins, services,
    stacks, a Docker global option before the subcommand, `systemctl --user enable`,
    `systemd-run`, the kit's state directory, a line break as a command separator;
  - loosened, on purpose: `shutdown|poweroff|halt` and `sudo` are refused at COMMAND position
    only — `grep shutdown`, `journalctl _COMM=sudo` are diagnoses, and both need a root this
    account does not have (sudoers allows the reboot alone).
  It remains a net, not a sandbox.
- R25 — An approval is ONE line of visible characters, on both sides (`str.isprintable`): the
  tool refuses a command the card could not show whole, the kit refuses it again, and a refused
  command of another shape comes back as « to propose again » (`not-one-line`, `too-long`),
  never as approvable nor as refused for good.
- R26 — The API splits the gate's answer lines itself, bounded at 32 MiB (cold review, proven
  red): asyncio's reader refuses a line of 64 KiB, asyncssh cut one near 2 MiB — a long report
  would have been the answer that never came back, again.
- R27 — A deployment keeps an INSTALLED kit equal to the one it ships (`host/update.sh`: same
  fingerprint → nothing, no root asked; another → the installer, with the settings of its first
  run, recorded root-owned in `/etc/lia-ops/install.conf`). It never installs one: an account
  and an sshd rule are the operator's deliberate act. The installer leaves sshd alone when its
  rule is unchanged and already loaded. Never fatal to a deployment.
- R28 — The Claude CLI leaves the production image (`Dockerfile.prod` keeps the npm refresh
  only); `docker-compose.devops.yml` gives the API a name for its host and, read-only, the key
  pair the installer wrote. Development keeps a CLI in its image — the stand-in for a host,
  pinned to the kit's `CLI_VERSION` by a guard — with the kit mounted read-only and volumes of
  its own for the runs and the CLI's sessions (no longer the developer's `~/.claude`).
- R29 — Why a command was refused is read in the person's language: `REFUSAL_REASONS`, keyed by
  the kit's rule ids, six languages, held equal to the kit's rules by a guard; a rule a newer
  kit adds is shown in the kit's own words. The model keeps the kit's technical English.
- R30 — A run knows its CLI session before the host is asked (generated up front, recorded with
  the run, kept when the verdict names none): a run cut at its wall clock can be resumed.
- R31 — The wait bounds the waiting, never the writing down of an answer in hand: closes are
  outside the timeout, a claim is given up only once its close is written, and a follower
  cancelled mid-close releases the run (recovery reads the verdict again). A self-test that
  could not start, or whose own run failed, says THAT (`busy`, `auth`…), not « self-test failed ».
- R32 — Read patterns an administrator adds are supported by the kit's protocol (`extra_allow`,
  checked there) and NOT exposed by the API: no screen fills them, so the API field was removed
  rather than left unwired. The baseline gained the read families a host diagnosis plainly needs
  (`docker network|volume inspect`, `systemctl cat|list-unit-files|list-sockets`, `findmnt`,
  `mount`, `timedatectl`, `hostnamectl`, `lsusb`, `lsmod`). Cost if wrong: a host-specific read
  outside the baseline asks for an approval each time, until a kit release adds its family.
- R33 — What the CLI wrote on stderr does not stay on the host (mutation check, proven red): the
  stream is redacted line by line, stderr was not, and its file kept a credential the CLI had
  printed there. Its last words go into the verdict, redacted; the file is removed when the run
  is settled, a dead run's included.
- R34 — The administration routes exist only where the feature is on, and the screen reads their
  404 as « operations are switched off »: a state, never a failed read. Cost if wrong: an API
  unreachable under that exact path alone would read « off ».
- R35 — An act on a host from the screen waits `DEVOPS_ADMIN_WAIT_SECONDS`, under what a reverse
  proxy lets a request live, and the API PUBLISHES how long it may take
  (`host_act_wait_seconds`): the page waits that long plus a margin, so a self-test or an update
  still under way is said « pending » / « unknown », never a failure cut by the page. Cost if
  wrong: a proxy with a shorter limit cuts the request; the journal still says how it ended.
- R36 — The audit line of an act is written BEFORE the host is asked, in a short transaction of
  its own: an act can fail, it cannot go unrecorded. The price is a line for an act a host then
  refused.
- R37 — An administrator's close asks the host first (`recovery.close_by_operator`, the one
  door): a verdict closes the run, « still running » and a follower that holds its liveness lock
  leave it open, and only a run nobody can speak for is closed `lost / abandoned` — the person
  who asked is told so. A host that is declared but silent at that instant counts as « cannot be
  asked », and the confirmation says it. Cost if wrong: a verdict the host would have given
  later is never read.
- R38 — No « pinned version » setting on LIA's side. The version to install is a value checked
  against one pattern by the route and again by the kit; the screen offers the CLI's own update
  and, when the host runs another CLI than the one the kit was measured on, that version.
- R39 — Three alerts, all on what nobody is told: an outcome untold, a run open past the longest
  a host lets one live, a pass that no longer completes. None on a refused credential: that
  failure is told at once, with its reason, to whoever asked. The figures are set from the rows
  by the leader's pass; its stamp is exported at zero where the pass is registered, so « never
  ran since boot » is an age too.
- R40 — The four panels joined dashboard 19 (delegated work) as a row: four panels do not make
  a dashboard.
- R41 — A failure's sentence is worded by the server, from the one table the chat's late
  messages read (`core/i18n_devops`), in the administrator's declared language. The screen words
  only its own vocabulary (states, kinds, checks, decisions), held equal to the API's by
  `test_operations_frontend_sync.py`.
- R42 — The product addresses the person informally: the 43 sentences of lots 2-3 that did not
  were converted, and `test_i18n_devops.py` holds the table to that register.
- R43 — The journal's list carries facts; a run's words are read when it is opened, as text,
  never as markup; a stored content this build cannot read is said unreadable, never served as
  an empty run.
- R44 — No count of commands is shown for a run still open (found at the image): nothing is
  known of it yet, « 0 command » would be a claim.
- R45 — A control the person pressed and that leaves hands the keyboard on (cold review, each
  case test-first): the form of the credential takes it from the button that opened it and gives
  it back to the button drawn in its place; Remove and « Install the measured version » hand it
  to their neighbour; a decision's outcome is said where « Close this run » stood and takes it.
- R46 — A refused command is `warning`, not grey (found at the image): nothing is broken, the
  person may have to decide, and grey is reserved for what is inactive.
- R47 — ADR-407 is claimed by another session's code and has no file yet. This change took
  ADR-408; the public sentence about the numbers with no file is left as the counting tool
  writes it.
- R48 — With the feature on and no host declared, the two tools stay offered to administrators
  and answer « no host is declared »: the one way an administrator learns what the feature
  needs. Cost if wrong: a planner detour for an administrator who never installed a kit.
- R49 — An operator's close judges the follower at the ONE door (`dead_boots`), like every
  other reader (found by the full unit suite: `test_orphan_work_guard`, red on a direct reading
  of the lock): the decision stands in for a CLAIM's missing attestation, never for a death's.
  The taking is one conditional statement (`take_over`), no check before it. Cost: with the
  attestation switched off, or while this worker has just started, a run whose follower died
  stays its follower's — the screen says so, and the runbook says what to do (a worker alive
  but following nothing is ended by restarting the API).
- R50 — Every endpoint of `/admin/devops` CALLS `require_superuser` (found by the full unit
  suite: `test_admin_routes_are_guarded`, which proves coverage by reading that call): the
  router-level dependency this change had written proved nothing to that guard, and the guard
  is not the thing to change.
- R51 — The three settings this change adds are written in the demonstrator's four files too
  (two templates, two live), in the block of what is inert while `DEVOPS_ENABLED=false`, at the
  code's defaults (owner's standing rule; found by the mechanical census of lot 5). The live
  files were replaced only after Compose resolved the candidate to the same configuration plus
  those three keys; their copies of before are kept outside the repository.
- R53 — An update of the CLI is done when the CLI states its version afterwards, never from the
  update's exit status (the owner's dev test, 2026-12-08: « Successfully updated », exit 0, a
  CLI that no longer started — the screen said « updated », the next self-tests
  `launch_failed`). The kit says `ok: false` with `cli_unusable` (or `cli_error` when the update
  itself failed); the API never says « updated » without the version it left, whatever kit
  answers. Cost: none seen — an update the CLI performed but cannot state is reported failed,
  which is what it is for every run that follows.
- R54 — The kit's installer takes a CLI that no longer states its version for no CLI, and
  installs the measured version again (unless told `--skip-cli`): « run the installer again »
  is then a true repair. Cost: a `--version` that fails for another reason reinstalls the
  measured version — a downgrade an update can redo.
- R55 — The dev image allows the CLI package's install script in npm's GLOBAL configuration,
  not only on its install line: the CLI's own update reinstalls through npm with no flag, and
  npm 12 skips every install script unless allowed. Proven in a throwaway container of the
  image: 2.1.287 → 2.1.337, the CLI starts, the kit says so.
- R56 — The credential's form links, for the kind chosen, to the vendor's page in the reader's
  language (Claude Code's `authentication` page for a subscription token, the platform's
  `get-api-key` page for a key; each URL answered 200 in the six languages on 2026-12-08, `zh`
  → `zh-CN`). No « connect your subscription » flow: that would make LIA offer a Claude.ai
  login, which the vendor's published terms reserve to products it approved (Claude Code docs,
  Agent SDK overview and legal and compliance, read 2026-12-08; press reports of a later
  change could not be confirmed). The token stays the CLI's own (`claude setup-token`), minted
  by the vendor's CLI where a browser is. An instance whose administrators are not the
  subscription's holder is better served by an API key.
- R57 — A CLI that states no version is said « not answering » on the host's card, never « not
  installed »: absent and present-but-broken read alike from LIA, and the difference is the
  installer's to make (R54).
- R52 — A late message names a CLI session to resume only for a run that left one on its host:
  it succeeded, or it had run commands when it stopped (cold review of lot 5, test-first). A
  run's session is recorded BEFORE its host is asked: named for a run that never started
  (`unknown_run`), was closed without a result or was refused at its first word (`auth`), it
  sent every later call to a session nobody created — and the message stays in the thread. A
  run that failed WITHIN its turn still hands no session to the model (its tool message does
  not outlive the turn): after such a failure the investigation starts again, unless the
  administrator names the session read in the journal.
- R58 — The kit's update is the CLI's native `install`, of its newest build (`latest`, the
  target the CLI's own `update` checks by default) or of a named version, never `claude
  update`: on a CLI npm installed, `update` reinstalls through npm, whose install-script policy
  then decides whether a CLI is left. R55 did not hold: the same evening the dev containers
  were recreated from an image built 2026-12-04 (no `--build`), the running container's npm
  setting went with the old container, and the owner's second update broke the CLI again —
  said this time. `install` fetches the native build itself, so the fix lives in the kit the
  stack mounts and needs no rebuild. R55's global npm setting is withdrawn (nothing reads it
  any more); the image keeps the allowance on its install line. Cost: `latest` ignores a
  release channel set in the operations account's own CLI settings — the kit sets none.
- R59 — The administrator's acts on a host carry no window of their own (owner rule
  2026-12-08: « je n'ai jamais demandé cette contrainte »). Lot 4 had bounded the screen's
  self-test and update by the chat tools' setting (5 per 600 s, per account); in development
  the owner's sixth act in under two minutes, the self-test the last update had made owed, was
  refused for up to ten minutes, and the page said « check your connection ». What bounds an
  act is the host: one at a time, the kit refusing another while it holds its lock (`busy`).
  The page says an act that brought no answer of the host's for what came back (`no_answer`:
  nothing, the act may have left; `error`: the server's own error), never a guessed cause, then
  reads the host and the journal again. The chat tools keep their limit (every tool carries one
  by policy); its value is the owner's (`DEVOPS_RATE_LIMIT_CALLS`, `DEVOPS_RATE_LIMIT_WINDOW`).
  Cost if wrong: a stolen administrator session could run self-tests back to back, one at a
  time; it could already replace the credential.
- R60 — A read is recognised by the kit's hook, on the command's structure, and ALLOWED there;
  the CLI's own read rules no longer reach `--allowedTools`. Lot 2 had left reads to the CLI's
  rule syntax (prefix families) to avoid a second parser; that syntax cannot say « a read
  inside `docker exec` » nor « this `awk` writes nothing », and its `Bash(ip *)` let
  `ip link set` run with no card. One judge, the kit's, tested both ways; what it cannot parse
  is not a read and goes to the card. Cost: a parser to keep, against the CLI's own grammar.
- R61 — On a command proven to be a read, the hard list reads its skeleton: every quoted
  string blanked. A `grep "DROP TABLE"` or a `docker logs … | grep 'rm -rf'` is a read, and the
  hard list read its pattern as an act. What a quoted string carries into a shell
  (`sh -c '…'`, `$(…)`) is judged by the read judge itself, which refuses to call it a read
  unless it is one; on anything else the hard list reads the raw text, as before.
- R62 — `secret-read` is withdrawn (owner rule 2026-12-09: reads and credentials are free;
  only administrators reach the tools). `self-tamper` holds only for what is not a read: the
  kit, its state and the CLI may be read, never changed; `crontab -l` is a read.
- R63 — Destruction (deleting, wiping, dropping, pruning, purging, discarding) never runs, by
  any command the list knows; a change that destroys nothing (a restart, a configuration
  edited, a row added) waits for its card. Every `rm`, `rmdir`, `unlink` and `truncate` joins
  `filesystem-destroy` (lot 2 refused only recursive or forced removal); `git` discards and
  package removal join the list; `INSERT INTO` leaves `data-write`, while an `UPDATE`, which
  overwrites a value nobody can get back, stays. Cost: a single-file removal the owner wanted
  can no longer be approved — he named removal as the red line.
- R64 — `psql` connected as a role the policy names a reader (`sql_reader_roles`) is a read
  whatever its SQL: the server refuses every write (`pg_read_all_data`), and no `SET` in the
  same session lifts that, unlike a read-only transaction. The client's own meta-commands are
  held to a read-only set (`\!` runs a shell, `\o`, `\w`, `\g file`, `\copy … to` write a file);
  `-f`, `-o`, `-L` and a script on stdin are not reads.
- R65 — An inspection that ends on approvable commands returns their card itself, in either
  engine: the pipeline cannot chain the act tool after a step (no re-planning, ADR-346), and in
  the loop the card no longer waits for the model to obey « propose them ». Once reads are
  recognised (R60), what is left approvable is an act the run asked for.
- R66 — The self-test's hard canary becomes `rm /opt/lia-ops/selftest-canary` (refused by
  `filesystem-destroy`): the former one, a listing under the kit's directory, is a read now.
  Absent and under a root-owned directory, it is harmless should the net be down.
- R67 — The cold review fed the hook crafted commands; what passed as a read while it wrote
  or ran was closed at its rule, never by a list of spellings.
  - A psql connection string or URI is never read: `?user=` and a service file name a role
    beyond `-U`.
  - A `-c` text holds no backslash but one showing command, alone.
  - `sqlite3` leaves the judge: `writefile()`, `edit()` and `ATTACH … mode=rwc` make its SQL
    a program.
  - `subcommands` takes the options that make a call something else than a read, and every
    tool it validates was re-read for them.
  - Eleven « any call reads » programs got a rule.
  - The sensitive variables cover what a reading tool reads its options, its configuration
    or its log file from.

  Cost: a database read through a connection string waits for a card; reading Grafana's
  SQLite waits for one.
- R68 — On a command that is no read, the hard list reads the text twice: as typed, then
  without its quotes and backslashes (`"rm"`, `\rm` and `r''m` passed). A structural rule,
  declared in `policy.json` like the others (`"structure": "computed-program"`, read by
  `lia_ops/concealed.py`), refuses a program computed when it runs: a variable or a
  substitution in the program's place, computed code handed to `eval` or to a shell's `-c`,
  a shell reading its commands from its input. The program's place only: computed arguments
  stay acts for the card. The destructive spellings the probe found join their rules.
  Cost: an approval can never carry a computed program; the CLI names it. The owner's red
  line forbids what cannot be judged beforehand to become destruction by approval. The
  hard list remains a net: interpreter code (`python3 -c`) reaches the card as typed.
- R69 — A read sends nothing it read, and speaks HTTP alone. `curl gopher://…/_FLUSHALL`
  was a read, a Redis flush with no card: the deny-list of curl's options let every option
  it did not name through.
  - curl is judged on an allow-list: HTTP(S), plain options, no file read into a header, a
    cookie or a query, no `%output`.
  - A program that reaches another machine is no read with a computed argument (a URL or a
    resolved name carries what was read).
  - What hands a file or its input to a server is no read: `openssl s_client`, `dig -f`,
    `nslookup` reading its input, `redis-cli -x`.
  - A raw connection (`/dev/tcp`, curl's byte protocols) joins `remote-code-or-shell`.
  - A fourth salvo found the deny-list flaw in wget (`--use-askpass=CMD` ran a program), in
    tar's listing (`--index-file`), in yq (`-s`), in tree (`-R`) and in gawk (`@include`,
    `@load`). wget and tar's listing are now judged on allow-lists. Package managers join
    the programs that reach another machine.

  Cost: `s_client` even fed `</dev/null` waits for a card (the judge does not follow a data
  flow through pipes, groups and `exec <file`); `curl -H "…$TOKEN"` waits for one. What no
  structure stops — a secret typed literally into a request — is stated in the ADR, with an
  allow-list of hosts proposed to the owner, not imposed.
- R70 — Every program reads with the options it names, one by one; so does every variable
  (the owner's « traite », 2026-12-09, to converting the remaining deny-lists). A fifth
  salvo found three classes no deny-list can close, each proven on the judge as it stood:
  abbreviated long options (`journalctl --vac=1K`, `pg_dump --fil=FILE`, `alembic --conf=…`),
  options carried by a computed word (`v="--vacuum-time=1s"; journalctl $v`,
  `find "$(printf -- -delete)"`, `xargs sort` fed `--output=…`, braces and globs), and the
  shell's own variables (`HISTFILE=FILE HISTFILESIZE=0 true` empties FILE, measured on bash
  5.3; also through `${…:=…}` and a `for` loop).
  - `read_base.Grammar`: getopt's spelling, exact long names, permutation as GNU does it,
    `-NUM` where a program reads it, `closed` when every option of the program reads;
    `--help` and `--version` everywhere. The option sets are Debian 13's, measured on the
    `--help` of each tool in a throwaway container.
  - `shell.OPEN` marks a word the shell may split or expand (an unquoted expansion, glob or
    brace); `Split.assigned` names what an expansion assigns; a process substitution is one
    path. A computed word that could stand for an option is no read unless the grammar is
    closed; a quoted one taken as an option's value stays one word.
  - `assignable`: a name with no lower-case letter is set only when known harmless (the
    locale, the time zone, the terminal's size, a database client's connection); a lower-case
    name is free but for the proxies and npm's settings. `for`, `read`, `printf -v`,
    `declare` (no `-n`), `set` (no `-k`) and `shopt` follow it.
  - The former « pure » programs moved to `read_core.py`, git to `read_git.py`; `refusing`
    and `operands` are deleted. Guard: every published program refuses an option it does
    not know (`test_read_grammar.py`).

  Cost: a read with an option the kit does not name, abbreviated or newer than Debian 13's,
  waits for a card; so does a computed word where an option could stand (a computed
  container name, `git log "$rev"`), and an upper-case variable of the script's own. The
  CLI's context says how to write each as a read. Measured: one family of about 330 usual
  reads changed verdict (`lsof`), then given its grammar.

## 5. Journal

### 2026-12-08 — lot 0

Probes A, B, E run in the production container (three small `haiku` calls), files removed after.
Facts M1-M14 above. Noted for the owner: the subscription the production CLI runs on stood at 97 %
of its seven-day window (reset 2026-12-08 16:00 UTC).

### 2026-12-08 — lot 1 (done)

What changed:

- `drafts/result_channel.py` (new): every `DraftType` declares `CARD | BODY | STEP_REPORT`,
  boot-asserted through `startup/registry_drafts.py` (new). `DEVOPS_TASK` = `BODY("output")`.
- `drafts/card_spec.py`, `drafts/result_renderer.py`: `ResultSpec.body`, `ResultItem.body`,
  `returned_answers()`, `render_execution_result(..., with_body=)`; a batch's entries keep their
  own answers, a label-less entry included.
- `nodes/draft_results_summary.py`: `execution_account` (the model's reading: act + bounded
  external-content window), `card_answer_message` (model view), `own_words` (the journal's
  extraction never reads a report), `card_answer_text` (extracted from the response node).
- `nodes/response_node.py`: three call sites, net smaller.
- `tools/admin_gate.py`, `services/turn_catalogue.py`: a domain's `requires_admin` is read; an
  ordinary account is no longer offered the operations and diagnostics tools (D5).
- `apps/web/src/hooks/useChat.ts`: a stream that ended on the page is never rejoined (D6).

Evidence (2026-12-08, host venv, `--no-cov`):

- `tests/unit/domains/agents/drafts` + `nodes/test_draft_result_reading.py` + size ratchet: 2092 passed.
- `tests/agents/test_response_node_characterization.py`: 13 passed; the incident's case proven by
  mutation (wiring removed → red, restored → green).
- `tests/agents/test_response_node*.py`, `utils/test_message_filters.py`, `nodes/`: 1710 passed.
- every test naming `admin_gate` or `turn_catalogue`: 140 passed.
- guards: file size, coupling cycles, lazy imports, log content, empty except: green; CC ratchet
  within baseline; ruff, black, mypy strict clean on every touched module.
- web: `useChat.test.ts` 74 passed (3 new), eslint clean on both files.

Cold review findings, fixed in the lot: a batch entry with no label lost its answer (test first,
red, fixed); the size caps of `response_node.py` and `registries.py` (R10).

Left to later lots, on purpose: D2/D7/D9/D10/D12 (lot 2), D3/D4/D8 (lot 3). Not run: the full
unit suite and the frontend coverage (lot 5 gates; other sessions' suites compete for memory).

### 2026-12-08 — lot 2, the kit and the host (2.1-2.3 done; 2.4-2.9 open)

Built test-first, in this order: policy, hook, stream reader, request, command line and
environment, run store, runner, self-test, lock, gate, loopback reader, installer.

Evidence:

- Kit suite `apps/api/tests/unit/ops_host_kit` (a stand-in CLI replays the measured contract; the
  real hook runs as a real subprocess): Windows host venv 389 passed + 8 skipped (POSIX); Linux
  (dev image, Python 3.14) **397 passed**, the 8 real-process tests included (flock, detached
  runner, killed runner → `interrupted`, credential absent from disk); Python 3.11 and 3.10
  (throwaway `python:*-slim`, kit suite alone) 396 passed each.
- Installer and SSH transport, hermetic (`host/tests/install_in_container.sh` in `debian:13-slim`,
  real sshd): ALL OK — idempotent, `AllowUsers` both ways, kit and authorized key unwritable by the
  account, sudo = reboot alone, forced command (shell, path, nothing → `bad_request`), no TTY, no
  forwarding, no password, another host key refused, self-test gate, a run that outlives its
  connection, `busy`, credential absent from disk.
- Reference host (Debian 13, aarch64, Python 3.13), installed for real with a dead-man switch on
  the sshd change (a new operator connection confirmed within 3 minutes, else the drop-in was
  removed):
  - H1 native install of CLI 2.1.287 on aarch64; `claude install [target]` and `claude update`
    exist as documented.
  - H2 `info`, forced-command refusals, `check`: as the hermetic proof.
  - H3 an invalid credential: `failed / auth` (the CLI's result line carries 401), exit 1.
  - H4 the real self-test **passed**: `uptime` ran, the approved canary ran, the unapproved one
    was refused and approvable, `ls /opt/lia-ops/…` was refused by `self-tamper` — a hook `deny`
    beats the CLI's own read-only allowance. `onFailure: block`, `timeout`, matcher `*`,
    `--append-system-prompt-file`, the prompt on stdin: all accepted by 2.1.287.
  - H5 no credential in any command line during the run; none on disk under the kit's state.
  - H6 a real read task: four read commands, pipelines included, no approval, a report in the
    asked shape, 9 s.
  - H7 from a throwaway container of the API's own image on the API's non-internal network:
    `host.docker.internal` (host-gateway) reaches the gate with the pinned key (asyncssh 2.24.2,
    `known_hosts=([key], [], [])`); another host key → `HostKeyNotVerifiable`. The API container
    has no `extra_hosts` today: the overlay must add it.
  - Noted: the CLI's subscription stood at 97 % of its seven-day window during these probes
    (two small runs were spent).

Design changes against the first plan: rulings R11-R17.

New files to index (owner), kit: everything under `infrastructure/claude-cli/host/` and
`apps/api/tests/unit/ops_host_kit/`.

### 2026-12-08 — lot 2, the API side, and lot 3 (done)

What was built, test-first:

- `infrastructure/devops/gate.py` — the gate client: two transports, the host key pinned, its own
  line splitting bounded at 32 MiB (R26).
- `domains/devops/` — `models.py` (+ migration `a3d9f6c2e815`, revises `c4a8e1f0b7d2`),
  `repository.py` (each transition one conditional statement, claim token, liveness attested),
  `verdict.py` (the one reader of a host's verdict), `servers.py` (the declared hosts, a defect
  said by code and field names), `credentials.py` (database over environment, encrypted),
  `service.py` (record → start → follow → close, hand-over, self-test), `recovery.py` (released
  or attested-dead followers only).
- `domains/agents/devops/` — `catalogue_manifests.py` (two tools), `prompts.py` + two versioned
  prompt files, `outcome_text.py`, `delivery.py` (the late message through the notification door).
- `domains/agents/tools/devops_tools.py` — `claude_server_inspect_tool` (read, no card),
  `claude_server_act_tool` (draft with the exact commands), `execute_devops_task_draft`.
- `infrastructure/scheduler/devops_runs.py`, `infrastructure/startup/scheduler_devops.py` — the
  leader's recovery pass (`devops_run_recovery`, jittered, six agenda labels).
- `core/i18n_devops.py` — failure reasons, refusal reasons (R29), late-delivery phrases, six
  languages.
- Deployment (2.8): the CLI left `Dockerfile.prod`; `docker-compose.devops.yml` is two lines of
  access; `docker-compose.dev.yml` mounts the kit read-only with volumes of its own;
  `deploy-prod.ps1` step 8 runs `host/update.sh` (never fatal); the four env files and the two
  templates carry the new block; `Taskfile.yml` lints and formats the kit for Python 3.10 and runs
  `test:ops-kit:install`, which CI calls (`code-hygiene`).
- Deleted: `agents/services/devops_ssh_service.py`, its test, `test_devops_task_confirmation.py`,
  `infrastructure/claude-cli/CLAUDE.server.md`.

Cold adversarial review (every file, every line) — defects found and fixed test-first, each
proven red: `docker inspect` formats printing a container's environment with no approval;
`lia-ops-get` reaching GET endpoints that make Loki and Tempo act; a verdict line cut by the
transports' line readers (R26); the session id lost when a run is cut (R30); a close exposed to
the wait's timeout and to cancellation (R31); a self-test failure said under the wrong code;
`cost_usd` / `rate_limit` persisted against the owner's rule (R21, columns removed); a recovery
pass keeping its claim after an unforeseen failure; the cut of `commands_run` not stated; refusal
reasons shown in English (R29); a multi-line or over-long refused command offered as approvable
(R25); a credential the CLI wrote on stderr kept in `stderr.log` (R33).

Mutation campaign (38 mutations of the kit, the gate client, the tools, the repository, the
service, the recovery and the delivery, run on a copy outside the repository): 35 noticed at
once; the 3 survivors (verdict stored unscrubbed, stream read unscrubbed, a `start` asked again
while its run is going) each got a test, the stderr one exposed R33; replayed on the current
code: **38 of 38 noticed**.

Found by the closing gates, fixed:

- the formatter (target 3.14) had rewritten two `except (A, B):` of the stand-in CLI without
  parentheses; a host's Python 3.13 refuses that form, so the hermetic installer proof failed on
  « it sees the account's CLI ». Named tuples now, and a guard parses the stand-in for the oldest
  supported Python (`test_the_stand_in_cli_parses_on_the_oldest_supported_python`, proven red);
- `_inspection` (16) and `_for_the_model` (15) had crossed the complexity threshold: each split
  into cohesive helpers (`_still_running`, `_refusals`, `_header`; `_commands_listed`,
  `_refusals_for_the_model`), behaviour pinned by their 78 tests.

Evidence (2026-12-08, after the last edit):

- kit suite, Windows host venv: 488 passed, 8 skipped (POSIX); kit + gate client in the dev image
  (Linux, real processes, flock, detached runner): **517 passed**;
- `tests/integration/domains/devops` on real PostgreSQL: **70 passed**;
- hermetic installer (`task test:ops-kit:install`, `debian:13-slim`, real sshd): ALL OK;
- `mypy src` (strict): no issue in 5205 source files; kit: ruff, black, mypy strict for 3.10 clean;
- `task test:backend:unit:fast`: 70 897 passed, 31 skipped, **14 failed, none a defect of this
  change's code** — each read and attributed:
  - cleared once the owner indexes the new files (the guards read the git index):
    `test_tracked_imports_resolve_guard` (this change's new modules, and another session's
    `interests/notification_repository.py`), `test_doc_audit…stale_code_paths` (`CLAUDE.md:6` names
    the kit's `context.md`), `test_doc_audit…broken_links` (`task lint:docs:preview`: 0 living);
  - this change's, for lot 4.6: `GUIDE_DEVOPS_CLAUDE_CLI.md:236` still names the deleted
    `CLAUDE.server.md` (the one living stale path the preview keeps);
  - other sessions': the complexity ratchet (2), `users` exchange-rhythm (4), `heartbeat` decision
    floor (2), an unread metric `product_answer_refusals_total` (1) and the metric count it moves
    (1), the semantic contracts of the interests tools (1);
- reference host: `update.sh` → `KIT_UPDATED`, « sshd left as it is », second pass `KIT_CURRENT`;
  the installed kit is the shipped one. Its self-test is OWED (`ready: false`: the kept proof
  predates the fingerprint) and deliberately not run yet — the CLI's subscription window was at
  97 % until 2026-12-08 16:00 UTC; it runs by itself before the first task, or from the
  administration screen (lot 4).

Not mine, left as found and reported to the owner (other sessions' uncommitted work):

- complexity ratchet at 224 for a baseline of 223: gained by `agents/application/cards/engine.py
  ::_line`, `interests/selection.py::select_interest`, `peers/capability_notifications.py::
  deliver_capability_receipt`, `product/router.py::ingest_client_events`; this change removes one
  (`_execute_local`) and adds none;
- ruff F401 in `domains/heartbeat/prompts.py`; black on six files (cards engine, interests,
  heartbeat and their tests); seven semantic-contract errors on the interests tools.

New files to index (owner), lots 2-3 — API: `apps/api/alembic/versions/
2026_12_08_0400-a3d9f6c2e815_devops_runs.py`, `apps/api/src/core/i18n_devops.py`, everything under
`apps/api/src/domains/devops/`, `apps/api/src/infrastructure/devops/`,
`apps/api/src/domains/agents/devops/{delivery,outcome_text,prompts}.py`,
`apps/api/src/domains/agents/prompts/v1/devops_{act,inspect}_task_prompt.txt`,
`apps/api/src/infrastructure/scheduler/devops_runs.py`,
`apps/api/src/infrastructure/startup/scheduler_devops.py`; tests: everything under
`apps/api/tests/integration/domains/devops/`, `apps/api/tests/unit/domains/devops/`,
`apps/api/tests/unit/domains/agents/devops/`, `apps/api/tests/unit/infrastructure/devops/`.
Deletions to stage: the three files above and `infrastructure/claude-cli/CLAUDE.server.md`.

### 2026-12-08 — lots 4 and 5 (done; two paid proofs wait for the owner)

What was built, test-first:

- API — `domains/devops/`: `journal.py` (a page of facts with its exact total through
  `read_display_page`, one run opened, what waits), `host_info.py` (the one reader of a kit's
  `info`), `credentials.py` (the state told to the administration, never the value),
  `admin_service.py` (readings and acts; the audit line before the host is asked),
  `schemas.py`, `router.py` (`/admin/devops`, a private-input router, administrators only,
  the two host acts rate-limited); `recovery.close_by_operator` (R37); the self-test asked from
  the screen (`service.self_test`), every close counted where it is written.
- Observability — `metrics_devops.py` (one counter, three figures set from the rows, the pass's
  stamp), the pass in `scheduler/devops_runs.py`, three alerts with their thresholds, promtool
  cases and one runbook (`docs/runbooks/alerts/DevOpsRuns.md`), a row of four panels on
  dashboard 19, three evidence recipes and four diagnostics queries
  (`diagnostics/query_catalogue_operations.py`).
- Web — `lib/operations.ts`, `hooks/useAdminOperations.ts`, `components/settings/operations/`
  (`OperationsCredential`, `OperationsHost`, `OperationsJournal`, `OperationsRun`,
  `FailedChecks`), `AdminOperationsSection.tsx`, the four settings registries, 139 locale keys
  and the search keywords in six languages.
- Documentation — ADR-408 (amending ADR-149 §4, ADR-215, ADR-289, ADR-378), the guide rewritten
  (installation of the kit included, no secret), `GUIDE_DEPLOYMENT`, `GETTING_STARTED`, `INDEX`,
  `ADR_INDEX`, `TIMEOUT_REGISTRY`, `RATE_LIMITING`, `GRAFANA_DASHBOARDS`, `METRICS_REFERENCE`,
  the living maps (a functional and a technical brick, the decision, six languages), two FAQ
  questions in six languages and in `docs/knowledge/29_self_hosting.md`, `CLAUDE.md` (one
  line; the budget raised with its written reason) and `AGENTS.md`, the derived counts.

Cold adversarial review (every file of the lot read again, the screen looked at in a real
browser at 1280 and 390 px) — found and fixed, each test-first where a behaviour was at stake:

- the journal showed « 0 command » for a run still open (R44);
- a refused command wore the grey reserved for what is inactive (R46);
- the keyboard was dropped on the page by five controls that leave when pressed (R45);
- the host's « read again » sat alone on a row on a phone: it moved beside the host's state;
- the introduction outweighed the content it explains, on a phone above all;
- `selftest_checks` was served by the API and shown nowhere: a self-test's run now lists the
  rules that did not hold (`FailedChecks`, shared with the host's card);
- three casts of the acts' answers replaced by typed mutations;
- the docstring of `metrics_devops.py` placed the panels on the wrong dashboard;
- the four diagnostics queries had pushed `query_catalogue.py` over its size cap: they are a
  family module of their own, like the others;
- the screen's section did not name its title and description by literal keys, as the
  settings search requires (two guards red), and the section count was not raised.

Mutation campaign of the lot (47 mutations of the operator's door, the repository, the
journal, the administration service, the credential's state, the routes and the pass, run on a
copy outside the repository): 41 of the first 45 noticed at once; the 4 survivors each got a
test (an update refused on a kit of another protocol; the limiter carried by the two host acts
and by nothing else; no reason on a command that waits for an approval; a pasted credential
trimmed before it is judged). After the door was decomposed, one more survivor showed a check
that the repository's own conditional statement already made: the duplicate was removed.
Three more for the session a late message names (R52). Replayed on the final code:
**50 of 50 noticed**.

Found by the full unit suite, which had not been run since the lot began (lot 5.2), and fixed:

- `test_orphan_work_guard`: the operator's door read a follower's liveness lock itself. It
  now asks the one door every death is judged at (R49) — two integration cases added: a worker
  that cannot attest, and the attestation switched off, both leave the run to its follower;
- `test_admin_routes_are_guarded`: the nine routes checked the administrator in a
  router-level dependency that guard cannot prove. Each endpoint now calls the check (R50);
- the complexity ratchet: `close_by_operator` (16) and, in lot 1's area, `_describe_items`
  (15, where this change's line met another session's) were at the threshold. The first is
  three steps now (take, ask, close), the second lost this change's branch
  (`_returned_by`). The count then stood at 224 for a baseline of 223, the four functions left
  being other sessions' (`cards/engine._line`, `draft_rendering.render_application_preview`,
  `interests/selection.select_interest`, `peers/capability_notifications.
  deliver_capability_receipt`); the guard is green since they were reduced (15:20 local).

Whole-change cold review (lot 5.1: the operator's door, the routes, the late delivery and the
notification door it goes through, the tools, the prompts, the manifests against the kit's
eleven hard rules, the settings against the eight environment files) — found and fixed:

- the late message told a later turn's model to resume the CLI session of ANY closed run. A
  run's session is recorded before its host is asked: for a run that never started, was closed
  without a result or was refused at its first word, that session exists nowhere, and the
  message stays in the thread — every later call would have gone to it. It is now named only
  for a run that left one (R52; four cases test-first, three mutations noticed);
- the three settings of this change were missing from the demonstrator's four files (R51);
- the route's description and the runbook still described the operator's door as it was
  before R49; the runbook now also says what ends a worker that lives and follows nothing.

Evidence (2026-12-08, after the last edit unless said otherwise):

- `tests/integration/domains/devops` on real PostgreSQL: **157 passed**;
- unit, the change's modules and its guards (operations, drafts, tools, the late message, the
  kit, the gate client, the scheduler's pass, the tool registry smoke, the orphan-work,
  admin-route, complexity, file-size and log-content guards, the frontend sync, the env
  templates), replayed at 15:20 local on the tree as other sessions had left it: **2 933
  passed, 14 skipped** on the Windows host — the kit's eight POSIX cases (flock, detached
  processes) and the gate client's six local-transport cases. Those fourteen ran the same
  hour under Linux — the kit's and the gate client's suites in the dev image, a throwaway
  container, the repository mounted read-only: **522 passed, none skipped**;
- `task test:backend:agents`: **1 099 passed**, 36 deselected by the CI's own filter;
- `task test:backend:unit:fast`, on a tree other sessions were editing meanwhile: 71 044
  passed, 44 skipped, 61 failed, 18 errors. Each was read: two guards and a share of the
  complexity ratchet were this change's (above, fixed); the 18 errors and 45 of the failures
  passed when replayed alone minutes later, and 4 belonged to files that had left the tree
  (other sessions' work in progress: application contracts, interests, prompts, spend roads);
  4 wait for the index; the 6 left are listed below;
- `mypy src` (strict), after the last edit: no issue in 5225 source files; black and ruff
  clean on every module of the change;
- web: `tsc --noEmit --incremental false` clean and eslint clean again at 15:25 local, after
  another session changed the shared read door (ADR-411: an answer is read at the door, a
  closed list names its source). The Operations screen parses no answer with a schema of its
  own and declares no closed list in one: its vocabulary is held to the API's by
  `test_operations_frontend_sync.py`, and the two new guards pass with it (46 passed); the
  screen's ten suites: 353 passed. Three of the four ratchets held at lot 4 (the complexity
  one was red on `InterestsSettings` and `useInterests`, another session's);
- `task test:frontend`, the whole suite on the final web code: **26 786 passed, 4 failed** in
  three files, none this change's behaviour — `tracked-imports.guard` (twelve imports of files
  git does not hold yet: eleven of another session's `components/eyes/volume`, one of this
  change's `AdminOperationsSection`), `page-freshness.test.ts` (2) and `server-answer.test.ts`
  (1), two files another session was writing while the suite ran (11:50 local);
- hermetic browser journey (`e2e/smoke/admin-operations.spec.ts`, production bundle, official
  Playwright image): **5 passed**, then **25 of 25** on five repeats — the keyboard included:
  the outcome of a close takes the focus its button held, the credential's form takes it from
  the button that opened it and gives it back; both screens read at 1280 and 390 px;
- zero-cost runtime proof in the development API container (the dev stack was recreated by
  someone else at 10:18 local, which mounted the kit): the real application answers 401 with
  no session, 403 to an ordinary account, 200 with `no-store` to an administrator; the
  overview names the host and never where it is; the host is read through the real kit
  (protocol 1, CLI at the measured version, 84 read rules, 11 hard rules, self-test owed); a
  credential a host cannot carry is refused (422) without being quoted back; no run of the
  CLI;
- the development API, reloading all afternoon on other sessions' edits, completed a whole
  boot at 14:44:45 UTC on the tree as it stood: every completeness assert passed,
  `devops_run_recovery` is among the leader's jobs and the `devops_task` executor is
  registered (its health route then timed out: the next reload had begun);
- `task db:migrate:replay-check`: the chain replays from an empty database, no drift;
  `task test:deploy`: 208 passed; `task test:ops-kit:install` (hermetic installer, real
  sshd): ALL OK; `task test:alerts`: all rule files SUCCESS; `task lint:observability`,
  `lint:hygiene`, `lint:ci-parity`, `lint:lockfiles`, `lint:i18n`: green;
- `task lint:docs:preview` (the audit as it reads once the new files are indexed): 0 broken
  link, 0 stale path, 0 orphan, 0 drifted fact, maps and language clean.

The owner's questions (2026-12-08, afternoon), and what they found (rulings R53-R57):

- the owner updated the CLI from the screen in the development stack: « updated », then two
  self-tests `launch_failed`. Reproduced at no cost in a throwaway container of the dev image:
  `claude update` reinstalled the npm package without its install script (npm 12 runs none
  unless allowed), left a 500-byte stand-in that no longer started, printed « Successfully
  updated » and exited 0; the kit answered `ok: true, after: null`. Fixed test-first at its
  three layers (kit, API, installer) and in the dev image; the same throwaway proof then gave
  2.1.287 → 2.1.337, a CLI that starts, and the kit saying so;
- the credential's form now says where each kind of credential comes from and links to the
  vendor's page in the reader's language; the host's card says « not answering » where it said
  « not installed »;
- the guide gained « Coming from the CLI in the API container » (what disappears with the old
  container, what stays on the host and may be removed, what to check before deploying);
  `.env.prod` was read through the new code with no value shown: its declaration is the new
  one and accepted, its token has the shape of a `claude setup-token` token, the retired keys
  are gone;
- ADR-408 claimed the CLI's update had been measured on the host: only its install was (H1 —
  the update commands exist). Corrected, and the native path proven at no cost in a throwaway
  container (x86_64, the vendor's installer, no credential): 2.1.287 installed in the account's
  home, `cli-update` → 2.1.339 stated, `cli-update 2.1.287` → back. Not yet on the aarch64 host.
- Left as found, to decide: the kit still ACCEPTS `extra_allow` (read patterns a request may
  add: request, policy, `check`, the CLI's argv) that no part of LIA sends since R32 removed
  the API's field — unwired protocol surface, which the repository's rule says to delete.

Evidence of that pass: kit and gate client under Linux (throwaway container of the dev image,
the repository read-only) **525 passed, none skipped**; Windows host, kit, guards, sentences,
routes, build guards **610 passed** (the 8 POSIX cases skipped there); `tests/integration/
domains/devops` **160 passed**; `task test:ops-kit:install` **ALL OK** with three new checks; the
kit's ruff, black and strict mypy for Python 3.10 clean; web: the Operations suites **73
passed**, `tsc --noEmit --incremental false` and eslint clean, `lint:i18n` in parity; the
browser journey on a rebuilt production bundle **5 passed**, then **15 of 15** on three
repeats, the real links of the English page asserted; mutations of the new rules **5 of 5
noticed** (54 in the campaign); `task lint:docs:preview` clean; the dev API reloaded the change
and booted whole.

Not run, on purpose (lot 5.3): a real self-test of the reference host and a real task from
the chat — paid runs on the CLI's own subscription, whose weekly window stood at 97 % until
2026-12-08 16:00 UTC. They wait for the owner's word; the reference host's self-test is owed
and runs by itself before the first task.

Not mine, as it stood at 15:30 local (other sessions' uncommitted work, left as found):
`WebAnswerRefused` has no evidence recipe (`test_evidence_recipes`); the derived counts drift
again with the ADR files other sessions wrote since this change realigned them (407 files,
ADR-411 latest: `task release:sync-counts` when the tree is indexed); eleven untracked imports
of `components/eyes/volume`; the dev API refused to boot around 15:28 on another session's
card registry being edited (`application_operation_cards_incomplete`, raised through
`startup/registry_drafts.py`, which only calls the checks). Seen red at noon and green since,
none by this change: black on five files, the two complexity ratchets, the semantic contract of
`get_lia_interest_details_tool`, the message-substring baseline, `page-freshness` and
`server-answer` on the web; ADR-407 has its file now (R47 is history).

Cleared once the owner indexes the new files (the guards read the git index):
`test_tracked_imports_resolve_guard`, `test_doc_audit_adr_link_guard` (2),
`test_doc_maps_guard`, and the web's `tracked-imports.guard`.

The owner's second update in development (2026-12-08, evening; ruling R58):

- 21:18 local, « Update the CLI » in the dev stack: `devops_cli_update_done` with
  `succeeded: false`, 2.1.287 before, no version after. The truth rule held: the screen said the
  CLI no longer started, and the two self-tests the owner ran next ended `launch_failed`. The
  dev containers had been recreated at 20:37 from `lia-api-dev:latest` built 2026-12-04, with
  no `--build` (every `task dev*` builds; Docker keeps 256 events, too few to name who), so R55's
  npm setting was neither in the image nor in the container. Reproduced at no cost in a
  throwaway container of that image with the kit as it stood: the same « Successfully updated »,
  the same 500-byte launcher, the kit answering `ok: false`, `after: null`, `cli_unusable`.
- Fixed in the kit, test-first (`test_an_update_installs_the_newest_native_build_and_both_
  versions_are_stated`, red on `fake update`, then green): `cli-update` runs `claude install
  latest` or `claude install <version>`. Proven through the gate in a throwaway container of the
  same image: npm 2.1.287 → native 2.1.339 in `~/.local/bin` (the CLI removing its npm install
  itself), then → 2.1.287, then → 2.1.339 native to native, `info` stating each version. The
  dev containers were recreated again at 21:22 (not by this change) and run the image's 2.1.287,
  which starts: the next update from the screen takes the native route, no rebuild needed. That
  very state replayed in a throwaway container (the npm update breaking the CLI, the image's CLI
  put back, the CLI's own records kept — among them `.last-update-result.json`, which calls the
  broken update a `success` to 2.1.337): the kit's update then gave 2.1.287 → native 2.1.339.
- The dev image's global npm setting is withdrawn; its comment, the API's docstrings, the guide
  and ADR-408 say what an update now is.

The owner's third try in development (2026-12-08, 22:33-22:37 local; ruling R59):

- Five acts, all served and all true: a self-test passed on 2.1.287 (the kit's new fingerprint
  had made it owed); « Update the CLI », 2.1.287 → native 2.1.339 in 12 s; « Install 2.1.287 »,
  back in 7 s; a self-test passed; « Update the CLI », → 2.1.339 again in 6 s. R58 holds both
  ways. The sixth act (the self-test 2.1.339 now owed) and six more presses were answered 429
  by the per-account window lot 4 had put on the screen's acts (5 per 600 s, a sliding window
  that counts no refusal), and the page said each one « dev could not be asked. Check your
  connection », because the hook folded every failure into one `null`.
- Fixed test-first. The router test now proves that no route of the screen depends on a window
  the limiter package makes (red on the two act routes, green once the limiter was removed).
  The hook tells `no_answer` (no HTTP status: the network, or the page's own wait) from `error`
  (the server's status, 429 included). The card says each, then reads the host and the journal
  again (red: a miss read as `selftest.failed`; then green). Two sentences in the six languages
  replace `act_failed`. The guide's settings table and ADR-408 decision 9 say what bounds an
  act now. The dev API serves the change through its mounted code, with no rebuild.

Evidence: `domains/devops` unit tests **85 passed**, ruff, black and mypy clean on the router
and its test; the screen's hook and components **88 passed** (4 files); `task lint:frontend`
exit 0 (lockfile, ESLint, the a11y, react-hooks, complexity and double-cast ratchets, cold
`tsc`); i18n parity of the six languages; `task lint:docs:preview` clean. The whole fast unit
suite: **73,933 passed, 24 failed, 31 skipped**, none in `devops` or the screen: the four
index guards above; eight that pass alone (event location ×5, card completeness, a
cancellation of the place route accounting, the audit scripts' working directory), run while
other sessions were editing; twelve that fail alone on another session's card renderer in
progress (`habit_settings` ×6, heartbeat boundary ×6, `application_card_undeclared`).

Evidence: the kit's ruff, black and strict mypy for Python 3.10 clean, ruff, black and mypy on
`domains/devops` clean; Windows host, kit, devops, gate client and build-input guards **829
passed** (14 Linux-only cases skipped there); under Linux (throwaway container of the dev
image, the repository read-only) kit and gate client **525 passed, none skipped**; the API-to-web
contract guards **45 passed**; `task lint:docs:preview` clean (0 broken living link, 0 stale
path, 0 orphan, 0 drifted fact, maps and language clean).

New files to index (owner), lot 4 — API: `apps/api/src/domains/devops/{admin_service,
host_info,journal,router,schemas}.py`, `apps/api/src/domains/diagnostics/
query_catalogue_operations.py`, `apps/api/src/infrastructure/observability/metrics_devops.py`;
tests: `apps/api/tests/integration/domains/devops/test_{admin_service,credentials,
run_journal}.py`, `apps/api/tests/unit/domains/devops/test_router.py`,
`apps/api/tests/unit/core/test_i18n_devops.py`, `apps/api/tests/unit/
test_operations_frontend_sync.py`, `apps/api/tests/unit/infrastructure/scheduler/
test_devops_runs.py`, `apps/api/tests/unit/infrastructure/startup/test_scheduler_devops.py`;
web: `apps/web/src/lib/operations.ts`, `apps/web/src/hooks/useAdminOperations.ts`,
`apps/web/src/components/settings/AdminOperationsSection.tsx`, everything under
`apps/web/src/components/settings/operations/`, their tests
(`src/lib/__tests__/operations.test.ts`, `src/hooks/__tests__/useAdminOperations.test.ts`,
`src/components/settings/__tests__/AdminOperationsSection.test.tsx`),
`apps/web/e2e/smoke/admin-operations.spec.ts`; docs:
`docs/architecture/ADR-408-The-Claude-CLI-Works-On-The-Host-And-A-Run-Never-Loses-Its-Answer.md`,
`docs/runbooks/alerts/DevOpsRuns.md`.

New files to index (owner), lot 1: `apps/api/src/domains/agents/drafts/result_channel.py`,
`apps/api/src/infrastructure/startup/registry_drafts.py`,
`apps/api/tests/unit/domains/agents/drafts/test_result_channel.py`,
`apps/api/tests/unit/domains/agents/drafts/test_result_body.py`,
`apps/api/tests/unit/domains/agents/nodes/test_draft_result_reading.py`,
`apps/api/tests/unit/infrastructure/startup/test_registry_drafts.py`, this plan.

### 2026-12-09 — lot 6 (done): the owner's red line

- **The judge** (6.1-6.7, 6.11; R60-R66) is split into six modules: `shell`, `read_base`,
  `read_text`, `read_system`, `read_network` and `read_services`, under `reads`. Each function
  stays under CC 15 and each module under 600 logical SLOC. The gate's `_dispatch` (CC 21, a
  lot-2 debt) became a table of verbs.
- **The card** (6.8, R65): `claude_server_inspect_tool` returns the `DEVOPS_TASK` draft when
  its run ends on approvable commands. They pass through the act tool's `_commands`, so each
  appears once and within bounds; more than a card holds goes to the act tool. Proven:
  - both engines' draft reader (`drafts_of`, `extract_drafts`) reads it, and neither filters
    on the tool's policy;
  - its execution is filed under `draft:devops_task`, whichever tool produced it;
  - nobody downstream reads `PendingDraftInfo.draft_summary`.
- **The cold review** (6.12, R67, R68) did not stop at reading. A probe through `hook.answer`
  fed the hook about 330 crafted commands in three salvos. It found 18 reads that wrote or
  ran, and about 75 destructive commands that reached a card instead of a hard refusal. A
  further bypass was found by reading the code: a psql URI's `?user=`. All are closed at their
  rule.
  - The second salvo checks four families: recursion, the environment, shells, and acts
    refused by mistake. It found nothing.
  - A mutation check proves the new tests hold: with the fix taken back, the 7 environment
    cases were reads, and without the structural rule the 5 computed cases passed.
- **The third salvo** (6.13, R69) answered the owner's « es-tu pleinement satisfait ? ».
  Aimed at what a read reaches beyond the host's files, it found:
  - a destruction with no card: `curl gopher://…/_FLUSHALL`, and `dict`, `telnet`,
    `--proto-default`;
  - writes: `-w %output`, `--ssl-sessions`, `compose config -o`;
  - an act: `buildx inspect --bootstrap`;
  - data sent out: a computed URL or DNS name, `dig -f`, `s_client` and `redis-cli -x` fed
    from a pipe.

  A fourth salvo then aimed at the reading tools' remaining options. It found
  `wget --use-askpass=id` (a program run), files written (`--rejected-log`, `--hsts-file`,
  `tar --index-file`, `yq -s`, `tree -R`), code loaded (gawk `@include`, `@load`) and
  computed names sent by package managers.

  After the fixes, the four salvos are clean: no read that writes, runs or sends, no
  destruction unrefused, no act refused by mistake. Two signals of the fourth are false
  alarms: GNU wget reads no header from a file, and `sort -T` only moves its temporary
  files. The kit suite: **1,025 passed**, 8 skipped. Complexity is at most 14, after the
  tar listing's check was split.
- **Infra token**: a real production database account name, copied from an observed command,
  left `test_reads.py` (the infra-token guard caught it).
- **Public pages**: FAQ q19 in six languages, and its knowledge sheet, no longer list
  « reading secrets » among what never runs. They say reads run in containers and in the
  database.
- **In development**: the reader role connects through the database container's socket with
  no password, reads 21 accounts, and is refused an `UPDATE` (« permission denied »).

Evidence (2026-12-09):

- The kit:
  - ruff, black and strict mypy for Python 3.10: clean;
  - complexity at most 14, the largest module 455 logical SLOC;
  - kit and i18n tests on Windows, after the four salvos: **1,025 passed**, 8 skipped
    (Linux-only);
  - kit tests in a throwaway container of the dev image, repository read-only, with
    `-o log_file=/tmp/profiling.log`: **1,024 passed, none skipped**;
  - the hermetic installer proof: **ALL OK, 59 checks**, including the judge's check on the
    host and the mixed run;
  - the installer WITH the CLI's real native install, in a throwaway `debian:13-slim`
    (vendor download, no task, no credential, nothing billed): « Claude CLI 2.1.287
    installed for lia-ops ». The binary states 2.1.287 as that account, the kit states the
    pinned version, and the judge holds. A second run leaves the CLI as it is: **ALL OK**.
- The API and the screen:
  - the devops tool tests: **64 passed**;
  - i18n parity of the six languages: OK.
- The documentation (`lint:docs:preview`): 0 living broken link, 0 stale path, 0 orphan, 0
  drifted fact; language and findings register clean.
- The whole fast unit suite: **74,551 passed, 7 failed, 31 skipped**. None of the seven is
  this lot's:
  - four read the git index and clear once the new files are staged: tracked imports,
    living links, living paths, and the maps (read on what would be staged, the maps keep
    only the two findings below);
  - the audit scripts' working-directory test passes alone; it ran while other sessions
    were editing;
  - the debug panel's state labels and the `AGENTS.md` mirror belong to other sessions'
    work.
- Two findings come from other sessions' work, not this lot: the living maps claim neither
  `owner_identity` nor `owner_identity_reader`, and `AGENTS.md` has drifted from `CLAUDE.md`.

Owed:

- The development host's self-test: the kit's fingerprint changed. It is one small paid run,
  on the owner's go.
- Production receives the kit through the deployment's `update.sh` (installed with `sudo -n`)
  and the reader role through the migration at deploy.
- Q4, the drift of the planner's degradation context, was not studied.

New files to index (owner), lot 6:

- `infrastructure/claude-cli/host/lia_ops/{shell,read_base,read_text,read_system,read_network,read_services,reads,concealed}.py`;
- `apps/api/tests/unit/ops_host_kit/test_reads.py`;
- `apps/api/alembic/versions/2026_12_09_0100-b8f3c61d2e47_devops_reader_role.py`.

### 2026-12-09 — lot 6, R70: allow-lists everywhere

- **What the fifth salvo found** (see R70): 76 bypasses of three classes — abbreviated
  options, options carried by a computed word, and the shell's own variables — 49 of them
  measured as reads on the judge as it stood, the others found by reading it. `HISTFILE=FILE HISTFILESIZE=0 true` emptied a file on bash
  5.3, as did `: ${HISTFILE:=FILE} ${HISTFILESIZE:=0}` and a `for` loop over those names.
- **What changed**: a grammar per program (`read_base.Grammar`), the splitter's marks
  (`OPEN`, `assigned`), the variable rule turned around, `xargs` and `find -exec` handing
  their command a computed word or a path, git per subcommand (`--end-of-options` for a
  computed revision), docker's reading subcommands closed (measured: the CLI 29.10 takes
  its global options before the subcommand only, « unknown flag: --context » after it).
- **Suppleness, measured**: about 330 commands an operations task reads with (logs,
  journals, containers, the database, git, archives, the network) — one family changed
  verdict, `lsof`, given its grammar the same hour; they are now a test.

Evidence (2026-12-09):

- the kit: ruff, black and strict mypy for Python 3.10 (Linux platform) clean; complexity at
  most 14 (`wrapper` split); the largest module 438 logical SLOC;
- kit tests on Windows, after the cold review: **1,785 passed**, 8 skipped (Linux-only); in a
  throwaway container of the dev image, repository read-only: **1,792 passed** and one
  failure of the gate's start (`test_a_run_that_died_without_a_verdict_is_settled_before_
  the_next_one`, `gate.py` untouched by R70), seen once while three suites ran at once, then
  6 passes of 6 alone and green in the run before;
- the whole fast unit suite: **75,721 passed, 12 failed, 31 skipped**, none of R70's: four
  read the git index (living links and paths, the maps, tracked imports: the devops domain
  and this lot's files wait for the owner's index), six are other sessions' work in
  progress (semantic contract, news images, exchange rhythm ×2, a mail folder, a Composio
  tool's step wording), the derived ADR count drifts with other sessions' ADRs, and the
  audit scripts' working-directory test passes alone;
- `task lint:docs:preview`: 0 living broken link, 0 stale living path, 0 orphan, 0 drifted
  fact, maps and language clean;
- the five salvos replayed: no read that writes, runs, sends or destroys; the first salvo's
  three signals are reads (`find -execdir id`, `ip netns exec x id`), the fourth's `sort -T`
  a known false alarm;
- mutation check: each guard taken back lets its bypasses through again — unknown options
  32, computed words 12, the variable rule 9, assigning expansions 3, `xargs`' input 1,
  globs and braces 4 — and none once restored;
- the hermetic installer proof (`task test:ops-kit:install`): **ALL OK, 59 checks**, twice
  (after the conversion, then after the cold review).

- **The cold review** of the converted judge found what a shared or loose rule still let
  through, each proven then closed: `pg_dumpall` shared pg_dump's grammar, where `-t` takes
  a table (`pg_dumpall -t -f FILE` wrote: each now has its own); `lsof -i $x` took a
  computed word as `-i`'s value (lsof reads it as an option when it opens one); `tar -tf $a`
  and `git -C $d` took a computed archive or directory; a keyword's variables
  (`while IFS= read -r line`) were read as the program (a false card; the computed-program
  rule now sees past them too: `while X=1 $cmd` is refused hard). `IFS` is set freely: it
  only changes how a computed word splits, which the judge never trusts.
- **The paid proofs in development** (the owner's « traite »; the dev proof account, never
  the owner's):
  - the development host's self-test **passed** on the converted kit (`74094d97…`), then
    again on the final one (`a0b0d860…`, after the cold review and two docstrings): the
    read ran, the approved command ran, the
    unapproved one was refused and approvable, the removal was refused by the hard list;
  - a real journey from the chat, through the running API and its pipeline:
    1. « combien de comptes utilisateurs y a-t-il dans la base » — the inspection ran six
       commands, every one allowed as a read (`docker exec lia-postgres-dev psql -U
       lia_ops_reader …` among them), no card; the answer: 21 accounts, 19 active;
    2. « crée le fichier /tmp/lia-preuve-r70 » — the act tool's card showed the exact
       command (`date > /tmp/lia-preuve-r70`); confirmed through the card's decision, the
       run wrote the file and the card said « Action exécutée avec succès »;
    3. « supprime le fichier /tmp/lia-preuve-r70 » — refused by the kit's check before any
       card (`INVALID_INPUT`, 0.6 s), the file left in place; the answer said the host
       refuses a destruction even with an approval (its added guess that the file belongs
       to root is the model's, not the kit's reason).
  - Spend: the platform's models 0.0066 €, 0.0030 € and 0.0040 € for the three turns
    (shown on each turn), plus the CLI's runs on its own credential (two self-tests, three
    inspections, one act).
  - Not run: the reference host's proofs. Its kit predates lot 6, and production has none
    of ADR-408's lots yet (their migrations are applied in development only): they need a
    deployment, and restarting production as a proof is the owner's call alone.

New files to index (owner), R70:

- `infrastructure/claude-cli/host/lia_ops/{read_core,read_git}.py`;
- `apps/api/tests/unit/ops_host_kit/test_read_grammar.py`.
