#!/bin/sh
# Hermetic proof of the host installer and of the gate's SSH transport.
#
# Runs as root INSIDE a throwaway Debian container, the repository mounted
# read-only at /repo (see `task test:ops-kit:install`). It installs the kit the
# way a host gets it, starts a real sshd, and checks from the host
# administrator's account what LIA's key can and cannot do — with a stand-in
# for the Claude CLI, so nothing here needs a credential or reaches a provider.

set -eu

KIT=/repo/infrastructure/claude-cli/host
FAKE_CLI=/repo/apps/api/tests/unit/ops_host_kit/fake_claude.py
CLIENT=/home/hostadmin/lia/secrets/devops
DROPIN=/etc/ssh/sshd_config.d/60-lia-ops.conf
# An invented value with the shape of a credential.
TOKEN="sk-ant-oat01-HHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHH"
RUN_SELFTEST=1d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a01
RUN_TASK=2d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a02
RUN_OTHER=3d6f3c1e-2a54-4b1b-9d57-0c5a1e7a9a03
REFUSED='{"t": "error", "code": "bad_request"}'

ok() { printf 'ok - %s\n' "$1"; }
fail() { printf 'FAIL - %s\n' "$1" >&2; exit 1; }
check() {
    description=$1
    shift
    if "$@"; then ok "$description"; else fail "$description"; fi
}
refuses() { ! "$@" >/dev/null 2>&1; }
has() { printf '%s' "$1" | grep -qF -- "$2"; }
as_ops() { runuser -u lia-ops -- "$@"; }
install_kit() { sh "$KIT/install.sh" --client-dir "$CLIENT" --client-owner hostadmin --skip-cli; }

export DEBIAN_FRONTEND=noninteractive
apt-get update -qq >/dev/null
apt-get install -y -qq --no-install-recommends \
    openssh-server openssh-client sudo python3 util-linux >/dev/null
groupadd docker
useradd --create-home --shell /bin/bash hostadmin
mkdir -p /run/sshd
# A slim image has no init, hence no reboot command: a stand-in the installer
# can name in its sudo rule (it is never run here).
[ -x /usr/sbin/reboot ] || { printf '#!/bin/sh\n' > /usr/sbin/reboot; chmod 0755 /usr/sbin/reboot; }
# No init either to reload sshd: a stand-in that accepts a reload and nothing
# else, ahead of any real one on the installer's path. The sshd this proof talks
# to is started after the last install.
printf '#!/bin/sh\n[ "$1" = reload ]\n' > /usr/local/bin/systemctl
chmod 0755 /usr/local/bin/systemctl
# A host that names who may log in: the installer must add its account, and
# must leave the host's own.
printf 'AllowUsers hostadmin\n' > /etc/ssh/sshd_config.d/10-host.conf

# --- A first run names where LIA's files go ------------------------------------

check "a first run with no directory is refused" refuses sh "$KIT/install.sh" --skip-cli
check "a refused run changed nothing" refuses id lia-ops
check "a deployment installs no kit on a host that has none" \
    [ "$(runuser -u hostadmin -- sh "$KIT/update.sh" | tail -n 1)" = KIT_ABSENT ]

# --- Installed twice: the second run changes nothing that matters --------------

install_kit
first=$(ssh-keygen -lf "$CLIENT/id_ed25519.pub")
install_kit
second=$(ssh-keygen -lf "$CLIENT/id_ed25519.pub")

check "a second run keeps LIA's key" [ "$first" = "$second" ]

# --- Run again with no argument: an update, with what the first run was told ----
# (what a deployment does: it knows neither the directory nor the account)

update=$(SUDO_USER='' sh "$KIT/install.sh" 2>&1) || fail "an update with no argument: $update"
check "an update does not install a CLI the first run was told to leave out" \
    has "$update" "the Claude CLI was not installed (--skip-cli)"
check "an update installs the kit it was run from" has "$update" "kit installed in /opt/lia-ops"
check "an update proves the kit's judge on this host's own Python" \
    has "$update" "the kit's judge holds on this host"
check "an update keeps LIA's key, where the first run put it" \
    [ "$(ssh-keygen -lf "$CLIENT/id_ed25519.pub")" = "$first" ]
check "an update keeps the files' owner" [ "$(stat -c %U "$CLIENT/id_ed25519")" = hostadmin ]
check "an update still trusts that key, and no other" \
    [ "$(grep -c "$(cut -d' ' -f2 "$CLIENT/id_ed25519.pub")" /etc/lia-ops/authorized_keys)" = 1 ]
check "what the first run was told is the host's, not the account's" \
    [ "$(stat -c %U:%a /etc/lia-ops/install.conf)" = root:644 ]
check "a run that changes nothing of sshd's leaves sshd alone" has "$update" "sshd left as it is"

# --- What a deployment does: the installed kit follows the shipped one ----------

as_operator() { runuser -u hostadmin -- "$@"; }
check "the shipped kit is the installed one: nothing to do, and no root asked" \
    [ "$(as_operator sh "$KIT/update.sh" | tail -n 1)" = KIT_CURRENT ]
cp -R "$KIT" /tmp/next-kit
printf '\n' >> /tmp/next-kit/context.md
chmod -R a+rX /tmp/next-kit
check "an operator who cannot become root is told the kit was not updated" \
    [ "$(as_operator sh /tmp/next-kit/update.sh 2>/dev/null | tail -n 1)" = KIT_FAILED ]
check "a failed update left the installed kit as it was" \
    refuses cmp -s /tmp/next-kit/context.md /opt/lia-ops/context.md
printf 'hostadmin ALL=(root) NOPASSWD: ALL\n' > /etc/sudoers.d/hostadmin
check "a changed kit is installed by the deployment, with the first run's settings" \
    [ "$(as_operator sh /tmp/next-kit/update.sh 2>/dev/null | tail -n 1)" = KIT_UPDATED ]
check "the installed kit is now the shipped one" cmp -s /tmp/next-kit/context.md /opt/lia-ops/context.md
check "the update kept LIA's key" [ "$(ssh-keygen -lf "$CLIENT/id_ed25519.pub")" = "$first" ]
check "running it again finds nothing to do" \
    [ "$(as_operator sh /tmp/next-kit/update.sh | tail -n 1)" = KIT_CURRENT ]
rm -f /etc/sudoers.d/hostadmin
install_kit
check "the account is named once to sshd" [ "$(grep -c '^AllowUsers lia-ops$' "$DROPIN")" = 1 ]
check "the host's own accounts are still allowed" has "$(sshd -T 2>/dev/null)" "allowusers hostadmin"
check "the kit is root-owned" [ "$(stat -c %U:%G /opt/lia-ops/policy.json)" = root:root ]
check "the account cannot write the kit's policy" refuses as_ops test -w /opt/lia-ops/policy.json
check "the account cannot write the kit's code" refuses as_ops test -w /opt/lia-ops/lia_ops
check "the account cannot write its own authorized key" \
    refuses as_ops test -w /etc/lia-ops/authorized_keys
check "LIA's private key is its owner's alone" \
    [ "$(stat -c %U:%a "$CLIENT/id_ed25519")" = hostadmin:600 ]
check "the account has no password" [ "$(getent shadow lia-ops | cut -d: -f2)" = '*' ]
check "the account may reboot the host" has "$(as_ops sudo -n -l)" "NOPASSWD: /usr/sbin/reboot"
check "the account may run nothing else as root" refuses as_ops sudo -n true
check "the entries carry no CR line end" refuses grep -l "$(printf '\r')" /opt/lia-ops/bin/lia-ops-gate

# --- A host that names nobody gets no AllowUsers line ---------------------------

rm /etc/ssh/sshd_config.d/10-host.conf
changed=$(install_kit 2>&1) || fail "the installer on a host that names nobody: $changed"
check "a host that names nobody is not locked to one account" refuses grep -q '^AllowUsers' "$DROPIN"
check "a rule that changed is loaded" has "$changed" "sshd reloaded"
printf 'AllowUsers hostadmin\n' > /etc/ssh/sshd_config.d/10-host.conf
install_kit

# --- What LIA's key can and cannot do -------------------------------------------

install -d -o lia-ops -g lia-ops /home/lia-ops/.local /home/lia-ops/.local/bin
printf '#!/bin/sh\nexec /usr/bin/python3 %s "$@"\n' "$FAKE_CLI" > /home/lia-ops/.local/bin/claude
chown lia-ops:lia-ops /home/lia-ops/.local/bin/claude
chmod 0755 /home/lia-ops/.local/bin/claude

# --- A CLI that no longer starts is not an installed one ------------------------
# (measured 2026-12-08: an update said « Successfully updated » and left a CLI
# that no longer started; running the installer again is the way back)

kept=$(install_kit 2>&1) || fail "the installer with a CLI that starts: $kept"
check "a CLI that starts is left as it is" has "$kept" "already installed for lia-ops: left as it is"
cp /home/lia-ops/.local/bin/claude /tmp/claude-that-starts
printf '#!/bin/sh\necho "Error: claude native binary not installed." >&2\nexit 1\n' \
    > /home/lia-ops/.local/bin/claude
broken=$(install_kit 2>&1) || fail "the installer with a CLI that does not start: $broken"
check "a CLI that does not start is said so" has "$broken" "the Claude CLI of lia-ops does not start"
check "a CLI that does not start is not taken for installed" \
    refuses has "$broken" "already installed for lia-ops"
check "a run told to leave the CLI out still leaves it out" has "$broken" "(--skip-cli)"
cp /tmp/claude-that-starts /home/lia-ops/.local/bin/claude
/usr/sbin/sshd

# The host key is the pinned one, and nothing else is trusted.
printf '127.0.0.1 %s\n' "$(cut -d' ' -f1,2 "$CLIENT/host_key.pub")" > /tmp/known_hosts
printf '127.0.0.1 ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHRoaXMta2V5LWlzLW5vdC10aGUtaG9zdC1rZXktMDAw\n' \
    > /tmp/other_hosts
chmod 0644 /tmp/known_hosts /tmp/other_hosts
as_lia() {
    runuser -u hostadmin -- ssh -i "$CLIENT/id_ed25519" -o BatchMode=yes \
        -o StrictHostKeyChecking=yes -o UserKnownHostsFile="${KNOWN_HOSTS:-/tmp/known_hosts}" \
        -o LogLevel="${SSH_LOG:-ERROR}" "$@"
}
gate() { as_lia lia-ops@127.0.0.1 "$@"; }
with_terminal() { (SSH_LOG=INFO; as_lia -tt lia-ops@127.0.0.1 info 2>&1 </dev/null); }
with_forwarding() {
    as_lia -o ExitOnForwardFailure=yes -N -R 2299:127.0.0.1:22 lia-ops@127.0.0.1 </dev/null
}
with_password() {
    as_lia -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive \
        lia-ops@127.0.0.1 info </dev/null
}
with_another_host_key() { (KNOWN_HOSTS=/tmp/other_hosts; gate info </dev/null); }

info=$(gate info </dev/null)
check "the gate answers its info over SSH" has "$info" '"protocol": 1'
check "it sees the account's CLI" has "$info" '"cli_version": "9.9.9"'
check "a shell command is refused" [ "$(gate 'id; cat /etc/passwd' </dev/null)" = "$REFUSED" ]
check "a path is refused" [ "$(gate /bin/sh </dev/null)" = "$REFUSED" ]
check "no command at all is refused" [ "$(gate </dev/null)" = "$REFUSED" ]
check "no terminal is given" has "$(with_terminal)" "PTY allocation request failed"
check "no forwarding is given" refuses with_forwarding
check "no password opens the account" refuses with_password
check "another host key is not trusted" refuses with_another_host_key

# --- A whole run over SSH, which outlives the connection that asked for it ------

body() {
    python3 -c "
import json, sys
request = json.loads(sys.argv[1])
request.update(protocol=1, credential={'kind': 'oauth_token', 'value': sys.argv[2]})
print(json.dumps(request))" "$1" "$TOKEN"
}
task() {
    printf '{"run_id": "%s", "prompt": %s, "model": "sonnet", "timeout_seconds": 60, "session": {"id": "%s", "resume": false}}' \
        "$1" "$2" "$1"
}
quick='"{\"calls\": [{\"command\": \"docker ps\"}]}"'
slow='"{\"sleep\": 5, \"calls\": [{\"command\": \"docker ps\"}], \"report\": \"Still here.\"}"'

check "no run before the host passed its self-test" \
    [ "$(body "$(task "$RUN_TASK" "$quick")" | gate start)" = '{"t": "error", "code": "selftest_required"}' ]

started=$(body "{\"run_id\": \"$RUN_SELFTEST\", \"model\": \"haiku\"}" | gate selftest)
check "the self-test starts" [ "$started" = "{\"t\": \"started\", \"run_id\": \"$RUN_SELFTEST\"}" ]
verdict=$(gate follow "$RUN_SELFTEST" 0 </dev/null | tail -n 1)
check "the self-test passes: hook, rules and approvals hold on this host" has "$verdict" '"passed": true'

started=$(body "$(task "$RUN_TASK" "$slow")" | gate start)
check "a run starts, and the connection that asked for it ends" \
    [ "$started" = "{\"t\": \"started\", \"run_id\": \"$RUN_TASK\"}" ]
check "the run goes on without it" [ "$(gate result "$RUN_TASK" </dev/null)" = '{"t": "pending"}' ]
check "a second run waits its turn" \
    [ "$(body "$(task "$RUN_OTHER" "$quick")" | gate start)" = '{"t": "error", "code": "busy"}' ]
verdict=$(gate follow "$RUN_TASK" 0 </dev/null | tail -n 1)
check "its verdict is there for whoever comes back" has "$verdict" '"status": "succeeded"'
check "the verdict carries the report" has "$verdict" 'Still here.'

# --- The owner's red line (2026-12-09): a read runs, a removal never, an act waits

mixed='"{\"calls\": [{\"command\": \"cat /etc/hostname\"}, {\"command\": \"rm /tmp/lia-ops-proof\"}, {\"command\": \"docker restart lia-api-prod\"}]}"'
started=$(body "$(task "$RUN_OTHER" "$mixed")" | gate start)
check "a run of a read, a removal and an act starts" \
    [ "$started" = "{\"t\": \"started\", \"run_id\": \"$RUN_OTHER\"}" ]
verdict=$(gate follow "$RUN_OTHER" 0 </dev/null | tail -n 1)
check "the read ran with no approval" \
    has "$verdict" '{"command": "cat /etc/hostname", "description": "", "outcome": "ran"}'
check "the removal was refused by the red line, for good" \
    has "$verdict" '"command": "rm /tmp/lia-ops-proof", "description": "", "approvable": false, "rule": "filesystem-destroy"'
check "the act came back for the administrator's card" \
    has "$verdict" '"command": "docker restart lia-api-prod", "description": "", "approvable": true'
check "nothing the host kept holds the credential" \
    refuses grep -rqF "$TOKEN" /var/lib/lia-ops /home/lia-ops /opt/lia-ops /etc/lia-ops
check "the run's files are the account's alone" [ "$(stat -c %U:%a /var/lib/lia-ops)" = lia-ops:700 ]

printf 'ALL OK\n'
