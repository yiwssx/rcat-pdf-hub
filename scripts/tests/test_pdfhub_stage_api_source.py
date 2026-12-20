"""Exact API source-publication verification, using no network or runtime."""
from pathlib import Path
import hashlib
import importlib.util
import tempfile
import unittest

from test_pdfhub_stage_api_oci import SOURCE, TREE, RUN, ARTIFACT, WRAPPER

path = Path(__file__).resolve().parents[1] / "pdfhub-stage-api-source.py"


def module():
    spec = importlib.util.spec_from_file_location("api_source", path)
    assert spec and spec.loader
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


class ApiSourceTests(unittest.TestCase):
    def test_run_and_artifact_exact(self):
        api = module()
        pin = dict(source=SOURCE, run_id=RUN, artifact_id=ARTIFACT, wrapper_digest=WRAPPER)
        repo = dict(id=1234, full_name="yiwssx/rcat-pdf-hub")
        run = dict(id=RUN, head_sha=SOURCE, head_branch="main", event="workflow_dispatch",
                   run_attempt=1, status="completed", conclusion="success",
                   path=".github/workflows/manual-signed-source-inputs.yml",
                   actor=dict(id=48784420), triggering_actor=dict(id=48784420),
                   repository=repo, head_repository=repo)
        artifact = dict(id=ARTIFACT, expired=False, name="pdfhub-source-inputs-"+SOURCE,
                        digest=WRAPPER, size_in_bytes=100,
                        workflow_run=dict(id=RUN, head_sha=SOURCE, head_branch="main", repository_id=1234))
        api.verify_publication(run, artifact, repository_id=1234, **pin)
        for changed in (dict(event="push"), dict(run_attempt=2), dict(conclusion="failure"),
                        dict(head_sha="f"*40), dict(actor={"id":1}),
                        dict(repository={"id":1}), dict(triggering_actor={"id":1})):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                api.verify_publication(run | changed, artifact, repository_id=1234, **pin)
        for changed in (dict(expired=True), dict(digest="sha256:"+"f"*64),
                        dict(id=ARTIFACT+1), dict(name="wrong"),
                        dict(workflow_run=artifact["workflow_run"]|{"repository_id":1})):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                api.verify_publication(run, artifact | changed, repository_id=1234, **pin)

    def test_signed_receipt_checks_api_inputs_and_not_web(self):
        api = module()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            context = root / "apps/api"
            context.mkdir(parents=True)
            for name in ("Dockerfile","requirements.lock"):
                (context/name).write_text(name)
            sha = lambda n: hashlib.sha256((context/n).read_bytes()).hexdigest()
            row = dict(name="api", build_context="apps/api",
                       dockerfile_sha256=sha("Dockerfile"),
                       dependency_or_font_manifest="apps/api/requirements.lock",
                       dependency_or_font_manifest_sha256=sha("requirements.lock"),
                       published_oci_digest=None, built_image_attested=False)
            receipt = dict(schema_version=1, kind="rcat.pdf-hub.git-source-build-input-receipt",
                           source_repository="yiwssx/rcat-pdf-hub", source_commit=SOURCE,
                           components=[row])
            api.verify_api_inputs(receipt, root, SOURCE)
            for changed in (dict(name="web"), dict(built_image_attested=True),
                            dict(dependency_or_font_manifest="apps/web/package-lock.json"),
                            dict(dockerfile_sha256="0"*64)):
                with self.subTest(changed=changed), self.assertRaises(ValueError):
                    api.verify_api_inputs(receipt | {"components":[row|changed]}, root, SOURCE)
            (context/"Dockerfile").write_text("changed")
            with self.assertRaises(ValueError):
                api.verify_api_inputs(receipt, root, SOURCE)
