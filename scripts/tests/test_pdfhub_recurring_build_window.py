import hashlib
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location("deadline",Path(__file__).resolve().parents[1]/"pdfhub-web-build-deadline.py")
d=importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)


class RecurringWindow(unittest.TestCase):
    def setUp(self):
        self.q=dict(kind="rcat.pdfhub.api.private-build-window.v2",repository_id=1343419944,
            source="a"*40,tree="b"*40,source_parent="c"*40,baseline_api_source="d"*40,
            baseline_api_receipt="e"*64,baseline_api_image="sha256:"+"f"*64,baseline_web_receipt="1"*64,
            run_id=12,artifact_id=13,wrapper_digest="sha256:"+"2"*64,standing_digest="sha256:"+"3"*64,
            standing_issued_at="2026-12-20T00:00:00Z",standing_expires_at="2026-12-22T00:00:00Z",
            issued_at="2026-12-20T12:00:00Z",expires_at="2026-12-20T14:00:00Z")
        self.env=dict(PDFHUB_STAGE_API_APPROVAL=d.RECURRING_API_APPROVAL,
                      PDFHUB_STAGE_STANDING_DIGEST=self.q["standing_digest"])
        self.pins=[self.q["source"],"12","13",self.q["wrapper_digest"]]

    def check(self, q=None, env=None, pins=None, now="2026-12-20T12:30:00Z"):
        return d.api_window(json.dumps(self.q if q is None else q).encode(),self.env if env is None else env,
                            self.pins if pins is None else pins,d.time(now))

    def test_protected_window_reports_only_bound_fields(self):
        seconds,seal,record=self.check()
        self.assertEqual((seconds,len(seal),record),(5400,64,self.q))
        self.assertEqual(self.check(pins=self.pins+[seal])[2],self.q)
        with self.assertRaises(ValueError):
            self.check(pins=self.pins+["0"*64])

    def test_changed_authority_or_chain_refused(self):
        for key,value in (("standing_digest","sha256:"+"9"*64),("expires_at","2026-12-20T14:00:01Z"),
                          ("standing_expires_at","2026-12-20T13:59:59Z"),("source_parent",self.q["source"]),
                          ("baseline_api_receipt","0"*64),("artifact_id",14)):
            with self.subTest(key=key),self.assertRaises(ValueError):
                self.check(q=self.q|{key:value})
        with self.assertRaises(ValueError):
            self.check(now=self.q["expires_at"])
        with self.assertRaises(ValueError):
            self.check(env=self.env|{"PDFHUB_STAGE_API_APPROVAL":"APPROVED_EXACT_API_STAGE_BUILD_ONLY"})

class Exact448Recovery(unittest.TestCase):
    def setUp(self):
        self.directory=TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.home=Path(self.directory.name)
        self.out=self.home/"rcat-pdfhub-stage"/"output"
        self.out.mkdir(parents=True,mode=0o700)
        self.attempt=self.out/("web-next-build-"+d.EXACT448_BASELINE+".attempt.json")
        self.marker=self.out/("web-next-build-"+d.EXACT448_BASELINE+".exact448-recovery-attempt.json")
        self.prior=json.dumps(dict(kind="rcat.pdfhub.web.next-build.attempt.v1",
            baseline=d.EXACT448_BASELINE,bridge=d.EXACT448_BRIDGE,source=d.EXACT448_SOURCE,
            run_id=d.EXACT448_PINS[1],artifact_id=d.EXACT448_PINS[2],wrapper_digest=d.EXACT448_PINS[3],
            deployment_authorized=False)).encode()
        self.attempt.write_bytes(self.prior);self.attempt.chmod(0o600)
        self.q=dict(kind="rcat.pdfhub.web.exact448-recovery.v1",repository_id=1343419944,
            baseline=d.EXACT448_BASELINE,bridge=d.EXACT448_BRIDGE,source=d.EXACT448_SOURCE,
            tree=d.EXACT448_TREE,run_id=d.EXACT448_PINS[1],artifact_id=d.EXACT448_PINS[2],
            wrapper_digest=d.EXACT448_PINS[3],standing_digest=d.EXACT448_STANDING,
            attempt_sha256=hashlib.sha256(self.prior).hexdigest(),prior_engine=d.EXACT448_ENGINE,
            issued_at="2026-12-28T01:00:00Z",expires_at="2026-12-28T03:00:00Z")
        self.raw=json.dumps(self.q).encode()
        self.env=dict(HOME=str(self.home),PDFHUB_STAGE_OUTPUT_ROOT=str(self.out),
            PDFHUB_STAGE_STANDING_DIGEST=d.EXACT448_STANDING,PDFHUB_STAGE_RELEASE_SCOPE="reviewed-component-v2",
            PDFHUB_STAGE_PRODUCT_BRIDGE=d.EXACT448_BRIDGE,PDFHUB_STAGE_PRODUCT_BRIDGE_TREE=d.EXACT448_BRIDGE_TREE,
            PDFHUB_STAGE_PILOT_ISSUED_AT="2026-12-19T01:00:32Z",
            PDFHUB_STAGE_PILOT_EXPIRES_AT="2027-01-18T01:00:32Z",
            PDFHUB_BUILD_WINDOW_SEAL=hashlib.sha256(self.raw).hexdigest())
        self.now=d.time("2026-12-28T01:30:00Z")
        self.pins=[d.EXACT448_BASELINE,d.EXACT448_SOURCE,str(d.EXACT448_PINS[1]),str(d.EXACT448_PINS[2]),d.EXACT448_PINS[3]]
        self.clear=patch.object(d,"exact448_engine_clear",return_value=None)
        self.clear.start(); self.addCleanup(self.clear.stop)

    def action(self,action,args):
        return d.exact448_action(action,self.raw,self.env,args,self.now)

    def test_once_and_original_attempt_retained(self):
        self.assertEqual(self.action("check",self.pins[:1]),"EXACT448_RECOVERY")
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.action("reserve",self.pins),"EXACT448_RECOVERY")
        self.assertEqual(self.attempt.read_bytes(),self.prior)
        self.assertFalse(json.loads(self.marker.read_bytes())["deployment_authorized"])
        with self.assertRaises(ValueError):self.action("reserve",self.pins)
        name="pdfhub-stage-web-"+d.EXACT448_SOURCE[:12]+"-Abc123"
        (self.out/name).mkdir(mode=0o700)
        self.assertEqual(self.action("verify",self.pins+[name]),"EXACT448_RECOVERY")
        (self.out/(name+"x")).mkdir()
        with self.assertRaises(ValueError):self.action("verify",self.pins+[name])

    def test_wrong_source_artifact_or_window_refused(self):
        for k,v in (("source","a"*40),("bridge","b"*40),("artifact_id",3),
                    ("prior_engine","other.service"),("expires_at","2026-12-28T03:00:01Z"),
                    ("standing_digest","sha256:"+"c"*64)):
            with self.subTest(k=k),self.assertRaises(ValueError):
                d.exact448_window(json.dumps(self.q|{k:v}).encode(),self.env,[],self.now)
        with self.assertRaises(ValueError):
            d.exact448_window(self.raw,self.env,[],d.time(self.q["expires_at"]))
        with self.assertRaises(ValueError):
            d.exact448_window(self.raw,self.env|{"PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE":"x"},[],self.now)
        with self.assertRaises(ValueError):
            self.action("reserve",self.pins[:3]+["1",self.pins[4]])
        self.assertFalse(self.marker.exists())

    def test_prior_evidence_and_partial_candidate_refused(self):
        self.attempt.write_bytes(self.prior+b" ")
        with self.assertRaises(ValueError):self.action("reserve",self.pins)
        self.attempt.write_bytes(self.prior)
        (self.out/("pdfhub-stage-web-"+d.EXACT448_SOURCE[:12]+"-partial")).mkdir()
        with self.assertRaises(ValueError):self.action("reserve",self.pins)
        self.assertFalse(self.marker.exists())

    def test_active_engine_refuses_without_consuming_recovery(self):
        from unittest.mock import patch
        with patch.object(d,"exact448_engine_clear",side_effect=ValueError):
            with self.assertRaises(ValueError):self.action("reserve",self.pins)
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.attempt.read_bytes(),self.prior)

    def test_marker_symlink_refused(self):
        self.marker.symlink_to(self.attempt)
        with self.assertRaises(ValueError):self.action("reserve",self.pins)
        self.assertEqual(self.attempt.read_bytes(),self.prior)
