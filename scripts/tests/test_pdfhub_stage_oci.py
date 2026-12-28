"""Small synthetic OCI/SLSA fixtures; does not build images or access Docker."""
from __future__ import annotations

from contextlib import contextmanager, redirect_stdout
import hashlib
import importlib.util
import io
import json
import os
import runpy
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("pdfhub_stage_oci", ROOT / "scripts/pdfhub-stage-oci.py")
assert SPEC and SPEC.loader
stage = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(stage)


def as_json(value: dict) -> bytes:
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode()


def descriptor(blob: bytes) -> dict:
    return {"mediaType": "application/vnd.oci.image.manifest.v1+json",
            "digest": "sha256:" + hashlib.sha256(blob).hexdigest(), "size": len(blob)}


def fixture(path: Path, *, with_attest: bool = True, bad_subject: bool = False,
            wrong_label: bool = False, broken_layer: bool = False,
            predicate_type: str = stage.SLSA_TYPE, nested: bool = False,
            corrupt_index: bool = False, extra_image: bool = False,
            source_sha: str = stage.SOURCE_SHA, repeated_layer: bool = False,
            conflicting_layer: bool = False) -> None:
    blobs = {}

    def put(blob: bytes, media_type: str) -> dict:
        d = descriptor(blob)
        d["mediaType"] = media_type
        blobs[d["digest"].removeprefix("sha256:")] = blob
        return d

    config = put(as_json({"config": {"Labels": {
        "org.opencontainers.image.revision": "bad" if wrong_label else source_sha,
        "org.opencontainers.image.source": stage.SOURCE_REPO,
    }}}), "application/vnd.oci.image.config.v1+json")
    layer = put(b"valid-image-layer-bytes", "application/vnd.oci.image.layer.v1.tar+gzip")
    layers = [layer]
    if repeated_layer:
        layers.append(dict(layer))
    if conflicting_layer:
        layers.append({**layer, "size": layer["size"] + 1})
    manifest = put(as_json({"schemaVersion": 2, "config": config, "layers": layers}),
                   "application/vnd.oci.image.manifest.v1+json")
    manifest["platform"] = {"os": "linux", "architecture": "amd64"}
    descriptors = [manifest]
    if with_attest:
        slsa = put(as_json({
            "_type": "https://in-toto.io/Statement/v1",
            "predicateType": predicate_type,
            "subject": [{"name": "_", "digest": {
                "sha256": "0" * 64 if bad_subject else manifest["digest"].removeprefix("sha256:")
            }}],
            "predicate": {"buildDefinition": {"buildType": "https://mobyproject.org/buildkit@v1"}},
        }), "application/vnd.in-toto+json")
        attconfig = put(b"{}", "application/vnd.oci.empty.v1+json")
        attest = put(as_json({"schemaVersion": 2, "config": attconfig, "layers": [slsa],
                              "subject": {"digest": manifest["digest"]}}),
                     "application/vnd.oci.image.manifest.v1+json")
        attest["platform"] = {"os": "unknown", "architecture": "unknown"}
        attest["annotations"] = {
            "vnd.docker.reference.type": "attestation-manifest",
            "vnd.docker.reference.digest": manifest["digest"],
        }
        descriptors.append(attest)
    if extra_image:
        descriptors.append(manifest)
    if nested:
        wrapper = put(as_json({"schemaVersion": 2, "manifests": descriptors}),
                      "application/vnd.oci.image.index.v1+json")
        descriptors = [wrapper]
        if corrupt_index:
            blobs[wrapper["digest"].removeprefix("sha256:")] = b"x" * wrapper["size"]
    with tarfile.open(path, "w") as tf:
        objects = {"index.json": as_json({"schemaVersion": 2, "manifests": descriptors}),
                   "oci-layout": b'{"imageLayoutVersion":"1.0.0"}'}
        objects.update({"blobs/sha256/" + key: value for key, value in blobs.items()})
        if broken_layer:
            objects["blobs/sha256/" + layer["digest"].removeprefix("sha256:")] = b"bad!"
        for name, value in objects.items():
            member = tarfile.TarInfo(name)
            member.size = len(value)
            tf.addfile(member, io.BytesIO(value))


def sign(path, private):
    subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(private),
                    "-out", str(path.with_suffix(".sig")), str(path)], check=True, capture_output=True)


def signing_pair(root):
    private, public = root/"test.pem", root/"public.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
                    "-out", str(private)], capture_output=True, check=True)
    subprocess.run(["openssl", "pkey", "-in", str(private), "-pubout", "-out", str(public)],
                   capture_output=True, check=True)
    return private, public


def signed_successor(oci, root, private, key, tip, reservation, **scope):
    source = reservation["source"]
    directory = root/("pdfhub-stage-web-"+source[:12]+"-fixture")
    directory.mkdir(mode=0o700)
    fixture(directory/"web.oci.tar", source_sha=source)
    receipt = oci.write_web_update(directory, key, source, reservation["run_id"], next_pilot=True, predecessor=tip)
    sign(receipt, private)
    binding = dict(kind="rcat.pdfhub.web.next-admission.v1", reservation=reservation, candidate=directory.name,
                   receipt_sha256=oci.sha256_path(receipt), signature_sha256=oci.sha256_path(receipt.with_suffix(".sig")),
                   **scope)
    path = directory/"web-next-admission.json"
    path.write_bytes(as_json(binding))
    sign(path, private)
    for file in directory.iterdir():
        file.chmod(0o600)
    return directory, binding


@contextmanager
def historical_custody(root, runtime):
    """Recreate the old wire format independently of fresh admission, entirely offline."""
    oci = runtime.oci
    private, public = signing_pair(root)
    intake = root/"intake"
    old = intake/"pdfhub-web-92fc7f968cad-7at8tqq7"/"web-replacement.json"
    old.parent.mkdir(parents=True)
    old.write_bytes(as_json({"image": {"image_manifest_digest": oci.WEB_UPDATE_BASELINE_IMAGE}}))
    pending = intake/"pending-v1"
    pending.mkdir()
    directory = pending/"historical"
    directory.mkdir()
    archive = directory/"web.oci.tar"
    source = oci.NEXT_WEB_BASE_SOURCE
    fixture(archive, source_sha=source)
    image = oci._inspect_approved_archive(archive, source, approved_web_source=source)
    receipt = directory/"web-replacement.json"
    receipt.write_bytes(as_json(dict(
        schema_version=1, kind="rcat.pdfhub.private-staging-web-update", source_repository=oci.SOURCE_REPO,
        reviewed_source_sha=source, signed_source_inputs_run_id=47978806387,
        baseline_receipt_sha256=oci.sha256_path(old), baseline_web_image_id=oci.WEB_UPDATE_BASELINE_IMAGE,
        operator_public_key_sha256=oci.sha256_path(public), component="web", image=image,
        staging_only=True, production_unchanged=True)))
    sign(receipt, private)
    custody = directory.rename(pending/oci.sha256_path(receipt))
    for name, manifest in (("replacement", oci.WEB_UPDATE_BASELINE_IMAGE), ("update", image["image_manifest_digest"])):
        (root/f"stage-web-{name}.json").write_bytes(as_json({"services": {"web": {"image": manifest}}}))
    def local(path):
        prefix = Path("/var/lib/rcat-pdfhub-stage-intake")
        return intake/Path(path).relative_to(prefix) if Path(path).is_relative_to(prefix) else Path(path)
    with patch.multiple(oci, NEXT_WEB_BASE_IMAGE=image["image_manifest_digest"], NEXT_WEB_BASE_RECEIPT=custody.name,
                        WEB_UPDATE_BASELINE_RECEIPT=oci.sha256_path(old), WEB_SIGNER_KEY_SHA=oci.sha256_path(public)), \
         patch.multiple(runtime, STAGE_ROOT=root, STAGE_KEY=public, Path=local):
        yield custody, public, private


class StagingOciTests(unittest.TestCase):
    def test_complete_oci_image_and_buildkit_in_toto_provenance_pass(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "api.oci.tar"
            fixture(path)
            record = stage.inspect_archive(path)
            self.assertEqual(record["image_source_sha"], stage.SOURCE_SHA)
            self.assertTrue(record["buildkit_slsa_v1_blob_digest"].startswith("sha256:"))
            self.assertFalse(record["registry_published"])
            self.assertFalse(record["production_deployed"])

    def test_buildkit_nested_index_binds_image_and_attestation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "api.oci.tar"
            fixture(path, nested=True)
            record = stage.inspect_archive(path)
            self.assertEqual(record["image_source_sha"], stage.SOURCE_SHA)
            self.assertEqual(record["image_platform"], "linux/amd64")

    def test_nested_index_digest_tamper_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "api.oci.tar"
            fixture(path, nested=True, corrupt_index=True)
            with self.assertRaisesRegex(stage.EvidenceError, "SHA-256 mismatch"):
                stage.inspect_archive(path)

    def test_nested_index_extra_image_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "api.oci.tar"
            fixture(path, nested=True, extra_image=True)
            with self.assertRaisesRegex(stage.EvidenceError, "exactly one"):
                stage.inspect_archive(path)

    def test_nested_index_wrong_subject_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "api.oci.tar"
            fixture(path, nested=True, bad_subject=True)
            with self.assertRaisesRegex(stage.EvidenceError, "does not bind"):
                stage.inspect_archive(path)

    def test_absent_attestation_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "web.oci.tar"
            fixture(path, with_attest=False)
            with self.assertRaisesRegex(stage.EvidenceError, "attestation"):
                stage.inspect_archive(path)

    def test_builder_requests_the_verifier_required_slsa_v1(self):
        script = (ROOT / "scripts/pdfhub-stage-signed-candidate.sh").read_text()
        self.assertIn("--provenance=mode=max,version=v1", script)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "api.oci.tar"
            fixture(path, predicate_type="https://slsa.dev/provenance/v0.2")
            with self.assertRaisesRegex(stage.EvidenceError, "SLSA v1"):
                stage.inspect_archive(path)

    def test_wrong_slsa_subject_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "gotenberg.oci.tar"
            fixture(path, bad_subject=True)
            with self.assertRaisesRegex(stage.EvidenceError, "does not bind"):
                stage.inspect_archive(path)

    def test_wrong_source_revision_label_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "api.oci.tar"
            fixture(path, wrong_label=True)
            with self.assertRaisesRegex(stage.EvidenceError, "revision label"):
                stage.inspect_archive(path)

    def test_corrupt_layer_fails_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "api.oci.tar"
            fixture(path, broken_layer=True)
            with self.assertRaisesRegex(stage.EvidenceError, "size|SHA-256 mismatch"):
                stage.inspect_archive(path)

    def test_wrong_source_sha_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "api.oci.tar"
            fixture(path)
            with self.assertRaisesRegex(stage.EvidenceError, "Unapproved source"):
                stage.inspect_archive(path, "f" * 40)

    def test_web_replacement_keeps_original_three_image_policy(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "web.oci.tar"
            fixture(path, source_sha=stage.WEB_REPLACEMENT_SOURCE)
            with self.assertRaisesRegex(stage.EvidenceError, "Unapproved source"):
                stage.inspect_archive(path, stage.WEB_REPLACEMENT_SOURCE)
            with self.assertRaisesRegex(stage.EvidenceError, "revision label"):
                stage.inspect_archive(path)
            self.assertEqual(stage._inspect_approved_archive(path, stage.WEB_REPLACEMENT_SOURCE)
                             ["image_source_sha"], stage.WEB_REPLACEMENT_SOURCE)

    def test_web_replacement_exact_operator_signature_and_baseline_binding(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            priv, pub = root / "private.pem", root / "public.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "RSA",
                            "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(priv)],
                           capture_output=True, check=True)
            subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)],
                           capture_output=True, check=True)
            fixture(root / "web.oci.tar", source_sha=stage.WEB_REPLACEMENT_SOURCE)
            with self.assertRaisesRegex(stage.EvidenceError, "Untrusted"):
                stage.write_web_replacement(root, pub)
            with patch.object(stage, "WEB_SIGNER_KEY_SHA", stage.sha256_path(pub)):
                path = stage.write_web_replacement(root, pub)
                sig = root / "web-replacement.sig"
                def sign():
                    subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(priv),
                                    "-out", str(sig), str(path)], check=True, capture_output=True)
                sign()
                value = stage.verify_web_replacement(root, pub)
                self.assertEqual(value["component"], "web")
                self.assertEqual(value["baseline_receipt_sha256"], stage.WEB_BASELINE_RECEIPT)
                self.assertEqual(value["signed_source_inputs_run_id"], stage.WEB_REPLACEMENT_RUN)
                with self.assertRaises(FileExistsError):
                    stage.write_web_replacement(root, pub)
                value["baseline_web_image_id"] = "sha256:" + "0" * 64
                path.write_text(json.dumps(value))
                sign()
                with self.assertRaisesRegex(stage.EvidenceError, "differs"):
                    stage.verify_web_replacement(root, pub)
                path.write_text("{}")
                with self.assertRaisesRegex(stage.EvidenceError, "signature"):
                    stage.verify_web_replacement(root, pub)

    def test_signed_web_builder_predecessor_chain(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            private, key = signing_pair(root)
            tip = stage.web_anchor()
            bridge = "e"*40
            with patch.object(stage, "WEB_SIGNER_KEY_SHA", stage.sha256_path(key)):
                for i, c in enumerate("ab", 1):
                    source = c*40
                    marker = root/("web-next-build-"+tip["source"]+".attempt.json")
                    reservation = dict(kind="rcat.pdfhub.web.next-build.attempt.v1", baseline=tip["source"],
                                       source=source, run_id=i, bridge=bridge if i == 1 else tip["source"],
                                       deployment_authorized=False, artifact_id=200+i, wrapper_digest="sha256:"+"d"*64)
                    marker.write_bytes(as_json(reservation))
                    marker.chmod(0o600)
                    with self.assertRaises(stage.EvidenceError):
                        stage.published_predecessor(root, key, source)
                    directory, binding = signed_successor(stage, root, private, key, tip, reservation,
                                                         issued_at="2026-12-09T00:00:00Z",
                                                         expires_at="2026-12-10T00:00:00Z")
                    tip = stage.published_predecessor(root, key, source)
                    self.assertEqual(tip["source"], source)
                    self.assertEqual(tip["receipt_sha256"], binding["receipt_sha256"])
                    self.assertEqual(stage.published_predecessor(root, key, None, first_bridge=bridge), tip)
                    with self.assertRaises(stage.EvidenceError):
                        stage.published_predecessor(root, key, None, first_bridge="f"*40)
                sig = directory/"web-next-admission.sig"
                sig.write_bytes(sig.read_bytes()+b"extra")
                with self.assertRaisesRegex(stage.EvidenceError, "binding signature"):
                    stage.published_predecessor(root, key, source)


    def test_component_bridge_checks_latest_signed_web_tip(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            private, key = signing_pair(root)
            anchor = stage.web_anchor()
            source = "a"*40
            old_bridge = "e"*40
            new_bridge = "f"*40
            marker = root/("web-next-build-"+anchor["source"]+".attempt.json")
            reservation = dict(kind="rcat.pdfhub.web.next-build.attempt.v1", baseline=anchor["source"],
                               source=source, run_id=1, bridge=old_bridge, deployment_authorized=False,
                               artifact_id=201, wrapper_digest="sha256:"+"d"*64)
            marker.write_bytes(as_json(reservation))
            marker.chmod(0o600)
            with patch.object(stage, "WEB_SIGNER_KEY_SHA", stage.sha256_path(key)):
                directory, binding = signed_successor(stage, root, private, key, anchor, reservation,
                                                        issued_at="2026-12-09T00:00:00Z",
                                                        expires_at="2026-12-10T00:00:00Z")
            def git(*args):
                if args[:2] == ("merge-base", "--is-ancestor"):
                    return b""
                if args[0] == "rev-parse":
                    return (b"1"*40 if args[1] == anchor["source"]+":apps/web" else b"2"*40)+b"\n"
                raise AssertionError(args)
            with patch.object(stage, "WEB_SIGNER_KEY_SHA", stage.sha256_path(key)):
                tip = stage.published_predecessor(root, key, None, first_bridge=old_bridge)
                self.assertEqual(tip["source"], source)
                result = stage.published_predecessor(root, key, new_bridge,
                       component_bridge=new_bridge, component_git=git)
                self.assertEqual(result, tip)
                def changed(*args):
                    if args == ("rev-parse", new_bridge+":apps/web"):
                        return b"3"*40
                    return git(*args)
                with self.assertRaisesRegex(stage.EvidenceError,"Component bridge changes Web build context"):
                    stage.published_predecessor(root, key, new_bridge,
                         component_bridge=new_bridge, component_git=changed)
                sig = directory/"web-next-admission.sig"
                sig.write_bytes(sig.read_bytes()+b"extra")
                with self.assertRaisesRegex(stage.EvidenceError, "binding signature"):
                    stage.published_predecessor(root, key, new_bridge,
                         component_bridge=new_bridge, component_git=git)
                marker.unlink()
                with self.assertRaisesRegex(stage.EvidenceError,"Component bridge changes Web build context"):
                    stage.published_predecessor(root, key, new_bridge,
                         component_bridge=new_bridge, component_git=git)

    def test_exact448_pending_bridge_only_with_root_window_and_real_signed_history(self):
        deadline = runpy.run_path(str(ROOT/"scripts/pdfhub-web-build-deadline.py"))
        bridge, source, baseline = (deadline["EXACT448_BRIDGE"],deadline["EXACT448_SOURCE"],deadline["EXACT448_BASELINE"])
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            root=home/"rcat-pdfhub-stage"/"output"
            root.mkdir(parents=True,mode=0o700)
            private,key=signing_pair(root)
            anchor=stage.web_anchor()
            first=dict(kind="rcat.pdfhub.web.next-build.attempt.v1",baseline=anchor["source"],
                       source=baseline,run_id=1,bridge="e"*40,artifact_id=2,
                       wrapper_digest="sha256:"+"d"*64,deployment_authorized=False)
            def write_record(path,value):
                path.write_bytes(as_json(value));path.chmod(0o600)
            original=root/("web-next-build-"+baseline+".attempt.json")
            marker=root/("web-next-build-"+baseline+".exact448-recovery-attempt.json")
            reservation=dict(kind="rcat.pdfhub.web.next-build.attempt.v1",baseline=baseline,
                    bridge=bridge,source=source,run_id=deadline["EXACT448_PINS"][1],
                    artifact_id=deadline["EXACT448_PINS"][2],wrapper_digest=deadline["EXACT448_PINS"][3],
                    deployment_authorized=False)
            write_record(root/("web-next-build-"+anchor["source"]+".attempt.json"),first)
            write_record(original,reservation)
            raw=as_json(dict(kind="rcat.pdfhub.web.exact448-recovery.v1",repository_id=1343419944,
                    baseline=baseline,bridge=bridge,source=source,tree=deadline["EXACT448_TREE"],
                    run_id=reservation["run_id"],artifact_id=reservation["artifact_id"],
                    wrapper_digest=reservation["wrapper_digest"],standing_digest=deadline["EXACT448_STANDING"],
                    attempt_sha256=hashlib.sha256(original.read_bytes()).hexdigest(),
                    prior_engine=deadline["EXACT448_ENGINE"],issued_at="2026-12-28T01:00:00Z",
                    expires_at="2026-12-28T03:00:00Z"))
            seal=hashlib.sha256(raw).hexdigest()
            env=dict(HOME=str(home),PDFHUB_STAGE_OUTPUT_ROOT=str(root),PDFHUB_BUILD_WINDOW_SEAL=seal,
                     PDFHUB_STAGE_RELEASE_SCOPE="reviewed-component-v2",PDFHUB_STAGE_PRODUCT_BRIDGE=bridge,
                     PDFHUB_STAGE_PRODUCT_BRIDGE_TREE=deadline["EXACT448_BRIDGE_TREE"],
                     PDFHUB_STAGE_STANDING_DIGEST=deadline["EXACT448_STANDING"],
                     PDFHUB_STAGE_PILOT_ISSUED_AT="2026-12-19T01:00:32Z",
                     PDFHUB_STAGE_PILOT_EXPIRES_AT="2027-01-18T01:00:32Z")
            def git(*args):
                if args[:2]==("merge-base","--is-ancestor"):
                    self.assertEqual(args[2:],(baseline,bridge));return b""
                if args[0]=="rev-parse":return b"2"*40+b"\n"
                raise AssertionError(args)
            kwargs=dict(component_bridge=bridge,component_git=git)
            reviewed={**deadline,"protected_path":lambda _:raw,
                "exact448_window":lambda r,e,p,_:deadline["exact448_window"](r,e,p,deadline["time"]("2026-12-28T01:30:00Z"))}
            with patch.object(stage,"WEB_SIGNER_KEY_SHA",stage.sha256_path(key)), \
                    patch.dict(os.environ,env,clear=True),patch.object(stage.runpy,"run_path",return_value=reviewed):
                history,_=signed_successor(stage,root,private,key,anchor,first,
                        issued_at="2026-12-09T00:00:00Z",expires_at="2026-12-10T00:00:00Z")
                with patch.object(stage,"_reviewed_web_bridge_kwargs",return_value=kwargs),redirect_stdout(io.StringIO()) as stream:
                    stage.main(["web-published-predecessor",str(root),str(key),bridge])
                self.assertEqual(stream.getvalue().strip(),baseline)
                self.assertEqual(stage.published_predecessor(root,key,bridge,**kwargs)["source"],baseline)
                with self.assertRaisesRegex(stage.EvidenceError,"Unsettled Web build"):
                    stage.published_predecessor(root,key,None,first_bridge=first["bridge"],**kwargs)
                with patch.dict(os.environ,{"PDFHUB_BUILD_WINDOW_SEAL":""}):
                    with self.assertRaisesRegex(stage.EvidenceError,"Unsettled Web build"):
                        stage.published_predecessor(root,key,bridge,**kwargs)
                with patch.dict(os.environ,{"PDFHUB_BUILD_WINDOW_SEAL":"bad"}):
                    with self.assertRaisesRegex(stage.EvidenceError,"enrollment differs"):
                        stage.published_predecessor(root,key,bridge,**kwargs)
                exact=original.read_bytes()
                original.write_bytes(exact+b" ")
                with self.assertRaisesRegex(stage.EvidenceError,"original reservation differs"):
                    stage.published_predecessor(root,key,bridge,**kwargs)
                original.write_bytes(exact)
                candidate=root/("pdfhub-stage-web-"+source[:12]+"-Abc123")
                candidate.mkdir(mode=0o700)
                with self.assertRaisesRegex(stage.EvidenceError,"Unreserved"):
                    stage.published_predecessor(root,key,bridge,**kwargs)
                write_record(marker,dict(kind="rcat.pdfhub.web.exact448-recovery-attempt.v1",
                    original_attempt_sha256=hashlib.sha256(exact).hexdigest(),window_sha256=seal,
                    source=source,deployment_authorized=False))
                self.assertEqual(stage.published_predecessor(root,key,bridge,**kwargs)["source"],baseline)
                with self.assertRaisesRegex(stage.EvidenceError,"Incomplete Web publication"):
                    stage.published_predecessor(root,key,None,first_bridge=first["bridge"],**kwargs)
                marker.write_bytes(b"{}")
                with self.assertRaisesRegex(stage.EvidenceError,"reservation or candidate differs"):
                    stage.published_predecessor(root,key,bridge,**kwargs)
                self.assertEqual(original.read_bytes(),exact)
                (history/"web-next-admission.sig").write_bytes(b"invalid")
                with self.assertRaisesRegex(stage.EvidenceError,"binding signature"):
                    stage.published_predecessor(root,key,bridge,**kwargs)

    def test_healthy_web_update_requires_exact_source_run_and_baseline_signature(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            priv, pub = root / "private.pem", root / "public.pem"
            subprocess.run(["openssl", "genpkey", "-algorithm", "RSA",
                            "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(priv)],
                           capture_output=True, check=True)
            subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)],
                           capture_output=True, check=True)
            source = "a" * 40
            fixture(root / "web.oci.tar", source_sha=source)
            with patch.object(stage, "WEB_SIGNER_KEY_SHA", stage.sha256_path(pub)):
                path = stage.write_web_update(root, pub, source, 123)
                sig = root / "web-replacement.sig"
                def sign():
                    subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(priv),
                                    "-out", str(sig), str(path)], check=True, capture_output=True)
                sign()
                value = stage.verify_web_update(root, pub, source, 123)
                self.assertEqual(value["baseline_web_image_id"], stage.WEB_UPDATE_BASELINE_IMAGE)
                self.assertEqual(value["baseline_receipt_sha256"], stage.WEB_UPDATE_BASELINE_RECEIPT)
                self.assertEqual(value["kind"], "rcat.pdfhub.private-staging-web-update")
                with self.assertRaises(stage.EvidenceError):
                    stage.verify_web_update(root, pub, source, 123, next_pilot=True)
                next_value = stage.web_update_receipt(root, pub, source, 123, next_pilot=True)
                self.assertEqual(next_value["baseline_web_image_id"], stage.NEXT_WEB_BASE_IMAGE)
                self.assertEqual(next_value["baseline_receipt_sha256"], stage.NEXT_WEB_BASE_RECEIPT)
                with self.assertRaises(stage.EvidenceError):
                    stage.web_update_receipt(root, pub, stage.NEXT_WEB_BASE_SOURCE, 123, next_pilot=True)
                path.write_text(json.dumps(next_value)); sign()
                self.assertEqual(stage.verify_web_update(root, pub, source, 123, next_pilot=True), next_value)
                with self.assertRaises(stage.EvidenceError):
                    stage.verify_web_update(root, pub, source, 123)
                path.write_text(json.dumps(value)); sign()
                with self.assertRaises(stage.EvidenceError):
                    stage.verify_web_update(root, pub, source, 124)
                with self.assertRaises(stage.EvidenceError):
                    stage.verify_web_update(root, pub, "b" * 40, 123)
                with self.assertRaises(stage.EvidenceError):
                    stage.verify_web_replacement(root, pub)
                with self.assertRaises(stage.EvidenceError):
                    stage.inspect_archive(root / "web.oci.tar", source)
                value["baseline_web_image_id"] = "sha256:" + "0" * 64
                path.write_text(json.dumps(value))
                sign()
                with self.assertRaisesRegex(stage.EvidenceError, "differs"):
                    stage.verify_web_update(root, pub, source, 123)

    def test_operator_detached_signature_and_tamper(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            priv = root / "signing.pem"
            pub = root / "signing.pub"
            subprocess.run(["openssl", "genpkey", "-algorithm", "RSA",
                            "-pkeyopt", "rsa_keygen_bits:2048", "-out", str(priv)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            subprocess.run(["openssl", "pkey", "-in", str(priv), "-pubout", "-out", str(pub)],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
            for name in stage.COMPONENTS:
                path = root / f"{name}.oci.tar"
                fixture(path)
                (root / f"{name}.metadata.json").write_text(
                    json.dumps(stage.inspect_archive(path)), encoding="utf-8"
                )
            receipt = stage.create_receipt(root, stage.SOURCE_SHA, pub)
            subprocess.run(["openssl", "dgst", "-sha256", "-sign", str(priv),
                            "-out", str(root / "candidate.sig"), str(receipt)], check=True)
            with patch("builtins.print"):
                stage.verify_candidate(root, pub)
            self.assertEqual(root.joinpath("candidate.json").stat().st_mode & 0o777, 0o600)
            receipt.write_bytes(receipt.read_bytes() + b"tamper\n")
            with self.assertRaisesRegex(stage.EvidenceError, "signature"):
                stage.verify_candidate(root, pub)


if __name__ == "__main__":
    unittest.main()
