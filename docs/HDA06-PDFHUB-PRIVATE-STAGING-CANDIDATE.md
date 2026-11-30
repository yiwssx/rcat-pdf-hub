# HDA-06 — RCAT PDF HUB private signed OCI candidate (STAGING ONLY)

**Owner decision:** approved a staging-only signed release candidate. Do not deploy, restart, retag, load, push or replace any Production container/image. This document concerns **new images only**, not retroactive provenance for the three existing Production Image IDs.

## Reuse already accepted evidence

- [GitHub source + build-input signer Run #43819808546](https://github.com/yiwssx/rcat-pdf-hub/actions/runs/43819808546), source `645de50a9205f5b54455ea78d8fef26e97640e9c`, operator-reported independent verification PASS. Do not redispatch.
- [One-time Production Host Image-ID and 57/57 running-font audit](https://github.com/yiwssx/rcat-deployment-control/issues/15#issuecomment-6908958254) accepted. **Do not repeat**.
- The reviewed initial candidate deliberately uses frozen signed source `645de50a...`; later main also contains web dependency changes. This is historical staging-only source, not a claim to include those later updates or certify current Production. The build script uses `git archive` of the **exact previously signed source commit**, never a mutable HEAD or a dirty live checkout.

## Strict staging trust boundary

The operator must separately provision **a Docker Engine/context that is NOT the Production/default Docker endpoint**, plus its named `docker-container` Buildx builder. A distinct named context is not proof of host separation: before accepting, the operator must establish independently that its endpoint is an authorized isolated staging environment. The script checks the endpoint differs from the default endpoint and its Buildx builder is attached to that staging context; it **refuses** to create builders/contexts on Production.

Preconditions on an authorized staging operator machine (not the live PDF HUB app directory):

- Docker CLI + Buildx + Python 3 + OpenSSL + Git. An existing nondefault staging Docker context and named Buildx `docker-container` builder; configure by an authorized staging administrator, **not by the script**.
- A fresh Git clone including signed source commit `645de50a...`; no credentials or private fonts committed. Source code for the build is taken from that earlier commit even though this script lives on a later reviewed main.
- A private local directory containing **the approved 57 institution-licensed TTF files**, separate from any public repository or artifact store. It must pass the existing filename/content SHA-256 fingerprint validator. The source files are copied only to a temporary restricted private staging build context and then removed. The resulting Gotenberg OCI tar **contains the licensed fonts**, so remains strictly local/private.
- A **pre-existing/owner-approved operator signing private key** (PEM; permission 0600 or 0400) and its independently trusted public key. The public-key SHA-256 fingerprint should be accepted through the institution's normal out-of-band process. This is an OpenSSL operator signature, **not a Sigstore GitHub OIDC identity**. The private key is never copied or uploaded.
- A user-owned output directory with permission `0700` outside the Git checkout, adequate free storage, disk and memory. Three builds may be resource-intensive: do not use a Docker Engine shared with Production. BuildKit must support explicit SLSA v1 output; the verifier does not accept the default v0.2 predicate.

### Configure and inspect (no build)

Use names/paths that really exist in the private staging environment:

```bash
cd /path/to/private/staging/rcat-pdf-hub

export PDFHUB_STAGE_DOCKER_CONTEXT=pdfhub-staging
export PDFHUB_STAGE_BUILDER=pdfhub-stage-builder
export PDFHUB_STAGE_OUTPUT_ROOT=/path/to/private/candidate-output
export PDFHUB_STAGE_FONTS_DIR=/path/to/private/13fonts
export PDFHUB_STAGE_SIGN_KEY=/path/to/private/approved-signing-key.pem
export PDFHUB_STAGE_VERIFY_KEY=/path/to/trusted/approved-public-key.pem

bash scripts/pdfhub-stage-signed-candidate.sh --preflight
```

`PDFHUB_STAGE_PREFLIGHT=PASS` means only the isolated context, available key, signed source commit and staged font inputs meet the preconditions. It does not start a build or claim a released OCI image.

### Build exactly one private staging candidate

After the operator has validated the **actual remote staging endpoint** is distinct from Production:

```bash
PDFHUB_STAGE_APPROVAL=APPROVED_PRIVATE_STAGE_BUILD_ONLY \
  bash scripts/pdfhub-stage-signed-candidate.sh --build
```

This runs **three builds** in the dedicated staging BuildKit context, using `--provenance=mode=max,version=v1`, `--platform linux/amd64`, and `--output type=oci,dest=...`. No `--push`, `--load`, Compose or Production operation. It checks each private OCI tar's runtime image manifest/config revision labels, all referenced layer digests, image-linked BuildKit in-toto SLSA v1 provenance and subject digest. Then it signs the complete digest receipt with the approved local private key; verification immediately re-reads all three OCI archives. Temporary extracted source/font inputs are removed; the Gotenberg OCI output **must remain private**.

**Do not run `--build` twice solely for another PASS.** If one component fails, record the exact failure; don't change release scope or call it successful.

### Independent candidate verification on the authorized private staging storage

```bash
PDFHUB_STAGE_VERIFY_KEY=/path/to/trusted/approved-public-key.pem \
  bash scripts/pdfhub-stage-signed-candidate.sh --verify /path/to/private/candidate-output/pdfhub-stage-<candidate-id>
```

Expected **only after actual successful build and verification**:

```text
PDFHUB_STAGE_OCI_PROVENANCE_PASS=api sha256:...
PDFHUB_STAGE_OCI_PROVENANCE_PASS=web sha256:...
PDFHUB_STAGE_OCI_PROVENANCE_PASS=gotenberg sha256:...
PDFHUB_STAGE_OPERATOR_SIGNATURE=PASS signer_pubkey_sha256=...
PDFHUB_SIGNED_STAGING_CANDIDATE=PASS_3_OF_3
PDFHUB_EXISTING_PRODUCTION_IMAGE_PROVENANCE=NOT_CLAIMED
PDFHUB_PRODUCTION_MUTATION=NONE
```

**Evidence handling:** Save `candidate.json`, `candidate.sig`, verified public-key fingerprint, exact staging source SHA and CI evidence in the existing HDA-06 Issue. Do not upload `api.oci.tar`, `web.oci.tar`, `gotenberg.oci.tar`, private signing key, institutional fonts, staging environment variables, or a private build-context export to GitHub. Do not claim that BuildKit provenance is itself a GitHub-issued Sigstore signature; the detached receipt is signed by the **separate operator key** and must be verified with the **trusted public key**.

**Acceptance boundary:** PASS for a new **private staging candidate** does not grant permission to load/publish it, change Production, alter 90 tools/auth/infra, or claim source provenance for the pre-existing running Production images. Further rollout requires its own approval, existing backup/rollback gates and exact Artifact/Digest checks. Stop after this gate; do not create additional QA campaigns.

## Interrupted API archive — reuse the validated candidate boundary

PR #412 added a bounded nested OCI index verifier and `--resume-api CANDIDATE_DIR`. Reverify the private retained API with `python3 scripts/pdfhub-stage-oci.py inspect "$CANDIDATE_DIR/api.oci.tar" 645de50a9205f5b54455ea78d8fef26e97640e9c` **before** resuming on the already approved private isolated builder. Only if the read-only inspection succeeds may the owner resume the existing API-only candidate under the documented preflight and acknowledgement, rather than rebuilding API. No Stage runtime plan is accepted until actual three-component signature verification succeeds.

## Autonomous Stage target preparation (source only, not Host approval)

`scripts/pdfhub-stage-runtime.py plan` independently verifies the complete private signed candidate using the existing trusted-public-key verifier, consumes the exact verified receipt bytes and derives each local Engine image config digest from its signed OCI manifest, and emits a standalone Compose JSON model. Never use the build archive or OCI manifest digest as the Engine config/image ID. The API, three workers, Web and Gotenberg reference the verified images by full local image ID; PostgreSQL, Valkey and Caddy require separately approved exact local Engine IDs matching the reviewed vendor versions. Mutable tags, incomplete or aliased image sets and an invalid signature are rejected. No registry publication, image loading, network contact, shell executor or Compose execution occurs. Keep the retained candidate directory, trusted key and archives quiescent and under the custodian's exclusive control throughout verification and future import; do not resume or modify them concurrently.

The fixed proposed project is `rcat-pdfhub-stage` and loopback port is `127.0.0.1:18080`; the authorized operator must verify the port, project, volumes and Engine isolation as a **separate Host readiness step**. Do not layer this plan over `docker-compose.yml`, Production Compose, NAS, or the existing live deployment. An actual Stage import path (including local-only Gotenberg/font artifact handling) and local image-ID verification are not implemented or approved here. The plan assumes a Compose plugin supporting inline config content (v2.23.1 or later); check the exact rendered configuration on the authorized engine before installing anything.

Example **plan-only** invocation, substituting real private Stage values and separately approved vendor image IDs:

```bash
umask 077
python3 scripts/pdfhub-stage-runtime.py plan "$CANDIDATE_DIR" "$TRUSTED_PUBLIC_KEY" \
  --postgres-image-id "$STAGE_POSTGRES_IMAGE_ID" \
  --valkey-image-id "$STAGE_VALKEY_IMAGE_ID" \
  --caddy-image-id "$STAGE_CADDY_IMAGE_ID" > "$PRIVATE_STAGE_PLAN"
```

The model uses project-scoped local named volumes (`rcat-pdfhub-stage_postgres_data`, `rcat-pdfhub-stage_valkey_data`, `rcat-pdfhub-stage_pdf_data`), a distinct DB name/user, separate Redis/Valkey and `pdf-stage-interactive`, `pdf-stage`, `pdf-stage-heavy` queues. The application/data networks are internal and only the Caddy loopback port is published. There is no Production/NAS bind mount, external volume/network, build, registry pull, Docker socket, public ingress or existing-state import. The pilot uses synthetic fixtures only; no OIDC/LDAP/S3/Paperless, private webhook destinations, webhook dispatcher, cleanup scheduler, institutional users or real uploaded files. ClamAV is not activated in this narrow synthetic smoke target; this is **not** Production malware/security acceptance. A role test with Stage-only local credentials is still required.

An actual install requires a **dedicated private Stage env file** with unique independent `PDFHUB_STAGE_*` secrets (never the existing Production .env). In particular use a random URL-safe PostgreSQL password (e.g. hexadecimal), separate Stage session/auth/download/API-key secrets and a Stage local-admin hash. Do not print or commit secrets. The plan contains placeholders only, separate session cookie name and no automatic Web Console login. No installer, activation timer, approval bypass, or production backup/restore command is supplied.

**Before any future executor activation or rotation:**

- Independently authorize the explicit Stage Engine/target and verify the exact generated plan (standalone project, fixed loopback port, named volumes, no extra services/overrides, no host/production mounts), actual local image IDs, free capacity, and Stage-only credentials.
- Verify real health/readiness, role separation, worker/queue readiness and synthetic document execution on the admitted Stage target. The read-only `health` subcommand accepts both loopback endpoints only when their exact existing health contracts report the required components healthy; HTTP success alone never proves runtime identity.
- Before replacing an accepted Stage release, capture the exact prior unexpanded Stage plan generated here (no secrets), runtime image IDs/config/volume names, quiesce all three Stage queues and confirm zero active jobs. Obtain an independently verified Stage-only backup and actual isolated restore receipt, then bind them to the rollback lock. `verify_recovery_preconditions` is shared source validation for those **independently acquired** observations; it cannot authenticate requester-supplied assertions, issue a receipt, perform rollback, or activate the executor. No destructive restore tool is authorized. A fresh baseline has no existing Stage data by design and needs real independent acceptance first.
- Any mismatch, missing evidence, unverified recovery, or target alias to Production blocks progression. Keep Host installation, import, deployment and autonomous authorization separately owner-approved. No synthetic plan or local unit tests are operational PASS.

The frozen signed source remains `645de50a...`; this preparation does not claim a candidate for newer main or grant a wider release policy.
