import importlib.util
import json
from pathlib import Path
import unittest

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

    def test_recurring_exchange_does_not_replace_exact_legacy_slot(self):
        self.assertEqual(d.api_window_path(self.env),
                         Path("/var/lib/rcat-pdfhub-api-exchange/build-window.json"))
        self.assertEqual(d.api_window_path({"PDFHUB_STAGE_API_APPROVAL":"APPROVED_EXACT_API_STAGE_BUILD_ONLY"}),
                         Path("/etc/cron.d/.rcat-pdfhub-api-build-window.json"))
