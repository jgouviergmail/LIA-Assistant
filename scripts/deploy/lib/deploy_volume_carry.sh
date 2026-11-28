#!/usr/bin/env bash
# Carry what the running API kept in its OWN filesystem into the volumes the
# new release mounts there (ADR-395).
#
# Sourced by the generated prod deploy.sh, around the switch:
#
#   capture_unmounted_data  BEFORE anything is switched: stop the old API,
#       honoring Compose's graceful shutdown, then for each durable
#       storage root the NEW image declares (python -m scripts.storage_roots,
#       run in that image), when the api container's OWN layer holds something
#       below the path (`docker diff`: it never lists a volume's content, and
#       it answers for a stopped or restarting container too), stream it out
#       as a tar archive;
#   restore_unmounted_data  BEFORE `up`: a one-shot container (no API startup)
#       extracts the archives, as the API's user, into the new volumes. The API
#       stays stopped until every import succeeds. Only then may it start.
#
# Until ADR-395, three durable roots had no volume in production: what the API
# wrote there lived in the container's writable layer and died with it at every
# deployment (the originals of 2 635 knowledge-space documents, 2026-11-19).
# The deployment that mounts their volumes recreates the container once more:
# this is how that last recreation loses nothing. On every later deployment all
# roots are already mounts, and nothing moves. The old API is stopped just
# before the switch either way; it cannot create an original after the snapshot.
#
# The archives wait OUTSIDE the deployed tree (it is swapped at every deploy),
# mode 700: they hold people's files. One that cannot be restored is kept and
# named, and the step fails with the old API still stopped; a capture refuses to
# start while an earlier carry is unrestored. Retry restoration before restarting
# the API. No archive is deleted until all imports are durably marked complete.
#
# Every docker call goes through an indirection so the hermetic tests
# (scripts/deploy/lib/test_deploy_volume_carry.sh) can replace it.

set -euo pipefail

: "${COMPOSE_FILE:=docker-compose.prod.yml:docker-compose.skill-sandbox.yml:docker-compose.devops.yml}"
: "${CARRY_DIR:=../lia-data/storage-carry}"
: "${CARRY_SERVICE:=api}"
# The live Compose project, when the caller runs from the staging directory.
: "${CARRY_PROJECT:=}"

_carry_dc() {
    if [ -n "$CARRY_PROJECT" ]; then
        COMPOSE_FILE="$COMPOSE_FILE" docker compose -p "$CARRY_PROJECT" "$@"
    else
        COMPOSE_FILE="$COMPOSE_FILE" docker compose "$@"
    fi
}
_carry_docker() { docker "$@"; }

# The durable roots the NEW image declares, one absolute path per line.
_carry_declared_roots() {
    _carry_dc run --rm --no-deps -T --entrypoint "" "$CARRY_SERVICE" \
        python -m scripts.storage_roots </dev/null | sed -n 's/^STORAGE_ROOT\t//p'
}
# The service's container (running or stopped), empty only when there is none.
# An unreadable inventory is a failure, never permission to drop the old layer. No
# pipe into `head`: under pipefail a closed pipe is a failure of its own.
_carry_container() {
    local ids
    ids="$(_carry_dc ps -a -q "$CARRY_SERVICE" 2>/dev/null)" || return 1
    # Merging several writable layers needs a conflict policy. Silently taking
    # the first one loses the others' files, so refuse that unsupported layout.
    case "$ids" in *$'\n'*) return 1 ;; esac
    printf '%s' "$ids"
}
# What the container wrote into its own writable layer (`A`dded, `C`hanged).
_carry_layer_changes() { _carry_docker diff "$1"; }
_carry_export() { _carry_docker cp "$1:$2" -; }
_carry_import() {
    _carry_dc run --rm --no-deps -T --entrypoint "" "$CARRY_SERVICE" tar -x -C "$1"
}
_carry_stopped() {
    local state
    state="$(_carry_docker inspect --format '{{.State.Running}} {{.State.Restarting}}' "$1")" || return 1
    [ "$state" = 'false false' ]
}

# Whether the layer holds something BELOW a path. A mounted path never matches
# (a volume's content is not in the layer); an empty directory has no entry
# below it.
_carry_layer_holds() {
    local path="$1" changes="$2" line
    while IFS= read -r line; do
        case "$line" in
            "A $path/"* | "C $path/"*) return 0 ;;
        esac
    done <<<"$changes"
    return 1
}

_carry_manifest() { printf '%s/carried.tsv' "$CARRY_DIR"; }

# The completion rename precedes deletion. After a crash, an unfinished batch
# reimports every archive into the still-quiescent destination; a finished one
# only resumes cleanup, never replaying old content over a running application.
_carry_cleanup_completed() {
    local completed="$CARRY_DIR/restored.tsv" name path
    [ -f "$completed" ] || return 0
    while IFS=$'\t' read -r name path; do
        [ -n "$name" ] || continue
        rm -f -- "$CARRY_DIR/$name.tar" || return 1
    done <"$completed"
    rm -f -- "$completed"
}

# A capture that fails undoes its own archives: nothing was switched, the data
# is still in the stopped container, and a manifest left behind would block
# the next deployment for nothing.
_carry_abort() {
    local manifest name path
    manifest="$(_carry_manifest)"
    if [ -f "$manifest" ]; then
        while IFS=$'\t' read -r name path; do
            [ -n "$name" ] && rm -f "$CARRY_DIR/$name.tar"
        done <"$manifest"
        rm -f "$manifest"
    fi
    return 1
}

# Both entry points are called as `if ! f` or `f || ...`: bash then IGNORES
# `set -e` inside them, so every step that can fail is checked by hand.
capture_unmounted_data() {
    local manifest roots container changes path name carried=0
    _carry_cleanup_completed || return 1
    manifest="$(_carry_manifest)"
    if [ -e "$manifest" ]; then
        echo "ERREUR: un transfert precedent n'a pas ete restaure ($manifest)." >&2
        echo "        Restaurer d'abord : . ./deploy_volume_carry.sh && restore_unmounted_data" >&2
        return 1
    fi
    if ! roots="$(_carry_declared_roots)"; then
        echo "ERREUR: la nouvelle image n'a pas declare ses repertoires durables." >&2
        return 1
    fi
    if [ -z "$roots" ]; then
        echo "ERREUR: la nouvelle image ne declare aucun repertoire durable." >&2
        return 1
    fi
    if ! container="$(_carry_container)"; then
        echo "ERREUR: inventaire des conteneurs API illisible -- transfert refuse." >&2
        return 1
    fi
    if [ -z "$container" ]; then
        echo "  -> aucun conteneur API en place: rien a transferer"
        return 0
    fi
    if ! _carry_dc stop "$CARRY_SERVICE" || ! _carry_stopped "$container"; then
        echo "ERREUR: l'ancienne API n'est pas arretee -- aucune capture fiable possible." >&2
        return 1
    fi
    if ! changes="$(_carry_layer_changes "$container")"; then
        echo "ERREUR: le contenu propre du conteneur API est illisible (docker diff)." >&2
        return 1
    fi
    while IFS= read -r path; do
        [ -n "$path" ] || continue
        if ! _carry_layer_holds "$path" "$changes"; then
            continue
        fi
        if [ "$carried" -eq 0 ] && ! { mkdir -p "$CARRY_DIR" && chmod 700 "$CARRY_DIR"; }; then
            echo "ERREUR: $CARRY_DIR ne peut pas recevoir les archives." >&2
            return 1
        fi
        name="root-$((carried + 1))"
        if ! _carry_export "$container" "$path" >"$CARRY_DIR/$name.tar"; then
            rm -f "$CARRY_DIR/$name.tar"
            echo "ERREUR: $path n'a pas pu etre copie hors du conteneur." >&2
            _carry_abort || true
            return 1
        fi
        if ! printf '%s\t%s\n' "$name" "$path" >>"$manifest"; then
            rm -f -- "$CARRY_DIR/$name.tar"
            echo "ERREUR: le manifeste du transfert ne peut pas etre ecrit." >&2
            _carry_abort || true
            return 1
        fi
        carried=$((carried + 1))
        echo "  -> $path: sorti du conteneur (aucun volume ne le portait)"
    done <<<"$roots"
    if [ "$carried" -eq 0 ]; then
        echo "  -> repertoires durables deja montes: rien a transferer"
    fi
}

restore_unmounted_data() {
    local manifest container name path failed=0
    _carry_cleanup_completed || return 1
    manifest="$(_carry_manifest)"
    [ -f "$manifest" ] || return 0
    if ! container="$(_carry_container)"; then
        echo "ERREUR: inventaire des conteneurs API illisible -- archives conservees." >&2
        return 1
    fi
    if [ -n "$container" ] && ! _carry_stopped "$container"; then
        echo "ERREUR: l'API doit rester arretee pendant la restauration -- archives conservees." >&2
        return 1
    fi
    while IFS=$'\t' read -r name path; do
        [ -n "$name" ] || continue
        if _carry_import "$(dirname "$path")" <"$CARRY_DIR/$name.tar"; then
            echo "  -> $path: restaure dans son volume"
        else
            failed=1
            echo "ERREUR: $path non restaure -- archive conservee: $CARRY_DIR/$name.tar" >&2
        fi
    done <"$manifest"
    if [ "$failed" -eq 0 ]; then
        mv -- "$manifest" "$CARRY_DIR/restored.tsv" || return 1
        _carry_cleanup_completed
        return $?
    fi
    return 1
}
