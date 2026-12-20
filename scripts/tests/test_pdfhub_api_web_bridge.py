"""The reviewed Thai API source edge does not masquerade as Web publication."""
import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location("publisher",Path(__file__).resolve().parents[1]/"pdfhub-web-publisher-guard.py")
assert spec and spec.loader
guard=importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


class ApiWebBridgeTests(unittest.TestCase):
    def test_exact_api_tree_and_unchanged_web_only(self):
        source="a"*40
        base=guard.API_THAI_BASE
        replies={
            ("rev-list","--parents","-n","1",source):f"{source} {base}\n".encode(),
            ("rev-parse","--verify",source+":apps/api"):guard.API_THAI_TREE.encode(),
            ("rev-parse","--verify",source+":apps/web"):guard.API_THAI_WEB.encode(),
            ("rev-parse","--verify",base+":apps/web"):guard.API_THAI_WEB.encode(),
            ("diff","--no-renames","--name-only","-z",base,source):
                b"\0".join(sorted(guard.API_THAI_FILES))+b"\0"
        }
        def git(*args):
            return replies[args]
        guard.verify_thai_api_bridge(base,source,git)
        for key in replies:
            original=replies[key]
            replies[key]=b"unreviewed"
            with self.subTest(key=key),self.assertRaises(ValueError):
                guard.verify_thai_api_bridge(base,source,git)
            replies[key]=original

    def test_builder_requires_explicit_api_bridge_and_keeps_web_baseline(self):
        from unittest.mock import patch
        from test_pdfhub_web_discover import DiscoveryTests, m, BASE, SOURCE, START, END, NOW
        import tempfile
        fixture=DiscoveryTests()
        fixture.setUp()
        old=m.guard.API_THAI_BASE
        with self.assertRaises(ValueError):
            m.discover(fixture.api,fixture.git,BASE,START,END,lambda:NOW,baseline=old)
        with patch.object(m.guard,"verify_thai_api_bridge") as bridge:
            observed=m.discover(fixture.api,fixture.git,BASE,START,END,lambda:NOW,baseline=old,api_bridge=BASE)
            self.assertEqual(observed["source"],SOURCE)
            bridge.assert_called_once_with(old,BASE,fixture.git)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            with self.assertRaises(ValueError):
                m.reserve_build(root,BASE,SOURCE,1,4,fixture.artifact["digest"],baseline=old)
            m.reserve_build(root,BASE,SOURCE,1,4,fixture.artifact["digest"],baseline=old,api_bridge=BASE)
            self.assertTrue((root/("web-next-build-"+old+".attempt.json")).exists())
            self.assertFalse((root/("web-next-build-"+BASE+".attempt.json")).exists())
