"""Exercise dormant native component compatibility without touching a host."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parents[1]/(name+".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

runtime = load("pdfhub-stage-runtime")
oci = runtime.oci

class ComponentNativeTests(unittest.TestCase):
    def test_component_bridge_requires_ancestry_and_unchanged_web_tree(self):
        a,b = "1"*40, "2"*40
        changes = False
        calls = []
        def git(*args):
            calls.append(args)
            if args[0]=="merge-base": return b""
            return (b"3"*40 if not changes or args[1].startswith(a) else b"4"*40)
        oci.verify_component_web_bridge(a,b,git)
        self.assertEqual(calls[0],("merge-base","--is-ancestor",a,b))
        changes = True
        with self.assertRaises(ValueError): oci.verify_component_web_bridge(a,b,git)
        def disconnected(*args):
            if args[0]=="merge-base": raise ValueError("non-descendant")
            return b"3"*40
        with self.assertRaises(ValueError): oci.verify_component_web_bridge(a,b,disconnected)

    def test_component_api_uses_full_verified_web_receipt_chain(self):
        old = runtime.API_WEB_ANCHOR
        web = {"receipt_sha256":"c"*64,"manifest":"sha256:"+"d"*64}
        receipts=frozenset({old,web["receipt_sha256"]})
        tip={"source":"1"*40,"manifest":"sha256:"+"2"*64,"receipt_sha256":"3"*64}
        q={"kind":runtime.API_COMPONENT_KIND,"baseline_web_receipt":web["receipt_sha256"],
           "baseline_api_source":tip["source"],"baseline_api_image":tip["manifest"],
           "baseline_api_receipt":tip["receipt_sha256"],"source":"4"*40}
        with patch.object(runtime,"_api_stage_plan",return_value=(web,{"base":1},("compose",))) as stage, \
             patch.object(runtime,"accepted_web",return_value=(web,(),None,receipts)) as history, \
             patch.object(runtime,"accepted_recurring_api",return_value=(tip,(Path("/approved-api.json"),))) as api, \
             patch.object(runtime,"api_update_plan",return_value=({"api":tip["manifest"]},{})):
            prior=runtime._recurring_stage_plan("machine",q,settling=True)
            stage.assert_called_once_with("machine",component_scope=True)
            history.assert_called_once_with("machine",_with_receipts=True)
            api.assert_called_once_with("machine",receipts,_settling=q["source"])
            self.assertEqual(prior,(web,{"api":tip["manifest"]},("compose","-f","/approved-api.json")))
            with self.assertRaises(ValueError):
                runtime._recurring_stage_plan("machine",{**q,"baseline_web_receipt":old})

    def test_web_receipt_history_begins_at_existing_anchor(self):
        anchor=oci.web_anchor()
        with patch.object(runtime.os.path,"lexists",return_value=False):
            tip, overrides, path, receipts=runtime.accepted_web("machine",_with_receipts=True)
            self.assertEqual((tip,overrides,receipts),(anchor,(),frozenset({anchor["receipt_sha256"]})))
            self.assertEqual(runtime.accepted_web("machine"),(tip,overrides,path))
