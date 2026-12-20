"""The exact API build deadline is not a Web standing authority."""
import hashlib
import json
from datetime import datetime,timezone
from unittest import TestCase

from test_pdfhub_web_build_deadline import guard


class ApiDeadlineTests(TestCase):
    def test_api_window_refuses_clock_source_or_scope_drift(self):
        q=dict(kind="rcat.pdfhub.api.private-build-window.v1",repository_id=1343419944,
               source="a"*40,tree=guard.API_TREE,run_id=123,artifact_id=456,
               wrapper_digest="sha256:"+"b"*64,baseline_api_image=guard.API_BASE_IMAGE,
               baseline_web_receipt=guard.API_WEB_RECEIPT,
               issued_at="2026-12-20T08:00:00Z",expires_at="2026-12-20T10:00:00Z")
        raw=json.dumps(q).encode()
        env={"PDFHUB_STAGE_API_APPROVAL":"APPROVED_EXACT_API_STAGE_BUILD_ONLY"}
        pins=[q["source"],str(q["run_id"]),str(q["artifact_id"]),q["wrapper_digest"]]
        now=datetime(2026,12,20,8,30,tzinfo=timezone.utc)
        seconds,seal=guard.api_remaining(raw,env,pins,now)
        self.assertEqual(seconds,5400)
        self.assertEqual(seal,hashlib.sha256(raw).hexdigest())
        self.assertEqual(guard.api_remaining(raw,env,pins+[seal],now),(seconds,seal))
        for change in (dict(tree="f"*40),dict(baseline_web_receipt="a"*64),
                       dict(expires_at="2026-12-20T08:20:00Z"),
                       dict(expires_at="2026-12-20T10:01:00Z"),dict(kind="rcat.pdfhub.web.private-build-window.v1")):
            with self.subTest(change=change),self.assertRaises(ValueError):
                guard.api_remaining(json.dumps(q|change).encode(),env,pins,now)
        for wrong in (pins+["f"*64],pins[:1]+["999"]+pins[2:]):
            with self.assertRaises(ValueError):
                guard.api_remaining(raw,env,wrong,now)
        with self.assertRaises(ValueError):
            guard.api_remaining(raw,{},pins,now)

    def test_timeout_parent_is_bound_to_exact_api_command(self):
        api_args=["--api-private-engine","a"*40,"123","456","b"*64]
        script="/test/scripts/pdfhub-stage-web-candidate.sh"
        seal="1"*64
        args=["/usr/bin/timeout","--signal=TERM","--kill-after=10s","90s","/bin/bash",script,*api_args]
        env={"PDFHUB_BUILD_WINDOW_SEAL":seal}
        guard.verify_parent("/usr/bin/timeout",args,script,7,103,seal,env,
                            target="/usr/bin/timeout",grouped=True,api_args=api_args)
        with self.assertRaises(ValueError):
            guard.verify_parent("/usr/bin/timeout",args[:-1]+["c"*64],script,7,103,seal,env,
                                target="/usr/bin/timeout",grouped=True,api_args=api_args)
