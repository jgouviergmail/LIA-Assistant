#!/usr/bin/env bash
# Hermetic tests for deploy_volume_carry.sh (ADR-395): a root left in the old
# container's own filesystem is carried into its new volume, a mounted or empty
# one is left alone, an unrestorable archive is kept and named, an unrestored
# carry blocks the next capture -- no Docker, no network.
# Run:  bash scripts/deploy/lib/test_deploy_volume_carry.sh
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
FAILS_FILE="$(mktemp)"
trap 'rm -f "$FAILS_FILE"' EXIT

_ok() { echo "  ok: $1"; }
_bad() { echo "x" >>"$FAILS_FILE"; echo "  FAIL: $1" >&2; }
_eq() { if [ "$2" = "$3" ]; then _ok "$1"; else _bad "$1 (got '$2' expected '$3')"; fi; }

# Whether chmod is honoured here: Linux (CI, the host) yes, Git Bash on NTFS no.
_posix_modes() {
    local probe; probe="$(mktemp -d)"
    chmod 700 "$probe"
    [ "$(stat -c '%a' "$probe")" = "700" ]; local rc=$?
    rm -rf "$probe"
    return "$rc"
}

# A fake old container: its files live under $FAKE_FS; a path listed in
# $FAKE_MOUNTS is a volume, so -- like `docker diff` -- its content is not in
# the layer; tar archives stand for `docker cp`.
_fake_world() {
    export CARRY_DIR; CARRY_DIR="$(mktemp -d)/carry"
    export FAKE_FS; FAKE_FS="$(mktemp -d)"
    export FAKE_TARGET; FAKE_TARGET="$(mktemp -d)"
    export FAKE_STATE; FAKE_STATE="$(mktemp)"
    echo running >"$FAKE_STATE"
    source "$HERE/deploy_volume_carry.sh"
    set +e  # the lib runs with set -e; the tests assert on return codes
    _carry_declared_roots() { printf '%s\n' /app/data/attachments /app/data/rag_uploads /app/data/exports; }
    _carry_dc() {
        case "$1" in
            ps) echo "cafe1234" ;;
            stop) echo stopped >"$FAKE_STATE" ;;
            *) return 1 ;;
        esac
    }
    _carry_docker() {
        if [ "$1" = inspect ]; then
            if [ "$(cat "$FAKE_STATE")" = running ]; then echo 'true false'; else echo 'false false'; fi
        else
            return 1
        fi
    }
    _carry_layer_changes() {
        local entry mount mounted
        (cd "$FAKE_FS" && find . -mindepth 1 | sed 's|^\.||') | while IFS= read -r entry; do
            mounted=0
            while IFS= read -r mount; do
                [ -n "$mount" ] || continue
                case "$entry" in "$mount" | "$mount"/*) mounted=1 ;; esac
            done <<<"${FAKE_MOUNTS:-}"
            [ "$mounted" -eq 1 ] || echo "A $entry"
        done
    }
    _carry_export() { tar -c -C "$FAKE_FS$(dirname "$2")" "$(basename "$2")"; }
    _carry_import() { mkdir -p "$FAKE_TARGET$1" && tar -x -C "$FAKE_TARGET$1"; }
}

test_an_unmounted_root_is_carried_into_its_volume() (
    _fake_world
    FAKE_MOUNTS="/app/data/attachments"
    mkdir -p "$FAKE_FS/app/data/rag_uploads/u1/s1" "$FAKE_FS/app/data/attachments/u1"
    echo pdf >"$FAKE_FS/app/data/rag_uploads/u1/s1/a.pdf"
    echo att >"$FAKE_FS/app/data/attachments/u1/b.png"
    capture_unmounted_data >/dev/null; rc=$?
    _eq "carry: capture succeeds" "$rc" 0
    _eq "carry: only the unmounted, non-empty root is listed" \
        "$(cut -f2 "$CARRY_DIR/carried.tsv")" "/app/data/rag_uploads"
    if _posix_modes; then
        _eq "carry: the archive waits in a private directory" "$(stat -c '%a' "$CARRY_DIR")" "700"
    else
        _ok "carry: private directory (modes not enforced by this filesystem: Git Bash on NTFS)"
    fi
    restore_unmounted_data >/dev/null; rc=$?
    _eq "carry: restore succeeds" "$rc" 0
    _eq "carry: the file is in the new volume" \
        "$(cat "$FAKE_TARGET/app/data/rag_uploads/u1/s1/a.pdf")" "pdf"
    _eq "carry: nothing is left waiting" "$(ls -A "$CARRY_DIR")" ""
)

test_a_mounted_or_empty_root_is_left_alone() (
    _fake_world
    FAKE_MOUNTS=$'/app/data/attachments\n/app/data/rag_uploads'
    mkdir -p "$FAKE_FS/app/data/rag_uploads/u1" "$FAKE_FS/app/data/exports"
    echo pdf >"$FAKE_FS/app/data/rag_uploads/u1/a.pdf"
    capture_unmounted_data >/dev/null; rc=$?
    _eq "steady: capture succeeds" "$rc" 0
    _eq "steady: nothing is captured" "$( [ -e "$CARRY_DIR/carried.tsv" ] && echo yes || echo no)" "no"
    restore_unmounted_data >/dev/null; rc=$?
    _eq "steady: restore is a no-op" "$rc" 0
)

test_a_parent_mount_covers_its_children() (
    _fake_world
    FAKE_MOUNTS="/app/data"
    mkdir -p "$FAKE_FS/app/data/exports/u1"
    echo zip >"$FAKE_FS/app/data/exports/u1/x.zip"
    capture_unmounted_data >/dev/null
    _eq "parent: nothing is captured" "$( [ -e "$CARRY_DIR/carried.tsv" ] && echo yes || echo no)" "no"
)

test_the_layer_is_read_even_from_a_stopped_container() (
    # `docker diff` and `docker cp` both answer for a stopped or restarting
    # container: no probe may need it to run (a `docker exec` would).
    _fake_world
    FAKE_MOUNTS=""
    echo stopped >"$FAKE_STATE"
    mkdir -p "$FAKE_FS/app/data/rag_uploads/u1"
    echo pdf >"$FAKE_FS/app/data/rag_uploads/u1/a.pdf"
    capture_unmounted_data >/dev/null; rc=$?
    _eq "stopped: capture succeeds" "$rc" 0
    _eq "stopped: the root is carried" "$(cut -f2 "$CARRY_DIR/carried.tsv")" "/app/data/rag_uploads"
)

test_an_unrestorable_archive_is_kept_and_blocks_the_next_capture() (
    _fake_world
    FAKE_MOUNTS=""
    mkdir -p "$FAKE_FS/app/data/exports/u1"
    echo zip >"$FAKE_FS/app/data/exports/u1/x.zip"
    capture_unmounted_data >/dev/null
    _carry_import() { return 1; }
    restore_unmounted_data >/dev/null 2>&1; rc=$?
    _eq "kept: restore reports the failure" "$rc" 1
    _eq "kept: the archive is still there" \
        "$( [ -s "$CARRY_DIR/root-1.tar" ] && echo yes || echo no)" "yes"
    capture_unmounted_data >/dev/null 2>&1; rc=$?
    _eq "kept: the next capture refuses to overwrite it" "$rc" 1
)

test_a_failed_copy_undoes_the_whole_capture() (
    _fake_world
    FAKE_MOUNTS=""
    mkdir -p "$FAKE_FS/app/data/attachments/u1" "$FAKE_FS/app/data/rag_uploads/u1"
    echo a >"$FAKE_FS/app/data/attachments/u1/a"
    echo r >"$FAKE_FS/app/data/rag_uploads/u1/r"
    _carry_export() {  # the first root copies, the second fails
        [ "$2" = "/app/data/rag_uploads" ] && return 1
        tar -c -C "$FAKE_FS$(dirname "$2")" "$(basename "$2")"
    }
    capture_unmounted_data >/dev/null 2>&1; rc=$?
    _eq "undo: capture reports the failure" "$rc" 1
    _eq "undo: no manifest is left to block the next deployment" \
        "$( [ -e "$CARRY_DIR/carried.tsv" ] && echo yes || echo no)" "no"
    _eq "undo: no archive is left behind" "$(ls -A "$CARRY_DIR" 2>/dev/null)" ""
)

test_multiple_containers_are_not_silently_dropped() (
    source "$HERE/deploy_volume_carry.sh"
    set +e
    _carry_dc() { printf 'first111\nsecond22\n'; }
    _carry_container >/dev/null; rc=$?
    _eq "ids: several writable layers require an explicit merge" "$rc" 1
)

test_no_declared_root_is_a_refusal() (
    _fake_world
    _carry_declared_roots() { return 0; }
    capture_unmounted_data >/dev/null 2>&1; rc=$?
    _eq "silent image: capture refuses" "$rc" 1
)

test_no_container_nothing_to_carry() (
    _fake_world
    _carry_container() { echo ""; }
    capture_unmounted_data >/dev/null; rc=$?
    _eq "first deploy: capture succeeds with nothing to do" "$rc" 0
)

test_an_unreadable_container_inventory_refuses_capture() (
    _fake_world
    _carry_dc() { return 1; }
    capture_unmounted_data >/dev/null 2>&1; rc=$?
    _eq "inventory failure: capture refuses to claim that there is no old container" "$rc" 1
)

test_shutdown_writes_reach_the_new_volume() (
    _fake_world
    mkdir -p "$FAKE_FS/app/data/exports/u1"
    _carry_dc() {
        case "$1" in
            ps) echo cafe1234 ;;
            stop)
                echo final >"$FAKE_FS/app/data/exports/u1/final.zip"
                echo stopped >"$FAKE_STATE" ;;
            *) return 1 ;;
        esac
    }
    capture_unmounted_data >/dev/null; rc=$?
    _eq "shutdown: capture succeeds" "$rc" 0
    restore_unmounted_data >/dev/null; rc=$?
    _eq "shutdown: restore succeeds" "$rc" 0
    _eq "shutdown: the last write before stop reaches the new volume" \
        "$(cat "$FAKE_TARGET/app/data/exports/u1/final.zip" 2>/dev/null)" final
)

test_a_failed_stop_refuses_capture() (
    _fake_world
    mkdir -p "$FAKE_FS/app/data/exports/u1"
    echo final >"$FAKE_FS/app/data/exports/u1/final.zip"
    _carry_dc() { [ "$1" = ps ] && { echo cafe1234; return 0; }; return 1; }
    capture_unmounted_data >/dev/null 2>&1; rc=$?
    _eq "stop failure: capture refuses a moving source" "$rc" 1
)

test_restore_refuses_a_running_api() (
    _fake_world
    mkdir -p "$FAKE_FS/app/data/exports/u1"
    echo final >"$FAKE_FS/app/data/exports/u1/final.zip"
    capture_unmounted_data >/dev/null
    echo running >"$FAKE_STATE"
    restore_unmounted_data >/dev/null 2>&1; rc=$?
    _eq "running: restore refuses to overwrite live writes" "$rc" 1
    _eq "running: the target was not changed" \
        "$(find "$FAKE_TARGET" -type f | wc -l | tr -d ' ')" 0
)

test_a_process_death_between_imports_can_resume() (
    _fake_world
    mkdir -p "$FAKE_FS/app/data/attachments/u1" "$FAKE_FS/app/data/exports/u1"
    echo first >"$FAKE_FS/app/data/attachments/u1/a"
    echo second >"$FAKE_FS/app/data/exports/u1/b"
    capture_unmounted_data >/dev/null
    (
        _carry_import() {
            if [ -f "$FAKE_TARGET/app/data/attachments/u1/a" ]; then exit 77; fi
            mkdir -p "$FAKE_TARGET$1" && tar -x -C "$FAKE_TARGET$1"
        }
        restore_unmounted_data >/dev/null 2>&1
    ); rc=$?
    _eq "interrupted: the process died between imports" "$rc" 77
    restore_unmounted_data >/dev/null 2>&1; rc=$?
    _eq "interrupted: retry completes" "$rc" 0
    _eq "interrupted: the first file is intact" "$(cat "$FAKE_TARGET/app/data/attachments/u1/a")" first
    _eq "interrupted: the second file is restored" "$(cat "$FAKE_TARGET/app/data/exports/u1/b")" second
    _eq "interrupted: no archive remains" "$(ls -A "$CARRY_DIR")" ""
)

test_an_unwritable_manifest_is_not_a_success() (
    _fake_world
    mkdir -p "$FAKE_FS/app/data/exports/u1" "$CARRY_DIR/carried.tsv"
    echo data >"$FAKE_FS/app/data/exports/u1/a"
    capture_unmounted_data >/dev/null 2>&1; rc=$?
    _eq "manifest: an unpublished archive is not a successful capture" "$rc" 1
)

echo "deploy_volume_carry.sh"
test_an_unmounted_root_is_carried_into_its_volume
test_a_mounted_or_empty_root_is_left_alone
test_a_parent_mount_covers_its_children
test_the_layer_is_read_even_from_a_stopped_container
test_an_unrestorable_archive_is_kept_and_blocks_the_next_capture
test_a_failed_copy_undoes_the_whole_capture
test_multiple_containers_are_not_silently_dropped
test_no_declared_root_is_a_refusal
test_no_container_nothing_to_carry
test_an_unreadable_container_inventory_refuses_capture
test_shutdown_writes_reach_the_new_volume
test_a_failed_stop_refuses_capture
test_restore_refuses_a_running_api
test_a_process_death_between_imports_can_resume
test_an_unwritable_manifest_is_not_a_success

fails="$(wc -l <"$FAILS_FILE" | tr -d ' ')"
if [ "$fails" -ne 0 ]; then
    echo "$fails failure(s)" >&2
    exit 1
fi
echo "all passed"
