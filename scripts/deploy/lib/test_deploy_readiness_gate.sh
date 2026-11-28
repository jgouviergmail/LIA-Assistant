#!/usr/bin/env bash
# Hermetic tests for deploy_readiness_gate.sh (audit F008): success, red
# readiness with successful rollback, and unrecoverable failure — no Docker, no
# network. Run:  bash scripts/deploy/lib/test_deploy_readiness_gate.sh
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# Subshells append one line per failure here; the parent tallies at the end.
FAILS_FILE="$(mktemp)"
trap 'rm -f "$FAILS_FILE"' EXIT

_ok() { echo "  ok: $1"; }
_bad() { echo "x" >>"$FAILS_FILE"; echo "  FAIL: $1" >&2; }
_eq() { if [ "$2" -eq "$3" ]; then _ok "$1"; else _bad "$1 (rc=$2 exp=$3)"; fi; }
_has() { if grep -q "$3" "$2" 2>/dev/null; then _ok "$1"; else _bad "$1 (missing '$3')"; fi; }
_absent() { if grep -q "$3" "$2" 2>/dev/null; then _bad "$1 (found '$3')"; else _ok "$1"; fi; }

# --- guard: no CRLF in any deploy shell script -------------------------------
# Git Bash on Windows silently tolerates CRLF in bash scripts; bash on Linux
# (CI, the production host) fails with "$'\r': command not found". Detect the
# drift here, hermetically, before it ships.
test_no_crlf_in_deploy_shell_scripts() (
    deploy_root="$(cd "$HERE/.." && pwd)"
    found=0
    while IFS= read -r -d '' f; do
        if grep -qU $'\r' "$f"; then
            _bad "CRLF line endings in $f (normalize: sed -i 's/\\r\$//' \"$f\")"
            found=1
        fi
    done < <(find "$deploy_root" -name '*.sh' -type f -print0)
    [ "$found" -eq 0 ] && _ok "no CRLF in scripts/deploy shell scripts"
)

# --- ready green: manifest written, rollback never called -------------------
test_ready_green_writes_manifest_no_rollback() (
    export MANIFEST_PATH; MANIFEST_PATH="$(mktemp)"
    export READY_RETRIES=1 READY_SLEEP=0 APP_VERSION=1.24.0 GIT_COMMIT_SHA=abc123
    source "$HERE/deploy_readiness_gate.sh"
    set +e  # the lib runs with set -e; disable it here to assert on return codes
    _curl_ready() { return 0; }
    _docker() { echo "sha256:deadbeef"; return 0; }
    _api_reaches_docker() { return 0; }
    restore_rollback_point() { echo "ROLLBACK_CALLED"; return 0; }
    out="$(run_readiness_gate 2>&1)"; rc=$?
    _eq "green: gate returns 0" "$rc" 0
    printf '%s' "$out" >"$MANIFEST_PATH.log"
    _absent "green: rollback not called" "$MANIFEST_PATH.log" "ROLLBACK_CALLED"
    _has "green: manifest has version" "$MANIFEST_PATH" '"app_version": "1.24.0"'
    _has "green: manifest status deployed" "$MANIFEST_PATH" '"status": "deployed"'
    rm -f "$MANIFEST_PATH" "$MANIFEST_PATH.previous" "$MANIFEST_PATH.log"
)

# --- ready red then rollback recovers: gate returns 1 (deploy failed) --------
test_ready_red_then_rollback_recovers() (
    export MANIFEST_PATH; MANIFEST_PATH="$(mktemp)"; rm -f "$MANIFEST_PATH"
    export READY_RETRIES=1 READY_SLEEP=0
    source "$HERE/deploy_readiness_gate.sh"
    set +e  # the lib runs with set -e; disable it here to assert on return codes
    _ROLLED=0
    _curl_ready() { [ "$_ROLLED" -eq 1 ]; }
    _dc() { return 0; }
    restore_rollback_point() { _ROLLED=1; return 0; }
    run_readiness_gate >/dev/null 2>&1; rc=$?
    _eq "red+rollback: gate returns 1 (failed but restored)" "$rc" 1
)

# --- ready red, rollback impossible: gate returns 1 (critical) --------------
test_ready_red_rollback_fails_is_critical() (
    export MANIFEST_PATH; MANIFEST_PATH="$(mktemp)"; rm -f "$MANIFEST_PATH"
    export READY_RETRIES=1 READY_SLEEP=0
    source "$HERE/deploy_readiness_gate.sh"
    set +e  # the lib runs with set -e; disable it here to assert on return codes
    _curl_ready() { return 1; }
    restore_rollback_point() { return 1; }
    run_readiness_gate >/dev/null 2>&1; rc=$?
    _eq "red+no-rollback: gate returns 1 (critical)" "$rc" 1
)

# --- ready green, API cannot reach the Docker socket: failed, NO rollback ---
# Production, observed 2026-10-02 -> 10-08: group_add carried a GID that was not the
# host's docker group. /ready stayed green while every sandboxed script died on
# a socket EACCES. The previous image reads the same .env, so a rollback would
# change nothing: the deploy is reported failed and names the cause.
test_sandbox_socket_unreachable_fails_without_rollback() (
    export MANIFEST_PATH; MANIFEST_PATH="$(mktemp)"
    export READY_RETRIES=1 READY_SLEEP=0
    source "$HERE/deploy_readiness_gate.sh"
    set +e  # the lib runs with set -e; disable it here to assert on return codes
    _curl_ready() { return 0; }
    _docker() { echo "sha256:x"; return 0; }
    _api_reaches_docker() { return 1; }
    restore_rollback_point() { echo "ROLLBACK_CALLED"; return 0; }
    out="$(run_readiness_gate 2>&1)"; rc=$?
    _eq "socket: gate returns 1" "$rc" 1
    printf '%s' "$out" >"$MANIFEST_PATH.log"
    _absent "socket: rollback not called" "$MANIFEST_PATH.log" "ROLLBACK_CALLED"
    _has "socket: the cause is named" "$MANIFEST_PATH.log" "DOCKER_GID"
    rm -f "$MANIFEST_PATH" "$MANIFEST_PATH.previous" "$MANIFEST_PATH.log"
)

# --- without the skill-sandbox overlay, the socket is nobody's business -----
test_no_sandbox_overlay_no_socket_probe() (
    export MANIFEST_PATH; MANIFEST_PATH="$(mktemp)"
    export READY_RETRIES=1 READY_SLEEP=0 COMPOSE_FILE=docker-compose.prod.yml
    source "$HERE/deploy_readiness_gate.sh"
    set +e  # the lib runs with set -e; disable it here to assert on return codes
    _curl_ready() { return 0; }
    _docker() { echo "sha256:x"; return 0; }
    _api_reaches_docker() { echo "PROBED"; return 1; }
    out="$(run_readiness_gate 2>&1)"; rc=$?
    _eq "no overlay: gate returns 0" "$rc" 0
    printf '%s' "$out" >"$MANIFEST_PATH.log"
    _absent "no overlay: socket not probed" "$MANIFEST_PATH.log" "PROBED"
    rm -f "$MANIFEST_PATH" "$MANIFEST_PATH.previous" "$MANIFEST_PATH.log"
)

# --- manifest rotation keeps the previous one -------------------------------
test_manifest_rotates_previous() (
    export MANIFEST_PATH; MANIFEST_PATH="$(mktemp)"
    echo '{"old":true}' >"$MANIFEST_PATH"
    export APP_VERSION=2.0.0 GIT_COMMIT_SHA=newsha
    source "$HERE/deploy_readiness_gate.sh"
    set +e  # the lib runs with set -e; disable it here to assert on return codes
    _docker() { echo "sha256:x"; }
    write_release_manifest >/dev/null 2>&1
    _has "rotate: .previous keeps old" "$MANIFEST_PATH.previous" '"old":true'
    _has "rotate: new manifest updated" "$MANIFEST_PATH" '2.0.0'
    rm -f "$MANIFEST_PATH" "$MANIFEST_PATH.previous"
)

# --- recreation: the collectors last (ADR-211 amendment 2026-11-25) ----------
# Measured: `up --force-recreate` recreated Loki before stopping Alloy, which drained
# its last batch to nobody and was killed at 10 s on 33 deployments out of 33.
_recreation_lab() {  # $1: services `config --services` lists; logs every _dc call
    export DC_LOG; DC_LOG="$(mktemp)"
    export DC_SERVICES="$1"
    _dc() {
        echo "$*" >>"$DC_LOG"
        if [ "$1" = config ]; then printf '%b' "$DC_SERVICES"; return 0; fi
        [ "${DC_FAIL_UP:-}" = 1 ] && [ "$1" = up ] && return 1
        return 0
    }
}

test_collectors_are_recreated_last() (
    source "$HERE/deploy_readiness_gate.sh"
    set +e
    _recreation_lab 'prometheus\nloki\npromtail\ntempo\napi\nweb\n'
    recreate_services_collectors_last --wait; rc=$?
    _eq "collectors last: returns 0" "$rc" 0
    calls="$(cat "$DC_LOG")"
    expected="$(printf 'config --services\nup -d --force-recreate --wait prometheus loki api web\nup -d --force-recreate --no-deps --wait promtail tempo')"
    if [ "$calls" = "$expected" ]; then _ok "collectors last: receivers first, then Alloy and Tempo"; else _bad "collectors last: calls were [$calls]"; fi
    rm -f "$DC_LOG"
)

test_no_collector_recreates_in_one_call() (
    source "$HERE/deploy_readiness_gate.sh"
    set +e
    _recreation_lab 'api\nweb\n'
    recreate_services_collectors_last --wait; rc=$?
    _eq "no collector: returns 0" "$rc" 0
    _eq "no collector: one up only" "$(grep -c '^up ' "$DC_LOG")" 1
    _has "no collector: every service in it" "$DC_LOG" 'up -d --force-recreate --wait api web'
    rm -f "$DC_LOG"
)

test_a_failed_first_up_never_recreates_the_collectors() (
    source "$HERE/deploy_readiness_gate.sh"
    set +e
    _recreation_lab 'loki\npromtail\napi\n'
    export DC_FAIL_UP=1
    recreate_services_collectors_last --wait; rc=$?
    _eq "failed up: returns 1" "$rc" 1
    _absent "failed up: collectors untouched" "$DC_LOG" 'promtail'
    rm -f "$DC_LOG"
)

test_no_listed_service_is_a_failure() (
    source "$HERE/deploy_readiness_gate.sh"
    set +e
    _recreation_lab ''
    recreate_services_collectors_last --wait >/dev/null 2>&1; rc=$?
    _eq "nothing listed: returns 1" "$rc" 1
    _absent "nothing listed: no up" "$DC_LOG" '^up '
    rm -f "$DC_LOG"
)

test_rollback_recreates_the_collectors_last() (
    source "$HERE/deploy_readiness_gate.sh"
    set +e
    _recreation_lab 'loki\npromtail\napi\n'
    _docker() { return 0; }
    restore_rollback_point; rc=$?
    _eq "rollback: returns 0" "$rc" 0
    calls="$(cat "$DC_LOG")"
    expected="$(printf 'config --services\nup -d --force-recreate --no-build loki api\nup -d --force-recreate --no-deps --no-build promtail')"
    if [ "$calls" = "$expected" ]; then _ok "rollback: same order, no build"; else _bad "rollback: calls were [$calls]"; fi
    rm -f "$DC_LOG"
)

echo "== deploy_readiness_gate.sh hermetic tests =="
test_no_crlf_in_deploy_shell_scripts
test_ready_green_writes_manifest_no_rollback
test_ready_red_then_rollback_recovers
test_ready_red_rollback_fails_is_critical
test_sandbox_socket_unreachable_fails_without_rollback
test_no_sandbox_overlay_no_socket_probe
test_manifest_rotates_previous
test_collectors_are_recreated_last
test_no_collector_recreates_in_one_call
test_a_failed_first_up_never_recreates_the_collectors
test_no_listed_service_is_a_failure
test_rollback_recreates_the_collectors_last

fails="$(wc -l <"$FAILS_FILE" | tr -d ' ')"
echo "== assertion failures: ${fails} =="
[ "${fails}" -eq 0 ]
