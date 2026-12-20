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

    def test_required_backend_step_must_actually_pass(self):
        with patch.object(guard._web,"required_workflow_ci",side_effect=[False,True]) as ci:
            self.assertFalse(guard.required_ci(C,None))
            self.assertEqual(ci.call_args.kwargs,{"required_named_step":guard.API_CI_STEP})
