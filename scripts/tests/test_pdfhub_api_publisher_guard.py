import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import importlib
guard=importlib.import_module("pdfhub-api-publisher-guard")

A="1"*40; B="2"*40; C="3"*40
NOW=datetime(2026,12,20,12,tzinfo=timezone.utc)


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.env=dict(API_PUBLISHER_BASE=A, API_PUBLISHER_ISSUED_AT="2026-12-19T01:00:32Z",
                      API_PUBLISHER_EXPIRES_AT="2027-01-18T01:00:32Z", GITHUB_SHA=C,
                      GITHUB_EVENT_NAME="push", GITHUB_REF="refs/heads/main", GITHUB_ACTOR_ID="48784420",
                      GITHUB_ACTOR="yiwssx", GITHUB_TRIGGERING_ACTOR="yiwssx", GITHUB_RUN_ATTEMPT="1")
        self.event=dict(before=B,after=C,ref="refs/heads/main",forced=False,deleted=False,
                        repository={"id":1343419944},sender={"id":48784420})
        self.history=f"{B} {A}\n{C} {B}\n".encode()

    def git(self,*args):
        if args==("rev-parse","HEAD"): return C.encode()
        if args==("rev-list","--parents","-n","1",C): return f"{C} {B}".encode()
        if args[0]=="rev-list": return self.history
        if args[0]=="rev-parse": return args[1][:40].encode()
        raise AssertionError(args)

    def test_reviewed_lineage_checks_every_edge_in_order(self):
        with patch.object(guard,"verify_processing_git_trees") as scope, patch.object(guard._web,"verify_reviewed_child") as review:
            self.assertEqual(guard.validate(self.env,self.event,self.git,None,NOW),(C,C))
            self.assertEqual([x.args[:2] for x in scope.call_args_list],[(A,B),(B,C)])
            self.assertEqual([x.args[:2] for x in review.call_args_list],[(B,C),(C,C)])

    def test_component_anchor_uses_new_gate_only_after_explicit_enrollment(self):
        with patch.object(guard,"component_lineage_edge") as scope, \
             patch.object(guard,"verify_processing_git_trees") as legacy, \
             patch.object(guard._web,"verify_reviewed_child") as review:
            env=self.env|{"API_PUBLISHER_BASE":"reviewed-component:"+A}
            self.assertEqual(guard.validate(env,self.event,self.git,None,NOW),(C,C))
            self.assertEqual([(x.args[0],x.args[1],x.args[3]) for x in scope.call_args_list],
                             [(A,B,"api"),(B,C,"api")])
            self.assertEqual([x.kwargs["latest"] for x in scope.call_args_list],[False,True])
            legacy.assert_not_called()
            self.assertEqual([x.args[:2] for x in review.call_args_list],[(B,C),(C,C)])

    def test_wrong_actor_rerun_or_expiry_denied_before_review(self):
        with patch.object(guard._web,"verify_reviewed_child") as review:
            for k,v in (("GITHUB_ACTOR_ID","5"),("GITHUB_RUN_ATTEMPT","2"),
                        ("GITHUB_EVENT_NAME","workflow_dispatch"),("API_PUBLISHER_EXPIRES_AT","2026-12-20T12:00:00Z")):
                with self.subTest(k=k),self.assertRaises(ValueError):
                    guard.validate(self.env|{k:v},self.event,self.git,None,NOW)
            review.assert_not_called()

    def test_anchor_gap_or_changed_parent_refused(self):
        self.history=f"{B} {'4'*40}\n{C} {B}\n".encode()
        with patch.object(guard._web,"verify_reviewed_child") as review,self.assertRaises(ValueError):
            guard.validate(self.env,self.event,self.git,None,NOW)
            review.assert_not_called()

    def test_repair_edge_is_separate_and_all_product_edges_still_verified(self):
        with patch.object(guard,"FAILED_SOURCE",B), \
             patch.object(guard,"verify_processing_git_trees") as scope, \
             patch.object(guard,"verify_publication_repair") as repair, \
             patch.object(guard._web,"verify_reviewed_child") as review:
            self.assertEqual(guard.validate(self.env,self.event,self.git,None,NOW),(C,C))
            self.assertEqual([x.args[:2] for x in scope.call_args_list],[(A,B)])
            repair.assert_called_once_with(C,self.git,None)
            self.assertEqual([x.args[:2] for x in review.call_args_list],[(B,C),(C,C)])

    def test_required_backend_step_must_actually_pass(self):
        with patch.object(guard._web,"required_workflow_ci",side_effect=[False,True]) as ci:
            self.assertFalse(guard.required_ci(C,None))
            self.assertEqual(ci.call_args.kwargs,{"required_named_step":guard.API_CI_STEP})


    def test_exact_448_historical_api_requires_web_ci_and_pr(self):
        env=self.env|{"API_PUBLISHER_BASE":"reviewed-component:"+A}
        with patch.object(guard,"component_lineage_edge",side_effect=[guard.EXACT_448,frozenset({"ordinary"})]), \
             patch.object(guard._web,"verify_reviewed_child") as review, \
             patch.object(guard._web,"verify_exact_448_anchor"), \
             patch.object(guard._web,"required_push_ci",return_value=True) as ci:
            self.assertEqual(guard.validate(env,self.event,self.git,None,NOW),(C,C))
            self.assertEqual(review.call_args_list[0].kwargs["expected_number"],448)
            ci.assert_called_once_with(B,None,require_web_smoke=True)
        with patch.object(guard,"component_lineage_edge",side_effect=[frozenset({"ordinary"}),guard.EXACT_448]), \
             patch.object(guard._web,"verify_reviewed_child"),patch.object(guard._web,"verify_exact_448_anchor"),self.assertRaises(ValueError):
            guard.validate(env,self.event,self.git,None,NOW)


class PublicationRepairTests(unittest.TestCase):
    def setUp(self):
        self.child = "4"*40
        self.run_path = "/actions/runs/" + str(guard.FAILED_RUN)
        self.rows = [
            part for name, before in guard.REPAIR_OLD.items()
            for part in (f":100644 100644 {before} {'a'*40} M".encode(), name.encode())
        ] + [b""]
        self.run = dict(id=guard.FAILED_RUN, workflow_id=guard.SIGNED_WORKFLOW,
                        head_sha=guard.FAILED_SOURCE, head_branch="main", event="push",
                        run_attempt=1, status="completed", conclusion="failure",
                        repository={"id":guard._web.REPOSITORY_ID},
                        head_repository={"id":guard._web.REPOSITORY_ID})
        self.artifacts = dict(total_count=0, artifacts=[])

    def git(self,*args):
        if args == ("rev-list","--parents","-n","1",guard.FAILED_SOURCE):
            return f"{guard.FAILED_SOURCE} {guard.FAILED_PARENT}".encode()
        if args == ("rev-list","--parents","-n","1",self.child):
            return f"{self.child} {guard.FAILED_SOURCE}".encode()
        if args[0] == "diff-tree":
            return b"\0".join(self.rows)
        raise AssertionError(args)

    def api(self,path):
        return {self.run_path:self.run,self.run_path+"/artifacts?per_page=20":self.artifacts}[path]

    def check(self):
        with patch.object(guard,"required_ci",return_value=True) as ci:
            guard.verify_publication_repair(self.child,self.git,self.api)
            ci.assert_called_once_with(guard.FAILED_SOURCE,self.api)

    def test_exact_failed_first_attempt_and_no_artifacts(self):
        self.check()

    def test_extra_or_changed_tooling_refused(self):
        original = self.rows[:]
        for rows in (original[:-3]+[b""], original[:-1]+original[:2]+[b""],
                     [original[0].replace(b"100644",b"100755",1)]+original[1:],
                     [original[0],b"README.md"]+original[2:]):
            self.rows = rows
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.check()

    def test_replayed_successful_or_published_run_refused(self):
        for field, value in (("run_attempt",2),("conclusion","success"),("head_sha",self.child),
                             ("workflow_id",1)):
            old = self.run[field]
            self.run[field] = value
            with self.subTest(field=field),self.assertRaises(ValueError):
                self.check()
            self.run[field] = old
        self.artifacts = dict(total_count=1,artifacts=[{}])
        with self.assertRaises(ValueError):
            self.check()

    def test_failed_source_ci_still_required(self):
        with patch.object(guard,"required_ci",return_value=False),self.assertRaises(ValueError):
            guard.verify_publication_repair(self.child,self.git,self.api)


class MetadataCredentialTests(unittest.TestCase):
    def test_pinned_read_only_token_and_no_anonymous_retry(self):
        from unittest.mock import MagicMock
        from urllib.error import HTTPError
        request = MagicMock()
        request.side_effect = HTTPError("https://api.github.com",403,"Forbidden",{},None)
        api = guard._web.api_reader(read_token="fixture-read-token",open_request=request)
        with self.assertRaises(HTTPError):
            api("/pulls/450")
        req = request.call_args.args[0]
        self.assertEqual(req.full_url,"https://api.github.com/repos/yiwssx/rcat-pdf-hub/pulls/450")
        self.assertEqual(req.method,"GET")
        self.assertEqual(req.get_header("Authorization"),"Bearer fixture-read-token")
        request.assert_called_once()
        for path in ("//evil.example", "/../other", "/%2e%2e", "/\\other"):
            with self.subTest(path=path),self.assertRaises(ValueError):
                api(path)
        request.assert_called_once()
        for bad in ("","contains space","bad\n"):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                guard._web.api_reader(read_token=bad,open_request=request)

    def test_token_is_required_before_any_network(self):
        import os
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as temp:
            event = Path(temp)/"event.json"
            event.write_text("{}")
            with patch.dict(os.environ,{"GITHUB_EVENT_PATH":str(event),
                                       "PDFHUB_PUBLISHER_READ_TOKEN":""}), \
                 patch.object(guard._web,"api_reader") as reader,self.assertRaises(ValueError):
                guard.main()
            reader.assert_not_called()

    def test_workflow_token_only_in_api_verification_step(self):
        workflow = (Path(__file__).resolve().parents[2]/".github/workflows/manual-signed-source-inputs.yml").read_text()
        self.assertEqual(workflow.count("PDFHUB_PUBLISHER_READ_TOKEN:"),1)
        self.assertIn("actions: read",workflow)
        self.assertIn("pull-requests: read",workflow)
        self.assertNotIn("actions: write",workflow)
        self.assertNotIn("pull-requests: write",workflow)
        self.assertIn("PDFHUB_PUBLISHER_READ_TOKEN",workflow.split("Verify separately enrolled API source publication")[1].split("- name:")[0])

