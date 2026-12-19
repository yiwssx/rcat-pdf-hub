"""Tests for read-only exact two-hour Web build enrollment."""
import importlib.util
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("deadline", ROOT/"scripts/pdfhub-web-build-deadline.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


class DeadlineTests(unittest.TestCase):
    def test_exact_window_and_seal(self):
        self.assertEqual(str(guard.FILE), "/etc/cron.d/.rcat-pdfhub-web-build-window.json")
        q = dict(kind="rcat.pdfhub.web.private-build-window.v1", repository_id=1343419944,
                 source="a"*40, run_id=1, artifact_id=2, wrapper_digest="sha256:"+"b"*64,
                 standing_digest="sha256:"+"c"*64, tree="d"*40,
                 issued_at="2026-12-19T09:00:00Z", expires_at="2026-12-19T11:00:00Z")
        env = dict(PDFHUB_STAGE_STANDING_DIGEST=q["standing_digest"], PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE=q["tree"],
                   PDFHUB_STAGE_PILOT_ISSUED_AT="2026-12-19T01:00:32Z", PDFHUB_STAGE_PILOT_EXPIRES_AT="2027-01-18T01:00:32Z")
        raw = json.dumps(q).encode()
        seal = hashlib.sha256(raw).hexdigest()
        now = datetime(2026,12,19,10,tzinfo=timezone.utc)
        pins = [q["source"], "1", "2", q["wrapper_digest"], seal]
        self.assertEqual(guard.remaining(raw, env, pins, now), (3600, seal))
        for change in (dict(issued_at="2026-12-19T10:30:00Z"), dict(expires_at="2026-12-19T09:59:00Z"),
                       dict(expires_at="2026-12-19T11:00:01Z"), dict(artifact_id=3),
                       dict(run_id=3), dict(tree="e"*40), dict(source="e"*40),
                       dict(wrapper_digest="sha256:"+"e"*64)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                guard.remaining(json.dumps(dict(q, **change)).encode(), env, pins, now)
        with self.assertRaises(ValueError):
            guard.remaining(raw+b" ", env, pins, now)

    def test_launcher_cleanup_and_deadline_contract(self):
        script = ROOT/"scripts/pdfhub-stage-web-candidate.sh"
        subprocess.run(["bash","-n",str(script)], check=True)
        b = script.read_text()
        for token in ("--kill-after=10s", 'RuntimeMaxSec=${engine_seconds}s', "RuntimeMaxUSec", '12s systemd-run',
                      "TimeoutStopUSec", "stop_private_engine", "trap cleanup EXIT", "trap 'exit 143' TERM"):
            self.assertIn(token, b)
        self.assertIn("deadline_recheck\nopenssl dgst -sha256 -sign", b)
        self.assertIn("deadline_recheck\n    openssl dgst -sha256 -sign", b)
        self.assertIn("deadline_recheck\n    python3 -B - \"$candidate\" <<'PUBLISH_BINDING'", b)
