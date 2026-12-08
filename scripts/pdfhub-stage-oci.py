#!/usr/bin/env python3
"""Private staging OCI archive provenance + operator signature verification.

No Docker calls, network, font exports, registry pushes, or Host mutations.
The images may contain institution-licensed fonts: NEVER upload OCI tar files.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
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


def web_update_receipt(directory: Path, public_key: Path, source: str, run_id: int, *, next_pilot=False) -> dict:
    require(type(next_pilot) is bool, "Explicit Web pilot mode required")
    base_image = NEXT_WEB_BASE_IMAGE if next_pilot else WEB_UPDATE_BASELINE_IMAGE
    base_receipt = NEXT_WEB_BASE_RECEIPT if next_pilot else WEB_UPDATE_BASELINE_RECEIPT
    require(type(source) is str and re.fullmatch(r"[0-9a-f]{40}", source) is not None
            and source not in (SOURCE_SHA, WEB_REPLACEMENT_SOURCE)
            and (not next_pilot or source != NEXT_WEB_BASE_SOURCE)
            and type(run_id) is int and run_id > 0, "Exact new reviewed Web source/run required")
    require(public_key.is_file() and not public_key.is_symlink()
            and sha256_path(public_key) == WEB_SIGNER_KEY_SHA, "Untrusted existing Web signer")
    observed = _inspect_approved_archive(directory / "web.oci.tar", source, approved_web_source=source)
    require(observed["image_manifest_digest"] not in (base_image, WEB_UPDATE_BASELINE_IMAGE, WEB_BASELINE_IMAGE),
            "Web baseline cannot be replayed")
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


def write_web_update(directory: Path, public_key: Path, source: str, run_id: int, *, next_pilot=False) -> Path:
    value = web_update_receipt(directory, public_key, source, run_id, next_pilot=next_pilot)
    path = directory / "web-replacement.json"
    with path.open("x", encoding="utf-8") as stream:
        path.chmod(0o600)
        stream.write(json.dumps(value, sort_keys=True, indent=2) + "\n")
    return path


def verify_web_update(directory: Path, public_key: Path, source: str, run_id: int, *, next_pilot=False) -> dict:
    receipt = directory / "web-replacement.json"
    signature = directory / "web-replacement.sig"
    require(all(p.is_file() and not p.is_symlink() for p in (receipt, signature, public_key)),
            "Missing regular Web update evidence")
    require(sha256_path(public_key) == WEB_SIGNER_KEY_SHA, "Untrusted existing Web signer")
    require(0 < receipt.stat().st_size <= 16384 and 0 < signature.stat().st_size <= 16384,
            "Invalid Web update receipt size")
    raw = receipt.read_bytes()
    verified = subprocess.run(
        ["openssl", "dgst", "-sha256", "-verify", str(public_key), "-signature", str(signature)],
        input=raw, capture_output=True, check=False, timeout=30)
    require(verified.returncode == 0 and b"Verified OK" in verified.stdout, "Web update signature verification FAIL")
    value = json.loads(raw)
    require(value == web_update_receipt(directory, public_key, source, run_id, next_pilot=next_pilot),
            "Web update signed receipt or archive differs")
    return value


def main(argv: list[str]) -> None:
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
