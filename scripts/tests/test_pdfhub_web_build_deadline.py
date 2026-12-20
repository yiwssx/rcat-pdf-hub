"""Tests for read-only exact two-hour Web build enrollment."""
import importlib.util
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
import stat
from pathlib import Path
import subprocess
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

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

    def test_trusted_timeout_canonical_path_only(self):
        for target in guard.TIMEOUT_TARGETS:
            def metadata(path):
                if path == guard.TIMEOUT and path != target:
                    mode = stat.S_IFLNK | 0o777
                elif path == target:
                    mode = stat.S_IFREG | 0o755
                else:
                    mode = stat.S_IFDIR | 0o755
                return SimpleNamespace(st_uid=0, st_mode=mode)

            with self.subTest(target=target), patch.object(Path, "resolve", return_value=target):
                with patch.object(Path, "lstat", metadata):
                    self.assertEqual(guard.trusted_timeout_path(), str(target))
                def unsafe(path):
                    info = metadata(path)
                    if path == target.parent:
                        info.st_mode |= 0o020
                    return info
                with patch.object(Path, "lstat", unsafe), self.assertRaises(ValueError):
                    guard.trusted_timeout_path()
                def wrong_owner(path):
                    info = metadata(path)
                    if path == target:
                        info.st_uid = 1000
                    return info
                with patch.object(Path, "lstat", wrong_owner), self.assertRaises(ValueError):
                    guard.trusted_timeout_path()
        with patch.object(Path, "resolve", return_value=Path("/tmp/timeout")), self.assertRaises(ValueError):
            guard.trusted_timeout_path()

    def test_private_engine_path_recovers_actual_missing_sysctl(self):
        observed = "/usr/bin:/bin:/usr/local/bin"
        def metadata(path):
            mode = (stat.S_IFREG if path == guard.SYSCTL else stat.S_IFDIR) | 0o755
            return SimpleNamespace(st_mode=mode, st_uid=0)

        with (patch.object(Path, "resolve", return_value=guard.SYSCTL),
              patch.object(Path, "lstat", metadata),
              patch.object(guard.shutil, "which", side_effect=lambda name, path:
                           None if path == observed else str(guard.SYSCTL))):
            self.assertIsNone(guard.shutil.which("sysctl", path=observed))
            self.assertEqual(guard.private_engine_path(observed), observed+":/usr/sbin")
            for bad in ("", ".:/usr/bin", "/usr/bin:"):
                with self.assertRaises(ValueError):
                    guard.private_engine_path(bad)
        with (patch.object(Path, "resolve", return_value=guard.SYSCTL),
              patch.object(Path, "lstat", metadata),
              patch.object(guard.shutil, "which", return_value="/usr/local/bin/sysctl")):
            with self.assertRaises(ValueError):
                guard.private_engine_path(observed)
        with (patch.object(Path, "resolve", return_value=guard.SYSCTL),
              patch.object(Path, "lstat", return_value=SimpleNamespace(st_mode=stat.S_IFDIR|0o777, st_uid=0))):
            with self.assertRaises(ValueError):
                guard.private_engine_path(observed)

    def test_sealed_timeout_parent_only(self):
        script = "/reviewed/scripts/pdfhub-stage-web-candidate.sh"
        argv = ["/usr/bin/timeout", "--signal=TERM", "--kill-after=10s", "95s",
                "/bin/bash", script, "--discover-next-private-engine"]
        seal = "a"*64
        env = {"PDFHUB_BUILD_WINDOW_SEAL": seal}
        for canonical in guard.TIMEOUT_TARGETS:
            target = str(canonical)
            guard.verify_parent(target, argv, script, 7, 103, seal, env, target=target, grouped=True)
            for mismatch in (argv[:3]+["101s"]+argv[4:], argv[:2]+["--kill-after=20s"]+argv[3:],
                             argv[:-1]+["--next-update"], argv[:5]+["/other.sh"]+argv[6:]):
                with self.subTest(mismatch=mismatch), self.assertRaises(ValueError):
                    guard.verify_parent(target, mismatch, script, 7, 103, seal, env, target=target, grouped=True)
            for executable, grouping, enrollment in ((target, False, env), ("/other/timeout", True, env),
                                                       (target, True, {})):
                with self.assertRaises(ValueError):
                    guard.verify_parent(executable, argv, script, 7, 103, seal, enrollment,
                                        target=target, grouped=grouping)

    @unittest.skipIf(os.geteuid() == 0, "launcher intentionally refuses root")
    def test_bounded_launcher_applies_supervisor_before_remote_checks(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            scripts = directory/"scripts"
            scripts.mkdir()
            script = scripts/"pdfhub-stage-web-candidate.sh"
            prelude = (ROOT/"scripts"/script.name).read_text().split("discover_next() {", 1)[0]
            script.write_text(prelude)
            now = datetime.now(timezone.utc).replace(microsecond=0)
            stamp = lambda value: value.strftime("%Y-%m-%dT%H:%M:%SZ")
            window = dict(kind="rcat.pdfhub.web.private-build-window.v1", repository_id=1343419944,
                          source="a"*40, run_id=1, artifact_id=2, wrapper_digest="sha256:"+"b"*64,
                          standing_digest="sha256:"+"c"*64, tree="d"*40, issued_at=stamp(now),
                          expires_at=stamp(now+timedelta(seconds=90)))
            raw = json.dumps(window).encode()
            helper = (ROOT/"scripts/pdfhub-web-build-deadline.py").read_text()
            # Only substitute the protected root enrollment read. The actual
            # shell, timeout, /proc checks, clocks and seal check still run.
            begin, finish = helper.index("def protected():"), helper.index("def remaining(")
            (scripts/"pdfhub-web-build-deadline.py").write_text(
                helper[:begin]+f"def protected(): return {raw!r}\n\n"+helper[finish:])
            python = directory/"python3"
            python.write_text("""#!/bin/bash
case "$*" in
  *--verify-timeout-parent*) echo supervisor >> "$TRACE"; exec /usr/bin/python3 "$@" ;;
  *--check-standing) echo standing >> "$TRACE" ;;
  *) echo deadline >> "$TRACE"; exec /usr/bin/python3 "$@" ;;
esac
""")
            gh = directory/"gh"
            gh.write_text('#!/bin/bash\n[[ "$PDFHUB_BUILD_WINDOW_SEAL" = "$SEAL" ]] || exit 1\necho owner >> "$TRACE"\necho 48784420\n')
            for mock in (python, gh):
                mock.chmod(0o700)
            trace = directory/"trace"
            env = dict(PATH=str(directory)+":/usr/bin:/bin", TRACE=str(trace), SEAL=hashlib.sha256(raw).hexdigest(),
                       PDFHUB_STAGE_APPROVAL="APPROVED_PRIVATE_STAGE_BUILD_ONLY",
                       PDFHUB_STAGE_DEPENDENCY_PUBLICATION_TREE=window["tree"],
                       PDFHUB_STAGE_STANDING_DIGEST=window["standing_digest"],
                       PDFHUB_STAGE_PILOT_ISSUED_AT=window["issued_at"],
                       PDFHUB_STAGE_PILOT_EXPIRES_AT=window["expires_at"])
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
        self.assertIn('--setenv="PATH=$engine_path"', b)
        self.assertIn('engine_path="$(python3 -I -B scripts/pdfhub-web-build-deadline.py --engine-path)"', b)
        self.assertNotIn('export PATH="$engine_path"', b)
        for token in ("--kill-after=10s", 'RuntimeMaxSec=${engine_seconds}s', "RuntimeMaxUSec", '12s systemd-run',
                      "TimeoutStopUSec", "stop_private_engine", "trap cleanup EXIT", "trap 'exit 143' TERM"):
            self.assertIn(token, b)
        self.assertIn("deadline_recheck\nopenssl dgst -sha256 -sign", b)
        self.assertIn("deadline_recheck\n    openssl dgst -sha256 -sign", b)
        self.assertIn("deadline_recheck\n    python3 -B - \"$candidate\" <<'PUBLISH_BINDING'", b)
