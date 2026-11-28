#!/usr/bin/env bash
# Readiness gate with provenance manifest + automatic rollback (audit F008).
#
# Sourced by the generated prod deploy.sh. Turns the previously text-only
# rollback into an operational one and records what was actually deployed:
#
#   1. before building, capture the currently-running images as a rollback point;
#   2. after `up`, poll /ready;
#   3. on success  -> write a release manifest (version, commit, build date,
#      image digests, timestamp), rotating the previous one to *.previous;
#   4. on failure  -> restore the captured images, recreate, re-check /ready, and
#      exit non-zero either way so the operator is never left guessing;
#   5. when the skill-sandbox overlay is deployed, prove the API reaches the
#      Docker socket — /ready cannot see it — and fail (without rollback) if not;
#   6. recreate the stack the ONE way the deploy and the rollback share: the
#      collectors last (recreate_services_collectors_last). The deploy requires
#      this library and stops before the build when it is missing.
#
# Every command is guarded so a missing previous image (first deploy) degrades
# gracefully. All the docker/curl calls are indirected through functions so the
# gate is unit-testable by overriding them. Those hermetic tests live in the repo
# at scripts/deploy/lib/test_deploy_readiness_gate.sh (run in CI); the deploy
# bundle ships this library alone, not the test.

set -euo pipefail

# --- Indirections (overridable in tests) ------------------------------------
# Maintainer default: base + skill-sandbox (socket script skills) + devops
# (in-container Claude CLI). Overlays preserve the pre-split behavior of the
# reference host EXACTLY; generic self-host installs never load them.
: "${COMPOSE_FILE:=docker-compose.prod.yml:docker-compose.skill-sandbox.yml:docker-compose.devops.yml}"
: "${ROLLBACK_IMAGES:=lia-api:local lia-web:local}"  # explicit compose image tags
: "${MANIFEST_PATH:=release-manifest.json}"
: "${READY_URL:=https://localhost:8000/ready}"
: "${READY_URL_HTTP:=http://localhost:8000/ready}"
: "${READY_RETRIES:=30}"
: "${READY_SLEEP:=2}"
# The overlay that hands the API the host's Docker socket (group_add DOCKER_GID).
: "${SANDBOX_OVERLAY:=docker-compose.skill-sandbox.yml}"

# Native COMPOSE_FILE parsing (B15): the value is a colon-separated CHAIN —
# wrapping it in one -f would be an invalid filename. Compose splits it
# itself when the variable is exported for the invocation.
_dc() { COMPOSE_FILE="$COMPOSE_FILE" docker compose "$@"; }
_docker() { docker "$@"; }
_curl_ready() { curl -fsk "$READY_URL" >/dev/null 2>&1 || curl -fs "$READY_URL_HTTP" >/dev/null 2>&1; }
# As the API's own user, the way the sandbox executor calls it.
_api_reaches_docker() { _dc exec -T api docker version --format '{{.Server.Version}}' >/dev/null 2>&1; }
_now_iso() { date -u +%Y-%m-%dT%H:%M:%SZ; }

# --- Recreation, the collectors last ----------------------------------------
# The services that SHIP what the others emit are recreated after every other
# one (ADR-211 amendment 2026-11-25). `up --force-recreate` alone stops a
# receiver before its sender: Loki before Alloy (promtail), killed at 10 s on 33
# deployments out of 33 from 2026-11-15 to 11-24; Prometheus beside Tempo, whose
# metrics generator then waits on its remote write until killed (16 of 33).
# Kept running, a collector follows the old containers to their last line;
# recreated last, it drains to a live receiver. Whatever depends on a collector
# goes last too (grafana on tempo): listed first, it would drag a changed
# collector into the first wave as its dependency. A name absent from the
# active profiles is simply not there (a host without observability).
: "${DEPLOY_COLLECTOR_SERVICES:=promtail tempo grafana}"

# Recreate every service of the active profiles, the collectors last. The
# arguments go to both `up` calls (the deploy passes --wait, the rollback
# --no-build). Returns non-zero at the first failure, and when compose lists
# nothing: an empty list would start nothing and still read as a success.
recreate_services_collectors_last() {
    local listed service
    local -a others=() collectors=()
    listed="$(_dc config --services)" || return 1
    while IFS= read -r service; do
        [ -n "$service" ] || continue
        case " $DEPLOY_COLLECTOR_SERVICES " in
            *" $service "*) collectors+=("$service") ;;
            *) others+=("$service") ;;
        esac
    done <<<"$listed"
    if [ "${#others[@]}" -eq 0 ] && [ "${#collectors[@]}" -eq 0 ]; then
        echo "ERREUR: docker compose ne liste aucun service a recreer." >&2
        return 1
    fi
    if [ "${#others[@]}" -gt 0 ]; then
        _dc up -d --force-recreate "$@" "${others[@]}" || return 1
    fi
    if [ "${#collectors[@]}" -gt 0 ]; then
        _dc up -d --force-recreate --no-deps "$@" "${collectors[@]}" || return 1
    fi
}

# --- Rollback point ----------------------------------------------------------
# Tag each current image as ``<image>__rollback`` BEFORE the new build overwrites
# it, so a failed deploy can be reverted without a rebuild.
capture_rollback_point() {
    for img in $ROLLBACK_IMAGES; do
        if _docker image inspect "$img" >/dev/null 2>&1; then
            _docker tag "$img" "${img%%:*}:__rollback" || true
            echo "  -> rollback point captured: ${img%%:*}:__rollback"
        else
            echo "  -> no current '$img' (first deploy?) — rollback point skipped"
        fi
    done
}

restore_rollback_point() {
    local restored=0
    for img in $ROLLBACK_IMAGES; do
        local rb="${img%%:*}:__rollback"
        if _docker image inspect "$rb" >/dev/null 2>&1; then
            _docker tag "$rb" "$img" || true
            restored=1
        fi
    done
    [ "$restored" -eq 1 ] || { echo "  -> no rollback point to restore" >&2; return 1; }
    recreate_services_collectors_last --no-build >/dev/null 2>&1 || return 1
    return 0
}

# --- Readiness ---------------------------------------------------------------
poll_ready() {
    local i
    for i in $(seq 1 "$READY_RETRIES"); do
        if _curl_ready; then return 0; fi
        sleep "$READY_SLEEP"
    done
    return 1
}

# --- Sandbox socket ----------------------------------------------------------
# /ready never touches the Docker socket, so a group_add that is not the host's
# docker group passes every health check while every sandboxed script dies on
# a socket EACCES (production, observed 2026-10-02 -> 10-08, DOCKER_GID=999 against a
# host group of 984). Probed only when the overlay that grants it is deployed.
check_sandbox_socket() {
    case ":$COMPOSE_FILE:" in
        *":$SANDBOX_OVERLAY:"*) ;;
        *) return 0 ;;
    esac
    if _api_reaches_docker; then
        echo "  -> API -> socket Docker OK (bac a sable des scripts)"
        return 0
    fi
    echo "ERREUR: l'API ne joint pas le socket Docker: tout script du bac a sable echouera." >&2
    echo "  -> Comparer DOCKER_GID dans .env a: stat -c '%g' /var/run/docker.sock" >&2
    return 1
}

# --- Manifest ----------------------------------------------------------------
write_release_manifest() {
    [ -f "$MANIFEST_PATH" ] && cp -f "$MANIFEST_PATH" "${MANIFEST_PATH}.previous" 2>/dev/null || true
    local api_digest web_digest
    api_digest="$(_docker image inspect --format '{{.Id}}' lia-api:local 2>/dev/null || echo unknown)"
    web_digest="$(_docker image inspect --format '{{.Id}}' lia-web:local 2>/dev/null || echo unknown)"
    cat > "$MANIFEST_PATH" <<JSON
{
  "app_version": "${APP_VERSION:-unknown}",
  "git_commit_sha": "${GIT_COMMIT_SHA:-unknown}",
  "build_date": "${BUILD_DATE:-unknown}",
  "deployed_at": "$(_now_iso)",
  "api_image_id": "${api_digest}",
  "web_image_id": "${web_digest}",
  "status": "deployed"
}
JSON
    echo "  -> release manifest written: $MANIFEST_PATH (version ${APP_VERSION:-unknown}, commit ${GIT_COMMIT_SHA:-unknown})"
}

# --- Orchestrator ------------------------------------------------------------
# Call AFTER `docker compose ... up -d`. Returns 0 on ready, rolls back and
# returns 1 on failure.
run_readiness_gate() {
    echo "  -> Verification de la readiness (/ready)..."
    if poll_ready; then
        echo "  -> API prete (/ready OK)"
        write_release_manifest
        # No rollback on a socket failure: the previous image reads the same
        # .env and the same group, so it would fail the same way. The deploy is
        # reported failed and the cause is named.
        check_sandbox_socket || return 1
        return 0
    fi

    echo "ERREUR: l'API n'est pas prete (/ready) apres readiness window." >&2
    echo "  -> Rollback automatique vers l'image precedente (F008)..." >&2
    if restore_rollback_point && poll_ready; then
        echo "  -> Rollback reussi: l'image precedente est de nouveau prete (/ready OK)." >&2
        echo "     Le deploiement a ECHOUE mais le service est restaure. Investiguer:" >&2
        echo "       _dc ps ; _dc logs --tail=120 api" >&2
        return 1
    fi
    echo "ERREUR CRITIQUE: rollback impossible ou toujours pas pret. Intervention manuelle requise." >&2
    echo "    docker compose -f $COMPOSE_FILE ps" >&2
    echo "    docker compose -f $COMPOSE_FILE logs --tail=120 api" >&2
    return 1
}
