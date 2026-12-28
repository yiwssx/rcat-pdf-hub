#!/usr/bin/env bash
# Exact owner-approved private Web repair/update only. No deployment or key creation.
set -Eeuo pipefail
umask 077
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
REPO=yiwssx/rcat-pdf-hub
SOURCE=92fc7f968cad14b7a664caa3c53e698c34114269
ARTIFACT=15935593432
WRAPPER=bfa069e86cc8ca13bf1eb571985c8ef6e641f8d674abcc29b8d0e9a3f9df6983
KEY_SHA=8e8ec5bcd4158413f33df62051ffc368cc509235986faaa1ef1def299a1d7cb5
phase=entry
diagnostic_open=0
stage_phase() {
    phase="$1"
    if [[ "$diagnostic_open" == 1 ]]; then printf 'PHASE=%s\n' "$phase" >&8; fi
}
die() { if [[ "$diagnostic_open" == 1 ]]; then printf 'REFUSED=%s\n' "$*" >&8; fi; printf 'PDFHUB_WEB_BUILD_BLOCKED=%s\n' "$*" >&2; exit 1; }
[[ "${PDFHUB_STAGE_APPROVAL:-}" == APPROVED_PRIVATE_STAGE_BUILD_ONLY ]] || die "Explicit Web-only build acknowledgement required"
mode=repair
api_mode=0
api_recurring=0
component=web
API_BASE=30977cd42df1b235896fe23f644e2fbb59553ea5
API_TREE=3bf09bf79e7ff306c676b7ab02ff63e61faa0cc7
API_IMAGE=sha256:8d6a94d0f0572588dc47439647e284bd061172503b455b7b1629c2705630c77f
API_WEB_RECEIPT=32f8973d86e43ecf29743d6eb912faa35a8e4809702e7df0f87d88bc82bcfba1
if [[ "${1:-}" == --api-private-engine ]]; then
    [[ $# == 5 && ! -v PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE ]] || die "Scoped API private build only"
    case "${PDFHUB_STAGE_API_APPROVAL:-}" in
        APPROVED_EXACT_API_STAGE_BUILD_ONLY)
            [[ ! -v PDFHUB_STAGE_STANDING_DIGEST ]] || die "Exact API private build only" ;;
        APPROVED_RECURRING_API_STAGE_BUILD_ONLY)
            [[ -v PDFHUB_STAGE_STANDING_DIGEST && ! -v PDFHUB_STAGE_EXACT_SOURCE ]] || die "Recurring API standing projection required"
            api_recurring=1 ;;
        *) die "Scoped API private build approval required" ;;
    esac
    api_mode=1
    component=api
fi
exact448_recovery=0
exact448_window=/etc/cron.d/.rcat-pdfhub-web-exact448-recovery.json
if [[ "$api_mode" == 0 && "${PDFHUB_STAGE_RELEASE_SCOPE:-}" == reviewed-component-v2 &&
      "${PDFHUB_STAGE_PRODUCT_BRIDGE:-}" == 0d74d672248087e1d5a83e15348d98f0877a967c &&
      ( -e "$exact448_window" || -L "$exact448_window" ) ]]; then
    [[ $# == 1 && "$1" == --discover-next-private-engine ]] || die "Exact recovery dispatch only"
    exact448_recovery=1
fi
private_engine=0
publication_event=workflow_dispatch
baseline_source=92fc7f968cad14b7a664caa3c53e698c34114269
[[ "$(id -u)" != 0 && -z "${DOCKER_HOST:-}" && -z "${BUILDX_BUILDER:-}" && -z "${DOCKER_CONTEXT:-}" ]] || die "Existing non-root isolated context only"
deadline_check() {
    local info
    if [[ "$api_mode" == 1 ]]; then
        info="$(python3 -I -B scripts/pdfhub-web-build-deadline.py --api-window "$@")"
    elif [[ "$exact448_recovery" == 1 ]]; then
        info="$(python3 -I -B scripts/pdfhub-web-build-deadline.py --exact448-window "$@")"
    else
        info="$(python3 -I -B scripts/pdfhub-web-build-deadline.py "$@")"
    fi
    read -r deadline_seconds deadline_seal <<<"$info"
    [[ "$deadline_seconds" =~ ^[1-9][0-9]{0,3}$ && "$deadline_seal" =~ ^[a-f0-9]{64}$ ]] || die "Invalid deadline proof"
    [[ -z "${PDFHUB_BUILD_WINDOW_SEAL:-}" || "$deadline_seal" == "$PDFHUB_BUILD_WINDOW_SEAL" ]] || die "Private deadline enrollment changed"
}
deadline_recheck() {
    if [[ "$api_mode" == 1 || "$exact448_recovery" == 1 || -v PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE ]]; then
        deadline_check "$SOURCE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER" "$PDFHUB_BUILD_WINDOW_SEAL"
    fi
}
if [[ "$api_mode" == 1 ]]; then
    [[ "$2" =~ ^[a-f0-9]{40}$ && "$3" =~ ^[1-9][0-9]*$ && "$4" =~ ^[1-9][0-9]*$ && "$5" =~ ^[a-f0-9]{64}$ ]] || die "Exact API publication pins required"
    if [[ ! -v PDFHUB_BUILD_WINDOW_SEAL ]]; then
        deadline_check "$2" "$3" "$4" "sha256:$5"
        export PDFHUB_BUILD_WINDOW_SEAL="$deadline_seal"
        exec /usr/bin/timeout --signal=TERM --kill-after=10s "$((deadline_seconds - 15))s" /bin/bash "$ROOT/scripts/pdfhub-stage-web-candidate.sh" "$@"
    fi
    deadline_check "$2" "$3" "$4" "sha256:$5" "$PDFHUB_BUILD_WINDOW_SEAL"
    python3 -I -B scripts/pdfhub-web-build-deadline.py --verify-timeout-parent "$PPID" "$ROOT/scripts/pdfhub-stage-web-candidate.sh"
elif [[ "$exact448_recovery" == 1 || -v PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE ]]; then
    [[ -v PDFHUB_STAGE_STANDING_DIGEST && $# == 1 && "$1" == --discover-next-private-engine && ! -v PDFHUB_STAGE_EXACT_SOURCE ]] || die "Bounded private deadline mode only"
    deadline_check
    if [[ ! -v PDFHUB_BUILD_WINDOW_SEAL ]]; then
        # Leave time for the TERM/EXIT cleanup path; the sibling engine also
        # has an independently enforced service runtime limit.
        export PDFHUB_BUILD_WINDOW_SEAL="$deadline_seal"
        exec /usr/bin/timeout --signal=TERM --kill-after=10s "$((deadline_seconds - 15))s" /bin/bash "$ROOT/scripts/pdfhub-stage-web-candidate.sh" "$@"
    fi
    python3 -I -B scripts/pdfhub-web-build-deadline.py --verify-timeout-parent "$PPID" "$ROOT/scripts/pdfhub-stage-web-candidate.sh"
fi
[[ "$(gh api user --jq .id)" == 48784420 ]] || die "Existing owner identity required"
bridge="${PDFHUB_STAGE_PILOT_BRIDGE:-}"
standing=0
recovery_mode=ORDINARY
if [[ -v PDFHUB_STAGE_STANDING_DIGEST && "$api_recurring" == 0 ]]; then
    [[ $# == 1 && ( "$1" == --discover-next || "$1" == --discover-next-private-engine ) && ! -v PDFHUB_STAGE_EXACT_SOURCE ]] || die "Standing discovery only"
    python3 -I -B scripts/pdfhub-web-discover.py --check-standing
    standing=1
fi
discover_next() {
    python3 -B scripts/pdfhub-web-discover.py "${bridge:?approved bridge required}" "${PDFHUB_STAGE_PILOT_ISSUED_AT:?approved issue time required}" "${PDFHUB_STAGE_PILOT_EXPIRES_AT:?approved expiry required}"
}
if [[ "$api_mode" == 1 ]]; then
    mode=api
    private_engine=1
    baseline_source="$API_BASE"
    SOURCE="$2"; RUN="$3"; ARTIFACT="$4"; WRAPPER="$5"
    api_parent="$API_BASE"
    if [[ "$api_recurring" == 1 ]]; then
        publication_event=push
        metadata="$(python3 -I -B scripts/pdfhub-web-build-deadline.py --api-window-metadata \
            "$SOURCE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER" "$PDFHUB_BUILD_WINDOW_SEAL")"
        read -r API_TREE api_parent api_prior_source api_prior_receipt API_IMAGE API_WEB_RECEIPT api_start api_end <<<"$metadata"
        baseline_source="$api_parent"
    fi
elif [[ $# != 0 ]]; then
    mode=update
    if [[ "$1" == --next-update || "$1" == --discover-next || "$1" == --discover-next-private-engine ]]; then
        [[ "${PDFHUB_STAGE_NEXT_APPROVAL:-}" == APPROVED_NEXT_PRIVATE_STAGE_BUILD_ONLY ]] || die "Separate next pilot build acknowledgement required"
        mode=next
        publication_event=push
        baseline_source=62cd0c424d3448e8d448e3c4a3a0a6ba0bf54c56
        if [[ "$standing" == 1 ]]; then
            if [[ -v PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE ]]; then
                recovery_mode="$(python3 -I -B scripts/pdfhub-web-build-deadline.py --recovery-check "$baseline_source")"
            fi
            if [[ "$recovery_mode" == RECOVERY ]]; then
                # The exact terminal attempt is not a signed publication.
                # Verify the fixed pre-attempt anchor, never a partial tip.
                [[ "$(python3 -I -B scripts/pdfhub-stage-oci.py web-published-predecessor \
                    "${PDFHUB_STAGE_OUTPUT_ROOT:?}" "${PDFHUB_STAGE_VERIFY_KEY:?}" "$baseline_source")" == "$baseline_source" ]] || die "Recovery predecessor differs"
            elif [[ "$exact448_recovery" == 1 ]]; then
                # An unsettled successor is not a signed tip. The verifier
                # independently validates the exact root-enrolled predecessor.
                baseline_source="$(python3 -I -B scripts/pdfhub-stage-oci.py web-published-predecessor \
                    "${PDFHUB_STAGE_OUTPUT_ROOT:?}" "${PDFHUB_STAGE_VERIFY_KEY:?}" "${PDFHUB_STAGE_PRODUCT_BRIDGE:?}")"
            else
                [[ "$recovery_mode" == ORDINARY ]] || die "Unknown build recovery mode"
                baseline_source="$(python3 -I -B scripts/pdfhub-stage-oci.py web-published-tip \
                    "${PDFHUB_STAGE_OUTPUT_ROOT:?}" "${PDFHUB_STAGE_VERIFY_KEY:?}" "${bridge:?}")"
            fi
            if [[ "${PDFHUB_STAGE_RELEASE_SCOPE:-}" == reviewed-component-v2 ]] &&
                git merge-base --is-ancestor "$baseline_source" "${PDFHUB_STAGE_PRODUCT_BRIDGE:?reviewed component bridge required}"; then
                bridge="$PDFHUB_STAGE_PRODUCT_BRIDGE"
                [[ "$(python3 -I -B scripts/pdfhub-stage-oci.py web-published-predecessor \
                    "${PDFHUB_STAGE_OUTPUT_ROOT:?}" "${PDFHUB_STAGE_VERIFY_KEY:?}" "$bridge")" == "$baseline_source" ]] || die "Component bridge runtime predecessor differs"
            elif [[ -v PDFHUB_STAGE_RELEASE_SCOPE && "$baseline_source" == "$API_BASE" ]]; then
                bridge="${PDFHUB_STAGE_PRODUCT_BRIDGE:?reviewed Web tooling bridge required}"
            elif [[ -v PDFHUB_STAGE_API_BRIDGE && "$baseline_source" == "$API_BASE" ]]; then
                bridge="$PDFHUB_STAGE_API_BRIDGE"
            elif [[ "$baseline_source" != 62cd0c424d3448e8d448e3c4a3a0a6ba0bf54c56 ]]; then
                bridge="$baseline_source"
            fi
            if [[ "$exact448_recovery" == 1 ]]; then
                recovery_mode="$(python3 -I -B scripts/pdfhub-web-build-deadline.py --exact448-check "$baseline_source")"
                [[ "$recovery_mode" == EXACT448_RECOVERY ]] || die "Exact recovery enrollment refused"
            fi
        elif [[ -z "${PDFHUB_STAGE_EXACT_SOURCE:-}" ]]; then
            baseline_source="$(python3 -I -B scripts/pdfhub-stage-oci.py web-published-predecessor \
                "${PDFHUB_STAGE_OUTPUT_ROOT:?}" "${PDFHUB_STAGE_VERIFY_KEY:?}" "${PDFHUB_STAGE_PILOT_BRIDGE:?}")"
            [[ "$baseline_source" == "$PDFHUB_STAGE_PILOT_BRIDGE" ]] || die "Missing signed predecessor"
        fi
    fi
    if [[ ( "$1" == --discover-next || "$1" == --discover-next-private-engine ) && $# == 1 ]]; then
        [[ "$1" != --discover-next-private-engine ]] || private_engine=1
        # Reuse the existing baseline-fixed reservation as the scheduled
        # poll stop condition. No retry, candidate download or engine start
        # after a completed OR partial one-use attempt. Atomic reservation
        # below still arbitrates simultaneous first polls.
        existing_attempt="${PDFHUB_STAGE_OUTPUT_ROOT:?existing private output root required}/web-next-build-${baseline_source}.attempt.json"
        if [[ "$recovery_mode" != RECOVERY && "$recovery_mode" != EXACT448_RECOVERY ]]; then
            [[ "$recovery_mode" == ORDINARY ]] || die "Unknown build recovery mode"
            [[ ! -e "$existing_attempt" && ! -L "$existing_attempt" ]] || die "Existing next-build attempt; no replay"
        fi
        metadata="$(discover_next)"
        if [[ "$metadata" == null ]]; then
            echo "PDFHUB_WEB_BUILD=WAITING_ELIGIBLE_PUBLICATION"
            exit 0
        fi
        pins="$(python3 - "$metadata" <<'DISCOVERY_PINS'
import json,re,sys
v=json.loads(sys.argv[1])
if not (type(v) is dict and v.get("execution_authorized") is False
        and type(v.get("source")) is str and re.fullmatch("[0-9a-f]{40}",v["source"])
        and type(v.get("run_id")) is int and v["run_id"]>0
        and type(v.get("artifact_id")) is int and v["artifact_id"]>0
        and type(v.get("wrapper_digest")) is str and re.fullmatch("sha256:[0-9a-f]{64}",v["wrapper_digest"])):
    raise SystemExit("PDFHUB_WEB_DISCOVERY_PINS=REFUSED")
print(v["source"],v["run_id"],v["artifact_id"],v["wrapper_digest"][7:])
DISCOVERY_PINS
)"
        read -r SOURCE RUN ARTIFACT WRAPPER <<< "$pins"
        if [[ "$standing" == 1 && "$bridge" == "$PDFHUB_STAGE_PILOT_BRIDGE" ]]; then
            export PDFHUB_STAGE_EXACT_SOURCE="$SOURCE"
        fi
    else
        [[ $# == 5 && ( "$1" == --update || "$1" == --next-update ) ]] || die "Use --update or --next-update SOURCE RUN ARTIFACT WRAPPER_SHA256, or --discover-next[-private-engine]"
        SOURCE="$2"; RUN="$3"; ARTIFACT="$4"; WRAPPER="$5"
    fi
    [[ "$SOURCE" =~ ^[a-f0-9]{40}$ && "$RUN" =~ ^[1-9][0-9]*$ && "$ARTIFACT" =~ ^[1-9][0-9]*$ && "$WRAPPER" =~ ^[a-f0-9]{64}$ ]] || die "Exact approved source/run/artifact required"
    [[ "$SOURCE" != "$baseline_source" && "$SOURCE" != 92fc7f968cad14b7a664caa3c53e698c34114269 && "$SOURCE" != 645de50a9205f5b54455ea78d8fef26e97640e9c ]] || die "Do not replay accepted source"
fi
check_api_publication() {
    [[ "$(git --no-replace-objects rev-parse "$SOURCE^{tree}")" == "$API_TREE"
       && "$(git --no-replace-objects rev-list --parents -n1 "$SOURCE")" == "$SOURCE $api_parent"
       && "$(gh api "repos/$REPO/git/ref/heads/main" --jq .object.sha)" == "$SOURCE" ]] || die "Exact approved API main/tree/parent changed"
}
check_next_publication() {
    if [[ "$mode" == api ]]; then
        check_api_publication
        return 0
    fi
    [[ "$mode" == next ]] || return 0
    local metadata
    metadata="$(discover_next)"
    python3 - "$metadata" "$SOURCE" "$RUN" "$ARTIFACT" "$WRAPPER" <<'DISCOVERY_CHECK'
import json,sys
v=json.loads(sys.argv[1])
if not (type(v) is dict and v.get("source")==sys.argv[2]
        and v.get("run_id")==int(sys.argv[3]) and v.get("artifact_id")==int(sys.argv[4])
        and v.get("wrapper_digest")=="sha256:"+sys.argv[5]
        and v.get("execution_authorized") is False):
    raise SystemExit("PDFHUB_WEB_DISCOVERY_BINDING=REFUSED")
DISCOVERY_CHECK
}
check_next_publication
deadline_recheck
context=pdfhub-stage
builder=pdfhub-stage-builder
out="${PDFHUB_STAGE_OUTPUT_ROOT:?existing private output root required}"
pub="${PDFHUB_STAGE_VERIFY_KEY:?existing trusted public key required}"
priv="${PDFHUB_STAGE_SIGN_KEY:?existing signing key required}"
[[ -d "$out" && ! -L "$out" && "$(stat -c '%u:%a' "$out")" == "$(id -u):700" ]] || die "Private output root required"
[[ -f "$pub" && ! -L "$pub" && "$(sha256sum "$pub" | cut -d' ' -f1)" == "$KEY_SHA" ]] || die "Existing signer differs"
[[ -f "$priv" && ! -L "$priv" && "$(stat -c %u "$priv")" == "$(id -u)" ]] || die "Protected existing private key required"
[[ "$(stat -c %a "$priv")" == 600 || "$(stat -c %a "$priv")" == 400 ]] || die "Private key mode"
[[ "$(openssl pkey -in "$priv" -pubout | sha256sum | cut -d' ' -f1)" == "$KEY_SHA" ]] || die "Signing key does not match enrolled public key"
verify_builder() {
    default="$(docker context inspect default --format '{{.Endpoints.docker.Host}}')"
    endpoint="$(docker context inspect "$context" --format '{{.Endpoints.docker.Host}}')"
    [[ "$endpoint" == unix://* && "$endpoint" != "$default" ]] || die "Stage endpoint is not distinct local Unix socket"
    [[ "$(docker --context "$context" info --format '{{json .SecurityOptions}}')" == *rootless* ]] || die "Require existing running rootless Stage Engine"
    info="$(docker --context "$context" buildx inspect "$builder")"
    grep -Eq '^[[:space:]]*Driver:[[:space:]]+docker-container([[:space:]]|$)' <<< "$info" || die "Existing isolated builder required"
    grep -Eq "^[[:space:]]*Endpoint:[[:space:]]+${context}([[:space:]]|$)" <<< "$info" || die "Builder endpoint differs"
    # Reuse existing limits; never start an unbounded/default builder.
    limits="$(docker --context "$context" container inspect "buildx_buildkit_${builder}0" --format '{{.HostConfig.Memory}} {{.HostConfig.MemorySwap}} {{.HostConfig.CpuPeriod}} {{.HostConfig.CpuQuota}}')"
    [[ "$limits" == '5368709120 5368709120 100000 300000' ]] || die "Existing 5 GiB/3 CPU builder limits not verified"
}
# Explicit opt-in lifecycle derived from the verified original L2 launcher.
# Keep the existing manual/existing-engine modes. No production connection,
# shared Docker config, historical workspace reuse or persistent service.
engine_attempted=0
engine_stop_attempted=0
engine_unit=""
engine_path="$PATH"
private_engine_preflight() {
    base="$HOME/rcat-pdfhub-stage"
    [[ "$out" == "$base/output" && "$base" == "$(realpath -e "$base")" ]] || die "Existing canonical private builder workspace required"
    [[ -d "$base" && ! -L "$base" && "$(stat -c '%u:%a' "$base")" == "$(id -u):700" ]] || die "Unsafe private builder workspace"
    lock="$base/resume-l2.lock"
    [[ -f "$lock" && ! -L "$lock" && "$(stat -c '%u:%a:%h' "$lock")" == "$(id -u):600:1" ]] || die "Existing protected builder lock required"
    exec 9<"$lock"
    flock -n 9 || die "Another private build is active"
    [[ -n ${XDG_RUNTIME_DIR:-} && -d "$XDG_RUNTIME_DIR" && ! -L "$XDG_RUNTIME_DIR" && "$(stat -c '%u' "$XDG_RUNTIME_DIR")" == "$(id -u)" ]] || die "Existing user runtime required"
    systemctl --user show-environment >/dev/null
    cg="$(systemctl show "user@$(id -u).service" -p ControlGroup --value)"
    [[ "$cg" == /* && "$cg" != / && "$cg" != *..* ]] || die "Existing user control group missing"
    for ctl in cpu memory; do grep -qw "$ctl" "/sys/fs/cgroup${cg}/cgroup.controllers" || die "Missing user resource controller"; done
    rootless="$(command -v dockerd-rootless.sh)" || die "Existing rootless Docker launcher required"
    [[ "$rootless" == /* && -x "$rootless" ]] || die "Invalid rootless Docker launcher"
    # RootlessKit needs trusted sysctl in both recurring and recovery modes.
    engine_path="$(python3 -I -B scripts/pdfhub-web-build-deadline.py --engine-path)"
    [[ -n "$engine_path" ]] || die "Private engine PATH refused"
}
stop_private_buildkit() {
    local id root security state name="buildx_buildkit_${builder}0"
    local -a cli=(/usr/bin/timeout --signal=TERM --kill-after=1s 8s docker -H "unix://$sock")
    [[ -S "$sock" && ! -L "$sock" && "$(stat -c '%u' "$sock")" == "$(id -u)" ]] || return 1
    root="$("${cli[@]}" info --format '{{.DockerRootDir}}')" || return 1
    security="$("${cli[@]}" info --format '{{json .SecurityOptions}}')" || return 1
    [[ "$root" == "$engine_work/data" && "$security" == *'name=rootless'* ]] || return 1
    id="$("${cli[@]}" container ls -a --no-trunc --filter "name=^/${name}$" --format '{{.ID}}')" || return 1
    [[ -n "$id" ]] || return 0
    [[ "$id" =~ ^[a-f0-9]{64}$ ]] || return 1
    "${cli[@]}" container stop --time 5 "$id" >/dev/null || return 1
    state="$("${cli[@]}" container inspect --format '{{.Name}} {{.State.Running}} {{.State.Pid}}' "$id")" || return 1
    [[ "$state" == "/$name false 0" ]]
}
stop_private_engine() {
    engine_stop_attempted=1
    local load active pid child_ok=1
    # Stop the exact BuildKit child while its private daemon is still reachable.
    # A failed child shutdown never permits admission, even if the unit stops.
    if [[ -S "$sock" || -L "$sock" ]]; then
        stop_private_buildkit || child_ok=0
    elif [[ ${engine_socket_ready:-0} == 1 ]]; then
        child_ok=0
    fi
    # Only the unique transient unit created for this candidate.
    load="$(systemctl --user show "$engine_unit.service" -p LoadState --value)" || return 1
    if [[ "$load" != not-found ]]; then
        systemctl --user stop "$engine_unit.service" || return 1
    fi
    load="$(systemctl --user show "$engine_unit.service" -p LoadState --value)" || return 1
    if [[ "$load" != not-found ]]; then
        active="$(systemctl --user show "$engine_unit.service" -p ActiveState --value)" || return 1
        pid="$(systemctl --user show "$engine_unit.service" -p MainPID --value)" || return 1
        [[ "$active" == inactive && "$pid" == 0 ]] || return 1
    fi
    [[ ! -S "$sock" && ! -L "$sock" && "$child_ok" == 1 ]] || return 1
    echo "PDFHUB_PRIVATE_ENGINE_STOP=PASS"
}
start_private_engine() {
    engine_work="$(mktemp -d "$base/web-next-engine.XXXXXX")"
    [[ -d "$engine_work" && ! -L "$engine_work" && "$(stat -c '%u:%a' "$engine_work")" == "$(id -u):700" ]] || die "Fresh private engine workspace required"
    mkdir -m 700 "$engine_work/docker-cli" "$engine_work/data" "$engine_work/exec"
    printf '{}\n' > "$engine_work/daemon.json"
    unset DOCKER_HOST DOCKER_CONTEXT DOCKER_CONFIG BUILDX_BUILDER DOCKER_TLS_VERIFY DOCKER_CERT_PATH
    export DOCKER_CONFIG="$engine_work/docker-cli"
    engine_unit="rcat-pdfhub-${engine_work##*/}"
    sock="$engine_work/docker.sock"
    [[ "$(systemctl --user show "$engine_unit.service" -p LoadState --value)" == not-found ]] || die "Fresh engine unit required"
    local -a deadline_unit=() engine_launch=(systemd-run)
    local engine_seconds=0 unit_object
    if [[ "$api_mode" == 1 || "$exact448_recovery" == 1 || -v PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE ]]; then
        deadline_recheck
        engine_seconds=$((deadline_seconds - 25))
        deadline_unit=(--property="RuntimeMaxSec=${engine_seconds}s" --property=TimeoutStartSec=12s --property=TimeoutStopSec=10s --property=Type=simple --property=NotifyAccess=none --property=Restart=no)
        engine_launch=(/usr/bin/timeout --signal=TERM --kill-after=1s 12s systemd-run)
    fi
    stage_phase engine_start
    engine_attempted=1
    "${engine_launch[@]}" --user --unit="$engine_unit" --property=Delegate=yes --property=MemoryMax=5G --property=CPUQuota=300% --property=KillMode=control-group "${deadline_unit[@]}" \
        --setenv="PATH=$engine_path" --setenv="XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR" \
        --setenv="DOCKERD_ROOTLESS_ROOTLESSKIT_STATE_DIR=$engine_work/rootlesskit" \
        --setenv=DOCKERD_ROOTLESS_ROOTLESSKIT_FLAGS= --setenv=DOCKERD_ROOTLESS_ROOTLESSKIT_DISABLE_HOST_LOOPBACK=true \
        "$rootless" --host="unix://$sock" --data-root="$engine_work/data" --exec-root="$engine_work/exec" --pidfile="$engine_work/docker.pid" --config-file="$engine_work/daemon.json"
    for ((i=0;i<60;i++)); do
        if [[ -S "$sock" && ! -L "$sock" ]] && docker -H "unix://$sock" info >/dev/null 2>&1; then break; fi
        sleep 2
    done
    [[ -S "$sock" && ! -L "$sock" && "$(stat -c '%u' "$sock")" == "$(id -u)" ]] || die "Private socket not ready"
    engine_socket_ready=1
    stage_phase engine_verify
    [[ "$(docker -H "unix://$sock" info --format '{{.DockerRootDir}}')" == "$engine_work/data" ]] || die "Private data root mismatch"
    docker -H "unix://$sock" info --format '{{json .SecurityOptions}}' | grep -q 'name=rootless' || die "Private engine not rootless"
    [[ "$(systemctl --user show "$engine_unit.service" -p MemoryMax --value)" == 5368709120 ]] || die "Engine memory limit missing"
    [[ "$(systemctl --user show "$engine_unit.service" -p CPUQuotaPerSecUSec --value)" == 3s ]] || die "Engine CPU limit missing"
    [[ "$(systemctl --user show "$engine_unit.service" -p KillMode --value)" == control-group ]] || die "Engine cleanup boundary missing"
    if (( engine_seconds > 0 )); then
        unit_object="$(busctl --user call org.freedesktop.systemd1 /org/freedesktop/systemd1 org.freedesktop.systemd1.Manager GetUnit s "$engine_unit.service")"
        [[ "$unit_object" =~ ^o\ \"(/org/freedesktop/systemd1/unit/[a-zA-Z0-9_]+)\"$ ]] || die "Private engine unit identity missing"
        unit_object="${BASH_REMATCH[1]}"
        [[ "$(busctl --user get-property org.freedesktop.systemd1 "$unit_object" org.freedesktop.systemd1.Service RuntimeMaxUSec)" == "t $((engine_seconds * 1000000))" ]] || die "Engine runtime limit missing"
        [[ "$(busctl --user get-property org.freedesktop.systemd1 "$unit_object" org.freedesktop.systemd1.Service TimeoutStartUSec)" == "t 12000000" ]] || die "Engine start limit missing"
        [[ "$(busctl --user get-property org.freedesktop.systemd1 "$unit_object" org.freedesktop.systemd1.Service TimeoutStopUSec)" == "t 10000000" ]] || die "Engine stop limit missing"
        deadline_recheck
    fi
    stage_phase buildkit_create
    docker context create "$context" --docker "host=unix://$sock"
    docker --context "$context" buildx create --name "$builder" --driver docker-container --driver-opt memory=5g,memory-swap=5g,cpu-period=100000,cpu-quota=300000,restart-policy=no "$context"
    stage_phase buildkit_bootstrap
    docker --context "$context" buildx inspect "$builder" --bootstrap
    stage_phase buildkit_verify
    verify_builder
    stage_phase post_engine_publication
}
cleanup() {
    local rc=$?
    trap - EXIT
    trap - ERR
    if [[ "$engine_attempted" == 1 && "$engine_stop_attempted" == 0 ]]; then
        if ! stop_private_engine; then
            echo "PDFHUB_PRIVATE_ENGINE_STOP=UNCONFIRMED" >&2
            rc=1
        fi
    fi
    rm -rf -- "$work" || rc=1
    if [[ "$diagnostic_open" == 1 ]]; then printf 'TERMINAL_PHASE=%s EXIT=%s\n' "$phase" "$rc" >&8; fi
    exit "$rc"
}
if [[ "$private_engine" == 1 ]]; then
    private_engine_preflight
else
    verify_builder
fi
work="$(mktemp -d "$out/.web-source-XXXXXX")"
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT
if [[ "$mode" != repair ]]; then
    gh api "repos/$REPO/actions/runs/$RUN" > "$work/run.json"
    gh api "repos/$REPO/actions/artifacts/$ARTIFACT" > "$work/artifact.json"
    python3 - "$work" "$SOURCE" "$RUN" "$ARTIFACT" "$WRAPPER" "$publication_event" <<'PIN_CHECK'
import json, sys
from pathlib import Path
root, source, run, artifact, wrapper = Path(sys.argv[1]), sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
event = sys.argv[6]
r = json.loads((root / "run.json").read_text())
a = json.loads((root / "artifact.json").read_text())
w = a.get("workflow_run") or {}
if not (r.get("id") == run and r.get("head_sha") == source and r.get("head_branch") == "main"
        and r.get("event") == event and (event != "push" or r.get("run_attempt") == 1) and r.get("status") == "completed" and r.get("conclusion") == "success"
        and r.get("path") == ".github/workflows/manual-signed-source-inputs.yml"
        and (r.get("actor") or {}).get("id") == 48784420
        and (r.get("triggering_actor") or {}).get("id") == 48784420
        and a.get("id") == artifact and a.get("expired") is False
        and a.get("name") == "pdfhub-source-inputs-" + source
        and a.get("digest") == "sha256:" + wrapper and 0 < a.get("size_in_bytes", 0) <= 64*1024*1024
        and w.get("id") == run and w.get("head_sha") == source and w.get("head_branch") == "main"):
    raise SystemExit("Exact authorized signed source run/artifact mismatch")
PIN_CHECK
    git merge-base --is-ancestor "$baseline_source" "$SOURCE" || die "Not a descendant of accepted Web source"
    if [[ "$api_mode" == 1 ]]; then
        if [[ "$api_recurring" == 1 ]]; then
            gh api "repos/$REPO/actions/runs/$RUN/jobs?filter=latest&per_page=30" > "$work/jobs.json"
            python3 -I -B scripts/pdfhub-stage-api-source.py recurring-publication \
                "$work/run.json" "$work/artifact.json" "$work/jobs.json" "$SOURCE" "$RUN" "$ARTIFACT" \
                "sha256:$WRAPPER" "$api_start" "$api_end"
        else
        python3 -I -B scripts/pdfhub-stage-api-source.py publication "$work/run.json" "$work/artifact.json" \
            "$SOURCE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER"
        fi
        check_api_publication
    else
    if [[ -v PDFHUB_STAGE_RELEASE_SCOPE || -v PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE ]]; then
        [[ "$mode" == next && "$standing" == 1 ]] || die "Protected Web publication only"
        if [[ -v PDFHUB_STAGE_RELEASE_SCOPE ]]; then
            [[ "$private_engine" == 1 ]] || die "Private engine required for Web product publication"
        fi
        # The exact projection is already part of discovery; re-run the same
        # trusted entrypoint at this verification boundary, before building.
        check_next_publication
    elif [[ "$mode" == next && -n "${PDFHUB_STAGE_EXACT_SOURCE:-}" ]]; then
        # Private approval is fixed by the existing operator environment, not
        # the source archive/build input. Re-check the exact Web projection
        # here before verifying/signing any image. Other modes stay unchanged.
        python3 -B scripts/pdfhub-web-exact-projection.py "$SOURCE" "$bridge" \
            --expected-source "$PDFHUB_STAGE_EXACT_SOURCE" --expected-bridge "$bridge" \
            --fetch-reviewed-history
    else
        delta_base="$baseline_source"
        if [[ -v PDFHUB_STAGE_API_BRIDGE && "$baseline_source" == "$API_BASE" && "$bridge" == "$PDFHUB_STAGE_API_BRIDGE" ]]; then
            check_next_publication || die "API bridge Web publication changed"
            delta_base="$bridge"
        fi
        git diff --no-renames --name-only -z "$delta_base" "$SOURCE" > "$work/delta"
        web_delta=0
        while IFS= read -r -d '' name; do
            case "$name" in
                apps/web/*) web_delta=1 ;;
                scripts/*) ;; # reviewed deployment/test tooling, not another runtime context
                .github/workflows/manual-signed-source-inputs.yml|.github/workflows/lean-ci.yml) [[ "$mode" == next ]] || die "Unsupported publisher delta" ;;
                *) die "Mixed or unsupported source delta" ;;
            esac
        done < "$work/delta"
        [[ "$web_delta" == 1 ]] || die "No genuine Web source delta"
    fi
    fi
fi
gh api "repos/$REPO/actions/artifacts/$ARTIFACT/zip" > "$work/source.zip"
printf '%s  %s\n' "$WRAPPER" "$work/source.zip" | sha256sum -c -
python3 - "$work" "$SOURCE" <<'PY'
from pathlib import Path
import stat
import sys
import zipfile
root, sha = Path(sys.argv[1]), sys.argv[2]
archive = f"rcat-pdfhub-source-{sha}.tar.gz"
receipt = f"pdfhub-source-inputs-{sha}.json"
expected = {archive, archive + ".sha256", receipt, receipt + ".sha256"}
with zipfile.ZipFile(root / "source.zip") as z:
    rows = z.infolist()
    if len(rows) != 4 or {x.filename for x in rows} != expected:
        raise SystemExit("Unexpected signed source artifact layout")
    if any(x.file_size > 32*1024*1024 or stat.S_ISLNK(x.external_attr >> 16) for x in rows):
        raise SystemExit("Unsafe source artifact")
    for row in rows:
        (root / row.filename).write_bytes(z.read(row))
PY
archive="$work/rcat-pdfhub-source-$SOURCE.tar.gz"
receipt="$work/pdfhub-source-inputs-$SOURCE.json"
for file in "$archive" "$receipt"; do
    gh attestation verify "$file" --repo "$REPO" \
      --signer-workflow "$REPO/.github/workflows/manual-signed-source-inputs.yml" \
      --source-digest "$SOURCE" --source-ref refs/heads/main --deny-self-hosted-runners
done
# Never unpack an untrusted archive into the builder context. Compare the
# attested source archive against the exact local Git tree byte-for-byte.
git cat-file -e "$SOURCE^{commit}" || die "Fetch approved source commit first"
git archive --format=tar --prefix="rcat-pdfhub-source-$SOURCE/" "$SOURCE" > "$work/local.tar"
gzip -dc "$archive" > "$work/signed.tar"
cmp "$work/signed.tar" "$work/local.tar" || die "Local source archive differs"
mkdir "$work/context"
git archive "$SOURCE" "apps/$component" | tar -xf - -C "$work/context"
if [[ "$api_mode" == 1 ]]; then
    python3 -I -B scripts/pdfhub-stage-api-source.py inputs "$receipt" "$work/context" "$SOURCE"
else
python3 - "$receipt" "$work/context" "$SOURCE" <<'PY'
import hashlib, json, sys
from pathlib import Path
receipt, root, source = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
value = json.loads(receipt.read_text())
if value.get("source_commit") != source or value.get("source_repository") != "yiwssx/rcat-pdf-hub":
    raise SystemExit("Source receipt differs")
web = [x for x in value["components"] if x["name"] == "web"]
if len(web) != 1:
    raise SystemExit("Missing Web build-input receipt")
row = web[0]
for filename, key in (("Dockerfile", "dockerfile_sha256"), ("package-lock.json", "dependency_or_font_manifest_sha256")):
    if hashlib.sha256((root / "apps/web" / filename).read_bytes()).hexdigest() != row[key]:
        raise SystemExit("Signed build input differs")
PY
fi
echo "PDFHUB_${component^^}_SOURCE_ATTESTATION=PASS"
# Fail closed if main, required CI, publication or approved window changed
# while the source archive was being retrieved/verified.
check_next_publication
if [[ "$api_mode" == 1 ]]; then
    deadline_recheck
    python3 -I -B - "$out" "$SOURCE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER" "$PDFHUB_BUILD_WINDOW_SEAL" <<'API_RESERVATION'
import json,os,sys
from pathlib import Path
out=Path(sys.argv[1])
source,run,artifact,wrapper,window=sys.argv[2:]
with (out/("api-build-"+source+".attempt.json")).open("x",encoding="ascii") as f:
    os.fchmod(f.fileno(),0o600)
    json.dump(dict(kind="rcat.pdfhub.api.build-attempt.v1",source=source,run_id=int(run),
                   artifact_id=int(artifact),wrapper_digest=wrapper,window_sha256=window,
                   deployment_authorized=False),f,sort_keys=True)
    f.flush()
    os.fsync(f.fileno())
fd=os.open(out,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
try:
    os.fsync(fd)
finally:
    os.close(fd)
API_RESERVATION
elif [[ "$mode" == next ]]; then
    if [[ "$recovery_mode" == RECOVERY ]]; then
        [[ "$(python3 -I -B scripts/pdfhub-web-build-deadline.py --recovery-reserve "$baseline_source" "$SOURCE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER")" == RECOVERY ]] || die "Exact recovery reservation refused"
        echo "PDFHUB_WEB_BUILD_RECOVERY=RESERVED"
    elif [[ "$recovery_mode" == EXACT448_RECOVERY ]]; then
        [[ "$(python3 -I -B scripts/pdfhub-web-build-deadline.py --exact448-reserve "$baseline_source" "$SOURCE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER")" == EXACT448_RECOVERY ]] || die "Exact448 recovery reservation refused"
        # Fixed, private, exclusive diagnostic file. No command arguments or secrets.
        set -C
        exec 8>"$out/web-next-build-$baseline_source.exact448-recovery.log"
        set +C
        diagnostic_open=1
        trap 'printf "ERROR_PHASE=%s LINE=%s RC=%s\n" "$phase" "$LINENO" "$?" >&8' ERR
        stage_phase reserved
    else
        python3 -B scripts/pdfhub-web-discover.py --reserve-next-build "$out" "$bridge" "$SOURCE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER"
    fi
fi
if [[ "$private_engine" == 1 ]]; then
    # No engine startup until exact source verification and durable one-use reservation.
    start_private_engine
    check_next_publication
fi
stage_phase candidate_create
candidate="$(mktemp -d "$out/pdfhub-stage-$component-${SOURCE:0:12}-XXXXXX")"
archive="$candidate/$component.oci.tar"
: > "$archive"
stage_phase oci_build
docker --context "$context" buildx build --builder "$builder" --platform linux/amd64 \
    --provenance=mode=max,version=v1 \
    --label "org.opencontainers.image.revision=$SOURCE" \
    --label 'org.opencontainers.image.source=https://github.com/yiwssx/rcat-pdf-hub' \
    --output "type=oci,dest=$archive,name=rcat-pdf-hub/$component:stage-$SOURCE" "$work/context/apps/$component"
chmod 600 "$archive"
stage_phase post_build_publication
# A drifted or expired next-pilot publication must not be signed after build.
# The attempt and any partial output remain for explicit reconciliation.
check_next_publication
if [[ "$api_mode" == 1 ]]; then
    stop_private_engine || die "Private API engine cleanup unconfirmed; preserve attempt"
    check_api_publication
    deadline_recheck
    api_pins=("$SOURCE" "$API_TREE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER" "$API_IMAGE" "$API_WEB_RECEIPT")
    receipt_mode=api-update
    if [[ "$api_recurring" == 1 ]]; then
        api_pins+=("$api_parent" "$api_prior_source" "$api_prior_receipt")
        receipt_mode=api-recurring
    fi
    python3 -I -B scripts/pdfhub-stage-oci.py "$receipt_mode-receipt" "$candidate" "$pub" "${api_pins[@]}" >/dev/null
    deadline_recheck
    openssl dgst -sha256 -sign "$priv" -out "$candidate/api-replacement.sig" "$candidate/api-replacement.json"
    chmod 600 "$candidate/api-replacement.sig"
    python3 -I -B scripts/pdfhub-stage-oci.py "$receipt_mode-verify" "$candidate" "$pub" "${api_pins[@]}"
    check_api_publication
    deadline_recheck
    echo "PDFHUB_API_PRIVATE_CANDIDATE=$candidate"
    echo "PDFHUB_API_SIGNED_CANDIDATE=PASS"
    echo "PDFHUB_OTHER_COMPONENTS_REBUILT=NONE"
    echo "PDFHUB_PRODUCTION_MUTATION=NONE"
    exit 0
elif [[ "$mode" == next ]]; then
    stage_phase web_receipt
    python3 scripts/pdfhub-stage-oci.py web-next-receipt "$candidate" "$pub" "$SOURCE" "$RUN" "$baseline_source" >/dev/null
elif [[ "$mode" == update ]]; then
    python3 scripts/pdfhub-stage-oci.py web-update-receipt "$candidate" "$pub" "$SOURCE" "$RUN" >/dev/null
else
    python3 scripts/pdfhub-stage-oci.py web-receipt "$candidate" "$pub" >/dev/null
fi
if [[ "$standing" == 1 ]]; then check_next_publication; fi
deadline_recheck
openssl dgst -sha256 -sign "$priv" -out "$candidate/web-replacement.sig" "$candidate/web-replacement.json"
chmod 600 "$candidate/web-replacement.sig"
if [[ "$mode" == next ]]; then
    python3 scripts/pdfhub-stage-oci.py web-next-verify "$candidate" "$pub" "$SOURCE" "$RUN" "$baseline_source"
    if [[ "$private_engine" == 1 ]]; then
        # Never expose an admissible binding if the private engine did not stop.
        stop_private_engine || die "Private engine cleanup unconfirmed; preserve attempt"
    fi
    deadline_recheck
    if [[ "$recovery_mode" == RECOVERY ]]; then
        [[ "$(python3 -I -B scripts/pdfhub-web-build-deadline.py --recovery-verify "$baseline_source" "$SOURCE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER" "${candidate##*/}")" == RECOVERY ]] || die "Exact recovery binding refused"
    elif [[ "$recovery_mode" == EXACT448_RECOVERY ]]; then
        stage_phase recovery_binding
        [[ "$(python3 -I -B scripts/pdfhub-web-build-deadline.py --exact448-verify "$baseline_source" "$SOURCE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER" "${candidate##*/}")" == EXACT448_RECOVERY ]] || die "Exact448 recovery binding refused"
    fi
    stage_phase signed_admission
    # Bind the completed signed Web receipt to the independently enrolled
    # bridge/window and the exact one-use build reservation. Publish the
    # binding signature LAST; L3 never admits incomplete builder output.
    check_next_publication
    python3 -B - "$out" "$candidate" "$bridge" \
      "$PDFHUB_STAGE_PILOT_ISSUED_AT" "$PDFHUB_STAGE_PILOT_EXPIRES_AT" \
      "$SOURCE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER" "$baseline_source" <<'ENROLLMENT_BINDING'
import hashlib,json,os,sys
from pathlib import Path
out,candidate=map(Path,sys.argv[1:3])
bridge,issued,expires,source,run,artifact,wrapper,baseline=sys.argv[3:]
reservation=json.loads((out/("web-next-build-"+baseline+".attempt.json")).read_bytes())
expected=dict(kind="rcat.pdfhub.web.next-build.attempt.v1",baseline=baseline,bridge=bridge,
              source=source,run_id=int(run),artifact_id=int(artifact),wrapper_digest=wrapper,
              deployment_authorized=False)
if reservation!=expected:
    raise SystemExit("PDFHUB_WEB_BUILD_BINDING=REFUSED")
receipt=candidate/"web-replacement.json"
signature=candidate/"web-replacement.sig"
binding=dict(kind="rcat.pdfhub.web.next-admission.v1",reservation=expected,
             issued_at=issued,expires_at=expires,candidate=candidate.name,
             receipt_sha256=hashlib.sha256(receipt.read_bytes()).hexdigest(),
             signature_sha256=hashlib.sha256(signature.read_bytes()).hexdigest())
if "PDFHUB_STAGE_STANDING_DIGEST" in os.environ:
    import subprocess
    tree=subprocess.check_output(["git","--no-replace-objects","rev-parse","--verify",source+"^{tree}"],timeout=20)
    binding.update(source_tree=tree.decode("ascii").strip(),standing_digest=os.environ["PDFHUB_STAGE_STANDING_DIGEST"])
with (candidate/"web-next-admission.json").open("xb") as f:
    f.write(json.dumps(binding,sort_keys=True,separators=(",",":")).encode("ascii"))
    f.flush();os.fsync(f.fileno())
ENROLLMENT_BINDING
    check_next_publication
    deadline_recheck
    openssl dgst -sha256 -sign "$priv" -out "$candidate/.web-next-admission.sig" "$candidate/web-next-admission.json"
    chmod 600 "$candidate/.web-next-admission.sig"
    openssl dgst -sha256 -verify "$pub" -signature "$candidate/.web-next-admission.sig" "$candidate/web-next-admission.json"
    if [[ "$standing" == 1 ]]; then python3 -I -B scripts/pdfhub-web-discover.py --check-standing; fi
    deadline_recheck
    python3 -B - "$candidate" <<'PUBLISH_BINDING'
import os,sys
from pathlib import Path
root=Path(sys.argv[1])
with (root/".web-next-admission.sig").open("rb") as f:
    os.fsync(f.fileno())
os.link(root/".web-next-admission.sig",root/"web-next-admission.sig",follow_symlinks=False)
(root/".web-next-admission.sig").unlink()
fd=os.open(root,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
try:
    os.fsync(fd)
finally:
    os.close(fd)
PUBLISH_BINDING
elif [[ "$mode" == update ]]; then
    python3 scripts/pdfhub-stage-oci.py web-update-verify "$candidate" "$pub" "$SOURCE" "$RUN"
else
    python3 scripts/pdfhub-stage-oci.py web-verify "$candidate" "$pub"
fi
echo "PDFHUB_WEB_PRIVATE_CANDIDATE=$candidate"
echo "PDFHUB_WEB_SIGNED_CANDIDATE=PASS"
echo "PDFHUB_OTHER_COMPONENTS_REBUILT=NONE"
echo "PDFHUB_PRODUCTION_MUTATION=NONE"
