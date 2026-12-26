import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_pdfhub_stage_runtime import runtime


class RecurringApiTests(unittest.TestCase):
    def setUp(self):
        root=TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root=Path(root.name)
        self.ledger=self.root/runtime.API_RECURRING_ROOT
        self.ledger.mkdir()
        self.machine="1"*32
        self.genesis=dict(kind="rcat.pdfhub.stage.exact-api-update.v1",request_id="2"*32,
            machine_id=self.machine,source="a"*40,tree=runtime.API_REVIEWED_TREE,run_id=1,
            artifact_id=1,wrapper_digest="sha256:"+"1"*64,
            baseline_api_image=runtime.WEB_REPAIR_APPS["api"],baseline_web_receipt=runtime.API_WEB_ANCHOR,
            receipt_sha256="a"*64,manifest="sha256:"+"a"*64,
            issued_at="2026-12-20T08:00:00Z",expires_at="2026-12-20T08:30:00Z")
        for path in (self.root/runtime.API_ACCEPTED,self.root/runtime.API_CONSUMED):
            self.write(path,self.genesis)
        for name,value in {
                "STAGE_ROOT":self.root,"_protected":lambda *_a,**_kw:None,
                "_recurring_api_candidate":lambda q:None,
                "accepted_api":lambda machine:(self.genesis["manifest"],(self.root/runtime.API_OVERRIDE,)),
        }.items():
            obj=patch.object(runtime,name,value)
            obj.start()
            self.addCleanup(obj.stop)

    def write(self,path,row):
        raw=json.dumps(row,sort_keys=True,separators=(",",":")).encode()
        path.write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def transition(self,previous,index,ch,**changes):
        row=dict(kind=runtime.API_RECURRING_KIND,request_id=str(index+1)*32,
                 machine_id=self.machine,source=ch*40,tree=ch*40,run_id=index,artifact_id=index,
                 wrapper_digest="sha256:"+ch*64,source_parent=previous["source"],
                 baseline_api_source=previous["source"],baseline_api_receipt=previous["receipt_sha256"],
                 baseline_api_image=previous["manifest"],baseline_web_receipt=runtime.API_WEB_ANCHOR,
                 receipt_sha256=ch*64,manifest="sha256:"+ch*64,
                 issued_at=f"2026-12-20T{7+index:02d}:00:00Z",expires_at=f"2026-12-20T{7+index:02d}:30:00Z")
        row.update(changes)
        slot=self.ledger/(ch*40)
        slot.mkdir()
        names=runtime.compose_plan(runtime.WEB_REPAIR_APPS,runtime.WEB_REPAIR_VENDORS)["services"]
        before={name:str(i)*64 for i,name in enumerate(names)}
        after={name:("f"+v[1:] if name in runtime.API_SERVICES else v) for name,v in before.items()}
        observed=dict(request_id=row["request_id"],containers=before,resources="9"*64,
                      web={"receipt_sha256":row["baseline_web_receipt"]})
        consumed_sha=self.write(slot/"consumed.json",row)
        observed_sha=self.write(slot/"observation.json",observed)
        self.write(slot/"override.json",{"services":{name:{"image":row["manifest"]} for name in runtime.API_SERVICES}})
        self.write(slot/"accepted.json",dict(kind="rcat.pdfhub.stage.accepted-api.v2",
            authorization=row,independent_health_verified=True,thai_upload_verified=True,
            unchanged_sibling_count=5,production_execution_enabled=False,
            consumed_sha256=consumed_sha,observation_sha256=observed_sha,
            runtime_ids=after,resource_digest=observed["resources"]))
        return row

    def trace(self):
        return runtime.accepted_recurring_api(self.machine,{runtime.API_WEB_ANCHOR})

    def test_two_transitions_keep_genesis_and_reject_override_tamper(self):
        one=self.transition(self.genesis,2,"c")
        two=self.transition(one,3,"b") # directory sort order must not define lineage
        self.assertEqual(self.trace(),(two,(self.root/runtime.API_OVERRIDE,
                              self.ledger/("c"*40)/"override.json",self.ledger/("b"*40)/"override.json")))
        self.write(self.ledger/("b"*40)/"override.json",{"services":{"web":{"image":two["manifest"]}}})
        with self.assertRaises(runtime.StageError): self.trace()

    def test_unsettled_or_replay_never_returns_old_baseline(self):
        self.transition(self.genesis,2,"b")
        self.transition(self.genesis,3,"c")
        with self.assertRaises(runtime.StageError): self.trace() # two children of genesis
        (self.ledger/("b"*40)/"accepted.json").unlink()
        with self.assertRaises(runtime.StageError): self.trace()

    def test_wrong_prior_and_wrong_web_cannot_be_accepted(self):
        one=self.transition(self.genesis,2,"b")
        self.transition(one,3,"c",baseline_api_image="sha256:"+"d"*64)
        with self.assertRaises(runtime.StageError): self.trace()
        self.transition(one,4,"d",baseline_web_receipt="d"*64)
        with self.assertRaises(runtime.StageError): self.trace()

    def test_live_expired_v2_authority_refused_but_past_settlement_preserved(self):
        row=self.transition(self.genesis,2,"b")
        with self.assertRaises(runtime.StageError):
            runtime.recurring_api_authorization(row,self.machine,now=runtime._api_time("2026-12-20T10:00:00Z"))
        self.assertEqual(self.trace()[0],row)
        with self.assertRaises(runtime.StageError):
            runtime.recurring_api_authorization(dict(row,production_enabled=True),self.machine)


    def _execute_fixture(self, stack):
        from datetime import datetime, timezone, timedelta
        now=datetime.now(timezone.utc)
        window=dict(issued_at=(now-timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
                    expires_at=(now+timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ"))
        q=self.transition(self.genesis,2,"b",**window)
        slot=self.ledger/q["source"]
        for p in slot.iterdir():
            p.unlink()
        slot.rmdir()
        old=runtime.compose_plan(runtime.WEB_REPAIR_APPS,runtime.WEB_REPAIR_VENDORS)
        before={name:str(i)*64 for i,name in enumerate(old["services"])}
        after={name:("f"+v[1:] if name in runtime.API_SERVICES else v) for name,v in before.items()}
        values=dict(_api_context=None,_api_candidate_identity=("identity",),
                    _api_stage_plan=({"receipt_sha256":runtime.API_WEB_ANCHOR},old,("compose",)),
                    _stage_env={"PDFHUB_STAGE_ADMIN_API_KEY":"fixture"},_require_containerd=None,
                    _validate_loaded=None,_web_repair_networks=None,_observe_deployed=None,
                    _wait_web=None,_stage_resource_digest="9"*64,_api_idle=None)
        for name,value in values.items():
            stack.enter_context(patch.object(runtime,name,return_value=value))
        stack.enter_context(patch.object(runtime,"_web_repair_inventory",
                                         side_effect=[before,before,after,after,after,after]))
        stack.enter_context(patch.object(runtime,"_api_image_import",
                                         side_effect=lambda *_:self.assertTrue((slot/"consumed.json").exists())))
        docker=stack.enter_context(patch.object(runtime,"_docker",return_value=""))
        return q,slot,docker

    def test_recurring_stage_applies_only_once_and_accepts_independently(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            q,slot,docker=self._execute_fixture(stack)
            smoke=stack.enter_context(patch.object(runtime,"verify_thai_upload"))
            with self.assertRaises(runtime.StageError):
                runtime.replace_recurring_healthy_api(self.machine,q,lambda _:False)
            self.assertFalse(slot.exists())
            result=runtime.replace_recurring_healthy_api(self.machine,q,lambda _:True)
            self.assertEqual(result["image"],q["manifest"])
            self.assertFalse((slot/"accepted.json").exists())
            self.assertEqual(docker.call_args_list[-1].args[-4:],runtime.API_SERVICES)
            self.assertIn(str(self.root/runtime.API_OVERRIDE),docker.call_args_list[-1].args)
            with self.assertRaises(runtime.StageError):
                runtime.replace_recurring_healthy_api(self.machine,q,lambda _:True)
            accepted=runtime.settle_recurring_healthy_api(self.machine,q["source"])
            self.assertEqual(accepted["kind"],"rcat.pdfhub.stage.accepted-api.v2")
            self.assertEqual(self.trace()[0],q)
            self.assertEqual(json.loads((self.root/runtime.API_CONSUMED).read_bytes()),self.genesis)
            with self.assertRaises(runtime.StageError):
                runtime.settle_recurring_healthy_api(self.machine,q["source"])
            smoke.assert_called_once_with("fixture")

    def test_recurring_replacement_waits_for_api_health_before_independent_inventory(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            q,slot,docker=self._execute_fixture(stack)
            inventory=runtime._web_repair_inventory
            observations=iter(inventory.side_effect)
            ready=False
            def compose(*args,**kwargs):
                nonlocal ready
                if "up" in args:
                    ready=("--wait" in args and "--wait-timeout" in args
                           and args[args.index("--wait-timeout")+1]=="180")
                return ""
            def inspect(plan):
                result=next(observations)
                if plan["services"]["api"]["image"]==q["manifest"] and not ready:
                    raise runtime.StageError("Healthy dependency differs")
                return result
            docker.side_effect=compose
            inventory.side_effect=inspect
            result=runtime.replace_recurring_healthy_api(self.machine,q,lambda _:True)
            self.assertEqual(result["status"],"healthy")
            up=[call for call in docker.call_args_list if "up" in call.args]
            self.assertEqual(len(up),1)
            self.assertEqual(up[0].args[-4:],runtime.API_SERVICES)
            self.assertIn("--no-deps",up[0].args)
            self.assertIn("--no-build",up[0].args)
            self.assertEqual(up[0].args[up[0].args.index("--pull")+1],"never")
            self.assertEqual(up[0].kwargs["timeout"],210)
            self.assertTrue((slot/"consumed.json").exists())
            self.assertFalse((slot/"accepted.json").exists())

    def test_recurring_compose_wait_failure_does_not_replay_or_accept(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            q,slot,docker=self._execute_fixture(stack)
            def compose(*args,**kwargs):
                if "up" in args:
                    raise runtime.StageError("simulated compose wait timeout")
                return ""
            docker.side_effect=compose
            with self.assertRaises(runtime.StageError):
                runtime.replace_recurring_healthy_api(self.machine,q,lambda _:True)
            self.assertTrue((slot/"consumed.json").exists())
            self.assertTrue((slot/"override.json").exists())
            self.assertFalse((slot/"accepted.json").exists())
            count=docker.call_count
            with self.assertRaises(runtime.StageError):
                runtime.replace_recurring_healthy_api(self.machine,q,lambda _:True)
            self.assertEqual(docker.call_count,count)

    def test_failed_smoke_preserves_terminal_marker_and_cannot_retry(self):
        from contextlib import ExitStack
        with ExitStack() as stack:
            q,slot,docker=self._execute_fixture(stack)
            runtime.replace_recurring_healthy_api(self.machine,q,lambda _:True)
            smoke=stack.enter_context(patch.object(runtime,"verify_thai_upload",
                                    side_effect=runtime.StageError("simulated rejected fixture")))
            with self.assertRaises(runtime.StageError):
                runtime.settle_recurring_healthy_api(self.machine,q["source"])
            self.assertFalse((slot/"accepted.json").exists())
            self.assertTrue((self.root/("api-recurring-settle-"+q["source"])).is_file())
            count=docker.call_count
            with self.assertRaises((runtime.StageError,FileExistsError)):
                runtime.settle_recurring_healthy_api(self.machine,q["source"])
            self.assertEqual(docker.call_count,count)
            smoke.assert_called_once()
