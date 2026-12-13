#!/bin/sh
# LIA operations kit — keep an INSTALLED kit equal to this one.
#
# Run by a deployment, as the deploying operator, from the kit it ships:
#     sh infrastructure/claude-cli/host/update.sh
#
# It never installs a kit: an account and an sshd rule are the operator's
# deliberate act (install.sh, with the directory LIA's files go to). It only
# runs the installer again, with no argument, when the installed kit differs
# from this one — the installer then reuses the settings of its first run.
# An unchanged kit costs no sudo and changes nothing.
#
# It always exits 0 and prints ONE last line for its caller:
#     KIT_ABSENT    no kit is installed on this host; nothing was done
#     KIT_CURRENT   the installed kit is this one; nothing was done
#     KIT_UPDATED   the installer ran; the installed kit is now this one
#     KIT_FAILED    the installer did not run to its end (its output is above)

set -u

HERE=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
INSTALLED="${LIA_OPS_KIT_DIR:-/opt/lia-ops}"

# The name of a kit's files, by THIS kit's own rule: an installed kit too old
# to name itself, or one missing a file, has no name and is updated.
fingerprint() {
    /usr/bin/python3 -I -c '
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from lia_ops import kit_fingerprint

print(kit_fingerprint(Path(sys.argv[2])))
' "$HERE" "$1" 2>/dev/null
}

if [ ! -d "$INSTALLED/lia_ops" ]; then
    echo KIT_ABSENT
    exit 0
fi

shipped=$(fingerprint "$HERE") || shipped=""
installed=$(fingerprint "$INSTALLED") || installed=""
if [ -n "$shipped" ] && [ "$shipped" = "$installed" ]; then
    echo KIT_CURRENT
    exit 0
fi

if [ -n "$shipped" ] && sudo -n sh "$HERE/install.sh" \
    && [ "$(fingerprint "$INSTALLED")" = "$shipped" ]; then
    echo KIT_UPDATED
else
    echo KIT_FAILED
fi
exit 0
