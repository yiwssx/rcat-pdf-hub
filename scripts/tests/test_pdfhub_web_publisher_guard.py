"""Unit tests for draft bounded Web source-only publication."""
import importlib.util
from datetime import datetime, timezone
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / "pdfhub-web-publisher-guard.py"
spec = importlib.util.spec_from_file_location("publisher_guard", path)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)
BASE, SOURCE = "1"*40, "2"*40
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


class PublisherTests(unittest.TestCase):
    def setUp(self):
        self.env = dict(PILOT_BASE=BASE, GITHUB_SHA=SOURCE,
            PILOT_ISSUED_AT="2026-12-08T00:00:00Z",
            PILOT_EXPIRES_AT="2026-12-09T00:00:00Z",
            GITHUB_EVENT_NAME="push", GITHUB_REF="refs/heads/main",
            GITHUB_ACTOR_ID="48784420", GITHUB_ACTOR="yiwssx",
            GITHUB_TRIGGERING_ACTOR="yiwssx", GITHUB_RUN_ATTEMPT="1")
        self.event = dict(before=BASE, after=SOURCE, ref="refs/heads/main",
            forced=False, deleted=False, repository={"id":1343419944},
            sender={"id":48784420})
        self.delta = b"M\0"+guard.PATH+b"\0"
        self.parents = f"{SOURCE} {BASE}\n".encode()
        self.mode = b"100644"

    def git(self, *args):
        if args == ("rev-parse", "HEAD"):
            return SOURCE.encode()+b"\n"
        if args[0] == "rev-list":
            return self.parents
        if args[0] == "diff":
            return self.delta
        if args[0] == "ls-tree":
            return self.mode+b" blob "+b"3"*40+b"\t"+guard.PATH+b"\n"
        if args[0] == "show":
            return (b"  --radius-lg: 22px;\n" if args[1].startswith(BASE) else b"  --radius-lg: 20px;\n")
        raise AssertionError(args)

    def check(self):
        guard.validate(self.env, self.event, self.git, NOW)

    def test_refuses_other_css_and_out_of_range_token(self):
        old = b'  --radius-lg: 22px;\n'
        for new in (old, b'  --radius-lg: 99px;\n', b'  --radius-lg: 20px;\ncolor:red;\n'):
            with self.assertRaises(ValueError):
                guard.validate_delta(old, new)

    def test_exact_pilot(self):
        self.check()

    def test_exact_mode_keeps_legacy_owner_and_window_gates(self):
        from unittest.mock import patch
        self.env["PILOT_EXACT_SOURCE"] = SOURCE
        with patch.object(guard, "exact_projection") as projection:
            self.check()
            projection.assert_called_once_with(SOURCE, BASE, SOURCE, self.git)
            projection.reset_mock()
            self.env["GITHUB_ACTOR_ID"] = "1"
            with self.assertRaises(ValueError):
                self.check()
            projection.assert_not_called()

    def test_exact_mode_does_not_fall_back_to_radius(self):
        self.env["PILOT_EXACT_SOURCE"] = "3"*40
        with self.assertRaises(ValueError):
            self.check()

    def test_refuses_wrong_actor_retry_and_expired(self):
        for key, value in (("GITHUB_ACTOR_ID","1"),("GITHUB_RUN_ATTEMPT","2"),
                ("GITHUB_TRIGGERING_ACTOR","other"),
                ("PILOT_EXPIRES_AT","2026-12-08T11:00:00Z"),
                ("PILOT_EXPIRES_AT","2027-02-01T00:00:00Z")):
            with self.subTest(key=key):
                old = self.env[key]
                self.env[key] = value
                with self.assertRaises(ValueError):
                    self.check()
                self.env[key] = old

    def test_refuses_wrong_event_and_mixed_delta(self):
        self.event["forced"] = True
        with self.assertRaises(ValueError):
            self.check()
        self.event["forced"] = False
        self.delta += b"M\0apps/api/main.py\0"
        with self.assertRaises(ValueError):
            self.check()

    def test_refuses_non_direct_parent_and_symlink(self):
        original = self.parents
        self.parents = f"{SOURCE} {BASE} {'4'*40}\n".encode()
        with self.assertRaises(ValueError):
            self.check()
        self.parents = original
        self.mode = b"120000"
        with self.assertRaises(ValueError):
            self.check()


if __name__ == "__main__":
    unittest.main()
