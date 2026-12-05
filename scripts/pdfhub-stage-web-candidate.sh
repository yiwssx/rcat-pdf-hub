#!/usr/bin/env bash
# Exact owner-approved, private Web repair only. No deployment or key creation.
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
[[ $# == 0 && "${PDFHUB_STAGE_APPROVAL:-}" == APPROVED_PRIVATE_STAGE_BUILD_ONLY ]] || die "Explicit Web-only build acknowledgement required"
[[ "$(id -u)" != 0 && -z "${DOCKER_HOST:-}" && -z "${BUILDX_BUILDER:-}" && -z "${DOCKER_CONTEXT:-}" ]] || die "Existing non-root isolated context only"
[[ "$(gh api user --jq .id)" == 48784420 ]] || die "Existing owner identity required"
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
candidate="$(mktemp -d "$out/pdfhub-stage-web-${SOURCE:0:12}-XXXXXX")"
archive="$candidate/web.oci.tar"
: > "$archive"
docker --context "$context" buildx build --builder "$builder" --platform linux/amd64 \
    --provenance=mode=max,version=v1 \
    --label "org.opencontainers.image.revision=$SOURCE" \
    --label 'org.opencontainers.image.source=https://github.com/yiwssx/rcat-pdf-hub' \
    --output "type=oci,dest=$archive,name=rcat-pdf-hub/web:stage-$SOURCE" "$work/context/apps/web"
chmod 600 "$archive"
python3 scripts/pdfhub-stage-oci.py web-receipt "$candidate" "$pub" >/dev/null
openssl dgst -sha256 -sign "$priv" -out "$candidate/web-replacement.sig" "$candidate/web-replacement.json"
chmod 600 "$candidate/web-replacement.sig"
python3 scripts/pdfhub-stage-oci.py web-verify "$candidate" "$pub"
echo "PDFHUB_WEB_PRIVATE_CANDIDATE=$candidate"
echo "PDFHUB_WEB_SIGNED_CANDIDATE=PASS"
echo "PDFHUB_OTHER_COMPONENTS_REBUILT=NONE"
echo "PDFHUB_PRODUCTION_MUTATION=NONE"
