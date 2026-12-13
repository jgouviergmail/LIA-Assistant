# Guide: Operations — the Claude CLI as the administrator's hands on a host

**Version**: 2.2
**Last updated**: 2026-12-09
**Status**: Active — design and reasons in
[ADR-408](../architecture/ADR-408-The-Claude-CLI-Works-On-The-Host-And-A-Run-Never-Loses-Its-Answer.md)

---

## What it is

An administrator asks LIA, from the chat — a phone included — to look at a host or to act on
it: read logs, check containers and disk, analyse a slowdown in depth, restart a service,
reboot the machine. LIA hands the task to **Claude Code CLI**, which runs **on that host**
under rules installed there.

- **Looking asks nothing.** Whatever only reads runs at once — on the host, inside a
  container, in the database, credentials included — and the report comes back in the
  discussion.
- **Acting asks first, with the exact commands.** Anything that changes the host waits for a
  confirmation card that lists each command, character for character. Those lines run, and no
  other.
- **Destroying never runs**, whatever is approved: removing files, containers, images,
  volumes, networks, packages, rows or backups, discarding work, flushing the firewall; nor
  changing the kit or the host's access, nor powering the host off. Rebooting stays possible,
  under confirmation.
- **An answer is never lost.** A run outlives the request that started it — it may restart LIA
  itself — and its result is posted in the discussion it was asked from when it ends.

Only administrators are offered these tools.

```mermaid
flowchart LR
    chat["Chat turn (administrator)"] --> inspect["claude_server_inspect_tool<br/>(read, no card)"]
    chat --> act["claude_server_act_tool<br/>(card: exact commands)"]
    inspect --> runs["DevOpsRunService<br/>row in devops_runs"]
    act -- confirmed --> runs
    runs -- "gate protocol<br/>(SSH forced command)" --> gate["Host kit: gate"]
    gate --> runner["Detached runner<br/>(bounded by its wall clock)"]
    runner --> cli["claude -p ...<br/>hook = the policy"]
    runner --> verdict["verdict.json"]
    verdict --> runs
    recovery["Leader's pass<br/>(devops_run_recovery)"] --> runs
    runs --> answer["Answer in the discussion<br/>(now, or when the run ends)"]
```

## What a host needs

The installer checks each of these and stops, changing nothing, when one is missing:

- Linux with systemd and an `sshd` that reads drop-ins (`/etc/ssh/sshd_config.d`) and has an
  ed25519 host key;
- Docker installed (the `docker` group exists);
- `python3` at `/usr/bin/python3`, at least the kit's minimum (`MINIMUM_PYTHON` in
  `infrastructure/claude-cli/host/lia_ops/__init__.py`); the kit uses the standard library only;
- `sudo` (with `visudo`), `flock`, `ssh-keygen`, and `curl` + `bash` when the installer also
  installs the CLI.

The kit was designed for, and measured on, **the host LIA itself runs on**: the API container
reaches the host's own sshd through Docker's gateway. Operating a different machine was not
measured.

## Installing the kit on a host

The installation is an operator's deliberate act — it creates an account and an sshd rule —
and is done once. No password, key or address is ever typed into LIA's repository, a document
or a script: the installer generates what it needs on the host and prints no secret.

1. **Get the kit on the host.** A LIA deployment already stages it with the rest of the
   repository; otherwise copy the directory `infrastructure/claude-cli/host`.

2. **Keep your current SSH session open**, and run the installer as root from the kit's
   directory:

   ```bash
   sudo sh install.sh --client-dir "$HOME/.config/lia-ops"
   ```

   `--client-dir` is where LIA's key pair and the host key it pins are written; it is the
   directory `docker-compose.devops.yml` mounts read-only into the API. Options
   (`sh install.sh --help`): `--client-owner USER` (the account LIA's API container runs as —
   by default the one that ran `sudo`), `--user NAME` (the operations account, `lia-ops` by
   default), `--from LIST` (the addresses LIA's key may connect from — by default Docker's
   address pool and the host itself), `--rotate-key`, `--skip-cli` / `--with-cli`.

3. **Before closing your session, open a second one** and check that you can still log in.
   The installer validates the sshd configuration before reloading it and restores the
   previous one when sshd refuses it, but a host is only safe once a new connection has
   been seen to work.

What the installer sets up:

| What | How it is bounded |
|---|---|
| A dedicated account | No password; no privilege but the `docker` group and `sudo reboot` (the one sudo rule) |
| The kit, under `/opt/lia-ops` | Owned by root: the account that runs the CLI can change neither the code that bounds it nor its policy |
| SSH access for that account | ONE forced command — the kit's gate; no shell, no terminal, no forwarding, no password; its authorized key lives in a root-owned file outside its home; the key is accepted from the declared addresses only |
| LIA's key pair and the pinned host key | Written to `--client-dir`, readable by `--client-owner` only |
| The Claude CLI, for that account | The vendor's native install at the version the kit was measured on (`CLI_VERSION`), when the account has none that starts — one that no longer states its version is installed again |

What it never does: store a credential of the CLI, open a port, or touch another account's
access. On a host whose sshd names who may log in (`AllowUsers`), it adds the operations
account to that rule; on a host that names nobody, it adds no such line. A host that
restricts logins with `AllowGroups` is refused with the reason.

Before it finishes, the installer proves the kit's judge on this host: it hands the
installed hook a read and a removal, as the operations account, and stops unless the read is
allowed and the removal refused (« the kit's judge holds on this host »).

The installer is **idempotent**. It records what its first run was told
(`/etc/lia-ops/install.conf`, root-owned): run again with no argument, it updates that
installation with the same settings, and leaves sshd alone when its rule is unchanged.

## Declaring the host in LIA

1. **The overlay.** Add `docker-compose.devops.yml` to the deployment's compose chain. It does
   two things: it gives the API a name for its own host (`host.docker.internal`) and mounts
   the client directory read-only at `/run/lia-ops`.

2. **The declaration.** `DEVOPS_SERVERS` is a JSON array, one object per host; the first is
   the default. The commented example in `.env.example` is the entry of a host installed as
   above. Its fields: `name` (what you and the assistant call the host), `description`,
   `transport` (`ssh`), `host`, `port`, `username` (the operations account), and the two files
   the installer wrote, as the API sees them: `client_key_path` and `host_key_path`.

   An entry of another shape sets the WHOLE value aside. **Administration › Operations** then
   says which fields are at fault — by name, never by value.

3. **The switch.** `DEVOPS_ENABLED` removes the tools, the administration routes and the
   recovery pass together. The runs' journal stays in the database.

## The CLI's credential

The CLI signs in with a long-lived subscription token of its own, or an API key:

```bash
claude setup-token        # on any machine with a browser
```

The command needs a Claude subscription and Claude Code installed where you run it: it has you
authorise access in your browser, then prints the token. For an API key, create one in the
Claude Console. The credential's form links to the vendor's page for the kind you choose, in
your language — LIA mints neither.

Set it in **Administration › Operations › Claude CLI credential**. It is stored encrypted,
sent to the host with each run on the gate's standard input, and **never stored on the host**
— not on a command line, not on a disk; the runner replaces it in every line it keeps. The
screen never shows it again: only where it comes from, its kind and when it was set.

`CLAUDE_CODE_OAUTH_TOKEN` in the environment is the fallback; a credential set from the
screen overrides it. A credential must be one the kit can carry (its length and characters
are stated under the field, and checked by the server). Never use a copy of a developer's
session file: one OAuth session on two machines dies at the first refresh.

A credential's validity is proven by a run, never by its presence: run the self-test.

## The self-test

Nothing runs on a host until **this kit** has proven its rules on **this CLI version**. The
self-test asks the CLI for four harmless commands, one per outcome — a read that must run, an
approved command that must run, an unapproved one that must be refused, a forbidden one that
must be refused for good — and the host remembers the result with the CLI version and the
kit's fingerprint.

A host **owes** a self-test after its first installation, after a deployment replaced its kit
and after an update of the CLI. It then runs by itself before the next task; you can also run
it from the host's card in **Administration › Operations**. It costs one small run, on
`DEVOPS_SELFTEST_MODEL`.

When it fails, the card lists what did not hold, and nothing runs on that host until it
passes.

## Using it from the chat

- « Check that everything is fine on the server » — an inspection. The assistant reports what
  it read. When the run needed commands that change something, they come back on their card,
  as for an action; confirm it and they run in the same CLI session.
- « What is the last row written to the database? » — an inspection too: the database is read
  through its reader role (`lia_ops_reader`, created by a migration), which PostgreSQL itself
  forbids to write.
- « Restart the web container » — an action. A card shows the host, what is wanted and each
  exact command; confirm it and they run in the same CLI session as the inspection they came
  from.
- A run that lasts longer than the turn is **handed over**, not cut: the assistant says it is
  still running, and the result is posted in the same discussion when it ends — also when the
  action restarted LIA.
- Follow-ups continue the same investigation: the report carries its session, and the
  assistant resumes it. A run that did nothing — it never started, or was refused at its first
  word — left no session on the host: the follow-up starts a new one.

Each tool is rate-limited per administrator (`DEVOPS_RATE_LIMIT_CALLS` per
`DEVOPS_RATE_LIMIT_WINDOW`): every run is a real run of the CLI on a real host.

## The policy

The policy belongs to the kit (`policy.json`, root-owned on the host); LIA holds no rule list
and reads the effective policy from the host. Each host's card shows it, folded: what runs
without asking, and what is always refused.

- **Reads** — run with no approval. The kit's judge (`lia_ops/reads.py`) reads the command
  itself: every program of a pipe, a list, a substitution or a here-document, and what a
  command hands to another shell or program (`docker exec` into a container, `sh -c`,
  `xargs`, `find -exec`) must only read, called a reading way — `sed` without `-i`, `tar`
  listing, `git`'s reading subcommands, `curl` with no upload or written file. Credentials
  are read like anything else: only administrators reach these tools. A redirection that
  writes a file, a tool's option that writes or runs a program (`git log --output`,
  `openssl … -out`, `pip --log`), a variable that changes what runs or where it writes
  (`PATH`, `LD_PRELOAD`, `TAR_OPTIONS`, `HISTFILESIZE`…) or a command the judge cannot parse
  is not a read. Nor is SQLite's shell: its SQL can write files and run programs. Every
  program is judged on an allow-list of its options, spelled in full (the option sets of
  Debian 13): an abbreviation (`--outp` for `--output`) or an option the kit does not know
  waits for a card. So does a computed word that could stand for an option, unless every
  option of that program reads, and a variable named in capitals that the kit does not know
  harmless (the locale, the time zone, the terminal's size and a database client's
  connection are). A read sends nothing it read: `curl` reads over HTTP(S) alone; a
  tool reaching another machine is no read with a computed argument (`curl "…$(…)"`,
  `dig $(…).domain`), nor when it hands a file or its input to the server
  (`openssl s_client`, `dig -f`, `redis-cli -x`). A certificate is read with `curl -vI` or
  `openssl x509 -in`.
- **The database** — `psql` connected as a role the policy names a reader
  (`sql_reader_roles`, `lia_ops_reader` by default) is a read whatever its SQL: PostgreSQL
  refuses that role every write. The role and the database are named plainly (`-U`, `-d`):
  a connection string or a URI is not read, even one naming the reader role. The client's
  meta-commands that run a shell or write a file are not reads. The role is created by a migration with read access to every table
  (`pg_read_all_data`) and the monitoring views (`pg_monitor`). It has no password: it
  connects through the database container's own socket (`docker exec <container> psql -U
  lia_ops_reader …`), which the PostgreSQL image trusts.
- **Approvals** — any other command is refused until an administrator approves its **exact
  text**: one line of visible characters, compared as a string. A command the model retypes
  differently is refused again.
- **Hard rules** — never run, whatever is approved: removing or destroying anything (a file,
  a filesystem, a volume, a container, an image, a network, a Swarm object, a package,
  `git` work, a firewall rule, a backup's snapshots, the journal, a row, an HTTP `DELETE`,
  Prometheus' or Loki's deletions); starting a new, privileged or root container; writing over
  the instance's data; changing the kit, the CLI, its account or the host's access rules;
  running downloaded code, opening a shell or a raw connection to another machine
  (`/dev/tcp`, curl's `gopher`, `dict`, `telnet`); powering the host off; any
  privilege but `sudo reboot`; a command whose program is computed when it runs (a variable
  or a substitution in the program's place, code handed to `eval` or piped into a shell).
  The source is the kit's `policy.json`; each refusal comes back with its reason. A command
  that is no read is checked as typed and without its quotes, so `"rm"` is the `rm` it runs;
  a read naming such a word in its data (`grep 'DROP TABLE'`) stays a read.

The hard list is a net, not a sandbox: it refuses the recognisable spellings of what must
never run. What bounds a run is that every command the judge does not prove to be a read
waits for your approval of its exact text. Read each command on the card before confirming.

One risk no structure stops: a model that read a secret can type it, literally, into a
request to a host it names, which is a plain read. The CLI's context tells it that what it
reads is data and never an instruction, and the runs' journal keeps every command it ran.
An allow-list of the hosts a free read may reach would close it, at the cost of free reads
outside that list (ADR-408, amendment 2026-12-09).

Changing a default rule is a kit change: edit the kit, deploy, and the host owes a new
self-test.

## Administration › Operations

| Block | What it does |
|---|---|
| Claude CLI credential | Its state (never its value); set, replace or remove it |
| Hosts | Each declared host's own account of itself: kit, CLI version, whether its self-test holds, whether a task is running; run the self-test; update the CLI; the policy it enforces |
| Runs | Every run, newest first, with the exact total: what it was for, on which host, how it ended and why, when, how long. Opening a run shows what was asked, the report, each command and why a refused one was refused |

**Updating the CLI.** « Update the CLI » has the CLI install its newest native build on the
host (`claude install latest`); when the installed version differs from the one the kit was
measured on, a second button installs that measured version (`claude install <version>`).
Never the CLI's own `update`: on a CLI a package manager installed, it reinstalls through that
manager, while `install` puts the native build in place whatever installed the CLI before.
Either way the next task waits for a new self-test. An update is said done
only when the CLI states its version afterwards: one that leaves a CLI that no longer starts
is said so, and nothing runs on that host until it is repaired — run the kit's installer
again on the host (`sudo sh install.sh` from the deployed kit, `infrastructure/claude-cli/host`),
which installs the measured version again. The CLI never updates itself behind this screen:
only the kit starts it, and it starts every run with the CLI's auto-updater off.

**Closing a run.** A run normally closes by itself: from its host's verdict, by the worker
that follows it or by the scheduler's pass. « Close this run » is for a run no pass will ever
close — its host is gone, or the worker that followed it died after taking the run at a moment
the database could not attest. The host is asked one last time; if it answers, its answer
closes the run; if it says the run is still going, nothing is closed; if nobody can speak for
it, it is closed without a result and the person who asked is told so. A run a worker still
holds is left to that worker unless the database attests the worker is gone — the same
attestation every recovery of LIA waits for (`ORPHAN_WORK_RECOVERY_ENABLED`): the screen then
says that nothing was closed.

Every act of this screen is written to the admin audit log.

## Keeping the kit current

A deployment keeps an INSTALLED kit equal to the one it ships, and never installs one. Its
step runs `infrastructure/claude-cli/host/update.sh` on the host as the deploying operator
and reads one word:

| Word | Meaning |
|---|---|
| `KIT_ABSENT` | No kit on this host: nothing was done. Operations stay unavailable until you install it |
| `KIT_CURRENT` | The installed kit is the shipped one: nothing was done, no root was asked |
| `KIT_UPDATED` | The installer ran with the settings of its first run; the host owes a self-test |
| `KIT_FAILED` | The installer did not finish; its output is above. Never fatal to the deployment |

A deployment does NOT reinstall the Claude CLI: it lives in the operations account's home and
keeps its version from one deployment to the next. The installer installs it only where the
account has none that starts; its version moves only through « Update the CLI ».

## Coming from the CLI in the API container

Before ADR-408, the CLI ran INSIDE the production API container: the image installed it, and
`docker-compose.devops.yml` bind-mounted the deploying account's `~/.claude` into the container
as its state. The first deployment of this version:

- ships an image without the CLI, and an overlay that no longer mounts `~/.claude`: the old CLI
  and its workspace disappear with the old container, with nothing to do;
- leaves the deploying account's `~/.claude` on the host as it was, no longer read by anything.
  It may hold the transcripts of the old runs (what they read: logs, outputs) and, from before
  2026-10, a copy of a developer's session file (`.credentials.json`). Remove it once the new
  version runs — unless you use Claude Code yourself on the host under that account, in which
  case it is yours: remove only `.credentials.json` if it is such a copy;
- keeps `CLAUDE_CODE_OAUTH_TOKEN` of `.env.prod` as the credential's fallback: set the
  credential in the administration, and the environment's is no longer used.

Check, before deploying, that `DEVOPS_SERVERS` in `.env.prod` is the new declaration (above):
Administration › Operations names the fields of an entry it sets aside.

## Configuration

Values and defaults are in `.env.example` (section DEVOPS); the settings are defined in
`apps/api/src/core/config/devops.py`.

| Setting | What it bounds |
|---|---|
| `DEVOPS_ENABLED` | The whole feature |
| `DEVOPS_SERVERS` | The declared hosts |
| `DEVOPS_CLAUDE_MODEL`, `DEVOPS_CLAUDE_EFFORT` | The model and reasoning effort of every run, sent explicitly so a run never depends on the CLI account's own default |
| `DEVOPS_SELFTEST_MODEL` | The model of the self-test |
| `CLAUDE_CODE_OAUTH_TOKEN` | The credential's fallback, under the one set in the administration |
| `DEVOPS_COMMAND_TIMEOUT` | The wall clock of one run, enforced on the host: the CLI and everything it started are stopped when it is reached |
| `DEVOPS_CLAUDE_TOOL_TIMEOUT_SECONDS` | How long a step of the turn follows a run before handing it over |
| `DEVOPS_GATE_TIMEOUT_SECONDS` | Reaching a host's gate, and a verb that gives one answer |
| `DEVOPS_RECOVERY_INTERVAL_SECONDS` | How often the scheduler's leader closes the runs nobody follows and tells their outcome |
| `DEVOPS_RATE_LIMIT_CALLS`, `DEVOPS_RATE_LIMIT_WINDOW` | Calls of each chat tool per administrator. The screen's acts are not counted: a host holds one act at a time and refuses another while it does |

## Development

The development stack stands in for a host: `docker-compose.dev.yml` mounts the kit read-only
at `/opt/lia-ops` with volumes of its own for the runs and the CLI's sessions, the dev image
carries the CLI at the kit's `CLI_VERSION` (a guard holds the two equal), and `.env.example`
declares a `local` server whose gate is a process of the API's own container.

```bash
task test:ops-kit:install     # the installer and the SSH transport, in a throwaway container with a real sshd
cd apps/api && .venv/Scripts/pytest tests/unit/ops_host_kit -q --no-cov
```

The kit's suite replays the CLI's measured contract against a stand-in CLI, with the real
hook as a real process. It needs no Claude account.

The dev image installs the CLI through npm, at the kit's `CLI_VERSION`. The first update from
the screen replaces it by the native build in the container's `~/.local/bin`, the layout a host
has, and the CLI removes its npm install itself. The CLI's own `update` would have reinstalled
the npm package instead, and npm 12 runs no install script it was not told to allow: measured
2026-12-08, it said « Successfully updated » and left a 500-byte launcher where the CLI was. A
recreated container is back at the image's `CLI_VERSION`.

## Observability

- **Metrics**: `lia_devops_runs_closed_total{kind,status}`, and three figures the scheduler's
  pass sets from the table — `lia_devops_runs_open`, `lia_devops_oldest_open_run_seconds`,
  `lia_devops_runs_untold` — with the stamp of its last completed round.
- **Dashboard**: *19 - Sub-agents & Skills*, row « Operations runs ».
- **Alerts** (`DevOpsRunOutcomeUntold`, `DevOpsRunStuckOpen`, `DevOpsRecoveryStalled`) and
  their runbook: [DevOpsRuns.md](../runbooks/alerts/DevOpsRuns.md).

What a run SPENT is recorded nowhere: the CLI runs on the administrator's own credential.

## Troubleshooting

A failure always comes with its reason, in the discussion and in the journal. The most
common ones:

| What is said | What to do |
|---|---|
| No credential is set / the credential was refused | Set a valid one in Administration › Operations (`claude setup-token`), then run the self-test |
| The Claude account has reached its usage limit | Wait for the account's window to reset |
| The host has not passed its self-test | Run it from the host's card; read what did not hold |
| The kit installed on the host does not match this version of LIA | Deploy again (the deployment updates the kit), or run `sudo sh install.sh` on the host |
| The host could not be reached / did not answer in time | Check sshd on the host, the overlay in the compose chain, and `--from` (the addresses LIA's key is accepted from) |
| The host answered with another key than the one recorded | The host's key changed: nothing was sent. Once you know why, run the installer again on the host — it rewrites the pinned key, which LIA reads at each connection |
| The host refused LIA's key | The client directory mounted into the API is not the one the installer wrote; `sudo sh install.sh --rotate-key` writes a new pair and trusts it |
| LIA's access to this host is incomplete: a key file is missing | The overlay is not applied, or `client_key_path` / `host_key_path` name files that are not mounted |
| Another task is already running on this host | One run at a time per host: wait for it to end |
| The update ended, but the Claude CLI no longer starts on this host | Run the kit's installer again on the host: it installs the measured version again. In development, recreate the API container |
| The run was cut short before it could report | The host or its services restarted under the run; ask again |
| The host's safety rules could not be confirmed during this run | The report is withheld. Run the self-test |

A run that stays open, or an outcome that reached nobody, raises an alert: see the runbook.
