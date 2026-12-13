#!/bin/sh
# LIA operations kit — host installer.
#
# Run as root, on the host LIA operates (see docs/guides/GUIDE_DEVOPS_CLAUDE_CLI.md).
# Idempotent: every deployment may run it again.
#
# What it sets up:
#   - a dedicated account with no password and no privilege but the `docker`
#     group and `sudo reboot`;
#   - the kit, root-owned, under /opt/lia-ops: the account that runs the Claude
#     CLI can change neither the code that bounds it nor its policy;
#   - SSH access for that account limited to ONE forced command (the kit's
#     gate): no shell, no terminal, no forwarding, no password; its authorized
#     key lives in a root-owned file outside its home;
#   - a key pair for LIA's API and the host key the API pins, written to the
#     directory you name, readable by the account you name. No secret is
#     printed, and none is written anywhere else;
#   - the Claude CLI for that account, at the version the kit was measured on,
#     when the account has none that starts.
#
# What it never does: store a credential of the CLI (LIA sends it with each
# run), open a port, or touch another account's access.

set -eu

# The system tools this installer calls live in sbin, which not every root
# shell has on its path.
PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export PATH

OPS_USER=""
CLIENT_DIR=""
CLIENT_OWNER=""
FROM=""
SKIP_CLI=""
ROTATE_KEY=0

KIT_SRC=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
KIT_DST="/opt/lia-ops"
ETC_DIR="/etc/lia-ops"
STATE_DIR="/var/lib/lia-ops"
# What the first run was told, kept root-owned so that a later run with no
# argument — a deployment's — updates THIS installation and cannot set up another.
RECORD="$ETC_DIR/install.conf"
# The sshd rule the running daemon was last asked to load, by its checksum.
SSHD_LOADED="$ETC_DIR/sshd.loaded"
SSHD_DROPIN_DIR="/etc/ssh/sshd_config.d"
SSHD_DROPIN="$SSHD_DROPIN_DIR/60-lia-ops.conf"
CLI_INSTALLER_URL="https://claude.ai/install.sh"
MINIMUM_PYTHON="3.10"

say() { printf '[lia-ops] %s\n' "$*"; }
die() { printf '[lia-ops] ERROR: %s\n' "$*" >&2; exit 1; }

usage() {
    cat <<'EOF'
Usage: sudo sh install.sh --client-dir DIR [options]     (first installation)
       sudo sh install.sh [options]                      (update: same settings)

  --client-dir DIR     where LIA's key pair and the pinned host key are written
                       (mounted read-only into LIA's API). Required the first
                       time; kept for every later run.
  --client-owner USER  the account that owns those files: the one LIA's API
                       container runs as. Default: the account that ran sudo.
  --user NAME          the operations account. Default: lia-ops.
  --from LIST          addresses LIA's key may connect from (comma-separated
                       CIDRs). Default: Docker's address pool and the host
                       itself (172.16.0.0/12,127.0.0.1,::1).
  --rotate-key         replace LIA's key pair.
  --skip-cli           do not install the Claude CLI (you install it yourself).
  --with-cli           install the Claude CLI when the account has none (the
                       default; undoes an earlier --skip-cli).

A setting given once is kept: a later run changes only what it names.
EOF
}

# One setting of the first run, read as text: the record is never executed.
recorded() {
    [ -f "$RECORD" ] || return 0
    sed -n "s/^$1=//p" "$RECORD" | head -n 1
}

while [ $# -gt 0 ]; do
    case "$1" in
        --client-dir) CLIENT_DIR="${2:-}"; shift 2 ;;
        --client-owner) CLIENT_OWNER="${2:-}"; shift 2 ;;
        --user) OPS_USER="${2:-}"; shift 2 ;;
        --from) FROM="${2:-}"; shift 2 ;;
        --rotate-key) ROTATE_KEY=1; shift ;;
        --skip-cli) SKIP_CLI=1; shift ;;
        --with-cli) SKIP_CLI=0; shift ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; die "unknown argument: $1" ;;
    esac
done

# --- What must hold before anything is changed -------------------------------

[ "$(id -u)" -eq 0 ] || die "run this installer as root (sudo sh install.sh ...)"

# What this run names wins; else what the first run was told; else the default.
[ -n "$OPS_USER" ] || OPS_USER=$(recorded ops_user)
[ -n "$OPS_USER" ] || OPS_USER="lia-ops"
[ -n "$CLIENT_DIR" ] || CLIENT_DIR=$(recorded client_dir)
[ -n "$CLIENT_OWNER" ] || CLIENT_OWNER=$(recorded client_owner)
[ -n "$CLIENT_OWNER" ] || CLIENT_OWNER="${SUDO_USER:-}"
[ -n "$FROM" ] || FROM=$(recorded from)
[ -n "$FROM" ] || FROM="172.16.0.0/12,127.0.0.1,::1"
[ -n "$SKIP_CLI" ] || SKIP_CLI=$(recorded skip_cli)
[ "$SKIP_CLI" = 1 ] || SKIP_CLI=0

case "$CLIENT_DIR" in
    *'
'*) die "--client-dir holds a line break" ;;
    /*) ;;
    *) usage >&2; die "--client-dir must be an absolute path (required the first time)" ;;
esac
printf '%s' "$OPS_USER" | grep -Eq '^[a-z_][a-z0-9_-]{0,30}$' || die "--user is not an account name"
printf '%s' "$FROM" | grep -Eq '^[0-9A-Fa-f:./,]+$' || die "--from is not a list of addresses"
[ -n "$CLIENT_OWNER" ] || die "--client-owner is required when sudo did not name an account"
id "$CLIENT_OWNER" >/dev/null 2>&1 || die "no such account: $CLIENT_OWNER"
[ "$CLIENT_OWNER" != "$OPS_USER" ] || die "LIA's key cannot belong to the operations account itself"

for tool in python3 sshd ssh-keygen visudo useradd usermod runuser flock cmp cksum mktemp; do
    command -v "$tool" >/dev/null 2>&1 || die "missing on this host: $tool"
done
python3 -c "import sys; sys.exit(sys.version_info < tuple(map(int, '$MINIMUM_PYTHON'.split('.'))))" \
    || die "python3 is older than $MINIMUM_PYTHON"
[ -x /usr/bin/python3 ] || die "the kit's entries start /usr/bin/python3, which this host lacks"
getent group docker >/dev/null || die "no docker group: install Docker first"
[ -d "$SSHD_DROPIN_DIR" ] || die "$SSHD_DROPIN_DIR is missing: this sshd takes no drop-in"
[ -f /etc/ssh/ssh_host_ed25519_key.pub ] || die "this host has no ed25519 host key"
REBOOT=$(command -v reboot) || die "no reboot command on this host"
for part in lia_ops bin policy.json context.md selftest_prompt.txt CLI_VERSION; do
    [ -e "$KIT_SRC/$part" ] || die "incomplete kit: $KIT_SRC/$part is missing"
done
if [ -e "$STATE_DIR/run.lock" ] && ! flock -n "$STATE_DIR/run.lock" true; then
    die "an operations run is in progress on this host: retry once it has ended"
fi
if sshd -T 2>/dev/null | grep -qi '^allowgroups '; then
    die "this sshd restricts logins with AllowGroups: add $OPS_USER to an allowed group by hand, or use AllowUsers"
fi

# --- The account ---------------------------------------------------------------

if ! id "$OPS_USER" >/dev/null 2>&1; then
    useradd --system --create-home --home-dir "/home/$OPS_USER" --shell /bin/sh \
        --comment "LIA operations kit" "$OPS_USER"
    say "account $OPS_USER created"
fi
OPS_HOME=$(getent passwd "$OPS_USER" | cut -d: -f6)
# No password, ever — and not « locked », which some sshd refuse a key for.
usermod --shell /bin/sh --password '*' "$OPS_USER"
chmod 0750 "$OPS_HOME"
usermod -aG docker "$OPS_USER"
for group in systemd-journal adm video; do
    if getent group "$group" >/dev/null; then usermod -aG "$group" "$OPS_USER"; fi
done

install -d -o "$OPS_USER" -g "$OPS_USER" -m 0700 "$STATE_DIR"

# --- The kit, root-owned, swapped in whole -------------------------------------

STAGING="$KIT_DST.new.$$"
rm -rf "$STAGING"
mkdir -p "$STAGING"
cp -R "$KIT_SRC/lia_ops" "$KIT_SRC/bin" "$STAGING/"
cp "$KIT_SRC/policy.json" "$KIT_SRC/context.md" "$KIT_SRC/selftest_prompt.txt" \
    "$KIT_SRC/CLI_VERSION" "$STAGING/"
find "$STAGING" -name '__pycache__' -prune -exec rm -rf {} +
# A kit copied from a Windows checkout may carry CR line ends: an entry's first
# line would then name an interpreter that does not exist.
find "$STAGING" -type f -exec sed -i 's/\r$//' {} +
chown -R root:root "$STAGING"
find "$STAGING" -type d -exec chmod 0755 {} +
find "$STAGING" -type f -exec chmod 0644 {} +
chmod 0755 "$STAGING"/bin/*
python3 -m compileall -q "$STAGING/lia_ops"
if [ -d "$KIT_DST" ]; then mv "$KIT_DST" "$KIT_DST.old.$$"; fi
mv "$STAGING" "$KIT_DST"
rm -rf "$KIT_DST.old.$$"
say "kit installed in $KIT_DST"

GATE="/usr/bin/python3 -I $KIT_DST/bin/lia-ops-gate"

# --- LIA's key, and the host key it pins ---------------------------------------

CLIENT_GROUP=$(id -gn "$CLIENT_OWNER")
install -d -o "$CLIENT_OWNER" -g "$CLIENT_GROUP" -m 0700 "$CLIENT_DIR"
KEY="$CLIENT_DIR/id_ed25519"
if [ "$ROTATE_KEY" -eq 1 ] || [ ! -f "$KEY" ] || [ ! -f "$KEY.pub" ]; then
    rm -f "$KEY" "$KEY.pub"
    ssh-keygen -q -t ed25519 -N "" -C "lia-ops-client" -f "$KEY"
    say "key pair written to $CLIENT_DIR"
fi
cp /etc/ssh/ssh_host_ed25519_key.pub "$CLIENT_DIR/host_key.pub"
chown "$CLIENT_OWNER:$CLIENT_GROUP" "$KEY" "$KEY.pub" "$CLIENT_DIR/host_key.pub"
chmod 0600 "$KEY"
chmod 0644 "$KEY.pub" "$CLIENT_DIR/host_key.pub"

install -d -o root -g root -m 0755 "$ETC_DIR"
printf 'restrict,from="%s",command="%s" %s\n' "$FROM" "$GATE" "$(cat "$KEY.pub")" \
    > "$ETC_DIR/authorized_keys.new"
chmod 0644 "$ETC_DIR/authorized_keys.new"
mv "$ETC_DIR/authorized_keys.new" "$ETC_DIR/authorized_keys"

# The key that is trusted lives in THAT directory: a later run is told so.
printf 'ops_user=%s\nclient_dir=%s\nclient_owner=%s\nfrom=%s\nskip_cli=%s\n' \
    "$OPS_USER" "$CLIENT_DIR" "$CLIENT_OWNER" "$FROM" "$SKIP_CLI" > "$RECORD.new"
chmod 0644 "$RECORD.new"
mv "$RECORD.new" "$RECORD"

# --- sshd: one forced command for this account, nothing else -------------------

# A host that names who may log in must name this account too. A host that
# names nobody must NOT get such a line: it would lock every other account out.
ALLOW_LINE=""
if sshd -T 2>/dev/null | awk 'tolower($1) == "allowusers" { print $2 }' | grep -qvx "$OPS_USER"; then
    ALLOW_LINE="AllowUsers $OPS_USER"
fi
WANTED_DROPIN=$(mktemp)
{
    printf '# Managed by the LIA operations kit (install.sh). Do not edit: run the installer again.\n'
    [ -z "$ALLOW_LINE" ] || printf '%s\n' "$ALLOW_LINE"
    printf 'Match User %s\n' "$OPS_USER"
    printf '    AuthorizedKeysFile %s/authorized_keys\n' "$ETC_DIR"
    printf '    AuthenticationMethods publickey\n'
    printf '    PasswordAuthentication no\n'
    printf '    KbdInteractiveAuthentication no\n'
    printf '    ForceCommand %s\n' "$GATE"
    printf '    PermitTTY no\n'
    printf '    DisableForwarding yes\n'
    printf '    PermitUserRC no\n'
    printf 'Match all\n'
} > "$WANTED_DROPIN"
# A run that changes nothing of this rule leaves sshd alone — every deployment
# runs this installer — provided the daemon was already asked to load that rule.
if [ -f "$SSHD_DROPIN" ] && cmp -s "$WANTED_DROPIN" "$SSHD_DROPIN" \
    && [ "$(cat "$SSHD_LOADED" 2>/dev/null)" = "$(cksum < "$SSHD_DROPIN")" ]; then
    rm -f "$WANTED_DROPIN"
    say "sshd left as it is"
else
    PREVIOUS_DROPIN=""
    if [ -f "$SSHD_DROPIN" ]; then
        PREVIOUS_DROPIN=$(mktemp)
        cp -p "$SSHD_DROPIN" "$PREVIOUS_DROPIN"
    fi
    install -o root -g root -m 0644 "$WANTED_DROPIN" "$SSHD_DROPIN"
    rm -f "$WANTED_DROPIN"
    if ! sshd -t; then
        if [ -n "$PREVIOUS_DROPIN" ]; then
            install -o root -g root -m 0644 "$PREVIOUS_DROPIN" "$SSHD_DROPIN"
            rm -f "$PREVIOUS_DROPIN"
        else
            rm -f "$SSHD_DROPIN"
        fi
        die "sshd refused the configuration: nothing was changed in $SSHD_DROPIN_DIR"
    fi
    [ -z "$PREVIOUS_DROPIN" ] || rm -f "$PREVIOUS_DROPIN"
    if systemctl reload ssh 2>/dev/null || systemctl reload sshd 2>/dev/null; then
        cksum < "$SSHD_DROPIN" > "$SSHD_LOADED"
        say "sshd reloaded"
    else
        rm -f "$SSHD_LOADED"
        say "WARNING: sshd could not be reloaded from here — reload it yourself for the access to take effect"
    fi
fi

# --- sudo: the reboot, and only the reboot -------------------------------------

SUDOERS="/etc/sudoers.d/$OPS_USER"
printf '%s ALL=(root) NOPASSWD: %s\n' "$OPS_USER" "$REBOOT" > "$SUDOERS.new"
chmod 0440 "$SUDOERS.new"
visudo -cf "$SUDOERS.new" >/dev/null || { rm -f "$SUDOERS.new"; die "sudo refused the rule"; }
mv "$SUDOERS.new" "$SUDOERS"

# --- The Claude CLI, for this account, when it has none that starts -------------

as_ops() { runuser -u "$OPS_USER" -- env -i HOME="$OPS_HOME" USER="$OPS_USER" LOGNAME="$OPS_USER" PATH="/usr/local/bin:/usr/bin:/bin" "$@"; }

PINNED=$(tr -d '[:space:]' < "$KIT_DST/CLI_VERSION")
printf '%s' "$PINNED" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$' || die "CLI_VERSION is not a version"
CLI="$OPS_HOME/.local/bin/claude"
# Installed means it states its version: an update can leave a CLI that no longer
# starts (measured 2026-12-08), and running this installer again is the way back.
cli_starts() { [ -x "$CLI" ] && as_ops timeout 30 "$CLI" --version >/dev/null 2>&1; }

if cli_starts; then
    say "the Claude CLI is already installed for $OPS_USER: left as it is"
else
    if [ -e "$CLI" ]; then
        say "the Claude CLI of $OPS_USER does not start"
    fi
    if [ "$SKIP_CLI" -eq 1 ]; then
        say "the Claude CLI was not installed (--skip-cli)"
    else
        for tool in curl bash; do
            command -v "$tool" >/dev/null 2>&1 || die "the Claude CLI's installer needs $tool"
        done
        INSTALLER=$(mktemp)
        curl -fsSL "$CLI_INSTALLER_URL" -o "$INSTALLER" || { rm -f "$INSTALLER"; die "could not download the Claude CLI's installer"; }
        chmod 0644 "$INSTALLER"
        as_ops bash "$INSTALLER" "$PINNED" >/dev/null || { rm -f "$INSTALLER"; die "the Claude CLI's installer failed"; }
        rm -f "$INSTALLER"
        cli_starts || die "the Claude CLI's installer left no $CLI that starts"
        say "Claude CLI $PINNED installed for $OPS_USER"
    fi
fi

# --- The kit answers ------------------------------------------------------------

INFO=$(as_ops /usr/bin/python3 -I "$KIT_DST/bin/lia-ops-gate" info) || die "the kit does not answer"
printf '%s' "$INFO" | grep -q '"t": "info"' || die "the kit answered something else than its info"
CLI_VERSION_NOW=$(printf '%s' "$INFO" | sed -n 's/.*"cli_version": "\([0-9.]*\)".*/\1/p')

# --- The kit judges as it should, on this host's own Python ---------------------
# What runs with no card is a read the kit's judge proves; a removal is refused
# whatever was approved (ADR-408, R60-R66). Proven where it runs, at every install
# and at every deployment that updates the kit.

judged() {
    printf '{"tool_name": "Bash", "tool_use_id": "install-check", "tool_input": {"command": "%s"}}' "$1" \
        | as_ops /usr/bin/python3 -I "$KIT_DST/bin/lia-ops-hook" 2>/dev/null
}
judged "uptime" | grep -q '"permissionDecision": "allow"' \
    || die "the kit's hook does not let a read through on this host"
judged "rm $KIT_DST/install-check" | grep -q '"permissionDecision": "deny"' \
    || die "the kit's hook does not refuse a removal on this host"
say "the kit's judge holds on this host: a read runs, a removal is refused"

say "done."
say "  account ....... $OPS_USER (groups: $(id -nG "$OPS_USER"))"
say "  kit ........... $KIT_DST"
say "  Claude CLI .... ${CLI_VERSION_NOW:-none} (measured on $PINNED)"
say "  LIA's files ... $CLIENT_DIR/id_ed25519 and $CLIENT_DIR/host_key.pub (owner $CLIENT_OWNER)"
say "next: declare this host in LIA (DEVOPS_SERVERS), set the CLI's credential in"
say "      LIA's administration, and run the self-test from there."
