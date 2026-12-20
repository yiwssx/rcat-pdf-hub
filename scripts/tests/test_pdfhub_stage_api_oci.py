"""API successor receipt tests reuse the existing OCI fixture and signer."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_pdfhub_stage_oci import fixture, stage, sign, signing_pair

SOURCE = "a" * 40
TREE = "b" * 40
RUN = 123
ARTIFACT = 456
WRAPPER = "sha256:" + "c" * 64
PREDECESSOR = "sha256:" + "d" * 64
WEB_RECEIPT = "e" * 64
PINS = dict(source=SOURCE, tree=TREE, run_id=RUN, artifact_id=ARTIFACT,
            wrapper_digest=WRAPPER, baseline_api_image=PREDECESSOR,
            baseline_web_receipt=WEB_RECEIPT)


class ApiReceiptTests(unittest.TestCase):
    def test_exact_signed_api_update_and_refusals(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            private, public = signing_pair(directory)
            fixture(directory / "api.oci.tar", source_sha=SOURCE)
            with patch.object(stage, "WEB_SIGNER_KEY_SHA", stage.sha256_path(public)):
                path = stage.write_api_update(directory, public, **PINS)
                sign(path, private)
                actual = stage.verify_api_update(directory, public, **PINS)
                self.assertEqual(actual["component"], "api")
                self.assertEqual(actual["source_tree"], TREE)
                self.assertEqual(actual["image"]["image_source_sha"], SOURCE)
                self.assertTrue(actual["staging_only"])
                for key, bad in (("source", "f"*40), ("tree", "f"*40),
                                 ("run_id", RUN+1), ("artifact_id", ARTIFACT+1),
                                 ("wrapper_digest", "sha256:"+"f"*64),
                                 ("baseline_api_image", "sha256:"+"f"*64),
                                 ("baseline_web_receipt", "f"*64)):
                    with self.subTest(key=key), self.assertRaises(stage.EvidenceError):
                        stage.verify_api_update(directory, public, **(PINS | {key:bad}))
                with self.assertRaises(FileExistsError):
                    stage.write_api_update(directory, public, **PINS)
                mutated = json.loads(path.read_bytes())
                mutated["production_unchanged"] = False
                path.write_text(json.dumps(mutated))
                with self.assertRaises(stage.EvidenceError):
                    stage.verify_api_update(directory, public, **PINS)
                # Even a signer cannot make production/other component admissible.
                sign(path, private)
                with self.assertRaises(stage.EvidenceError):
                    stage.verify_api_update(directory, public, **PINS)

    def test_wrong_signer_and_replay_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            private, public = signing_pair(directory)
            fixture(directory / "api.oci.tar", source_sha=SOURCE)
            with self.assertRaises(stage.EvidenceError):
                stage.write_api_update(directory, public, **PINS)
            with patch.object(stage, "WEB_SIGNER_KEY_SHA", stage.sha256_path(public)):
                with self.assertRaises(stage.EvidenceError):
                    stage.write_api_update(directory, public,
                        **(PINS | {"baseline_api_image":stage._inspect_approved_archive(
                            directory / "api.oci.tar", SOURCE, approved_web_source=SOURCE)["image_manifest_digest"]}))

    def test_archive_tamper_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            private, public = signing_pair(directory)
            archive = directory / "api.oci.tar"
            fixture(archive, source_sha=SOURCE)
            with patch.object(stage, "WEB_SIGNER_KEY_SHA", stage.sha256_path(public)):
                path = stage.write_api_update(directory, public, **PINS)
                sign(path, private)
                fixture(archive, source_sha=SOURCE, broken_layer=True)
                with self.assertRaises(stage.EvidenceError):
                    stage.verify_api_update(directory, public, **PINS)

    def test_signed_api_bridge_preserves_actual_web_tip(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            root.chmod(0o700)
            private,public=signing_pair(root)
            tip=dict(source=stage.API_WEB_SOURCE,manifest="sha256:"+"9"*64,
                     receipt_sha256=WEB_RECEIPT,run_id=789)
            directory=root/("pdfhub-stage-api-"+SOURCE[:12]+"-fixture")
            directory.mkdir(mode=0o700)
            fixture(directory/"api.oci.tar",source_sha=SOURCE)
            with patch.multiple(stage,WEB_SIGNER_KEY_SHA=stage.sha256_path(public),API_REVIEWED_TREE=TREE,
                                API_PREVIOUS_IMAGE=PREDECESSOR,API_PREVIOUS_WEB_RECEIPT=WEB_RECEIPT), \
                 patch.object(stage,"web_anchor",return_value=tip):
                path=stage.write_api_update(directory,public,**PINS)
                sign(path,private)
                for item in directory.iterdir(): item.chmod(0o600)
                self.assertEqual(stage.published_predecessor(root,public,SOURCE,api_bridge=SOURCE),tip)
                with self.assertRaises((stage.EvidenceError,OSError)):
                    stage.published_predecessor(root,public,SOURCE)
                (directory/"api-replacement.sig").write_bytes(b"bad signature")
                with self.assertRaises(stage.EvidenceError):
                    stage.published_predecessor(root,public,SOURCE,api_bridge=SOURCE)

    def test_v2_signature_covers_parent_and_accepted_api_identity(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        directory = Path(temp.name)
        private,public=signing_pair(directory)
        fixture(directory/"api.oci.tar",source_sha=SOURCE)
        pins=dict(PINS,source_parent="1"*40,baseline_api_source="2"*40,baseline_api_receipt="3"*64)
        with patch.object(stage,"WEB_SIGNER_KEY_SHA",stage.sha256_path(public)):
            record=stage.recurring_api_update_receipt(directory,public,**pins)
            args=[str(directory),str(public),PINS["source"],PINS["tree"],str(PINS["run_id"]),
                  str(PINS["artifact_id"]),PINS["wrapper_digest"],PINS["baseline_api_image"],
                  PINS["baseline_web_receipt"],pins["source_parent"],pins["baseline_api_source"],
                  pins["baseline_api_receipt"]]
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                stage.main(["api-recurring-receipt",*args])
            path=directory/"api-replacement.json"
            self.assertEqual(printed.getvalue().strip(),str(path))
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            with self.assertRaises(FileExistsError):
                stage.main(["api-recurring-receipt",*args])
            sign(path,private)
            with contextlib.redirect_stdout(io.StringIO()) as printed:
                stage.main(["api-recurring-verify",*args])
            self.assertEqual(json.loads(printed.getvalue()),record)
            self.assertEqual(stage.verify_recurring_api_update(directory,public,**pins),record)
            for field in ("source_parent","baseline_api_source","baseline_api_receipt"):
                with self.subTest(field=field),self.assertRaises(stage.EvidenceError):
                    stage.verify_recurring_api_update(directory,public,**(pins|{field:"4"*len(pins[field])}))
            with self.assertRaises(stage.EvidenceError):
                stage.verify_api_update(directory,public,**PINS)
