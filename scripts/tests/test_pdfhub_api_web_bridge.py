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
