"""Offline API-only delta tests; share the existing Stage Compose contract."""
import unittest
from test_pdfhub_stage_runtime import runtime


class ApiRuntimeTests(unittest.TestCase):
    def test_api_replacement_has_only_four_image_deltas(self):
        old = runtime.compose_plan(runtime.WEB_REPAIR_APPS, runtime.WEB_REPAIR_VENDORS)
        new, override = runtime.api_update_plan(old, "sha256:" + "b" * 64)
        targets = {"api", "worker-interactive", "worker", "worker-heavy"}
        self.assertEqual(set(override["services"]), targets)
        self.assertEqual({k for k in old["services"] if old["services"][k] != new["services"][k]}, targets)
        for target in targets:
            self.assertEqual(new["services"][target], old["services"][target] | override["services"][target])
        self.assertEqual({k:v for k,v in old.items() if k!="services"},
                         {k:v for k,v in new.items() if k!="services"})
        self.assertEqual(old["services"]["api"]["image"], runtime.WEB_REPAIR_APPS["api"])
        with self.assertRaises(runtime.StageError):
            runtime.api_update_plan(old, old["services"]["api"]["image"])
        with self.assertRaises(runtime.StageError):
            runtime.api_update_plan(old, old["services"]["web"]["image"])

    def test_runtime_sibling_id_verification(self):
        before = {name: str(i) * 64 for i,name in enumerate(
            runtime.compose_plan(runtime.WEB_REPAIR_APPS, runtime.WEB_REPAIR_VENDORS)["services"])}
        after = {name: "f"+identity[1:] if name in runtime.API_SERVICES else identity
                 for name,identity in before.items()}
        runtime.verify_api_replaced(before, after)
        for name in ("postgres", "caddy", "web", "gotenberg", "valkey"):
            with self.subTest(name=name), self.assertRaises(runtime.StageError):
                runtime.verify_api_replaced(before, after | {name:"d"*64})
        for name in runtime.API_SERVICES:
            with self.subTest(name=name), self.assertRaises(runtime.StageError):
                runtime.verify_api_replaced(before, after | {name:before[name]})
        with self.assertRaises(runtime.StageError):
            runtime.verify_api_replaced(before, {k:v for k,v in after.items() if k!="worker"})

    def test_one_use_authority_checked_against_current_time_and_anchor(self):
        from datetime import datetime, timezone
        q = dict(kind="rcat.pdfhub.stage.exact-api-update.v1", request_id="1"*32, machine_id="2"*32,
                 source="a"*40,tree=runtime.API_REVIEWED_TREE,run_id=123,artifact_id=456,wrapper_digest="sha256:"+"c"*64,
                 baseline_api_image=runtime.WEB_REPAIR_APPS["api"],baseline_web_receipt=runtime.API_WEB_ANCHOR,
                 receipt_sha256="d"*64,manifest="sha256:"+"e"*64,
                 issued_at="2026-12-20T08:00:00Z",expires_at="2026-12-20T08:30:00Z")
        now = datetime(2026,12,20,8,15,tzinfo=timezone.utc)
        self.assertEqual(runtime.api_authorization(q,"2"*32,now=now),q)
        for changed in (dict(machine_id="3"*32),dict(expires_at="2026-12-20T08:14:00Z"),
                        dict(issued_at="2026-12-20T08:16:00Z"),dict(expires_at="2026-12-20T08:31:00Z"),
                        dict(baseline_web_receipt="f"*64),dict(production=True)):
            with self.subTest(changed=changed), self.assertRaises(runtime.StageError):
                runtime.api_authorization(q|changed,"2"*32,now=now)

    def test_unsettled_api_never_falls_back_to_historical_image(self):
        from pathlib import Path
        import tempfile
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp, patch.object(runtime,"STAGE_ROOT",Path(tmp)):
            self.assertEqual(runtime.accepted_api("1"*32),(runtime.WEB_REPAIR_APPS["api"],()))
            (Path(tmp)/runtime.API_CONSUMED).write_text("{}")
            with self.assertRaises(runtime.StageError):
                runtime.accepted_api("1"*32)

    def test_smoke_deletes_only_exact_verified_new_fixture(self):
        import hashlib
        import json
        from unittest.mock import patch
        pdf=runtime._thai_pdf_fixture()
        name="รายงานทดสอบภาษาไทย.pdf"
        ident="12345678-1234-1234-1234-123456789abc"
        data=json.dumps(dict(id=ident,original_name=name,content_type="application/pdf",
                             sha256=hashlib.sha256(pdf).hexdigest())).encode()
        with patch.object(runtime,"_stage_request",side_effect=[
            (data,""),(pdf,name),(json.dumps({"deleted":[ident]}).encode(),"")]) as request:
            runtime.verify_thai_upload("test-secret")
            self.assertEqual([x.args[:2] for x in request.call_args_list],
                [("POST","/api/v1/files"),("GET","/api/v1/files/"+ident+"/download"),
                 ("DELETE","/api/v1/files/"+ident)])
            self.assertIn(name.encode(),request.call_args_list[0].kwargs["body"])
        with patch.object(runtime,"_stage_request",side_effect=[(data,""),(b"wrong",name)]) as request:
            with self.assertRaises(runtime.StageError):
                runtime.verify_thai_upload("test-secret")
            self.assertEqual(request.call_count,2)

    def test_execution_sequence_consumes_once_and_never_touches_siblings(self):
        from contextlib import ExitStack
        from pathlib import Path
        import tempfile
        from unittest.mock import patch
        q=dict(request_id="1"*32,receipt_sha256="2"*64,manifest="sha256:"+"a"*64)
        old=runtime.compose_plan(runtime.WEB_REPAIR_APPS,runtime.WEB_REPAIR_VENDORS)
        before={name:str(i)*64 for i,name in enumerate(old["services"])}
        after={name:("f"+v[1:] if name in runtime.API_SERVICES else v) for name,v in before.items()}
        with tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
            root=Path(tmp)
            directory=root/q["receipt_sha256"]
            stack.enter_context(patch.multiple(runtime,STAGE_ROOT=root,API_CUSTODY=root))
            for name,value in dict(_api_context=None,api_authorization=q,_api_json=(b"auth",q),
                         _api_candidate_identity={"signed":"identity"},_api_candidate=(directory,{}),
                         _api_stage_plan=({"receipt_sha256":runtime.API_WEB_ANCHOR},old,("compose",)),
                         _stage_env={},_require_containerd=None,_validate_loaded=None,
                         _web_repair_networks=None,_observe_deployed=None,_wait_web=None,
                         _stage_resource_digest="resources",_api_idle=None).items():
                stack.enter_context(patch.object(runtime,name,return_value=value))
            stack.enter_context(patch.object(runtime,"_web_repair_inventory",side_effect=[before,before,after]))
            def import_image(*args):
                self.assertTrue((root/runtime.API_CONSUMED).exists())
            stack.enter_context(patch.object(runtime,"_api_image_import",side_effect=import_image))
            docker=stack.enter_context(patch.object(runtime,"_docker",return_value=""))
            result=runtime.replace_healthy_api("machine")
            self.assertEqual(result["status"],"healthy")
            self.assertTrue((root/runtime.API_OBSERVATION).exists())
            self.assertTrue((root/runtime.API_OVERRIDE).exists())
            self.assertFalse((root/runtime.API_ACCEPTED).exists())
            self.assertEqual(docker.call_args_list[0].args,("stop","--time","30",before["api"]))
            self.assertEqual(docker.call_args_list[-1].args[-4:],runtime.API_SERVICES)
            earlier=docker.call_count
            with self.assertRaises(runtime.StageError):
                runtime.replace_healthy_api("machine")
            self.assertEqual(docker.call_count,earlier)

    def test_accepted_api_requires_immutable_independent_observation(self):
        import hashlib,json,tempfile
        from pathlib import Path
        from unittest.mock import patch
        q=dict(kind="rcat.pdfhub.stage.exact-api-update.v1",request_id="1"*32,machine_id="2"*32,
               source="a"*40,tree=runtime.API_REVIEWED_TREE,run_id=123,artifact_id=456,
               wrapper_digest="sha256:"+"b"*64,baseline_api_image=runtime.WEB_REPAIR_APPS["api"],
               baseline_web_receipt=runtime.API_WEB_ANCHOR,receipt_sha256="c"*64,manifest="sha256:"+"d"*64,
               issued_at="2026-12-20T08:00:00Z",expires_at="2026-12-20T08:30:00Z")
        names=runtime.compose_plan(runtime.WEB_REPAIR_APPS,runtime.WEB_REPAIR_VENDORS)["services"]
        before={name:str(i)*64 for i,name in enumerate(names)}
        after={name:("f"+v[1:] if name in runtime.API_SERVICES else v) for name,v in before.items()}
        observation=dict(request_id=q["request_id"],containers=before,resources="a"*64,
                         web={"receipt_sha256":runtime.API_WEB_ANCHOR})
        raw=json.dumps(observation).encode()
        result=dict(kind="rcat.pdfhub.stage.accepted-api.v1",authorization=q,
                    independent_health_verified=True,thai_upload_verified=True,
                    unchanged_sibling_count=5,production_execution_enabled=False,
                    observation_sha256=hashlib.sha256(raw).hexdigest(),runtime_ids=after,
                    resource_digest=observation["resources"])
        override={"services":{name:{"image":q["manifest"]} for name in runtime.API_SERVICES}}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            rows={root/runtime.API_ACCEPTED:result,root/runtime.API_CONSUMED:q,
                  root/runtime.API_OBSERVATION:observation,root/runtime.API_OVERRIDE:override}
            for p in rows:p.touch()
            def read(path):
                return json.dumps(rows[path]).encode(),rows[path]
            with patch.object(runtime,"STAGE_ROOT",root),patch.object(runtime,"_api_json",side_effect=read), \
                 patch.object(runtime,"_api_candidate",return_value=(root,{"image":{"image_manifest_digest":q["manifest"]}})):
                self.assertEqual(runtime.accepted_api(q["machine_id"]),(q["manifest"],(root/runtime.API_OVERRIDE,)))
                rows[root/runtime.API_OBSERVATION]=observation|{"resources":"f"*64}
                with self.assertRaises(runtime.StageError):
                    runtime.accepted_api(q["machine_id"])
