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
die() { printf 'PDFHUB_WEB_BUILD_BLOCKED=%s\n' "$*" >&2; exit 1; }
[[ "${PDFHUB_STAGE_APPROVAL:-}" == APPROVED_PRIVATE_STAGE_BUILD_ONLY ]] || die "Explicit Web-only build acknowledgement required"
mode=repair
publication_event=workflow_dispatch
baseline_source=92fc7f968cad14b7a664caa3c53e698c34114269
[[ "$(id -u)" != 0 && -z "${DOCKER_HOST:-}" && -z "${BUILDX_BUILDER:-}" && -z "${DOCKER_CONTEXT:-}" ]] || die "Existing non-root isolated context only"
[[ "$(gh api user --jq .id)" == 48784420 ]] || die "Existing owner identity required"
discover_next() {
    python3 -B scripts/pdfhub-web-discover.py "${PDFHUB_STAGE_PILOT_BRIDGE:?approved bridge required}" "${PDFHUB_STAGE_PILOT_ISSUED_AT:?approved issue time required}" "${PDFHUB_STAGE_PILOT_EXPIRES_AT:?approved expiry required}"
}
if [[ $# != 0 ]]; then
    mode=update
    if [[ "$1" == --next-update || "$1" == --discover-next ]]; then
        [[ "${PDFHUB_STAGE_NEXT_APPROVAL:-}" == APPROVED_NEXT_PRIVATE_STAGE_BUILD_ONLY ]] || die "Separate next pilot build acknowledgement required"
        mode=next
        publication_event=push
        baseline_source=62cd0c424d3448e8d448e3c4a3a0a6ba0bf54c56
    fi
    if [[ "$1" == --discover-next && $# == 1 ]]; then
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
    else
        [[ $# == 5 && ( "$1" == --update || "$1" == --next-update ) ]] || die "Use --update or --next-update SOURCE RUN ARTIFACT WRAPPER_SHA256, or --discover-next"
        SOURCE="$2"; RUN="$3"; ARTIFACT="$4"; WRAPPER="$5"
    fi
    [[ "$SOURCE" =~ ^[a-f0-9]{40}$ && "$RUN" =~ ^[1-9][0-9]*$ && "$ARTIFACT" =~ ^[1-9][0-9]*$ && "$WRAPPER" =~ ^[a-f0-9]{64}$ ]] || die "Exact approved source/run/artifact required"
    [[ "$SOURCE" != "$baseline_source" && "$SOURCE" != 92fc7f968cad14b7a664caa3c53e698c34114269 && "$SOURCE" != 645de50a9205f5b54455ea78d8fef26e97640e9c ]] || die "Do not replay accepted source"
fi
check_next_publication() {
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
work="$(mktemp -d "$out/.web-source-XXXXXX")"
trap 'rm -rf -- "$work"' EXIT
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
    git diff --no-renames --name-only -z "$baseline_source" "$SOURCE" > "$work/delta"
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
git archive "$SOURCE" apps/web | tar -xf - -C "$work/context"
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
echo "PDFHUB_WEB_SOURCE_ATTESTATION=PASS"
# Fail closed if main, required CI, publication or approved window changed
# while the source archive was being retrieved/verified.
check_next_publication
if [[ "$mode" == next ]]; then
    python3 -B scripts/pdfhub-web-discover.py --reserve-next-build "$out" "$PDFHUB_STAGE_PILOT_BRIDGE" "$SOURCE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER"
fi
candidate="$(mktemp -d "$out/pdfhub-stage-web-${SOURCE:0:12}-XXXXXX")"
archive="$candidate/web.oci.tar"
: > "$archive"
docker --context "$context" buildx build --builder "$builder" --platform linux/amd64 \
    --provenance=mode=max,version=v1 \
    --label "org.opencontainers.image.revision=$SOURCE" \
    --label 'org.opencontainers.image.source=https://github.com/yiwssx/rcat-pdf-hub' \
    --output "type=oci,dest=$archive,name=rcat-pdf-hub/web:stage-$SOURCE" "$work/context/apps/web"
chmod 600 "$archive"
# A drifted or expired next-pilot publication must not be signed after build.
# The attempt and any partial output remain for explicit reconciliation.
check_next_publication
if [[ "$mode" == next ]]; then
    python3 scripts/pdfhub-stage-oci.py web-next-receipt "$candidate" "$pub" "$SOURCE" "$RUN" >/dev/null
elif [[ "$mode" == update ]]; then
    python3 scripts/pdfhub-stage-oci.py web-update-receipt "$candidate" "$pub" "$SOURCE" "$RUN" >/dev/null
else
    python3 scripts/pdfhub-stage-oci.py web-receipt "$candidate" "$pub" >/dev/null
fi
openssl dgst -sha256 -sign "$priv" -out "$candidate/web-replacement.sig" "$candidate/web-replacement.json"
chmod 600 "$candidate/web-replacement.sig"
if [[ "$mode" == next ]]; then
    python3 scripts/pdfhub-stage-oci.py web-next-verify "$candidate" "$pub" "$SOURCE" "$RUN"
    # Bind the completed signed Web receipt to the independently enrolled
    # bridge/window and the exact one-use build reservation. Publish the
    # binding signature LAST; L3 never admits incomplete builder output.
    check_next_publication
    python3 -B - "$out" "$candidate" "$PDFHUB_STAGE_PILOT_BRIDGE" \
      "$PDFHUB_STAGE_PILOT_ISSUED_AT" "$PDFHUB_STAGE_PILOT_EXPIRES_AT" \
      "$SOURCE" "$RUN" "$ARTIFACT" "sha256:$WRAPPER" <<'ENROLLMENT_BINDING'
import hashlib,json,os,sys
from pathlib import Path
out,candidate=map(Path,sys.argv[1:3])
bridge,issued,expires,source,run,artifact,wrapper=sys.argv[3:]
baseline="62cd0c424d3448e8d448e3c4a3a0a6ba0bf54c56"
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
with (candidate/"web-next-admission.json").open("xb") as f:
    f.write(json.dumps(binding,sort_keys=True,separators=(",",":")).encode("ascii"))
    f.flush();os.fsync(f.fileno())
ENROLLMENT_BINDING
    check_next_publication
    openssl dgst -sha256 -sign "$priv" -out "$candidate/.web-next-admission.sig" "$candidate/web-next-admission.json"
    chmod 600 "$candidate/.web-next-admission.sig"
    openssl dgst -sha256 -verify "$pub" -signature "$candidate/.web-next-admission.sig" "$candidate/web-next-admission.json"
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
