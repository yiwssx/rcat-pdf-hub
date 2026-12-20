"""Tests for read-only exact two-hour Web build enrollment."""
import importlib.util
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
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

    def test_sealed_timeout_parent_only(self):
        script = "/reviewed/scripts/pdfhub-stage-web-candidate.sh"
        argv = ["/usr/bin/timeout", "--signal=TERM", "--kill-after=10s", "95s",
                "/bin/bash", script, "--discover-next-private-engine"]
        seal = "a"*64
        env = {"PDFHUB_BUILD_WINDOW_SEAL": seal}
        guard.verify_parent("/usr/bin/timeout", argv, script, 7, 103, seal, env)
        for mismatch in (argv[:3]+["101s"]+argv[4:], argv[:2]+["--kill-after=20s"]+argv[3:],
                         argv[:-1]+["--next-update"], argv[:5]+["/other.sh"]+argv[6:]):
            with self.subTest(mismatch=mismatch), self.assertRaises(ValueError):
                guard.verify_parent("/usr/bin/timeout", mismatch, script, 7, 103, seal, env)
        with self.assertRaises(ValueError):
            guard.verify_parent("/usr/bin/timeout", argv, script, 7, 103, seal, {})

    @unittest.skipIf(os.geteuid() == 0, "launcher intentionally refuses root")
    def test_bounded_launcher_applies_supervisor_before_remote_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            scripts = directory/"scripts"
            scripts.mkdir()
            script = scripts/"pdfhub-stage-web-candidate.sh"
            prelude = (ROOT/"scripts"/script.name).read_text().split("discover_next() {", 1)[0]
            script.write_text(prelude)
            python = directory/"python3"
            python.write_text("""#!/bin/bash
case "$*" in
  *--verify-timeout-parent*) echo supervisor >> "$TRACE" ;;
  *--check-standing) echo standing >> "$TRACE" ;;
  *) echo deadline >> "$TRACE"; printf '60 %s\\n' "$SEAL" ;;
esac
""")
            gh = directory/"gh"
            gh.write_text('#!/bin/bash\n[[ "$PDFHUB_BUILD_WINDOW_SEAL" = "$SEAL" ]] || exit 1\necho owner >> "$TRACE"\necho 48784420\n')
            for mock in (python, gh):
                mock.chmod(0o700)
            trace = directory/"trace"
            env = dict(PATH=str(directory)+":/usr/bin:/bin", TRACE=str(trace), SEAL="a"*64,
                       PDFHUB_STAGE_APPROVAL="APPROVED_PRIVATE_STAGE_BUILD_ONLY",
                       PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE="b"*40,
                       PDFHUB_STAGE_STANDING_DIGEST="sha256:"+"c"*64)
            subprocess.run(["/bin/bash", str(script), "--discover-next-private-engine"],
                           env=env, timeout=10, check=True)
            self.assertEqual(trace.read_text().splitlines(),
                             ["deadline", "deadline", "supervisor", "owner", "standing"])

    def test_launcher_cleanup_and_deadline_contract(self):
        script = ROOT/"scripts/pdfhub-stage-web-candidate.sh"
        subprocess.run(["bash","-n",str(script)], check=True)
        b = script.read_text()
        self.assertLess(b.index("exec /usr/bin/timeout"), b.index("gh api user"))
        self.assertLess(b.index("--verify-timeout-parent"), b.index("gh api user"))
        self.assertLess(b.index("--verify-timeout-parent"), b.index("--check-standing"))
        for token in ("--kill-after=10s", 'RuntimeMaxSec=${engine_seconds}s', "RuntimeMaxUSec", '12s systemd-run',
                      "TimeoutStopUSec", "stop_private_engine", "trap cleanup EXIT", "trap 'exit 143' TERM"):
            self.assertIn(token, b)
        self.assertIn("deadline_recheck\nopenssl dgst -sha256 -sign", b)
        self.assertIn("deadline_recheck\n    openssl dgst -sha256 -sign", b)
        self.assertIn("deadline_recheck\n    python3 -B - \"$candidate\" <<'PUBLISH_BINDING'", b)
