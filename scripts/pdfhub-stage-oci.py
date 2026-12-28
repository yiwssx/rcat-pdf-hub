#!/usr/bin/env python3
"""Private staging OCI archive provenance + operator signature verification.

No Docker calls, network, font exports, registry pushes, or Host mutations.
The images may contain institution-licensed fonts: NEVER upload OCI tar files.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path
from datetime import datetime, timezone
import re
import runpy
import subprocess
import sys
import tarfile

SOURCE_SHA = "645de50a9205f5b54455ea78d8fef26e97640e9c"
SOURCE_REPO = "https://github.com/yiwssx/rcat-pdf-hub"
SOURCE_SIGNING_RUN = 43819808546
WEB_REPLACEMENT_SOURCE = "92fc7f968cad14b7a664caa3c53e698c34114269"
WEB_REPLACEMENT_RUN = 47527637664
WEB_BASELINE_IMAGE = "sha256:fcf3e088ad634e5bc269a6f6588eb9733b0ec89edcca5b4fb56d03704aff8f28"
WEB_BASELINE_RECEIPT = "e3ae12dd837912121f49bed8f075e9dfbb53f1439079a8101d468b201c620503"
WEB_SIGNER_KEY_SHA = "8e8ec5bcd4158413f33df62051ffc368cc509235986faaa1ef1def299a1d7cb5"
FONT_FINGERPRINT = "f6e97d9ff6bba7446cb2d50530b034afedbd23e78c2d47c9cfcef50db8c2e015"
COMPONENTS = ("api", "web", "gotenberg")
DIGEST_RE = re.compile(r"^sha256:([0-9a-f]{64})$")
SLSA_TYPE = "https://slsa.dev/provenance/v1"
ATTEST_TYPE = "attestation-manifest"
MAX_JSON_BLOB = 32 * 1024 * 1024
API_WEB_SOURCE = "30977cd42df1b235896fe23f644e2fbb59553ea5"
API_REVIEWED_TREE = "3bf09bf79e7ff306c676b7ab02ff63e61faa0cc7"
API_PREVIOUS_IMAGE = "sha256:8d6a94d0f0572588dc47439647e284bd061172503b455b7b1629c2705630c77f"
API_PREVIOUS_WEB_RECEIPT = "32f8973d86e43ecf29743d6eb912faa35a8e4809702e7df0f87d88bc82bcfba1"


class EvidenceError(ValueError):
    pass


def sha256_path(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def require(condition: bool, message: str) -> None:
    if not condition:
        raise EvidenceError(message)


def object_blob(tf: tarfile.TarFile, descriptor: dict, *, collect: bool = True) -> bytes | None:
    digest = descriptor.get("digest", "")
    match = DIGEST_RE.fullmatch(digest)
    require(match is not None, "Non-SHA-256 OCI descriptor")
    try:
        member = tf.getmember("blobs/sha256/" + match.group(1))
    except KeyError as exc:
        raise EvidenceError("Missing referenced OCI blob") from exc
    require(member.isfile(), "OCI blob is not a regular file")
    require(member.size == descriptor.get("size"), "OCI descriptor size differs from stored blob")
    fileobj = tf.extractfile(member)
    require(fileobj is not None, "Unreadable OCI blob")
    hasher = hashlib.sha256()
    chunks: list[bytes] = []
    with fileobj:
        for chunk in iter(lambda: fileobj.read(1024 * 1024), b""):
            hasher.update(chunk)
            if collect:
                chunks.append(chunk)
                require(sum(map(len, chunks)) <= MAX_JSON_BLOB, "OCI JSON evidence exceeds safety cap")
    require(hasher.hexdigest() == match.group(1), "OCI blob SHA-256 mismatch")
    return b"".join(chunks) if collect else None


def object_json(tf: tarfile.TarFile, descriptor: dict) -> dict:
    payload = object_blob(tf, descriptor)
    try:
        value = json.loads(payload)
    except (TypeError, ValueError) as exc:
        raise EvidenceError("Invalid OCI JSON object") from exc
    require(isinstance(value, dict), "OCI blob must be a JSON object")
    return value


def inspect_archive(archive: Path, source_sha: str = SOURCE_SHA) -> dict:
    require(source_sha == SOURCE_SHA, "Unapproved source SHA")
    return _inspect_approved_archive(archive, source_sha)


def _inspect_approved_archive(archive: Path, source_sha: str, *, approved_web_source=None) -> dict:
    require(source_sha in (SOURCE_SHA, WEB_REPLACEMENT_SOURCE)
            or (approved_web_source == source_sha and re.fullmatch(r"[0-9a-f]{40}", source_sha)),
            "Unapproved source SHA")
    require(archive.is_file() and not archive.is_symlink(), "OCI archive must be a regular local file")
    with tarfile.open(archive, mode="r:") as tf:
        try:
            index_file = tf.extractfile("index.json")
        except KeyError as exc:
            raise EvidenceError("OCI archive missing index.json") from exc
        require(index_file is not None, "Unreadable OCI index")
        index_raw = index_file.read(MAX_JSON_BLOB + 1)
        require(len(index_raw) <= MAX_JSON_BLOB, "OCI index too large")
        index = json.loads(index_raw)
        require(index.get("schemaVersion") == 2, "Unexpected OCI index version")
        descriptors = index.get("manifests", [])
        require(isinstance(descriptors, list), "Unexpected OCI index manifests")
        # BuildKit's OCI exporter may wrap the image/attestation pair in a
        # content-addressed image index. Accept only one such wrapper, not
        # arbitrary index trees, additional images, or unbound attestations.
        index_type = "application/vnd.oci.image.index.v1+json"
        manifest_type = "application/vnd.oci.image.manifest.v1+json"
        require(all(isinstance(d, dict) for d in descriptors), "Invalid OCI index descriptor")
        if len(descriptors) == 1 and descriptors[0].get("mediaType") == index_type:
            nested = object_json(tf, descriptors[0])
            require(nested.get("schemaVersion") == 2, "Unexpected nested OCI index version")
            descriptors = nested.get("manifests", [])
            require(isinstance(descriptors, list), "Unexpected nested OCI index manifests")
        require(all(isinstance(d, dict) and d.get("mediaType") == manifest_type
                    for d in descriptors), "Unexpected OCI leaf descriptor")
        normal = [
            d for d in descriptors
            if d.get("platform", {}).get("os") == "linux"
            and d.get("platform", {}).get("architecture") == "amd64"
            and d.get("annotations", {}).get("vnd.docker.reference.type") != ATTEST_TYPE
        ]
        require(len(normal) == 1, "Require exactly one linux/amd64 runnable image")
        image_descriptor = normal[0]
        image_manifest = object_json(tf, image_descriptor)
        require(image_manifest.get("schemaVersion") == 2, "Unexpected image manifest version")
        image_config = object_json(tf, image_manifest["config"])
        labels = image_config.get("config", {}).get("Labels", {})
        require(labels.get("org.opencontainers.image.revision") == source_sha, "Image source revision label mismatch")
        require(labels.get("org.opencontainers.image.source") == SOURCE_REPO, "Image source repository label mismatch")
        layers = image_manifest.get("layers", [])
        require(isinstance(layers, list) and len(layers) > 0, "Missing image layers")
        for layer in layers:
            object_blob(tf, layer, collect=False)

        attesters = [
            d for d in descriptors
            if d.get("annotations", {}).get("vnd.docker.reference.type") == ATTEST_TYPE
            and d.get("annotations", {}).get("vnd.docker.reference.digest") == image_descriptor["digest"]
        ]
        require(len(attesters) == 1, "Missing or ambiguous image-linked BuildKit attestation manifest")
        require(len(descriptors) == 2, "Unexpected additional OCI manifests")
        attester = object_json(tf, attesters[0])
        if attester.get("subject"):
            require(
                attester["subject"].get("digest") == image_descriptor["digest"],
                "Attestation OCI artifact subject mismatch",
            )
        in_toto = [
            layer for layer in attester.get("layers", [])
            if layer.get("mediaType") == "application/vnd.in-toto+json"
        ]
        require(len(in_toto) >= 1, "No embedded in-toto provenance blob")
        slsa: list[str] = []
        for attestation_blob in in_toto:
            statement = object_json(tf, attestation_blob)
            if statement.get("predicateType") != SLSA_TYPE:
                continue
            subject_matches = any(
                item.get("digest", {}).get("sha256") == image_descriptor["digest"].removeprefix("sha256:")
                for item in statement.get("subject", [])
            )
            require(subject_matches, "SLSA statement does not bind image manifest digest")
            require(isinstance(statement.get("predicate"), dict), "SLSA predicate missing")
            slsa.append(attestation_blob["digest"])
        require(len(slsa) == 1, "Expected exactly one image-bound SLSA v1 provenance statement")
    return {
        "archive_sha256": sha256_path(archive),
        "oci_index_sha256": hashlib.sha256(index_raw).hexdigest(),
        "image_manifest_digest": image_descriptor["digest"],
        "buildkit_slsa_v1_blob_digest": slsa[0],
        "image_platform": "linux/amd64",
        "image_source_sha": source_sha,
        "local_oci_archive": True,
        "registry_published": False,
        "production_deployed": False,
    }


def create_receipt(directory: Path, source_sha: str, public_key: Path) -> Path:
    require(source_sha == SOURCE_SHA, "Signed GitHub source commit differs from candidate commit")
    require(public_key.is_file() and not public_key.is_symlink(), "Trusted public-key file is required")
    components: dict[str, dict] = {}
    for name in COMPONENTS:
        archive = directory / f"{name}.oci.tar"
        expected = json.loads((directory / f"{name}.metadata.json").read_text("utf-8"))
        observed = inspect_archive(archive, source_sha)
        require(observed == expected, f"{name} OCI verification differs from build record")
        components[name] = observed

    receipt = {
        "schema_version": 1,
        "kind": "rcat.pdfhub.private-staging-signed-buildkit-oci-candidate",
        "source_repository": SOURCE_REPO,
        "reviewed_source_sha": SOURCE_SHA,
        "signed_source_inputs_run_id": SOURCE_SIGNING_RUN,
        "institutional_font_bundle": {
            "file_count": 57,
            "verified_stage_source_fingerprint_sha256": FONT_FINGERPRINT,
            "font_binaries_public": False,
            "gotenberg_oci_contains_private_fonts": True,
        },
        "components": components,
        "operator_public_key_sha256": sha256_path(public_key),
        "trust_scope": (
            "Private staging images freshly built by the operator-controlled BuildKit builder; "
            "NOT original Production image provenance or a public registry/Sigstore signature"
        ),
        "buildkit_attestation_status": "OCI_EMBEDDED_SLSA_V1_PRESENT_AND_VERIFIED",
        "staging_only": True,
        "production_unchanged": True,
    }
    dest = directory / "candidate.json"
    require(not dest.exists(), "Candidate receipt exists; refusing to overwrite")
    dest.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", "utf-8")
    dest.chmod(0o600)
    return dest


def verify_candidate(directory: Path, pubkey: Path) -> dict:
    receipt_path = directory / "candidate.json"
    signature = directory / "candidate.sig"
    require(receipt_path.is_file() and signature.is_file(), "Missing candidate receipt or detached signature")
    require(pubkey.is_file(), "Operator trusted public key is required")
    # Parse the exact bytes verified by OpenSSL, never an independently reopened receipt.
    receipt_bytes = receipt_path.read_bytes()
    verify = subprocess.run(
        ["openssl", "dgst", "-sha256", "-verify", str(pubkey), "-signature", str(signature)],
        input=receipt_bytes, capture_output=True, check=False, timeout=30,
    )
    require(verify.returncode == 0 and b"Verified OK" in verify.stdout, "Operator signature verification FAIL")
    receipt = json.loads(receipt_bytes)
    require(receipt.get("kind") == "rcat.pdfhub.private-staging-signed-buildkit-oci-candidate", "Unrecognized candidate contract")
    require(receipt.get("reviewed_source_sha") == SOURCE_SHA, "Wrong source SHA")
    require(receipt.get("signed_source_inputs_run_id") == SOURCE_SIGNING_RUN, "Wrong accepted GitHub signing run")
    require(receipt.get("operator_public_key_sha256") == sha256_path(pubkey), "Untrusted signer key fingerprint")
    fonts = receipt.get("institutional_font_bundle", {})
    require(fonts.get("file_count") == 57 and
            fonts.get("verified_stage_source_fingerprint_sha256") == FONT_FINGERPRINT and
            fonts.get("gotenberg_oci_contains_private_fonts") is True, "Wrong staged font inputs")
    components = receipt.get("components", {})
    require(set(components) == set(COMPONENTS), "Candidate is not a 3-component release")
    for component in COMPONENTS:
        observed = inspect_archive(directory / f"{component}.oci.tar")
        require(components[component] == observed, f"{component} signed OCI archive mismatch")
        print(f"PDFHUB_STAGE_OCI_PROVENANCE_PASS={component} {observed['image_manifest_digest']}")
    print(f"PDFHUB_STAGE_OPERATOR_SIGNATURE=PASS signer_pubkey_sha256={sha256_path(pubkey)}")
    print("PDFHUB_SIGNED_STAGING_CANDIDATE=PASS_3_OF_3")
    print("PDFHUB_EXISTING_PRODUCTION_IMAGE_PROVENANCE=NOT_CLAIMED")
    print("PDFHUB_PRODUCTION_MUTATION=NONE")
    return receipt


def web_replacement_receipt(directory: Path, public_key: Path) -> dict:
    """A distinct exact Web-only candidate; never changes the original 3-image receipt."""
    require(public_key.is_file() and not public_key.is_symlink()
            and sha256_path(public_key) == WEB_SIGNER_KEY_SHA, "Untrusted existing Web signer")
    observed = _inspect_approved_archive(directory / "web.oci.tar", WEB_REPLACEMENT_SOURCE)
    require(observed["image_manifest_digest"] != WEB_BASELINE_IMAGE, "Web baseline cannot be replayed")
    return {
        "schema_version": 1,
        "kind": "rcat.pdfhub.private-staging-web-replacement",
        "source_repository": SOURCE_REPO,
        "reviewed_source_sha": WEB_REPLACEMENT_SOURCE,
        "signed_source_inputs_run_id": WEB_REPLACEMENT_RUN,
        "baseline_receipt_sha256": WEB_BASELINE_RECEIPT,
        "baseline_web_image_id": WEB_BASELINE_IMAGE,
        "operator_public_key_sha256": WEB_SIGNER_KEY_SHA,
        "component": "web",
        "image": observed,
        "staging_only": True,
        "production_unchanged": True,
    }


def write_web_replacement(directory: Path, public_key: Path) -> Path:
    value = web_replacement_receipt(directory, public_key)
    path = directory / "web-replacement.json"
    with path.open("x", encoding="utf-8") as stream:
        path.chmod(0o600)
        stream.write(json.dumps(value, sort_keys=True, indent=2) + "\n")
    return path


def verify_web_replacement(directory: Path, public_key: Path) -> dict:
    receipt = directory / "web-replacement.json"
    signature = directory / "web-replacement.sig"
    require(all(p.is_file() and not p.is_symlink() for p in (receipt, signature, public_key)),
            "Missing regular Web candidate evidence")
    require(sha256_path(public_key) == WEB_SIGNER_KEY_SHA, "Untrusted existing Web signer")
    require(0 < receipt.stat().st_size <= 16384 and 0 < signature.stat().st_size <= 16384,
            "Invalid Web receipt size")
    raw = receipt.read_bytes()
    verified = subprocess.run(
        ["openssl", "dgst", "-sha256", "-verify", str(public_key), "-signature", str(signature)],
        input=raw, capture_output=True, check=False, timeout=30)
    require(verified.returncode == 0 and b"Verified OK" in verified.stdout, "Web operator signature verification FAIL")
    value = json.loads(raw)
    require(value == web_replacement_receipt(directory, public_key), "Web signed receipt or archive differs")
    return value


# A separately authorized healthy-to-healthy Web update, anchored to the
# actually accepted Web repair. Do not modify the original repair's authority.
WEB_UPDATE_BASELINE_IMAGE = "sha256:137640c7aa37f1674588e0b9afa9704d199664bf5559c53828c440696d0e0037"
WEB_UPDATE_BASELINE_RECEIPT = "f983d7a8d13fed909c91a7c6f4de83e696f53912090b8c5e78d0e8221eb7743f"


# Separate, bounded second pilot anchored to the actually accepted 8 Dec Web
# receipt. Do not invalidate old receipts or permit replay of the accepted SHA.
NEXT_WEB_BASE_SOURCE = "62cd0c424d3448e8d448e3c4a3a0a6ba0bf54c56"
NEXT_WEB_BASE_IMAGE = "sha256:a6d6941486bb6fc323de770370fbf945913024c687d0caaeee7b31e9090286b8"
NEXT_WEB_BASE_RECEIPT = "b5651c05766796445e8e7f852d85dc4b44ccb46ef7c775083a8b2fdbc1e6e62b"


def web_anchor():
    return dict(source=NEXT_WEB_BASE_SOURCE, manifest=NEXT_WEB_BASE_IMAGE,
                receipt_sha256=NEXT_WEB_BASE_RECEIPT, run_id=47978806387)


def web_update_receipt(directory: Path, public_key: Path, source: str, run_id: int, *, next_pilot=False, predecessor=None) -> dict:
    require(type(next_pilot) is bool, "Explicit Web pilot mode required")
    base_image = NEXT_WEB_BASE_IMAGE if next_pilot else WEB_UPDATE_BASELINE_IMAGE
    base_receipt = NEXT_WEB_BASE_RECEIPT if next_pilot else WEB_UPDATE_BASELINE_RECEIPT
    if predecessor is not None:
        # Callers must verify the full predecessor chain, never use candidate claims.
        require(next_pilot and set(predecessor)==set(web_anchor())
                and re.fullmatch(r"[a-f0-9]{40}", predecessor["source"])
                and re.fullmatch(r"sha256:[a-f0-9]{64}", predecessor["manifest"])
                and re.fullmatch(r"[a-f0-9]{64}", predecessor["receipt_sha256"])
                and type(predecessor["run_id"]) is int and predecessor["run_id"]>0
                and source!=predecessor["source"] and run_id!=predecessor["run_id"],
                "Invalid Web predecessor")
        base_receipt,base_image=predecessor["receipt_sha256"],predecessor["manifest"]
    require(type(source) is str and re.fullmatch(r"[0-9a-f]{40}", source) is not None
            and source not in (SOURCE_SHA, WEB_REPLACEMENT_SOURCE, NEXT_WEB_BASE_SOURCE)
            and run_id not in (SOURCE_SIGNING_RUN, WEB_REPLACEMENT_RUN, web_anchor()["run_id"])
            and type(run_id) is int and run_id > 0, "Exact new reviewed Web source/run required")
    require(public_key.is_file() and not public_key.is_symlink()
            and sha256_path(public_key) == WEB_SIGNER_KEY_SHA, "Untrusted existing Web signer")
    observed = _inspect_approved_archive(directory / "web.oci.tar", source, approved_web_source=source)
    require(observed["image_manifest_digest"] not in (base_image, NEXT_WEB_BASE_IMAGE, WEB_UPDATE_BASELINE_IMAGE, WEB_BASELINE_IMAGE),
            "Web baseline cannot be replayed")
    return _web_update_record(source, run_id, base_image, base_receipt, observed)


def _web_update_record(source, run_id, base_image, base_receipt, observed):
    return {
        "schema_version": 1,
        "kind": "rcat.pdfhub.private-staging-web-update",
        "source_repository": SOURCE_REPO,
        "reviewed_source_sha": source,
        "signed_source_inputs_run_id": run_id,
        "baseline_receipt_sha256": base_receipt,
        "baseline_web_image_id": base_image,
        "operator_public_key_sha256": WEB_SIGNER_KEY_SHA,
        "component": "web",
        "image": observed,
        "staging_only": True,
        "production_unchanged": True,
    }


def write_web_update(directory: Path, public_key: Path, source: str, run_id: int, *, next_pilot=False, predecessor=None) -> Path:
    value = web_update_receipt(directory, public_key, source, run_id, next_pilot=next_pilot, predecessor=predecessor)
    path = directory / "web-replacement.json"
    with path.open("x", encoding="utf-8") as stream:
        path.chmod(0o600)
        stream.write(json.dumps(value, sort_keys=True, indent=2) + "\n")
    return path


def _verify_web_signature(raw, public_key, signature):
    # dgst may silently truncate an oversized RSA signature to the key size.
    verified = subprocess.run(
        ["openssl", "pkeyutl", "-verify", "-pubin", "-inkey", str(public_key),
         "-sigfile", str(signature), "-pkeyopt", "digest:sha256"],
        input=hashlib.sha256(raw).digest(), capture_output=True, check=False, timeout=30)
    return verified.returncode == 0 and verified.stdout.strip() == b"Signature Verified Successfully"


def _verified_update_bytes(directory: Path, public_key: Path) -> bytes:
    receipt = directory / "web-replacement.json"
    signature = directory / "web-replacement.sig"
    require(all(p.is_file() and not p.is_symlink() for p in (receipt, signature, public_key)),
            "Missing regular Web update evidence")
    require(sha256_path(public_key) == WEB_SIGNER_KEY_SHA, "Untrusted existing Web signer")
    require(0 < receipt.stat().st_size <= 16384 and 0 < signature.stat().st_size <= 16384,
            "Invalid Web update receipt size")
    raw = receipt.read_bytes()
    require(_verify_web_signature(raw, public_key, signature), "Web update signature verification FAIL")
    return raw


def verify_web_anchor(directory: Path, public_key: Path) -> dict:
    """Evidence only. No caller-supplied identity, predecessor or admission mode."""
    raw = _verified_update_bytes(directory, public_key)
    anchor = web_anchor()
    require(hashlib.sha256(raw).hexdigest() == anchor["receipt_sha256"], "Web anchor receipt differs")
    observed = _inspect_approved_archive(directory / "web.oci.tar", anchor["source"],
                                         approved_web_source=anchor["source"])
    expected = _web_update_record(anchor["source"], anchor["run_id"], WEB_UPDATE_BASELINE_IMAGE,
                                  WEB_UPDATE_BASELINE_RECEIPT, observed)
    require(observed["image_manifest_digest"] == anchor["manifest"] and json.loads(raw) == expected,
            "Signed Web anchor or archive differs")
    return expected


def verify_web_update(directory: Path, public_key: Path, source: str, run_id: int, *, next_pilot=False, predecessor=None) -> dict:
    raw = _verified_update_bytes(directory, public_key)
    value = json.loads(raw)
    require(value == web_update_receipt(directory, public_key, source, run_id, next_pilot=next_pilot, predecessor=predecessor),
            "Web update signed receipt or archive differs")
    return value


def api_update_receipt(directory: Path, public_key: Path, *, source: str, tree: str,
                       run_id: int, artifact_id: int, wrapper_digest: str,
                       baseline_api_image: str, baseline_web_receipt: str) -> dict:
    """One exact reviewed API build, using the already enrolled Stage signer.

    The caller verifies the owner-authorized source/run/artifact/tree against
    GitHub and the actual predecessor against the protected live Stage state;
    the signed receipt binds all of those measured pins to the OCI bytes.
    No API receipt is eligible for the existing Web admission path.
    """
    require(all(type(v) is str and re.fullmatch(r"[a-f0-9]{40}", v)
                and v != "0" * 40 for v in (source, tree))
            and source != SOURCE_SHA and type(run_id) is int and run_id > 0
            and run_id != SOURCE_SIGNING_RUN
            and type(artifact_id) is int and artifact_id > 0
            and type(wrapper_digest) is str and DIGEST_RE.fullmatch(wrapper_digest)
            and type(baseline_api_image) is str and DIGEST_RE.fullmatch(baseline_api_image)
            and type(baseline_web_receipt) is str
            and re.fullmatch(r"[a-f0-9]{64}", baseline_web_receipt),
            "Exact API source publication and Stage predecessor required")
    require(public_key.is_file() and not public_key.is_symlink()
            and sha256_path(public_key) == WEB_SIGNER_KEY_SHA,
            "Untrusted existing Stage signer")
    # Reuse the common archive verifier, including all layer, config, image
    # and image-bound BuildKit SLSA checks. The approved-source argument is
    # historical naming; its value is the independently approved API SHA.
    observed = _inspect_approved_archive(directory / "api.oci.tar", source,
                                         approved_web_source=source)
    require(observed["image_manifest_digest"] != baseline_api_image,
            "API baseline cannot be replayed")
    return dict(schema_version=1, kind="rcat.pdfhub.private-staging-api-update",
                source_repository=SOURCE_REPO, reviewed_source_sha=source,
                source_tree=tree, signed_source_inputs_run_id=run_id,
                source_artifact_id=artifact_id, source_wrapper_digest=wrapper_digest,
                baseline_api_image_id=baseline_api_image,
                baseline_web_receipt_sha256=baseline_web_receipt,
                operator_public_key_sha256=WEB_SIGNER_KEY_SHA, component="api",
                image=observed, staging_only=True, production_unchanged=True)


def write_api_update(directory: Path, public_key: Path, **pins) -> Path:
    value = api_update_receipt(directory, public_key, **pins)
    path = directory / "api-replacement.json"
    with path.open("x", encoding="utf-8") as stream:
        path.chmod(0o600)
        stream.write(json.dumps(value, sort_keys=True, indent=2) + "\n")
    return path


def verify_api_update(directory: Path, public_key: Path, **pins) -> dict:
    receipt = directory / "api-replacement.json"
    signature = directory / "api-replacement.sig"
    require(all(p.is_file() and not p.is_symlink() for p in (receipt, signature, public_key)),
            "Missing regular API update evidence")
    require(sha256_path(public_key) == WEB_SIGNER_KEY_SHA
            and 0 < receipt.stat().st_size <= 16384
            and 0 < signature.stat().st_size <= 16384, "Invalid API signer or evidence size")
    raw = receipt.read_bytes()
    require(_verify_web_signature(raw, public_key, signature), "API update signature verification FAIL")
    value = json.loads(raw)
    require(value == api_update_receipt(directory, public_key, **pins),
            "API update signed receipt or archive differs")
    return value



def recurring_api_update_receipt(directory: Path, public_key: Path, *, source_parent: str,
                                 baseline_api_source: str, baseline_api_receipt: str,
                                 **pins) -> dict:
    """Signed v2 Stage receipt; deliberately distinct from the deployed #442 schema."""
    require(all(type(v) is str and re.fullmatch(r"[a-f0-9]{%d}" % size, v)
                and v != "0"*size for v,size in ((source_parent,40),(baseline_api_source,40),
                                                  (baseline_api_receipt,64)))
            and pins["source"] not in {source_parent, baseline_api_source},
            "Recurring API source lineage invalid")
    previous = api_update_receipt(directory, public_key, **pins)
    return dict(previous, schema_version=2, kind="rcat.pdfhub.private-staging-recurring-api-update",
                source_parent=source_parent, baseline_api_source=baseline_api_source,
                baseline_api_receipt_sha256=baseline_api_receipt)


def verify_recurring_api_update(directory: Path, public_key: Path, **pins) -> dict:
    receipt, signature = directory/"api-replacement.json", directory/"api-replacement.sig"
    require(all(p.is_file() and not p.is_symlink() for p in (receipt, signature, public_key))
            and sha256_path(public_key) == WEB_SIGNER_KEY_SHA
            and 0 < receipt.stat().st_size <= 16384 and 0 < signature.stat().st_size <= 16384,
            "Unsafe recurring API signed evidence")
    raw = receipt.read_bytes()
    require(_verify_web_signature(raw, public_key, signature)
            and raw == (json.dumps(recurring_api_update_receipt(directory, public_key, **pins),
                                  sort_keys=True, indent=2)+"\n").encode("ascii"),
            "Recurring API signature or exact evidence bytes differ")
    return json.loads(raw)


def write_recurring_api_update(directory: Path, public_key: Path, **pins) -> Path:
    value = recurring_api_update_receipt(directory, public_key, **pins)
    path = directory / "api-replacement.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as stream:
        stream.write(json.dumps(value, sort_keys=True, indent=2) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    return path


# The product rollout merge is tooling only, never an API publication. Compare
# its entire Git delta to the separately enrolled, verified signed API child.
_PRODUCT_TOOLING = frozenset({
    b".github/workflows/manual-signed-source-inputs.yml",
    b"scripts/pdfhub-stage-api-source.py",
    b"scripts/pdfhub-stage-oci.py",
    b"scripts/pdfhub-stage-web-candidate.sh",
    b"scripts/pdfhub-web-build-deadline.py",
    b"scripts/pdfhub-web-discover.py",
    b"scripts/pdfhub-web-publisher-guard.py",
    b"scripts/tests/test_pdfhub_stage_runtime.py",
    b"scripts/tests/test_pdfhub_web_discover.py",
    b"scripts/tests/test_pdfhub_web_publisher_guard.py",
    b"scripts/validate-release-policy.py",
})


def verify_web_product_tooling(api_bridge, tooling, tree, git):
    require(all(isinstance(v,str) and re.fullmatch(r"[a-f0-9]{40}",v) and v!="0"*40
                for v in (api_bridge,tooling,tree)) and api_bridge!=tooling,
            "Invalid product Web bridge pins")
    require(git("rev-list","--parents","-n","1",tooling).split()==[tooling.encode(),api_bridge.encode()]
            and git("rev-parse",tooling+"^{tree}").strip()==tree.encode(),
            "Product Web bridge ancestry or full tree changed")
    rows=git("diff-tree","--no-commit-id","--raw","-r","-z",
             "--no-renames","--no-abbrev",api_bridge,tooling,"--").split(b"\0")
    require(rows[-1:]==[b""] and 3<=len(rows)<=2*len(_PRODUCT_TOOLING)+1
            and len(rows)%2==1,
            "Invalid product Web tooling delta")
    paths=set()
    for meta,path in zip(rows[0:-1:2],rows[1::2]):
        m=re.fullmatch(rb":(100644|000000) 100644 ([a-f0-9]{40}) ([a-f0-9]{40}) ([AM])",meta)
        require(path in _PRODUCT_TOOLING and path not in paths and m is not None
                and m[2]!=m[3] and m[3]!=b"0"*40
                and (m[4]==b"A" and m[1]==b"000000" and m[2]==b"0"*40
                     or m[4]==b"M" and m[1]==b"100644" and m[2]!=b"0"*40),
                "Unauthorized product Web tooling change")
        paths.add(path)


def _reviewed_web_bridge_kwargs():
    api_bridge=os.environ.get("PDFHUB_STAGE_API_BRIDGE")
    scope=os.environ.get("PDFHUB_STAGE_RELEASE_SCOPE")
    tooling=os.environ.get("PDFHUB_STAGE_PRODUCT_BRIDGE")
    tree=os.environ.get("PDFHUB_STAGE_PRODUCT_BRIDGE_TREE")
    if not any(v is not None for v in (scope,tooling,tree)):
        return dict(api_bridge=api_bridge)
    require(scope in ("reviewed-product-v1","reviewed-component-v2") and os.environ.get("PDFHUB_STAGE_STANDING_DIGEST"),
            "Protected product Web bridge only")
    def git(*args):
        root=Path(__file__).resolve().parents[1]
        raw=subprocess.run(["/usr/bin/git","--no-replace-objects",*args],cwd=root,
                           check=True,stdout=subprocess.PIPE,timeout=20).stdout
        require(len(raw)<=65536 and (raw or args[:2]==("merge-base","--is-ancestor")),"Invalid product Web Git evidence")
        return raw
    if scope=="reviewed-component-v2":
        require(all(isinstance(v,str) and re.fullmatch(r"[a-f0-9]{40}",v) and v!="0"*40 for v in (tooling,tree)), "Invalid component bridge pins")
        require(git("rev-parse",tooling+"^{tree}").strip()==tree.encode(), "Exact component bridge tree differs")
        return dict(api_bridge=api_bridge,component_bridge=tooling,component_git=git)
    verify_web_product_tooling(api_bridge,tooling,tree,git)
    return dict(api_bridge=api_bridge,product_bridge=tooling)


def verify_component_web_bridge(tip, candidate, git):
    """Separately pinned enrollment may advance source, never Web runtime."""
    require(all(isinstance(v,str) and re.fullmatch(r"[a-f0-9]{40}",v) and v!="0"*40 for v in (tip,candidate)), "Invalid component bridge source")
    git("merge-base","--is-ancestor",tip,candidate)
    old,new=(git("rev-parse",sha+":apps/web").strip() for sha in (tip,candidate))
    require(re.fullmatch(rb"[a-f0-9]{40}",old) and old==new, "Component bridge changes Web build context")


EXACT448_BRIDGE = "0d74d672248087e1d5a83e15348d98f0877a967c"


def exact448_pending_predecessor(output, raw_reservation, reservation, read, protected):
    """Read the enrolled historical predecessor, not an unsettled successor.

    Only the private recovery path may use this projection; it neither creates
    an attempt nor certifies a candidate. Ordinary tip traversal still requires
    all five signed candidate files. The receiver remains unchanged.
    """
    deadline = runpy.run_path(str(Path(__file__).with_name("pdfhub-web-build-deadline.py")))
    raw = deadline["protected_path"](deadline["EXACT448_FILE"])
    _, seal, window = deadline["exact448_window"](raw, os.environ, [], datetime.now(timezone.utc))
    require(os.environ.get("PDFHUB_BUILD_WINDOW_SEAL") == seal
            and output == Path(os.environ["PDFHUB_STAGE_OUTPUT_ROOT"])
            and output == Path(os.environ["HOME"])/"rcat-pdfhub-stage"/"output",
            "Exact recovery predecessor enrollment differs")
    expected = dict(kind="rcat.pdfhub.web.next-build.attempt.v1",
                    baseline=window["baseline"], bridge=window["bridge"],
                    source=window["source"], run_id=window["run_id"],
                    artifact_id=window["artifact_id"], wrapper_digest=window["wrapper_digest"],
                    deployment_authorized=False)
    require(reservation == expected
            and json.loads(raw_reservation,object_pairs_hook=deadline["unique"]) == expected
            and hashlib.sha256(raw_reservation).hexdigest() == window["attempt_sha256"],
            "Exact recovery original reservation differs")
    marker = output/("web-next-build-"+window["baseline"]+".exact448-recovery-attempt.json")
    candidates = [p for p in output.iterdir() if p.name.startswith("pdfhub-stage-web-"+window["source"][:12]+"-")]
    if not os.path.lexists(marker):
        require(not candidates, "Unreserved exact recovery candidate")
    else:
        record = dict(kind="rcat.pdfhub.web.exact448-recovery-attempt.v1",
                      original_attempt_sha256=window["attempt_sha256"], window_sha256=seal,
                      source=window["source"], deployment_authorized=False)
        require(read(marker)==json.dumps(record,sort_keys=True,separators=(",",":")).encode("ascii")
                and len(candidates)<=1, "Exact recovery reservation or candidate differs")
        for candidate in candidates:
            require(re.fullmatch("pdfhub-stage-web-"+window["source"][:12]+r"-[A-Za-z0-9]{6}",candidate.name),
                    "Invalid exact recovery candidate name")
            protected(candidate,True)


def published_predecessor(output, public_key, bridge, *, first_bridge=None, api_bridge=None, product_bridge=None, component_bridge=None, component_git=None):
    """Verify the builder's signed history up to the separately enrolled bridge.

    This is only publication provenance. The receiver has to establish the
    accepted runtime independently before it can consume a successor.
    """
    def protected(path, directory=False):
        st=path.lstat()
        require(path.is_absolute() and path.resolve(strict=True)==path and st.st_uid==os.getuid()
                and (stat.S_ISDIR(st.st_mode) and stat.S_IMODE(st.st_mode)==0o700 if directory
                     else stat.S_ISREG(st.st_mode) and st.st_nlink==1 and stat.S_IMODE(st.st_mode)==0o600),
                "Unsafe private Web history")
    def read(path):
        protected(path)
        require(0<path.stat().st_size<=16384,"Invalid Web history size")
        return path.read_bytes()

    anchor = first_bridge if bridge is None else bridge
    require(isinstance(anchor,str) and re.fullmatch(r"[0-9a-f]{40}",anchor) and anchor!="0"*40
            and public_key.is_file() and not public_key.is_symlink() and sha256_path(public_key)==WEB_SIGNER_KEY_SHA,
            "Web builder enrollment or signer differs")
    protected(output,True)
    api_base,api_tree,api_image,api_web_receipt=(API_WEB_SOURCE,API_REVIEWED_TREE,API_PREVIOUS_IMAGE,API_PREVIOUS_WEB_RECEIPT)
    def api_edge(tip, candidate):
        if not (api_bridge and candidate is not None and tip["source"]==api_base
                and candidate in (api_bridge,product_bridge)):
            return False
        require(tip["receipt_sha256"]==api_web_receipt and re.fullmatch(r"[0-9a-f]{40}",api_bridge),
                "API bridge Web predecessor differs")
        matches=[p for p in output.iterdir() if re.fullmatch(
            "pdfhub-stage-api-"+api_bridge[:12]+"-[A-Za-z0-9]{6,32}",p.name)]
        require(len(matches)==1,"Missing or ambiguous exact signed API publication")
        directory=matches[0]
        protected(directory,True)
        for name in ("api-replacement.json","api-replacement.sig","api.oci.tar"):
            protected(directory/name)
        value=json.loads(read(directory/"api-replacement.json"))
        verify_api_update(directory,public_key,source=api_bridge,tree=api_tree,
             run_id=value["signed_source_inputs_run_id"],artifact_id=value["source_artifact_id"],
             wrapper_digest=value["source_wrapper_digest"],baseline_api_image=api_image,
             baseline_web_receipt=api_web_receipt)
        return True
    def component_edge(tip, candidate):
        if component_bridge is None or candidate!=component_bridge:
            return False
        require(callable(component_git),"Missing independently pinned component bridge")
        verify_component_web_bridge(tip["source"],candidate,component_git)
        return True
    tip=web_anchor()
    seen={k:{v} for k,v in tip.items()}
    while tip["source"]!=bridge:
        if bridge is not None and bridge in (api_bridge,product_bridge) and api_edge(tip,bridge):
            return tip
        marker=output/("web-next-build-"+tip["source"]+".attempt.json")
        if not os.path.lexists(marker):
            if bridge is None:
                break
            # Verify separately enrolled component bridges only at the
            # terminal authenticated publication tip, never the initial anchor.
            if component_edge(tip,bridge):
                return tip
        raw_reservation=read(marker)
        reservation=json.loads(raw_reservation)
        if tip == web_anchor() and first_bridge is not None:
            require(reservation["bridge"] == first_bridge or component_edge(tip,reservation["bridge"]), "Unexpected first tooling bridge")
        source=reservation["source"]
        require(set(reservation)=={"kind","baseline","bridge","source","run_id","artifact_id",
                                   "wrapper_digest","deployment_authorized"}
                and type(reservation["artifact_id"]) is int and reservation["artifact_id"]>0
                and re.fullmatch(r"sha256:[a-f0-9]{64}",reservation["wrapper_digest"])
                and reservation["kind"]=="rcat.pdfhub.web.next-build.attempt.v1"
                and reservation["baseline"]==tip["source"] and reservation["deployment_authorized"] is False
                and re.fullmatch(r"[0-9a-f]{40}",source) and source not in seen["source"]
                and (tip==web_anchor() or reservation["bridge"]==tip["source"] or api_edge(tip,reservation["bridge"]) or component_edge(tip,reservation["bridge"])),
                "Broken Web build history")
        # A recovery of a specific signed source intentionally retains the
        # old one-use attempt. The explicitly requested bridge is before that
        # successor. Verify the exact root-bound recovery and return only its
        # already authenticated predecessor. Never do this for a generic tip.
        if (bridge == component_bridge == EXACT448_BRIDGE
                and tip["source"] == API_WEB_SOURCE
                and os.environ.get("PDFHUB_BUILD_WINDOW_SEAL")):
            require(reservation["bridge"] == bridge and component_edge(tip,bridge),
                    "Exact recovery component bridge differs")
            exact448_pending_predecessor(output,raw_reservation,reservation,read,protected)
            return tip
        candidates=[p for p in output.iterdir() if re.fullmatch(
            "pdfhub-stage-web-"+source[:12]+"-[A-Za-z0-9]{6,32}",p.name)]
        require(len(candidates)==1,"Unsettled Web build")
        directory=candidates[0]
        protected(directory,True)
        require(set(p.name for p in directory.iterdir())=={"web-next-admission.json","web-next-admission.sig",
                "web-replacement.json","web-replacement.sig","web.oci.tar"},"Incomplete Web publication")
        raw=read(directory/"web-next-admission.json")
        signature=directory/"web-next-admission.sig"
        read(signature)
        require(_verify_web_signature(raw, public_key, signature), "Web build binding signature differs")
        binding=json.loads(raw)
        receipt=hashlib.sha256(read(directory/"web-replacement.json")).hexdigest()
        extra = set()
        if "standing_digest" in binding:
            extra = {"standing_digest", "source_tree"}
            require(re.fullmatch(r"sha256:[0-9a-f]{64}",binding["standing_digest"])
                    and re.fullmatch(r"[a-f0-9]{40}",binding["source_tree"]), "Invalid standing binding")
        require(set(binding)==extra|{"kind","reservation","candidate","issued_at","expires_at",
                               "receipt_sha256","signature_sha256"}
                and binding["kind"]=="rcat.pdfhub.web.next-admission.v1" and binding["reservation"]==reservation
                and binding["candidate"]==directory.name and binding["receipt_sha256"]==receipt
                and binding["signature_sha256"]==hashlib.sha256(read(directory/"web-replacement.sig")).hexdigest(),
                "Signed Web publication differs")
        protected(directory/"web.oci.tar")
        signed=verify_web_update(directory,public_key,source,reservation["run_id"],next_pilot=True,predecessor=tip)
        tip=dict(source=source,receipt_sha256=receipt,manifest=signed["image"]["image_manifest_digest"],
                 run_id=reservation["run_id"])
        for key,value in tip.items():
            require(value not in seen[key],"Replayed Web publication")
            seen[key].add(value)
    return tip


def main(argv: list[str]) -> None:
    if len(argv) == 13 and argv[0] in ("api-recurring-receipt", "api-recurring-verify"):
        directory, key = Path(argv[1]), Path(argv[2])
        source, tree, run, artifact, wrapper, api, web, parent, prior_source, prior_receipt = argv[3:]
        fn = write_recurring_api_update if argv[0] == "api-recurring-receipt" else verify_recurring_api_update
        result = fn(directory, key, source=source, tree=tree, run_id=int(run), artifact_id=int(artifact),
                    wrapper_digest=wrapper, baseline_api_image=api, baseline_web_receipt=web,
                    source_parent=parent, baseline_api_source=prior_source, baseline_api_receipt=prior_receipt)
        print(json.dumps(result, sort_keys=True) if isinstance(result, dict) else result)
        return
    if len(argv) == 10 and argv[0] in ("api-update-receipt", "api-update-verify"):
        directory, key = Path(argv[1]), Path(argv[2])
        source, tree, run, artifact, wrapper, api, web = argv[3:]
        fn = write_api_update if argv[0] == "api-update-receipt" else verify_api_update
        result = fn(directory, key, source=source, tree=tree, run_id=int(run),
                    artifact_id=int(artifact), wrapper_digest=wrapper,
                    baseline_api_image=api, baseline_web_receipt=web)
        print(json.dumps(result, sort_keys=True) if isinstance(result, dict) else result)
        return
    if len(argv)==4 and argv[0]=="web-published-tip":
        print(published_predecessor(Path(argv[1]),Path(argv[2]),None,first_bridge=argv[3],**_reviewed_web_bridge_kwargs())["source"])
        return
    if len(argv)==4 and argv[0]=="web-published-predecessor":
        print(published_predecessor(Path(argv[1]),Path(argv[2]),argv[3],**_reviewed_web_bridge_kwargs())["source"])
        return
    if len(argv)==6 and argv[0] in ("web-next-receipt","web-next-verify"):
        directory,key=Path(argv[1]),Path(argv[2])
        prior=published_predecessor(directory.parent,key,argv[5],**_reviewed_web_bridge_kwargs())
        fn=write_web_update if argv[0]=="web-next-receipt" else verify_web_update
        result=fn(directory,key,argv[3],int(argv[4]),next_pilot=True,predecessor=prior)
        print(json.dumps(result,sort_keys=True) if isinstance(result,dict) else result)
        return
    if len(argv) == 5 and argv[0] == "web-next-receipt":
        print(write_web_update(Path(argv[1]), Path(argv[2]), argv[3], int(argv[4]), next_pilot=True))
    elif len(argv) == 5 and argv[0] == "web-next-verify":
        print(json.dumps(verify_web_update(Path(argv[1]), Path(argv[2]), argv[3], int(argv[4]), next_pilot=True), sort_keys=True))
    elif len(argv) == 5 and argv[0] == "web-update-receipt":
        print(write_web_update(Path(argv[1]), Path(argv[2]), argv[3], int(argv[4])))
    elif len(argv) == 5 and argv[0] == "web-update-verify":
        print(json.dumps(verify_web_update(Path(argv[1]), Path(argv[2]), argv[3], int(argv[4])), sort_keys=True))
    elif len(argv) == 3 and argv[0] == "web-receipt":
        print(write_web_replacement(Path(argv[1]), Path(argv[2])))
    elif len(argv) == 3 and argv[0] == "web-verify":
        print(json.dumps(verify_web_replacement(Path(argv[1]), Path(argv[2])), sort_keys=True))
    elif len(argv) == 3 and argv[0] == "inspect":
        print(json.dumps(inspect_archive(Path(argv[1]), argv[2]), sort_keys=True))
    elif len(argv) == 4 and argv[0] == "receipt":
        print(create_receipt(Path(argv[1]), argv[2], Path(argv[3])))
    elif len(argv) == 3 and argv[0] == "verify":
        verify_candidate(Path(argv[1]), Path(argv[2]))
    else:
        raise EvidenceError("Usage: inspect ARCHIVE SOURCE_SHA | receipt DIRECTORY SOURCE_SHA TRUSTED_PUBLIC_KEY | verify DIRECTORY TRUSTED_PUBLIC_KEY")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (EvidenceError, OSError, ValueError, KeyError, IndexError, tarfile.TarError,
            subprocess.SubprocessError) as exc:
        print("PDFHUB_SIGNED_STAGE_BLOCKED: " + str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
