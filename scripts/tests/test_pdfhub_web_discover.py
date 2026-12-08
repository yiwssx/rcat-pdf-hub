import importlib.util
from datetime import datetime, timezone
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location("discover",Path(__file__).resolve().parents[1]/"pdfhub-web-discover.py")
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
BASE, SOURCE = "1"*40,"2"*40
NOW=datetime(2026,12,8,12,tzinfo=timezone.utc)
START,END="2026-12-08T00:00:00Z","2026-12-09T00:00:00Z"


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.owner={"id":m.OWNER_ID,"login":"yiwssx"}
        self.repo={"id":m.REPOSITORY_ID,"full_name":m.REPO}
        self.head=SOURCE
        self.jobs={}
        self.runs={}
        for n,wf,names,steps in (
            (1,m.PUBLISHER,["Sign reviewed PDF Hub Git source and build-input receipt"],
             ["Verify one separately enrolled Web source publication","Attest exact source archive bytes",
              "Attest exact source build-input receipt bytes","Keep independently verifiable source candidate"]),
            (2,m.LEAN,["ci/required"],["Build and smoke-test changed frontend once"]),
            (3,m.CODEQL,["CodeQL (javascript-typescript)","CodeQL (python)"],["Analyze"])):
            self.runs[wf]=dict(id=n,workflow_id=wf,head_sha=SOURCE,head_branch="main",
                event="push",run_attempt=1,repository=self.repo,head_repository=self.repo,
                actor=self.owner,triggering_actor=self.owner,created_at="2026-12-08T10:00:00Z",
                status="completed",conclusion="success")
            self.jobs[n]=[dict(id=n*10+i,run_id=n,head_sha=SOURCE,name=name,
                status="completed",conclusion="success",steps=[dict(name=s,conclusion="success") for s in steps])
                for i,name in enumerate(names)]
        self.artifact=dict(id=4,name="pdfhub-source-inputs-"+SOURCE,digest="sha256:"+"3"*64,
            expired=False,size_in_bytes=123,workflow_run=dict(id=1,head_sha=SOURCE,head_branch="main",
                repository_id=m.REPOSITORY_ID,head_repository_id=m.REPOSITORY_ID))
    def api(self,endpoint):
        if endpoint=="user": return self.owner
        if endpoint=="repos/"+m.REPO: return self.repo
        if endpoint.endswith("/git/ref/heads/main"):
            return dict(ref="refs/heads/main",object=dict(type="commit",sha=self.head))
        for wf,row in self.runs.items():
            if f"/workflows/{wf}/runs?" in endpoint:
                return dict(total_count=1,workflow_runs=[row])
        for run,jobs in self.jobs.items():
            if f"/runs/{run}/jobs?" in endpoint:
                return dict(total_count=len(jobs),jobs=jobs)
        if "/runs/1/artifacts?" in endpoint:
            return dict(total_count=1,artifacts=[self.artifact])
        raise AssertionError(endpoint)
    def git(self,*args):
        if args[0]=="rev-list": return f"{SOURCE} {BASE}\n".encode()
        if args[0]=="merge-base": return b""
        if args[0]=="diff": return b"M\0"+m.guard.PATH+b"\0"
        if args[0]=="ls-tree": return b"100644 blob "+b"4"*40+b"\t"+m.guard.PATH+b"\n"
        if args[0]=="show": return b"  --radius-lg: 22px;\n" if args[1].startswith(BASE) else b"  --radius-lg: 20px;\n"
        raise AssertionError(args)
    def check(self):
        return m.discover(self.api,self.git,BASE,START,END,lambda:NOW)
    def test_exact_source_ci_and_publication(self):
        self.assertEqual(self.check(),dict(source=SOURCE,run_id=1,artifact_id=4,
            wrapper_digest=self.artifact["digest"],lean_run_id=2,codeql_run_id=3,execution_authorized=False))
    def test_wait(self):
        self.head=BASE
        self.assertIsNone(self.check())
        self.head=SOURCE
        self.runs[m.PUBLISHER]["status"]="in_progress"
        self.assertIsNone(self.check())
    def test_skipped_smoke_or_signer_refused(self):
        for n in (1,2,3):
            step=self.jobs[n][0]["steps"][0]
            step["conclusion"]="skipped"
            with self.assertRaises(ValueError): self.check()
            step["conclusion"]="success"
    def test_wrong_run_owner_or_artifact_refused(self):
        self.runs[m.PUBLISHER]["run_attempt"]=2
        with self.assertRaises(ValueError): self.check()
        self.runs[m.PUBLISHER]["run_attempt"]=1
        self.artifact["workflow_run"]["head_sha"]=BASE
        with self.assertRaises(ValueError): self.check()


    def test_private_build_attempt_is_single_use_across_sources_and_windows(self):
        import tempfile
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            m.reserve_build(root,BASE,SOURCE,1,4,self.artifact["digest"])
            marker=root/("web-next-build-"+m.BASELINE+".attempt.json")
            raw=marker.read_bytes()
            value=json.loads(raw)
            self.assertEqual(value["source"],SOURCE)
            self.assertEqual(value["wrapper_digest"],self.artifact["digest"])
            self.assertFalse(value["deployment_authorized"])
            self.assertEqual(marker.stat().st_mode & 0o777,0o600)
            for source in (SOURCE,"5"*40):
                with self.assertRaises(FileExistsError):
                    m.reserve_build(root,BASE,source,2,5,self.artifact["digest"])
            self.assertEqual(marker.read_bytes(),raw)

    def test_build_reservation_refuses_unsafe_directory_or_replayed_baseline(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            root.chmod(0o755)
            with self.assertRaises(ValueError):
                m.reserve_build(root,BASE,SOURCE,1,4,self.artifact["digest"])
            root.chmod(0o700)
            with self.assertRaises(ValueError):
                m.reserve_build(root,BASE,m.BASELINE,1,4,self.artifact["digest"])
            self.assertEqual(list(root.iterdir()),[])


    def test_receive_exact_public_object_only_after_direct_parent_check(self):
        from unittest.mock import Mock
        receiver=Mock()
        parents=[{"sha":BASE}]
        def api(endpoint):
            if endpoint.endswith("/git/commits/"+SOURCE):
                return {"sha":SOURCE,"parents":parents}
            return self.api(endpoint)
        result=m.discover(api,self.git,BASE,START,END,lambda:NOW,ensure_source=receiver)
        self.assertEqual(result["source"],SOURCE)
        receiver.assert_called_once_with(SOURCE)
        receiver.reset_mock()
        parents.append({"sha":"5"*40})
        with self.assertRaises(ValueError):
            m.discover(api,self.git,BASE,START,END,lambda:NOW,ensure_source=receiver)
        receiver.assert_not_called()
        self.head=BASE
        self.assertIsNone(m.discover(api,self.git,BASE,START,END,lambda:NOW,ensure_source=receiver))
        receiver.assert_not_called()
