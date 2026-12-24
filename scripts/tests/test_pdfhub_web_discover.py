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
        return m.discover(self.api,self.git,BASE,START,END,lambda:NOW,baseline=BASE)
    def test_reviewed_product_discovers_only_attested_owner_merged_child(self):
        head, tree = "8"*40, "9"*40
        repo = dict(self.repo, private=False)
        pr = dict(number=71, state="closed", merged=True, draft=False, merge_commit_sha=SOURCE,
                  merged_by=self.owner, merged_at="2026-12-08T09:00:00Z",
                  head=dict(sha=head, repo=repo), base=dict(ref="main", repo=repo))
        path = b"apps/web/app/(workspace)/page.tsx"
        def api(endpoint):
            if endpoint.endswith("/commits/"+SOURCE+"/pulls?per_page=100"):
                return [pr]
            if endpoint.endswith("/pulls/71"):
                return pr
            if endpoint.endswith("/git/commits/"+head):
                return dict(sha=head, tree=dict(sha=tree))
            return self.api(endpoint)
        def git(*args):
            if args[0] == "rev-parse": return tree.encode()
            if args[0] == "diff-tree":
                return b":100644 100644 " + b"6"*40 + b" " + b"7"*40 + b" M\0" + path + b"\0"
            return self.git(*args)
        def invoke():
            return m.discover(api,git,BASE,START,END,lambda:NOW,baseline=BASE,
                              release_scope=m.guard.PRODUCT_SCOPE,product_bridge=BASE)
        self.assertEqual(invoke()["wrapper_digest"], self.artifact["digest"])
        self.assertFalse(invoke()["execution_authorized"])
        self.jobs[2][0]["steps"][0]["conclusion"] = "skipped"
        with self.assertRaises(ValueError):
            invoke()
        self.jobs[2][0]["steps"][0]["conclusion"] = "success"
        pr["merged_by"] = {"id": 1}
        with self.assertRaises(ValueError):
            invoke()
        pr["merged_by"] = self.owner
        path = b"apps/web/app/api/storage/route.ts"
        with self.assertRaises(ValueError):
            invoke()

    def test_component_discovery_checks_latest_lane_and_reviewed_lineage(self):
        from unittest.mock import patch, Mock
        prior="5"*40
        def git(*args):
            if args[0]=="rev-list": return f"{SOURCE} {prior}\n".encode()
            if args[0]=="rev-parse": return args[1][:40].encode()
            return self.git(*args)
        scope=Mock()
        with patch.object(m.guard,"component_scope_module",return_value=scope), \
             patch.object(m.guard,"reviewed_main") as review:
            def invoke():
                return m.discover(self.api,git,BASE,START,END,lambda:NOW,baseline=BASE,
                     release_scope=m.guard.COMPONENT_SCOPE,product_bridge=BASE)
            self.assertEqual(invoke()["artifact_id"],4)
            self.assertEqual(review.call_args.args[:3],(BASE,prior,SOURCE))
            self.assertTrue(review.call_args.kwargs["component"])
            review.reset_mock()
            scope.verify_component_git_trees.side_effect=[ValueError("not web"),frozenset({"api"})]
            self.assertIsNone(invoke())
            review.assert_not_called()
            scope.verify_component_git_trees.side_effect=[ValueError("not web"),ValueError("not api")]
            with self.assertRaises(ValueError): invoke()

    def test_unclassified_bridge_refused(self):
        with self.assertRaises(ValueError):
            m.discover(self.api,self.git,BASE,START,END,lambda:NOW)

    def test_exact_source_ci_and_publication(self):
        self.assertEqual(self.check(),dict(source=SOURCE,run_id=1,artifact_id=4,
            wrapper_digest=self.artifact["digest"],lean_run_id=2,codeql_run_id=3,execution_authorized=False))
    def test_enrolled_exact_mode_requires_artifact_and_exact_main(self):
        from unittest.mock import patch
        def discover(expected):
            return m.discover(self.api, self.git, BASE, START, END, lambda: NOW,
                              exact_source=expected)
        with patch.object(m.guard, "exact_projection") as projection:
            self.assertEqual(discover(SOURCE)["artifact_id"], 4)
            projection.assert_called_once_with(SOURCE, BASE, SOURCE, self.git)
            projection.reset_mock()
            with self.assertRaises(ValueError):
                discover("3"*40)
            projection.assert_not_called()
            self.runs[m.PUBLISHER]["status"] = "in_progress"
            self.assertIsNone(discover(SOURCE))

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
        result=m.discover(api,self.git,BASE,START,END,lambda:NOW,ensure_source=receiver,baseline=BASE)
        self.assertEqual(result["source"],SOURCE)
        receiver.assert_called_once_with(SOURCE)
        receiver.reset_mock()
        parents.append({"sha":"5"*40})
        with self.assertRaises(ValueError):
            m.discover(api,self.git,BASE,START,END,lambda:NOW,ensure_source=receiver,baseline=BASE)
        receiver.assert_not_called()
        self.head=BASE
        self.assertIsNone(m.discover(api,self.git,BASE,START,END,lambda:NOW,ensure_source=receiver,baseline=BASE))
        receiver.assert_not_called()


class PrivateEngineLifecycleTests(unittest.TestCase):
    """Source/mocked shell checks only; no actual Docker or systemd use."""
    script = (Path(__file__).resolve().parents[1] / "pdfhub-stage-web-candidate.sh").read_text()

    def test_private_mode_reserves_before_start_and_stops_before_admission(self):
        import subprocess
        subprocess.run(["bash", "-n"], input=self.script, text=True, check=True)
        s = self.script
        reserve = s.index("python3 -B scripts/pdfhub-web-discover.py --reserve-next-build")
        start = s.index("    start_private_engine\n")
        verify = s.index('python3 scripts/pdfhub-stage-oci.py web-next-verify "$candidate"')
        stop = s.index("        stop_private_engine || die")
        publish = s.index('openssl dgst -sha256 -sign "$priv" -out "$candidate/.web-next-admission.sig"')
        self.assertLess(s.index('[[ ! -e "$existing_attempt" && ! -L "$existing_attempt" ]]'),
                        s.index('metadata="$(discover_next)"'))
        self.assertIn('/web-next-build-${baseline_source}.attempt.json', s)
        self.assertLess(reserve, start)
        self.assertLess(start, verify)
        self.assertLess(verify, stop)
        self.assertLess(stop, publish)
        self.assertIn('[[ "$1" != --discover-next-private-engine ]] || private_engine=1', s)
        self.assertIn('--property=MemoryMax=5G --property=CPUQuota=300%', s)
        self.assertIn('memory=5g,memory-swap=5g,cpu-period=100000,cpu-quota=300000,restart-policy=no', s)
        self.assertIn('export DOCKER_CONFIG="$engine_work/docker-cli"', s)
        self.assertNotIn("unix:///var/run/docker.sock", s)

    def test_stop_only_own_transient_unit_and_refuse_uncertain_cleanup(self):
        import subprocess
        import tempfile
        import os
        body = ("stop_private_engine() {" +
                self.script.split("stop_private_engine() {", 1)[1].split("\nstart_private_engine() {", 1)[0])
        # Stub all systemctl access. Never contact the real user manager.
        fixture = r'''
set -euo pipefail
engine_unit=rcat-pdfhub-web-next-engine.fixture
sock="$1/socket"
engine_stop_attempted=0
stopped=0
systemctl() {
    [[ "$1" == --user && "$3" == "$engine_unit.service" ]] || return 9
    if [[ "$2" == stop ]]; then
        [[ "${CASE}" != stop_failure ]] || return 1
        stopped=1
        return 0
    fi
    [[ "$2" == show && "$4" == -p && "$6" == --value ]] || return 9
    case "$5" in
        LoadState) echo loaded ;;
        ActiveState) if [[ "$stopped" == 1 && "${CASE}" != active ]]; then echo inactive; else echo active; fi ;;
        MainPID) if [[ "${CASE}" == pid ]]; then echo 123; else echo 0; fi ;;
        *) return 9 ;;
    esac
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            for case in ("success", "stop_failure", "active", "pid", "socket"):
                with self.subTest(case=case):
                    p = Path(tmp) / "socket"
                    if case == "socket":
                        p.symlink_to(Path(tmp) / "stale")
                    result = subprocess.run(["bash", "-c", fixture + "\n" + body +
                        "\nstop_private_engine\n", "fixture", tmp], text=True,
                        capture_output=True, env={**os.environ, "CASE": case})
                    self.assertEqual(result.returncode == 0, case == "success", result.stderr)
                    self.assertEqual("PDFHUB_PRIVATE_ENGINE_STOP=PASS" in result.stdout, case == "success")
                    if p.is_symlink():
                        p.unlink()


class StandingBuilderTests(unittest.TestCase):
    def test_root_window_is_rechecked_on_each_signing_boundary(self):
        env = {"PDFHUB_STAGE_"+name: value for name,value in dict(
            STANDING_DIGEST="sha256:"+"9"*64, TRANSITION_TREE="a"*40,
            PILOT_BRIDGE=BASE, PILOT_ISSUED_AT=START, PILOT_EXPIRES_AT=END,
            APPROVAL="APPROVED_PRIVATE_STAGE_BUILD_ONLY",
            NEXT_APPROVAL="APPROVED_NEXT_PRIVATE_STAGE_BUILD_ONLY",
            OUTPUT_ROOT="/output", SIGN_KEY="/key", VERIFY_KEY="/public").items()}
        raw = "".join(f"{key}={value}\n" for key,value in env.items()).encode()
        m.check_window(raw,env,NOW)
        for data in (raw.replace(b"PDFHUB_STAGE_STANDING",b"# PDFHUB_STAGE_STANDING"),
                     raw.replace(BASE.encode(),SOURCE.encode()), raw+raw):
            with self.assertRaises(ValueError):
                m.check_window(data,env,NOW)
        with self.assertRaises(ValueError):
            m.check_window(raw,env,m.guard.utc(END))

class ProductToolingBridgeTests(unittest.TestCase):
    def test_bridge_binds_exact_api_parent_and_tooling_tree(self):
        spec=importlib.util.spec_from_file_location("oci",Path(__file__).resolve().parents[1]/"pdfhub-stage-oci.py")
        oci=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(oci)
        api,tooling,tree="1"*40,"2"*40,"3"*40
        path=b"scripts/pdfhub-web-discover.py"
        parent=api
        def git(*args):
            if args[0]=="rev-list":
                return f"{tooling} {parent}\n".encode()
            if args[0]=="rev-parse":
                return tree.encode()
            return b":100644 100644 "+b"4"*40+b" "+b"5"*40+b" M\0"+path+b"\0"
        oci.verify_web_product_tooling(api,tooling,tree,git)
        parent="6"*40
        with self.assertRaisesRegex(ValueError,"ancestry"):
            oci.verify_web_product_tooling(api,tooling,tree,git)
        parent=api
        with self.assertRaisesRegex(ValueError,"full tree"):
            oci.verify_web_product_tooling(api,tooling,"7"*40,git)
        path=b"apps/web/app/page.tsx"
        with self.assertRaisesRegex(ValueError,"tooling change"):
            oci.verify_web_product_tooling(api,tooling,tree,git)

    def test_tooling_bridge_requires_original_signed_api_custody_and_keeps_legacy_tip(self):
        import json
        import tempfile
        from unittest.mock import patch
        spec=importlib.util.spec_from_file_location("oci", Path(__file__).resolve().parents[1]/"pdfhub-stage-oci.py")
        oci=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(oci)
        api, tooling = "b"*40, "c"*40
        wrapper="sha256:"+"7"*64
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            key=root/"key.pem"
            key.write_text("test-only signer")
            tip=dict(source=oci.API_WEB_SOURCE, manifest="sha256:"+"8"*64,
                     receipt_sha256=oci.API_PREVIOUS_WEB_RECEIPT, run_id=1)
            with patch.object(oci,"web_anchor",return_value=tip), \
                 patch.object(oci,"sha256_path",return_value=oci.WEB_SIGNER_KEY_SHA), \
                 patch.object(oci,"verify_api_update") as verify:
                self.assertEqual(oci.published_predecessor(root,key,tip["source"]),tip)
                with self.assertRaisesRegex(ValueError,"Missing or ambiguous"):
                    oci.published_predecessor(root,key,tooling,api_bridge=api,product_bridge=tooling)
                verify.assert_not_called()
                candidate=root/("pdfhub-stage-api-"+api[:12]+"-source1")
                candidate.mkdir(mode=0o700)
                evidence={"signed_source_inputs_run_id":3, "source_artifact_id":4,
                          "source_wrapper_digest":wrapper}
                for name in ("api-replacement.json","api-replacement.sig","api.oci.tar"):
                    p=candidate/name
                    p.write_text(json.dumps(evidence) if name.endswith(".json") else "fixture")
                    p.chmod(0o600)
                self.assertEqual(
                    oci.published_predecessor(root,key,tooling,api_bridge=api,product_bridge=tooling),tip)
                verify.assert_called_once_with(candidate,key,source=api,tree=oci.API_REVIEWED_TREE,
                    run_id=3,artifact_id=4,wrapper_digest=wrapper,
                    baseline_api_image=oci.API_PREVIOUS_IMAGE,
                    baseline_web_receipt=oci.API_PREVIOUS_WEB_RECEIPT)
                verify.side_effect=ValueError("Bad API signature")
                with self.assertRaisesRegex(ValueError,"Bad API signature"):
                    oci.published_predecessor(root,key,tooling,api_bridge=api,product_bridge=tooling)
