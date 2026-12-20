"""Owner push and legacy approvals are mutually exclusive admission lanes."""
import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location("source", Path(__file__).resolve().parents[1] / "pdfhub-stage-api-source.py")
source = importlib.util.module_from_spec(spec)
spec.loader.exec_module(source)


class ApiSource(unittest.TestCase):
    def setUp(self):
        self.pins = dict(source="1"*40, run_id=10, artifact_id=20, wrapper_digest="sha256:"+"2"*64)
        repo = dict(id=source.REPO_ID, full_name=source.REPO)
        self.run = dict(id=10, head_sha=self.pins["source"], head_branch="main", event="push",
                        run_attempt=1, status="completed", conclusion="success", path=source.WORKFLOW,
                        workflow_id=419776920, created_at="2026-12-20T10:05:00Z", repository=repo,
                        head_repository=repo, actor=dict(id=source.OWNER_ID), triggering_actor=dict(id=source.OWNER_ID))
        self.artifact = dict(id=20, expired=False, name="pdfhub-source-inputs-"+self.pins["source"],
                             digest=self.pins["wrapper_digest"], size_in_bytes=400,
                             workflow_run=dict(id=10, head_sha=self.pins["source"],
                                               head_branch="main", repository_id=source.REPO_ID))
        names = ("Verify separately enrolled API source publication", "Attest exact source archive bytes",
                 "Attest exact source build-input receipt bytes", "Keep independently verifiable source candidate")
        self.jobs = dict(total_count=1, jobs=[dict(run_id=10, head_sha=self.pins["source"],
                         name="Sign reviewed PDF Hub Git source and build-input receipt",
                         status="completed", conclusion="success",
                         steps=[dict(name=n, status="completed", conclusion="success") for n in names])])
        self.times = dict(issued="2026-12-20T10:00:00Z", expires="2026-12-21T10:00:00Z",
                          now="2026-12-20T10:06:00Z")

    def checked(self, run=None, artifact=None, jobs=None, times=None):
        return source.verify_recurring_publication(self.run if run is None else run,
            self.artifact if artifact is None else artifact, self.jobs if jobs is None else jobs,
            **(self.times if times is None else times), **self.pins)

    def test_valid_push_cannot_use_exact_path(self):
        self.checked()
        with self.assertRaises(ValueError):
            source.verify_publication(self.run, self.artifact, **self.pins)
        source.verify_publication(dict(self.run, event="workflow_dispatch"), self.artifact, **self.pins)

    def test_wrong_run_artifact_and_window(self):
        for field, value in (("event", "workflow_dispatch"), ("run_attempt", 2), ("workflow_id", 1),
                             ("created_at", "2026-12-20T09:59:59Z"), ("created_at", "2026-12-20T10:07:00Z")):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                self.checked(run=self.run | {field: value})
        with self.assertRaises(ValueError):
            self.checked(artifact=self.artifact | {"digest": "sha256:"+"3"*64})
        with self.assertRaises(ValueError):
            self.checked(times=self.times | {"now": self.times["expires"]})

    def test_missing_skipped_or_duplicate_signer_step(self):
        for change in ("skipped", "missing", "duplicate"):
            jobs = copy.deepcopy(self.jobs)
            steps = jobs["jobs"][0]["steps"]
            if change == "missing":
                steps.pop(0)
            elif change == "duplicate":
                steps.append(steps[0].copy())
            else:
                steps[0]["conclusion"] = "skipped"
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.checked(jobs=jobs)
